# -*- coding: utf-8 -*-
"""
WinStage Studio - Moteur Audio Polyphonique (WASAPI) & Séquenceur Temps Réel
- Lecture simultanée multi-pistes (.wav / .mp3) via PyQt6.QtMultimedia
- Pré-chargement en mémoire (Standby) de la Cue sélectionnée pour un départ sans latence au GO
- Gestion des Cues Audio, Vidéo (simulation & synchro Étape 1), Fade (S-Curve), OSC et Wait
- Gestion du Pre-wait avec progression temps réel, Auto-Continue, Follow
- Sécurité PANIC : 1 appui = Fade Out général 2s ; double appui = Hard Cut immédiat.
"""

import math
import os
import time
import wave
from typing import Any, Dict, List, Optional, Tuple
from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColorSpace, QImage, QImageReader, QPixmap
from PyQt6.QtMultimedia import QAudioDevice, QAudioOutput, QMediaDevices, QMediaPlayer, QVideoSink, QVideoFrame

# Autoriser le chargement d'images PNG haute résolution / 16 bits (la limite Qt6 par défaut de 128 Mo peut rejeter silencieusement de grands PNG)
try:
    QImageReader.setAllocationLimit(512)
except Exception:
    pass

from models import Cue, ProjectModel
from network_engine import NetworkEngine
from opengl_canvas import OpenGLOutputWindow, refresh_all_gl_canvases


def db_to_linear(db_val: float) -> float:
    """Convertit un volume en décibels (-60 dB à +6 dB) en gain linéaire (0.0 à 1.0)."""
    if db_val <= -59.5:
        return 0.0
    # 0 dB -> 1.0 ; +6 dB plafonné à 1.0 pour QAudioOutput, avec courbe perceptuelle fidèle
    lin = math.pow(10.0, db_val / 20.0)
    return max(0.0, min(1.0, lin))


def apply_fade_curve(t: float, curve_type: str = "S-Curve") -> float:
    """Calcule le facteur d'interpolation [0.0 .. 1.0] selon une courbe S-Curve ou Linéaire."""
    t = max(0.0, min(1.0, t))
    if curve_type == "Linear":
        return t
    # Courbe en S cubique (Smoothstep d'Hermite : 3t² - 2t³)
    return t * t * (3.0 - 2.0 * t)


def extract_waveform_peaks(file_path: str, num_buckets: int = 160) -> Tuple[List[float], float]:
    """Extrait l'enveloppe d'amplitude d'un fichier .wav (avec numpy si présent) et sa durée."""
    if file_path and os.path.exists(file_path) and file_path.lower().endswith(".wav"):
        try:
            with wave.open(file_path, "rb") as wf:
                n_channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                n_frames = wf.getnframes()
                duration = n_frames / float(framerate) if framerate > 0 else 0.0
                raw = wf.readframes(n_frames)

            import numpy as np
            dtype = np.int16 if sampwidth == 2 else np.uint8
            samples = np.frombuffer(raw, dtype=dtype).astype(np.float32)
            if sampwidth == 2:
                samples = np.abs(samples) / 32768.0
            else:
                samples = np.abs(samples - 128.0) / 128.0

            if n_channels > 1:
                samples = samples[::n_channels]

            if len(samples) >= num_buckets:
                chunk_size = len(samples) // num_buckets
                trimmed = samples[: chunk_size * num_buckets].reshape(num_buckets, chunk_size)
                peaks = np.max(trimmed, axis=1).tolist()
                # Normaliser légèrement pour un rendu visuel lisible
                max_p = max(peaks) if peaks else 1.0
                if max_p > 0:
                    peaks = [min(1.0, (p / max_p) * 0.92) for p in peaks]
                return peaks, round(duration, 2)
        except Exception:
            pass

    # Enveloppe synthétique réaliste si fichier MP3 ou chemin de démonstration
    peaks = []
    seed = sum(ord(c) for c in (file_path or "demo"))
    for i in range(num_buckets):
        env = math.sin(math.pi * (i / max(1, num_buckets - 1))) ** 0.45
        mod1 = abs(math.sin((i + seed) * 0.37))
        mod2 = abs(math.cos((i * 1.13 + seed) * 0.71))
        val = max(0.08, min(0.95, env * (0.35 + 0.65 * mod1 * mod2)))
        peaks.append(val)
    return peaks, 45.2


class ActivePlayerSlot:
    """Instance de lecteur QMediaPlayer + QAudioOutput + QVideoSink / QPixmap associée à une Cue Audio, Vidéo ou Image."""

    def __init__(self, cue: Cue, model: ProjectModel, audio_device: Optional[QAudioDevice] = None, on_frame_callback=None):
        self.cue = cue
        self.model = model
        self.on_frame_callback = on_frame_callback
        self.player = QMediaPlayer(model)
        self.audio_output = QAudioOutput(audio_device, model) if audio_device else QAudioOutput(model)
        self.player.setAudioOutput(self.audio_output)

        # Récepteur de trames vidéo (uniquement attaché pour les Cues Vidéo afin de ne pas perturber le décodeur WAV Windows)
        self.video_sink: Optional[QVideoSink] = None
        if self.cue.cue_type == "Vidéo":
            self._ensure_video_sink()

        self.current_video_image: Optional[QImage] = None
        self.static_pixmap: Optional[QPixmap] = None
        self.static_image: Optional[QImage] = None
        self.image_load_error: str = ""
        self.loaded_path: str = ""
        self.is_preloaded: bool = False
        self._disposed: bool = False

        # Mettre à jour automatiquement la durée réelle dès que le décodeur analyse le fichier
        self.player.durationChanged.connect(self._on_duration_detected)
        self.player.errorOccurred.connect(self._on_player_error)

        # Paramètres d'interpolation de fondu actif (horloge murale perf_counter, Audio dB + Opacité Visuelle 0.0..1.0)
        self.fade_active: bool = False
        self.fade_start_db: float = cue.effective_volume_db()
        self.fade_target_db: float = cue.effective_volume_db()
        self.current_visual_opacity: float = max(0.0, min(1.0, cue.opacity / 100.0))
        self.fade_start_opacity: float = self.current_visual_opacity
        self.fade_target_opacity: float = self.current_visual_opacity
        self.fade_duration: float = 0.0
        self.fade_elapsed: float = 0.0
        self.fade_start_ts: float = 0.0
        self.fade_curve: str = "S-Curve"
        self.stop_after_fade: bool = False
        self.media_overrides: Dict[str, float] = {}

    def cancel_fade(self):
        """Annule immédiatement toute rampe de fondu active sur ce slot sans altérer son niveau courant."""
        self.fade_active = False
        self.stop_after_fade = False
        self.fade_duration = 0.0
        self.fade_elapsed = 0.0
        self.fade_start_ts = 0.0

    def get_live_db(self) -> float:
        """Retourne le niveau audio réel instantané (en dB) de ce slot à l'instant T."""
        val = float(getattr(self.cue, "current_volume_db", self.cue.effective_volume_db()))
        return max(-60.0, min(6.0, val))

    def start_fade(
        self,
        start_db: float,
        target_db: float,
        start_opacity: float,
        target_opacity: float,
        duration: float,
        curve: str = "S-Curve",
        stop_after: bool = False,
        now: Optional[float] = None,
    ):
        """Démarre une nouvelle rampe de fondu en annulant proprement toute rampe précédente,
        en verrouillant les valeurs exactes de départ et l'horodatage haute précision (perf_counter)."""
        self.cancel_fade()
        ts = time.perf_counter() if now is None else float(now)
        s_db = max(-60.0, min(6.0, float(start_db)))
        t_db = max(-60.0, min(6.0, float(target_db)))
        s_op = max(0.0, min(1.0, float(start_opacity)))
        t_op = max(0.0, min(1.0, float(target_opacity)))
        dur = max(0.01, float(duration))

        self.fade_start_db = s_db
        self.fade_target_db = t_db
        self.fade_start_opacity = s_op
        self.fade_target_opacity = t_op
        self.fade_duration = dur
        self.fade_elapsed = 0.0
        self.fade_start_ts = ts
        self.fade_curve = curve or "S-Curve"
        self.stop_after_fade = bool(stop_after)
        self.fade_active = True

        # Synchroniser immédiatement les valeurs live au point de départ verrouillé
        self.cue.current_volume_db = s_db
        self.current_visual_opacity = s_op

    def shift_fade_clock(self, delta_sec: float):
        """Décale l'horloge de début du fondu après une pause afin de respecter strictement la durée configurée."""
        if self.fade_active and self.fade_start_ts > 0.0 and delta_sec > 0.0:
            self.fade_start_ts += float(delta_sec)

    def evaluate_fade(self, now: float) -> Tuple[float, float, float]:
        """Calcule (t_norm [0..1], cur_db, cur_opacity) selon l'horloge murale réelle."""
        if self.fade_start_ts > 0.0:
            elapsed = max(0.0, float(now) - self.fade_start_ts)
        else:
            elapsed = self.fade_elapsed
        self.fade_elapsed = elapsed
        t = min(1.0, elapsed / max(0.01, self.fade_duration))
        factor = apply_fade_curve(t, self.fade_curve)
        cur_db = self.fade_start_db + (self.fade_target_db - self.fade_start_db) * factor
        cur_op = max(0.0, min(1.0, self.fade_start_opacity + (self.fade_target_opacity - self.fade_start_opacity) * factor))
        return t, cur_db, cur_op

    def _ensure_video_sink(self):
        if self.video_sink is None:
            self.video_sink = QVideoSink(self.player)
            self.video_sink.videoFrameChanged.connect(self._on_video_frame_changed)
            self.player.setVideoSink(self.video_sink)

    def _on_video_frame_changed(self, frame: QVideoFrame):
        if frame.isValid():
            img = frame.toImage()
            if not img.isNull():
                self.current_video_image = img
                if self.on_frame_callback is not None:
                    self.on_frame_callback()

    def _on_duration_detected(self, duration_ms: int):
        if self._disposed or duration_ms <= 0 or self.cue.cue_type not in ("Audio", "Vidéo"):
            return
        if str(self.cue.id).startswith("__cart_pad_"):
            return
        was_dirty = self.model.is_dirty()
        dur_sec = round(duration_ms / 1000.0, 2)
        old_dur = float(self.cue.duration)
        new_trim_end = float(self.cue.trim_end)
        new_trim_start = float(self.cue.trim_start)
        if new_trim_end <= 0.0 or new_trim_end == 45.2 or new_trim_end > dur_sec:
            new_trim_end = dur_sec
        if new_trim_start >= new_trim_end:
            new_trim_start = 0.0
        new_dur = max(0.1, round(new_trim_end - new_trim_start, 2))

        # Ne déclencher aucune modification ni dirty flag si la variation de durée ne dépasse pas 0.05 s
        if abs(new_dur - old_dur) <= 0.05:
            if self.cue.media_duration <= 0.0:
                self.cue.media_duration = dur_sec
                if not was_dirty:
                    self.model.mark_clean()
            return

        self.cue.media_duration = dur_sec
        self.cue.trim_start = new_trim_start
        self.cue.trim_end = new_trim_end
        self.cue.duration = new_dur

        load_ts = float(getattr(self.model, "_last_project_load_time", 0.0))
        in_initial_load = (time.monotonic() - load_ts) < 1.5
        if in_initial_load and not was_dirty:
            self.model.notify_cue_runtime(self.cue)
            self.model.mark_clean()
            return
        self.model.notify_cue_updated(self.cue)

    def _on_player_error(self, error, error_string: str):
        if self._disposed:
            return
        if error_string:
            self.model.log(f"Erreur média ({os.path.basename(self.loaded_path)}) : {error_string}")

    def dispose(self):
        """Libère proprement toutes les ressources Qt Multimédia (QMediaPlayer, QAudioOutput, QVideoSink)."""
        if self._disposed:
            return
        self._disposed = True
        self.fade_active = False
        self.stop_after_fade = False
        self.on_frame_callback = None
        try:
            self.player.durationChanged.disconnect(self._on_duration_detected)
        except Exception:
            pass
        try:
            self.player.errorOccurred.disconnect(self._on_player_error)
        except Exception:
            pass
        if self.video_sink is not None:
            try:
                self.video_sink.videoFrameChanged.disconnect(self._on_video_frame_changed)
            except Exception:
                pass
            try:
                self.player.setVideoSink(None)
            except Exception:
                pass
            try:
                self.video_sink.deleteLater()
            except Exception:
                pass
            self.video_sink = None
        try:
            self.player.stop()
            self.player.setSource(QUrl())
            self.player.setAudioOutput(None)
        except Exception:
            pass
        try:
            if self.audio_output is not None:
                self.audio_output.deleteLater()
        except Exception:
            pass
        try:
            self.player.deleteLater()
        except Exception:
            pass
        self.current_video_image = None
        self.static_pixmap = None
        self.static_image = None
        self.image_load_error = ""
        self.loaded_path = ""
        self.is_preloaded = False

    def _load_static_image_rgba(self, abs_path: str) -> Tuple[Optional[QImage], str]:
        """Charge une image (PNG, JPG, WebP, etc.) de façon robuste via QImageReader :
        - Détection réelle du format par contenu (corrige les fichiers JPEG/WebP renommés en .png)
        - Orientation EXIF automatique + replis QImage / QPixmap / Pillow si le décodeur Qt échoue
        - Conversion stricte en Format_RGBA8888 AVANT toute normalisation ICC non destructive vers sRGB."""
        err_msg = ""
        img = QImage()

        # 1. Lecture principale via QImageReader avec détection de format par contenu
        try:
            reader = QImageReader(abs_path)
            reader.setDecideFormatFromContent(True)
            reader.setAutoTransform(True)
            img = reader.read()
            if img.isNull():
                err_msg = reader.errorString() or "Format d'image illisible ou fichier corrompu"
        except Exception as exc:
            err_msg = str(exc)

        # 2. Repli QImageReader standard + QImage direct + QPixmap
        if img.isNull():
            for loader in (
                lambda: QImageReader(abs_path).read(),
                lambda: QImage(abs_path),
                lambda: QPixmap(abs_path).toImage(),
            ):
                try:
                    cand = loader()
                    if cand is not None and not cand.isNull() and cand.width() > 0 and cand.height() > 0:
                        img = cand
                        err_msg = ""
                        break
                except Exception:
                    continue

        # 3. Repli Pillow (si disponible) pour les PNG à profil ICC / chunks atypiques rejetés par Qt/libpng
        if img.isNull():
            try:
                from PIL import Image as PilImage  # type: ignore

                with PilImage.open(abs_path) as pil_im:
                    pil_rgba = pil_im.convert("RGBA")
                    pw, ph = pil_rgba.size
                    raw = pil_rgba.tobytes("raw", "RGBA")
                    pil_qimg = QImage(raw, pw, ph, pw * 4, QImage.Format.Format_RGBA8888).copy()
                    if not pil_qimg.isNull() and pil_qimg.width() > 0 and pil_qimg.height() > 0:
                        img = pil_qimg
                        err_msg = ""
            except Exception:
                pass

        if img.isNull() or img.width() <= 0 or img.height() <= 0:
            return None, err_msg or "Format d'image illisible ou fichier corrompu"

        # 4. Convertir D'ABORD en RGBA8888 (détaché) avant toute conversion d'espace colorimétrique
        # (évite toute corruption sur PNG indexé / niveaux de gris / 16 bits / profil ICC atypique)
        if img.format() != QImage.Format.Format_RGBA8888:
            rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
        else:
            rgba = img.copy()

        if rgba.isNull() or rgba.width() <= 0 or rgba.height() <= 0:
            return None, "Conversion RGBA8888 impossible (dimensions nulles)"

        # 5. Normalisation ICC non destructive vers sRGB (uniquement si profil RGB valide et différent de sRGB)
        try:
            cs = rgba.colorSpace()
            srgb = QColorSpace(QColorSpace.NamedColorSpace.SRgb)
            if cs.isValid() and cs != srgb:
                color_model = getattr(cs, "colorModel", lambda: None)()
                rgb_model = getattr(getattr(QColorSpace, "ColorModel", None), "Rgb", None)
                if rgb_model is None or color_model == rgb_model:
                    conv = rgba.convertedToColorSpace(srgb)
                    if not conv.isNull() and conv.width() == rgba.width() and conv.height() == rgba.height():
                        if conv.format() != QImage.Format.Format_RGBA8888:
                            conv = conv.convertToFormat(QImage.Format.Format_RGBA8888)
                        if not conv.isNull():
                            rgba = conv
        except Exception:
            pass

        return rgba, ""

    def preload(self, file_path: str, trim_start_sec: float, initial_db: float):
        resolved_path = (file_path or "").strip()
        if resolved_path and not os.path.isfile(resolved_path):
            proj_dir = os.path.dirname(os.path.abspath(self.model.project_path)) if self.model.project_path else self.model.base_dir
            resolved_path = self.model.resolve_media_path(resolved_path, proj_dir)
        if not resolved_path or not os.path.isfile(resolved_path):
            self.is_preloaded = False
            if self.cue.cue_type == "Image":
                self.static_image = None
                self.static_pixmap = None
                msg = f"Fichier image introuvable : {file_path or '(vide)'}"
                if msg != self.image_load_error:
                    self.image_load_error = msg
                    self.model.log(f"⚠ {msg}")
            return
        abs_path = os.path.abspath(resolved_path)
        if self.cue.cue_type == "Image":
            if self.loaded_path != abs_path or self.static_image is None or self.static_image.isNull():
                rgba_img, err = self._load_static_image_rgba(abs_path)
                if rgba_img is None:
                    self.static_image = None
                    self.static_pixmap = None
                    self.loaded_path = ""
                    self.is_preloaded = False
                    full_err = f"Impossible de charger l'image '{os.path.basename(abs_path)}' : {err}"
                    if full_err != self.image_load_error:
                        self.image_load_error = full_err
                        self.model.log(f"⚠ {full_err}")
                    return
                self.static_image = rgba_img
                self.static_pixmap = QPixmap.fromImage(rgba_img)
                self.image_load_error = ""
                self.loaded_path = abs_path
            self.is_preloaded = True
            return

        if self.cue.cue_type == "Vidéo":
            self._ensure_video_sink()

        if self.loaded_path != abs_path:
            self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(abs_path))
            self.loaded_path = abs_path
        self.audio_output.setVolume(db_to_linear(initial_db))
        if trim_start_sec > 0:
            self.player.setPosition(int(trim_start_sec * 1000))
        else:
            self.player.setPosition(0)
        self.is_preloaded = True


