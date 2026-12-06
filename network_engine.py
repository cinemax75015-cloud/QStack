# -*- coding: utf-8 -*-
"""
WinStage Studio - Moteur Réseau (Serveur/Client OSC & Émetteur Art-Net UDP)
Fonctionne 100 % hors ligne sur réseau local (LAN).
- Serveur OSC dans un QThread dédié (port par défaut 53000) pilotant /go, /panic, /cue/{num}/start
- Client OSC UDP pour envoyer les commandes aux consoles (ETC Eos, GrandMA, Companion, etc.)
- Émetteur Art-Net DMX (UDP 6454) intégré.
"""

import ctypes
import re
import socket
import struct
import sys
import threading
import time
from urllib.parse import unquote
from typing import Any, Dict, List, Optional, Tuple
from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal

IS_WINDOWS = (sys.platform == "win32")
if IS_WINDOWS:
    from ctypes import wintypes
else:
    wintypes = None  # type: ignore[assignment]

try:
    from pythonosc.dispatcher import Dispatcher
    from pythonosc.osc_server import ThreadingOSCUDPServer
    from pythonosc.udp_client import SimpleUDPClient
    HAS_PYTHON_OSC = True
except ImportError:
    HAS_PYTHON_OSC = False


class OSCServerThread(QThread):
    """Thread dédié à l'écoute des commandes OSC entrantes sans bloquer l'interface PyQt6."""

    sig_go = pyqtSignal()
    sig_pause = pyqtSignal()
    sig_stop = pyqtSignal()
    sig_panic = pyqtSignal()
    sig_goback = pyqtSignal()
    sig_select_prev = pyqtSignal()
    sig_select_next = pyqtSignal()
    sig_blackout = pyqtSignal(int)
    sig_start_cue = pyqtSignal(str)
    sig_column_trig = pyqtSignal(int)
    sig_layer_opacity = pyqtSignal(str, float)
    sig_cart_trig = pyqtSignal(int)
    sig_cart_stop = pyqtSignal()
    sig_command_line = pyqtSignal(str)
    sig_run_macro = pyqtSignal(int)
    sig_osc_received = pyqtSignal(str, str)
    sig_server_status = pyqtSignal(bool, int, str)

    def __init__(self, host: str = "0.0.0.0", port: int = 53000, parent=None):
        super().__init__(parent)
        self.host = host
        self.port = port
        self._server: Optional[Any] = None
        self._running = False
        self._serving = False
        self._stop_requested = False

    def run(self):
        if self._stop_requested:
            return
        if not HAS_PYTHON_OSC:
            self.sig_server_status.emit(False, self.port, "python-osc non disponible")
            return

        dispatcher = Dispatcher()
        dispatcher.map("/go", self._on_go)
        dispatcher.map("/pause", self._on_pause)
        dispatcher.map("/stop", self._on_stop)
        dispatcher.map("/panic", self._on_panic)
        dispatcher.map("/goback", self._on_goback)
        dispatcher.map("/cue/previous", self._on_goback)
        dispatcher.map("/select/previous", self._on_select_prev)
        dispatcher.map("/previous", self._on_select_prev)
        dispatcher.map("/select/next", self._on_select_next)
        dispatcher.map("/next", self._on_select_next)
        dispatcher.map("/blackout", self._on_blackout)
        dispatcher.map("/cue/*/start", self._on_cue_start)
        dispatcher.map("/column/*/trig", self._on_column_trig)
        dispatcher.map("/layer/*/opacity", self._on_layer_opacity)
        dispatcher.map("/cart/stop", self._on_cart_stop)
        dispatcher.map("/cart/*/trig", self._on_cart_trig)
        dispatcher.map("/qstack/cmd", self._on_command_line)
        dispatcher.map("/qstack/macro/*", self._on_macro_trig)
        dispatcher.map("/macro/*", self._on_macro_trig)
        dispatcher.set_default_handler(self._on_default)

        try:
            # Permettre la réutilisation rapide du port UDP sous Windows
            ThreadingOSCUDPServer.allow_reuse_address = True
            srv = ThreadingOSCUDPServer((self.host, self.port), dispatcher)
            self._server = srv
            if self._stop_requested:
                try:
                    srv.server_close()
                except Exception:
                    pass
                self._server = None
                return
            self._running = True
            self._serving = True
            self.sig_server_status.emit(True, self.port, f"OSC : {self.port} OK")
            srv.serve_forever(poll_interval=0.1)
        except Exception as e:
            if not self._stop_requested:
                self.sig_server_status.emit(False, self.port, f"OSC Err ({self.port}): {e}")
        finally:
            self._serving = False
            self._running = False
            srv = self._server
            self._server = None
            if srv is not None:
                try:
                    srv.server_close()
                except Exception:
                    pass

    @staticmethod
    def _safe_shutdown_server(srv):
        try:
            srv.shutdown()
        except Exception:
            pass
        try:
            srv.server_close()
        except Exception:
            pass

    def stop_server(self):
        """Arrête le serveur OSC sans jamais bloquer le thread principal (évite tout deadlock de BaseServer.shutdown)."""
        self._stop_requested = True
        self._running = False
        srv = self._server
        if srv is not None:
            if self._serving and self.isRunning():
                threading.Thread(
                    target=self._safe_shutdown_server,
                    args=(srv,),
                    daemon=True,
                ).start()
            else:
                try:
                    srv.server_close()
                except Exception:
                    pass
        if self.isRunning():
            self.quit()
            self.wait(600)

    def _on_go(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_go.emit()

    def _on_pause(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_pause.emit()

    def _on_stop(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_stop.emit()

    def _on_panic(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_panic.emit()

    def _on_goback(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_goback.emit()

    def _on_select_prev(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_select_prev.emit()

    def _on_select_next(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_select_next.emit()

    def _on_blackout(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        mode = -1  # Toggle par défaut si aucun argument
        if args:
            try:
                mode = 1 if float(args[0]) > 0.0 else 0
            except (ValueError, TypeError):
                mode = -1
        self.sig_blackout.emit(mode)

    def _on_cart_trig(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        match = re.match(r"^/cart/(\d+)/trig$", address)
        if match:
            pad_num = int(match.group(1))
            if pad_num >= 1:
                self.sig_cart_trig.emit(pad_num - 1)

    def _on_cart_stop(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        self.sig_cart_stop.emit()

    def _on_command_line(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        if not args:
            return
        parts = [str(a).strip() for a in args if str(a).strip()]
        cmd_str = " ".join(parts).strip()
        if cmd_str:
            self.sig_command_line.emit(cmd_str)

    def _on_macro_trig(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        match = re.match(r"^/(?:qstack/)?macro/(\d+)(?:/(?:run|trig|go|start))?$", address)
        if match:
            macro_num = int(match.group(1))
            if macro_num >= 1:
                self.sig_run_macro.emit(macro_num)

    def _on_cue_start(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        match = re.match(r"^/cue/([^/]+)/start$", address)
        if match:
            cue_num = match.group(1)
            self.sig_start_cue.emit(cue_num)

    def _on_column_trig(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        match = re.match(r"^/column/(\d+)/trig$", address)
        if match:
            col_idx = int(match.group(1))
            self.sig_column_trig.emit(col_idx)

    def _on_layer_opacity(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        match = re.match(r"^/layer/([^/]+)/opacity$", address)
        if match and args:
            try:
                val = float(args[0])
                layer_name = unquote(match.group(1)).replace("_", " ")
                self.sig_layer_opacity.emit(layer_name, val)
            except (ValueError, TypeError):
                pass

    def _on_default(self, address: str, *args):
        self.sig_osc_received.emit(address, str(args) if args else "")
        # Gérer également les variantes /cue/{num}/start, /column/{index}/trig et /layer/{name}/opacity
        match_cue = re.match(r"^/cue/([^/]+)/start$", address)
        if match_cue:
            self.sig_start_cue.emit(match_cue.group(1))
            return
        match_col = re.match(r"^/column/(\d+)/trig$", address)
        if match_col:
            self.sig_column_trig.emit(int(match_col.group(1)))
            return
        match_cart = re.match(r"^/cart/(\d+)/trig$", address)
        if match_cart:
            pad_num = int(match_cart.group(1))
            if pad_num >= 1:
                self.sig_cart_trig.emit(pad_num - 1)
            return
        match_macro = re.match(r"^/(?:qstack/)?macro/(\d+)(?:/(?:run|trig|go|start))?$", address)
        if match_macro:
            macro_num = int(match_macro.group(1))
            if macro_num >= 1:
                self.sig_run_macro.emit(macro_num)
            return
        match_lyr = re.match(r"^/layer/(.+)/opacity$", address)
        if match_lyr and args:
            try:
                val = float(args[0])
                layer_name = unquote(match_lyr.group(1)).replace("_", " ")
                self.sig_layer_opacity.emit(layer_name, val)
            except (ValueError, TypeError):
                pass


class NetworkEngine(QObject):
    """Gestionnaire central des communications OSC (Serveur + Client) et Art-Net DMX."""

    sig_go = pyqtSignal()
    sig_pause = pyqtSignal()
    sig_stop = pyqtSignal()
    sig_panic = pyqtSignal()
    sig_goback = pyqtSignal()
    sig_select_prev = pyqtSignal()
    sig_select_next = pyqtSignal()
    sig_blackout = pyqtSignal(int)
    sig_start_cue = pyqtSignal(str)
    sig_column_trig = pyqtSignal(int)
    sig_layer_opacity = pyqtSignal(str, float)
    sig_cart_trig = pyqtSignal(int)
    sig_cart_stop = pyqtSignal()
    sig_command_line = pyqtSignal(str)
    sig_run_macro = pyqtSignal(int)
    sig_status_changed = pyqtSignal(bool, int, str)
    sig_log = pyqtSignal(str)

    def __init__(self, listen_port: int = 53000, parent=None):
        super().__init__(parent)
        self.listen_port = listen_port
        self.osc_ok: bool = False
        self.last_osc_rx_ts: float = 0.0
        self.server_thread: Optional[OSCServerThread] = None
        self._dmx_universes: dict[int, bytearray] = {}
        self._artnet_seq: int = 1
        self._osc_clients: Dict[Tuple[str, int], Any] = {}
        self._udp_sock: Optional[socket.socket] = None
        self.midi_out: Optional["MidiOutputEngine"] = None
        self._ensure_udp_sock()

    def get_midi_output(self) -> "MidiOutputEngine":
        """Retourne (en le créant paresseusement) le moteur de sortie MIDI natif Windows."""
        if self.midi_out is None:
            self.midi_out = MidiOutputEngine(self)
            self.midi_out.sig_log.connect(self.sig_log.emit)
        return self.midi_out

    def send_midi_message(
        self,
        device_name: str,
        msg_type: str,
        channel: int,
        number: int,
        value: int = 127,
        note_off_ms: int = 120,
        quiet: bool = False,
    ) -> bool:
        """Envoie une commande MIDI sortante (Note / CC / Program Change) vers un périphérique Windows."""
        return self.get_midi_output().send_message(
            device_name=device_name,
            msg_type=msg_type,
            channel=channel,
            number=number,
            value=value,
            note_off_ms=note_off_ms,
            quiet=quiet,
        )

    def _ensure_udp_sock(self) -> socket.socket:
        """Crée (ou ré-ouvre paresseusement) le socket UDP broadcast utilisé pour Art-Net / OSC secours."""
        if self._udp_sock is None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            except Exception:
                pass
            self._udp_sock = sock
        return self._udp_sock

    def _get_osc_client(self, ip: str, port: int):
        """Retourne un SimpleUDPClient mis en cache par (ip, port) pour éviter les fuites de sockets."""
        key = (ip, port)
        client = self._osc_clients.get(key)
        if client is None:
            if len(self._osc_clients) >= 64:
                self._close_osc_clients()
            client = SimpleUDPClient(ip, port)
            self._osc_clients[key] = client
        return client

    def _close_osc_clients(self):
        for client in list(self._osc_clients.values()):
            sock = getattr(client, "_sock", None)
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
        self._osc_clients.clear()

    def _close_udp_sock(self):
        if self._udp_sock is not None:
            try:
                self._udp_sock.close()
            except Exception:
                pass
            self._udp_sock = None

    def start_osc_server(self, port: Optional[int] = None):
        """Démarre ou redémarre le serveur OSC en arrière-plan sur le port choisi."""
        if port is not None:
            self.listen_port = port
        self.stop_osc_server()

        self.server_thread = OSCServerThread(host="0.0.0.0", port=self.listen_port, parent=self)
        self.server_thread.sig_go.connect(self.sig_go.emit)
        self.server_thread.sig_pause.connect(self.sig_pause.emit)
        self.server_thread.sig_stop.connect(self.sig_stop.emit)
        self.server_thread.sig_panic.connect(self.sig_panic.emit)
        self.server_thread.sig_goback.connect(self.sig_goback.emit)
        self.server_thread.sig_select_prev.connect(self.sig_select_prev.emit)
        self.server_thread.sig_select_next.connect(self.sig_select_next.emit)
        self.server_thread.sig_blackout.connect(self.sig_blackout.emit)
        self.server_thread.sig_start_cue.connect(self.sig_start_cue.emit)
        self.server_thread.sig_column_trig.connect(self.sig_column_trig.emit)
        self.server_thread.sig_layer_opacity.connect(self.sig_layer_opacity.emit)
        self.server_thread.sig_cart_trig.connect(self.sig_cart_trig.emit)
        self.server_thread.sig_cart_stop.connect(self.sig_cart_stop.emit)
        self.server_thread.sig_command_line.connect(self.sig_command_line.emit)
        self.server_thread.sig_run_macro.connect(self.sig_run_macro.emit)
        self.server_thread.sig_osc_received.connect(self._on_osc_rx)
        self.server_thread.sig_server_status.connect(self._on_status)
        self.server_thread.start()

    def stop_osc_server(self):
        """Arrête le serveur OSC et ferme proprement les sockets UDP/OSC sortants."""
        if self.server_thread is not None:
            srv_th = self.server_thread
            self.server_thread = None
            for sig in (
                srv_th.sig_go,
                srv_th.sig_pause,
                srv_th.sig_stop,
                srv_th.sig_panic,
                srv_th.sig_goback,
                srv_th.sig_select_prev,
                srv_th.sig_select_next,
                srv_th.sig_blackout,
                srv_th.sig_start_cue,
                srv_th.sig_column_trig,
                srv_th.sig_layer_opacity,
                srv_th.sig_cart_trig,
                srv_th.sig_cart_stop,
                srv_th.sig_command_line,
                srv_th.sig_run_macro,
                srv_th.sig_osc_received,
                srv_th.sig_server_status,
            ):
                try:
                    sig.disconnect()
                except Exception:
                    pass
            srv_th.stop_server()
        self._close_osc_clients()
        self._close_udp_sock()

    def shutdown(self):
        """Arrêt complet et idempotent du moteur réseau (serveur OSC + clients UDP + socket Art-Net + MIDI Out)."""
        self.stop_osc_server()
        if self.midi_out is not None:
            try:
                self.midi_out.close_device()
            except Exception:
                pass

    def send_osc_message(self, ip: str, port: int, address: str, value: Any = 1, quiet: bool = False) -> bool:
        """Envoie un message OSC UDP vers l'IP et le port cibles (client mis en cache)."""
        if not address.startswith("/"):
            address = "/" + address
        clean_ip = ip.strip()
        port_int = int(port)
        try:
            if HAS_PYTHON_OSC:
                client = self._get_osc_client(clean_ip, port_int)
                client.send_message(address.strip(), value)
            else:
                # Construction minimale d'un paquet OSC binaire en secours (int / float / string)
                addr_bytes = address.strip().encode("utf-8")
                pad_len = 4 - (len(addr_bytes) % 4)
                addr_padded = addr_bytes + (b"\x00" * pad_len)
                if isinstance(value, bool):
                    packet = addr_padded + b",i\x00\x00" + struct.pack(">i", 1 if value else 0)
                elif isinstance(value, int):
                    packet = addr_padded + b",i\x00\x00" + struct.pack(">i", value)
                elif isinstance(value, float):
                    packet = addr_padded + b",f\x00\x00" + struct.pack(">f", value)
                else:
                    s_bytes = str(value).encode("utf-8")
                    s_pad = 4 - (len(s_bytes) % 4)
                    packet = addr_padded + b",s\x00\x00" + s_bytes + (b"\x00" * s_pad)
                self._ensure_udp_sock().sendto(packet, (clean_ip, port_int))

            if not quiet:
                self.sig_log.emit(f"{address} ({clean_ip}:{port_int})")
            return True
        except Exception as e:
            self._osc_clients.pop((clean_ip, port_int), None)
            if not quiet:
                self.sig_log.emit(f"Erreur OSC -> {clean_ip}:{port_int} {address} : {e}")
            return False

    def get_dmx_value(self, universe: int, channel: int) -> int:
        """Retourne la valeur DMX actuelle (0-255) mémorisée sur (universe, channel)."""
        universe = max(0, min(32767, int(universe)))
        channel = max(1, min(512, int(channel)))
        buf = self._dmx_universes.get(universe)
        if buf is None:
            return 0
        return int(buf[channel - 1])

    def send_artnet_dmx(self, target_ip: str, universe: int, channel: int, value: int, quiet: bool = False) -> bool:
        """Envoie une trame Art-Net OpDMX (0x5000) sur le port UDP 6454 (fonctionne hors ligne sur réseau local)."""
        try:
            universe = max(0, min(32767, int(universe)))
            channel = max(1, min(512, int(channel)))
            value = max(0, min(255, int(value)))

            if universe not in self._dmx_universes:
                self._dmx_universes[universe] = bytearray(512)
            self._dmx_universes[universe][channel - 1] = value

            seq = self._artnet_seq
            self._artnet_seq = (self._artnet_seq % 255) + 1

            # En-tête Art-Net "Art-Net\x00" + OpCode 0x5000 (little-endian) + ProtVer 14 (big-endian)
            header = bytearray(b"Art-Net\x00")
            header += struct.pack("<H", 0x5000)  # OpOutput / OpDMX
            header += struct.pack(">H", 14)      # Protocol Version 14
            header += struct.pack("B", seq)      # Sequence (1..255)
            header += struct.pack("B", 0)        # Physical
            header += struct.pack("<H", universe) # SubUni + Net
            header += struct.pack(">H", 512)     # Length (512 channels)
            packet = bytes(header) + bytes(self._dmx_universes[universe])

            dest_ip = target_ip.strip() if target_ip.strip() else "127.0.0.1"
            self._ensure_udp_sock().sendto(packet, (dest_ip, 6454))
            if not quiet:
                self.sig_log.emit(f"Art-Net DMX [OpDMX 0x5000] -> {dest_ip}:6454 | Univ {universe} • Canal {channel} = {value}")
            return True
        except Exception as e:
            if not quiet:
                self.sig_log.emit(f"Erreur Art-Net Univ {universe} Ch {channel}: {e}")
            return False

    def _on_osc_rx(self, address: str, args_str: str):
        self.last_osc_rx_ts = time.monotonic()
        self.sig_log.emit(f"OSC IN <- {address} {args_str}".strip())

    def _on_status(self, ok: bool, port: int, msg: str):
        self.osc_ok = bool(ok)
        self.listen_port = int(port)
        self.sig_status_changed.emit(ok, port, msg)
        self.sig_log.emit(msg)


# ==============================================================================
# MOTEUR D'ENTRÉE MIDI NATIF WINDOWS (WINMM.DLL) — REPLI SÉCURISÉ MACOS / LINUX
# ==============================================================================
if IS_WINDOWS and wintypes is not None:
    class MIDIINCAPSW(ctypes.Structure):
        _fields_ = [
            ("wMid", wintypes.WORD),
            ("wPid", wintypes.WORD),
            ("vDriverVersion", wintypes.UINT),
            ("szPname", wintypes.WCHAR * 32),
            ("dwSupport", wintypes.DWORD),
        ]

    MIDIINPROC = ctypes.WINFUNCTYPE(
        None,
        wintypes.HANDLE,
        wintypes.UINT,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
    )
else:
    MIDIINCAPSW = None  # type: ignore[assignment]
    MIDIINPROC = None   # type: ignore[assignment]

CALLBACK_FUNCTION = 0x00030000
MIM_DATA = 0x3C3


class MidiInputEngine(QObject):
    """Gère la détection des contrôleurs MIDI sous Windows (via winmm.dll),
    l'écoute temps réel (Note, CC, Program Change) et le mode MIDI Learn
    (avec repli sécurisé sur macOS / Linux pour le simulateur intégré)."""

    # (msg_type: "Note"|"CC"|"PC", channel: 1..16, number: 0..127, value: 0..127)
    sig_midi_message = pyqtSignal(str, int, int, int)
    sig_midi_status = pyqtSignal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lock = threading.RLock()
        self._closing = False
        self._h_midi_in = wintypes.HANDLE() if (IS_WINDOWS and wintypes is not None) else None
        self._is_open = False
        self._active_device_name = ""
        # Garder une référence forte sur le callback C pour éviter le garbage collection
        self._c_callback = MIDIINPROC(self._midi_callback_proc) if (IS_WINDOWS and MIDIINPROC is not None) else None

    @staticmethod
    def list_input_devices() -> List[Tuple[int, str]]:
        """Retourne la liste [(index, nom)] des périphériques d'entrée MIDI connectés."""
        devices: List[Tuple[int, str]] = []
        if not IS_WINDOWS or MIDIINCAPSW is None:
            return devices
        try:
            winmm = ctypes.windll.winmm
            num = winmm.midiInGetNumDevs()
            for i in range(num):
                caps = MIDIINCAPSW()
                if winmm.midiInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                    devices.append((i, caps.szPname))
        except Exception:
            pass
        return devices

    def open_device_by_name(self, device_name: str) -> bool:
        self.close_device()
        if not IS_WINDOWS or self._c_callback is None:
            self.sig_midi_status.emit(False, "MIDI : Simulateur actif (port matériel Windows winmm)")
            return False
        devices = self.list_input_devices()
        if not devices:
            self.sig_midi_status.emit(False, "MIDI : Aucun contrôleur détecté (Simulateur actif)")
            return False

        target_idx = 0
        target_label = devices[0][1]
        for idx, name in devices:
            if device_name and device_name.lower() in name.lower():
                target_idx = idx
                target_label = name
                break

        try:
            winmm = ctypes.windll.winmm
            with self._lock:
                self._closing = False
                res = winmm.midiInOpen(
                    ctypes.byref(self._h_midi_in),
                    target_idx,
                    self._c_callback,
                    0,
                    CALLBACK_FUNCTION,
                )
                if res == 0:
                    winmm.midiInStart(self._h_midi_in)
                    self._is_open = True
                    self._active_device_name = target_label
            if res == 0:
                self.sig_midi_status.emit(True, f"MIDI : {target_label} OK")
                return True
            else:
                self.sig_midi_status.emit(False, f"MIDI : Erreur ouverture port #{target_idx} (code {res})")
                return False
        except Exception as e:
            self.sig_midi_status.emit(False, f"MIDI Err : {e}")
            return False

    def close_device(self):
        """Ferme le périphérique MIDI en protégeant le callback winmm contre toute condition de course."""
        with self._lock:
            self._closing = True
            was_open = self._is_open
            handle = self._h_midi_in
            self._is_open = False
            self._h_midi_in = wintypes.HANDLE() if (IS_WINDOWS and wintypes is not None) else None
        # Appeler midiInStop/Reset/Close hors verrou pour éviter tout deadlock avec le thread callback winmm
        if IS_WINDOWS and was_open and handle:
            try:
                winmm = ctypes.windll.winmm
                winmm.midiInStop(handle)
                winmm.midiInReset(handle)
                winmm.midiInClose(handle)
            except Exception:
                pass

    def _midi_callback_proc(self, h_midi_in, w_msg, dw_instance, dw_param1, dw_param2):
        if self._closing or w_msg != MIM_DATA:
            return
        with self._lock:
            if self._closing or not self._is_open:
                return
            status = dw_param1 & 0xFF
            data1 = (dw_param1 >> 8) & 0xFF
            data2 = (dw_param1 >> 16) & 0xFF
            cmd = status & 0xF0
            channel = (status & 0x0F) + 1

            if cmd == 0x90 and data2 > 0:  # Note On (velocity > 0)
                self.sig_midi_message.emit("Note", channel, data1, data2)
            elif cmd == 0xB0:  # Control Change (CC)
                self.sig_midi_message.emit("CC", channel, data1, data2)
            elif cmd == 0xC0:  # Program Change (PC)
                self.sig_midi_message.emit("PC", channel, data1, 127)

    def simulate_message(self, msg_type: str, channel: int, number: int, value: int = 127):
        """Permet de tester n'importe quelle commande MIDI directement depuis le Studio MIDI."""
        self.sig_midi_message.emit(msg_type, channel, number, value)


# ==============================================================================
# MOTEUR DE SORTIE MIDI NATIF WINDOWS (WINMM.DLL) — REPLI SÉCURISÉ MACOS / LINUX
# ==============================================================================
if IS_WINDOWS and wintypes is not None:
    class MIDIOUTCAPSW(ctypes.Structure):
        _fields_ = [
            ("wMid", wintypes.WORD),
            ("wPid", wintypes.WORD),
            ("vDriverVersion", wintypes.UINT),
            ("szPname", wintypes.WCHAR * 32),
            ("wTechnology", wintypes.WORD),
            ("wVoices", wintypes.WORD),
            ("wNotes", wintypes.WORD),
            ("wChannelMask", wintypes.WORD),
            ("dwSupport", wintypes.DWORD),
        ]
else:
    MIDIOUTCAPSW = None  # type: ignore[assignment]


class MidiOutputEngine(QObject):
    """Émetteur MIDI sortant natif Windows (via winmm.dll) sans dépendance externe.
    Permet d'envoyer des messages Note On/Off, Control Change (CC) et Program Change (PC)
    au déclenchement de n'importe quelle Cue vers une console lumière, son ou un port virtuel (loopMIDI)."""

    sig_log = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lock = threading.RLock()
        self._h_midi_out = wintypes.HANDLE() if (IS_WINDOWS and wintypes is not None) else None
        self._is_open: bool = False
        self._active_device_idx: int = -1
        self._active_device_name: str = ""

    @staticmethod
    def list_output_devices() -> List[Tuple[int, str]]:
        """Retourne la liste [(index, nom)] des ports de sortie MIDI disponibles."""
        devices: List[Tuple[int, str]] = []
        if not IS_WINDOWS or MIDIOUTCAPSW is None:
            return devices
        try:
            winmm = ctypes.windll.winmm
            num = winmm.midiOutGetNumDevs()
            for i in range(num):
                caps = MIDIOUTCAPSW()
                if winmm.midiOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                    devices.append((i, caps.szPname))
        except Exception:
            pass
        return devices

    def open_device_by_name(self, device_name: str = "", quiet: bool = False) -> bool:
        """Ouvre le périphérique MIDI de sortie demandé (ou le premier disponible si vide)."""
        if not IS_WINDOWS:
            if not quiet:
                self.sig_log.emit("MIDI OUT : Sortie matérielle winmm non disponible sur cette plateforme")
            return False
        devices = self.list_output_devices()
        if not devices:
            if not quiet:
                self.sig_log.emit("MIDI OUT : Aucun port de sortie MIDI détecté")
            return False

        wanted = (device_name or "").strip().lower()
        target_idx, target_name = devices[0]
        if wanted and wanted not in ("auto", "défaut", "defaut", "(par défaut)"):
            for idx, name in devices:
                if wanted == name.lower() or wanted in name.lower():
                    target_idx, target_name = idx, name
                    break

        with self._lock:
            if self._is_open and self._active_device_idx == target_idx:
                return True

        self.close_device()
        try:
            winmm = ctypes.windll.winmm
            with self._lock:
                res = winmm.midiOutOpen(
                    ctypes.byref(self._h_midi_out),
                    target_idx,
                    0,
                    0,
                    0,
                )
                if res == 0:
                    self._is_open = True
                    self._active_device_idx = target_idx
                    self._active_device_name = target_name
                    return True
                if not quiet:
                    self.sig_log.emit(f"MIDI OUT : Erreur ouverture port '{target_name}' (code {res})")
                return False
        except Exception as e:
            if not quiet:
                self.sig_log.emit(f"MIDI OUT Err : {e}")
            return False

    def close_device(self):
        with self._lock:
            was_open = self._is_open
            handle = self._h_midi_out
            self._is_open = False
            self._active_device_idx = -1
            self._active_device_name = ""
            self._h_midi_out = wintypes.HANDLE() if (IS_WINDOWS and wintypes is not None) else None
        if IS_WINDOWS and was_open and handle:
            try:
                winmm = ctypes.windll.winmm
                winmm.midiOutReset(handle)
                winmm.midiOutClose(handle)
            except Exception:
                pass

    def _send_short_raw(self, dw_msg: int) -> bool:
        if not IS_WINDOWS:
            return False
        with self._lock:
            if not self._is_open or not self._h_midi_out:
                return False
            handle = self._h_midi_out
        try:
            res = ctypes.windll.winmm.midiOutShortMsg(handle, ctypes.c_uint32(dw_msg))
            return res == 0
        except Exception:
            return False

    def send_message(
        self,
        device_name: str = "",
        msg_type: str = "Note",
        channel: int = 1,
        number: int = 60,
        value: int = 127,
        note_off_ms: int = 120,
        quiet: bool = False,
    ) -> bool:
        """Envoie un message MIDI (Note, CC ou PC) sur le canal 1..16."""
        if not self.open_device_by_name(device_name, quiet=quiet):
            return False
        ch = max(1, min(16, int(channel))) - 1
        num = max(0, min(127, int(number)))
        val = max(0, min(127, int(value)))
        kind = (msg_type or "Note").strip().upper()

        if kind in ("CC", "CONTROL CHANGE"):
            dw_msg = (0xB0 | ch) | (num << 8) | (val << 16)
            ok = self._send_short_raw(dw_msg)
            if ok and not quiet:
                self.sig_log.emit(f"MIDI OUT -> {self._active_device_name} | CC #{num} = {val} (Ch {ch + 1})")
            return ok
        elif kind in ("PC", "PROGRAM CHANGE", "PROGRAM"):
            dw_msg = (0xC0 | ch) | (num << 8)
            ok = self._send_short_raw(dw_msg)
            if ok and not quiet:
                self.sig_log.emit(f"MIDI OUT -> {self._active_device_name} | PC #{num} (Ch {ch + 1})")
            return ok
        else:
            # Note On (+ Note Off automatique si note_off_ms > 0 ; 0 = maintien LED pour feedback contrôleur)
            dw_on = (0x90 | ch) | (num << 8) | (val << 16)
            ok = self._send_short_raw(dw_on)
            if ok:
                if not quiet:
                    self.sig_log.emit(f"MIDI OUT -> {self._active_device_name} | Note #{num} Vel {val} (Ch {ch + 1})")
                if note_off_ms > 0 and val > 0:
                    dw_off = (0x80 | ch) | (num << 8)
                    QTimer.singleShot(int(note_off_ms), lambda m=dw_off: self._send_short_raw(m))
            return ok


# ==============================================================================
# GESTIONNAIRE DE RETOUR D'ÉTAT (FEEDBACK) OSC & MIDI ÉVÉNEMENTIEL
# (ZÉRO POLLING CONTINU — ÉMISSION UNIQUEMENT SUR CHANGEMENT RÉEL + THROTTLING)
# ==============================================================================
class StateFeedbackManager:
    """Émet de façon strictement événementielle le retour d'état vers Bitfocus Companion (OSC)
    et les contrôleurs MIDI (nanoKONTROL, Launchpad, consoles) :
    - OSC : /qstack/cue/active, /qstack/cue/next, /qstack/state/playing, /qstack/state/paused,
            /qstack/state/locked, /qstack/time/remaining (plafonné à 10 Hz max pendant la lecture uniquement)
    - MIDI : synchronisation LED / CC (Note / CC) uniquement sur changement réel,
             plafonnée à ~25 Hz max (40 ms) sur les faders et layers."""

    OSC_TIME_MIN_INTERVAL = 0.10   # 10 Hz max pour /qstack/time/remaining
    MIDI_CC_MIN_INTERVAL = 0.04    # ~25 Hz max pour les faders / layers MIDI CC

    def __init__(self, network: NetworkEngine):
        self.network = network
        self._osc_cache: Dict[str, Any] = {}
        self._osc_last_time_ts: float = 0.0
        self._midi_cache: Dict[Tuple[str, int, int], int] = {}
        self._midi_cc_last_ts: Dict[Tuple[int, int], float] = {}
        self._last_cfg_sig: Optional[Tuple[Any, ...]] = None

    def reset_cache(self):
        self._osc_cache.clear()
        self._osc_last_time_ts = 0.0
        self._midi_cache.clear()
        self._midi_cc_last_ts.clear()

    def check_settings_changed(self, cfg) -> bool:
        """Réinitialise le cache dès que la cible OSC ou MIDI change afin d'envoyer un état initial propre."""
        sig = (
            bool(getattr(cfg, "osc_feedback_enabled", False)),
            str(getattr(cfg, "osc_feedback_ip", "127.0.0.1") or "").strip(),
            int(getattr(cfg, "osc_feedback_port", 53001) or 53001),
            bool(getattr(cfg, "midi_feedback_enabled", False)),
            str(getattr(cfg, "midi_feedback_device", "") or "").strip(),
            int(getattr(cfg, "midi_feedback_channel", 1) or 1),
        )
        if sig != self._last_cfg_sig:
            self._last_cfg_sig = sig
            self.reset_cache()
            return True
        return False

    def emit_osc_if_changed(self, cfg, address: str, value: Any) -> bool:
        if not bool(getattr(cfg, "osc_feedback_enabled", False)):
            return False
        ip = str(getattr(cfg, "osc_feedback_ip", "") or "").strip()
        port = int(getattr(cfg, "osc_feedback_port", 0) or 0)
        if not ip or port <= 0 or port > 65535:
            return False
        if address in self._osc_cache and self._osc_cache[address] == value:
            return False
        self._osc_cache[address] = value
        return self.network.send_osc_message(ip, port, address, value, quiet=True)

    def emit_osc_time_remaining(self, cfg, remaining_sec: float, is_playing: bool, force: bool = False) -> bool:
        """Émet /qstack/time/remaining (float secondes, ou -1.0 si durée infinie) uniquement pendant la lecture
        (limité à 10 Hz max), ou une fois sur passage en pause/arrêt (`force=True`)."""
        if not bool(getattr(cfg, "osc_feedback_enabled", False)):
            return False
        if not is_playing and not force:
            return False
        ip = str(getattr(cfg, "osc_feedback_ip", "") or "").strip()
        port = int(getattr(cfg, "osc_feedback_port", 0) or 0)
        if not ip or port <= 0 or port > 65535:
            return False

        now = time.monotonic()
        if not force and (now - self._osc_last_time_ts) < self.OSC_TIME_MIN_INTERVAL:
            return False

        qval = -1.0 if float(remaining_sec) < 0.0 else round(max(0.0, float(remaining_sec)), 1)
        addr = "/qstack/time/remaining"
        if addr in self._osc_cache and self._osc_cache[addr] == qval:
            return False
        self._osc_cache[addr] = qval
        self._osc_last_time_ts = now
        return self.network.send_osc_message(ip, port, addr, qval, quiet=True)

    def emit_midi_if_changed(
        self,
        cfg,
        msg_type: str,
        channel: int,
        number: int,
        value: int,
        *,
        throttled: bool = False,
    ) -> bool:
        if not bool(getattr(cfg, "midi_feedback_enabled", False)):
            return False
        kind = "CC" if str(msg_type or "").strip().upper() in ("CC", "CONTROL CHANGE") else "Note"
        ch = max(1, min(16, int(channel or getattr(cfg, "midi_feedback_channel", 1) or 1)))
        num = max(0, min(127, int(number)))
        val = max(0, min(127, int(value)))
        key = (kind, ch, num)
        if self._midi_cache.get(key) == val:
            return False

        now = time.monotonic()
        if throttled and val not in (0, 127):
            last_t = self._midi_cc_last_ts.get((ch, num), 0.0)
            if (now - last_t) < self.MIDI_CC_MIN_INTERVAL:
                return False

        dev = str(getattr(cfg, "midi_feedback_device", "") or "").strip()
        ok = self.network.send_midi_message(
            device_name=dev,
            msg_type=kind,
            channel=ch,
            number=num,
            value=val,
            note_off_ms=0,
            quiet=True,
        )
        if ok:
            self._midi_cache[key] = val
            if throttled:
                self._midi_cc_last_ts[(ch, num)] = now
        return ok

    def sync_transport_state(
        self,
        cfg,
        *,
        playing: bool,
        paused: bool,
        locked: bool,
        blackout: bool,
        active_label: str,
        next_label: str,
    ):
        """Synchronise les états de conduite (OSC + LEDs MIDI mappées) uniquement sur changement réel."""
        self.check_settings_changed(cfg)
        if bool(getattr(cfg, "osc_feedback_enabled", False)):
            self.emit_osc_if_changed(cfg, "/qstack/cue/active", str(active_label or ""))
            self.emit_osc_if_changed(cfg, "/qstack/cue/next", str(next_label or ""))
            self.emit_osc_if_changed(cfg, "/qstack/state/playing", 1 if playing else 0)
            self.emit_osc_if_changed(cfg, "/qstack/state/paused", 1 if paused else 0)
            self.emit_osc_if_changed(cfg, "/qstack/state/locked", 1 if locked else 0)

        if bool(getattr(cfg, "midi_feedback_enabled", False)):
            mappings = getattr(cfg, "midi_mappings", None) or {}
            def_ch = max(1, min(16, int(getattr(cfg, "midi_feedback_channel", 1) or 1)))
            led_states = {
                "go": 127 if playing else 0,
                "pause": 127 if paused else 0,
                "blackout": 127 if blackout else 0,
            }
            for action_key, led_val in led_states.items():
                m = mappings.get(action_key)
                if isinstance(m, dict) and m.get("enabled", False):
                    m_type = str(m.get("msg_type", "Note") or "Note")
                    if m_type == "PC":
                        continue
                    m_ch = int(m.get("channel", 0) or 0)
                    ch = m_ch if 1 <= m_ch <= 16 else def_ch
                    num = int(m.get("number", -1))
                    if 0 <= num <= 127:
                        self.emit_midi_if_changed(cfg, m_type, ch, num, led_val, throttled=False)

    def sync_faders_and_layers(self, cfg, *, layers: list, active_cue=None):
        """Synchronise les faders MIDI CC (Cue sélectionnée + 8 premiers Live Layers) à ~25 Hz max sur changement réel."""
        if not bool(getattr(cfg, "midi_feedback_enabled", False)):
            return
        self.check_settings_changed(cfg)
        def_ch = max(1, min(16, int(getattr(cfg, "midi_feedback_channel", 1) or 1)))
        mappings = getattr(cfg, "midi_mappings", None) or {}

        # 1. Faders de la Cue sélectionnée selon midi_mappings (volume, opacité, fade-out)
        if active_cue is not None:
            fader_vals = {
                "fader_volume": int(round(max(0.0, min(1.0, (float(getattr(active_cue, "volume_db", 0.0)) + 60.0) / 66.0)) * 127.0)),
                "fader_opacity": int(round(max(0.0, min(100.0, float(getattr(active_cue, "opacity", 100)))) * 1.27)),
                "fader_fade_out": int(round(max(0.0, min(30.0, float(getattr(active_cue, "fade_out_duration", 0.0)))) / 30.0 * 127.0)),
            }
            for action_key, cc_val in fader_vals.items():
                m = mappings.get(action_key)
                if isinstance(m, dict) and m.get("enabled", False) and str(m.get("msg_type", "CC")) == "CC":
                    m_ch = int(m.get("channel", 0) or 0)
                    ch = m_ch if 1 <= m_ch <= 16 else def_ch
                    num = int(m.get("number", -1))
                    if 0 <= num <= 127:
                        self.emit_midi_if_changed(cfg, "CC", ch, num, cc_val, throttled=True)

        # 2. Faders d'opacité (CC 0..7) et LEDs de visibilité (CC 32..39) des Live Layers (compatible nanoKONTROL)
        for idx, lyr in enumerate((layers or [])[:8]):
            op_cc = int(round(max(0.0, min(100.0, float(getattr(lyr, "opacity", 100)))) * 1.27))
            vis_cc = 127 if bool(getattr(lyr, "visible", True)) else 0
            self.emit_midi_if_changed(cfg, "CC", def_ch, idx, op_cc, throttled=True)
            self.emit_midi_if_changed(cfg, "CC", def_ch, 32 + idx, vis_cc, throttled=False)