class MediaEngine(QObject):
    """Moteur d'exécution polyphonique et contrôleur de conduite (GO / PANIC / Temps Restant & Chrono)."""

    sig_timecode_updated = pyqtSignal(str)
    sig_main_timer_updated = pyqtSignal(str, str, str)     # (titre_restant, valeur_restante, couleur_hex)
    sig_elapsed_timer_updated = pyqtSignal(str, str, str)  # (titre_passe, valeur_passee, couleur_hex)
    sig_next_cue_changed = pyqtSignal(str)
    sig_playing_cue_changed = pyqtSignal(str, str)         # (state: "playing"|"paused"|"prewait"|"idle", text)
    sig_panic_state = pyqtSignal(str)  # "", "FADE_OUT", "HARD_CUT"
    sig_pause_state_changed = pyqtSignal(bool)
    sig_blackout_changed = pyqtSignal(bool)
    sig_cart_pad_state_changed = pyqtSignal(int, bool, float)  # (pad_index, is_active, progress_0_to_1)
    sig_open_history_requested = pyqtSignal()
    sig_run_macro_requested = pyqtSignal(int, str, str)      # (macro_num, macro_id, source)
    sig_video_freeze_changed = pyqtSignal(bool)
    sig_output_window_toggled = pyqtSignal(int, bool)        # (output_index, is_visible)

    def __init__(self, model: ProjectModel, network: NetworkEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.network = network
        self.model._last_project_load_time = time.monotonic()

        # Pool polyphonique : indexé par cue.id + slots actifs et slots en fondu de sortie par Layer vidéo et Audio Master
        self._slots: Dict[str, ActivePlayerSlot] = {}
        self._aux_layer_slots: Dict[Tuple[str, str], ActivePlayerSlot] = {}
        self._active_layer_slots: Dict[str, ActivePlayerSlot] = {}
        self._fading_out_layer_slots: Dict[str, ActivePlayerSlot] = {}
        self._active_audio_slot: Optional[ActivePlayerSlot] = None
        self._fading_out_audio_slot: Optional[ActivePlayerSlot] = None
        self._cart_active_pads: Dict[int, Dict[str, Any]] = {}  # Pads actifs du Cartouchier (exécutés en parallèle)
        self._last_outgoing_fade_out: float = 0.0
        self._active_cues: List[Cue] = []
        self._held_layer_slots: Dict[str, ActivePlayerSlot] = {}
        self._active_dmx_fades: Dict[str, Dict[str, Any]] = {}
        self._stage_outputs: Dict[int, OpenGLOutputWindow] = {}
        self._is_paused: bool = False
        self._force_blackout: bool = False
        self._video_frozen: bool = False
        self._pending_crossfade_override: Optional[float] = None
        self._shut_down: bool = False

        # Anti-rebond GO et détection double-appui PANIC (450 ms)
        self._last_go_timestamp: float = 0.0
        self._last_panic_timestamp: float = 0.0
        self._panic_fading: bool = False
        self._pause_start_ts: float = 0.0
        self._fade_cue_start_ts: Dict[str, float] = {}

        # Chronomètre de boucle moteur (horloge haute précision)
        self._last_tick_time: float = time.perf_counter()

        # Timer haute fréquence (60 Hz / 16 ms) pour les fondus S-Curve, Pre-wait et Timecode
        self._engine_timer = QTimer(self)
        self._engine_timer.setInterval(16)
        self._engine_timer.timeout.connect(self._on_tick)
        self._engine_timer.start()

        # Connexions au modèle
        self.model.selection_changed.connect(self._on_selection_changed)
        self.model.cue_updated.connect(self._on_cue_updated)
        self.model.cue_removed.connect(self._on_cue_removed)
        self.model.cues_reordered.connect(self._on_cues_reordered)
        self.model.project_loaded.connect(self._on_project_loaded)
        self.model.settings_changed.connect(self._on_settings_changed)

        # Connexions aux commandes OSC entrantes (Consoles, Bitfocus Companion / Stream Deck)
        self.network.sig_go.connect(self.trigger_go)
        self.network.sig_pause.connect(self.trigger_pause_toggle)
        self.network.sig_stop.connect(self.trigger_stop_all)
        self.network.sig_panic.connect(self.trigger_panic)
        self.network.sig_goback.connect(self.trigger_goback)
        self.network.sig_blackout.connect(self.trigger_blackout_from_osc)
        self.network.sig_start_cue.connect(self.trigger_cue_by_number)
        self.network.sig_column_trig.connect(self.trigger_cue_by_index)
        self.network.sig_layer_opacity.connect(self.set_layer_opacity_from_osc)
        self.network.sig_cart_trig.connect(self.trigger_cart_pad)
        self.network.sig_cart_stop.connect(self.stop_all_cart_pads)

    def get_available_audio_devices(self) -> List[str]:
        """Retourne la liste des périphériques de sortie audio Windows (WASAPI)."""
        devices = ["Défaut Windows (WASAPI)"]
        try:
            for dev in QMediaDevices.audioOutputs():
                desc = dev.description()
                if desc and desc not in devices:
                    devices.append(desc)
        except Exception:
            pass
        return devices

    def _resolve_qaudio_device(self, name: str) -> Optional[QAudioDevice]:
        try:
            for dev in QMediaDevices.audioOutputs():
                if dev.description() == name:
                    return dev
            return QMediaDevices.defaultAudioOutput()
        except Exception:
            return None

    def _get_or_create_slot(self, cue: Cue) -> ActivePlayerSlot:
        slot = self._slots.get(cue.id)
        if slot is None:
            dev = self._resolve_qaudio_device(cue.audio_device)
            slot = ActivePlayerSlot(
                cue,
                self.model,
                dev,
                on_frame_callback=self._on_video_frame_ready,
            )
            self._slots[cue.id] = slot
        return slot

    def _get_or_create_aux_layer_slot(self, parent_cue: Cue, layer_name: str, cell: Dict[str, Any]) -> ActivePlayerSlot:
        """Crée ou met à jour un slot vidéo/image auxiliaire pour jouer simultanément plusieurs Layers dans une même Colonne."""
        key = (parent_cue.id, layer_name)
        slot = self._aux_layer_slots.get(key)
        cell_fp = str(cell.get("file_path", "")).strip()
        detected_type = Cue.detect_media_type(cell_fp) if cell_fp else ""
        if detected_type == "Image":
            mtype = "Image"
        else:
            mtype = str(cell.get("media_type") or detected_type or "Vidéo")
        if mtype not in ("Vidéo", "Image"):
            mtype = "Vidéo"
        proxy_cue = Cue(
            id=f"{parent_cue.id}::{layer_name}",
            num=parent_cue.num,
            name=str(cell.get("name") or parent_cue.name),
            cue_type=mtype,
            file_path=str(cell.get("file_path", "")),
            layer_name=layer_name,
            blend_mode=str(cell.get("blend_mode", "Normal")),
            opacity=int(cell.get("opacity", 100)),
            loop=bool(cell.get("loop", True)),
            hold_last_frame=bool(cell.get("hold_last_frame", True)),
            volume_db=float(cell.get("volume_db", -60.0)),
            status="Active",
        )
        if slot is None:
            dev = self._resolve_qaudio_device(parent_cue.audio_device)
            slot = ActivePlayerSlot(
                proxy_cue,
                self.model,
                dev,
                on_frame_callback=self._on_video_frame_ready,
            )
            self._aux_layer_slots[key] = slot
        else:
            slot.cue = proxy_cue
        slot.media_overrides = parent_cue.get_cell_media_overrides(layer_name)
        return slot

    @property
    def _stage_output(self) -> Optional[OpenGLOutputWindow]:
        """Alias rétrocompatible retournant la Sortie Vidéo 1 (index 0)."""
        return self._stage_outputs.get(0)

    @_stage_output.setter
    def _stage_output(self, win: Optional[OpenGLOutputWindow]):
        if win is None:
            self._stage_outputs.pop(0, None)
        else:
            self._stage_outputs[0] = win

    def get_stage_output(self, output_index: int = 0) -> Optional[OpenGLOutputWindow]:
        return self._stage_outputs.get(max(0, int(output_index)))

    def get_all_stage_outputs(self) -> List[OpenGLOutputWindow]:
        return [self._stage_outputs[k] for k in sorted(self._stage_outputs.keys()) if self._stage_outputs.get(k) is not None]

    def _on_video_frame_ready(self):
        for out in self.get_all_stage_outputs():
            if out.isVisible():
                out.gl_canvas.update()

    @staticmethod
    def _layer_matches(cue_layer: str, target_layer: str) -> bool:
        if cue_layer == target_layer:
            return True
        p1 = cue_layer.split(":")[0].strip() if ":" in cue_layer else cue_layer.strip()
        p2 = target_layer.split(":")[0].strip() if ":" in target_layer else target_layer.strip()
        return bool(p1 and p1 == p2)

    def _find_active_layer_slot(self, layer_name: str) -> Optional[ActivePlayerSlot]:
        for k, sl in self._active_layer_slots.items():
            if self._layer_matches(k, layer_name):
                return sl
        return None

    def _remove_active_layer_slot(self, layer_name: str) -> Optional[ActivePlayerSlot]:
        removed = None
        for k in list(self._active_layer_slots.keys()):
            if self._layer_matches(k, layer_name):
                sl = self._active_layer_slots.pop(k, None)
                if sl is not None:
                    removed = sl
        return removed

    def _find_fading_out_layer_slot(self, layer_name: str) -> Optional[ActivePlayerSlot]:
        for k, sl in self._fading_out_layer_slots.items():
            if self._layer_matches(k, layer_name):
                return sl
        return None

    def _remove_fading_out_layer_slot(self, layer_name: str) -> Optional[ActivePlayerSlot]:
        removed = None
        for k in list(self._fading_out_layer_slots.keys()):
            if self._layer_matches(k, layer_name):
                sl = self._fading_out_layer_slots.pop(k, None)
                if sl is not None:
                    removed = sl
        return removed

    def _find_held_layer_slot(self, layer_name: str) -> Optional[ActivePlayerSlot]:
        for k, sl in self._held_layer_slots.items():
            if self._layer_matches(k, layer_name):
                return sl
        return None

    def _remove_held_layer_slot(self, layer_name: str) -> Optional[ActivePlayerSlot]:
        removed = None
        for k in list(self._held_layer_slots.keys()):
            if self._layer_matches(k, layer_name):
                sl = self._held_layer_slots.pop(k, None)
                if sl is not None:
                    removed = sl
        return removed

    @staticmethod
    def _has_custom_trim(cue: Cue, slot: Optional[ActivePlayerSlot] = None) -> bool:
        if cue.trim_start > 0.05:
            return True
        media_dur = float(cue.media_duration or 0.0)
        if media_dur <= 0.0 and slot is not None:
            try:
                ms = slot.player.duration()
                if ms > 0:
                    media_dur = ms / 1000.0
            except Exception:
                pass
        if media_dur > 0.0 and cue.trim_end > 0.0 and cue.trim_end < (media_dur - 0.12):
            return True
        return False

    def _apply_slot_loop_policy(self, slot: ActivePlayerSlot, parent_cue: Cue):
        """Applique la politique de boucle Qt sur un slot Audio ou Vidéo actif."""
        if slot is None or slot.cue.cue_type not in ("Audio", "Vidéo"):
            return
        should_loop = bool(slot.cue.loop) and (parent_cue.next_action != "Follow")
        use_native_loop = should_loop and (not self._has_custom_trim(parent_cue, slot))
        try:
            slot.player.setLoops(QMediaPlayer.Loops.Infinite if use_native_loop else 1)
        except Exception:
            pass

    def get_visual_slots_for_layer(self, layer_name: str) -> List[ActivePlayerSlot]:
        """Retourne les slots visuels (Vidéo/Image) en cours de fondu de sortie (Crossfade) et de lecture sur ce Layer
        (y compris les médias maintenus en lecture continue '->' d'une colonne à l'autre)."""
        if self._force_blackout:
            return []
        result: List[ActivePlayerSlot] = []
        # 1. Slot sortant en cours de Fade-Out (pour le fondu enchaîné Crossfade sur le même Layer)
        for k, f_sl in self._fading_out_layer_slots.items():
            if self._layer_matches(k, layer_name) and f_sl not in result:
                result.append(f_sl)
        # 2. Slot actif entrant / en lecture sur ce Layer
        for k, sl in self._active_layer_slots.items():
            if self._layer_matches(k, layer_name) and sl not in result:
                result.append(sl)
        if not result:
            for k, held_sl in self._held_layer_slots.items():
                if self._layer_matches(k, layer_name):
                    result.append(held_sl)
        # 3. Slots visuels en superposition provenant du Cartouchier ("Cart")
        for info in self._cart_active_pads.values():
            c_sl = info.get("slot")
            c_lyr = str(info.get("layer_name") or "")
            if c_sl is not None and c_sl.cue.cue_type in ("Vidéo", "Image") and c_lyr:
                if self._layer_matches(c_lyr, layer_name) and c_sl not in result:
                    result.append(c_sl)
        return result

    def get_audio_activity_level(self) -> float:
        """Retourne le niveau d'activité audio global [0.0..1.0] pour le vumètre Audio Master."""
        if self._is_paused:
            return 0.0
        max_lvl = 0.0
        t_now = time.perf_counter()
        for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
            if aud_sl is not None and aud_sl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                lin = aud_sl.audio_output.volume()
                pulse = 0.85 + 0.15 * abs(math.sin(t_now * 9.5))
                max_lvl = max(max_lvl, min(1.0, lin * pulse))
        for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()):
            if sl.cue.cue_type == "Vidéo" and sl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                lin = sl.audio_output.volume()
                pulse = 0.85 + 0.15 * abs(math.sin(t_now * 9.5))
                max_lvl = max(max_lvl, min(1.0, lin * pulse))
        return max_lvl

    def _resolve_continued_cell_from_previous_cues(self, cue: Cue, layer_name: str) -> Tuple[Optional[Cue], Optional[Dict[str, Any]]]:
        """Si 'cue' a la continuité '->' activée sur 'layer_name' sans cellule propre,
        remonte la chaîne des Cues précédentes pour retrouver le média source du bloc étendu."""
        idx = self.model.get_index_of_cue(cue)
        if idx <= 0:
            return None, None
        k = idx - 1
        while k >= 0:
            prev_c = self.model.cues[k]
            if prev_c.is_chapter():
                k -= 1
                continue
            prev_cell = prev_c.get_cell_for_layer(layer_name)
            if prev_cell and str(prev_cell.get("file_path", "")).strip():
                return prev_c, prev_cell
            if prev_c.is_layer_continued(layer_name):
                k -= 1
                continue
            break
        return None, None

    def _refresh_stage_visual_compositor(self, title_suffix: str = ""):
        """Met à jour toutes les fenêtres de sortie OpenGL configurées et les canevas Preview/Mapping."""
        outputs = self.get_all_stage_outputs()
        if outputs:
            if self._force_blackout:
                for out in outputs:
                    out.show_blackout("Noir Régie (Blackout Actif)")
                refresh_all_gl_canvases()
                return
            visual_slots: List[ActivePlayerSlot] = []
            for lyr in reversed(self.model.layers):
                for sl in self.get_visual_slots_for_layer(lyr.name):
                    if sl not in visual_slots:
                        visual_slots.append(sl)
            for sl in list(self._fading_out_layer_slots.values()) + list(self._active_layer_slots.values()):
                if sl not in visual_slots:
                    visual_slots.append(sl)
            if visual_slots:
                if not title_suffix:
                    top_c = visual_slots[-1].cue
                    title_suffix = f"{top_c.name} ({top_c.layer_name})"
                for out in outputs:
                    out.sync_visual_slots(visual_slots, title_suffix)
            else:
                for out in outputs:
                    out.gl_canvas.update()
        refresh_all_gl_canvases()

    def preload_cue(self, cue: Optional[Cue]):
        """Pré-charge silencieusement en mémoire vive (Standby) la Cue prête pour GO
        (piste principale Audio/Vidéo/Image ET toutes ses cellules Multi-Layers) pour un déclenchement ~0 ms."""
        if cue is None or not cue.is_playable():
            return
        if cue.status == "Active":
            return

        busy_slots = (
            set(self._active_layer_slots.values())
            | set(self._fading_out_layer_slots.values())
            | set(self._held_layer_slots.values())
            | ({self._active_audio_slot} if self._active_audio_slot else set())
            | ({self._fading_out_audio_slot} if self._fading_out_audio_slot else set())
        )

        # 1. Pré-charger le média principal (Audio, Vidéo ou Image)
        if cue.cue_type in ("Audio", "Vidéo", "Image") and cue.file_path:
            slot = self._get_or_create_slot(cue)
            if slot not in busy_slots:
                slot.preload(cue.file_path, cue.trim_start, cue.effective_volume_db())

        # 2. Pré-charger les cellules visuelles Multi-Layers (Dashboard / Layers) sans perturber la scène
        if cue.cue_type in ("Vidéo", "Image") or (isinstance(cue.layer_cells, dict) and cue.layer_cells):
            for lyr in self.model.layers:
                cell = cue.get_cell_for_layer(lyr.name)
                if not cell:
                    continue
                cfp = str(cell.get("file_path", "")).strip()
                if not cfp or not os.path.exists(cfp):
                    continue
                aux_key = (cue.id, lyr.name)
                existing = self._aux_layer_slots.get(aux_key)
                if existing is not None and existing in busy_slots:
                    continue
                aux_slot = self._get_or_create_aux_layer_slot(cue, lyr.name, cell)
                if aux_slot in busy_slots:
                    continue
                base_db = float(cell.get("volume_db", cue.volume_db if cue.cue_type == "Vidéo" else 0.0))
                trim_db = float(getattr(cue, "trim_db", 0.0) or 0.0)
                eff_db = -60.0 if base_db <= -59.5 else max(-60.0, min(6.0, base_db + trim_db))
                is_primary_lyr = self._layer_matches(cue.layer_name, lyr.name)
                trim_s = float(cell.get("trim_start", cue.trim_start if is_primary_lyr else 0.0))
                aux_slot.preload(cfp, trim_s, eff_db)

    def ensure_stage_output(self, output_index: int = 0) -> OpenGLOutputWindow:
        oidx = max(0, min(5, int(output_index)))
        win = self._stage_outputs.get(oidx)
        if win is None:
            win = OpenGLOutputWindow(self.model, self, output_index=oidx)
            win.sig_visibility_changed.connect(self.sig_output_window_toggled.emit)
            self._stage_outputs[oidx] = win
        return win

    def ensure_configured_stage_outputs(self) -> List[OpenGLOutputWindow]:
        """Crée si nécessaire toutes les fenêtres de sortie configurées (1..N) et retourne leur liste."""
        count = self.model.settings.get_output_count()
        return [self.ensure_stage_output(i) for i in range(count)]

    def present_stage_output(self, output_index: int = 0) -> OpenGLOutputWindow:
        """Ouvre et met au premier plan la sortie vidéo `output_index`."""
        win = self.ensure_stage_output(output_index)
        win.apply_window_settings()
        win.present_window()
        return win

    def hide_stage_output(self, output_index: int = 0):
        """Masque la sortie vidéo `output_index` sans perdre sa configuration."""
        win = self._stage_outputs.get(max(0, int(output_index)))
        if win is not None and win.isVisible():
            win.hide()

    def exit_fullscreen_on_main_screen(self) -> bool:
        """Garde-fou Échap : quitte immédiatement le plein écran pour toute sortie vidéo affichée
        sur le même moniteur que MainWindow (ou en configuration mono-écran).
        Conserve le verrouillage plein écran pour toute sortie sur un écran externe dédié."""
        exited = False
        for out in self.get_all_stage_outputs():
            try:
                if out is not None and out.is_fullscreen_on_main_screen():
                    out.exit_fullscreen_to_windowed()
                    exited = True
            except Exception:
                pass
        return exited

    def sync_configured_outputs(self):
        """Ferme les sorties excédentaires lorsque le nombre configuré diminue et réapplique la géométrie des sorties actives."""
        count = self.model.settings.get_output_count()
        for oidx in list(self._stage_outputs.keys()):
            if oidx >= count:
                self.close_stage_output(oidx)
        for oidx, win in list(self._stage_outputs.items()):
            if win is not None:
                win.apply_window_settings()
        if self.model.settings.always_open_black_output:
            for i in range(count):
                out = self.ensure_stage_output(i)
                if not out.isVisible():
                    out.show_blackout("Sortie Régie Permanente (Noir)")
        refresh_all_gl_canvases()

    def stop_timer(self):
        """Arrête immédiatement le timer temps réel 60 Hz du moteur média."""
        try:
            if hasattr(self, "_engine_timer") and self._engine_timer is not None:
                self._engine_timer.stop()
        except Exception:
            pass

    def close_stage_output(self, output_index: Optional[int] = None):
        """Ferme et détruit proprement une sortie OpenGL spécifique ou toutes les sorties si output_index is None."""
        if output_index is None:
            keys = list(self._stage_outputs.keys())
        else:
            k = max(0, int(output_index))
            keys = [k] if k in self._stage_outputs else []
        for k in keys:
            out = self._stage_outputs.pop(k, None)
            if out is not None:
                try:
                    if hasattr(out, "shutdown"):
                        out.shutdown()
                    else:
                        if hasattr(out, "gl_canvas") and out.gl_canvas is not None:
                            if hasattr(out.gl_canvas, "_render_timer") and out.gl_canvas._render_timer is not None:
                                out.gl_canvas._render_timer.stop()
                            out.gl_canvas.cleanup_gl()
                        out.close()
                        out.deleteLater()
                except Exception:
                    pass
                self.sig_output_window_toggled.emit(k, False)

    def shutdown(self):
        """Arrête proprement et de manière idempotente tous les lecteurs multimédias et la sortie régie."""
        if self._shut_down:
            return
        self._shut_down = True
        self.stop_timer()

        # Déconnecter les signaux entrants pour éviter toute réactivation pendant la fermeture
        for sig, slot_fn in (
            (self.model.selection_changed, self._on_selection_changed),
            (self.model.cue_updated, self._on_cue_updated),
            (self.model.cue_removed, self._on_cue_removed),
            (self.model.cues_reordered, self._on_cues_reordered),
            (self.model.project_loaded, self._on_project_loaded),
            (self.model.settings_changed, self._on_settings_changed),
            (self.network.sig_go, self.trigger_go),
            (self.network.sig_pause, self.trigger_pause_toggle),
            (self.network.sig_stop, self.trigger_stop_all),
            (self.network.sig_panic, self.trigger_panic),
            (self.network.sig_goback, self.trigger_goback),
            (self.network.sig_blackout, self.trigger_blackout_from_osc),
            (self.network.sig_start_cue, self.trigger_cue_by_number),
            (self.network.sig_column_trig, self.trigger_cue_by_index),
            (self.network.sig_layer_opacity, self.set_layer_opacity_from_osc),
            (self.network.sig_cart_trig, self.trigger_cart_pad),
            (self.network.sig_cart_stop, self.stop_all_cart_pads),
        ):
            try:
                sig.disconnect(slot_fn)
            except Exception:
                pass

        # Fermer d'abord la sortie OpenGL avant de libérer les slots média
        self.close_stage_output()

        try:
            self.stop_all_cart_pads(fade_duration=0.0)
        except Exception:
            pass

        all_slots = set(
            list(self._slots.values())
            + list(self._aux_layer_slots.values())
            + list(self._active_layer_slots.values())
            + list(self._fading_out_layer_slots.values())
            + list(self._held_layer_slots.values())
        )
        if self._active_audio_slot is not None:
            all_slots.add(self._active_audio_slot)
        if self._fading_out_audio_slot is not None:
            all_slots.add(self._fading_out_audio_slot)
        for slot in all_slots:
            try:
                slot.dispose()
            except Exception:
                pass
        self._slots.clear()
        self._aux_layer_slots.clear()
        self._active_layer_slots.clear()
        self._fading_out_layer_slots.clear()
        self._held_layer_slots.clear()
        self._active_cues.clear()
        self._active_dmx_fades.clear()
        self._fade_cue_start_ts.clear()
        self._active_audio_slot = None
        self._fading_out_audio_slot = None

    def is_blackout_active(self) -> bool:
        """Retourne True si le Noir Vidéo forcé (Blackout) est actuellement actif."""
        return bool(self._force_blackout)

    def set_blackout_screen(self, enabled: bool):
        """Active ou désactive le Noir Vidéo forcé (mode Toggle) sur toutes les sorties vidéo OpenGL et Previews."""
        self._force_blackout = bool(enabled)
        if self._force_blackout:
            for out in self.ensure_configured_stage_outputs():
                out.show_blackout("Noir Régie (Blackout Actif)")
            self.model.log("⬛ NOIR VIDÉO ACTIVÉ (Cliquez à nouveau sur [🟥] pour rétablir l'image)")
        else:
            has_cart_visual = any(bool(info.get("layer_name")) for info in self._cart_active_pads.values())
            has_any_visual = bool(
                self._active_layer_slots
                or self._fading_out_layer_slots
                or self._held_layer_slots
                or has_cart_visual
            )
            if has_any_visual:
                self._refresh_stage_visual_compositor()
            else:
                for out in self.get_all_stage_outputs():
                    out.gl_canvas.update()
                    if not self.model.settings.always_open_black_output:
                        out.hide()
                    else:
                        prefix = f"Sortie {out.output_index + 1} — " if (out.output_index > 0 or self.model.settings.get_output_count() > 1) else ""
                        out.setWindowTitle(f"QStack — {prefix}Sortie Vidéo Régie (En attente)")
            self.model.log("🎬 NOIR VIDÉO DÉSACTIVÉ : Sortie vidéo rétablie")
        self.sig_blackout_changed.emit(self._force_blackout)

    def force_blackout_screen(self):
        """Bascule (Toggle ON/OFF) le Noir Vidéo forcé sur la sortie vidéo OpenGL."""
        self.set_blackout_screen(not self._force_blackout)

    def trigger_blackout_from_osc(self, mode: int = -1):
        """Commande OSC /blackout : sans argument (-1) = bascule Toggle ; 0 = OFF ; 1 = ON."""
        if mode < 0:
            self.force_blackout_screen()
        else:
            self.set_blackout_screen(bool(mode))

    def is_video_frozen(self) -> bool:
        return bool(self._video_frozen)

    def set_video_freeze(self, enabled: bool):
        """Gèle (Freeze) ou libère les lecteurs vidéo actifs tout en conservant la dernière image affichée."""
        new_state = bool(enabled)
        self._video_frozen = new_state
        for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()):
            if sl.cue.cue_type == "Vidéo":
                try:
                    if new_state:
                        if sl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                            sl.player.pause()
                    else:
                        if not self._is_paused and sl.player.playbackState() == QMediaPlayer.PlaybackState.PausedState:
                            sl.player.play()
                except Exception:
                    pass
        refresh_all_gl_canvases()
        self.sig_video_freeze_changed.emit(self._video_frozen)
        self.model.log("❄ FREEZE VIDÉO ACTIVÉ (image figée)" if self._video_frozen else "▶ FREEZE VIDÉO DÉSACTIVÉ")

    def toggle_video_freeze(self) -> bool:
        self.set_video_freeze(not self._video_frozen)
        return self._video_frozen

    def trigger_stop_all(self):
        """Commande OSC /stop : arrêt immédiat propre de toutes les Cues et pads actifs (Hard Cut direct)."""
        self._panic_fading = True
        self.trigger_panic()

    def _on_settings_changed(self):
        self.sync_configured_outputs()
        self._update_main_display_timer()

    def trigger_go(self):
        """Déclenche la Cue jouable actuellement en Standby (en sautant les séparateurs Chapitre)
        avec anti-rebond configurable et avance le curseur Standby sur la prochaine Cue jouable."""
        now = time.perf_counter()
        debounce_sec = max(0.05, self.model.settings.go_debounce_ms / 1000.0)
        if (now - self._last_go_timestamp) < debounce_sec:
            return
        self._last_go_timestamp = now
        self._panic_fading = False

        # Si le système était en Pause, relancer les cues en pause avant de poursuivre
        if self._is_paused:
            self.trigger_pause_toggle()
            return

        if not self.model.cues:
            return

        idx = self.model.selected_index
        if idx < 0 or idx >= len(self.model.cues):
            idx = 0
        playable_idx = self.model.find_next_playable_index(idx, inclusive=True)
        if playable_idx < 0:
            return

        cue = self.model.cues[playable_idx]
        self.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)

    def trigger_selected_cue(self):
        """Lance immédiatement la Cue jouable sur laquelle se trouve le curseur (ou la 1re jouable après un Chapitre)."""
        if not self.model.cues:
            return
        idx = self.model.selected_index
        if idx < 0 or idx >= len(self.model.cues):
            idx = 0
        playable_idx = self.model.find_next_playable_index(idx, inclusive=True)
        if playable_idx < 0:
            return
        cue = self.model.cues[playable_idx]
        self.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)

    def trigger_goback(self):
        """Bouton / Raccourci GO BACK : arrête la Cue en cours et relance la Cue jouable précédente (saute les Chapitres)."""
        if not self.model.cues:
            return
        now = time.perf_counter()
        if (now - self._last_go_timestamp) < 0.150:
            return
        self._last_go_timestamp = now
        self._panic_fading = False
        if self._is_paused:
            self._is_paused = False
            self._pause_start_ts = 0.0
            self.sig_pause_state_changed.emit(False)

        # Déterminer la Cue de référence (dernière Cue active ou Cue sélectionnée)
        if self._active_cues:
            ref_idx = self.model.get_index_of_cue(self._active_cues[-1])
        else:
            ref_idx = self.model.selected_index
        prev_idx = self.model.find_prev_playable_index(ref_idx, inclusive=False)
        if prev_idx < 0:
            prev_idx = self.model.find_next_playable_index(0, inclusive=True)
        if prev_idx < 0:
            return
        target_cue = self.model.cues[prev_idx]
        self.model.select_cue(prev_idx)
        self._stop_or_fade_out_previous_cues(except_cue=target_cue)
        self.model.log(f"⏮ GO BACK -> Retour et lancement de Cue {target_cue.num} ({target_cue.name})")
        self.start_cue(target_cue, advance_cursor=self.model.settings.auto_advance_on_go, is_chained=True)

    def _stop_or_fade_out_previous_cues(self, except_cue: Optional[Cue] = None, crossfade_override: Optional[float] = None):
        """Arrête immédiatement toute Cue précédente en tant que Cue active (1 seule Cue active dans la liste/matrice),
        tout en appliquant un fondu de sortie strictement calibré sur la durée Fade-Out propre de la Cue sortante
        (ou le Crossfade Dashboard / durée par défaut si Fade-Out = 0), et en maintenant sans coupure les médias continus."""
        now = time.perf_counter()
        stop_mode = self.model.settings.exclusive_stop_mode
        max_prev_fade_out = 0.0
        prev_curve = "S-Curve"
        had_prev_cue = False

        # 1. Passer immédiatement toutes les Cues précédentes en Standby (1 seule Cue active à la fois dans l'UI)
        for other in list(self._active_cues):
            if other is except_cue:
                continue
            had_prev_cue = True
            max_prev_fade_out = max(max_prev_fade_out, float(other.fade_out_duration))
            if other.fade_curve:
                prev_curve = other.fade_curve
            self._active_dmx_fades.pop(other.id, None)
            self._fade_cue_start_ts.pop(other.id, None)
            self._active_cues.remove(other)
            other.status = "Standby"
            other.pre_wait_elapsed = 0.0
            other.elapsed_time = 0.0
            self.model.notify_cue_runtime(other)

        if except_cue is None:
            for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
                if aud_sl is not None:
                    aud_sl.cancel_fade()
                    aud_sl.player.stop()
            self._active_audio_slot = None
            self._fading_out_audio_slot = None
            for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()) + list(self._held_layer_slots.values()):
                sl.cancel_fade()
                sl.player.stop()
            self._active_layer_slots.clear()
            self._fading_out_layer_slots.clear()
            self._held_layer_slots.clear()
            self._refresh_stage_visual_compositor()
            return

        # Calculer la durée de fondu de sortie STRICTEMENT depuis la Cue sortante (sans la polluer par le Fade-In entrant) :
        # priorité au Fade-Out explicite de la Cue sortante, puis au Crossfade Dashboard, puis au défaut global.
        cf_val = float(crossfade_override) if (crossfade_override is not None and crossfade_override > 0.0) else 0.0
        default_fade = float(getattr(self.model.settings, "default_cue_fade_duration", 0.0) or 0.0)
        had_any_prev_media = had_prev_cue or (self._active_audio_slot is not None) or bool(self._active_layer_slots)
        if stop_mode == "fade_out":
            if max_prev_fade_out > 0.05:
                eff_fade_out = max_prev_fade_out
            elif cf_val > 0.05:
                eff_fade_out = cf_val
            elif had_any_prev_media and default_fade > 0.05:
                eff_fade_out = default_fade
            else:
                eff_fade_out = 0.0
        else:
            eff_fade_out = 0.0
        self._last_outgoing_fade_out = eff_fade_out
        fade_curve = prev_curve or except_cue.fade_curve or "S-Curve"

        # Si la nouvelle Cue est un "Fade" pur (sans média propre), on conserve les lecteurs actifs pour que la Cue Fade les pilote
        if except_cue.cue_type == "Fade" and not except_cue.layer_cells:
            self._refresh_stage_visual_compositor()
            return

        # 2. Audio Master : fondre en sortie (ou couper si hard_cut / 0s) l'ancien son s'il n'est pas continu sur la nouvelle Cue
        if self._active_audio_slot is not None and except_cue.cue_type != "Fade":
            prev_aud_path = self._active_audio_slot.loaded_path
            new_aud_path = os.path.abspath(except_cue.file_path) if (except_cue.cue_type == "Audio" and except_cue.file_path) else ""
            same_audio = bool(
                prev_aud_path
                and new_aud_path
                and os.path.normcase(prev_aud_path) == os.path.normcase(new_aud_path)
            )
            if not same_audio:
                # Si un son encore plus ancien était déjà en train de finir son fade-out (passage rapide de cues), le stopper net
                if self._fading_out_audio_slot is not None and self._fading_out_audio_slot is not self._active_audio_slot:
                    self._fading_out_audio_slot.cancel_fade()
                    self._fading_out_audio_slot.player.stop()
                    self._fading_out_audio_slot = None

                outgoing_aud = self._active_audio_slot
                self._active_audio_slot = None
                if (
                    eff_fade_out > 0.05
                    and outgoing_aud.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                    and outgoing_aud.cue.id != except_cue.id
                ):
                    live_db = outgoing_aud.get_live_db()
                    outgoing_aud.start_fade(
                        start_db=live_db,
                        target_db=-60.0,
                        start_opacity=1.0,
                        target_opacity=0.0,
                        duration=eff_fade_out,
                        curve=fade_curve,
                        stop_after=True,
                        now=now,
                    )
                    self._fading_out_audio_slot = outgoing_aud
                else:
                    outgoing_aud.cancel_fade()
                    outgoing_aud.player.stop()

        # 3. Layers Vidéo / Image : pour chaque Layer, conserver le lecteur si continu ('->' ou même fichier),
        # sinon lancer un Fade-Out fluide (ou couper si 0s) sur l'ancien média de ce Layer (y compris s'il était figé en Freeze)
        for lyr in self.model.layers:
            prev_slot = self._find_active_layer_slot(lyr.name)
            was_held = False
            if prev_slot is None:
                prev_slot = self._find_held_layer_slot(lyr.name)
                was_held = prev_slot is not None
            if prev_slot is None:
                continue
            cell = except_cue.get_cell_for_layer(lyr.name)
            new_fpath = str(cell.get("file_path", "")).strip() if cell else ""
            is_cont = except_cue.is_layer_continued(lyr.name)
            if is_cont and not new_fpath:
                _, span_cell = self._resolve_continued_cell_from_previous_cues(except_cue, lyr.name)
                if span_cell and str(span_cell.get("file_path", "")).strip():
                    new_fpath = str(span_cell.get("file_path", "")).strip()
            prev_path = prev_slot.loaded_path or ""
            same_file = bool(
                prev_path
                and new_fpath
                and os.path.normcase(os.path.abspath(new_fpath)) == os.path.normcase(os.path.abspath(prev_path))
            )
            should_continue = bool(prev_path and (not was_held) and ((is_cont and not new_fpath) or same_file))
            if should_continue:
                # Le média est continu sur les 2 cues : on ne coupe ni ne fond sa lecture !
                prev_slot.cancel_fade()
            else:
                # Si un slot encore plus ancien finissait son fade-out sur ce même Layer (passage rapide), le stopper net
                old_fading = self._remove_fading_out_layer_slot(lyr.name)
                if old_fading is not None and old_fading is not prev_slot:
                    old_fading.cancel_fade()
                    old_fading.player.stop()

                self._remove_active_layer_slot(lyr.name)
                self._remove_held_layer_slot(lyr.name)

                # Vérifier que la nouvelle Cue n'utilise pas le même objet slot (id différent) pour permettre le Crossfade
                same_slot_key = prev_slot.cue.id == f"{except_cue.id}::{lyr.name}" or prev_slot.cue.id == except_cue.id
                if eff_fade_out > 0.05 and not same_slot_key and prev_slot.current_visual_opacity > 0.02:
                    live_db = prev_slot.get_live_db()
                    live_op = float(prev_slot.current_visual_opacity)
                    prev_slot.start_fade(
                        start_db=live_db,
                        target_db=-60.0,
                        start_opacity=live_op,
                        target_opacity=0.0,
                        duration=eff_fade_out,
                        curve=fade_curve,
                        stop_after=True,
                        now=now,
                    )
                    self._fading_out_layer_slots[lyr.name] = prev_slot
                else:
                    prev_slot.cancel_fade()
                    prev_slot.player.stop()

        # 4. Sécurité : s'assurer qu'aucun autre slot orphelin hors slots actifs et slots en fade-out ne tourne
        keep_slots = set(self._active_layer_slots.values()) | set(self._fading_out_layer_slots.values())
        if self._active_audio_slot is not None:
            keep_slots.add(self._active_audio_slot)
        if self._fading_out_audio_slot is not None:
            keep_slots.add(self._fading_out_audio_slot)
        for sl in list(self._slots.values()) + list(self._aux_layer_slots.values()):
            if sl not in keep_slots:
                sl.cancel_fade()
                sl.player.stop()

        self._refresh_stage_visual_compositor()

    def trigger_pause_toggle(self):
        """Met en pause toutes les Cues et tous les Layers actifs ou reprend la lecture là où elle s'était arrêtée."""
        if (
            not self._active_cues
            and not self._active_layer_slots
            and not self._fading_out_layer_slots
            and self._active_audio_slot is None
            and self._fading_out_audio_slot is None
        ):
            self._is_paused = False
            self._pause_start_ts = 0.0
            self.sig_pause_state_changed.emit(False)
            return

        if not self._is_paused:
            self._is_paused = True
            self._pause_start_ts = time.perf_counter()
            for cue in self._active_cues:
                cue.status = "Paused"
                self.model.notify_cue_runtime(cue)
            for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
                if aud_sl is not None:
                    aud_sl.player.pause()
            for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()):
                sl.player.pause()
            self.sig_pause_state_changed.emit(True)
            self.model.log("⏸ PAUSE : Lecture figée (cliquez sur PAUSE ou GO pour reprendre)")
        else:
            self._is_paused = False
            paused_delta = max(0.0, time.perf_counter() - self._pause_start_ts) if self._pause_start_ts > 0.0 else 0.0
            self._pause_start_ts = 0.0
            if paused_delta > 0.0:
                for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
                    if aud_sl is not None:
                        aud_sl.shift_fade_clock(paused_delta)
                for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()):
                    sl.shift_fade_clock(paused_delta)
                for cid in list(self._fade_cue_start_ts.keys()):
                    self._fade_cue_start_ts[cid] += paused_delta
                for dmx_f in self._active_dmx_fades.values():
                    if "start_ts" in dmx_f:
                        dmx_f["start_ts"] = float(dmx_f["start_ts"]) + paused_delta
            for cue in self._active_cues:
                if cue.pre_wait > 0 and cue.pre_wait_elapsed < cue.pre_wait:
                    cue.status = "Pre-Wait"
                else:
                    cue.status = "Active"
                self.model.notify_cue_runtime(cue)
            for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
                if aud_sl is not None:
                    aud_sl.player.play()
            for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()):
                if sl.cue.cue_type == "Vidéo":
                    sl.player.play()
            self.sig_pause_state_changed.emit(False)
            self.model.log("▶ REPRISE : Lecture relancée")
        self._update_main_display_timer()

    def set_layer_opacity_from_osc(self, layer_key: str, raw_opacity: float):
        """Commande OSC entrante /layer/{name}/opacity {float} :
        règle en temps réel l'opacité du Layer cible (accepte un float normalisé 0.0..1.0 ou un pourcentage 0..100)."""
        key_clean = layer_key.strip()
        target_layer = None
        for lyr in self.model.layers:
            if lyr.name.lower() == key_clean.lower():
                target_layer = lyr
                break
        if target_layer is None:
            for lyr in self.model.layers:
                short = lyr.name.split(":")[0].strip().lower()
                if short == key_clean.lower() or short == f"layer {key_clean.lower()}" or lyr.name.lower().startswith(key_clean.lower()):
                    target_layer = lyr
                    break
        if target_layer is None and key_clean.isdigit():
            idx = int(key_clean) - 1
            rev_layers = list(reversed(self.model.layers))
            if 0 <= idx < len(rev_layers):
                target_layer = rev_layers[idx]
        if target_layer is None and self.model.layers:
            target_layer = self.model.layers[-1]
        if target_layer is None:
            return

        if 0.0 <= raw_opacity <= 1.0:
            pct = int(round(raw_opacity * 100.0))
        else:
            pct = int(round(max(0.0, min(100.0, raw_opacity))))
        target_layer.opacity = max(0, min(100, pct))
        self.model.notify_layers_changed()
        if self._stage_output is not None:
            self._stage_output.gl_canvas.update()
        self.model.log(f"OSC Layer Opacity -> {target_layer.name} = {target_layer.opacity}%")

    def trigger_cue_by_number(self, cue_num: str):
        """Déclenche une Cue spécifique par son numéro (ex: via OSC /cue/4/start ou Planificateur)
        et synchronise immédiatement le curseur GO sur la prochaine Cue jouable (N+1)."""
        cue = self.model.get_cue_by_num(cue_num)
        if cue and cue.is_playable():
            self.model.log(f"OSC / Direct Trigger -> Cue {cue.num} ({cue.name})")
            self.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)

    def trigger_cue_by_index(self, index: int):
        """Déclenche une Cue ou Colonne par son index (1-based ou 0-based, ex: OSC /column/{index}/trig)."""
        idx = index - 1 if index >= 1 else index
        if 0 <= idx < len(self.model.cues):
            self.trigger_dashboard_column(idx)

    def trigger_dashboard_column(self, col_index: int, crossfade_override: Optional[float] = None, advance_cursor: Optional[bool] = None):
        """Déclenche simultanément toutes les cellules de la Colonne 'col_index' du Dashboard
        avec le temps de transition (Crossfade) global, et synchronise le curseur Standby sur N+1."""
        if not (0 <= col_index < len(self.model.cues)):
            return
        cue = self.model.cues[col_index]
        if not cue.is_playable():
            next_p = self.model.find_next_playable_index(col_index, inclusive=False)
            if next_p < 0:
                return
            col_index = next_p
            cue = self.model.cues[col_index]
        adv = self.model.settings.auto_advance_on_go if advance_cursor is None else bool(advance_cursor)
        self.model.select_cue(col_index)
        cf = crossfade_override if crossfade_override is not None else float(self.model.settings.dashboard_crossfade_sec)
        self._pending_crossfade_override = max(0.0, cf)
        try:
            self.start_cue(cue, advance_cursor=adv)
        finally:
            self._pending_crossfade_override = None

    def start_cue(self, cue: Cue, advance_cursor: bool = True, is_chained: bool = False):
        """Lance l'exécution d'une Cue jouable :
        - Met immédiatement à jour l'état actif ('EN COURS')
        - Avance automatiquement le curseur Standby ('Prochaine Cue prête pour GO') sur la 1re Cue jouable suivante (N+1)
          en ignorant les séparateurs Chapitre, et pré-charge N+1 en arrière-plan pour une latence ~0 ms."""
        if cue is None or not cue.is_playable():
            return

        cf_override = self._pending_crossfade_override
        if self._is_paused:
            self._is_paused = False
            self._pause_start_ts = 0.0
            self.sig_pause_state_changed.emit(False)

        # Stopper la Cue précédente (et fondre en sortie ses médias non continus) dès qu'une nouvelle Cue est lancée,
        # SAUF pour une Cue de type "Fade" ou une Cue chaînée simultanément via Auto-Continue / Continue.
        if cue.cue_type == "Fade" or is_chained:
            cue.pre_wait_elapsed = 0.0
            cue.elapsed_time = 0.0
            cue.current_volume_db = cue.effective_volume_db()
            if cue not in self._active_cues:
                self._active_cues.append(cue)
        else:
            self._stop_or_fade_out_previous_cues(except_cue=cue, crossfade_override=cf_override)
            cue.pre_wait_elapsed = 0.0
            cue.elapsed_time = 0.0
            cue.current_volume_db = cue.effective_volume_db()
            self._active_cues = [cue]

        # Calculer et positionner le curseur Standby AVANT l'exécution immédiate pour les Cues Macro
        # afin qu'une Macro exécutant 'goto cue X' à wait_sec=0 ne soit pas écrasée par l'avancement Standby.
        idx = self.model.get_index_of_cue(cue)
        next_idx = self.model.find_next_playable_index(idx, inclusive=False)
        if cue.cue_type == "Macro":
            if advance_cursor:
                if 0 <= next_idx < len(self.model.cues):
                    self.model.select_cue(next_idx)
                elif 0 <= idx < len(self.model.cues):
                    self.model.select_cue(idx)
            elif 0 <= idx < len(self.model.cues):
                self.model.select_cue(idx)

        if cue.pre_wait > 0.001:
            cue.status = "Pre-Wait"
            self.model.log(f"Pré-attente Cue {cue.num} : {cue.name} ({cue.pre_wait:.2f}s)")
        else:
            self._activate_cue_immediately(cue)

        self.model.notify_cue_runtime(cue)

        # Synchroniser immédiatement le curseur Standby sur la 1re Cue jouable suivante (N+1, en sautant les Chapitres)
        if cue.cue_type != "Macro":
            if advance_cursor:
                if 0 <= next_idx < len(self.model.cues):
                    self.model.select_cue(next_idx)
                    self.preload_cue(self.model.cues[next_idx])
                elif 0 <= idx < len(self.model.cues):
                    self.model.select_cue(idx)
            else:
                if 0 <= idx < len(self.model.cues):
                    self.model.select_cue(idx)
                if 0 <= next_idx < len(self.model.cues):
                    # Même sans déplacement du curseur, pré-charger silencieusement N+1 en arrière-plan
                    self.preload_cue(self.model.cues[next_idx])
        elif 0 <= next_idx < len(self.model.cues):
            self.preload_cue(self.model.cues[next_idx])
        self._emit_next_cue_label()

        # Gestion de l'Auto-Continue / Continue (en sautant les séparateurs Chapitre)
        if cue.next_action in ("Auto-Continue", "Continue"):
            if 0 <= next_idx < len(self.model.cues):
                next_cue = self.model.cues[next_idx]
                self.start_cue(next_cue, advance_cursor=advance_cursor, is_chained=True)

    def _activate_cue_immediately(self, cue: Cue, continued_seamlessly: bool = False):
        """Exécute les médias et actions de la Cue :
        - Gère Audio Master (continue si même fichier continu, sinon lance avec Fade-In)
        - Gère chaque Layer vidéo/image indépendamment (continue sans coupure si '->' ou même fichier,
          sinon lance le nouveau média avec Fade-In / Crossfade pendant que l'ancien finit son Fade-Out)."""
        cue.status = "Active"
        cue.elapsed_time = 0.0
        now_ts = time.perf_counter()
        cf_global = self._pending_crossfade_override if self._pending_crossfade_override is not None else 0.0

        # 1. GESTION DE LA PISTE AUDIO MASTER
        if cue.cue_type == "Audio" and cue.file_path:
            abs_aud = os.path.abspath(cue.file_path)
            eff_aud_db = cue.effective_volume_db()
            if (
                self._active_audio_slot is not None
                and self._active_audio_slot.loaded_path
                and os.path.normcase(self._active_audio_slot.loaded_path) == os.path.normcase(abs_aud)
                and self._active_audio_slot.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
            ):
                # Même fichier audio déjà en lecture : continuer sans redémarrer
                self._active_audio_slot.cancel_fade()
                self._active_audio_slot.cue.current_volume_db = eff_aud_db
                self._active_audio_slot.audio_output.setVolume(db_to_linear(eff_aud_db))
                self.model.log(f"➔ Continuité Audio Master : '{os.path.basename(cue.file_path)}' continue sans coupure")
            else:
                slot = self._get_or_create_slot(cue)
                slot.preload(cue.file_path, cue.trim_start, eff_aud_db)
                slot.cancel_fade()
                # Durée Fade-In STRICTEMENT respectée : Fade-In propre de la Cue, ou Crossfade Dashboard si Fade-In = 0
                eff_audio_fade = float(cue.fade_in_duration) if float(cue.fade_in_duration) > 0.05 else (cf_global if cf_global > 0.05 else 0.0)
                if eff_audio_fade > 0.05:
                    slot.start_fade(
                        start_db=-55.0,
                        target_db=eff_aud_db,
                        start_opacity=1.0,
                        target_opacity=1.0,
                        duration=eff_audio_fade,
                        curve=cue.fade_curve or "S-Curve",
                        stop_after=False,
                        now=now_ts,
                    )
                    slot.audio_output.setVolume(db_to_linear(-55.0))
                else:
                    slot.cue.current_volume_db = eff_aud_db
                    slot.audio_output.setVolume(db_to_linear(eff_aud_db))
                self._apply_slot_loop_policy(slot, cue)
                slot.player.play()
                self._active_audio_slot = slot
                self.model.log(f"🔊 Audio Master : {cue.name} ({os.path.basename(cue.file_path)})")

        # 2. GESTION DES LAYERS VIDÉO / IMAGE (UNIFIER CUE PRINCIPALE + LAYER_CELLS + CONTINUITÉ '->' + CROSSFADE)
        any_visual_active = bool(self._fading_out_layer_slots)
        last_visual_title = ""
        if not (cue.cue_type == "Fade" and not cue.layer_cells):
            # Sécurité : si une Cue Image/Vidéo a un fichier mais que son Layer cible n'existe plus dans model.layers,
            # lui réassigner automatiquement le Layer visuel valide & visible par défaut
            if cue.cue_type in ("Vidéo", "Image") and cue.file_path:
                has_matching_layer = any(cue.get_cell_for_layer(lyr.name) is not None for lyr in self.model.layers)
                if not has_matching_layer:
                    fallback_lyr = self.model.get_default_visual_layer(cue.layer_name)
                    if fallback_lyr is not None:
                        old_ln = cue.layer_name
                        cue.layer_name = fallback_lyr.name
                        self.model.log(
                            f"ℹ Cue {cue.num} : calque '{old_ln or '(vide)'}' réassigné automatiquement vers « {fallback_lyr.name} »"
                        )

            for lyr in self.model.layers:
                prev_slot = self._find_active_layer_slot(lyr.name)
                cell = cue.get_cell_for_layer(lyr.name)
                new_fpath = str(cell.get("file_path", "")).strip() if cell else ""
                is_cont = cue.is_layer_continued(lyr.name)
                span_head_cue: Optional[Cue] = None
                if is_cont and not new_fpath:
                    span_head_cue, span_cell = self._resolve_continued_cell_from_previous_cues(cue, lyr.name)
                    if span_cell and str(span_cell.get("file_path", "")).strip():
                        cell = span_cell
                        new_fpath = str(span_cell.get("file_path", "")).strip()
                prev_path = prev_slot.loaded_path if prev_slot is not None else ""
                same_file = bool(
                    prev_path
                    and new_fpath
                    and os.path.normcase(os.path.abspath(new_fpath)) == os.path.normcase(os.path.abspath(prev_path))
                )
                prev_img_ok = (
                    prev_slot is not None
                    and (
                        prev_slot.cue.cue_type != "Image"
                        or (prev_slot.static_image is not None and not prev_slot.static_image.isNull())
                    )
                )
                should_continue = bool(prev_slot is not None and prev_path and prev_img_ok and ((is_cont and not new_fpath) or same_file))

                if should_continue and prev_slot is not None:
                    # Continuer la lecture du média en cours sur ce Layer SANS couper ni redémarrer
                    prev_slot.fade_active = False
                    prev_slot.stop_after_fade = False
                    if cell and "opacity" in cell:
                        prev_slot.current_visual_opacity = max(0.0, min(1.0, int(cell.get("opacity", 100)) / 100.0))
                    elif prev_slot.current_visual_opacity <= 0.01:
                        prev_slot.current_visual_opacity = 1.0
                    if prev_slot.cue.cue_type == "Vidéo" and prev_slot.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                        prev_slot.player.play()
                    owner_for_ov = span_head_cue if span_head_cue is not None else cue
                    prev_slot.media_overrides = owner_for_ov.get_cell_media_overrides(lyr.name)
                    any_visual_active = True
                    last_visual_title = f"{cue.name} ({lyr.name} [->])"
                    self.model.log(f"➔ Continuité maintenue sur {lyr.name} : '{os.path.basename(prev_path)}' continue")
                    continue

                # Si la nouvelle Cue lance un média sur ce Layer (ou restaure un bloc '->' lors d'un saut direct)
                if cell and new_fpath:
                    self._remove_held_layer_slot(lyr.name)
                    owner_cue = span_head_cue if span_head_cue is not None else cue
                    slot = self._get_or_create_aux_layer_slot(owner_cue, lyr.name, cell)
                    slot.cancel_fade()
                    raw_vol_db = float(cell.get("volume_db", cue.volume_db if cue.cue_type == "Vidéo" else 0.0))
                    trim_db_val = float(getattr(cue, "trim_db", 0.0) or 0.0)
                    vol_db = -60.0 if raw_vol_db <= -59.5 else max(-60.0, min(6.0, raw_vol_db + trim_db_val))
                    is_primary_lyr = self._layer_matches(cue.layer_name, lyr.name)
                    trim_s = float(cell.get("trim_start", cue.trim_start if is_primary_lyr else 0.0))
                    trim_e = float(cell.get("trim_end", cue.trim_end if is_primary_lyr else 0.0))
                    slot.cue.volume_db = raw_vol_db
                    slot.cue.trim_db = trim_db_val
                    slot.cue.current_volume_db = vol_db
                    slot.cue.trim_start = trim_s
                    slot.cue.trim_end = trim_e
                    slot.cue.next_action = cue.next_action
                    slot.preload(new_fpath, trim_s, vol_db)

                    if slot.cue.cue_type == "Image" and (slot.static_image is None or slot.static_image.isNull()):
                        if not slot.image_load_error:
                            self.model.log(
                                f"⚠ Cue {cue.num} : échec de chargement de l'image '{os.path.basename(new_fpath)}' vers OpenGL"
                            )
                    if not lyr.visible or lyr.opacity <= 0:
                        self.model.log(
                            f"⚠ Cue {cue.num} : '{os.path.basename(new_fpath)}' est assigné à « {lyr.name} » "
                            f"qui est actuellement {'masqué (œil désactivé)' if not lyr.visible else 'à 0 % d’opacité'}."
                        )

                    target_op = max(0.0, min(1.0, int(cell.get("opacity", cue.opacity)) / 100.0))
                    # Durée Fade-In STRICTEMENT respectée : Fade-In propre du clip, ou Crossfade Dashboard si Fade-In = 0
                    eff_fade_in = float(cue.fade_in_duration) if float(cue.fade_in_duration) > 0.05 else (cf_global if cf_global > 0.05 else 0.0)
                    if eff_fade_in > 0.05:
                        start_db_in = -55.0 if slot.cue.cue_type == "Vidéo" else 0.0
                        slot.start_fade(
                            start_db=start_db_in,
                            target_db=vol_db,
                            start_opacity=0.0,
                            target_opacity=target_op,
                            duration=eff_fade_in,
                            curve=cue.fade_curve or "S-Curve",
                            stop_after=False,
                            now=now_ts,
                        )
                        if slot.cue.cue_type == "Vidéo":
                            slot.audio_output.setVolume(db_to_linear(-55.0))
                    else:
                        slot.cancel_fade()
                        slot.current_visual_opacity = target_op
                        slot.fade_start_opacity = target_op
                        slot.fade_target_opacity = target_op
                        slot.cue.current_volume_db = vol_db
                        if slot.cue.cue_type == "Vidéo":
                            slot.audio_output.setVolume(db_to_linear(vol_db))

                    if slot.cue.cue_type == "Vidéo" and os.path.exists(new_fpath):
                        self._apply_slot_loop_policy(slot, cue)
                        slot.player.play()

                    self._active_layer_slots[lyr.name] = slot
                    any_visual_active = True
                    last_visual_title = f"{cue.name} ({lyr.name})"
                    self.model.log(f"🎬 {os.path.basename(new_fpath)} lancé sur {lyr.name}")

        if any_visual_active:
            if self._force_blackout:
                self._force_blackout = False
                self.sig_blackout_changed.emit(False)
            self.ensure_configured_stage_outputs()
            self._refresh_stage_visual_compositor(last_visual_title)
        elif cue.cue_type == "Audio":
            beh = self.model.settings.audio_screen_behavior
            if beh == "black_screen":
                self._force_blackout = True
                self.sig_blackout_changed.emit(True)
                for out in self.ensure_configured_stage_outputs():
                    out.show_blackout(f"Audio : {cue.name} (Écran Noir)")
            elif beh == "no_window":
                if not self.model.settings.always_open_black_output:
                    for out in self.get_all_stage_outputs():
                        out.hide()
        else:
            self._refresh_stage_visual_compositor()

        # 3. GESTION DES CUES DE TYPE FADE (AUDIO ET/OU OPACITÉ VIDÉO), OSC / ART-NET & WAIT
        if cue.cue_type == "Fade":
            target = self.model.get_cue_by_id(cue.target_cue_id)
            if target is None and cue.target_cue_num:
                target = self.model.get_cue_by_num(cue.target_cue_num)

            fade_dur = max(0.05, float(cue.duration or 3.0))
            if cue.duration <= 0.0:
                cue.duration = fade_dur
            fade_audio = bool(getattr(cue, "fade_audio_enabled", True))
            fade_video = bool(getattr(cue, "fade_video_enabled", False))
            stop_target = bool(getattr(cue, "fade_stop_target", False))
            target_op_norm = max(0.0, min(1.0, float(getattr(cue, "target_opacity", 0)) / 100.0))

            # Annuler toute ancienne Cue Fade encore active ciblant la même cible (évite les rampes concurrentes)
            for other_f in list(self._active_cues):
                if other_f is cue or other_f.cue_type != "Fade":
                    continue
                same_tgt = (
                    (target is not None and (other_f.target_cue_id == target.id or other_f.target_cue_num == target.num))
                    or (target is None and not other_f.target_cue_id and not other_f.target_cue_num)
                )
                if same_tgt:
                    self._active_cues.remove(other_f)
                    self._fade_cue_start_ts.pop(other_f.id, None)
                    other_f.status = "Standby"
                    other_f.elapsed_time = 0.0
                    self.model.notify_cue_runtime(other_f)

            self._fade_cue_start_ts[cue.id] = now_ts
            affected_slots: List[ActivePlayerSlot] = []
            # 3A. Fondu Audio (Audio Master ou piste audio d'une vidéo active)
            if fade_audio:
                aud_slot = None
                if self._active_audio_slot is not None:
                    if target is None or self._active_audio_slot.cue.id == target.id:
                        aud_slot = self._active_audio_slot
                    elif target.cue_type == "Audio":
                        # Tolérer un repli uniquement si la cible est bien une Cue Audio
                        aud_slot = self._active_audio_slot
                if aud_slot is not None:
                    live_db = aud_slot.get_live_db()
                    tgt_trim = float(getattr(aud_slot.cue, "trim_db", 0.0) or 0.0)
                    raw_t_db = float(cue.target_volume_db)
                    eff_t_db = -60.0 if raw_t_db <= -59.5 else max(-60.0, min(6.0, raw_t_db + tgt_trim))
                    aud_slot.start_fade(
                        start_db=live_db,
                        target_db=eff_t_db,
                        start_opacity=aud_slot.current_visual_opacity,
                        target_opacity=aud_slot.current_visual_opacity,
                        duration=fade_dur,
                        curve=cue.fade_curve or "S-Curve",
                        stop_after=stop_target,
                        now=now_ts,
                    )
                    affected_slots.append(aud_slot)

            # 3B. Fondu Vidéo (Opacité sur Layer(s) actif(s) ou maintenu(s)) et/ou Audio d'une vidéo
            if fade_video or (fade_audio and not affected_slots):
                vis_targets: List[ActivePlayerSlot] = []
                if target is not None and target.layer_name:
                    sl = self._find_active_layer_slot(target.layer_name)
                    if sl is None:
                        held = self._remove_held_layer_slot(target.layer_name)
                        if held is not None:
                            self._active_layer_slots[target.layer_name] = held
                            sl = held
                    if sl is not None:
                        vis_targets.append(sl)
                if not vis_targets:
                    # Promouvoir les slots figés si aucun slot actif n'est trouvé afin que le fondu d'opacité s'applique
                    if not self._active_layer_slots and self._held_layer_slots:
                        for lk, hsl in list(self._held_layer_slots.items()):
                            self._active_layer_slots[lk] = hsl
                            self._held_layer_slots.pop(lk, None)
                    vis_targets = list(self._active_layer_slots.values())

                for vsl in vis_targets:
                    live_db = vsl.get_live_db()
                    live_op = float(vsl.current_visual_opacity)
                    v_parent = self._resolve_parent_cue_for_slot(vsl) or vsl.cue
                    v_trim = float(getattr(v_parent, "trim_db", 0.0) or 0.0)
                    raw_t_db = float(cue.target_volume_db)
                    eff_v_db = -60.0 if raw_t_db <= -59.5 else max(-60.0, min(6.0, raw_t_db + v_trim))
                    vsl.start_fade(
                        start_db=live_db,
                        target_db=eff_v_db if fade_audio else live_db,
                        start_opacity=live_op,
                        target_opacity=target_op_norm if fade_video else live_op,
                        duration=fade_dur,
                        curve=cue.fade_curve or "S-Curve",
                        stop_after=stop_target,
                        now=now_ts,
                    )
                    if vsl not in affected_slots:
                        affected_slots.append(vsl)

            desc_parts = []
            if fade_audio:
                desc_parts.append(f"Vol {cue.target_volume_db:+.1f} dB")
            if fade_video:
                desc_parts.append(f"Opacité {int(round(target_op_norm * 100))}%")
            t_lbl = f"Cue {target.num} ({target.name})" if target is not None else "média actif"
            self.model.log(
                f"Fade -> {t_lbl} ({' • '.join(desc_parts) or 'Aucun canal'}) en {fade_dur:.2f}s ({cue.fade_curve})"
            )

            if (not getattr(cue, "network_sends", None)) and getattr(cue, "artnet_fade_enabled", False) and cue.artnet_channel >= 1:
                dmx_ip = (target.osc_ip if (target and target.cue_type in ("OSC", "OSC/Art-Net")) else cue.osc_ip) or "127.0.0.1"
                dmx_univ = target.artnet_universe if (target and target.cue_type in ("OSC", "OSC/Art-Net")) else cue.artnet_universe
                dmx_chan = target.artnet_channel if (target and target.cue_type in ("OSC", "OSC/Art-Net")) else cue.artnet_channel
                # Annuler toute ancienne rampe DMX active sur ce même (univers, canal)
                for old_cid, old_df in list(self._active_dmx_fades.items()):
                    if int(old_df.get("universe", -1)) == int(dmx_univ) and int(old_df.get("channel", -1)) == int(dmx_chan):
                        self._active_dmx_fades.pop(old_cid, None)
                start_dmx = self.network.get_dmx_value(dmx_univ, dmx_chan)
                target_dmx = max(0, min(255, int(cue.artnet_value)))
                self._active_dmx_fades[cue.id] = {
                    "ip": dmx_ip,
                    "universe": dmx_univ,
                    "channel": dmx_chan,
                    "start_val": start_dmx,
                    "target_val": target_dmx,
                    "duration": fade_dur,
                    "start_ts": now_ts,
                    "curve": cue.fade_curve or "S-Curve",
                    "last_sent": -1,
                }
                self.model.log(
                    f"Art-Net DMX Fade démarré : Univ {dmx_univ} • Canal {dmx_chan} ({start_dmx} -> {target_dmx}) en {fade_dur:.2f}s ({cue.fade_curve})"
                )

        elif cue.cue_type in ("OSC", "OSC/Art-Net"):
            if cue.duration <= 0.0 and not any_visual_active:
                cue.duration = 0.4

        elif cue.cue_type == "Wait":
            self.model.log(f"Wait : {cue.duration:.1f}s")

        elif cue.cue_type == "Macro":
            macro_obj = self.model.resolve_macro(
                macro_num=int(getattr(cue, "macro_num", 0) or 0),
                macro_id=str(getattr(cue, "macro_id", "") or ""),
            )
            if macro_obj is not None:
                m_dur = macro_obj.total_wait_duration()
                cue.duration = max(0.35, m_dur) if (cue.duration <= 0.0 or abs(cue.duration - m_dur) < 0.05) else cue.duration
                self.sig_run_macro_requested.emit(int(macro_obj.num), str(macro_obj.id), f"Cue {cue.num}")
            else:
                self.model.log(f"⚠ Cue {cue.num} (Macro) : aucune Macro cible configurée.")
                if cue.duration <= 0.0 and not any_visual_active:
                    cue.duration = 0.35

        # 3C. Envois sortants modulaires (OSC UDP / Art-Net DMX / MIDI Out) empilables à la demande sur toute Cue
        effective_sends = cue.get_effective_network_sends()
        if effective_sends:
            for send_idx, send_cfg in enumerate(effective_sends):
                if not isinstance(send_cfg, dict) or not send_cfg.get("enabled", True):
                    continue
                proto = str(send_cfg.get("protocol", "OSC"))
                if proto == "Art-Net" and cue.cue_type == "Fade" and bool(send_cfg.get("fade_enabled", False)):
                    dmx_ip = str(send_cfg.get("ip") or cue.osc_ip or "127.0.0.1")
                    dmx_univ = max(0, int(send_cfg.get("universe", 0) or 0))
                    dmx_chan = max(1, min(512, int(send_cfg.get("channel", 1) or 1)))
                    target_dmx = max(0, min(255, int(send_cfg.get("value", 255) if send_cfg.get("value") is not None else 255)))
                    fade_dur_s = max(0.05, float(cue.duration or 3.0))
                    fade_key = f"{cue.id}::dmx::{send_idx}"
                    for old_cid, old_df in list(self._active_dmx_fades.items()):
                        if int(old_df.get("universe", -1)) == dmx_univ and int(old_df.get("channel", -1)) == dmx_chan:
                            self._active_dmx_fades.pop(old_cid, None)
                    start_dmx = self.network.get_dmx_value(dmx_univ, dmx_chan)
                    self._active_dmx_fades[fade_key] = {
                        "ip": dmx_ip,
                        "universe": dmx_univ,
                        "channel": dmx_chan,
                        "start_val": start_dmx,
                        "target_val": target_dmx,
                        "duration": fade_dur_s,
                        "start_ts": now_ts,
                        "curve": cue.fade_curve or "S-Curve",
                        "last_sent": -1,
                    }
                    self.model.log(
                        f"Art-Net DMX Fade démarré : Univ {dmx_univ} • Canal {dmx_chan} ({start_dmx} -> {target_dmx}) en {fade_dur_s:.2f}s ({cue.fade_curve})"
                    )
                else:
                    self.execute_network_send(send_cfg, fallback_cue=cue)
        elif cue.cue_type in ("OSC", "OSC/Art-Net"):
            self.network.send_osc_message(cue.osc_ip, cue.osc_port, cue.osc_address, 1)
            self.network.send_artnet_dmx(cue.osc_ip, cue.artnet_universe, cue.artnet_channel, cue.artnet_value)

        # 4. Actions simultanées historiques attachées à la Cue / Colonne (si présentes hors network_sends)
        if not getattr(cue, "network_sends", None):
            for act in cue.simultaneous_actions:
                act_type = act.get("type", "")
                if act_type in ("OSC", "OSC/Art-Net"):
                    self.network.send_osc_message(
                        act.get("ip", cue.osc_ip),
                        int(act.get("port", cue.osc_port)),
                        act.get("address", cue.osc_address),
                    )
                if act_type in ("Art-Net", "DMX", "OSC/Art-Net"):
                    self.network.send_artnet_dmx(
                        act.get("ip", cue.osc_ip),
                        int(act.get("universe", cue.artnet_universe)),
                        int(act.get("channel", cue.artnet_channel)),
                        int(act.get("value", cue.artnet_value)),
                    )
                if act_type == "MIDI":
                    self.network.send_midi_message(
                        device_name=str(act.get("device", cue.midi_out_device) or ""),
                        msg_type=str(act.get("msg_type", "Note") or "Note"),
                        channel=int(act.get("channel", 1) or 1),
                        number=int(act.get("number", 60) or 0),
                        value=int(act.get("value", 127) or 127),
                    )

    def execute_network_send(self, send_cfg: Dict[str, Any], fallback_cue: Optional[Cue] = None) -> bool:
        """Exécute immédiatement un bloc d'envoi réseau (OSC UDP, Art-Net DMX ou MIDI Out)."""
        if not isinstance(send_cfg, dict):
            return False
        proto = str(send_cfg.get("protocol", "OSC")).strip()
        if proto == "OSC":
            ip = str(send_cfg.get("ip") or (fallback_cue.osc_ip if fallback_cue else "127.0.0.1")).strip() or "127.0.0.1"
            port = max(1, min(65535, int(send_cfg.get("port", 53000) or 53000)))
            addr = str(send_cfg.get("address") or "").strip()
            if not addr:
                return False
            raw_val = str(send_cfg.get("value", "")).strip()
            arg: Any = 1
            if raw_val != "":
                try:
                    arg = int(raw_val) if raw_val.lstrip("+-").isdigit() else float(raw_val.replace(",", "."))
                except ValueError:
                    arg = raw_val
            return bool(self.network.send_osc_message(ip, port, addr, arg))
        if proto == "Art-Net":
            ip = str(send_cfg.get("ip") or (fallback_cue.osc_ip if fallback_cue else "127.0.0.1")).strip() or "127.0.0.1"
            univ = max(0, int(send_cfg.get("universe", 0) or 0))
            chan = max(1, min(512, int(send_cfg.get("channel", 1) or 1)))
            val = max(0, min(255, int(send_cfg.get("value", 255) if send_cfg.get("value") is not None else 255)))
            return bool(self.network.send_artnet_dmx(ip, univ, chan, val))
        if proto == "MIDI":
            return bool(self.network.send_midi_message(
                device_name=str(send_cfg.get("device", "") or ""),
                msg_type=str(send_cfg.get("msg_type", "Note") or "Note"),
                channel=max(1, min(16, int(send_cfg.get("channel", 1) or 1))),
                number=max(0, min(127, int(send_cfg.get("number", 60) if send_cfg.get("number") is not None else 60))),
                value=max(0, min(127, int(send_cfg.get("value", 127) if send_cfg.get("value") is not None else 127))),
            ))
        return False

    def trigger_panic(self):
        """Bouton rouge PANIC / STOP ALL (Raccourci Échap) :
        - 1 appui = Fade Out général de 2 secondes sur toutes les cues et layers actifs
        - Double appui rapide (< 450 ms ou pendant un fade out) = coupure immédiate Hard Cut."""
        now = time.perf_counter()
        is_double_press = ((now - self._last_panic_timestamp) < 0.450) or self._panic_fading
        self._last_panic_timestamp = now

        if self._is_paused:
            self._is_paused = False
            self.sig_pause_state_changed.emit(False)
            is_double_press = True  # En pause, Échap coupe immédiatement

        if is_double_press:
            # HARD CUT IMMÉDIAT
            self.stop_all_cart_pads(fade_duration=0.0)
            self._panic_fading = False
            self._force_blackout = True
            self.sig_blackout_changed.emit(True)
            self._held_layer_slots.clear()
            self._active_dmx_fades.clear()
            self._fade_cue_start_ts.clear()
            for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
                if aud_sl is not None:
                    aud_sl.cancel_fade()
                    aud_sl.player.stop()
            self._active_audio_slot = None
            self._fading_out_audio_slot = None
            for sl in list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values()):
                sl.cancel_fade()
                sl.player.stop()
            self._active_layer_slots.clear()
            self._fading_out_layer_slots.clear()
            for slot in self._slots.values():
                slot.cancel_fade()
                slot.player.stop()
            for aux_sl in self._aux_layer_slots.values():
                aux_sl.cancel_fade()
                aux_sl.player.stop()
            self._aux_layer_slots.clear()
            for out in self.get_all_stage_outputs():
                if self.model.settings.always_open_black_output or self.model.settings.black_screen_between_cues:
                    out.show_blackout("PANIC — Noir Régie")
                else:
                    out.hide()
            for cue in list(self._active_cues):
                cue.status = "Standby"
                cue.pre_wait_elapsed = 0.0
                cue.elapsed_time = 0.0
                self.model.notify_cue_runtime(cue)
            self._active_cues.clear()
            self.model.log("PANIC HARD CUT : Arrêt immédiat de toutes les cues !")
            self.sig_panic_state.emit("HARD_CUT")
            self.preload_cue(self.model.current_cue())
            self._update_main_display_timer()
        else:
            # 1 APPUI = FADE OUT GÉNÉRAL CONFIGURABLE (DÉFAUT 2 SECONDES)
            fade_dur = max(0.2, float(self.model.settings.panic_fade_duration))
            self.stop_all_cart_pads(fade_duration=fade_dur)
            self._panic_fading = True
            self._held_layer_slots.clear()
            self._active_dmx_fades.clear()
            has_any = False

            for cue in list(self._active_cues):
                has_any = True
                if cue.status == "Pre-Wait":
                    cue.status = "Standby"
                    cue.pre_wait_elapsed = 0.0
                    self._active_cues.remove(cue)
                    self.model.notify_cue_runtime(cue)
                    continue
                if cue.duration <= 0.0:
                    cue.duration = cue.elapsed_time + fade_dur
                else:
                    cue.duration = min(cue.duration, cue.elapsed_time + fade_dur)

            active_slots: List[ActivePlayerSlot] = (
                list(self._active_layer_slots.values()) + list(self._fading_out_layer_slots.values())
            )
            for aud_sl in (self._active_audio_slot, self._fading_out_audio_slot):
                if aud_sl is not None and aud_sl not in active_slots:
                    active_slots.append(aud_sl)
            for slot in active_slots:
                has_any = True
                slot.start_fade(
                    start_db=slot.get_live_db(),
                    target_db=-60.0,
                    start_opacity=slot.current_visual_opacity,
                    target_opacity=0.0,
                    duration=fade_dur,
                    curve="S-Curve",
                    stop_after=True,
                    now=now,
                )

            if has_any:
                self.model.log(f"PANIC (1 appui) : Fade Out général de {fade_dur:.1f}s en cours (Échap à nouveau = Hard Cut)")
            else:
                self.model.log("PANIC : Aucune cue active (Hard Cut prêt).")
            self.sig_panic_state.emit("FADE_OUT")

    def _on_tick(self):
        """Boucle temps réel 60 FPS mettant à jour Pre-wait, Fades S-Curve (Audio + Opacité Layers + Crossfade), Trim, Temps Restant et Chrono."""
        now = time.perf_counter()
        dt = now - self._last_tick_time
        self._last_tick_time = now
        if dt <= 0.0 or dt > 0.5:
            dt = 0.016

        # Mise à jour indépendante des pads actifs du Cartouchier ("Cart")
        if self._cart_active_pads:
            self._tick_cart_pads(dt)

        if self._is_paused:
            self._update_main_display_timer()
            return

        finished_cues: List[Tuple[Cue, bool]] = []
        visual_fade_updated = False

        # 1A. Mettre à jour le fondu de sortie (Fade-Out) de l'ancien Audio Master (horloge murale stricte)
        if self._fading_out_audio_slot is not None and self._fading_out_audio_slot.fade_active:
            f_aud = self._fading_out_audio_slot
            t, cur_db, _cur_op = f_aud.evaluate_fade(now)
            f_aud.cue.current_volume_db = cur_db
            f_aud.audio_output.setVolume(db_to_linear(cur_db))
            if t >= 1.0:
                f_aud.cancel_fade()
                f_aud.player.stop()
                self._fading_out_audio_slot = None

        # 1B. Mettre à jour le fondu sur l'Audio Master actif
        if self._active_audio_slot is not None and self._active_audio_slot.fade_active:
            sl = self._active_audio_slot
            t, cur_db, _cur_op = sl.evaluate_fade(now)
            sl.cue.current_volume_db = cur_db
            sl.audio_output.setVolume(db_to_linear(cur_db))
            if t >= 1.0:
                should_stop = sl.stop_after_fade
                sl.cancel_fade()
                if should_stop:
                    stopped_cue = sl.cue
                    sl.player.stop()
                    self._active_audio_slot = None
                    # Si la Cue Audio arrêtée par Fade n'a plus aucun slot actif, la repasser proprement en Standby
                    if stopped_cue in self._active_cues and not any(
                        self._resolve_parent_cue_for_slot(v) is stopped_cue for v in self._active_layer_slots.values()
                    ):
                        self._active_cues.remove(stopped_cue)
                        stopped_cue.status = "Standby"
                        stopped_cue.elapsed_time = 0.0
                        stopped_cue.pre_wait_elapsed = 0.0
                        self.model.notify_cue_runtime(stopped_cue)

        # 1C. Mettre à jour les fondus de sortie (Fade-Out / Crossfade) des anciens Layers vidéo/image
        for lyr_key, f_sl in list(self._fading_out_layer_slots.items()):
            if f_sl.fade_active:
                t, cur_db, cur_op = f_sl.evaluate_fade(now)
                f_sl.cue.current_volume_db = cur_db
                if f_sl.cue.cue_type == "Vidéo":
                    f_sl.audio_output.setVolume(db_to_linear(cur_db))
                f_sl.current_visual_opacity = cur_op
                visual_fade_updated = True
                if t >= 1.0:
                    f_sl.cancel_fade()
                    f_sl.player.stop()
                    self._fading_out_layer_slots.pop(lyr_key, None)

        # 1D. Mettre à jour les fondus d'entrée (Fade-In) ou de fin sur chaque Layer vidéo/image actif
        for lyr_key, sl in list(self._active_layer_slots.items()):
            if sl.fade_active:
                t, cur_db, cur_op = sl.evaluate_fade(now)
                sl.cue.current_volume_db = cur_db
                if sl.cue.cue_type == "Vidéo":
                    sl.audio_output.setVolume(db_to_linear(cur_db))
                sl.current_visual_opacity = cur_op
                visual_fade_updated = True
                if t >= 1.0:
                    should_stop = sl.stop_after_fade
                    sl.cancel_fade()
                    if should_stop:
                        stopped_parent = self._resolve_parent_cue_for_slot(sl)
                        sl.player.stop()
                        self._active_layer_slots.pop(lyr_key, None)
                        if (
                            stopped_parent is not None
                            and stopped_parent in self._active_cues
                            and (self._active_audio_slot is None or self._active_audio_slot.cue.id != stopped_parent.id)
                            and not any(
                                self._resolve_parent_cue_for_slot(v) is stopped_parent
                                for v in self._active_layer_slots.values()
                            )
                        ):
                            self._active_cues.remove(stopped_parent)
                            stopped_parent.status = "Standby"
                            stopped_parent.elapsed_time = 0.0
                            stopped_parent.pre_wait_elapsed = 0.0
                            self.model.notify_cue_runtime(stopped_parent)

        # 2. Mettre à jour la Cue active
        for cue in list(self._active_cues):
            if cue.status == "Pre-Wait":
                cue.pre_wait_elapsed += dt
                if cue.pre_wait_elapsed >= cue.pre_wait:
                    cue.pre_wait_elapsed = cue.pre_wait
                    self._activate_cue_immediately(cue)
                self.model.notify_cue_runtime(cue)
                continue

            if cue.status == "Active":
                if cue.cue_type == "Fade" and cue.id in self._fade_cue_start_ts:
                    cue.elapsed_time = max(0.0, now - self._fade_cue_start_ts[cue.id])
                else:
                    cue.elapsed_time += dt
                if self._active_audio_slot is not None and self._active_audio_slot.cue.id == cue.id:
                    cue.current_volume_db = self._active_audio_slot.cue.current_volume_db

                # Synchroniser elapsed_time sur la position réelle du lecteur QMediaPlayer (évite toute dérive après scrubbing / boucle)
                primary_media_slot: Optional[ActivePlayerSlot] = None
                primary_trim_s = float(cue.trim_start or 0.0)
                if (
                    cue.cue_type == "Audio"
                    and self._active_audio_slot is not None
                    and self._active_audio_slot.cue.id == cue.id
                ):
                    primary_media_slot = self._active_audio_slot
                elif cue.cue_type == "Vidéo":
                    cand_v = self._find_active_layer_slot(cue.layer_name)
                    if cand_v is not None and cand_v.cue.cue_type == "Vidéo":
                        primary_media_slot = cand_v
                        primary_trim_s = float(cand_v.cue.trim_start or cue.trim_start or 0.0)
                    else:
                        for v_sl in self._active_layer_slots.values():
                            if v_sl.cue.cue_type == "Vidéo" and v_sl.cue.id.split("::")[0] == cue.id:
                                primary_media_slot = v_sl
                                primary_trim_s = float(v_sl.cue.trim_start or 0.0)
                                break

                if (
                    primary_media_slot is not None
                    and primary_media_slot.player.duration() > 0
                    and primary_media_slot.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                ):
                    p_ms = primary_media_slot.player.position()
                    if p_ms > 0:
                        cue.elapsed_time = max(0.0, (p_ms / 1000.0) - primary_trim_s)

                # Mise à jour progressive des fondus Art-Net DMX (OpDMX 0x5000 UDP 6454) calée sur horloge murale
                dmx_fade = self._active_dmx_fades.get(cue.id)
                if dmx_fade is not None:
                    dmx_elapsed = max(0.0, now - float(dmx_fade.get("start_ts", now))) if "start_ts" in dmx_fade else cue.elapsed_time
                    t_dmx = min(1.0, dmx_elapsed / max(0.01, float(dmx_fade["duration"])))
                    f_dmx = apply_fade_curve(t_dmx, str(dmx_fade.get("curve", "S-Curve")))
                    start_v = int(dmx_fade["start_val"])
                    target_v = int(dmx_fade["target_val"])
                    cur_dmx = max(0, min(255, int(round(start_v + (target_v - start_v) * f_dmx))))
                    if cur_dmx != dmx_fade.get("last_sent", -1) or t_dmx >= 1.0:
                        dmx_fade["last_sent"] = cur_dmx
                        self.network.send_artnet_dmx(
                            str(dmx_fade["ip"]),
                            int(dmx_fade["universe"]),
                            int(dmx_fade["channel"]),
                            cur_dmx,
                            quiet=True,
                        )
                    if t_dmx >= 1.0:
                        self.model.log(
                            f"Art-Net DMX Fade terminé : Univ {dmx_fade['universe']} • Canal {dmx_fade['channel']} = {target_v}"
                        )
                        self._active_dmx_fades.pop(cue.id, None)

                effective_dur = self._get_effective_duration(cue)
                if effective_dur <= 0.0 and primary_media_slot is not None and primary_media_slot.player.duration() > 0:
                    effective_dur = max(0.1, (primary_media_slot.player.duration() / 1000.0) - primary_trim_s)

                is_loop_audio = bool(cue.cue_type == "Audio" and cue.loop and cue.next_action != "Follow")
                # Déclenchement automatique du Fade-Out en fin de Cue (pour les pistes Audio ou Vidéo sans boucle ni Freeze)
                if cue.cue_type not in ("Fade", "OSC", "OSC/Art-Net", "Wait", "Macro") and effective_dur > 0 and cue.fade_out_duration > 0.05:
                    rem_time = effective_dur - cue.elapsed_time
                    if 0.0 < rem_time <= cue.fade_out_duration:
                        if (
                            self._active_audio_slot is not None
                            and self._active_audio_slot.cue.id == cue.id
                            and not self._active_audio_slot.fade_active
                            and not self._active_audio_slot.stop_after_fade
                            and not is_loop_audio
                        ):
                            sl = self._active_audio_slot
                            sl.start_fade(
                                start_db=sl.get_live_db(),
                                target_db=-60.0,
                                start_opacity=sl.current_visual_opacity,
                                target_opacity=0.0,
                                duration=max(0.05, rem_time),
                                curve=cue.fade_curve or "S-Curve",
                                stop_after=True,
                                now=now,
                            )
                        for sl in self._active_layer_slots.values():
                            if self._resolve_parent_cue_for_slot(sl) is not cue:
                                continue
                            hold_visual = bool(sl.cue.hold_last_frame) and (cue.next_action != "Follow")
                            if not sl.cue.loop and not hold_visual and not sl.fade_active and not sl.stop_after_fade:
                                sl.start_fade(
                                    start_db=sl.get_live_db(),
                                    target_db=-60.0,
                                    start_opacity=sl.current_visual_opacity,
                                    target_opacity=0.0,
                                    duration=max(0.05, rem_time),
                                    curve=cue.fade_curve or "S-Curve",
                                    stop_after=True,
                                    now=now,
                                )

                # Détection de fin naturelle du média (temps écoulé ou EndOfMedia / StoppedState du lecteur Qt)
                player_ended = False
                if primary_media_slot is not None and primary_media_slot.player.duration() > 0 and not primary_media_slot.fade_active:
                    m_st = primary_media_slot.player.mediaStatus()
                    p_st = primary_media_slot.player.playbackState()
                    if m_st == QMediaPlayer.MediaStatus.EndOfMedia:
                        player_ended = True
                    elif cue.elapsed_time > 0.25 and p_st == QMediaPlayer.PlaybackState.StoppedState:
                        player_ended = True

                reached_end = (effective_dur > 0 and cue.elapsed_time >= effective_dur) or player_ended

                if reached_end:
                    if self._panic_fading or cue.next_action == "Follow":
                        finished_cues.append((cue, not self._panic_fading))
                    else:
                        # 1. Mode BOUCLE (Audio ou Vidéo) : reboucler proprement sur trim_start sans couper
                        looped_any = False
                        if is_loop_audio and self._active_audio_slot is not None and not self._active_audio_slot.stop_after_fade:
                            aud_sl = self._active_audio_slot
                            aud_sl.player.setPosition(int(max(0.0, cue.trim_start) * 1000))
                            aud_sl.player.play()
                            cue.elapsed_time = 0.0
                            looped_any = True
                        for lyr_k, sl in list(self._active_layer_slots.items()):
                            if sl.cue.cue_type == "Vidéo" and sl.cue.loop and not sl.stop_after_fade:
                                v_trim = float(sl.cue.trim_start or 0.0)
                                p_st = sl.player.playbackState()
                                if (
                                    p_st != QMediaPlayer.PlaybackState.PlayingState
                                    or self._has_custom_trim(cue, sl)
                                    or sl.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia
                                ):
                                    sl.player.setPosition(int(max(0.0, v_trim) * 1000))
                                    sl.player.play()
                                cue.elapsed_time = 0.0
                                looped_any = True

                        if looped_any:
                            self.model.notify_cue_runtime(cue)
                            continue

                        # 2. Mode FREEZE (Vidéo non bouclée avec hold_last_frame) : figer sur la dernière image dans _held_layer_slots
                        froze_any = False
                        for lyr_k, sl in list(self._active_layer_slots.items()):
                            if sl.cue.cue_type == "Vidéo" and not sl.cue.loop and sl.cue.hold_last_frame and not sl.stop_after_fade:
                                sl.fade_active = False
                                sl.stop_after_fade = False
                                try:
                                    sl.player.pause()
                                except Exception:
                                    pass
                                self._held_layer_slots[lyr_k] = sl
                                self._active_layer_slots.pop(lyr_k, None)
                                froze_any = True

                        if froze_any:
                            visual_fade_updated = True
                            if self._stage_outputs:
                                self._refresh_stage_visual_compositor()

                        has_sustained_visual = any(
                            (sl.cue.cue_type == "Image" or sl.cue.loop or sl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
                            and not sl.stop_after_fade
                            for sl in self._active_layer_slots.values()
                        )
                        if not has_sustained_visual:
                            finished_cues.append((cue, False))
                        else:
                            self.model.notify_cue_runtime(cue)
                else:
                    self.model.notify_cue_runtime(cue)

        if visual_fade_updated:
            for out in self.get_all_stage_outputs():
                out.gl_canvas.update()
            refresh_all_gl_canvases()

        for cue, allow_follow in finished_cues:
            self._active_dmx_fades.pop(cue.id, None)
            self._fade_cue_start_ts.pop(cue.id, None)
            if cue in self._active_cues:
                self._active_cues.remove(cue)
            cue.status = "Standby"
            cue.pre_wait_elapsed = 0.0
            cue.elapsed_time = 0.0
            self.model.notify_cue_runtime(cue)

            if allow_follow and cue.next_action == "Follow":
                idx = self.model.get_index_of_cue(cue)
                next_idx = self.model.find_next_playable_index(idx, inclusive=False)
                if 0 <= next_idx < len(self.model.cues):
                    self.start_cue(
                        self.model.cues[next_idx],
                        advance_cursor=self.model.settings.auto_advance_on_go,
                        is_chained=True,
                    )
            elif cue.cue_type != "Fade" and (not allow_follow or not self._active_cues):
                # Si aucune Cue suivante n'est enchaînée en Follow (hors fin de Cue Fade), arrêter les lecteurs non maintenus
                if self._active_audio_slot is not None:
                    self._active_audio_slot.fade_active = False
                    self._active_audio_slot.player.stop()
                    self._active_audio_slot = None
                for lyr_key, sl in list(self._active_layer_slots.items()):
                    if self._panic_fading or sl.stop_after_fade or (sl.cue.cue_type != "Image" and not sl.cue.loop):
                        sl.fade_active = False
                        sl.player.stop()
                        self._active_layer_slots.pop(lyr_key, None)
                if self._stage_outputs:
                    self._refresh_stage_visual_compositor()
                else:
                    refresh_all_gl_canvases()

        if not self._active_cues and self._panic_fading:
            self._panic_fading = False
            self.sig_panic_state.emit("")

        self._update_main_display_timer()

    # --------------------------------------------------------------------------
    # ÉTAT MOTEUR AUDIO & EXÉCUTION PARALLÈLE DU CARTOUCHIER ("CART")
    # --------------------------------------------------------------------------
    def get_audio_engine_status(self) -> Tuple[str, bool]:
        """Retourne (libellé court, est_actif) de l'état réel du moteur audio WASAPI / QtMultimedia."""
        active_audio = 0
        if self._active_audio_slot is not None and self._active_audio_slot.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            active_audio += 1
        for sl in self._active_layer_slots.values():
            if sl.cue.cue_type == "Vidéo" and sl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                active_audio += 1
        for info in self._cart_active_pads.values():
            csl = info.get("slot")
            if csl is not None and csl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                active_audio += 1
        if self._is_paused:
            return "Audio : Pause", True
        if active_audio > 0:
            return f"Audio : Actif ({active_audio})", True
        return "Audio : Prêt (WASAPI)", False

    def is_cart_pad_active(self, pad_index: int) -> bool:
        pad = self.model.get_cart_pad(pad_index)
        if pad.action_type == "blackout":
            return bool(self._force_blackout)
        return int(pad_index) in self._cart_active_pads

    def remap_cart_pad_indices(self, src_index: int, dst_index: int):
        """Met à jour les index des pads actifs en lecture lors d'un déplacement ou échange par glisser-déposer
        sans jamais interrompre la lecture audio/vidéo parallèle."""
        src = int(src_index)
        dst = int(dst_index)
        if src == dst:
            return
        src_info = self._cart_active_pads.pop(src, None)
        dst_info = self._cart_active_pads.pop(dst, None)
        if src_info is not None:
            sl = src_info.get("slot")
            if sl is not None and getattr(sl, "cue", None) is not None:
                sl.cue.id = f"__cart_pad_{dst}__"
                sl.cue.num = f"C{dst + 1}"
            self._cart_active_pads[dst] = src_info
        if dst_info is not None:
            sl = dst_info.get("slot")
            if sl is not None and getattr(sl, "cue", None) is not None:
                sl.cue.id = f"__cart_pad_{src}__"
                sl.cue.num = f"C{src + 1}"
            self._cart_active_pads[src] = dst_info

    def trigger_cart_pad(self, pad_index: int):
        """Déclenche un pad du Cartouchier en parallèle de la conduite principale sans jamais déplacer
        le curseur GO ni interrompre la Cue active. Un second clic sur un pad actif l'arrête immédiatement."""
        idx = int(pad_index)
        pad = self.model.get_cart_pad(idx)
        if pad.is_empty():
            return

        # Action Blackout Vidéo (Mode Toggle synchronisé)
        if pad.action_type == "blackout":
            self.force_blackout_screen()
            self.sig_cart_pad_state_changed.emit(idx, bool(self._force_blackout), 1.0 if self._force_blackout else 0.0)
            self.model.log(f"🎛 Cart #{idx + 1} ({pad.label or 'Blackout'}) : {'NOIR ACTIF' if self._force_blackout else 'Noir retiré'}")
            return

        # Action Retour en arrière (Annuler — Ctrl+Z)
        if pad.action_type == "undo":
            self.model.undo()
            self._cart_active_pads[idx] = {
                "slot": None,
                "kind": "pulse",
                "layer_name": "",
                "elapsed": 0.0,
                "duration": 0.45,
                "loop": False,
                "fade_out_only": False,
            }
            self.sig_cart_pad_state_changed.emit(idx, True, 0.1)
            self.model.log(f"🎛 Cart #{idx + 1} ({pad.label or 'Annuler'}) : Retour en arrière exécuté")
            return

        # Action Ouvrir l'Historique des actions
        if pad.action_type == "history":
            self.sig_open_history_requested.emit()
            self._cart_active_pads[idx] = {
                "slot": None,
                "kind": "pulse",
                "layer_name": "",
                "elapsed": 0.0,
                "duration": 0.45,
                "loop": False,
                "fade_out_only": False,
            }
            self.sig_cart_pad_state_changed.emit(idx, True, 0.1)
            self.model.log(f"🎛 Cart #{idx + 1} ({pad.label or 'Historique'}) : Ouverture de l'historique des actions")
            return

        # Action Macro (exécution parallèle immédiate sans déplacer GO)
        if pad.action_type == "macro":
            macro_obj = self.model.resolve_macro(
                macro_num=int(getattr(pad, "macro_num", 0) or 0),
                macro_id=str(getattr(pad, "macro_id", "") or ""),
            )
            pulse_dur = max(0.55, (macro_obj.total_wait_duration() + 0.35) if macro_obj is not None else 0.55)
            self.sig_run_macro_requested.emit(
                int(getattr(pad, "macro_num", 0) or 0),
                str(getattr(pad, "macro_id", "") or ""),
                f"Cart #{idx + 1}",
            )
            self._cart_active_pads[idx] = {
                "slot": None,
                "kind": "pulse",
                "layer_name": "",
                "elapsed": 0.0,
                "duration": pulse_dur,
                "loop": False,
                "fade_out_only": False,
            }
            self.sig_cart_pad_state_changed.emit(idx, True, 0.08)
            return

        # Second clic sur un pad déjà actif -> arrêt immédiat de ce pad uniquement
        if idx in self._cart_active_pads:
            self.stop_cart_pad(idx)
            return

        # Action OSC directe
        if pad.action_type == "osc":
            self.network.send_osc_message(pad.osc_ip, int(pad.osc_port), pad.osc_address, 1)
            self._cart_active_pads[idx] = {
                "slot": None,
                "kind": "pulse",
                "layer_name": "",
                "elapsed": 0.0,
                "duration": 0.75,
                "loop": False,
                "fade_out_only": False,
            }
            self.sig_cart_pad_state_changed.emit(idx, True, 0.05)
            self.model.log(f"🎛 Cart #{idx + 1} (OSC) : {pad.osc_address} -> {pad.osc_ip}:{pad.osc_port}")
            return

        # Action Art-Net DMX directe
        if pad.action_type == "artnet":
            self.network.send_artnet_dmx(
                pad.osc_ip,
                int(pad.artnet_universe),
                int(pad.artnet_channel),
                int(pad.artnet_value),
            )
            self._cart_active_pads[idx] = {
                "slot": None,
                "kind": "pulse",
                "layer_name": "",
                "elapsed": 0.0,
                "duration": 0.75,
                "loop": False,
                "fade_out_only": False,
            }
            self.sig_cart_pad_state_changed.emit(idx, True, 0.05)
            self.model.log(
                f"🎛 Cart #{idx + 1} (DMX) : Univ {pad.artnet_universe} Ch {pad.artnet_channel} = {pad.artnet_value}"
            )
            return

        # Résolution vers média ou Cue existante (en lecture parallèle dédiée)
        fpath = ""
        mtype = ""
        vol_db = float(pad.volume_db)
        layer_name = pad.layer_name or (self.model.layers[0].name if self.model.layers else "Layer 1: Cyclo Fond")
        loop_flag = bool(pad.loop)
        trim_s = 0.0
        est_dur = 0.0
        label_name = pad.label or f"Pad {idx + 1}"

        if pad.action_type == "cue":
            linked_cue = next((c for c in self.model.cues if c.id == pad.cue_id), None)
            if linked_cue is None:
                self.model.log(f"⚠ Cart #{idx + 1} : Cue liée introuvable.")
                return
            label_name = pad.label or linked_cue.name
            if linked_cue.cue_type in ("OSC", "OSC/Art-Net"):
                self.network.send_osc_message(linked_cue.osc_ip, linked_cue.osc_port, linked_cue.osc_address, 1)
                self._cart_active_pads[idx] = {
                    "slot": None,
                    "kind": "pulse",
                    "layer_name": "",
                    "elapsed": 0.0,
                    "duration": 0.75,
                    "loop": False,
                    "fade_out_only": False,
                }
                self.sig_cart_pad_state_changed.emit(idx, True, 0.05)
                self.model.log(f"🎛 Cart #{idx + 1} (Cue {linked_cue.num} OSC) : {label_name}")
                return
            if linked_cue.cue_type == "Chapitre":
                return
            if linked_cue.cue_type == "Macro":
                macro_obj = self.model.resolve_macro(
                    macro_num=int(getattr(linked_cue, "macro_num", 0) or 0),
                    macro_id=str(getattr(linked_cue, "macro_id", "") or ""),
                )
                pulse_dur = max(0.55, (macro_obj.total_wait_duration() + 0.35) if macro_obj is not None else 0.55)
                self.sig_run_macro_requested.emit(
                    int(getattr(linked_cue, "macro_num", 0) or 0),
                    str(getattr(linked_cue, "macro_id", "") or ""),
                    f"Cart #{idx + 1} (Cue {linked_cue.num})",
                )
                self._cart_active_pads[idx] = {
                    "slot": None,
                    "kind": "pulse",
                    "layer_name": "",
                    "elapsed": 0.0,
                    "duration": pulse_dur,
                    "loop": False,
                    "fade_out_only": False,
                }
                self.sig_cart_pad_state_changed.emit(idx, True, 0.08)
                return
            if linked_cue.cue_type == "Wait":
                est_dur = max(0.5, float(linked_cue.duration))
                self._cart_active_pads[idx] = {
                    "slot": None,
                    "kind": "timer",
                    "layer_name": "",
                    "elapsed": 0.0,
                    "duration": est_dur,
                    "loop": False,
                    "fade_out_only": False,
                }
                self.sig_cart_pad_state_changed.emit(idx, True, 0.01)
                self.model.log(f"🎛 Cart #{idx + 1} (Wait {est_dur:.1f}s) : {label_name}")
                return
            fpath = linked_cue.file_path
            mtype = linked_cue.cue_type if linked_cue.cue_type in ("Audio", "Vidéo", "Image") else Cue.detect_media_type(fpath)
            vol_db = float(linked_cue.effective_volume_db())
            layer_name = linked_cue.layer_name or layer_name
            loop_flag = bool(linked_cue.loop)
            trim_s = float(linked_cue.trim_start)
            est_dur = self._get_effective_duration(linked_cue)
        elif pad.action_type == "media":
            fpath = str(pad.file_path or "").strip()
            mtype = pad.media_type if pad.media_type in ("Audio", "Vidéo", "Image") else Cue.detect_media_type(fpath)

        if not fpath or not os.path.isfile(fpath):
            self.model.log(f"⚠ Cart #{idx + 1} ({label_name}) : fichier média introuvable ({fpath or 'vide'}).")
            return

        if mtype in ("Vidéo", "Image"):
            resolved_lyr = self.model.get_default_visual_layer(layer_name)
            if resolved_lyr is not None:
                layer_name = resolved_lyr.name

        proxy_cue = Cue(
            id=f"__cart_pad_{idx}__",
            num=f"C{idx + 1}",
            name=label_name,
            cue_type=mtype,
            file_path=fpath,
            volume_db=vol_db,
            current_volume_db=vol_db,
            layer_name=layer_name,
            blend_mode="Normal",
            opacity=100,
            loop=loop_flag,
            trim_start=trim_s,
            duration=est_dur,
            audio_device=self.model.settings.default_audio_device,
        )
        dev = self._resolve_qaudio_device(proxy_cue.audio_device)
        slot = ActivePlayerSlot(
            proxy_cue,
            self.model,
            dev,
            on_frame_callback=self._on_video_frame_ready,
        )
        slot.preload(fpath, trim_s, vol_db)
        slot.current_visual_opacity = 1.0
        slot.fade_active = False
        slot.stop_after_fade = False
        if mtype in ("Audio", "Vidéo"):
            slot.player.play()

        self._cart_active_pads[idx] = {
            "slot": slot,
            "kind": mtype,
            "layer_name": layer_name if mtype in ("Vidéo", "Image") else "",
            "elapsed": 0.0,
            "duration": est_dur,
            "loop": loop_flag,
            "fade_out_only": False,
        }
        if mtype in ("Vidéo", "Image"):
            if self._force_blackout:
                self._force_blackout = False
                self.sig_blackout_changed.emit(False)
            self.ensure_configured_stage_outputs()
            self._refresh_stage_visual_compositor(f"Cart #{idx + 1} — {label_name}")
        self.sig_cart_pad_state_changed.emit(idx, True, 0.02)
        self.model.log(f"🎛 Cart #{idx + 1} lancé en parallèle : {label_name} [{mtype}]")

    def stop_cart_pad(self, pad_index: int):
        """Arrête proprement un pad actif du Cartouchier sans impacter la conduite principale."""
        idx = int(pad_index)
        info = self._cart_active_pads.pop(idx, None)
        if info is None:
            self.sig_cart_pad_state_changed.emit(idx, False, 0.0)
            return
        slot = info.get("slot")
        was_visual = bool(info.get("layer_name"))
        if slot is not None:
            try:
                slot.dispose()
            except Exception:
                pass
        if was_visual:
            self._refresh_stage_visual_compositor()
        self.sig_cart_pad_state_changed.emit(idx, False, 0.0)
        self.model.log(f"⏹ Cart #{idx + 1} arrêté.")

    def stop_all_cart_pads(self, fade_duration: float = 0.0):
        """Arrête tous les pads actifs du Cartouchier (appelé par PANIC, le bouton Stop Cart ou la fermeture)."""
        if not self._cart_active_pads:
            return
        if fade_duration <= 0.05:
            for idx in list(self._cart_active_pads.keys()):
                self.stop_cart_pad(idx)
            return
        for idx, info in list(self._cart_active_pads.items()):
            slot = info.get("slot")
            if slot is not None:
                slot.fade_active = True
                slot.fade_start_db = slot.cue.current_volume_db
                slot.fade_target_db = -60.0
                slot.fade_start_opacity = slot.current_visual_opacity
                slot.fade_target_opacity = 0.0
                slot.fade_duration = fade_duration
                slot.fade_elapsed = 0.0
                slot.fade_curve = "S-Curve"
                slot.stop_after_fade = True
                info["fade_out_only"] = True
            else:
                self.stop_cart_pad(idx)

    def _tick_cart_pads(self, dt: float):
        """Met à jour la progression et les fondus de sortie des pads actifs du Cartouchier."""
        finished: List[int] = []
        visual_changed = False
        for idx, info in list(self._cart_active_pads.items()):
            info["elapsed"] += dt
            slot: Optional[ActivePlayerSlot] = info.get("slot")
            kind = str(info.get("kind", ""))

            # Gestion du fade-out (ex. PANIC 1 appui)
            if slot is not None and slot.fade_active:
                slot.fade_elapsed += dt
                t = min(1.0, slot.fade_elapsed / max(0.01, slot.fade_duration))
                factor = apply_fade_curve(t, slot.fade_curve)
                cur_db = slot.fade_start_db + (slot.fade_target_db - slot.fade_start_db) * factor
                slot.cue.current_volume_db = cur_db
                slot.audio_output.setVolume(db_to_linear(cur_db))
                if slot.cue.cue_type in ("Vidéo", "Image"):
                    slot.current_visual_opacity = slot.fade_start_opacity + (slot.fade_target_opacity - slot.fade_start_opacity) * factor
                    visual_changed = True
                if t >= 1.0:
                    slot.fade_active = False
                    if slot.stop_after_fade:
                        finished.append(idx)
                        continue

            if kind in ("pulse", "timer"):
                dur = max(0.1, float(info.get("duration", 0.75)))
                prog = min(1.0, info["elapsed"] / dur)
                self.sig_cart_pad_state_changed.emit(idx, True, prog)
                if info["elapsed"] >= dur:
                    finished.append(idx)
            elif kind == "Image":
                dur = float(info.get("duration", 0.0))
                if dur > 0.0:
                    prog = min(1.0, info["elapsed"] / dur)
                    self.sig_cart_pad_state_changed.emit(idx, True, prog)
                    if info["elapsed"] >= dur:
                        finished.append(idx)
                else:
                    # Image maintenue jusqu'au second clic : barre pleine discrète
                    self.sig_cart_pad_state_changed.emit(idx, True, 1.0)
            elif slot is not None and kind in ("Audio", "Vidéo"):
                p_dur_ms = slot.player.duration()
                p_pos_ms = slot.player.position()
                state = slot.player.playbackState()
                if p_dur_ms > 0:
                    prog = max(0.0, min(1.0, p_pos_ms / float(p_dur_ms)))
                elif float(info.get("duration", 0.0)) > 0.0:
                    prog = max(0.0, min(1.0, info["elapsed"] / float(info["duration"])))
                else:
                    prog = min(0.95, (info["elapsed"] % 4.0) / 4.0)
                self.sig_cart_pad_state_changed.emit(idx, True, prog)
                if info["elapsed"] > 0.35 and state == QMediaPlayer.PlaybackState.StoppedState:
                    if info.get("loop") and not info.get("fade_out_only"):
                        slot.player.setPosition(int(slot.cue.trim_start * 1000))
                        slot.player.play()
                        info["elapsed"] = 0.0
                    else:
                        finished.append(idx)

        if visual_changed:
            for out in self.get_all_stage_outputs():
                out.gl_canvas.update()

        for idx in finished:
            self.stop_cart_pad(idx)

    @staticmethod
    def _get_effective_duration(cue: Cue) -> float:
        if cue.cue_type == "Image" and cue.duration <= 0:
            return 0.0  # Une image sans durée fixe reste affichée et fait tourner le chrono
        if cue.cue_type in ("Audio", "Vidéo") and cue.trim_end > cue.trim_start:
            return round(cue.trim_end - cue.trim_start, 2)
        return cue.duration

    def get_primary_active_cue(self) -> Optional[Cue]:
        """Retourne la Cue actuellement en cours de lecture (ou de pré-attente/pause) au plateau."""
        if self._active_cues:
            return self._active_cues[-1]
        return None

    # --------------------------------------------------------------------------
    # MINI-LECTEUR DE TRANSPORT & COMPORTEMENT DE FIN DE LECTURE (TEMPS RÉEL)
    # --------------------------------------------------------------------------
    @staticmethod
    def get_cue_end_mode(cue: Cue, layer_name: str = "") -> str:
        """Retourne le mode de fin de lecture canonique d'une Cue / Layer :
        'loop' (Boucle), 'next' (Cue suivante / Follow) ou 'freeze' (Freeze / arrêt sans relance)."""
        if cue is None:
            return "freeze"
        if cue.next_action == "Follow":
            return "next"
        is_loop = bool(cue.loop)
        if layer_name and cue.cue_type in ("Vidéo", "Image"):
            cell = cue.get_cell_for_layer(layer_name)
            if isinstance(cell, dict) and "loop" in cell:
                is_loop = bool(cell.get("loop"))
        if is_loop:
            return "loop"
        return "freeze"

    def _resolve_parent_cue_for_slot(self, slot: Optional[ActivePlayerSlot]) -> Optional[Cue]:
        if slot is None or slot.cue is None:
            return None
        raw_id = str(slot.cue.id or "")
        parent_id = raw_id.split("::")[0] if "::" in raw_id else raw_id
        parent = self.model.get_cue_by_id(parent_id)
        return parent if parent is not None else slot.cue

    def _resolve_active_media_target(
        self,
        preferred_cue_id: str = "",
    ) -> Optional[Tuple[Cue, ActivePlayerSlot, str, str, str]]:
        """Résout le média Audio ou Vidéo actif (en lecture, en pause ou figé en Freeze) à piloter.
        Retourne (parent_cue, slot, kind ['audio'|'video'], state ['playing'|'paused'|'frozen'], layer_key)."""
        candidates: List[Tuple[Cue, ActivePlayerSlot, str, str, str]] = []

        # 1. Slots vidéo actifs (en respectant l'ordre d'empilement : 1er plan en premier)
        seen_slots = set()
        for lyr in self.model.layers:
            sl = self._find_active_layer_slot(lyr.name)
            if sl is not None and sl not in seen_slots and sl.cue.cue_type == "Vidéo":
                seen_slots.add(sl)
                parent = self._resolve_parent_cue_for_slot(sl)
                if parent is not None:
                    st = "paused" if (self._is_paused or sl.player.playbackState() == QMediaPlayer.PlaybackState.PausedState) else "playing"
                    candidates.append((parent, sl, "video", st, lyr.name))
        for lyr_k, sl in self._active_layer_slots.items():
            if sl not in seen_slots and sl.cue.cue_type == "Vidéo":
                seen_slots.add(sl)
                parent = self._resolve_parent_cue_for_slot(sl)
                if parent is not None:
                    st = "paused" if (self._is_paused or sl.player.playbackState() == QMediaPlayer.PlaybackState.PausedState) else "playing"
                    candidates.append((parent, sl, "video", st, lyr_k))

        # 2. Slot audio actif
        if self._active_audio_slot is not None and self._active_audio_slot.cue.cue_type == "Audio":
            sl = self._active_audio_slot
            parent = self._resolve_parent_cue_for_slot(sl)
            if parent is not None:
                st = "paused" if (self._is_paused or sl.player.playbackState() == QMediaPlayer.PlaybackState.PausedState) else "playing"
                candidates.append((parent, sl, "audio", st, ""))

        # 3. Slots vidéo figés en fin de lecture (Freeze / Hold Last Frame)
        for lyr in self.model.layers:
            sl = self._find_held_layer_slot(lyr.name)
            if sl is not None and sl not in seen_slots and sl.cue.cue_type == "Vidéo":
                seen_slots.add(sl)
                parent = self._resolve_parent_cue_for_slot(sl)
                if parent is not None:
                    candidates.append((parent, sl, "video", "frozen", lyr.name))
        for lyr_k, sl in self._held_layer_slots.items():
            if sl not in seen_slots and sl.cue.cue_type == "Vidéo":
                seen_slots.add(sl)
                parent = self._resolve_parent_cue_for_slot(sl)
                if parent is not None:
                    candidates.append((parent, sl, "video", "frozen", lyr_k))

        if not candidates:
            return None

        # Priorité 1 : Cue explicitement ciblée par l'utilisateur dans l'onglet "En cours"
        if preferred_cue_id:
            for item in candidates:
                if item[0].id == preferred_cue_id:
                    return item

        # Priorité 2 : Média appartenant à la Cue principale actuellement active
        prim = self.get_primary_active_cue()
        if prim is not None:
            for item in candidates:
                if item[0].id == prim.id:
                    return item

        return candidates[0]

    def get_held_frozen_entries(self) -> List[Dict[str, Any]]:
        """Retourne la liste des vidéos actuellement figées en Freeze au plateau (_held_layer_slots)."""
        entries: List[Dict[str, Any]] = []
        seen = set()
        for lyr_k, sl in self._held_layer_slots.items():
            if sl in seen or sl.cue.cue_type != "Vidéo":
                continue
            seen.add(sl)
            parent = self._resolve_parent_cue_for_slot(sl)
            if parent is None:
                continue
            idx = self.model.get_index_of_cue(parent)
            entries.append({
                "index": idx,
                "cue_id": parent.id,
                "num": parent.num,
                "name": parent.name,
                "layer_name": lyr_k,
                "cue_type": "Vidéo",
            })
        return entries

    def get_active_media_info(self, preferred_cue_id: str = "") -> Optional[Dict[str, Any]]:
        """Retourne l'état temps réel du média Audio ou Vidéo actif pour le mini-lecteur de transport."""
        resolved = self._resolve_active_media_target(preferred_cue_id)
        if resolved is None:
            return None
        parent_cue, slot, kind, state, lyr_k = resolved
        trim_s = float(slot.cue.trim_start if kind == "video" else parent_cue.trim_start) or 0.0
        eff_dur = self._get_effective_duration(parent_cue)
        p_dur_ms = 0
        p_pos_ms = 0
        try:
            p_dur_ms = int(slot.player.duration() or 0)
            p_pos_ms = int(slot.player.position() or 0)
        except Exception:
            pass
        if p_dur_ms > 0:
            raw_dur = max(0.0, (p_dur_ms / 1000.0) - trim_s)
            if eff_dur <= 0.0 or (parent_cue.trim_end <= parent_cue.trim_start and abs(raw_dur - eff_dur) > 0.5):
                eff_dur = raw_dur
        eff_dur = max(0.0, float(eff_dur))

        if state == "frozen":
            if p_dur_ms > 0 and p_pos_ms >= 0:
                pos_sec = max(0.0, (p_pos_ms / 1000.0) - trim_s)
                if eff_dur > 0 and pos_sec <= 0.01 and parent_cue.elapsed_time > 0.1:
                    pos_sec = min(eff_dur, float(parent_cue.elapsed_time))
                elif eff_dur > 0 and pos_sec <= 0.01:
                    pos_sec = eff_dur
            else:
                pos_sec = eff_dur if eff_dur > 0 else float(parent_cue.elapsed_time)
        elif p_dur_ms > 0 and p_pos_ms >= 0:
            pos_sec = max(0.0, (p_pos_ms / 1000.0) - trim_s)
            if pos_sec <= 0.01 and parent_cue.elapsed_time > 0.15 and state == "playing":
                pos_sec = float(parent_cue.elapsed_time)
        else:
            pos_sec = max(0.0, float(parent_cue.elapsed_time))

        if eff_dur > 0.0:
            pos_sec = max(0.0, min(eff_dur, pos_sec))

        end_mode = self.get_cue_end_mode(parent_cue, lyr_k if kind == "video" else "")
        fname = os.path.basename(slot.loaded_path) if slot.loaded_path else os.path.basename(parent_cue.file_path or "")
        return {
            "cue_id": parent_cue.id,
            "cue_index": self.model.get_index_of_cue(parent_cue),
            "cue_num": parent_cue.num,
            "name": parent_cue.name or fname or "Média",
            "file_name": fname,
            "media_type": "Vidéo" if kind == "video" else "Audio",
            "layer_name": lyr_k,
            "state": state,  # "playing" | "paused" | "frozen"
            "position": pos_sec,
            "duration": eff_dur,
            "trim_start": trim_s,
            "end_mode": end_mode,  # "loop" | "next" | "freeze"
            "can_seek": bool(eff_dur > 0.1 or p_dur_ms > 100),
        }

    def seek_active_media(self, target_rel_sec: float, preferred_cue_id: str = "") -> bool:
        """Déplace immédiatement la tête de lecture du média actif (scrubbing / saut ±5s) en temps réel."""
        resolved = self._resolve_active_media_target(preferred_cue_id)
        if resolved is None:
            return False
        parent_cue, slot, kind, state, lyr_k = resolved
        trim_s = float(slot.cue.trim_start if kind == "video" else parent_cue.trim_start) or 0.0
        info = self.get_active_media_info(preferred_cue_id=parent_cue.id)
        eff_dur = float(info["duration"]) if info else self._get_effective_duration(parent_cue)

        max_pos = max(0.0, eff_dur - 0.05) if eff_dur > 0.1 else max(0.0, target_rel_sec)
        clamped = max(0.0, min(max_pos, float(target_rel_sec)))
        abs_ms = max(0, int(round((trim_s + clamped) * 1000.0)))

        # Annuler un éventuel fade-out automatique de fin de cue si l'utilisateur rembobine en arrière
        if slot.stop_after_fade and not self._panic_fading:
            slot.cancel_fade()
            eff_db = parent_cue.effective_volume_db()
            slot.cue.current_volume_db = eff_db
            slot.audio_output.setVolume(db_to_linear(eff_db))
            if kind == "video":
                slot.current_visual_opacity = max(0.0, min(1.0, parent_cue.opacity / 100.0))

        try:
            slot.player.setPosition(abs_ms)
            if state == "frozen":
                # Maintenir la trame figée à la nouvelle position (Qt6 décode la nouvelle frame sur pause)
                slot.player.pause()
        except Exception:
            pass

        parent_cue.elapsed_time = clamped
        self.model.notify_cue_runtime(parent_cue)
        if kind == "video" and self._stage_output is not None:
            self._stage_output.gl_canvas.update()
        self._update_main_display_timer()
        return True

    def skip_active_media(self, delta_sec: float, preferred_cue_id: str = "") -> bool:
        """Recule ou avance la lecture du média actif de `delta_sec` secondes (ex. -5.0 / +5.0)."""
        info = self.get_active_media_info(preferred_cue_id=preferred_cue_id)
        if info is None:
            return False
        target = float(info["position"]) + float(delta_sec)
        return self.seek_active_media(target, preferred_cue_id=str(info["cue_id"]))

    def toggle_play_pause_active_media(self, preferred_cue_id: str = "") -> bool:
        """Bascule Lecture / Pause sur le média actif (y compris reprise fluide après un Freeze)."""
        resolved = self._resolve_active_media_target(preferred_cue_id)
        if resolved is None:
            return False
        parent_cue, slot, kind, state, lyr_k = resolved

        if state == "frozen" and kind == "video":
            info = self.get_active_media_info(preferred_cue_id=parent_cue.id)
            eff_dur = float(info["duration"]) if info else 0.0
            cur_pos = float(info["position"]) if info else 0.0
            trim_s = float(slot.cue.trim_start or parent_cue.trim_start or 0.0)
            # Si figé sur la dernière image, repartir au début du média ; sinon reprendre depuis la position scrubbée
            if eff_dur <= 0.0 or cur_pos >= max(0.0, eff_dur - 0.15):
                start_rel = 0.0
            else:
                start_rel = cur_pos
            self._remove_held_layer_slot(lyr_k)
            self._active_layer_slots[lyr_k] = slot
            slot.fade_active = False
            slot.stop_after_fade = False
            self._apply_slot_loop_policy(slot, parent_cue)
            if self._is_paused:
                self._is_paused = False
                self.sig_pause_state_changed.emit(False)
            parent_cue.status = "Active"
            parent_cue.elapsed_time = start_rel
            if parent_cue not in self._active_cues:
                self._active_cues.append(parent_cue)
            try:
                slot.player.setPosition(int(round((trim_s + start_rel) * 1000.0)))
                slot.player.play()
            except Exception:
                pass
            self.model.notify_cue_runtime(parent_cue)
            self._refresh_stage_visual_compositor()
            self._update_main_display_timer()
            self.model.log(f"▶ Reprise après Freeze : Cue {parent_cue.num} ({parent_cue.name})")
            return True

        self.trigger_pause_toggle()
        return True

    def set_active_media_end_mode(self, mode: str, preferred_cue_id: str = "") -> bool:
        """Configure en temps réel le comportement en fin de lecture du média actif
        ('loop' = Boucle, 'next' = Cue suivante, 'freeze' = Freeze) et synchronise Cue, Layer et Inspecteur."""
        if mode not in ("loop", "next", "freeze"):
            return False
        resolved = self._resolve_active_media_target(preferred_cue_id)
        if resolved is None:
            return False
        parent_cue, slot, kind, state, lyr_k = resolved

        if mode == "loop":
            new_loop = True
            new_hold = True
            new_next = "Stop"
            lbl = "Boucle"
        elif mode == "next":
            new_loop = False
            new_hold = False
            new_next = "Follow"
            lbl = "Cue suivante (Follow)"
        else:
            new_loop = False
            new_hold = True
            new_next = "Stop"
            lbl = "Freeze"

        parent_cue.loop = new_loop
        parent_cue.hold_last_frame = new_hold
        parent_cue.next_action = new_next

        # Synchroniser également la cellule Multi-Layers correspondante si présente
        if kind == "video" and isinstance(parent_cue.layer_cells, dict):
            for k, cell in parent_cue.layer_cells.items():
                if isinstance(cell, dict) and (not lyr_k or self._layer_matches(k, lyr_k)):
                    cell["loop"] = new_loop
                    cell["hold_last_frame"] = new_hold

        # Appliquer immédiatement sur le lecteur actif
        slot.cue.loop = new_loop
        slot.cue.hold_last_frame = new_hold
        slot.cue.next_action = new_next
        self._apply_slot_loop_policy(slot, parent_cue)

        # Si la vidéo était figée en Freeze et que l'utilisateur bascule vers Boucle, relancer immédiatement en boucle
        if state == "frozen" and mode == "loop" and kind == "video":
            self.toggle_play_pause_active_media(preferred_cue_id=parent_cue.id)

        self.model.notify_cue_updated(parent_cue)
        self.model.log(f"Fin de lecture Cue {parent_cue.num} ({parent_cue.name}) → {lbl}")
        return True

    def _update_main_display_timer(self):
        """Met à jour simultanément les deux afficheurs digitaux de la Cue :
        1. TEMPS PASSÉ (Écoulé sur le média ou chrono depuis le GO)
        2. TEMPS RESTANT (Compte à rebours du média cropé, ou '∞ IMAGE' si pas de fin fixe)
        Ainsi que le bandeau lumineux 'EN LECTURE AU PLATEAU'."""
        if self._active_cues:
            cue = self._active_cues[-1]
            if cue.status == "Pre-Wait":
                self.sig_playing_cue_changed.emit(
                    "prewait",
                    f"⏳ PRÉ-WAIT : Cue {cue.num} — {cue.name}",
                )
                rem = max(0.0, cue.pre_wait - cue.pre_wait_elapsed)
                el_str = Cue.format_time_long(max(0.001, cue.pre_wait_elapsed)) if cue.pre_wait_elapsed > 0 else "00:00:00.00"
                rem_str = f"-{Cue.format_time_long(rem)}" if rem > 0 else "00:00:00.00"
                self.sig_elapsed_timer_updated.emit(f"PRÉ-ATTENTE PASSÉE (CUE {cue.num})", el_str, "#4ade80")
                self.sig_main_timer_updated.emit(f"PRÉ-ATTENTE RESTANTE (CUE {cue.num})", rem_str, "#4ade80")
                return

            if self._is_paused or cue.status == "Paused":
                self.sig_playing_cue_changed.emit(
                    "paused",
                    f"⏸ EN PAUSE : Cue {cue.num} — {cue.name}",
                )
            else:
                self.sig_playing_cue_changed.emit(
                    "playing",
                    f"▶ EN LECTURE : Cue {cue.num} — {cue.name}",
                )

            eff_dur = self._get_effective_duration(cue)
            elapsed_val = Cue.format_time_long(max(0.001, cue.elapsed_time)) if cue.elapsed_time > 0 else "00:00:00.00"
            self.sig_elapsed_timer_updated.emit(
                f"TEMPS PASSÉ — CUE {cue.num} ({cue.cue_type.upper()})",
                f"+{elapsed_val}",
                "#38bdf8",
            )

            if cue.cue_type == "Image" or eff_dur <= 0:
                self.sig_main_timer_updated.emit(
                    f"TEMPS RESTANT — CUE {cue.num} (IMAGE)",
                    "∞ (SANS FIN)",
                    "#38bdf8",
                )
            else:
                rem = max(0.0, eff_dur - cue.elapsed_time)
                val = f"-{Cue.format_time_long(rem)}" if rem > 0.01 else "00:00:00.00"
                if rem <= self.model.settings.warn_red_sec:
                    color = "#ef4444"  # Rouge fin imminente
                elif rem <= self.model.settings.warn_orange_sec:
                    color = "#f59e0b"  # Orange alerte
                else:
                    color = "#c5d936"  # Vert-jaune digital
                self.sig_main_timer_updated.emit(
                    f"TEMPS RESTANT — CUE {cue.num} ({cue.cue_type.upper()})",
                    val,
                    color,
                )
            return

        self.sig_playing_cue_changed.emit("idle", "⏹ PLATEAU : Aucune Cue en lecture")

        # En Standby : afficher les informations de la Cue sélectionnée prête à partir
        sel = self.model.current_cue()
        if sel is not None:
            eff_dur = self._get_effective_duration(sel)
            self.sig_elapsed_timer_updated.emit(
                f"TEMPS PASSÉ (PRÊT — CUE {sel.num})",
                "00:00:00.00",
                "#64748b",
            )
            if sel.cue_type == "Image" or eff_dur <= 0:
                self.sig_main_timer_updated.emit(
                    f"TEMPS RESTANT (PRÊT — CUE {sel.num})",
                    "∞ (CHRONO)",
                    "#38bdf8",
                )
            else:
                self.sig_main_timer_updated.emit(
                    f"TEMPS RESTANT (PRÊT — CUE {sel.num})",
                    Cue.format_time_long(eff_dur),
                    "#849271",
                )
        else:
            self.sig_elapsed_timer_updated.emit("TEMPS PASSÉ", "00:00:00.00", "#64748b")
            self.sig_main_timer_updated.emit("TEMPS RESTANT", "00:00:00.00", "#849271")

    def _on_selection_changed(self, index: int):
        cue = self.model.current_cue()
        if cue is not None and not cue.is_playable():
            nxt_idx = self.model.find_next_playable_index(index, inclusive=False)
            cue = self.model.cues[nxt_idx] if 0 <= nxt_idx < len(self.model.cues) else None
        self.preload_cue(cue)
        self._emit_next_cue_label()
        self._update_main_display_timer()

    def _on_cue_updated(self, index: int):
        if 0 <= index < len(self.model.cues):
            cue = self.model.cues[index]
            if cue.status in ("Active", "Paused"):
                if self._active_audio_slot is not None and self._active_audio_slot.cue.id == cue.id:
                    if not self._active_audio_slot.fade_active:
                        eff_aud_db = cue.effective_volume_db()
                        self._active_audio_slot.cue.current_volume_db = eff_aud_db
                        self._active_audio_slot.audio_output.setVolume(db_to_linear(eff_aud_db))
                    self._active_audio_slot.cue.loop = cue.loop
                    self._active_audio_slot.cue.hold_last_frame = cue.hold_last_frame
                    self._active_audio_slot.cue.next_action = cue.next_action
                    self._apply_slot_loop_policy(self._active_audio_slot, cue)
                for lyr_key, sl in self._active_layer_slots.items():
                    parent = self._resolve_parent_cue_for_slot(sl)
                    if parent is cue:
                        cell = cue.get_cell_for_layer(lyr_key)
                        sl.cue.loop = bool(cell.get("loop", cue.loop)) if cell else bool(cue.loop)
                        sl.cue.hold_last_frame = bool(cell.get("hold_last_frame", cue.hold_last_frame)) if cell else bool(cue.hold_last_frame)
                        sl.cue.next_action = cue.next_action
                        sl.media_overrides = cue.get_cell_media_overrides(lyr_key)
                        self._apply_slot_loop_policy(sl, cue)
                        if not sl.fade_active and cell:
                            raw_v_db = float(cell.get("volume_db", cue.volume_db))
                            trim_v_db = float(getattr(cue, "trim_db", 0.0) or 0.0)
                            v_db = -60.0 if raw_v_db <= -59.5 else max(-60.0, min(6.0, raw_v_db + trim_v_db))
                            op = max(0.0, min(1.0, int(cell.get("opacity", cue.opacity)) / 100.0))
                            new_fp = str(cell.get("file_path", "")).strip()
                            if new_fp and (not sl.loaded_path or os.path.normcase(os.path.abspath(new_fp)) != os.path.normcase(sl.loaded_path)):
                                sl.cue.file_path = new_fp
                                sl.cue.cue_type = str(cell.get("media_type") or Cue.detect_media_type(new_fp))
                                sl.preload(new_fp, float(cell.get("trim_start", 0.0)), v_db)
                            if sl.cue.cue_type == "Vidéo":
                                sl.cue.current_volume_db = v_db
                                sl.audio_output.setVolume(db_to_linear(v_db))
                            sl.current_visual_opacity = op
                self._refresh_stage_visual_compositor()
            else:
                # Synchroniser aussi les slots vidéo éventuellement figés en Freeze pour cette Cue
                held_updated = False
                for lyr_key, sl in self._held_layer_slots.items():
                    if self._resolve_parent_cue_for_slot(sl) is cue:
                        cell = cue.get_cell_for_layer(lyr_key)
                        sl.cue.loop = bool(cell.get("loop", cue.loop)) if cell else bool(cue.loop)
                        sl.cue.hold_last_frame = bool(cell.get("hold_last_frame", cue.hold_last_frame)) if cell else bool(cue.hold_last_frame)
                        sl.cue.next_action = cue.next_action
                        sl.media_overrides = cue.get_cell_media_overrides(lyr_key)
                        self._apply_slot_loop_policy(sl, cue)
                        held_updated = True
                if held_updated:
                    self._refresh_stage_visual_compositor()
                if index == self.model.selected_index:
                    self.preload_cue(cue)
        self._emit_next_cue_label()
        self._update_main_display_timer()

    def _on_cues_reordered(self):
        """Met à jour les indicateurs après un déplacement de Cue sans jamais couper la lecture ni le Cartouchier."""
        self._emit_next_cue_label()
        self._update_main_display_timer()

    def _on_cue_removed(self, _index: int):
        """Libère proprement (dispose) tout lecteur associé à une Cue supprimée en cours de session."""
        valid_ids = {c.id for c in self.model.cues}
        to_dispose = set()
        visual_removed = False

        for cid in list(self._slots.keys()):
            if cid not in valid_ids:
                sl = self._slots.pop(cid, None)
                if sl is not None:
                    to_dispose.add(sl)

        for key in list(self._aux_layer_slots.keys()):
            if key[0] not in valid_ids:
                sl = self._aux_layer_slots.pop(key, None)
                if sl is not None:
                    to_dispose.add(sl)

        if to_dispose:
            if self._active_audio_slot in to_dispose:
                self._active_audio_slot = None
            if self._fading_out_audio_slot in to_dispose:
                self._fading_out_audio_slot = None
            for layer_dict in (self._active_layer_slots, self._fading_out_layer_slots, self._held_layer_slots):
                for lyr_k in list(layer_dict.keys()):
                    if layer_dict.get(lyr_k) in to_dispose:
                        layer_dict.pop(lyr_k, None)
                        visual_removed = True
            self._active_cues = [c for c in self._active_cues if c.id in valid_ids]
            for sl in to_dispose:
                try:
                    sl.dispose()
                except Exception:
                    pass
            if visual_removed:
                self._refresh_stage_visual_compositor()

        self._emit_next_cue_label()
        self._update_main_display_timer()

    def _on_project_loaded(self):
        if getattr(self.model, "_restoring_history", False):
            # Lors d'un Ctrl+Z / Ctrl+Y, ré-attacher les Cues restaurées sans couper les lecteurs en cours
            cues_by_id = {c.id: c for c in self.model.cues}
            for cid, sl in list(self._slots.items()):
                if cid in cues_by_id:
                    sl.cue = cues_by_id[cid]
            self._active_cues = [c for c in self.model.cues if c.status != "Standby"]
            self._emit_next_cue_label()
            self._update_main_display_timer()
            return
        self.model._last_project_load_time = time.monotonic()
        self.stop_all_cart_pads(fade_duration=0.0)
        to_dispose = set(
            list(self._active_layer_slots.values())
            + list(self._fading_out_layer_slots.values())
            + list(self._held_layer_slots.values())
            + list(self._slots.values())
            + list(self._aux_layer_slots.values())
        )
        if self._active_audio_slot is not None:
            to_dispose.add(self._active_audio_slot)
        if self._fading_out_audio_slot is not None:
            to_dispose.add(self._fading_out_audio_slot)
        for sl in to_dispose:
            try:
                sl.dispose()
            except Exception:
                pass
        self._active_audio_slot = None
        self._fading_out_audio_slot = None
        self._active_layer_slots.clear()
        self._fading_out_layer_slots.clear()
        self._slots.clear()
        self._aux_layer_slots.clear()
        self._active_cues.clear()
        self._held_layer_slots.clear()
        self._active_dmx_fades.clear()
        self._fade_cue_start_ts.clear()
        self._force_blackout = False
        self.sig_blackout_changed.emit(False)
        first_p = self.model.find_next_playable_index(max(0, self.model.selected_index), inclusive=True)
        self.preload_cue(self.model.cues[first_p] if 0 <= first_p < len(self.model.cues) else None)
        self._emit_next_cue_label()
        self._update_main_display_timer()

    def _emit_next_cue_label(self):
        idx = self.model.selected_index
        p_idx = self.model.find_next_playable_index(max(0, idx), inclusive=True) if self.model.cues else -1
        cue = self.model.cues[p_idx] if 0 <= p_idx < len(self.model.cues) else None
        if cue:
            self.sig_next_cue_changed.emit(f"Cue {cue.num} — {cue.name}")
        else:
            self.sig_next_cue_changed.emit("Aucune")
