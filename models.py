# -*- coding: utf-8 -*-
"""
QStack - Modèle de données unifié (.qst / .json UTF-8)
Gère les Cues (Audio, Vidéo, Image, Fade, OSC, Wait), la synchronisation temps réel
entre la Cue List (QLab) et le Dashboard (Millumin), ainsi que la persistance JSON (.qst / .json).
"""

import copy
import json
import os
import shutil
import sys
import time
import uuid
import wave
import math
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any, Tuple
from PyQt6.QtCore import QObject, pyqtSignal


def get_resource_path(*relative_parts: str) -> str:
    """Résout le chemin d'une ressource en lecture seule (logo, icône, Extras/Companion, etc.)
    de façon portable en exécution Python directe comme en binaire PyInstaller (_MEIPASS / dossier exe)."""
    candidates: List[str] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            candidates.append(os.path.join(meipass, *relative_parts))
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates.append(os.path.join(exe_dir, *relative_parts))
        candidates.append(os.path.join(exe_dir, "_internal", *relative_parts))
    src_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(src_dir, *relative_parts))

    for cand in candidates:
        if os.path.exists(cand):
            return os.path.normpath(cand)
    return os.path.normpath(candidates[0])


def get_app_data_dir(dev_dir: Optional[str] = None) -> str:
    """Retourne le dossier persistant en écriture pour settings.json, qstack.ico et les médias de démo :
    - En exécution Python directe : dossier source (compatibilité totale existante)
    - En binaire packagé PyInstaller :
        * Windows : dossier de l'exécutable s'il est inscriptible (mode portable régie), sinon %APPDATA%/QStack
        * macOS   : ~/Library/Application Support/QStack
        * Linux   : $XDG_CONFIG_HOME/QStack (défaut ~/.config/QStack)."""
    if not getattr(sys, "frozen", False):
        return os.path.normpath(os.path.abspath(dev_dir or os.path.dirname(os.path.abspath(__file__))))

    if sys.platform == "win32":
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        try:
            probe = os.path.join(exe_dir, ".qstack_write_probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            return os.path.normpath(exe_dir)
        except OSError:
            appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "Documents")
            target = os.path.join(appdata, "QStack")
            os.makedirs(target, exist_ok=True)
            return os.path.normpath(target)

    if sys.platform == "darwin":
        target = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "QStack")
        os.makedirs(target, exist_ok=True)
        return os.path.normpath(target)

    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    target = os.path.join(xdg, "QStack")
    os.makedirs(target, exist_ok=True)
    return os.path.normpath(target)


DEFAULT_LAYER_COLORS: List[str] = [
    "#60A5FA",  # Bleu ciel
    "#34D399",  # Émeraude
    "#F59E0B",  # Ambre
    "#C084FC",  # Lavande
    "#F472B6",  # Rose
    "#38BDF8",  # Cyan
    "#FB7185",  # Corail
    "#A3E635",  # Citron vert
]

DEFAULT_MEDIA_OVERRIDES: Dict[str, float] = {
    "scale_x": 100.0,        # Échelle horizontale (%) : 10..400
    "scale_y": 100.0,        # Échelle verticale (%) : 10..400
    "pos_x": 0.0,            # Position horizontale (%) : -100..+100
    "pos_y": 0.0,            # Position verticale (%) : -100..+100
    "rotation": 0.0,         # Rotation (degrés) : -180..+180
    "media_opacity": 100.0,  # Opacité locale du média (%) : 0..100
    "brightness": 0.0,       # Luminosité locale : -1.0..+1.0
    "contrast": 1.0,         # Contraste local : 0.0..2.0
    "saturation": 1.0,       # Saturation locale : 0.0..2.0
}


def normalize_media_overrides(raw: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    """Retourne un dictionnaire complet et borné des réglages locaux d'un média."""
    src = raw if isinstance(raw, dict) else {}
    def _f(key: str, lo: float, hi: float) -> float:
        try:
            v = float(src.get(key, DEFAULT_MEDIA_OVERRIDES[key]))
        except (TypeError, ValueError):
            v = DEFAULT_MEDIA_OVERRIDES[key]
        return round(max(lo, min(hi, v)), 3)
    return {
        "scale_x": _f("scale_x", 10.0, 400.0),
        "scale_y": _f("scale_y", 10.0, 400.0),
        "pos_x": _f("pos_x", -100.0, 100.0),
        "pos_y": _f("pos_y", -100.0, 100.0),
        "rotation": _f("rotation", -180.0, 180.0),
        "media_opacity": _f("media_opacity", 0.0, 100.0),
        "brightness": _f("brightness", -1.0, 1.0),
        "contrast": _f("contrast", 0.0, 2.0),
        "saturation": _f("saturation", 0.0, 2.0),
    }


def has_custom_media_overrides(raw: Optional[Dict[str, Any]]) -> bool:
    """Retourne True si au moins un réglage local diffère de la valeur neutre par défaut."""
    if not isinstance(raw, dict) or not raw:
        return False
    norm = normalize_media_overrides(raw)
    for k, dv in DEFAULT_MEDIA_OVERRIDES.items():
        if abs(float(norm.get(k, dv)) - float(dv)) > 0.005:
            return True
    return False


@dataclass
class AppSettings:
    """Paramètres globaux de personnalisation de QStack (Affichage, Timecode, Sortie Vidéo, Conduite)."""
    # 1. Formats de Timecode & Compteurs
    # "classic" = HH:MM:SS.cc (00:02:45.50)
    # "smpte"   = HH:MM:SS:FF (00:02:45:12)
    # "mixed"   = MM:SS:FF + Secondes (02:45:12 | 165.5s)
    # "seconds" = Secondes uniquement (165.50 s)
    # "frames"  = Images uniquement (4137 img)
    timecode_format: str = "classic"
    timecode_fps: int = 25
    warn_orange_sec: float = 10.0
    warn_red_sec: float = 3.0

    # 2. Affichage & Interface (Visibilité des modules, Écran d'accueil & Apparence)
    show_startup_dialog: bool = True
    projects_save_dir: str = ""  # Dossier centralisé des projets & sauvegardes (défaut : Documents/QStack/Projets)
    autosave_enabled: bool = True
    autosave_interval_minutes: int = 5
    autosave_max_backups: int = 20
    recent_projects: List[Dict[str, str]] = field(default_factory=list)
    show_pause_btn: bool = True
    show_goback_btn: bool = True
    show_elapsed_display: bool = True
    show_remaining_display: bool = True
    show_wall_clock: bool = True
    show_network_badges: bool = True
    show_search_bar: bool = True
    show_quick_toolbar: bool = True
    show_inspector: bool = True
    show_console_log: bool = False
    show_tech_status_bar: bool = False
    show_preview_panel: bool = False
    show_layer_stack_panel: bool = False
    dual_screen_workspace: bool = False
    secondary_workspace_screen_index: int = 1
    secondary_workspace_docks: Dict[str, str] = field(default_factory=dict)  # panel_key -> "main" | "secondary"
    main_dock_state_b64: str = ""
    secondary_dock_state_b64: str = ""
    media_bin_collapsed: bool = False
    right_panel_collapsed: bool = False
    collapsed_docks: List[str] = field(default_factory=list)
    saved_dock_widths: Dict[str, int] = field(default_factory=dict)
    cue_list_columns_order: List[int] = field(default_factory=list)
    cue_list_columns_hidden: List[int] = field(default_factory=list)
    cue_list_columns_widths: Dict[str, int] = field(default_factory=dict)
    active_workspace_preset: str = "repetition"  # "repetition" (Sobre: Cue List + Inspecteur), "creation", "restitution", "mapping", "dual_screen", "custom_1", "custom_2"
    custom_workspace_memories: Dict[str, Any] = field(default_factory=dict)
    ui_theme: str = "Sombre Classique WinStage"  # "Sombre Classique WinStage", "Noir Absolu OLED (Théâtre)", "Bleu Nuit Broadcast", "Contraste Élevé"
    table_row_height: int = 38
    ui_font_scale: int = 100  # 85 à 130 %

    # 3. Sortie Vidéo / Image & Comportement d'Écran
    # "windowed" = Fenêtré redimensionnable, "borderless" = Sans bordure, "fullscreen" = Plein écran
    video_display_mode: str = "windowed"
    video_screen_index: int = 0
    video_output_count: int = 1  # Nombre de sorties vidéo actives (1 à 6)
    video_output_screens: List[int] = field(default_factory=lambda: [0])  # Index d'écran physique par sortie
    video_window_width: int = 854
    video_window_height: int = 480
    # Comportement écran pendant une Cue Audio (Son seul) :
    # "black_screen" = Maintenir / Ouvrir l'écran NOIR pendant le son
    # "keep_last"    = Conserver la dernière image/vidéo à l'écran
    # "no_window"    = Ne pas ouvrir de fenêtre vidéo
    audio_screen_behavior: str = "black_screen"
    black_screen_between_cues: bool = True
    always_open_black_output: bool = False
    keep_aspect_ratio: bool = True
    video_bg_color: str = "#000000"

    # 4. Conduite, GoTo / GoBack, Sécurité, Dashboard & MIDI
    go_debounce_ms: int = 200
    panic_fade_duration: float = 2.0
    default_cue_fade_duration: float = 0.0
    dashboard_crossfade_sec: float = 1.5
    dashboard_col_width: int = 210
    dashboard_row_height: int = 64
    cart_default_cols: int = 3
    cart_default_rows: int = 4
    audio_track_locked: bool = False
    network_track_locked: bool = False
    auto_advance_on_go: bool = True
    # Mode Exclusif (GoTo / GoBack) : un nouveau GO arrête la cue précédente et passe à la cue demandée
    exclusive_go_mode: bool = True
    # "fade_out" = arrêt selon le Fade-Out de la cue précédente ; "hard_cut" = coupure immédiate
    exclusive_stop_mode: str = "fade_out"
    default_audio_device: str = "Défaut Windows (WASAPI)"
    default_volume_db: float = -3.0

    # 5. Configuration Contrôle MIDI
    midi_device_name: str = ""
    midi_mappings: Dict[str, Dict[str, Any]] = field(default_factory=lambda: {
        "go":               {"msg_type": "Note", "channel": 0, "number": 60, "enabled": True},
        "goback":           {"msg_type": "Note", "channel": 0, "number": 59, "enabled": True},
        "pause":            {"msg_type": "Note", "channel": 0, "number": 61, "enabled": True},
        "panic":            {"msg_type": "Note", "channel": 0, "number": 62, "enabled": True},
        "select_next":      {"msg_type": "Note", "channel": 0, "number": 64, "enabled": True},
        "select_prev":      {"msg_type": "Note", "channel": 0, "number": 63, "enabled": True},
        "trigger_selected": {"msg_type": "Note", "channel": 0, "number": 65, "enabled": True},
        "blackout":         {"msg_type": "Note", "channel": 0, "number": 67, "enabled": True},
        "fader_volume":     {"msg_type": "CC",   "channel": 0, "number": 7,  "enabled": True},
        "fader_fade_out":   {"msg_type": "CC",   "channel": 0, "number": 10, "enabled": True},
        "fader_opacity":    {"msg_type": "CC",   "channel": 0, "number": 11, "enabled": True},
    })

    # 6. Retour d'état (Feedback) OSC & MIDI événementiel (Companion / nanoKONTROL)
    osc_feedback_enabled: bool = False
    osc_feedback_ip: str = "127.0.0.1"
    osc_feedback_port: int = 53001
    midi_feedback_enabled: bool = False
    midi_feedback_device: str = ""
    midi_feedback_channel: int = 1

    # 7. Vérification semi-automatique des mises à jour (GitHub Releases)
    auto_check_updates: bool = True
    ignored_update_version: str = ""

    def get_output_count(self) -> int:
        """Retourne le nombre configuré de sorties vidéo (borné entre 1 et 6)."""
        try:
            return max(1, min(6, int(getattr(self, "video_output_count", 1) or 1)))
        except (TypeError, ValueError):
            return 1

    def get_screen_for_output(self, output_index: int = 0, available_screens: Optional[int] = None) -> int:
        """Retourne l'index d'écran physique associé à la sortie vidéo `output_index` (0-based)."""
        oidx = max(0, int(output_index))
        screens_map = list(getattr(self, "video_output_screens", None) or [])
        if oidx < len(screens_map):
            try:
                sidx = max(0, int(screens_map[oidx]))
            except (TypeError, ValueError):
                sidx = max(0, int(getattr(self, "video_screen_index", 0) or 0)) if oidx == 0 else oidx
        elif oidx == 0:
            try:
                sidx = max(0, int(getattr(self, "video_screen_index", 0) or 0))
            except (TypeError, ValueError):
                sidx = 0
        else:
            sidx = oidx
        if available_screens is not None and available_screens > 0:
            sidx = max(0, min(int(available_screens) - 1, sidx))
        return sidx

    def set_screen_for_output(self, output_index: int, screen_index: int):
        """Associe un écran physique à la sortie vidéo `output_index` (maintient la rétrocompatibilité Sortie 1)."""
        oidx = max(0, min(5, int(output_index)))
        sidx = max(0, int(screen_index))
        screens_map = list(getattr(self, "video_output_screens", None) or [max(0, int(self.video_screen_index or 0))])
        while len(screens_map) <= oidx:
            screens_map.append(len(screens_map))
        screens_map[oidx] = sidx
        self.video_output_screens = screens_map
        if oidx == 0:
            self.video_screen_index = sidx

    def set_output_count(self, count: int, available_screens: int = 1):
        """Définit le nombre de sorties vidéo (1..6) et initialise proprement leurs écrans associés."""
        n = max(1, min(6, int(count)))
        avail = max(1, int(available_screens or 1))
        self.video_output_count = n
        screens_map = list(getattr(self, "video_output_screens", None) or [max(0, int(self.video_screen_index or 0))])
        if not screens_map:
            screens_map = [max(0, int(self.video_screen_index or 0))]
        while len(screens_map) < n:
            next_idx = len(screens_map)
            # Choisir un écran non encore utilisé si disponible, sinon dernier écran détecté
            used = set(screens_map)
            candidate = next((i for i in range(avail) if i not in used), min(next_idx, avail - 1))
            screens_map.append(max(0, int(candidate)))
        self.video_output_screens = screens_map[:max(n, len(screens_map))]
        self.video_screen_index = max(0, int(self.video_output_screens[0]))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppSettings":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        cfg = cls(**{k: v for k, v in data.items() if k in valid})
        cfg.video_output_count = cfg.get_output_count()
        cfg.osc_feedback_enabled = bool(getattr(cfg, "osc_feedback_enabled", False))
        cfg.osc_feedback_ip = str(getattr(cfg, "osc_feedback_ip", "127.0.0.1") or "127.0.0.1").strip() or "127.0.0.1"
        try:
            cfg.osc_feedback_port = max(1, min(65535, int(getattr(cfg, "osc_feedback_port", 53001) or 53001)))
        except (TypeError, ValueError):
            cfg.osc_feedback_port = 53001
        cfg.midi_feedback_enabled = bool(getattr(cfg, "midi_feedback_enabled", False))
        cfg.midi_feedback_device = str(getattr(cfg, "midi_feedback_device", "") or "").strip()
        try:
            cfg.midi_feedback_channel = max(1, min(16, int(getattr(cfg, "midi_feedback_channel", 1) or 1)))
        except (TypeError, ValueError):
            cfg.midi_feedback_channel = 1
        cfg.media_bin_collapsed = bool(getattr(cfg, "media_bin_collapsed", False))
        cfg.right_panel_collapsed = bool(getattr(cfg, "right_panel_collapsed", False))
        cfg.auto_check_updates = bool(getattr(cfg, "auto_check_updates", True))
        cfg.ignored_update_version = str(getattr(cfg, "ignored_update_version", "") or "").strip()
        raw_cd = getattr(cfg, "collapsed_docks", None)
        cfg.collapsed_docks = [str(k) for k in raw_cd if isinstance(k, str) and k] if isinstance(raw_cd, list) else []
        raw_sw = getattr(cfg, "saved_dock_widths", None)
        cleaned_sw: Dict[str, int] = {}
        if isinstance(raw_sw, dict):
            for k, v in raw_sw.items():
                try:
                    w_int = int(v)
                    if 160 <= w_int <= 1200:
                        cleaned_sw[str(k)] = w_int
                except (TypeError, ValueError):
                    pass
        cfg.saved_dock_widths = cleaned_sw
        raw_screens = getattr(cfg, "video_output_screens", None)
        if not isinstance(raw_screens, list) or not raw_screens:
            cfg.video_output_screens = [max(0, int(getattr(cfg, "video_screen_index", 0) or 0))]
        else:
            cleaned = []
            for idx, val in enumerate(raw_screens[:6]):
                try:
                    cleaned.append(max(0, int(val)))
                except (TypeError, ValueError):
                    cleaned.append(idx)
            cfg.video_output_screens = cleaned or [0]
        # Rétrocompatibilité : si seul l'ancien champ video_screen_index existait dans settings.json
        if "video_output_screens" not in data:
            cfg.video_output_screens[0] = max(0, int(getattr(cfg, "video_screen_index", 0) or 0))
        else:
            cfg.video_screen_index = cfg.video_output_screens[0]
        while len(cfg.video_output_screens) < cfg.video_output_count:
            cfg.video_output_screens.append(len(cfg.video_output_screens))
        if not isinstance(cfg.secondary_workspace_docks, dict):
            cfg.secondary_workspace_docks = {}
        else:
            cfg.secondary_workspace_docks = {
                str(k): ("secondary" if str(v).lower() == "secondary" else "main")
                for k, v in cfg.secondary_workspace_docks.items()
            }
        if not isinstance(cfg.main_dock_state_b64, str):
            cfg.main_dock_state_b64 = ""
        if not isinstance(cfg.secondary_dock_state_b64, str):
            cfg.secondary_dock_state_b64 = ""
        if not isinstance(cfg.cue_list_columns_order, list):
            cfg.cue_list_columns_order = []
        else:
            order_clean: List[int] = []
            for x in cfg.cue_list_columns_order:
                try:
                    ix = int(x)
                    if ix >= 0 and ix not in order_clean:
                        order_clean.append(ix)
                except (TypeError, ValueError):
                    pass
            cfg.cue_list_columns_order = order_clean
        if not isinstance(cfg.cue_list_columns_hidden, list):
            cfg.cue_list_columns_hidden = []
        else:
            hidden_clean: List[int] = []
            for x in cfg.cue_list_columns_hidden:
                try:
                    ix = int(x)
                    if ix > 0 and ix not in hidden_clean:  # col 0 (repère chapitre) toujours verrouillée visible
                        hidden_clean.append(ix)
                except (TypeError, ValueError):
                    pass
            cfg.cue_list_columns_hidden = hidden_clean
        if not isinstance(cfg.cue_list_columns_widths, dict):
            cfg.cue_list_columns_widths = {}
        else:
            w_clean: Dict[str, int] = {}
            for k, v in cfg.cue_list_columns_widths.items():
                try:
                    iv = int(v)
                    if iv >= 8:
                        w_clean[str(k)] = iv
                except (TypeError, ValueError):
                    pass
            cfg.cue_list_columns_widths = w_clean
        return cfg


_ACTIVE_SETTINGS = AppSettings()


@dataclass
class Cue:
    """Représente une Cue (étape du spectacle) pouvant contenir des paramètres
    Audio, Vidéo, Fade, OSC/Art-Net et Wait synchronisés entre Cue List et Dashboard."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    num: str = "1"
    name: str = "Nouvelle Cue"
    cue_type: str = "Audio"  # "Audio", "Vidéo", "Fade", "OSC", "Wait"

    # Cible / Fichier
    file_path: str = ""
    target_cue_id: str = ""
    target_cue_num: str = ""
    macro_id: str = ""
    macro_num: int = 0

    # Temps & Séquence (en secondes)
    pre_wait: float = 0.0
    duration: float = 0.0
    post_wait: float = 0.0
    next_action: str = "Stop"  # "Stop", "Auto-Continue", "Follow", "Continue"

    # Paramètres Audio & Fade & Crop (In / Out)
    volume_db: float = 0.0          # Volume en dB (-60.0 à +6.0)
    trim_db: float = 0.0            # Gain individuel (Trim) en dB (-24.0 à +12.0) appliqué sur ce clip
    target_volume_db: float = -12.0 # Volume cible pour une cue de type Fade
    fade_audio_enabled: bool = True # Activer le fondu de volume audio sur une Cue Fade
    fade_video_enabled: bool = False # Activer le fondu d'opacité vidéo sur une Cue Fade
    target_opacity: int = 0         # Opacité vidéo cible (0..100 %) pour une Cue Fade
    fade_stop_target: bool = False  # Arrêter la cible en fin de fondu
    notes: str = ""                 # Note de régie libre (top jeu, entrée, repère)
    chapter_color: str = "#2A4365"  # Couleur d'accent personnalisable pour les lignes 'Chapitre'
    media_duration: float = 0.0     # Durée totale d'origine du fichier Audio ou Vidéo
    trim_start: float = 0.0         # Crop Début (In) en secondes
    trim_end: float = 0.0           # Crop Fin (Out) en secondes
    fade_in_duration: float = 0.0
    fade_out_duration: float = 0.0
    fade_curve: str = "S-Curve"     # "S-Curve", "Linear"
    audio_device: str = "Défaut Windows (WASAPI)"

    # Paramètres Vidéo & Layer
    layer_name: str = "Layer 1: Cyclo Fond"
    blend_mode: str = "Add (Superposition)"  # "Normal", "Add (Superposition)", "Multiply", "Screen"
    opacity: int = 100
    loop: bool = True
    hold_last_frame: bool = True

    # Paramètres Réseau (OSC, Art-Net DMX & MIDI Out par Cue)
    osc_ip: str = "192.168.1.100"
    osc_port: int = 53000
    osc_address: str = "/osc/cue/1/start"
    artnet_universe: int = 0
    artnet_channel: int = 1
    artnet_value: int = 255
    artnet_fade_enabled: bool = False
    send_osc_on_trigger: bool = False
    send_artnet_on_trigger: bool = False
    send_midi_on_trigger: bool = False
    midi_out_device: str = ""
    midi_out_type: str = "Note"     # "Note", "CC", "PC"
    midi_out_channel: int = 1       # 1..16
    midi_out_number: int = 60       # 0..127 (Note / CC / Program)
    midi_out_value: int = 127       # 0..127 (Vélocité / Valeur CC)

    # Actions réseau dynamiques multi-protocoles (OSC UDP, Art-Net DMX, MIDI Out) : liste modulaire à la demande
    # Schéma : [{"id": "...", "protocol": "OSC"|"Art-Net"|"MIDI", "enabled": True, ...}]
    network_sends: List[Dict[str, Any]] = field(default_factory=list)

    # Réglages locaux par média (fallback si la Cue n'utilise pas encore layer_cells pour son média principal)
    media_overrides: Dict[str, float] = field(default_factory=dict)

    # Continuité inter-colonnes (Mode Millumin "->") : liste des Layers qui continuent le média de la colonne précédente
    continue_previous_layers: List[str] = field(default_factory=list)

    # Cellules multi-layers simultanées dans une même Colonne du Dashboard : {layer_name: {file_path, media_type, name, opacity, loop, ...}}
    layer_cells: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Actions simultanées optionnelles (pour le mode hybride Cue List / Dashboard)
    simultaneous_actions: List[Dict[str, Any]] = field(default_factory=list)

    # État d'exécution en temps réel (non sauvegardé comme actif au rechargement)
    status: str = "Standby"  # "Standby", "Pre-Wait", "Active", "Paused"
    pre_wait_elapsed: float = 0.0
    elapsed_time: float = 0.0
    current_volume_db: float = 0.0

    @staticmethod
    def _layer_prefix(layer_name: str) -> str:
        if not layer_name:
            return ""
        return layer_name.split(":")[0].strip().lower()

    @classmethod
    def _layers_match(cls, a: str, b: str) -> bool:
        if not a or not b:
            return False
        if a == b:
            return True
        pa = cls._layer_prefix(a)
        pb = cls._layer_prefix(b)
        return bool(pa and pa == pb)

    @staticmethod
    def detect_media_type(file_path: str) -> str:
        ext = os.path.splitext(file_path or "")[1].lower()
        if ext in {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".tif", ".tiff"}:
            return "Image"
        if ext in {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".wma"}:
            return "Audio"
        return "Vidéo"

    def get_cell_for_layer(self, layer_name: str) -> Optional[Dict[str, Any]]:
        """Retourne les données du média assigné à 'layer_name' dans cette Colonne (ou None si ce Layer est vide)."""
        if not layer_name:
            return None
        # 1. Chercher dans layer_cells (permet d'avoir un média différent sur chaque Layer d'une même Colonne)
        if isinstance(self.layer_cells, dict):
            for k, cell in self.layer_cells.items():
                if self._layers_match(k, layer_name) and isinstance(cell, dict) and cell.get("file_path"):
                    return cell
        # 2. Compatibilité directe avec le média principal de la Cue si elle cible ce Layer
        if self.cue_type in ("Vidéo", "Image") and self.file_path and self._layers_match(self.layer_name, layer_name):
            cell_dict: Dict[str, Any] = {
                "file_path": self.file_path,
                "media_type": self.cue_type,
                "name": os.path.splitext(os.path.basename(self.file_path))[0] if self.file_path else self.name,
                "opacity": self.opacity,
                "loop": self.loop,
                "hold_last_frame": self.hold_last_frame,
                "blend_mode": self.blend_mode,
                "volume_db": self.volume_db,
                "trim_start": self.trim_start,
                "trim_end": self.trim_end,
            }
            if isinstance(self.media_overrides, dict) and self.media_overrides:
                cell_dict["media_overrides"] = normalize_media_overrides(self.media_overrides)
            return cell_dict
        return None

    def get_cell_media_overrides(self, layer_name: str = "") -> Dict[str, float]:
        """Retourne les réglages locaux normalisés (échelle, position, rotation, opacité, BCS) d'un média."""
        target_lyr = layer_name or self.layer_name
        if isinstance(self.layer_cells, dict) and target_lyr:
            for k, cell in self.layer_cells.items():
                if self._layers_match(k, target_lyr) and isinstance(cell, dict):
                    raw_ov = cell.get("media_overrides")
                    if isinstance(raw_ov, dict) and raw_ov:
                        return normalize_media_overrides(raw_ov)
                    break
        if isinstance(self.media_overrides, dict) and self.media_overrides:
            if not layer_name or self._layers_match(self.layer_name, layer_name):
                return normalize_media_overrides(self.media_overrides)
        return normalize_media_overrides(None)

    def set_cell_media_overrides(self, layer_name: str, overrides: Optional[Dict[str, Any]]) -> Dict[str, float]:
        """Enregistre les réglages locaux d'un média sur `layer_name` (indépendants des réglages globaux du Layer)."""
        norm = normalize_media_overrides(overrides)
        target_lyr = layer_name or self.layer_name
        matched_cell = None
        if isinstance(self.layer_cells, dict) and target_lyr:
            for k, cell in self.layer_cells.items():
                if self._layers_match(k, target_lyr) and isinstance(cell, dict):
                    matched_cell = cell
                    break
        if matched_cell is not None:
            matched_cell["media_overrides"] = dict(norm)
        elif self.cue_type in ("Vidéo", "Image") and self.file_path and target_lyr:
            if not isinstance(self.layer_cells, dict):
                self.layer_cells = {}
            self.layer_cells[target_lyr] = {
                "file_path": self.file_path,
                "media_type": self.cue_type,
                "name": os.path.splitext(os.path.basename(self.file_path))[0] if self.file_path else self.name,
                "opacity": self.opacity,
                "loop": self.loop,
                "hold_last_frame": self.hold_last_frame,
                "blend_mode": self.blend_mode,
                "volume_db": self.volume_db,
                "trim_start": self.trim_start,
                "trim_end": self.trim_end,
                "media_overrides": dict(norm),
            }
        if not layer_name or self._layers_match(self.layer_name, layer_name):
            self.media_overrides = dict(norm)
        return norm

    def reset_cell_media_overrides(self, layer_name: str = "") -> Dict[str, float]:
        """Réinitialise tous les réglages locaux du média aux valeurs neutres par défaut."""
        return self.set_cell_media_overrides(layer_name or self.layer_name, dict(DEFAULT_MEDIA_OVERRIDES))

    def set_cell_for_layer(
        self,
        layer_name: str,
        file_path: str,
        media_type: str = "",
        name: str = "",
        opacity: int = 100,
        loop: bool = True,
        hold_last_frame: bool = True,
        blend_mode: str = "Normal",
    ) -> Dict[str, Any]:
        """Assigne un média (Vidéo ou Image) à un Layer spécifique de cette Colonne SANS écraser les autres Layers."""
        if not isinstance(self.layer_cells, dict):
            self.layer_cells = {}
        # Migrer le média principal existant dans layer_cells s'il était sur un autre Layer pour ne jamais l'écraser
        if (
            self.cue_type in ("Vidéo", "Image")
            and self.file_path
            and self.layer_name
            and not self._layers_match(self.layer_name, layer_name)
        ):
            already_saved = any(self._layers_match(k, self.layer_name) for k in self.layer_cells.keys())
            if not already_saved:
                migrated_cell: Dict[str, Any] = {
                    "file_path": self.file_path,
                    "media_type": self.cue_type,
                    "name": os.path.splitext(os.path.basename(self.file_path))[0] if self.file_path else self.name,
                    "opacity": self.opacity,
                    "loop": self.loop,
                    "hold_last_frame": self.hold_last_frame,
                    "blend_mode": self.blend_mode,
                    "volume_db": self.volume_db,
                    "trim_start": self.trim_start,
                    "trim_end": self.trim_end,
                }
                if isinstance(self.media_overrides, dict) and self.media_overrides:
                    migrated_cell["media_overrides"] = normalize_media_overrides(self.media_overrides)
                self.layer_cells[self.layer_name] = migrated_cell

        detected = self.detect_media_type(file_path) if file_path else ""
        if detected == "Image":
            mtype = "Image"
        else:
            mtype = media_type or detected or "Vidéo"
        if mtype not in ("Vidéo", "Image"):
            mtype = "Vidéo"
        base_name = name or (os.path.splitext(os.path.basename(file_path))[0] if file_path else "Média")

        # Supprimer toute ancienne clé correspondant à ce même Layer (tout en préservant media_overrides si même fichier)
        preserved_overrides: Optional[Dict[str, float]] = None
        new_fp_norm = os.path.normcase(os.path.normpath(file_path)) if file_path else ""
        for k in list(self.layer_cells.keys()):
            if self._layers_match(k, layer_name):
                old_c = self.layer_cells.pop(k, None)
                if isinstance(old_c, dict) and isinstance(old_c.get("media_overrides"), dict):
                    old_fp = str(old_c.get("file_path", "") or "")
                    old_fp_norm = os.path.normcase(os.path.normpath(old_fp)) if old_fp else ""
                    if not new_fp_norm or old_fp_norm == new_fp_norm:
                        preserved_overrides = normalize_media_overrides(old_c.get("media_overrides"))
        if file_path:
            self.set_layer_continued(layer_name, False)

        cell_data: Dict[str, Any] = {
            "file_path": file_path,
            "media_type": mtype,
            "name": base_name,
            "opacity": int(opacity),
            "loop": bool(loop),
            "hold_last_frame": bool(hold_last_frame),
            "blend_mode": blend_mode,
            "volume_db": self.volume_db,
            "trim_start": 0.0,
            "trim_end": 0.0,
        }
        if preserved_overrides is not None:
            cell_data["media_overrides"] = preserved_overrides
        elif isinstance(self.media_overrides, dict) and self.media_overrides and self._layers_match(self.layer_name, layer_name):
            cell_data["media_overrides"] = normalize_media_overrides(self.media_overrides)
        self.layer_cells[layer_name] = cell_data

        # Si la Cue est de type Vidéo/Image (ou n'avait pas encore de fichier principal), synchroniser les champs principaux
        if self.cue_type in ("Vidéo", "Image") or not self.file_path:
            if self.cue_type not in ("Audio", "Fade", "OSC", "OSC/Art-Net", "Wait") or not self.file_path:
                self.cue_type = mtype
            if self.cue_type in ("Vidéo", "Image"):
                self.layer_name = layer_name
                self.file_path = file_path
                self.opacity = int(opacity)
                self.loop = bool(loop)
                self.hold_last_frame = bool(hold_last_frame)
        return cell_data

    def remove_cell_for_layer(self, layer_name: str):
        """Supprime le média présent sur 'layer_name' dans cette Colonne (sans toucher aux autres Layers)."""
        if isinstance(self.layer_cells, dict):
            for k in list(self.layer_cells.keys()):
                if self._layers_match(k, layer_name):
                    self.layer_cells.pop(k, None)

        if self.cue_type in ("Vidéo", "Image") and self._layers_match(self.layer_name, layer_name):
            # S'il reste un autre Layer actif dans layer_cells, le promouvoir comme Layer principal de la Cue
            remaining = [(k, v) for k, v in (self.layer_cells or {}).items() if isinstance(v, dict) and v.get("file_path")]
            if remaining:
                next_lyr, next_cell = remaining[0]
                self.layer_name = next_lyr
                self.file_path = str(next_cell.get("file_path", ""))
                self.cue_type = str(next_cell.get("media_type", "Vidéo"))
                self.opacity = int(next_cell.get("opacity", 100))
                self.loop = bool(next_cell.get("loop", True))
            else:
                self.file_path = ""

    def move_cell_between_layers(self, src_layer_name: str, dst_layer_name: str) -> bool:
        """Déplace la cellule média de 'src_layer_name' vers 'dst_layer_name' dans cette Colonne."""
        if self._layers_match(src_layer_name, dst_layer_name):
            return False
        src_cell = self.get_cell_for_layer(src_layer_name)
        if not src_cell:
            return False
        dst_cell = self.get_cell_for_layer(dst_layer_name)
        self.remove_cell_for_layer(src_layer_name)
        if dst_cell and dst_cell.get("file_path"):
            # Si la destination contenait déjà un média, permuter les deux Layers !
            new_src = self.set_cell_for_layer(
                src_layer_name,
                file_path=str(dst_cell.get("file_path", "")),
                media_type=str(dst_cell.get("media_type", "Vidéo")),
                name=str(dst_cell.get("name", "")),
                opacity=int(dst_cell.get("opacity", 100)),
                loop=bool(dst_cell.get("loop", True)),
                hold_last_frame=bool(dst_cell.get("hold_last_frame", True)),
                blend_mode=str(dst_cell.get("blend_mode", "Normal")),
            )
            if isinstance(dst_cell.get("media_overrides"), dict):
                new_src["media_overrides"] = normalize_media_overrides(dst_cell.get("media_overrides"))
        new_dst = self.set_cell_for_layer(
            dst_layer_name,
            file_path=str(src_cell.get("file_path", "")),
            media_type=str(src_cell.get("media_type", "Vidéo")),
            name=str(src_cell.get("name", "")),
            opacity=int(src_cell.get("opacity", 100)),
            loop=bool(src_cell.get("loop", True)),
            hold_last_frame=bool(src_cell.get("hold_last_frame", True)),
            blend_mode=str(src_cell.get("blend_mode", "Normal")),
        )
        if isinstance(src_cell.get("media_overrides"), dict):
            new_dst["media_overrides"] = normalize_media_overrides(src_cell.get("media_overrides"))
        return True

    def is_layer_continued(self, layer_name: str) -> bool:
        """Retourne True si ce Layer a l'option 'Continuer le média de la colonne précédente' ('->') activée."""
        if not layer_name or not self.continue_previous_layers:
            return False
        target_pref = self._layer_prefix(layer_name)
        for item in self.continue_previous_layers:
            if item == layer_name or (target_pref and self._layer_prefix(item) == target_pref):
                return True
        return False

    def set_layer_continued(self, layer_name: str, enabled: bool):
        """Active ou désactive la continuité inter-colonnes ('->') sur un Layer donné."""
        if not layer_name:
            return
        target_pref = self._layer_prefix(layer_name)
        cleaned = [
            item for item in self.continue_previous_layers
            if item != layer_name and (not target_pref or self._layer_prefix(item) != target_pref)
        ]
        if enabled:
            cleaned.append(layer_name)
        self.continue_previous_layers = cleaned

    def toggle_layer_continued(self, layer_name: str) -> bool:
        """Bascule l'option 'Continuer le média de la colonne précédente' ('->') sur ce Layer."""
        new_state = not self.is_layer_continued(layer_name)
        self.set_layer_continued(layer_name, new_state)
        return new_state

    def is_chapter(self) -> bool:
        """Retourne True si cette ligne est un séparateur de chapitre non jouable."""
        return self.cue_type == "Chapitre"

    def is_playable(self) -> bool:
        """Retourne True si cette Cue peut être déclenchée par GO / Standby / Follow."""
        return self.cue_type != "Chapitre"

    def effective_volume_db(self) -> float:
        """Retourne le gain cible effectif (Volume + Trim dB individuel), borné dans [-60.0, +6.0] dB."""
        vol = float(getattr(self, "volume_db", 0.0) or 0.0)
        trim = float(getattr(self, "trim_db", 0.0) or 0.0)
        if vol <= -59.5:
            return -60.0
        return max(-60.0, min(6.0, vol + trim))

    @staticmethod
    def make_network_send(protocol: str = "OSC", **kwargs) -> Dict[str, Any]:
        """Construit un bloc d'envoi réseau normalisé ('OSC', 'Art-Net', ou 'MIDI')."""
        proto_raw = str(protocol or "OSC").strip()
        low = proto_raw.lower()
        if "art" in low or "dmx" in low:
            proto = "Art-Net"
        elif "midi" in low:
            proto = "MIDI"
        else:
            proto = "OSC"
        sid = str(kwargs.get("id") or uuid.uuid4())
        enabled = bool(kwargs.get("enabled", True))
        if proto == "OSC":
            return {
                "id": sid,
                "protocol": "OSC",
                "enabled": enabled,
                "ip": str(kwargs.get("ip") or "127.0.0.1").strip() or "127.0.0.1",
                "port": max(1, min(65535, int(kwargs.get("port", 53000) or 53000))),
                "address": str(kwargs.get("address") or "/osc/cue/1/start").strip() or "/osc/cue/1/start",
                "value": str(kwargs.get("value", "")).strip(),
            }
        if proto == "Art-Net":
            return {
                "id": sid,
                "protocol": "Art-Net",
                "enabled": enabled,
                "ip": str(kwargs.get("ip") or "127.0.0.1").strip() or "127.0.0.1",
                "universe": max(0, min(32767, int(kwargs.get("universe", 0) or 0))),
                "channel": max(1, min(512, int(kwargs.get("channel", 1) or 1))),
                "value": max(0, min(255, int(kwargs.get("value", 255) if kwargs.get("value") is not None else 255))),
                "fade_enabled": bool(kwargs.get("fade_enabled", False)),
            }
        mtype = str(kwargs.get("msg_type") or "Note").strip()
        if mtype not in ("Note", "CC", "PC"):
            mtype = "Note"
        return {
            "id": sid,
            "protocol": "MIDI",
            "enabled": enabled,
            "device": str(kwargs.get("device") or "").strip(),
            "msg_type": mtype,
            "channel": max(1, min(16, int(kwargs.get("channel", 1) or 1))),
            "number": max(0, min(127, int(kwargs.get("number", 60) if kwargs.get("number") is not None else 60))),
            "value": max(0, min(127, int(kwargs.get("value", 127) if kwargs.get("value") is not None else 127))),
        }

    def sync_legacy_network_fields_from_sends(self):
        """Maintient la rétrocompatibilité des champs historiques (osc_*, artnet_*, midi_out_*, send_*_on_trigger)
        avec la liste modulaire `network_sends`."""
        sends = [s for s in (self.network_sends or []) if isinstance(s, dict)]
        osc_enabled = [s for s in sends if s.get("protocol") == "OSC" and s.get("enabled", True)]
        art_enabled = [s for s in sends if s.get("protocol") == "Art-Net" and s.get("enabled", True)]
        midi_enabled = [s for s in sends if s.get("protocol") == "MIDI" and s.get("enabled", True)]

        self.send_osc_on_trigger = bool(osc_enabled)
        self.send_artnet_on_trigger = bool(art_enabled)
        self.send_midi_on_trigger = bool(midi_enabled)

        if osc_enabled:
            s0 = osc_enabled[0]
            self.osc_ip = str(s0.get("ip") or self.osc_ip)
            self.osc_port = max(1, min(65535, int(s0.get("port", self.osc_port) or 53000)))
            self.osc_address = str(s0.get("address") or self.osc_address)
        if art_enabled:
            a0 = art_enabled[0]
            if not osc_enabled and a0.get("ip"):
                self.osc_ip = str(a0.get("ip"))
            self.artnet_universe = max(0, min(32767, int(a0.get("universe", 0) or 0)))
            self.artnet_channel = max(1, min(512, int(a0.get("channel", 1) or 1)))
            self.artnet_value = max(0, min(255, int(a0.get("value", 255) if a0.get("value") is not None else 255)))
            self.artnet_fade_enabled = bool(a0.get("fade_enabled", False))
        if midi_enabled:
            m0 = midi_enabled[0]
            self.midi_out_device = str(m0.get("device") or "")
            self.midi_out_type = str(m0.get("msg_type") or "Note")
            self.midi_out_channel = max(1, min(16, int(m0.get("channel", 1) or 1)))
            self.midi_out_number = max(0, min(127, int(m0.get("number", 60) if m0.get("number") is not None else 60)))
            self.midi_out_value = max(0, min(127, int(m0.get("value", 127) if m0.get("value") is not None else 127)))

    def get_effective_network_sends(self) -> List[Dict[str, Any]]:
        """Retourne la liste des envois réseau actifs (liste `network_sends` ou migration transparente à la volée)."""
        if isinstance(self.network_sends, list) and len(self.network_sends) > 0:
            return [s for s in self.network_sends if isinstance(s, dict)]
        migrated: List[Dict[str, Any]] = []
        if self.cue_type in ("OSC", "OSC/Art-Net") or bool(getattr(self, "send_osc_on_trigger", False)):
            if str(getattr(self, "osc_address", "") or "").strip():
                migrated.append(self.make_network_send(
                    "OSC",
                    enabled=True,
                    ip=self.osc_ip,
                    port=self.osc_port,
                    address=self.osc_address,
                ))
        if bool(getattr(self, "send_artnet_on_trigger", False)):
            migrated.append(self.make_network_send(
                "Art-Net",
                enabled=True,
                ip=self.osc_ip,
                universe=self.artnet_universe,
                channel=self.artnet_channel,
                value=self.artnet_value,
                fade_enabled=self.artnet_fade_enabled,
            ))
        if bool(getattr(self, "send_midi_on_trigger", False)):
            migrated.append(self.make_network_send(
                "MIDI",
                enabled=True,
                device=self.midi_out_device,
                msg_type=self.midi_out_type,
                channel=self.midi_out_channel,
                number=self.midi_out_number,
                value=self.midi_out_value,
            ))
        return migrated

    def has_outbound_triggers(self) -> bool:
        """Retourne True si la Cue déclenche au moins une sortie OSC, Art-Net ou MIDI."""
        if isinstance(self.network_sends, list) and any(
            isinstance(s, dict) and s.get("enabled", True) for s in self.network_sends
        ):
            return True
        return bool(
            self.cue_type in ("OSC", "OSC/Art-Net")
            or getattr(self, "send_osc_on_trigger", False)
            or getattr(self, "send_artnet_on_trigger", False)
            or getattr(self, "send_midi_on_trigger", False)
        )

    def has_missing_media(self) -> bool:
        """Retourne True si un fichier média référencé par cette Cue ou ses cellules Layer est introuvable sur le disque."""
        if self.cue_type == "Chapitre":
            return False
        if self.cue_type in ("Audio", "Vidéo", "Image") and self.file_path:
            if not os.path.exists(self.file_path):
                return True
        if isinstance(self.layer_cells, dict):
            for cell in self.layer_cells.values():
                if isinstance(cell, dict):
                    fp = str(cell.get("file_path", "")).strip()
                    if fp and not os.path.exists(fp):
                        return True
        return False

    def display_target(self) -> str:
        """Retourne le texte affiché dans la colonne 'Cible / Fichier' (avec indicateur ⚠ si fichier introuvable)."""
        if self.cue_type == "Chapitre":
            return "— Séparateur de chapitre —"
        extra_layers = 0
        if isinstance(self.layer_cells, dict):
            active_cells = [k for k, v in self.layer_cells.items() if isinstance(v, dict) and v.get("file_path")]
            if self.cue_type in ("Vidéo", "Image"):
                extra_layers = max(0, len(active_cells) - (1 if any(self._layers_match(k, self.layer_name) for k in active_cells) else 0))
            else:
                extra_layers = len(active_cells)
        extra_tag = f" [+{extra_layers} Layer{'s' if extra_layers > 1 else ''}]" if extra_layers > 0 else ""
        warn_prefix = "⚠ " if self.has_missing_media() else ""

        if self.cue_type == "Audio":
            base = os.path.basename(self.file_path) if self.file_path else "Aucun fichier audio"
            return f"{warn_prefix}{base}{extra_tag}"
        elif self.cue_type == "Vidéo":
            base = os.path.basename(self.file_path) if self.file_path else "Aucun fichier vidéo"
            short_layer = self.layer_name.split(":")[0] if ":" in self.layer_name else self.layer_name
            return f"{warn_prefix}{base} ({short_layer}){extra_tag}"
        elif self.cue_type == "Image":
            base = os.path.basename(self.file_path) if self.file_path else "Aucune image"
            short_layer = self.layer_name.split(":")[0] if ":" in self.layer_name else self.layer_name
            return f"{warn_prefix}{base} ({short_layer}){extra_tag}"
        elif self.cue_type == "Fade":
            cible = f"Cue {self.target_cue_num}" if self.target_cue_num else "Cue active"
            parts = []
            if bool(getattr(self, "fade_audio_enabled", True)):
                parts.append(f"Vol {self.target_volume_db:+.0f}dB" if self.target_volume_db != 0 else "Vol 0dB")
            if bool(getattr(self, "fade_video_enabled", False)):
                parts.append(f"Opac {int(getattr(self, 'target_opacity', 0))}%")
            if not parts:
                parts.append(f"Vol {self.target_volume_db:+.0f}dB")
            stop_tag = " ⏹" if bool(getattr(self, "fade_stop_target", False)) else ""
            res = f"{cible} ({' • '.join(parts)}){stop_tag}"
            return f"{res}{extra_tag}"
        elif self.cue_type in ("OSC", "OSC/Art-Net"):
            active_sends = [s for s in self.get_effective_network_sends() if s.get("enabled", True)]
            if len(active_sends) > 1:
                first = active_sends[0]
                p0 = first.get("protocol", "OSC")
                if p0 == "OSC":
                    head = f"{first.get('address', '')} ({first.get('ip', '')}:{first.get('port', 53000)})"
                elif p0 == "Art-Net":
                    head = f"DMX U{first.get('universe', 0)} Ch{first.get('channel', 1)}={first.get('value', 0)}"
                else:
                    head = f"MIDI {first.get('msg_type', 'Note')} Ch{first.get('channel', 1)} #{first.get('number', 60)}"
                return f"{head} [+{len(active_sends) - 1} envoi(s)]{extra_tag}"
            if len(active_sends) == 1:
                s0 = active_sends[0]
                p0 = s0.get("protocol", "OSC")
                if p0 == "Art-Net":
                    return f"DMX U{s0.get('universe', 0)} Ch{s0.get('channel', 1)}={s0.get('value', 0)} ({s0.get('ip', '')}){extra_tag}"
                if p0 == "MIDI":
                    return f"MIDI {s0.get('msg_type', 'Note')} Ch{s0.get('channel', 1)} #{s0.get('number', 60)}={s0.get('value', 127)}{extra_tag}"
                return f"{s0.get('address', self.osc_address)} ({s0.get('ip', self.osc_ip)}:{s0.get('port', self.osc_port)}){extra_tag}"
            return f"{self.osc_address} ({self.osc_ip}:{self.osc_port}){extra_tag}"
        elif self.cue_type == "Wait":
            return f"Pause de {self.duration:.1f}s{extra_tag}"
        elif self.cue_type == "Macro":
            if int(getattr(self, "macro_num", 0) or 0) > 0:
                return f"⚡ Macro #{int(self.macro_num)}{extra_tag}"
            return f"⚡ Aucune Macro assignée{extra_tag}"
        return f"{warn_prefix}{self.file_path or '--'}{extra_tag}"

    def display_type(self) -> str:
        """Retourne le libellé du type de Cue."""
        if self.cue_type == "OSC":
            return "OSC/Art-Net"
        return self.cue_type

    def display_next_action(self) -> str:
        """Retourne le libellé formaté de l'action suivante."""
        if self.cue_type == "Chapitre":
            return ""
        if self.next_action == "Auto-Continue":
            return "Auto-Continue (↓)"
        return self.next_action

    @staticmethod
    def format_time_short(seconds: float) -> str:
        """Format court dynamique selon le mode Timecode choisi dans les Paramètres."""
        if seconds < 0:
            seconds = 0.0
        fmt = _ACTIVE_SETTINGS.timecode_format
        fps = max(1, int(_ACTIVE_SETTINGS.timecode_fps))
        if fmt == "seconds":
            return f"{seconds:.2f} s"
        if fmt == "frames":
            total_frames = int(round(seconds * fps))
            return f"{total_frames} img"
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        frac = seconds - math.floor(seconds)
        if fmt == "smpte":
            frames = min(fps - 1, int(round(frac * fps)))
            return f"{mins:02d}:{secs:02d}:{frames:02d}"
        if fmt == "mixed":
            frames = min(fps - 1, int(round(frac * fps)))
            return f"{mins:02d}:{secs:02d}:{frames:02d} ({seconds:.1f}s)"
        centis = min(99, int(round(frac * 100)))
        return f"{mins:02d}:{secs:02d}.{centis:02d}"

    @staticmethod
    def format_time_long(seconds: float) -> str:
        """Format long dynamique (Afficheurs principaux & Durées) selon les Paramètres."""
        if seconds <= 0:
            return "--:--.--"
        fmt = _ACTIVE_SETTINGS.timecode_format
        fps = max(1, int(_ACTIVE_SETTINGS.timecode_fps))
        if fmt == "seconds":
            return f"{seconds:06.2f} s"
        if fmt == "frames":
            total_frames = int(round(seconds * fps))
            return f"{total_frames} img ({fps}fps)"
        hrs = int(seconds // 3600)
        mins = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        frac = seconds - math.floor(seconds)
        if fmt == "smpte":
            frames = min(fps - 1, int(round(frac * fps)))
            return f"{hrs:02d}:{mins:02d}:{secs:02d}:{frames:02d}"
        if fmt == "mixed":
            frames = min(fps - 1, int(round(frac * fps)))
            return f"{mins:02d}:{secs:02d}:{frames:02d} ({seconds:.1f}s)"
        centis = min(99, int(round(frac * 100)))
        return f"{hrs:02d}:{mins:02d}:{secs:02d}.{centis:02d}"

    def display_duration(self) -> str:
        """Retourne la durée formatée selon le type de cue (avec Temps Passé | Temps Restant en lecture, ou ∞)."""
        if self.cue_type == "Chapitre":
            return ""
        if self.cue_type == "Image" and self.duration <= 0:
            if self.status == "Active":
                return f"⏱ +{self.format_time_short(self.elapsed_time)}  ∞"
            return "∞"
        if self.cue_type in ("Audio", "Vidéo") and self.duration <= 0:
            if self.status == "Active":
                return f"▶ {self.format_time_short(self.elapsed_time)}  ∞"
            return "∞"
        if self.cue_type in ("OSC", "OSC/Art-Net", "Macro") and self.duration <= 0:
            return "—"
        if self.status == "Active" and self.duration > 0:
            rem = max(0.0, self.duration - self.elapsed_time)
            return f"▶ {self.format_time_short(self.elapsed_time)} | -{self.format_time_short(rem)}"
        if self.cue_type == "Fade":
            return f"{self.format_time_short(self.duration)} ({self.fade_curve})"
        is_cropped = (
            self.cue_type in ("Audio", "Vidéo")
            and (self.trim_start > 0.05 or (self.media_duration > 0 and 0 < self.trim_end < self.media_duration - 0.05))
        )
        base_dur = self.format_time_long(self.duration)
        return f"{base_dur} ✂" if is_cropped else base_dur

    @property
    def note(self) -> str:
        """Alias rétrocompatible de la Note de régie libre ('notes' / 'note')."""
        return self.notes

    @note.setter
    def note(self, value: str):
        self.notes = str(value or "")

    def to_dict(self) -> Dict[str, Any]:
        """Convertit la Cue en dictionnaire sérialisable JSON."""
        data = asdict(self)
        data["note"] = self.notes
        # Réinitialiser les états volatiles pour la sauvegarde
        data["status"] = "Standby"
        data["pre_wait_elapsed"] = 0.0
        data["elapsed_time"] = 0.0
        data["current_volume_db"] = self.effective_volume_db()
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Cue":
        """Crée une instance Cue depuis un dictionnaire JSON (rétrocompatible 'note' / 'notes' / anciens .qst)."""
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        if not filtered.get("notes") and isinstance(data.get("note"), str):
            filtered["notes"] = data["note"]
        cue = cls(**filtered)
        if cue.notes is None:
            cue.notes = ""
        cue.trim_db = round(max(-24.0, min(12.0, float(getattr(cue, "trim_db", 0.0) or 0.0))), 2)
        if not cue.chapter_color or not isinstance(cue.chapter_color, str):
            cue.chapter_color = "#2A4365"
        cue.midi_out_channel = max(1, min(16, int(getattr(cue, "midi_out_channel", 1) or 1)))
        cue.midi_out_number = max(0, min(127, int(getattr(cue, "midi_out_number", 60) or 0)))
        cue.midi_out_value = max(0, min(127, int(getattr(cue, "midi_out_value", 127) or 0)))
        cue.macro_num = max(0, int(getattr(cue, "macro_num", 0) or 0))
        if cue.macro_id is None:
            cue.macro_id = ""
        # Migration transparente rétrocompatible vers `network_sends` pour les anciens fichiers .qst
        if "network_sends" in data and isinstance(data.get("network_sends"), list):
            normalized_sends: List[Dict[str, Any]] = []
            for raw_s in data["network_sends"]:
                if isinstance(raw_s, dict):
                    normalized_sends.append(
                        cls.make_network_send(**{**raw_s, "protocol": raw_s.get("protocol", "OSC")})
                    )
            cue.network_sends = normalized_sends
            if normalized_sends:
                cue.sync_legacy_network_fields_from_sends()
        else:
            migrated_sends: List[Dict[str, Any]] = []
            if cue.cue_type in ("OSC", "OSC/Art-Net") or bool(getattr(cue, "send_osc_on_trigger", False)):
                if str(cue.osc_address or "").strip():
                    migrated_sends.append(cls.make_network_send(
                        "OSC",
                        enabled=True,
                        ip=cue.osc_ip,
                        port=cue.osc_port,
                        address=cue.osc_address,
                    ))
            if bool(getattr(cue, "send_artnet_on_trigger", False)):
                migrated_sends.append(cls.make_network_send(
                    "Art-Net",
                    enabled=True,
                    ip=cue.osc_ip,
                    universe=cue.artnet_universe,
                    channel=cue.artnet_channel,
                    value=cue.artnet_value,
                    fade_enabled=cue.artnet_fade_enabled,
                ))
            if bool(getattr(cue, "send_midi_on_trigger", False)):
                migrated_sends.append(cls.make_network_send(
                    "MIDI",
                    enabled=True,
                    device=cue.midi_out_device,
                    msg_type=cue.midi_out_type,
                    channel=cue.midi_out_channel,
                    number=cue.midi_out_number,
                    value=cue.midi_out_value,
                ))
            for act in (cue.simultaneous_actions or []):
                if not isinstance(act, dict):
                    continue
                atype = str(act.get("type", "")).upper()
                if atype == "OSC" and act.get("address"):
                    migrated_sends.append(cls.make_network_send(
                        "OSC",
                        enabled=True,
                        ip=act.get("ip", cue.osc_ip),
                        port=act.get("port", cue.osc_port),
                        address=act.get("address", "/osc/cue"),
                    ))
                elif atype == "ARTNET":
                    migrated_sends.append(cls.make_network_send(
                        "Art-Net",
                        enabled=True,
                        ip=act.get("ip", cue.osc_ip),
                        universe=act.get("universe", cue.artnet_universe),
                        channel=act.get("channel", 1),
                        value=act.get("value", 255),
                    ))
            cue.network_sends = migrated_sends
        if not isinstance(cue.media_overrides, dict):
            cue.media_overrides = {}
        elif cue.media_overrides:
            cue.media_overrides = normalize_media_overrides(cue.media_overrides)
        cue.status = "Standby"
        cue.pre_wait_elapsed = 0.0
        cue.elapsed_time = 0.0
        cue.current_volume_db = cue.effective_volume_db()
        return cue


@dataclass
class ProjectionSurface:
    """Surface physique de vidéo-projection (Géométrie 4 coins / Corner Pin / Keystone GPU)."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Surface 1: Cyclo Fond"
    tl_x: int = 0
    tl_y: int = 0
    tr_x: int = 1920
    tr_y: int = 0
    bl_x: int = 0
    bl_y: int = 1080
    br_x: int = 1920
    br_y: int = 1080
    canvas_opacity: int = 100
    show_grid: bool = False
    show_calibration: bool = False
    ref_width: int = 1920
    ref_height: int = 1080
    # Routage vers une sortie vidéo (0 = Sortie 1 par défaut, 1 = Sortie 2, ..., -1 = Toutes les sorties)
    output_index: int = 0
    # Paramètres Soft-Edge GPU par surface (largeurs normalisées 0.0..0.50 et courbe/gamma 0.5..4.0)
    soft_edge_left: float = 0.0
    soft_edge_right: float = 0.0
    soft_edge_top: float = 0.0
    soft_edge_bottom: float = 0.0
    soft_edge_gamma: float = 2.0

    def __post_init__(self):
        if self.show_grid or self.show_calibration:
            self.show_grid = True
            self.show_calibration = True
        try:
            self.output_index = max(-1, min(5, int(self.output_index)))
        except (TypeError, ValueError):
            self.output_index = 0
        for attr in ("soft_edge_left", "soft_edge_right", "soft_edge_top", "soft_edge_bottom"):
            try:
                setattr(self, attr, round(max(0.0, min(0.5, float(getattr(self, attr, 0.0) or 0.0))), 4))
            except (TypeError, ValueError):
                setattr(self, attr, 0.0)
        try:
            self.soft_edge_gamma = round(max(0.5, min(4.0, float(getattr(self, "soft_edge_gamma", 2.0) or 2.0))), 2)
        except (TypeError, ValueError):
            self.soft_edge_gamma = 2.0

    def reset_soft_edge(self):
        """Réinitialise le Soft-Edge de la surface (bords à 0 %, gamma 2.0)."""
        self.soft_edge_left = 0.0
        self.soft_edge_right = 0.0
        self.soft_edge_top = 0.0
        self.soft_edge_bottom = 0.0
        self.soft_edge_gamma = 2.0

    def applies_to_output(self, output_index: Optional[int]) -> bool:
        """Retourne True si cette surface doit être rendue sur la sortie vidéo `output_index`."""
        if output_index is None:
            return True
        oidx = int(getattr(self, "output_index", 0))
        if oidx < 0:
            return True
        return oidx == int(output_index)

    @property
    def show_mire(self) -> bool:
        """État unifié de la Mire complète (cadrage + calibration), rétrocompatible show_grid / show_calibration."""
        return bool(self.show_grid or self.show_calibration)

    @show_mire.setter
    def show_mire(self, value: bool):
        state = bool(value)
        self.show_grid = state
        self.show_calibration = state

    def reset_corners(self):
        """Réinitialise les 4 coins sur le plein cadre de référence (1920x1080)."""
        self.tl_x, self.tl_y = 0, 0
        self.tr_x, self.tr_y = self.ref_width, 0
        self.bl_x, self.bl_y = 0, self.ref_height
        self.br_x, self.br_y = self.ref_width, self.ref_height

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProjectionSurface":
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        mire_on = bool(
            data.get("show_mire", False)
            or data.get("show_grid", False)
            or data.get("show_calibration", False)
        )
        filtered["show_grid"] = mire_on
        filtered["show_calibration"] = mire_on
        if "output_index" in filtered:
            try:
                filtered["output_index"] = max(-1, min(5, int(filtered["output_index"])))
            except (TypeError, ValueError):
                filtered["output_index"] = 0
        return cls(**filtered)


@dataclass
class VideoLayer:
    """Calque vidéo empilable (esprit Millumin) ciblant une Surface de projection."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Layer 1: Cyclo Fond"
    surface_name: str = "Surface 1: Cyclo Fond"
    visible: bool = True
    locked: bool = False
    opacity: int = 100          # Opacité maître du Layer (0 à 100 %)
    blend_mode: str = "Normal"  # "Normal", "Add", "Multiply", "Screen"
    color: str = ""             # Couleur personnalisée dédiée au Layer (code hex ex. "#60A5FA")

    # États temps réel (non persistants)
    activity_level: float = 0.0
    active_cue_name: str = ""

    def effective_color(self, fallback_idx: int = 0) -> str:
        """Retourne la couleur hex valide du Layer (ou une couleur de la palette par défaut)."""
        raw = str(getattr(self, "color", "") or "").strip()
        if raw.startswith("#") and len(raw) in (4, 7):
            return raw
        return DEFAULT_LAYER_COLORS[abs(int(fallback_idx)) % len(DEFAULT_LAYER_COLORS)]

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("activity_level", None)
        d.pop("active_cue_name", None)
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VideoLayer":
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        layer = cls(**filtered)
        if layer.color is None:
            layer.color = ""
        layer.activity_level = 0.0
        layer.active_cue_name = ""
        return layer


MASK_UV_MIN: float = -0.75
MASK_UV_MAX: float = 1.75


def clamp_mask_uv(val: float) -> float:
    """Borne une coordonnée UV de masque sur la plage étendue hors-surface [-0.75, +1.75]."""
    try:
        v = float(val)
        if not math.isfinite(v):
            return 0.5
    except (TypeError, ValueError):
        return 0.5
    return round(max(MASK_UV_MIN, min(MASK_UV_MAX, v)), 4)


@dataclass
class VectorMask:
    """Masque Vectoriel & Calque d'Effets Localisés (Triangle, Rectangle, Polygone N-points, Cercle/Ellipse)
    avec Shade/Feather (fondu progressif des bords) et 3 modes :
    - 'subtractive' : Découpe / Masque Noir
    - 'additive'    : Cache / Zone Colorée
    - 'fx'          : Effet Localisé (Flou, Luminosité, Contraste, Saturation, Teinte/Chrominance)."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Masque 1"
    enabled: bool = True
    locked: bool = False
    target_surface: str = "Toutes les Surfaces"  # ou le nom d'une Surface spécifique
    target_layers_mode: str = "all"              # "all" = Tous les layers (global), "specific" = Layers ciblés
    target_layers: List[str] = field(default_factory=list)  # Noms des Layers ciblés en mode "specific"
    shape_type: str = "rectangle"                # "triangle", "rectangle", "polygon", "circle"
    points: List[List[float]] = field(default_factory=lambda: [
        [0.25, 0.25],
        [0.75, 0.25],
        [0.75, 0.75],
        [0.25, 0.75],
    ])
    mask_mode: str = "subtractive"               # "subtractive", "additive", "fx"
    inverted: bool = False
    feather: float = 0.04                        # Shade / Feather (ratio normalisé 0.00 à 0.35)
    corner_radius: float = 0.0                   # Arrondi Bézier des angles (0.0 = angles vifs, 1.0 = arrondi maximal)
    opacity: float = 1.0                         # 0.0 à 1.0
    color: str = "#000000"                       # Code hex (#000000 par défaut ou couleur additive)
    fx_params: Dict[str, float] = field(default_factory=lambda: {
        "blur": 0.0,        # 0.0 à 1.0 (Flou localisé)
        "brightness": 0.0,  # -1.0 à +1.0 (Luminosité)
        "contrast": 1.0,    # 0.0 à 3.0 (Contraste, neutre = 1.0)
        "saturation": 1.0,  # 0.0 à 3.0 (Saturation, neutre = 1.0, 0.0 = N&B)
        "hue_shift": 0.0,   # -180.0 à +180.0 degrés (Teinte / Chrominance)
    })

    @staticmethod
    def default_points_for_shape(shape_type: str) -> List[List[float]]:
        if shape_type == "triangle":
            return [[0.50, 0.20], [0.78, 0.78], [0.22, 0.78]]
        elif shape_type == "rectangle":
            return [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]
        elif shape_type == "circle":
            # Point 0 = Centre (cx, cy), Point 1 = Poignée Rayon X (cx+rx, cy), Point 2 = Poignée Rayon Y (cx, cy+ry)
            return [[0.50, 0.50], [0.74, 0.50], [0.50, 0.74]]
        else:
            # Polygone libre N-points (5 sommets initiaux extensibles sans limite)
            return [
                [0.50, 0.18],
                [0.80, 0.38],
                [0.70, 0.80],
                [0.30, 0.80],
                [0.20, 0.38],
            ]

    def set_shape_type(self, new_shape: str):
        self.shape_type = new_shape
        self.points = self.default_points_for_shape(new_shape)

    def add_point_on_longest_or_after(self, after_idx: int = -1) -> int:
        """Ajoute un nouveau sommet libre (convertit en polygone N-points si nécessaire)."""
        if self.shape_type in ("triangle", "rectangle"):
            self.shape_type = "polygon"
        elif self.shape_type == "circle":
            # Convertir l'ellipse en polygone à 8 sommets avant d'ajouter
            cx, cy = self.points[0] if self.points else (0.5, 0.5)
            rx = abs(self.points[1][0] - cx) if len(self.points) > 1 else 0.24
            ry = abs(self.points[2][1] - cy) if len(self.points) > 2 else 0.24
            self.points = [
                [clamp_mask_uv(cx + rx * math.cos(a)),
                 clamp_mask_uv(cy + ry * math.sin(a))]
                for a in (i * 2.0 * math.pi / 8.0 for i in range(8))
            ]
            self.shape_type = "polygon"

        n = len(self.points)
        if n < 2:
            self.points = self.default_points_for_shape("polygon")
            return 0

        if 0 <= after_idx < n:
            i1 = after_idx
            i2 = (after_idx + 1) % n
        else:
            # Trouver le segment le plus long pour y insérer un sommet au milieu
            best_i = 0
            best_d = -1.0
            for i in range(n):
                p1 = self.points[i]
                p2 = self.points[(i + 1) % n]
                d = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                if d > best_d:
                    best_d = d
                    best_i = i
            i1 = best_i
            i2 = (best_i + 1) % n

        mx = round((self.points[i1][0] + self.points[i2][0]) * 0.5, 4)
        my = round((self.points[i1][1] + self.points[i2][1]) * 0.5, 4)
        insert_pos = i1 + 1
        self.points.insert(insert_pos, [mx, my])
        return insert_pos

    def remove_point(self, idx: int) -> bool:
        """Supprime un sommet d'un polygone (en gardant au minimum 3 sommets)."""
        if self.shape_type == "circle" or len(self.points) <= 3:
            return False
        if 0 <= idx < len(self.points):
            self.points.pop(idx)
            if len(self.points) == 3 and self.shape_type == "rectangle":
                self.shape_type = "triangle"
            elif self.shape_type == "rectangle" and len(self.points) != 4:
                self.shape_type = "polygon"
            return True
        return False

    def bezier_corner_segments(
        self, aspect: float = 16.0 / 9.0
    ) -> List[Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]]:
        """Pour chaque sommet P_i d'un masque polygonal avec corner_radius > 0, retourne (A_i, P_i, B_i)
        où A_i est le point de tangence entrant, P_i le point de contrôle Bézier quadratique et B_i le point sortant."""
        pts = self.points if len(self.points) >= 3 else self.default_points_for_shape(self.shape_type)
        n = len(pts)
        r = max(0.0, min(1.0, float(getattr(self, "corner_radius", 0.0) or 0.0)))
        if n < 3 or r <= 0.001 or self.shape_type == "circle":
            return []
        sx = max(0.25, float(aspect))
        corners = []
        for i in range(n):
            px, py = float(pts[i][0]), float(pts[i][1])
            prev_x, prev_y = float(pts[(i - 1) % n][0]), float(pts[(i - 1) % n][1])
            next_x, next_y = float(pts[(i + 1) % n][0]), float(pts[(i + 1) % n][1])

            l_prev = math.hypot((prev_x - px) * sx, prev_y - py)
            l_next = math.hypot((next_x - px) * sx, next_y - py)
            if l_prev < 1e-6 or l_next < 1e-6:
                corners.append(((px, py), (px, py), (px, py)))
                continue

            d_eff = 0.48 * r * min(l_prev, l_next)
            t_prev = min(0.49, d_eff / l_prev)
            t_next = min(0.49, d_eff / l_next)
            ax = px + (prev_x - px) * t_prev
            ay = py + (prev_y - py) * t_prev
            bx = px + (next_x - px) * t_next
            by = py + (next_y - py) * t_next
            corners.append(((ax, ay), (px, py), (bx, by)))
        return corners

    def effective_polygon_points(
        self, segments_per_corner: int = 6, aspect: float = 16.0 / 9.0
    ) -> List[Tuple[float, float]]:
        """Retourne la liste des sommets (u, v) effectifs du contour (avec échantillonnage Bézier si corner_radius > 0)."""
        pts = self.points if len(self.points) >= 3 else self.default_points_for_shape(self.shape_type)
        r = max(0.0, min(1.0, float(getattr(self, "corner_radius", 0.0) or 0.0)))
        if self.shape_type == "circle" or r <= 0.001 or len(pts) < 3:
            return [(float(p[0]), float(p[1])) for p in pts]
        corners = self.bezier_corner_segments(aspect=aspect)
        if not corners:
            return [(float(p[0]), float(p[1])) for p in pts]
        segs = max(2, int(segments_per_corner))
        out: List[Tuple[float, float]] = []
        for (ax, ay), (px, py), (bx, by) in corners:
            for k in range(segs + 1):
                t = k / float(segs)
                mt = 1.0 - t
                qx = mt * mt * ax + 2.0 * mt * t * px + t * t * bx
                qy = mt * mt * ay + 2.0 * mt * t * py + t * t * by
                if not out or math.hypot(qx - out[-1][0], qy - out[-1][1]) > 1e-5:
                    out.append((qx, qy))
        if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= 1e-5:
            out.pop()
        return out if len(out) >= 3 else [(float(p[0]), float(p[1])) for p in pts]

    def is_global_layers(self) -> bool:
        """Retourne True si le masque s'applique en surcouche globale sur tous les layers."""
        return (
            str(getattr(self, "target_layers_mode", "all") or "all").strip().lower() != "specific"
            or not getattr(self, "target_layers", None)
        )

    def applies_to_layer(self, layer_name: str) -> bool:
        """Retourne True si ce masque doit s'appliquer au Layer indiqué."""
        if self.is_global_layers():
            return True
        if not layer_name:
            return False
        for tgt in self.target_layers:
            if tgt == layer_name:
                return True
        for tgt in self.target_layers:
            # Tolérer la correspondance par préfixe uniquement si l'un des deux noms n'a pas de suffixe spécifique après ':'
            if (":" not in tgt or ":" not in layer_name) and Cue._layers_match(tgt, layer_name):
                return True
        return False

    def layer_scope_summary(self) -> str:
        """Retourne un libellé court et lisible de la portée Layers du masque."""
        if self.is_global_layers():
            return "Global (Tous les layers)"
        names = [str(n).strip() for n in self.target_layers if str(n).strip()]
        if not names:
            return "Global (Tous les layers)"
        short = [n.split(":")[0].strip() if ":" in n else n for n in names]
        if len(short) == 1:
            return short[0]
        if len(short) == 2:
            return f"{short[0]}, {short[1]}"
        return f"{short[0]} +{len(short) - 1}"

    def revision_signature(self) -> tuple:
        """Signature immuable permettant de mettre en cache la texture SDF du masque sur GPU."""
        pts_tuple = tuple((round(float(p[0]), 4), round(float(p[1]), 4)) for p in self.points)
        return (
            self.shape_type,
            pts_tuple,
            round(float(self.feather), 4),
            round(float(getattr(self, "corner_radius", 0.0) or 0.0), 4),
            bool(self.inverted),
        )

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if self.is_global_layers():
            d["target_layers_mode"] = "all"
            d["target_layers"] = []
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VectorMask":
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        m = cls(**filtered)
        m.corner_radius = max(0.0, min(1.0, float(getattr(m, "corner_radius", 0.0) or 0.0)))
        mode_raw = str(getattr(m, "target_layers_mode", "all") or "all").strip().lower()
        raw_tgts = getattr(m, "target_layers", None)
        cleaned_tgts: List[str] = []
        if isinstance(raw_tgts, list):
            for entry in raw_tgts:
                s = str(entry or "").strip()
                if s and s not in cleaned_tgts:
                    cleaned_tgts.append(s)
        if mode_raw == "specific" and cleaned_tgts:
            m.target_layers_mode = "specific"
            m.target_layers = cleaned_tgts
        else:
            m.target_layers_mode = "all"
            m.target_layers = []
        default_fx = {
            "blur": 0.0,
            "brightness": 0.0,
            "contrast": 1.0,
            "saturation": 1.0,
            "hue_shift": 0.0,
        }
        if not isinstance(m.fx_params, dict):
            m.fx_params = dict(default_fx)
        else:
            for k, v in default_fx.items():
                m.fx_params.setdefault(k, v)
        if not m.points or len(m.points) < 3:
            m.points = cls.default_points_for_shape(m.shape_type)
        else:
            cleaned_pts: List[List[float]] = []
            for p in m.points:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    cleaned_pts.append([clamp_mask_uv(p[0]), clamp_mask_uv(p[1])])
            m.points = cleaned_pts if len(cleaned_pts) >= 3 else cls.default_points_for_shape(m.shape_type)
        return m


# Alias pour compatibilité directe
Mask = VectorMask


def ensure_demo_media(base_dir: str) -> str:
    """Génère un fichier audio .wav d'ambiance stéréo chaleureux si absent,
    afin que le test du bouton GO produise immédiatement du son réel."""
    media_dir = os.path.join(base_dir, "media")
    os.makedirs(media_dir, exist_ok=True)
    wav_path = os.path.join(media_dir, "ambiance_intro.wav")

    if not os.path.exists(wav_path):
        sample_rate = 44100
        duration_sec = 12.0  # Boucle ou extrait d'ambiance sonore
        num_samples = int(sample_rate * duration_sec)
        try:
            import numpy as np
            t = np.linspace(0, duration_sec, num_samples, endpoint=False)
            # Accord nappes synthétiques chaleureuses (Do majeur 7 / Fa majeur 9)
            freqs = [130.81, 196.00, 246.94, 293.66, 392.00]
            left = np.zeros_like(t)
            right = np.zeros_like(t)
            for idx, f in enumerate(freqs):
                mod = 1.0 + 0.15 * np.sin(2 * np.pi * (0.2 + idx * 0.07) * t)
                wave_l = np.sin(2 * np.pi * f * t) * mod
                wave_r = np.sin(2 * np.pi * (f * 1.002) * t + 0.4 * idx) * mod
                left += wave_l / len(freqs)
                right += wave_r / len(freqs)

            # Enveloppe douce d'attaque et de relâchement
            env = np.ones_like(t)
            fade_samples = int(sample_rate * 1.2)
            env[:fade_samples] = np.linspace(0.0, 1.0, fade_samples)
            env[-fade_samples:] = np.linspace(1.0, 0.2, fade_samples)

            left = np.clip(left * env * 0.45, -1.0, 1.0)
            right = np.clip(right * env * 0.45, -1.0, 1.0)

            stereo = np.empty((num_samples * 2,), dtype=np.int16)
            stereo[0::2] = (left * 32767).astype(np.int16)
            stereo[1::2] = (right * 32767).astype(np.int16)

            with wave.open(wav_path, "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(stereo.tobytes())
        except Exception:
            # Fallback pur Python si numpy n'est pas encore chargé
            with wave.open(wav_path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                frames = bytearray()
                for i in range(int(sample_rate * 4)):
                    t_val = i / sample_rate
                    val = int(12000 * (
                        math.sin(2 * math.pi * 220.0 * t_val) * 0.5 +
                        math.sin(2 * math.pi * 329.63 * t_val) * 0.3 +
                        math.sin(2 * math.pi * 440.0 * t_val) * 0.2
                    ))
                    frames += val.to_bytes(2, byteorder="little", signed=True)
                wf.writeframes(bytes(frames))

    return wav_path


@dataclass
class Macro:
    """Représente une Macro inspirée des consoles lumière (ETC Eos / grandMA2) :
    séquence ordonnée d'étapes exécutées pas à pas avec délai optionnel 'wait_sec'."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    num: int = 1
    name: str = "Nouvelle Macro"
    color: str = "lavender"  # "mint", "sage", "sky", "amber", "peach", "lavender", "coral", "slate"
    steps: List[Dict[str, Any]] = field(default_factory=list)

    def total_wait_duration(self) -> float:
        """Retourne la somme des délais (Wait) configurés dans la Macro (en secondes)."""
        total = 0.0
        for st in (self.steps or []):
            if isinstance(st, dict):
                try:
                    w = float(st.get("wait_sec", 0.0) or 0.0)
                    if w > 0.0:
                        total += w
                except Exception:
                    pass
        return round(total, 3)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": str(self.id or uuid.uuid4()),
            "num": max(1, int(self.num or 1)),
            "name": str(self.name or f"Macro {self.num}"),
            "color": str(self.color or "lavender"),
            "steps": copy.deepcopy(self.steps) if isinstance(self.steps, list) else [],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Macro":
        if not isinstance(data, dict):
            return cls()
        raw_steps = data.get("steps", [])
        clean_steps: List[Dict[str, Any]] = []
        if isinstance(raw_steps, list):
            for st in raw_steps:
                if isinstance(st, dict):
                    s_copy = copy.deepcopy(st)
                    try:
                        s_copy["wait_sec"] = max(0.0, float(s_copy.get("wait_sec", 0.0) or 0.0))
                    except Exception:
                        s_copy["wait_sec"] = 0.0
                    clean_steps.append(s_copy)
        try:
            num = max(1, int(data.get("num", 1) or 1))
        except Exception:
            num = 1
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            num=num,
            name=str(data.get("name") or f"Macro {num}"),
            color=str(data.get("color") or "lavender"),
            steps=clean_steps,
        )


@dataclass
class CartPad:
    """Représente une case (Pad) du Cartouchier ('Cart') déclenchable en parallèle de la conduite principale."""

    index: int = 0
    label: str = ""
    action_type: str = "empty"  # "empty", "cue", "media", "osc", "artnet", "blackout", "undo", "history", "macro"
    cue_id: str = ""
    macro_id: str = ""
    macro_num: int = 0
    file_path: str = ""
    media_type: str = ""  # "Audio", "Vidéo", "Image"
    volume_db: float = 0.0
    layer_name: str = ""
    osc_ip: str = "192.168.1.50"
    osc_port: int = 53000
    osc_address: str = "/qstack/cart/1"
    artnet_universe: int = 0
    artnet_channel: int = 1
    artnet_value: int = 255
    color: str = "mint"  # "mint", "sage", "sky", "amber", "peach", "lavender", "coral", "slate"
    shortcut: str = ""
    midi_note: int = -1
    loop: bool = False

    def is_empty(self) -> bool:
        return (self.action_type or "empty") == "empty"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CartPad":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        cleaned = {k: v for k, v in data.items() if k in valid}
        if "index" in cleaned:
            cleaned["index"] = int(cleaned["index"])
        if "macro_num" in cleaned:
            cleaned["macro_num"] = max(0, int(cleaned["macro_num"] or 0))
        if "osc_port" in cleaned:
            cleaned["osc_port"] = int(cleaned["osc_port"])
        if "artnet_universe" in cleaned:
            cleaned["artnet_universe"] = int(cleaned["artnet_universe"])
        if "artnet_channel" in cleaned:
            cleaned["artnet_channel"] = int(cleaned["artnet_channel"])
        if "artnet_value" in cleaned:
            cleaned["artnet_value"] = int(cleaned["artnet_value"])
        if "midi_note" in cleaned:
            cleaned["midi_note"] = int(cleaned["midi_note"])
        if "volume_db" in cleaned:
            cleaned["volume_db"] = float(cleaned["volume_db"])
        if "loop" in cleaned:
            cleaned["loop"] = bool(cleaned["loop"])
        return cls(**cleaned)


class ProjectModel(QObject):
    """Modèle central synchronisant en temps réel la Cue List, le Dashboard, les Surfaces/Layers, le Cart et l'Inspecteur."""

    project_loaded = pyqtSignal()
    cues_reordered = pyqtSignal()       # émis lors d'un déplacement de Cue sans interrompre la lecture
    cue_added = pyqtSignal(int)
    cue_removed = pyqtSignal(int)
    cue_updated = pyqtSignal(int)       # index de la cue modifiée
    cue_runtime_updated = pyqtSignal(int) # mise à jour rapide (progression, statut, temps)
    selection_changed = pyqtSignal(int) # index de la cue sélectionnée (-1 si aucune)
    surfaces_changed = pyqtSignal()     # émis lorsque la géométrie 4 coins ou la liste des Surfaces change
    layers_changed = pyqtSignal()       # émis lorsque l'état d'un Layer (opacité, visibilité, blend, surface) change
    masks_changed = pyqtSignal()        # émis lorsque la liste ou la géométrie/FX des Masques Vectoriels change
    media_bin_changed = pyqtSignal()    # émis lorsque le Media Bin (Chutier Médias) est modifié
    cart_changed = pyqtSignal()         # émis lorsque la grille ou un pad du Cartouchier est modifié
    macros_changed = pyqtSignal()       # émis lorsque la bibliothèque de Macros est modifiée
    scheduler_changed = pyqtSignal()    # émis lorsque le Planificateur horaire est modifié
    settings_changed = pyqtSignal()     # émis lorsque les paramètres d'affichage/timecode/vidéo changent
    history_changed = pyqtSignal(bool, bool)  # (can_undo, can_redo)
    dirty_changed = pyqtSignal(bool)  # True si des modifications non enregistrées existent
    log_message = pyqtSignal(str)

    # Configuration par défaut des colonnes de la Cue List (enregistrée dans chaque fichier .qst)
    # Col 0 = repère vertical de chapitre (verrouillé à gauche)
    # 6 colonnes visibles par défaut : 1=Cue, 2=Nom, 3=Type, 6=Durée (Passé | Restant), 7=Action, 8=Statut
    DEFAULT_CUE_LIST_COLUMNS_ORDER: List[int] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    DEFAULT_CUE_LIST_COLUMNS_VISIBLE: List[int] = [1, 2, 3, 6, 7, 8]
    DEFAULT_CUE_LIST_COLUMNS_HIDDEN: List[int] = [4, 5, 9, 10]
    DEFAULT_CUE_LIST_COLUMNS_WIDTHS: Dict[str, int] = {
        "1": 64,
        "3": 105,
        "6": 145,
        "7": 135,
        "8": 95,
    }

    @classmethod
    def default_cue_list_columns(cls) -> Dict[str, Any]:
        """Retourne la configuration par défaut à 6 colonnes essentielles (+ col 0 verrouillée) d'un nouveau projet."""
        return {
            "order": list(cls.DEFAULT_CUE_LIST_COLUMNS_ORDER),
            "visible": list(cls.DEFAULT_CUE_LIST_COLUMNS_VISIBLE),
            "hidden": list(cls.DEFAULT_CUE_LIST_COLUMNS_HIDDEN),
            "widths": dict(cls.DEFAULT_CUE_LIST_COLUMNS_WIDTHS),
        }

    @classmethod
    def normalize_cue_list_columns(cls, raw: Any) -> Dict[str, Any]:
        """Valide et normalise une configuration de colonnes Cue List (rétrocompatible avec les anciens .qst)."""
        if not isinstance(raw, dict) or not raw:
            return cls.default_cue_list_columns()

        valid_data_cols = list(range(1, 11))

        # 1. Ordre visuel (colonne 0 toujours verrouillée en première position)
        order: List[int] = [0]
        raw_order = raw.get("order")
        if isinstance(raw_order, list):
            for val in raw_order:
                try:
                    c = int(val)
                except (TypeError, ValueError):
                    continue
                if 1 <= c <= 10 and c not in order:
                    order.append(c)
        for c in valid_data_cols:
            if c not in order:
                order.append(c)

        # 2. Colonnes masquées / visibles
        hidden_set = set()
        raw_hidden = raw.get("hidden")
        raw_visible = raw.get("visible")
        if isinstance(raw_hidden, list):
            for val in raw_hidden:
                try:
                    c = int(val)
                except (TypeError, ValueError):
                    continue
                if 1 <= c <= 10:
                    hidden_set.add(c)
        elif isinstance(raw_visible, list):
            vis_set = set()
            for val in raw_visible:
                try:
                    c = int(val)
                except (TypeError, ValueError):
                    continue
                if 1 <= c <= 10:
                    vis_set.add(c)
            hidden_set = {c for c in valid_data_cols if c not in vis_set}
        else:
            hidden_set = set(cls.DEFAULT_CUE_LIST_COLUMNS_HIDDEN)

        # Garde-fou : toujours garder au moins une colonne de données visible ('Nom' par défaut)
        if len(hidden_set) >= len(valid_data_cols):
            hidden_set.discard(2)

        hidden = [c for c in valid_data_cols if c in hidden_set]
        visible = [c for c in order if c > 0 and c not in hidden_set]

        # 3. Largeurs personnalisées (valeurs entières >= 30 px uniquement)
        widths: Dict[str, int] = {}
        raw_widths = raw.get("widths")
        if isinstance(raw_widths, dict):
            for k, v in raw_widths.items():
                try:
                    c = int(k)
                    w = int(v)
                except (TypeError, ValueError):
                    continue
                if 1 <= c <= 10 and w >= 30:
                    widths[str(c)] = w

        return {
            "order": order,
            "visible": visible,
            "hidden": hidden,
            "widths": widths,
        }

    def set_cue_list_columns(self, raw_cfg: Optional[Dict[str, Any]], mark_dirty: bool = True) -> bool:
        """Met à jour la configuration des colonnes de la Cue List attachée au projet courant."""
        normalized = self.normalize_cue_list_columns(raw_cfg)
        if normalized == self.cue_list_columns:
            return False
        self.cue_list_columns = normalized
        if mark_dirty and not self._loading_project and not self._restoring_history:
            if self._saved_snapshot is not None:
                self._sync_dirty_from_snapshot()
            else:
                self.mark_dirty()
        return True

    def __init__(self, base_dir: str, parent=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.project_name = "Projet_01.qst"
        self.project_path = os.path.join(base_dir, self.project_name)
        self.settings_path = os.path.join(base_dir, "settings.json")
        self.settings: AppSettings = _ACTIVE_SETTINGS
        self.osc_listen_port: int = 53000
        self.artnet_universe: int = 0
        self.cue_list_columns: Dict[str, Any] = self.default_cue_list_columns()
        self.cues: List[Cue] = []
        self.surfaces: List[ProjectionSurface] = []
        self.layers: List[VideoLayer] = []
        self.masks: List[VectorMask] = []
        self.media_bin: List[Dict[str, Any]] = []
        self.cart_cols: int = int(getattr(self.settings, "cart_default_cols", 3) or 3)
        self.cart_rows: int = int(getattr(self.settings, "cart_default_rows", 4) or 4)
        self.cart_pads: Dict[int, CartPad] = {}
        self.macros: List[Macro] = []
        self.scheduled_events: List[Dict[str, Any]] = []
        self.scheduler_enabled: bool = False
        self.selected_index: int = 0
        self.last_autosave_time: str = ""

        # Historique Annuler / Rétablir (Ctrl+Z / Ctrl+Y)
        self._undo_stack: List[Dict[str, Any]] = []
        self._redo_stack: List[Dict[str, Any]] = []
        self._max_history: int = 80
        self._restoring_history: bool = False
        self._loading_project: bool = False
        self._dirty: bool = False
        self._saved_snapshot: Optional[Dict[str, Any]] = None
        self._committed_state: Optional[Dict[str, Any]] = None
        self._explicit_push_time: float = 0.0
        self._last_auto_push_time: float = 0.0
        self._last_auto_push_kind: str = ""

        self._init_default_surfaces_and_layers()
        self.load_settings()

        # Capture automatique des modifications in-place (Inspecteur, Faders, Coins de Mapping, Masques, Cellules)
        self.cue_added.connect(lambda _idx: self._on_model_mutated())
        self.cue_removed.connect(lambda _idx: self._on_model_mutated())
        self.cue_updated.connect(lambda _idx: (self._auto_commit_check("Modification Cue"), self._on_model_mutated()))
        self.layers_changed.connect(lambda: (self._auto_commit_check("Modification Layer"), self._on_model_mutated()))
        self.surfaces_changed.connect(lambda: (self._auto_commit_check("Modification Surface"), self._on_model_mutated()))
        self.masks_changed.connect(lambda: (self._auto_commit_check("Modification Masque"), self._on_model_mutated()))
        self.media_bin_changed.connect(lambda: self._on_model_mutated())
        self.cart_changed.connect(lambda: (self._auto_commit_check("Modification Cart"), self._on_model_mutated()))
        self.macros_changed.connect(lambda: (self._auto_commit_check("Modification Macro"), self._on_model_mutated()))
        self.scheduler_changed.connect(lambda: (self._auto_commit_check("Modification Planificateur"), self._on_model_mutated()))

    # --------------------------------------------------------------------------
    # SUIVI DES MODIFICATIONS NON ENREGISTRÉES (DIRTY FLAG)
    # --------------------------------------------------------------------------
    def is_dirty(self) -> bool:
        """Retourne True si le projet comporte des modifications non enregistrées depuis le dernier chargement/sauvegarde."""
        if self._saved_snapshot is not None:
            if not self._snapshots_equal(self.capture_snapshot(), self._saved_snapshot):
                return True
        return bool(self._dirty)

    def mark_dirty(self):
        """Marque le projet comme modifié (ignoré pendant un chargement ou une restauration d'historique)."""
        if self._loading_project or self._restoring_history:
            return
        if not self._dirty:
            self._dirty = True
            self.dirty_changed.emit(True)

    def mark_clean(self):
        """Réinitialise l'état 'non modifié' après un chargement ou une sauvegarde réussie."""
        self._saved_snapshot = self.capture_snapshot()
        was_dirty = self._dirty
        self._dirty = False
        if was_dirty:
            self.dirty_changed.emit(False)
        else:
            self.dirty_changed.emit(False)

    def _on_model_mutated(self):
        if self._loading_project or self._restoring_history:
            return
        self.mark_dirty()

    def _sync_dirty_from_snapshot(self):
        """Recalcule l'état modifié en comparant l'état courant à la dernière sauvegarde (après Undo/Redo)."""
        if self._saved_snapshot is None:
            return
        now_dirty = not self._snapshots_equal(self.capture_snapshot(), self._saved_snapshot)
        if now_dirty != self._dirty:
            self._dirty = now_dirty
            self.dirty_changed.emit(now_dirty)

    # --------------------------------------------------------------------------
    # SYSTÈME D'HISTORIQUE ANNULER (CTRL+Z) / RÉTABLIR (CTRL+Y)
    # --------------------------------------------------------------------------
    def capture_snapshot(self) -> Dict[str, Any]:
        """Capture une photographie complète et indépendante de l'état éditorial du projet."""
        snap = {
            "cues": [copy.deepcopy(c.to_dict()) for c in self.cues],
            "layers": [copy.deepcopy(l.to_dict()) for l in self.layers],
            "surfaces": [copy.deepcopy(s.to_dict()) for s in self.surfaces],
            "masks": [copy.deepcopy(m.to_dict()) for m in self.masks],
            "media_bin": copy.deepcopy(self.media_bin),
            "cart": self.cart_to_dict(),
            "macros": [copy.deepcopy(m.to_dict()) for m in self.macros],
            "scheduled_events": copy.deepcopy(self.scheduled_events),
            "scheduler_enabled": bool(self.scheduler_enabled),
            "osc_listen_port": int(self.osc_listen_port),
            "artnet_universe": int(self.artnet_universe),
            "dashboard_crossfade_sec": float(getattr(self.settings, "dashboard_crossfade_sec", 1.5)),
            "audio_track_locked": bool(getattr(self.settings, "audio_track_locked", False)),
            "network_track_locked": bool(getattr(self.settings, "network_track_locked", False)),
            "cue_list_columns": copy.deepcopy(self.normalize_cue_list_columns(self.cue_list_columns)),
            "selected_index": int(self.selected_index),
        }
        if hasattr(self, "carts"):
            snap["carts"] = copy.deepcopy(getattr(self, "carts"))
        if hasattr(self, "notes"):
            snap["notes"] = copy.deepcopy(getattr(self, "notes"))
        return snap

    @staticmethod
    def _snapshots_equal(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> bool:
        if a is None or b is None:
            return False
        return (
            a.get("cues") == b.get("cues")
            and a.get("layers") == b.get("layers")
            and a.get("surfaces") == b.get("surfaces")
            and a.get("masks") == b.get("masks")
            and a.get("media_bin") == b.get("media_bin")
            and a.get("cart") == b.get("cart")
            and a.get("macros") == b.get("macros")
            and a.get("scheduled_events") == b.get("scheduled_events")
            and a.get("scheduler_enabled") == b.get("scheduler_enabled")
            and a.get("osc_listen_port") == b.get("osc_listen_port")
            and a.get("artnet_universe") == b.get("artnet_universe")
            and a.get("dashboard_crossfade_sec") == b.get("dashboard_crossfade_sec")
            and a.get("audio_track_locked") == b.get("audio_track_locked")
            and a.get("network_track_locked") == b.get("network_track_locked")
            and a.get("cue_list_columns") == b.get("cue_list_columns")
            and a.get("carts") == b.get("carts")
            and a.get("notes") == b.get("notes")
        )

    def reset_undo_history(self):
        """Réinitialise la pile Ctrl+Z / Ctrl+Y (appelé après le chargement ou la création d'un projet)."""
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._committed_state = self.capture_snapshot()
        self._explicit_push_time = 0.0
        self._last_auto_push_time = 0.0
        self._last_auto_push_kind = ""
        self.history_changed.emit(False, False)

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def undo_Action_label(self) -> str:
        return str(self._undo_stack[-1].get("label", "Modification")) if self._undo_stack else ""

    def redo_action_label(self) -> str:
        return str(self._redo_stack[-1].get("label", "Modification")) if self._redo_stack else ""

    def push_undo_state(self, label: str = "Modification"):
        """Enregistre l'état actuel dans la pile d'annulation (Ctrl+Z) AVANT une modification."""
        if self._restoring_history or self._loading_project:
            return
        snap = self.capture_snapshot()
        ts = datetime.now().strftime("%H:%M:%S")
        if not self._undo_stack or not self._snapshots_equal(self._undo_stack[-1].get("state"), snap):
            self._undo_stack.append({"label": label, "ts": ts, "state": snap})
            if len(self._undo_stack) > self._max_history:
                self._undo_stack.pop(0)
        else:
            self._undo_stack[-1]["label"] = label
            self._undo_stack[-1]["ts"] = ts
        self._redo_stack.clear()
        self._committed_state = snap
        self._explicit_push_time = time.monotonic()
        self._last_auto_push_time = self._explicit_push_time
        self._last_auto_push_kind = label
        self.history_changed.emit(self.can_undo(), self.can_redo())

    def _auto_commit_check(self, kind: str = "Modification"):
        """Détecte automatiquement toute modification effectuée directement sur une Cue, un Layer, une Surface
        ou un Masque (sans appel préalable à push_undo_state) et empile l'état précédent `_committed_state`."""
        if self._restoring_history or self._loading_project:
            return
        new_snap = self.capture_snapshot()
        if self._committed_state is None:
            self._committed_state = new_snap
            return
        if self._snapshots_equal(new_snap, self._committed_state):
            return

        now = time.monotonic()
        # Si push_undo_state vient d'être appelé explicitement (ou si _committed_state est déjà au sommet de la pile),
        # on met simplement à jour l'état de référence vers le nouvel état post-modification.
        already_on_top = bool(
            self._undo_stack and self._snapshots_equal(self._undo_stack[-1].get("state"), self._committed_state)
        )
        if already_on_top or (now - self._explicit_push_time) < 0.18:
            self._committed_state = new_snap
            self.history_changed.emit(self.can_undo(), self.can_redo())
            return

        # Fusionner les micro-modifications continues (ex: glissement d'un slider ou molette sur un spinbox < 450 ms)
        if (
            self._undo_stack
            and kind == self._last_auto_push_kind
            and (now - self._last_auto_push_time) < 0.45
        ):
            self._last_auto_push_time = now
            self._committed_state = new_snap
            self.history_changed.emit(self.can_undo(), self.can_redo())
            return

        self._undo_stack.append({"label": kind, "ts": datetime.now().strftime("%H:%M:%S"), "state": self._committed_state})
        if len(self._undo_stack) > self._max_history:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._committed_state = new_snap
        self._last_auto_push_time = now
        self._last_auto_push_kind = kind
        self.history_changed.emit(self.can_undo(), self.can_redo())

    def _restore_snapshot(self, snap: Dict[str, Any]):
        """Restaure un snapshot complet tout en préservant l'état de lecture live des Cues en cours."""
        self._restoring_history = True
        try:
            # Conserver l'état runtime des Cues actuellement en lecture (Active / Pre-Wait / Paused)
            live_runtime: Dict[str, Dict[str, Any]] = {}
            for c in self.cues:
                if c.status != "Standby":
                    live_runtime[c.id] = {
                        "status": c.status,
                        "pre_wait_elapsed": c.pre_wait_elapsed,
                        "elapsed_time": c.elapsed_time,
                        "current_volume_db": c.current_volume_db,
                    }

            self.surfaces = [ProjectionSurface.from_dict(copy.deepcopy(s)) for s in snap.get("surfaces", [])]
            self.layers = [VideoLayer.from_dict(copy.deepcopy(l)) for l in snap.get("layers", [])]
            self.masks = [VectorMask.from_dict(copy.deepcopy(m)) for m in snap.get("masks", [])]
            self.media_bin = copy.deepcopy(snap.get("media_bin", []))
            if "cart" in snap and isinstance(snap["cart"], dict):
                self.load_cart_from_dict(snap["cart"], proj_dir="", emit_signal=False)
            self.macros = [Macro.from_dict(copy.deepcopy(m)) for m in snap.get("macros", [])]
            self.scheduled_events = copy.deepcopy(snap.get("scheduled_events", []))
            self.scheduler_enabled = bool(snap.get("scheduler_enabled", False))
            if "osc_listen_port" in snap:
                self.osc_listen_port = int(snap["osc_listen_port"])
            if "artnet_universe" in snap:
                self.artnet_universe = int(snap["artnet_universe"])
            if "dashboard_crossfade_sec" in snap:
                self.settings.dashboard_crossfade_sec = float(snap["dashboard_crossfade_sec"])
            if "audio_track_locked" in snap:
                self.settings.audio_track_locked = bool(snap["audio_track_locked"])
            if "network_track_locked" in snap:
                self.settings.network_track_locked = bool(snap["network_track_locked"])
            if "cue_list_columns" in snap:
                self.cue_list_columns = self.normalize_cue_list_columns(snap.get("cue_list_columns"))
            self.cues = [Cue.from_dict(copy.deepcopy(c)) for c in snap.get("cues", [])]

            for c in self.cues:
                rt = live_runtime.get(c.id)
                if rt:
                    c.status = rt["status"]
                    c.pre_wait_elapsed = rt["pre_wait_elapsed"]
                    c.elapsed_time = rt["elapsed_time"]
                    c.current_volume_db = rt["current_volume_db"]

            self._renumber_cues()
            sel = int(snap.get("selected_index", 0))
            if self.cues:
                self.selected_index = max(0, min(len(self.cues) - 1, sel))
            else:
                self.selected_index = -1

            self._committed_state = self.capture_snapshot()
            self._explicit_push_time = 0.0
            self._last_auto_push_time = 0.0
            self._last_auto_push_kind = ""

            # Émettre les signaux PENDANT que _restoring_history=True afin que MediaEngine
            # préserve la lecture live et que _on_model_mutated ne déclenche pas un dirty parasite.
            self.project_loaded.emit()
            self.surfaces_changed.emit()
            self.layers_changed.emit()
            self.masks_changed.emit()
            self.media_bin_changed.emit()
            self.cart_changed.emit()
            self.macros_changed.emit()
            self.scheduler_changed.emit()
            self.selection_changed.emit(self.selected_index)
        finally:
            self._restoring_history = False

        self.history_changed.emit(self.can_undo(), self.can_redo())
        self._sync_dirty_from_snapshot()

    def undo(self) -> bool:
        """Annule la dernière modification (Ctrl + Z)."""
        if not self._undo_stack:
            self.log("↩ Annuler (Ctrl+Z) : Aucune action à annuler.")
            return False
        # S'assurer que toute modification in-place récente non encore engagée est d'abord prise en compte
        self._auto_commit_check("Modification")
        if not self._undo_stack:
            return False
        entry = self._undo_stack.pop()
        label = str(entry.get("label", "Modification"))
        ts = str(entry.get("ts", ""))
        current_snap = self.capture_snapshot()
        self._redo_stack.append({"label": label, "ts": ts, "state": current_snap})
        self._restore_snapshot(entry["state"])
        self.log(f"↩ Annuler (Ctrl+Z) : {label}")
        return True

    def redo(self) -> bool:
        """Rétablit la dernière modification annulée (Ctrl + Y / Ctrl + Shift + Z)."""
        if not self._redo_stack:
            self.log("↪ Rétablir (Ctrl+Y) : Aucune action à rétablir.")
            return False
        entry = self._redo_stack.pop()
        label = str(entry.get("label", "Modification"))
        ts = str(entry.get("ts", ""))
        current_snap = self.capture_snapshot()
        self._undo_stack.append({"label": label, "ts": ts, "state": current_snap})
        self._restore_snapshot(entry["state"])
        self.log(f"↪ Rétablir (Ctrl+Y) : {label}")
        return True

    def get_history_entries(self) -> tuple:
        """Retourne (entries, current_index) décrivant la chronologie complète des actions récentes :
        - index 0 : état initial de la session
        - index 1..current_index : actions déjà effectuées (current_index = état actif)
        - index current_index+1..N : actions annulées rétablissables."""
        self._auto_commit_check("Modification")
        entries: List[Dict[str, Any]] = [
            {"index": 0, "label": "État initial (ouverture / chargement)", "ts": "", "kind": "past"}
        ]
        for i, item in enumerate(self._undo_stack):
            entries.append({
                "index": i + 1,
                "label": str(item.get("label", "Modification")),
                "ts": str(item.get("ts", "")),
                "kind": "past",
            })
        cur_idx = len(self._undo_stack)
        entries[cur_idx]["kind"] = "current"

        # _redo_stack a le prochain rétablissement au sommet (fin de liste)
        for offset, item in enumerate(reversed(self._redo_stack)):
            entries.append({
                "index": cur_idx + 1 + offset,
                "label": str(item.get("label", "Modification")),
                "ts": str(item.get("ts", "")),
                "kind": "future",
            })
        return entries, cur_idx

    def jump_to_history_index(self, target_idx: int) -> bool:
        """Revient ou avance directement à une étape précise de l'historique en mettant à jour le dirty flag."""
        self._auto_commit_check("Modification")
        cur_idx = len(self._undo_stack)
        max_idx = cur_idx + len(self._redo_stack)
        if target_idx < 0 or target_idx > max_idx or target_idx == cur_idx:
            return False

        cur_snap = self.capture_snapshot()
        target_label = "État initial"
        if target_idx < cur_idx:
            steps = cur_idx - target_idx
            for _ in range(steps):
                entry = self._undo_stack.pop()
                self._redo_stack.append({
                    "label": str(entry.get("label", "Modification")),
                    "ts": str(entry.get("ts", "")),
                    "state": cur_snap,
                })
                cur_snap = entry["state"]
            target_label = str(self._undo_stack[-1].get("label", "État initial")) if self._undo_stack else "État initial"
        else:
            steps = target_idx - cur_idx
            for _ in range(steps):
                entry = self._redo_stack.pop()
                lbl = str(entry.get("label", "Modification"))
                self._undo_stack.append({
                    "label": lbl,
                    "ts": str(entry.get("ts", "")),
                    "state": cur_snap,
                })
                cur_snap = entry["state"]
                target_label = lbl

        self._restore_snapshot(cur_snap)
        self.log(f"🕘 Historique : retour sur l'étape #{target_idx} ({target_label})")
        return True

    def _init_default_surfaces_and_layers(self):
        """Initialise les 3 Surfaces de projection et les 3 Layers empilés de haut en bas par défaut."""
        self.surfaces = [
            ProjectionSurface(
                name="Surface 1: Cyclo Fond",
                tl_x=0, tl_y=0,
                tr_x=1920, tr_y=0,
                bl_x=0, bl_y=1080,
                br_x=1920, br_y=1080,
                canvas_opacity=100,
            ),
            ProjectionSurface(
                name="Surface 2: Tulle Avant",
                tl_x=142, tl_y=84,
                tr_x=1820, tr_y=124,
                bl_x=82, bl_y=998,
                br_x=1788, br_y=1014,
                canvas_opacity=100,
            ),
            ProjectionSurface(
                name="Surface 3: Décors Cour",
                tl_x=240, tl_y=120,
                tr_x=1680, tr_y=120,
                bl_x=240, bl_y=960,
                br_x=1680, br_y=960,
                canvas_opacity=100,
            ),
        ]
        # Pile de Layers empilés de haut en bas (Layer 3 en haut -> Layer 1 en bas)
        self.layers = [
            VideoLayer(
                name="Layer 3: Titrage",
                surface_name="Surface 1: Cyclo Fond",
                visible=True,
                locked=False,
                opacity=100,
                blend_mode="Add",
                color=DEFAULT_LAYER_COLORS[2],
            ),
            VideoLayer(
                name="Layer 2: Particules",
                surface_name="Surface 2: Tulle Avant",
                visible=True,
                locked=False,
                opacity=100,
                blend_mode="Screen",
                color=DEFAULT_LAYER_COLORS[1],
            ),
            VideoLayer(
                name="Layer 1: Cyclo Fond",
                surface_name="Surface 1: Cyclo Fond",
                visible=True,
                locked=False,
                opacity=100,
                blend_mode="Normal",
                color=DEFAULT_LAYER_COLORS[0],
            ),
        ]

    def get_surface_by_name(self, name: str) -> Optional[ProjectionSurface]:
        for s in self.surfaces:
            if s.name == name:
                return s
        return self.surfaces[0] if self.surfaces else None

    def get_surfaces_for_output(self, output_index: Optional[int]) -> List[ProjectionSurface]:
        """Retourne les Surfaces routées vers la sortie `output_index` (None = toutes)."""
        if output_index is None:
            return list(self.surfaces)
        return [s for s in self.surfaces if s.applies_to_output(output_index)]

    def set_surface_output_index(self, surface_idx: int, output_index: int):
        """Modifie la sortie vidéo cible d'une surface (-1 = Toutes les sorties, 0 = Sortie 1, ...)."""
        if 0 <= surface_idx < len(self.surfaces):
            surf = self.surfaces[surface_idx]
            val = max(-1, min(5, int(output_index)))
            if int(getattr(surf, "output_index", 0)) != val:
                self.record_undo(f"Routage sortie '{surf.name}'")
                surf.output_index = val
                lbl = "Toutes les sorties" if val < 0 else f"Sortie {val + 1}"
                self.log(f"🖥 Surface '{surf.name}' routée vers : {lbl}")
                self.surfaces_changed.emit()

    def get_parent_chapter_for_index(self, cue_idx: int) -> Tuple[Optional[Cue], int]:
        """Retourne (chapter_cue, chapter_ordinal) du chapitre parent couvrant `cue_idx` (ou (None, 0))."""
        if not self.cues or cue_idx < 0:
            return None, 0
        limit = min(int(cue_idx), len(self.cues) - 1)
        last_ch: Optional[Cue] = None
        ordinal = 0
        for i in range(limit + 1):
            c = self.cues[i]
            if c.is_chapter():
                ordinal += 1
                last_ch = c
        return last_ch, ordinal

    def get_layer_by_name(self, name: str) -> Optional[VideoLayer]:
        for lyr in self.layers:
            if lyr.name == name:
                return lyr
        # Correspondance souple par préfixe "Layer 1"
        prefix = name.split(":")[0].strip() if ":" in name else name.strip()
        if prefix:
            for lyr in self.layers:
                if lyr.name.startswith(prefix):
                    return lyr
        return self.layers[-1] if self.layers else None

    def get_default_visual_layer(self, preferred_name: str = "") -> Optional[VideoLayer]:
        """Retourne un Layer vidéo valide et visible (associé à une Surface valide) pour une Cue Image / Vidéo.
        Priorité : `preferred_name` s'il existe dans le projet et est visible, sinon premier Layer visible
        du bas vers le haut (ex. Layer 1: Cyclo Fond), sinon premier Layer disponible."""
        if not self.layers:
            self._init_default_surfaces_and_layers()
        if not self.surfaces:
            self._init_default_surfaces_and_layers()

        def _ensure_surface(lyr: VideoLayer) -> VideoLayer:
            if self.surfaces and not any(s.name == lyr.surface_name for s in self.surfaces):
                lyr.surface_name = self.surfaces[0].name
            return lyr

        pref = (preferred_name or "").strip()
        if pref:
            for lyr in self.layers:
                if Cue._layers_match(pref, lyr.name):
                    if lyr.visible and lyr.opacity > 0:
                        return _ensure_surface(lyr)
                    break

        for lyr in reversed(self.layers):
            if lyr.visible and lyr.opacity > 0:
                return _ensure_surface(lyr)

        return _ensure_surface(self.layers[-1]) if self.layers else None

    def add_surface(self, name: str = "") -> ProjectionSurface:
        self.push_undo_state("Ajout Surface")
        idx = len(self.surfaces) + 1
        surf = ProjectionSurface(name=name or f"Surface {idx}: Nouvelle Surface")
        self.surfaces.append(surf)
        self.surfaces_changed.emit()
        self.log(f"Surface de mapping ajoutée : {surf.name}")
        return surf

    def remove_surface(self, index: int):
        if len(self.surfaces) <= 1:
            return
        if 0 <= index < len(self.surfaces):
            self.push_undo_state("Suppression Surface")
            removed = self.surfaces.pop(index)
            fallback = self.surfaces[0].name
            for lyr in self.layers:
                if lyr.surface_name == removed.name:
                    lyr.surface_name = fallback
            masks_updated = False
            for m in self.masks:
                if m.target_surface == removed.name:
                    m.target_surface = "Toutes les Surfaces"
                    masks_updated = True
            self.surfaces_changed.emit()
            self.layers_changed.emit()
            if masks_updated:
                self.masks_changed.emit()
            self.log(f"Surface supprimée : {removed.name}")

    def rename_surface(self, index: int, new_name: str) -> bool:
        """Renomme une Surface de mapping, met à jour les Layers et Masques associés et enregistre l'action dans l'historique Ctrl+Z."""
        new_name = (new_name or "").strip()
        if not new_name or not (0 <= index < len(self.surfaces)):
            return False
        surf = self.surfaces[index]
        old_name = surf.name
        if old_name == new_name:
            return False
        self.push_undo_state(f"Renommage Surface '{old_name}'")
        surf.name = new_name
        for lyr in self.layers:
            if lyr.surface_name == old_name:
                lyr.surface_name = new_name
        for m in self.masks:
            if m.target_surface == old_name:
                m.target_surface = new_name
        self.surfaces_changed.emit()
        self.layers_changed.emit()
        self.masks_changed.emit()
        self.log(f"Surface renommée : '{old_name}' -> '{new_name}'")
        return True

    def duplicate_surface(self, index: int, offset_px: int = 24) -> Optional[ProjectionSurface]:
        """Duplique la Surface à `index` avec un léger décalage (offset_px) et enregistre l'action dans l'historique Ctrl+Z."""
        if not (0 <= index < len(self.surfaces)):
            return None
        src = self.surfaces[index]
        self.push_undo_state(f"Duplication Surface '{src.name}'")
        data = copy.deepcopy(src.to_dict())
        data["id"] = str(uuid.uuid4())
        base = src.name
        existing_names = {s.name for s in self.surfaces}
        cand = f"{base} (copie)"
        n_copy = 2
        while cand in existing_names:
            cand = f"{base} (copie {n_copy})"
            n_copy += 1
        data["name"] = cand
        dup = ProjectionSurface.from_dict(data)

        dx = int(offset_px)
        dy = int(offset_px)
        max_x = max(dup.tl_x, dup.tr_x, dup.bl_x, dup.br_x)
        max_y = max(dup.tl_y, dup.tr_y, dup.bl_y, dup.br_y)
        if max_x + dx > dup.ref_width:
            dx = -abs(dx) if min(dup.tl_x, dup.tr_x, dup.bl_x, dup.br_x) >= abs(dx) else 0
        if max_y + dy > dup.ref_height:
            dy = -abs(dy) if min(dup.tl_y, dup.tr_y, dup.bl_y, dup.br_y) >= abs(dy) else 0
        dup.tl_x += dx
        dup.tl_y += dy
        dup.tr_x += dx
        dup.tr_y += dy
        dup.bl_x += dx
        dup.bl_y += dy
        dup.br_x += dx
        dup.br_y += dy

        self.surfaces.insert(index + 1, dup)
        self.surfaces_changed.emit()
        self.log(f"Surface dupliquée : '{src.name}' -> '{dup.name}'")
        return dup

    def add_layer(self, name: str = "", surface_name: str = "") -> VideoLayer:
        self.push_undo_state("Ajout Layer vidéo")
        idx = len(self.layers) + 1
        surf_name = surface_name or (self.surfaces[0].name if self.surfaces else "Surface 1: Cyclo Fond")
        used_colors = {str(getattr(l, "color", "") or "").upper() for l in self.layers}
        picked_color = next(
            (c for c in DEFAULT_LAYER_COLORS if c.upper() not in used_colors),
            DEFAULT_LAYER_COLORS[(idx - 1) % len(DEFAULT_LAYER_COLORS)],
        )
        lyr = VideoLayer(
            name=name or f"Layer {idx}: Calque Vidéo",
            surface_name=surf_name,
            visible=True,
            locked=False,
            opacity=100,
            blend_mode="Normal",
            color=picked_color,
        )
        # Insérer en haut de la pile (index 0)
        self.layers.insert(0, lyr)
        self.layers_changed.emit()
        self.surfaces_changed.emit()
        self.log(f"Layer vidéo ajouté : {lyr.name} -> {lyr.surface_name}")
        return lyr

    def ensure_layer_colors(self):
        """Attribue automatiquement une couleur distincte par défaut aux Layers issus d'anciens projets .qst."""
        used = {str(getattr(l, "color", "") or "").upper() for l in self.layers if str(getattr(l, "color", "") or "").startswith("#")}
        for idx, lyr in enumerate(reversed(self.layers)):
            raw = str(getattr(lyr, "color", "") or "").strip()
            if not (raw.startswith("#") and len(raw) in (4, 7)):
                cand = next(
                    (c for c in DEFAULT_LAYER_COLORS if c.upper() not in used),
                    DEFAULT_LAYER_COLORS[idx % len(DEFAULT_LAYER_COLORS)],
                )
                lyr.color = cand
                used.add(cand.upper())

    def set_layer_color(self, layer_id: str, color_hex: str) -> bool:
        """Modifie la couleur dédiée d'un Layer et rafraîchit Dashboard, Live Layers et Surfaces/Maps."""
        col = str(color_hex or "").strip()
        if not (col.startswith("#") and len(col) in (4, 7)):
            return False
        for lyr in self.layers:
            if lyr.id == layer_id:
                if (lyr.color or "").upper() == col.upper():
                    return False
                self.push_undo_state(f"Couleur Layer '{lyr.name}'")
                lyr.color = col
                self.layers_changed.emit()
                self.surfaces_changed.emit()
                self.log(f"🎨 Couleur du Layer '{lyr.name}' définie : {col}")
                return True
        return False

    def get_layer_color(self, layer_name: str) -> str:
        """Retourne la couleur hex associée au Layer nommé `layer_name`."""
        for idx, lyr in enumerate(self.layers):
            if lyr.name == layer_name or Cue._layers_match(lyr.name, layer_name):
                return lyr.effective_color(len(self.layers) - 1 - idx)
        return DEFAULT_LAYER_COLORS[0]

    def get_layers_for_surface(self, surface_name: str) -> List[VideoLayer]:
        """Retourne la liste des Layers routés vers `surface_name` (ordre Z-order haut -> bas)."""
        if not surface_name:
            return []
        return [lyr for lyr in self.layers if lyr.surface_name == surface_name]

    def sanitize_mask_layer_targets(self) -> bool:
        """Vérifie les layers ciblés par chaque masque : retire tout layer inexistant et replie proprement
        sur 'Tous les layers' (mode 'all') si aucun layer ciblé n'existe plus."""
        changed = False
        existing_names = [lyr.name for lyr in self.layers]
        for m in self.masks:
            if m.target_layers_mode != "specific":
                if m.target_layers:
                    m.target_layers = []
                    changed = True
                continue
            resolved: List[str] = []
            for tgt in list(m.target_layers or []):
                matched_name = None
                # 1. Correspondance exacte prioritaire
                if tgt in existing_names:
                    matched_name = tgt
                else:
                    # 2. Repli préfixe uniquement si un des noms n'a pas de suffixe spécifique après ':'
                    for kn in existing_names:
                        if (":" not in tgt or ":" not in kn) and Cue._layers_match(kn, tgt):
                            matched_name = kn
                            break
                if matched_name is not None and matched_name not in resolved:
                    resolved.append(matched_name)
            if not resolved:
                m.target_layers_mode = "all"
                m.target_layers = []
                changed = True
            elif resolved != list(m.target_layers or []):
                m.target_layers = resolved
                changed = True
        return changed

    def remove_layer(self, index: int):
        if len(self.layers) <= 1:
            self.log("Impossible de supprimer le dernier Layer vidéo (au moins 1 Layer est requis).")
            return
        if 0 <= index < len(self.layers):
            self.push_undo_state(f"Suppression {self.layers[index].name}")
            removed = self.layers.pop(index)
            fallback = self.layers[0].name
            for c in self.cues:
                if Cue._layers_match(c.layer_name, removed.name):
                    c.layer_name = fallback
                if isinstance(c.layer_cells, dict):
                    for k in list(c.layer_cells.keys()):
                        if Cue._layers_match(k, removed.name):
                            c.layer_cells.pop(k, None)
                c.set_layer_continued(removed.name, False)
            masks_updated = self.sanitize_mask_layer_targets()
            self.layers_changed.emit()
            if masks_updated:
                self.masks_changed.emit()
            self.log(f"Layer vidéo supprimé : {removed.name}")

    def remove_layer_by_id(self, layer_id: str) -> bool:
        """Supprime le Layer spécifique identifié par son ID."""
        if len(self.layers) <= 1:
            self.log("Impossible de supprimer le dernier Layer vidéo (au moins 1 Layer est requis).")
            return False
        for idx, lyr in enumerate(self.layers):
            if lyr.id == layer_id:
                self.remove_layer(idx)
                return True
        return False

    def rename_layer(self, layer_id: str, new_name: str) -> bool:
        """Renomme un Layer spécifique et met à jour toutes les Cues et cellules Dashboard qui le référencent."""
        new_name = (new_name or "").strip()
        if not new_name:
            return False
        target_lyr = None
        for lyr in self.layers:
            if lyr.id == layer_id:
                target_lyr = lyr
                break
        if target_lyr is None:
            return False
        old_name = target_lyr.name
        if old_name == new_name:
            return False
        self.push_undo_state(f"Renommage Layer '{old_name}'")
        target_lyr.name = new_name

        # Mettre à jour toutes les références à ce Layer dans les Cues (layer_name, layer_cells, continue_previous_layers)
        for idx, c in enumerate(self.cues):
            changed = False
            if c.layer_name == old_name or Cue._layers_match(c.layer_name, old_name):
                c.layer_name = new_name
                changed = True
            if isinstance(c.layer_cells, dict):
                for k in list(c.layer_cells.keys()):
                    if k == old_name or Cue._layers_match(k, old_name):
                        val = c.layer_cells.pop(k)
                        c.layer_cells[new_name] = val
                        changed = True
            if c.is_layer_continued(old_name):
                c.set_layer_continued(old_name, False)
                c.set_layer_continued(new_name, True)
                changed = True
            if changed:
                self.cue_updated.emit(idx)

        masks_updated = False
        for m in self.masks:
            if m.target_layers_mode == "specific" and m.target_layers:
                new_tgts: List[str] = []
                m_chg = False
                for t in m.target_layers:
                    if t == old_name or Cue._layers_match(t, old_name):
                        t = new_name
                        m_chg = True
                    if t not in new_tgts:
                        new_tgts.append(t)
                if m_chg:
                    m.target_layers = new_tgts
                    masks_updated = True

        self.layers_changed.emit()
        if masks_updated:
            self.masks_changed.emit()
        self.log(f"Layer renommé : '{old_name}' ➔ '{new_name}'")
        return True

    def move_layer(self, from_index: int, to_index: int) -> bool:
        """Déplace un Layer dans la pile Z-order (index 0 = 1er plan / Dessus, dernier index = Fond / Dessous)."""
        n = len(self.layers)
        if not (0 <= from_index < n):
            return False
        to_index = max(0, min(n - 1, int(to_index)))
        if from_index == to_index:
            return False
        lyr = self.layers[from_index]
        self.push_undo_state(f"Ordre calque '{lyr.name}'")
        self.layers.insert(to_index, self.layers.pop(from_index))
        self.layers_changed.emit()
        pos_lbl = "1er plan (Dessus)" if to_index == 0 else ("Fond (Dessous)" if to_index == n - 1 else f"Plan {to_index + 1}/{n}")
        self.log(f"Ordre des calques modifié : '{lyr.name}' ➔ {pos_lbl}")
        return True

    def move_layer_by_id(self, layer_id: str, delta: int) -> bool:
        """Monte (delta < 0) ou descend (delta > 0) le Layer identifié par `layer_id` dans la pile."""
        for idx, lyr in enumerate(self.layers):
            if lyr.id == layer_id:
                return self.move_layer(idx, idx + int(delta))
        return False

    def get_layer_index(self, layer_name: str) -> int:
        """Retourne l'index Z-order d'un Layer (0 = 1er plan / Dessus, -1 si introuvable)."""
        for idx, lyr in enumerate(self.layers):
            if lyr.name == layer_name or Cue._layers_match(lyr.name, layer_name):
                return idx
        return -1

    @staticmethod
    def _surface_norm_bbox(surf: ProjectionSurface):
        rw = max(1.0, float(surf.ref_width))
        rh = max(1.0, float(surf.ref_height))
        xs = (surf.tl_x / rw, surf.tr_x / rw, surf.bl_x / rw, surf.br_x / rw)
        ys = (surf.tl_y / rh, surf.tr_y / rh, surf.bl_y / rh, surf.br_y / rh)
        return min(xs), min(ys), max(xs), max(ys)

    @classmethod
    def _surface_covers_surface(cls, upper: ProjectionSurface, lower: ProjectionSurface) -> bool:
        """Retourne True si `upper` couvre quasi-intégralement plein écran ou englobe la boîte de `lower`."""
        ux0, uy0, ux1, uy1 = cls._surface_norm_bbox(upper)
        lx0, ly0, lx1, ly1 = cls._surface_norm_bbox(lower)
        is_fullscreen = (ux0 <= 0.04 and uy0 <= 0.04 and ux1 >= 0.96 and uy1 >= 0.96)
        covers_lower = (ux0 <= lx0 + 0.02 and uy0 <= ly0 + 0.02 and ux1 >= lx1 - 0.02 and uy1 >= ly1 - 0.02)
        return is_fullscreen or covers_lower

    def get_layer_occlusion_warning(self, layer_name: str, engine=None) -> str:
        """Détecte si un Layer est masqué (en direct ou potentiellement) sous un Layer supérieur opaque plein écran."""
        target_idx = self.get_layer_index(layer_name)
        if target_idx <= 0 or target_idx >= len(self.layers):
            return ""
        target_lyr = self.layers[target_idx]
        target_surf = self.get_surface_by_name(target_lyr.surface_name)
        if target_surf is None:
            return ""

        live_blocker = None
        config_blocker = None
        for upper_lyr in self.layers[:target_idx]:
            if not upper_lyr.visible or int(upper_lyr.opacity) < 95:
                continue
            bm = (upper_lyr.blend_mode or "Normal").strip()
            if bm != "Normal":
                continue
            up_surf = self.get_surface_by_name(upper_lyr.surface_name)
            if up_surf is None or int(up_surf.canvas_opacity) < 95:
                continue
            if not self._surface_covers_surface(up_surf, target_surf):
                continue

            if engine is not None:
                try:
                    up_slots = engine.get_visual_slots_for_layer(upper_lyr.name)
                except Exception:
                    up_slots = []
                if any(getattr(sl, "current_visual_opacity", 0.0) >= 0.92 for sl in up_slots):
                    live_blocker = upper_lyr
                    break
            if config_blocker is None:
                config_blocker = upper_lyr

        if live_blocker is not None:
            return (
                f"Masqué en direct sous « {live_blocker.name} » (opaque 100 % en mode Normal au-dessus). "
                f"Montez ce calque au 1er plan ou réduisez l'opacité / la surface supérieure."
            )
        if config_blocker is not None:
            return (
                f"Placé sous le calque opaque « {config_blocker.name} » ({config_blocker.surface_name}). "
                f"S'il diffuse un média plein écran, il masquera ce calque."
            )
        return ""

    def get_surface_occlusion_warning(self, surface_name: str, engine=None) -> str:
        """Retourne un avertissement discret si aucune piste n'est routée sur `surface_name` ou si sa piste est masquée."""
        routed = [(idx, lyr) for idx, lyr in enumerate(self.layers) if lyr.surface_name == surface_name]
        if not routed:
            return "Aucun Layer vidéo n'est routé vers cette Surface (assignez-la dans l'Inspecteur Vidéo ou le Live Layer Stack)."
        # Vérifier le calque le plus haut assigné à cette surface
        top_idx, top_lyr = routed[0]
        if not top_lyr.visible:
            return f"Le calque « {top_lyr.name} » routé sur cette Surface est actuellement masqué (œil désactivé)."
        if int(top_lyr.opacity) <= 0:
            return f"Le calque « {top_lyr.name} » routé sur cette Surface a une opacité de 0 %."
        return self.get_layer_occlusion_warning(top_lyr.name, engine=engine)

    def add_to_media_bin(self, file_path: str, emit_signal: bool = True) -> Optional[Dict[str, Any]]:
        """Ajoute un fichier média (Vidéo, Image, Audio) dans le Media Bin (Chutier) du projet."""
        if not file_path:
            return None
        norm_p = os.path.normpath(file_path)
        norm_key = os.path.normcase(norm_p)
        for item in self.media_bin:
            if os.path.normcase(str(item.get("file_path", ""))) == norm_key:
                return item
        mtype = Cue.detect_media_type(norm_p)
        entry = {
            "id": str(uuid.uuid4()),
            "name": os.path.basename(norm_p),
            "file_path": norm_p,
            "media_type": mtype,
        }
        self.media_bin.append(entry)
        if emit_signal:
            self.media_bin_changed.emit()
        return entry

    def remove_from_media_bin(self, item_id: str) -> bool:
        """Retire un média du Media Bin par son ID (annulable via Ctrl+Z)."""
        target = next((m for m in self.media_bin if m.get("id") == item_id), None)
        if target is None:
            return False
        label_name = str(target.get("name") or os.path.basename(str(target.get("file_path", ""))) or "Média")
        self.push_undo_state(f"Suppression média '{label_name}'")
        self.media_bin = [m for m in self.media_bin if m.get("id") != item_id]
        self.media_bin_changed.emit()
        self._auto_commit_check(f"Suppression média '{label_name}'")
        self.log(f"Média retiré du Média Bin : {label_name}")
        return True

    def rename_media_bin_item(self, item_id: str, new_name: str) -> bool:
        """Renomme le libellé affiché d'un média dans le Media Bin sans modifier son chemin fichier (.qst compatible, annulable via Ctrl+Z)."""
        new_name = (new_name or "").strip()
        if not item_id or not new_name:
            return False
        target = next((m for m in self.media_bin if m.get("id") == item_id), None)
        if target is None:
            return False
        old_name = str(target.get("name") or os.path.basename(str(target.get("file_path", ""))))
        if old_name == new_name:
            return False
        self.push_undo_state(f"Renommage média '{old_name}'")
        target["name"] = new_name
        self.media_bin_changed.emit()
        self._auto_commit_check(f"Renommage média '{old_name}'")
        self.log(f"Média Bin renommé : '{old_name}' -> '{new_name}'")
        return True

    def count_offline_media_bin(self) -> int:
        """Retourne le nombre de fichiers actuellement introuvables (Offline) dans le Media Bin."""
        count = 0
        for entry in self.media_bin:
            fp = str(entry.get("file_path", "")).strip()
            if not fp or not os.path.isfile(fp):
                count += 1
        return count

    def relink_media_bin_item(self, item_id: str, new_file_path: str, push_undo: bool = True) -> int:
        """Re-link un média du Media Bin vers un nouveau chemin sur le disque et met à jour
        automatiquement toutes les Cues et cellules Multi-Layers du Dashboard qui y faisaient référence.
        Retourne le nombre de Cues mises à jour."""
        if not item_id or not new_file_path:
            return 0
        new_norm = os.path.normpath(os.path.abspath(new_file_path))
        if not os.path.isfile(new_norm):
            return 0

        target_entry = None
        for entry in self.media_bin:
            if entry.get("id") == item_id:
                target_entry = entry
                break
        if target_entry is None:
            return 0

        old_path = str(target_entry.get("file_path", "")).strip()
        old_norm_key = os.path.normcase(os.path.normpath(old_path)) if old_path else ""
        old_abs_key = os.path.normcase(os.path.abspath(old_path)) if old_path else ""
        new_name = os.path.basename(new_norm)
        new_type = Cue.detect_media_type(new_norm)

        if push_undo:
            self.push_undo_state(f"Re-link média : {new_name}")

        target_entry["file_path"] = new_norm
        target_entry["name"] = new_name
        target_entry["media_type"] = new_type

        # Dédoublonner si une autre entrée pointait déjà exactement vers new_norm
        new_key = os.path.normcase(new_norm)
        deduped = []
        for e in self.media_bin:
            if e is target_entry:
                deduped.append(e)
            elif os.path.normcase(os.path.normpath(str(e.get("file_path", "")))) != new_key:
                deduped.append(e)
        self.media_bin = deduped

        # Mettre à jour toutes les Cues & cellules Dashboard qui référençaient l'ancien chemin
        updated_cues = 0
        for idx, cue in enumerate(self.cues):
            cue_changed = False
            if cue.file_path:
                c_norm = os.path.normcase(os.path.normpath(cue.file_path))
                c_abs = os.path.normcase(os.path.abspath(cue.file_path))
                if old_norm_key and (c_norm == old_norm_key or c_abs == old_abs_key):
                    cue.file_path = new_norm
                    if cue.cue_type in ("Audio", "Vidéo", "Image") and new_type in ("Audio", "Vidéo", "Image"):
                        cue.cue_type = new_type
                    cue_changed = True
            if isinstance(cue.layer_cells, dict):
                for cell in cue.layer_cells.values():
                    if not isinstance(cell, dict):
                        continue
                    cfp = str(cell.get("file_path", "")).strip()
                    if not cfp:
                        continue
                    cf_norm = os.path.normcase(os.path.normpath(cfp))
                    cf_abs = os.path.normcase(os.path.abspath(cfp))
                    if old_norm_key and (cf_norm == old_norm_key or cf_abs == old_abs_key):
                        cell["file_path"] = new_norm
                        if new_type in ("Vidéo", "Image"):
                            cell["media_type"] = new_type
                        cue_changed = True
            if cue_changed:
                updated_cues += 1
                self.cue_updated.emit(idx)

        # Mettre à jour aussi les pads du Cartouchier qui référençaient l'ancien chemin
        cart_updated = False
        for pad in self.cart_pads.values():
            if pad.action_type == "media" and pad.file_path and old_norm_key:
                p_norm = os.path.normcase(os.path.normpath(pad.file_path))
                p_abs = os.path.normcase(os.path.abspath(pad.file_path))
                if p_norm == old_norm_key or p_abs == old_abs_key:
                    pad.file_path = new_norm
                    pad.media_type = new_type
                    cart_updated = True
        if cart_updated:
            self.cart_changed.emit()

        self.media_bin_changed.emit()
        self.log(f"🔗 Média re-linké : {new_name} ({updated_cues} Cue(s) mise(s) à jour)")
        return updated_cues

    def auto_relink_offline_in_folder(
        self,
        search_dir: str,
        only_item_id: Optional[str] = None,
        push_undo: bool = True,
    ) -> int:
        """Recherche récursivement dans 'search_dir' les fichiers correspondant à TOUS les médias Offline du projet
        (Media Bin, Cues, cellules Multi-Layers et Cartouchier) par nom de fichier (insensible à la casse),
        et les re-linke automatiquement par lot. Retourne le nombre de fichiers uniques re-linkés."""
        if not search_dir or not os.path.isdir(search_dir):
            return 0

        # 1. Collecter tous les noms de fichiers manquants (Media Bin + Cues + Layer cells + Cart)
        bin_targets: Dict[str, List[Dict[str, Any]]] = {}
        wanted_basenames: set = set()

        for entry in list(self.media_bin):
            if only_item_id and entry.get("id") != only_item_id:
                continue
            fp = str(entry.get("file_path", "")).strip()
            if not fp or not os.path.isfile(fp):
                base = os.path.basename(fp or str(entry.get("name", ""))).strip().lower()
                if base:
                    bin_targets.setdefault(base, []).append(entry)
                    wanted_basenames.add(base)

        if only_item_id is None:
            for c in self.cues:
                if c.cue_type in ("Audio", "Vidéo", "Image") and c.file_path and not os.path.isfile(c.file_path):
                    base = os.path.basename(c.file_path).strip().lower()
                    if base:
                        wanted_basenames.add(base)
                if isinstance(c.layer_cells, dict):
                    for cell in c.layer_cells.values():
                        if isinstance(cell, dict):
                            cfp = str(cell.get("file_path", "")).strip()
                            if cfp and not os.path.isfile(cfp):
                                base = os.path.basename(cfp).strip().lower()
                                if base:
                                    wanted_basenames.add(base)
            for pad in self.cart_pads.values():
                if pad.action_type == "media" and pad.file_path and not os.path.isfile(pad.file_path):
                    base = os.path.basename(pad.file_path).strip().lower()
                    if base:
                        wanted_basenames.add(base)

        if not wanted_basenames:
            return 0

        # 2. Scanner le dossier cible (et sous-dossiers)
        found_map: Dict[str, str] = {}
        for root, _, files in os.walk(search_dir):
            for fn in files:
                low = fn.lower()
                if low in wanted_basenames and low not in found_map:
                    found_map[low] = os.path.normpath(os.path.abspath(os.path.join(root, fn)))
            if len(found_map) >= len(wanted_basenames):
                break

        if not found_map:
            return 0

        if push_undo:
            self.push_undo_state(f"Auto Re-link par lot ({len(found_map)} média(s))")

        relinked_keys: set = set()

        # 3. Re-linker les entrées du Media Bin (qui propagent aussi vers Cues & Cart)
        for low, new_fp in found_map.items():
            for entry in bin_targets.get(low, []):
                eid = str(entry.get("id", ""))
                if eid:
                    self.relink_media_bin_item(eid, new_fp, push_undo=False)
                    relinked_keys.add(low)

        # 4. Re-linker directement toute Cue / cellule / pad encore Offline non présent dans le Media Bin
        if only_item_id is None:
            for idx, c in enumerate(self.cues):
                changed = False
                if c.cue_type in ("Audio", "Vidéo", "Image") and c.file_path and not os.path.isfile(c.file_path):
                    low = os.path.basename(c.file_path).strip().lower()
                    if low in found_map:
                        c.file_path = found_map[low]
                        self.add_to_media_bin(c.file_path, emit_signal=False)
                        relinked_keys.add(low)
                        changed = True
                if isinstance(c.layer_cells, dict):
                    for cell in c.layer_cells.values():
                        if isinstance(cell, dict):
                            cfp = str(cell.get("file_path", "")).strip()
                            if cfp and not os.path.isfile(cfp):
                                low = os.path.basename(cfp).strip().lower()
                                if low in found_map:
                                    cell["file_path"] = found_map[low]
                                    self.add_to_media_bin(found_map[low], emit_signal=False)
                                    relinked_keys.add(low)
                                    changed = True
                if changed:
                    self.cue_updated.emit(idx)

            cart_changed = False
            for pad in self.cart_pads.values():
                if pad.action_type == "media" and pad.file_path and not os.path.isfile(pad.file_path):
                    low = os.path.basename(pad.file_path).strip().lower()
                    if low in found_map:
                        pad.file_path = found_map[low]
                        pad.media_type = Cue.detect_media_type(pad.file_path)
                        self.add_to_media_bin(pad.file_path, emit_signal=False)
                        relinked_keys.add(low)
                        cart_changed = True
            if cart_changed:
                self.cart_changed.emit()

        self.media_bin_changed.emit()
        if relinked_keys:
            self.log(f"🔗 Re-link par lot : {len(relinked_keys)} média(s) reconnecté(s) depuis {os.path.basename(search_dir) or search_dir}")
        return len(relinked_keys)

    def sync_cues_to_media_bin(self):
        """Synchronise automatiquement les fichiers médias utilisés dans les Cues avec le Media Bin."""
        for c in self.cues:
            if c.file_path:
                self.add_to_media_bin(c.file_path, emit_signal=False)
            if isinstance(c.layer_cells, dict):
                for cell in c.layer_cells.values():
                    if isinstance(cell, dict) and cell.get("file_path"):
                        self.add_to_media_bin(str(cell["file_path"]), emit_signal=False)
        self.media_bin_changed.emit()

    def notify_surfaces_changed(self):
        self.surfaces_changed.emit()

    def notify_layers_changed(self):
        self.layers_changed.emit()

    def add_mask(
        self,
        shape_type: str = "rectangle",
        mask_mode: str = "subtractive",
        name: str = "",
        points: Optional[List[List[float]]] = None,
    ) -> VectorMask:
        self.push_undo_state("Ajout Masque vectoriel")
        idx = len(self.masks) + 1
        shape_labels = {
            "triangle": "Triangle",
            "rectangle": "Rectangle",
            "polygon": "Polygone",
            "circle": "Cercle / Ellipse",
        }
        s_lbl = shape_labels.get(shape_type, "Masque")
        default_color = "#000000" if mask_mode == "subtractive" else ("#3b82f6" if mask_mode == "additive" else "#000000")
        init_pts = (
            [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in points]
            if (points is not None and len(points) >= 3)
            else VectorMask.default_points_for_shape(shape_type)
        )
        m = VectorMask(
            name=name or f"Masque {idx} ({s_lbl})",
            enabled=True,
            locked=False,
            shape_type=shape_type,
            points=init_pts,
            mask_mode=mask_mode,
            feather=0.04,
            opacity=1.0,
            color=default_color,
        )
        self.masks.append(m)
        self.masks_changed.emit()
        self.log(f"Masque vectoriel ajouté : {m.name} [{m.mask_mode}]")
        return m

    def remove_mask(self, index: int):
        if 0 <= index < len(self.masks):
            self.push_undo_state(f"Suppression {self.masks[index].name}")
            removed = self.masks.pop(index)
            self.masks_changed.emit()
            self.log(f"Masque vectoriel supprimé : {removed.name}")

    def duplicate_mask(self, index: int, offset_uv: float = 0.03) -> Optional[VectorMask]:
        """Duplique le Masque vectoriel à `index` avec un léger décalage uniforme et enregistre l'action dans l'historique Ctrl+Z."""
        if not (0 <= index < len(self.masks)):
            return None
        src = self.masks[index]
        self.push_undo_state(f"Duplication Masque '{src.name}'")
        data = copy.deepcopy(src.to_dict())
        data["id"] = str(uuid.uuid4())
        existing_names = {m.name for m in self.masks}
        cand = f"{src.name} (copie)"
        n_copy = 2
        while cand in existing_names:
            cand = f"{src.name} (copie {n_copy})"
            n_copy += 1
        data["name"] = cand
        dup = VectorMask.from_dict(data)

        if dup.points:
            min_u = min(float(p[0]) for p in dup.points)
            max_u = max(float(p[0]) for p in dup.points)
            min_v = min(float(p[1]) for p in dup.points)
            max_v = max(float(p[1]) for p in dup.points)
            du = float(offset_uv) if (max_u + offset_uv <= 1.0) else (-float(offset_uv) if (min_u - offset_uv >= 0.0) else 0.0)
            dv = float(offset_uv) if (max_v + offset_uv <= 1.0) else (-float(offset_uv) if (min_v - offset_uv >= 0.0) else 0.0)
            dup.points = [
                [round(max(0.0, min(1.0, float(p[0]) + du)), 4), round(max(0.0, min(1.0, float(p[1]) + dv)), 4)]
                for p in dup.points
            ]

        self.masks.insert(index + 1, dup)
        self.masks_changed.emit()
        self.log(f"Masque dupliqué : '{src.name}' -> '{dup.name}'")
        return dup

    def count_all_offline_media(self) -> int:
        """Retourne le nombre total de médias distincts introuvables (Offline) dans les Cues, le Média Bin et le Cartouchier."""
        missing_keys = set()
        for cue in self.cues:
            if cue.cue_type in ("Audio", "Vidéo", "Image") and cue.file_path:
                fp = str(cue.file_path).strip()
                if fp and not os.path.isfile(fp):
                    missing_keys.add(os.path.normcase(os.path.normpath(fp)))
            if isinstance(cue.layer_cells, dict):
                for cell in cue.layer_cells.values():
                    if isinstance(cell, dict):
                        fp = str(cell.get("file_path", "")).strip()
                        if fp and not os.path.isfile(fp):
                            missing_keys.add(os.path.normcase(os.path.normpath(fp)))
        for entry in self.media_bin:
            fp = str(entry.get("file_path", "")).strip()
            if fp and not os.path.isfile(fp):
                missing_keys.add(os.path.normcase(os.path.normpath(fp)))
        for pad in self.cart_pads.values():
            if pad.action_type == "media" and pad.file_path:
                fp = str(pad.file_path).strip()
                if fp and not os.path.isfile(fp):
                    missing_keys.add(os.path.normcase(os.path.normpath(fp)))
        return len(missing_keys)

    def notify_masks_changed(self):
        self.masks_changed.emit()

    # --------------------------------------------------------------------------
    # GESTION DU CARTOUCHIER ("CART") & PERSISTANCE .QST
    # --------------------------------------------------------------------------
    def get_cart_pad(self, index: int) -> CartPad:
        idx = int(index)
        if idx in self.cart_pads:
            return self.cart_pads[idx]
        return CartPad(index=idx)

    def set_cart_pad(self, index: int, pad: CartPad):
        idx = int(index)
        pad.index = idx
        self.push_undo_state(f"Modification Cart Pad #{idx + 1}")
        if pad.is_empty():
            self.cart_pads.pop(idx, None)
        else:
            self.cart_pads[idx] = pad
            if pad.action_type == "media" and pad.file_path:
                self.add_to_media_bin(pad.file_path, emit_signal=False)
                self.media_bin_changed.emit()
        self.cart_changed.emit()

    def clear_cart_pad(self, index: int):
        idx = int(index)
        if idx in self.cart_pads:
            self.push_undo_state(f"Suppression Cart Pad #{idx + 1}")
            self.cart_pads.pop(idx, None)
            self.cart_changed.emit()

    def move_or_swap_cart_pad(self, src_index: int, dst_index: int) -> bool:
        """Déplace un pad du Cartouchier vers une case vide ('+') ou échange deux pads occupés,
        avec prise en charge de l'historique Annuler/Rétablir et sauvegarde dans le projet (.qst)."""
        src = int(src_index)
        dst = int(dst_index)
        if src == dst or src < 0 or dst < 0:
            return False
        src_pad = self.cart_pads.get(src)
        if src_pad is None or src_pad.is_empty():
            return False

        dst_pad = self.cart_pads.get(dst)
        if dst_pad is None or dst_pad.is_empty():
            self.push_undo_state(f"Déplacement Cart Pad #{src + 1} → #{dst + 1}")
            self.cart_pads.pop(src, None)
            src_pad.index = dst
            self.cart_pads[dst] = src_pad
            self.cart_changed.emit()
            self.log(f"🎛 Cart : Pad « {src_pad.label or f'#{src + 1}'} » déplacé (#{src + 1} → #{dst + 1})")
        else:
            self.push_undo_state(f"Échange Cart Pads #{src + 1} ↔ #{dst + 1}")
            src_pad.index = dst
            dst_pad.index = src
            self.cart_pads[dst] = src_pad
            self.cart_pads[src] = dst_pad
            self.cart_changed.emit()
            self.log(
                f"🎛 Cart : Pads échangés (#{src + 1} « {src_pad.label or f'#{src + 1}'} » "
                f"↔ #{dst + 1} « {dst_pad.label or f'#{dst + 1}'} »)"
            )
        return True

    def set_cart_grid_size(self, cols: int, rows: int):
        c = max(2, min(6, int(cols)))
        r = max(2, min(8, int(rows)))
        if c == self.cart_cols and r == self.cart_rows:
            return
        self.push_undo_state(f"Grille Cart {c}x{r}")
        self.cart_cols = c
        self.cart_rows = r
        self.cart_changed.emit()

    def cart_to_dict(self) -> Dict[str, Any]:
        ordered_pads = [
            self.cart_pads[idx].to_dict()
            for idx in sorted(self.cart_pads.keys())
            if not self.cart_pads[idx].is_empty()
        ]
        return {
            "cols": int(self.cart_cols),
            "rows": int(self.cart_rows),
            "pads": ordered_pads,
        }

    def load_cart_from_dict(self, data: Optional[Dict[str, Any]], proj_dir: str = "", emit_signal: bool = True):
        default_cols = int(getattr(self.settings, "cart_default_cols", 3) or 3)
        default_rows = int(getattr(self.settings, "cart_default_rows", 4) or 4)
        if not isinstance(data, dict):
            self.cart_cols = default_cols
            self.cart_rows = default_rows
            self.cart_pads = {}
        else:
            self.cart_cols = max(2, min(6, int(data.get("cols", default_cols))))
            self.cart_rows = max(2, min(8, int(data.get("rows", default_rows))))
            pads_map: Dict[int, CartPad] = {}
            raw_pads = data.get("pads", [])
            if isinstance(raw_pads, list):
                for raw in raw_pads:
                    if isinstance(raw, dict):
                        pad = CartPad.from_dict(raw)
                        if pad.file_path and proj_dir:
                            pad.file_path = self.resolve_media_path(pad.file_path, proj_dir)
                        if not pad.is_empty():
                            pads_map[pad.index] = pad
            self.cart_pads = pads_map
        if emit_signal:
            self.cart_changed.emit()

    # --------------------------------------------------------------------------
    # GESTION DES MACROS (CONSOLE LUMIÈRE EOS / GRANDMA2) & PERSISTANCE .QST
    # --------------------------------------------------------------------------
    def next_macro_num(self) -> int:
        used = {int(m.num) for m in self.macros}
        n = 1
        while n in used:
            n += 1
        return n

    def get_macro_by_num(self, macro_num: int) -> Optional[Macro]:
        try:
            target = int(macro_num)
        except Exception:
            return None
        for m in self.macros:
            if int(m.num) == target:
                return m
        return None

    def get_macro_by_id(self, macro_id: str) -> Optional[Macro]:
        mid = str(macro_id or "").strip()
        if not mid:
            return None
        for m in self.macros:
            if m.id == mid:
                return m
        return None

    def resolve_macro(self, macro_num: int = 0, macro_id: str = "") -> Optional[Macro]:
        """Résout une Macro d'abord par son ID unique, sinon par son numéro."""
        if macro_id:
            m = self.get_macro_by_id(macro_id)
            if m is not None:
                return m
        if macro_num and int(macro_num) > 0:
            return self.get_macro_by_num(int(macro_num))
        return None

    def add_macro(
        self,
        name: str = "",
        color: str = "lavender",
        steps: Optional[List[Dict[str, Any]]] = None,
        num: Optional[int] = None,
    ) -> Macro:
        m_num = int(num) if (num is not None and int(num) >= 1 and self.get_macro_by_num(int(num)) is None) else self.next_macro_num()
        m_name = (name or "").strip() or f"Macro {m_num}"
        self.push_undo_state(f"Ajout Macro #{m_num}")
        macro = Macro(
            num=m_num,
            name=m_name,
            color=color or "lavender",
            steps=copy.deepcopy(steps) if isinstance(steps, list) else [],
        )
        self.macros.append(macro)
        self.macros.sort(key=lambda x: int(x.num))
        self.macros_changed.emit()
        self.log(f"⚡ Macro ajoutée : #{macro.num} — {macro.name}")
        return macro

    def remove_macro(self, macro_id: str) -> bool:
        idx = next((i for i, m in enumerate(self.macros) if m.id == macro_id), -1)
        if idx < 0:
            return False
        removed = self.macros[idx]
        self.push_undo_state(f"Suppression Macro #{removed.num}")
        self.macros.pop(idx)
        self.macros_changed.emit()
        self.log(f"⚡ Macro supprimée : #{removed.num} — {removed.name}")
        return True

    def duplicate_macro(self, macro_id: str) -> Optional[Macro]:
        src = self.get_macro_by_id(macro_id)
        if src is None:
            return None
        m_num = self.next_macro_num()
        self.push_undo_state(f"Duplication Macro #{src.num}")
        dup = Macro(
            num=m_num,
            name=f"{src.name} (copie)",
            color=src.color,
            steps=copy.deepcopy(src.steps),
        )
        self.macros.append(dup)
        self.macros.sort(key=lambda x: int(x.num))
        self.macros_changed.emit()
        self.log(f"⚡ Macro dupliquée : #{src.num} -> #{dup.num} ({dup.name})")
        return dup

    def sync_macro_references(self):
        """Synchronise les numéros de Macros dans les Cues et Pads Cart lorsque le numéro d'une Macro change."""
        id_map = {m.id: int(m.num) for m in self.macros}
        cues_changed = False
        for idx, c in enumerate(self.cues):
            if c.cue_type == "Macro" and c.macro_id and c.macro_id in id_map:
                new_num = id_map[c.macro_id]
                if int(c.macro_num) != new_num:
                    c.macro_num = new_num
                    self.cue_updated.emit(idx)
                    cues_changed = True
        pads_changed = False
        for pad in self.cart_pads.values():
            if pad.action_type == "macro" and pad.macro_id and pad.macro_id in id_map:
                new_num = id_map[pad.macro_id]
                if int(pad.macro_num) != new_num:
                    pad.macro_num = new_num
                    pads_changed = True
        if pads_changed:
            self.cart_changed.emit()
        return cues_changed or pads_changed

    def notify_macros_changed(self):
        self.macros.sort(key=lambda x: int(x.num))
        self.sync_macro_references()
        self.macros_changed.emit()

    def load_settings(self):
        global _ACTIVE_SETTINGS
        if os.path.exists(self.settings_path):
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                loaded = AppSettings.from_dict(data)
                for k, v in asdict(loaded).items():
                    setattr(_ACTIVE_SETTINGS, k, v)
                self.settings = _ACTIVE_SETTINGS
            except Exception:
                pass

    def save_settings(self):
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(self.settings.to_dict(), f, indent=2, ensure_ascii=False)
        except Exception:
            pass
        self.settings_changed.emit()

    def register_recent_project(self, file_path: str):
        """Enregistre ou remonte en tête de liste un fichier projet (.qst ou .json) dans settings.recent_projects."""
        if not file_path:
            return
        abs_p = os.path.abspath(file_path)
        norm_key = os.path.normcase(abs_p)
        now_str = datetime.now().strftime("%d/%m/%Y à %H:%M")
        entry = {
            "name": os.path.basename(abs_p),
            "path": abs_p,
            "last_opened": now_str,
        }
        existing = self.settings.recent_projects if isinstance(self.settings.recent_projects, list) else []
        filtered = [
            e for e in existing
            if isinstance(e, dict) and os.path.normcase(str(e.get("path", ""))) != norm_key
        ]
        filtered.insert(0, entry)
        self.settings.recent_projects = filtered[:15]
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(self.settings.to_dict(), f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def get_valid_recent_projects(self, max_count: int = 10) -> List[Dict[str, str]]:
        """Retourne les 10 derniers projets (.qst et .json) présents sur le disque,
        en complétant automatiquement avec les fichiers du dossier si la liste est vide."""
        raw_list = self.settings.recent_projects if isinstance(self.settings.recent_projects, list) else []
        valid: List[Dict[str, str]] = []
        seen_norm = set()

        for e in raw_list:
            if not isinstance(e, dict):
                continue
            p = str(e.get("path", "")).strip()
            if not p or not os.path.isfile(p):
                continue
            nk = os.path.normcase(os.path.abspath(p))
            if nk in seen_norm or os.path.basename(p).lower() == "settings.json":
                continue
            seen_norm.add(nk)
            last_dt = str(e.get("last_opened", "")).strip()
            if not last_dt:
                try:
                    mtime = os.path.getmtime(p)
                    last_dt = datetime.fromtimestamp(mtime).strftime("%d/%m/%Y à %H:%M")
                except Exception:
                    last_dt = "Récent"
            valid.append({
                "name": os.path.basename(p),
                "path": os.path.abspath(p),
                "last_opened": last_dt,
            })
            if len(valid) >= max_count:
                return valid

        # Découverte automatique des fichiers .qst et .json du dossier du projet
        if os.path.isdir(self.base_dir):
            candidates = []
            for fname in os.listdir(self.base_dir):
                low = fname.lower()
                if low == "settings.json" or not (low.endswith(".qst") or low.endswith(".json")):
                    continue
                fp = os.path.abspath(os.path.join(self.base_dir, fname))
                if os.path.isfile(fp):
                    try:
                        mt = os.path.getmtime(fp)
                    except Exception:
                        mt = 0.0
                    # Priorité aux fichiers .qst puis tri par date de modification
                    is_qst = 1 if low.endswith(".qst") else 0
                    candidates.append((is_qst, mt, fp))
            candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
            for _, mt, fp in candidates:
                nk = os.path.normcase(fp)
                if nk in seen_norm:
                    continue
                seen_norm.add(nk)
                dt_str = datetime.fromtimestamp(mt).strftime("%d/%m/%Y à %H:%M") if mt > 0 else "Dossier QStack"
                valid.append({
                    "name": os.path.basename(fp),
                    "path": fp,
                    "last_opened": dt_str,
                })
                if len(valid) >= max_count:
                    break

        return valid

    def init_or_load_default(self, startup_file: Optional[str] = None):
        """Charge le fichier .qst/.json demandé, ou le dernier projet ouvert (sans écraser l'ordre des projets récents),
        puis en repli Projet_01.qst (avec migration transparente depuis Projet_01.json)."""
        demo_wav = ensure_demo_media(self.base_dir)

        if startup_file and os.path.isfile(startup_file):
            try:
                self.load_from_file(os.path.abspath(startup_file), register_recent=True)
                return
            except Exception as e:
                self.log(f"Erreur chargement {startup_file} : {e}")

        # Charger en priorité le dernier projet réellement ouvert par l'utilisateur sans modifier l'ordre de recent_projects
        recent_entries = self.get_valid_recent_projects(1)
        if recent_entries:
            last_path = str(recent_entries[0].get("path", "")).strip()
            if last_path and os.path.isfile(last_path):
                try:
                    self.load_from_file(last_path, register_recent=False)
                    if self.cues and self.cues[0].cue_type == "Audio" and not os.path.exists(self.cues[0].file_path):
                        self.cues[0].file_path = demo_wav
                        self.mark_clean()
                    return
                except Exception as e:
                    self.log(f"Erreur chargement dernier projet ({os.path.basename(last_path)}) : {e}")

        qst_default = os.path.join(self.base_dir, "Projet_01.qst")
        json_legacy = os.path.join(self.base_dir, "Projet_01.json")

        if os.path.exists(qst_default):
            try:
                self.load_from_file(qst_default, register_recent=False)
                if self.cues and self.cues[0].cue_type == "Audio" and not os.path.exists(self.cues[0].file_path):
                    self.cues[0].file_path = demo_wav
                    self.mark_clean()
                return
            except Exception as e:
                self.log(f"Erreur chargement Projet_01.qst : {e}")

        if os.path.exists(json_legacy):
            try:
                self.load_from_file(json_legacy, register_recent=False)
                if self.cues and self.cues[0].cue_type == "Audio" and not os.path.exists(self.cues[0].file_path):
                    self.cues[0].file_path = demo_wav
                # Générer automatiquement la copie Projet_01.qst sans supprimer Projet_01.json
                self.save_to_file(qst_default)
                return
            except Exception as e:
                self.log(f"Erreur chargement Projet_01.json, création démo: {e}")

        self.create_demo_cues(demo_wav)
        self.save_to_file(qst_default)

    def create_demo_cues(self, demo_wav_path: str):
        """Génère les 4 cues de démonstration fidèles à la maquette QStack."""
        cue1 = Cue(
            num="1",
            name="Ambiance Salle",
            cue_type="Audio",
            file_path=demo_wav_path,
            pre_wait=0.0,
            duration=165.0,  # 00:02:45.00
            next_action="Auto-Continue",
            volume_db=-3.0,
            trim_start=0.0,
            trim_end=45.2,
            fade_in_duration=1.5,
            fade_out_duration=2.0,
            fade_curve="S-Curve",
            audio_device="Défaut Windows (WASAPI)",
            status="Standby",
        )
        cue2 = Cue(
            num="2",
            name="Ouverture Cyclo",
            cue_type="Vidéo",
            file_path="",
            pre_wait=6.0,    # 00:06.00 (permet de voir la barre de pré-attente verte !)
            duration=30.0,   # 00:00:30.00
            next_action="Follow",
            layer_name="Layer 1: Cyclo Fond",
            blend_mode="Add (Superposition)",
            opacity=100,
            loop=True,
            hold_last_frame=True,
            status="Standby",
        )
        cue3 = Cue(
            num="3",
            name="Fade Audio Entrée",
            cue_type="Fade",
            target_cue_id=cue1.id,
            target_cue_num="1",
            target_volume_db=-12.0,
            pre_wait=0.0,
            duration=3.0,    # 00:03.00 (S-Curve)
            next_action="Stop",
            fade_curve="S-Curve",
            artnet_universe=1,
            artnet_channel=14,
            artnet_value=180,
            artnet_fade_enabled=True,
            continue_previous_layers=["Layer 1: Cyclo Fond"],
            status="Standby",
        )
        cue4 = Cue(
            num="4",
            name="Top Lumière Console",
            cue_type="OSC",
            osc_ip="192.168.1.100",
            osc_port=53000,
            osc_address="/osc/cue/2/start",
            artnet_universe=1,
            artnet_channel=14,
            artnet_value=255,
            pre_wait=0.50,   # 00:00.50
            duration=0.0,
            next_action="Continue",
            status="Standby",
        )
        self.cue_list_columns = self.default_cue_list_columns()
        self.cues = [cue1, cue2, cue3, cue4]
        self._sync_linked_fades()
        self.selected_index = 0
        self.reset_undo_history()
        self.project_loaded.emit()
        self.selection_changed.emit(self.selected_index)
        self.log("Projet de démonstration initialisé (4 Cues prêtes).")

    @staticmethod
    def get_default_projects_dir() -> str:
        """Retourne le dossier de projets par défaut propre (ex. Documents/QStack/Projets)."""
        return os.path.normpath(os.path.join(os.path.expanduser("~"), "Documents", "QStack", "Projets"))

    def get_projects_save_dir(self, ensure_exists: bool = True) -> str:
        """Retourne le dossier centralisé de sauvegarde configuré dans les Paramètres (style MagicQ)."""
        configured = str(getattr(self.settings, "projects_save_dir", "") or "").strip()
        target = os.path.normpath(os.path.expanduser(configured)) if configured else self.get_default_projects_dir()
        if ensure_exists:
            try:
                os.makedirs(target, exist_ok=True)
            except Exception:
                target = self.base_dir
                os.makedirs(target, exist_ok=True)
        return target

    def get_autosave_dir(self, ensure_exists: bool = True) -> str:
        """Retourne le sous-dossier dédié 'Autosaves' dans le dossier de sauvegarde configuré
        (ou à côté du fichier projet actif si un chemin spécifique est utilisé)."""
        base = ""
        if self.project_path:
            parent = os.path.dirname(os.path.abspath(self.project_path))
            if parent and os.path.isdir(parent):
                base = parent
        if not base:
            base = self.get_projects_save_dir(ensure_exists=ensure_exists)
        if os.path.basename(base).lower() == "autosaves":
            autosave_dir = base
        else:
            autosave_dir = os.path.join(base, "Autosaves")
        if ensure_exists:
            try:
                os.makedirs(autosave_dir, exist_ok=True)
            except Exception:
                autosave_dir = os.path.join(self.base_dir, "Autosaves")
                os.makedirs(autosave_dir, exist_ok=True)
        return os.path.normpath(autosave_dir)

    def next_available_project_path(self, prefix: str = "Projet", target_dir: Optional[str] = None) -> str:
        """Retourne un chemin de fichier .qst disponible (ex: Spectacle_01.qst) dans le dossier de projets configuré."""
        folder = target_dir or self.get_projects_save_dir(ensure_exists=True)
        idx = 1 if prefix != "Projet" else 2
        while True:
            candidate = os.path.join(folder, f"{prefix}_{idx:02d}.qst")
            if not os.path.exists(candidate):
                return candidate
            idx += 1

    def create_new_project(self, file_path: Optional[str] = None):
        """Crée un nouveau projet vierge (Cue List vide, Surfaces 16:9 et Layers réinitialisés, aucun masque)
        et le sauvegarde immédiatement au format .qst (structure JSON UTF-8)."""
        self._loading_project = True
        try:
            target_path = file_path or self.next_available_project_path()
            low = target_path.lower()
            if not (low.endswith(".qst") or low.endswith(".json")):
                target_path += ".qst"
            self.project_path = os.path.abspath(target_path)
            self.project_name = os.path.basename(self.project_path)
            self._init_default_surfaces_and_layers()
            self.masks = []
            self.media_bin = []
            self.cart_cols = int(getattr(self.settings, "cart_default_cols", 3) or 3)
            self.cart_rows = int(getattr(self.settings, "cart_default_rows", 4) or 4)
            self.cart_pads = {}
            self.macros = []
            self.scheduled_events = []
            self.scheduler_enabled = False
            self.cue_list_columns = self.default_cue_list_columns()
            self.cues = []
            self.selected_index = -1
            self.save_to_file(self.project_path)
        finally:
            self._loading_project = False
        self.reset_undo_history()
        self.project_loaded.emit()
        self.surfaces_changed.emit()
        self.layers_changed.emit()
        self.masks_changed.emit()
        self.media_bin_changed.emit()
        self.cart_changed.emit()
        self.macros_changed.emit()
        self.scheduler_changed.emit()
        self.selection_changed.emit(self.selected_index)
        self.mark_clean()
        self.log(f"Nouveau projet QStack créé : {self.project_name}")

    def resolve_media_path(self, raw_path: str, project_dir: str = "") -> str:
        """Vérifie et résout proprement un chemin de fichier média lors du chargement d'un projet (.qst / .json).
        Résout d'abord les chemins relatifs par rapport au dossier du projet (ex. 'Medias/intro.mp4' ou 'Fonds/noir.png'),
        puis vérifie le chemin absolu et les sous-dossiers standards ('Medias/', 'media/', 'Fonds/')."""
        cleaned = (raw_path or "").strip()
        if not cleaned:
            return ""
        # 1. Chemin relatif portable (ex. "Medias/intro.mp4") résolu en priorité depuis le dossier du .qst
        if not os.path.isabs(cleaned) and project_dir:
            rel_candidate = os.path.normpath(os.path.join(project_dir, cleaned))
            if os.path.isfile(rel_candidate):
                return rel_candidate
        if os.path.isfile(cleaned):
            return os.path.normpath(cleaned)
        base_name = os.path.basename(cleaned)
        if base_name:
            search_dirs = []
            if project_dir:
                search_dirs.extend([
                    project_dir,
                    os.path.join(project_dir, "Medias"),
                    os.path.join(project_dir, "media"),
                    os.path.join(project_dir, "Fonds"),
                ])
            cfg_proj_dir = self.get_projects_save_dir(ensure_exists=False)
            if cfg_proj_dir:
                for sub in ("Medias", "Fonds"):
                    d = os.path.join(cfg_proj_dir, sub)
                    if d not in search_dirs:
                        search_dirs.append(d)
            if self.base_dir and self.base_dir not in search_dirs:
                search_dirs.extend([
                    self.base_dir,
                    os.path.join(self.base_dir, "Medias"),
                    os.path.join(self.base_dir, "media"),
                    os.path.join(self.base_dir, "Fonds"),
                ])
            for d in search_dirs:
                candidate = os.path.join(d, base_name)
                if os.path.isfile(candidate):
                    return os.path.normpath(candidate)
        return os.path.normpath(cleaned)

    def _build_project_payload(self) -> Dict[str, Any]:
        """Construit le dictionnaire sérialisé complet du projet (.qst / JSON UTF-8)."""
        return {
            "app": "QStack",
            "version": "1.2",
            "osc_listen_port": self.osc_listen_port,
            "artnet_universe": self.artnet_universe,
            "dashboard_crossfade_sec": float(getattr(self.settings, "dashboard_crossfade_sec", 1.5)),
            "dashboard_col_width": int(getattr(self.settings, "dashboard_col_width", 210)),
            "dashboard_row_height": int(getattr(self.settings, "dashboard_row_height", 64)),
            "audio_track_locked": bool(getattr(self.settings, "audio_track_locked", False)),
            "network_track_locked": bool(getattr(self.settings, "network_track_locked", False)),
            "cue_list_columns": copy.deepcopy(self.normalize_cue_list_columns(self.cue_list_columns)),
            "surfaces": [s.to_dict() for s in self.surfaces],
            "layers": [l.to_dict() for l in self.layers],
            "masks": [m.to_dict() for m in self.masks],
            "media_bin": list(self.media_bin),
            "cart": self.cart_to_dict(),
            "macros": [m.to_dict() for m in self.macros],
            "scheduled_events": copy.deepcopy(self.scheduled_events),
            "scheduler_enabled": bool(self.scheduler_enabled),
            "cues": [c.to_dict() for c in self.cues],
        }

    @staticmethod
    def _atomic_write_json(abs_path: str, payload: Dict[str, Any]):
        """Écriture atomique sécurisée (.tmp + flush/fsync + os.replace) pour éviter toute corruption."""
        target_dir = os.path.dirname(abs_path)
        if target_dir:
            os.makedirs(target_dir, exist_ok=True)
        tmp_path = f"{abs_path}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except Exception:
                    pass
            os.replace(tmp_path, abs_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            with open(abs_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)

    def save_to_file(self, file_path: str):
        """Sauvegarde l'intégralité du projet (Cues, Surfaces de Mapping 4 coins, Layers, Masques Vectoriels & Media Bin)
        au format .qst ou .json (structure interne JSON UTF-8) avec écriture atomique sécurisée."""
        abs_path = os.path.abspath(file_path)
        self.project_path = abs_path
        self.project_name = os.path.basename(abs_path)
        payload = self._build_project_payload()
        self._atomic_write_json(abs_path, payload)
        self.register_recent_project(abs_path)
        self.mark_clean()
        self.log(f"Projet sauvegardé : {self.project_name}")

    def collect_referenced_media(self, include_media_bin: bool = True) -> Dict[str, Any]:
        """Inventorie sans modifier le projet tous les fichiers médias référencés (Cues, cellules Multi-Layers,
        pads du Cartouchier, calques/surfaces/masques et Média Bin / Fonds générés).
        Sépare les fichiers valides sur disque ('found') et les fichiers introuvables ('missing')."""
        proj_dir = os.path.dirname(os.path.abspath(self.project_path)) if self.project_path else self.base_dir
        found_map: Dict[str, Dict[str, Any]] = {}
        missing_map: Dict[str, Dict[str, Any]] = {}

        def _register_ref(raw_fp: str, source_label: str):
            raw_clean = str(raw_fp or "").strip()
            if not raw_clean:
                return
            resolved = self.resolve_media_path(raw_clean, proj_dir)
            if resolved and os.path.isfile(resolved):
                abs_p = os.path.normpath(os.path.abspath(resolved))
                key = os.path.normcase(abs_p)
                if key not in found_map:
                    try:
                        sz = int(os.path.getsize(abs_p))
                    except Exception:
                        sz = 0
                    found_map[key] = {
                        "path": abs_p,
                        "name": os.path.basename(abs_p),
                        "size_bytes": sz,
                        "sources": [],
                    }
                if source_label not in found_map[key]["sources"]:
                    found_map[key]["sources"].append(source_label)
            else:
                key = os.path.normcase(os.path.normpath(raw_clean))
                if key not in missing_map:
                    missing_map[key] = {
                        "path": raw_clean,
                        "name": os.path.basename(raw_clean) or raw_clean,
                        "sources": [],
                    }
                if source_label not in missing_map[key]["sources"]:
                    missing_map[key]["sources"].append(source_label)

        # 1. Cues (fichier principal, cellules multi-layers Dashboard et actions simultanées)
        for cue in self.cues:
            cue_tag = f"Cue {cue.num} ({cue.name})"
            if cue.file_path:
                _register_ref(cue.file_path, cue_tag)
            if isinstance(cue.layer_cells, dict):
                for lyr_k, cell in cue.layer_cells.items():
                    if isinstance(cell, dict) and cell.get("file_path"):
                        _register_ref(str(cell.get("file_path", "")), f"{cue_tag} [{lyr_k}]")
            if isinstance(cue.simultaneous_actions, list):
                for act in cue.simultaneous_actions:
                    if isinstance(act, dict) and act.get("file_path"):
                        _register_ref(str(act.get("file_path", "")), f"{cue_tag} [Simultané]")

        # 2. Cartouchier (pads médias)
        for pad in self.cart_pads.values():
            if pad.file_path:
                lbl = pad.label or f"Pad #{pad.index + 1}"
                _register_ref(pad.file_path, f"Cart #{pad.index + 1} ({lbl})")

        # 3. Calques, Surfaces et Masques (champs médias éventuels)
        for group_label, items in (("Layer", self.layers), ("Surface", self.surfaces), ("Masque", self.masks)):
            for obj in items:
                for attr in ("file_path", "media_path", "image_path", "texture_path"):
                    val = getattr(obj, attr, "")
                    if val:
                        _register_ref(str(val), f"{group_label} ({getattr(obj, 'name', '')})")

        # 4. Média Bin (incluant tous les fonds générés dans Fonds/)
        if include_media_bin:
            for entry in self.media_bin:
                if isinstance(entry, dict) and entry.get("file_path"):
                    _register_ref(str(entry.get("file_path", "")), "Média Bin")

        found_list = sorted(found_map.values(), key=lambda x: x["name"].lower())
        missing_list = sorted(missing_map.values(), key=lambda x: x["name"].lower())
        total_bytes = sum(int(item.get("size_bytes", 0)) for item in found_list)
        return {
            "found": found_list,
            "missing": missing_list,
            "total_size_bytes": total_bytes,
        }

    def export_portable_bundle(
        self,
        target_folder: str,
        project_filename: Optional[str] = None,
        include_media_bin: bool = True,
    ) -> Dict[str, Any]:
        """Exporte le projet (.qst) et tous ses médias dans un dossier autonome portable :
        - Copie chaque média existant dans '<target_folder>/Medias/' (avec gestion des doublons de noms)
        - Enregistre un .qst autonome avec chemins relatifs portables ('Medias/...')
        - Conserve intégralement le projet courant intact en mémoire, sur disque et en lecture."""
        if not target_folder:
            raise ValueError("Dossier de destination invalide.")

        bundle_dir = os.path.normpath(os.path.abspath(target_folder))
        medias_dir = os.path.join(bundle_dir, "Medias")
        os.makedirs(bundle_dir, exist_ok=True)
        os.makedirs(medias_dir, exist_ok=True)

        proj_dir = os.path.dirname(os.path.abspath(self.project_path)) if self.project_path else self.base_dir
        report = self.collect_referenced_media(include_media_bin=include_media_bin)

        # 1. Copier tous les fichiers médias valides dans Medias/ en gérant les collisions de noms
        src_to_rel: Dict[str, str] = {}
        used_names_lower = set()
        copied_count = 0
        copied_bytes = 0
        renamed: List[tuple] = []
        copy_errors: List[Dict[str, str]] = []

        for item in report["found"]:
            src_abs = item["path"]
            src_key = os.path.normcase(src_abs)
            if src_key in src_to_rel:
                continue

            orig_name = os.path.basename(src_abs)
            stem, ext = os.path.splitext(orig_name)
            cand_name = orig_name
            suffix_idx = 1
            while cand_name.lower() in used_names_lower:
                cand_name = f"{stem}_{suffix_idx:02d}{ext}"
                suffix_idx += 1
            used_names_lower.add(cand_name.lower())

            dst_abs = os.path.normpath(os.path.join(medias_dir, cand_name))
            try:
                if os.path.normcase(src_abs) != os.path.normcase(dst_abs):
                    shutil.copy2(src_abs, dst_abs)
                rel_posix = f"Medias/{cand_name}"
                src_to_rel[src_key] = rel_posix
                copied_count += 1
                copied_bytes += int(item.get("size_bytes", 0))
                if cand_name != orig_name:
                    renamed.append((orig_name, cand_name))
            except Exception as exc:
                copy_errors.append({"path": src_abs, "name": orig_name, "error": str(exc)})

        # 2. Réécrire les chemins sur une copie profonde du payload (le projet courant reste 100 % intact)
        payload = copy.deepcopy(self._build_project_payload())

        def _rewrite_path(raw_fp: str) -> str:
            raw_clean = str(raw_fp or "").strip()
            if not raw_clean:
                return raw_fp
            resolved = self.resolve_media_path(raw_clean, proj_dir)
            if resolved:
                k_res = os.path.normcase(os.path.abspath(resolved))
                if k_res in src_to_rel:
                    return src_to_rel[k_res]
            k_raw = os.path.normcase(os.path.abspath(raw_clean))
            if k_raw in src_to_rel:
                return src_to_rel[k_raw]
            return raw_fp

        for c_dict in payload.get("cues", []):
            if not isinstance(c_dict, dict):
                continue
            if c_dict.get("file_path"):
                c_dict["file_path"] = _rewrite_path(str(c_dict["file_path"]))
            lcells = c_dict.get("layer_cells")
            if isinstance(lcells, dict):
                for cell in lcells.values():
                    if isinstance(cell, dict) and cell.get("file_path"):
                        cell["file_path"] = _rewrite_path(str(cell["file_path"]))
            sim_acts = c_dict.get("simultaneous_actions")
            if isinstance(sim_acts, list):
                for act in sim_acts:
                    if isinstance(act, dict) and act.get("file_path"):
                        act["file_path"] = _rewrite_path(str(act["file_path"]))

        cart_dict = payload.get("cart")
        if isinstance(cart_dict, dict) and isinstance(cart_dict.get("pads"), list):
            for pad_d in cart_dict["pads"]:
                if isinstance(pad_d, dict) and pad_d.get("file_path"):
                    pad_d["file_path"] = _rewrite_path(str(pad_d["file_path"]))

        if include_media_bin:
            for b_entry in payload.get("media_bin", []):
                if isinstance(b_entry, dict) and b_entry.get("file_path"):
                    new_rel = _rewrite_path(str(b_entry["file_path"]))
                    b_entry["file_path"] = new_rel
                    if new_rel.startswith("Medias/"):
                        b_entry["name"] = os.path.basename(new_rel)
        else:
            # Conserver uniquement les entrées du Media Bin réellement copiées ou référencées
            kept_bin = []
            for b_entry in payload.get("media_bin", []):
                if not isinstance(b_entry, dict) or not b_entry.get("file_path"):
                    continue
                new_rel = _rewrite_path(str(b_entry["file_path"]))
                if new_rel.startswith("Medias/"):
                    b_entry["file_path"] = new_rel
                    b_entry["name"] = os.path.basename(new_rel)
                    kept_bin.append(b_entry)
            payload["media_bin"] = kept_bin

        for group_key in ("layers", "surfaces", "masks"):
            for obj_d in payload.get(group_key, []):
                if isinstance(obj_d, dict):
                    for attr in ("file_path", "media_path", "image_path", "texture_path"):
                        if obj_d.get(attr):
                            obj_d[attr] = _rewrite_path(str(obj_d[attr]))

        # 3. Écrire atomiquement le fichier .qst autonome dans bundle_dir
        raw_qst_name = (project_filename or self.project_name or "Projet_QStack.qst").strip()
        if raw_qst_name.lower().endswith(".json"):
            raw_qst_name = os.path.splitext(raw_qst_name)[0] + ".qst"
        elif not raw_qst_name.lower().endswith(".qst"):
            raw_qst_name += ".qst"
        qst_dest_path = os.path.normpath(os.path.join(bundle_dir, raw_qst_name))
        self._atomic_write_json(qst_dest_path, payload)

        miss_n = len(report["missing"])
        self.log(
            f"📦 Export autonome terminé : {raw_qst_name} ({copied_count} média(s) copié(s)"
            + (f", {miss_n} introuvable(s)" if miss_n else "")
            + f") -> {bundle_dir}"
        )
        return {
            "qst_path": qst_dest_path,
            "bundle_dir": bundle_dir,
            "medias_dir": medias_dir,
            "copied_count": copied_count,
            "copied_bytes": copied_bytes,
            "missing": report["missing"],
            "copy_errors": copy_errors,
            "renamed": renamed,
        }

    def create_autosave(self, force: bool = False) -> Optional[str]:
        """Enregistre une copie horodatée atomique dans le sous-dossier 'Autosaves' (uniquement si modifié),
        puis applique la rotation automatique à 20 sauvegardes maximum (suppression des plus anciennes)."""
        if self._loading_project:
            return None
        if not force and not self.is_dirty():
            return None
        autosave_dir = self.get_autosave_dir(ensure_exists=True)
        raw_stem = os.path.splitext(self.project_name or "Projet")[0]
        safe_stem = "".join(ch if (ch.isalnum() or ch in ("-", "_", " ")) else "_" for ch in raw_stem).strip() or "Projet"
        safe_stem = safe_stem.replace(" ", "_")
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        target_path = os.path.join(autosave_dir, f"{safe_stem}_{ts}.qst")
        # Éviter toute collision si appelé deux fois dans la même seconde
        if os.path.exists(target_path):
            suffix = 1
            while os.path.exists(os.path.join(autosave_dir, f"{safe_stem}_{ts}_{suffix:02d}.qst")):
                suffix += 1
            target_path = os.path.join(autosave_dir, f"{safe_stem}_{ts}_{suffix:02d}.qst")

        payload = self._build_project_payload()
        self._atomic_write_json(target_path, payload)

        # Rotation automatique : conserver au maximum 20 sauvegardes récentes dans le dossier d'autosave
        max_backups = max(1, int(getattr(self.settings, "autosave_max_backups", 20) or 20))
        kept_count = self._rotate_autosaves(autosave_dir, max_backups=max_backups)
        self.last_autosave_time = datetime.now().strftime("%H:%M:%S")
        self.log(f"💾 Sauvegarde automatique : {os.path.basename(target_path)} ({kept_count}/{max_backups})")
        return target_path

    @staticmethod
    def _rotate_autosaves(autosave_dir: str, max_backups: int = 20) -> int:
        """Supprime les plus anciens fichiers .qst d'autosave au-delà de `max_backups`."""
        try:
            qst_files = [
                os.path.join(autosave_dir, fn)
                for fn in os.listdir(autosave_dir)
                if fn.lower().endswith(".qst") and os.path.isfile(os.path.join(autosave_dir, fn))
            ]
        except Exception:
            return 0
        qst_files.sort(key=lambda p: (os.path.getmtime(p), os.path.basename(p)), reverse=True)
        for old_p in qst_files[max_backups:]:
            try:
                os.remove(old_p)
            except Exception:
                pass
        return min(len(qst_files), max_backups)

    def list_autosaves(self) -> List[Dict[str, Any]]:
        """Liste toutes les sauvegardes automatiques récentes (dossier actif + dossier configuré), triées de la plus récente à la plus ancienne."""
        dirs_to_scan = []
        active_as = self.get_autosave_dir(ensure_exists=False)
        if active_as:
            dirs_to_scan.append(active_as)
        cfg_as = os.path.normpath(os.path.join(self.get_projects_save_dir(ensure_exists=False), "Autosaves"))
        if cfg_as and all(os.path.normcase(cfg_as) != os.path.normcase(d) for d in dirs_to_scan):
            dirs_to_scan.append(cfg_as)

        seen = set()
        results: List[Dict[str, Any]] = []
        for d in dirs_to_scan:
            if not os.path.isdir(d):
                continue
            try:
                for fn in os.listdir(d):
                    if not fn.lower().endswith(".qst"):
                        continue
                    fp = os.path.normpath(os.path.join(d, fn))
                    key = os.path.normcase(fp)
                    if key in seen or not os.path.isfile(fp):
                        continue
                    seen.add(key)
                    st = os.stat(fp)
                    results.append({
                        "path": fp,
                        "name": fn,
                        "folder": d,
                        "mtime": st.st_mtime,
                        "date_str": datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M:%S"),
                        "size_kb": max(1, int(round(st.st_size / 1024.0))),
                    })
            except Exception:
                continue
        results.sort(key=lambda e: (e["mtime"], e["name"]), reverse=True)
        return results

    def restore_from_autosave(self, autosave_path: str):
        """Restaure le contenu d'une sauvegarde automatique dans le projet courant sans écraser le fichier d'autosave au prochain Ctrl+S."""
        prev_path = self.project_path
        prev_name = self.project_name
        self.load_from_file(autosave_path, register_recent=False)
        if prev_path and os.path.basename(os.path.dirname(os.path.abspath(prev_path))).lower() != "autosaves":
            self.project_path = prev_path
            self.project_name = prev_name
        else:
            self.project_path = ""
            # Nettoyer le suffixe horodaté (_YYYYMMDD_HHMMSS) pour proposer un nom de projet propre
            stem = os.path.splitext(os.path.basename(autosave_path))[0]
            parts = stem.rsplit("_", 2)
            if len(parts) == 3 and len(parts[1]) == 8 and parts[1].isdigit() and len(parts[2]) == 6 and parts[2].isdigit():
                stem = parts[0]
            self.project_name = f"{stem}.qst"
        self.mark_dirty()
        self.log(f"🕒 Sauvegarde automatique restaurée : {os.path.basename(autosave_path)} (enregistrez via Ctrl+S pour confirmer)")

    def load_from_file(self, file_path: str, register_recent: bool = True):
        """Charge un projet depuis un fichier .qst ou .json (compatibilité ascendante garantie à 100 %
        et vérification automatique des chemins de fichiers médias introuvables)."""
        self._loading_project = True
        missing_files: List[str] = []
        try:
            abs_path = os.path.abspath(file_path)
            proj_dir = os.path.dirname(abs_path) or self.base_dir
            with open(abs_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self.project_path = abs_path
            self.project_name = os.path.basename(abs_path)
            self.osc_listen_port = int(payload.get("osc_listen_port", 53000))
            self.artnet_universe = int(payload.get("artnet_universe", 0))
            if "dashboard_crossfade_sec" in payload:
                self.settings.dashboard_crossfade_sec = max(0.0, float(payload["dashboard_crossfade_sec"]))
            if "dashboard_col_width" in payload:
                self.settings.dashboard_col_width = max(95, min(380, int(payload["dashboard_col_width"])))
            if "dashboard_row_height" in payload:
                self.settings.dashboard_row_height = max(38, min(125, int(payload["dashboard_row_height"])))
            if "audio_track_locked" in payload:
                self.settings.audio_track_locked = bool(payload["audio_track_locked"])
            if "network_track_locked" in payload:
                self.settings.network_track_locked = bool(payload["network_track_locked"])
            raw_cue_cols = payload.get("cue_list_columns")
            if isinstance(raw_cue_cols, dict) and raw_cue_cols:
                self.cue_list_columns = self.normalize_cue_list_columns(raw_cue_cols)
            else:
                # Rétrocompatibilité : anciens fichiers .qst sans configuration de colonnes -> défaut 6 colonnes
                self.cue_list_columns = self.default_cue_list_columns()

            raw_surfaces = payload.get("surfaces")
            raw_layers = payload.get("layers")
            raw_masks = payload.get("masks")
            raw_bin = payload.get("media_bin")
            if raw_surfaces and isinstance(raw_surfaces, list):
                self.surfaces = [ProjectionSurface.from_dict(s) for s in raw_surfaces]
            else:
                self._init_default_surfaces_and_layers()
            if raw_layers and isinstance(raw_layers, list):
                self.layers = [VideoLayer.from_dict(l) for l in raw_layers]
            elif not self.layers:
                self._init_default_surfaces_and_layers()
            if raw_masks and isinstance(raw_masks, list):
                self.masks = [VectorMask.from_dict(m) for m in raw_masks]
            else:
                self.masks = []
            if raw_bin and isinstance(raw_bin, list):
                self.media_bin = []
                for b in raw_bin:
                    if isinstance(b, dict) and b.get("file_path"):
                        entry = dict(b)
                        entry["file_path"] = self.resolve_media_path(str(entry["file_path"]), proj_dir)
                        self.media_bin.append(entry)
            else:
                self.media_bin = []

            raw_cart = payload.get("cart")
            self.load_cart_from_dict(raw_cart if isinstance(raw_cart, dict) else None, proj_dir=proj_dir, emit_signal=False)
            for pad in self.cart_pads.values():
                if pad.action_type == "media" and pad.file_path:
                    self.add_to_media_bin(pad.file_path, emit_signal=False)

            raw_macros = payload.get("macros")
            if isinstance(raw_macros, list):
                self.macros = [Macro.from_dict(m) for m in raw_macros if isinstance(m, dict)]
                self.macros.sort(key=lambda x: int(x.num))
            else:
                self.macros = []

            raw_sched = payload.get("scheduled_events")
            if isinstance(raw_sched, list):
                self.scheduled_events = [dict(ev) for ev in raw_sched if isinstance(ev, dict)]
            else:
                self.scheduled_events = []
            self.scheduler_enabled = bool(payload.get("scheduler_enabled", False))

            raw_cues = payload.get("cues", [])
            self.cues = [Cue.from_dict(c) for c in raw_cues]

            # Résoudre les chemins médias des Cues et cellules Multi-Layers + vérifier la cohérence des Layers
            known_layer_names = [l.name for l in self.layers]
            default_surf_name = self.surfaces[0].name if self.surfaces else "Surface 1: Cyclo Fond"
            for c in self.cues:
                if c.file_path:
                    c.file_path = self.resolve_media_path(c.file_path, proj_dir)
                    if c.cue_type in ("Audio", "Vidéo", "Image") and not os.path.exists(c.file_path):
                        missing_files.append(f"Cue {c.num} ({c.name}) : {c.file_path}")
                if isinstance(c.layer_cells, dict):
                    for lyr_key, cell in list(c.layer_cells.items()):
                        if not isinstance(cell, dict):
                            continue
                        fp = str(cell.get("file_path", "")).strip()
                        if fp:
                            resolved_fp = self.resolve_media_path(fp, proj_dir)
                            cell["file_path"] = resolved_fp
                            if not os.path.exists(resolved_fp):
                                missing_files.append(f"Cue {c.num} [{lyr_key}] : {resolved_fp}")
                        if not any(Cue._layers_match(lyr_key, kn) for kn in known_layer_names):
                            self.layers.append(VideoLayer(name=lyr_key, surface_name=default_surf_name))
                            known_layer_names.append(lyr_key)

            self.ensure_layer_colors()
            self.sanitize_mask_layer_targets()
            self.sync_cues_to_media_bin()
            if len(self.cues) >= 3 and not any(c.continue_previous_layers for c in self.cues):
                for idx in range(1, len(self.cues)):
                    prev_c = self.cues[idx - 1]
                    cur_c = self.cues[idx]
                    if prev_c.cue_type in ("Vidéo", "Image") and cur_c.cue_type not in ("Vidéo", "Image"):
                        cur_c.set_layer_continued(prev_c.layer_name, True)
                        break
            self._renumber_cues()
            first_playable = self.find_next_playable_index(0, inclusive=True)
            self.selected_index = first_playable if first_playable >= 0 else (0 if self.cues else -1)
            if register_recent:
                self.register_recent_project(abs_path)
        finally:
            self._loading_project = False
        self.reset_undo_history()
        self.project_loaded.emit()
        self.surfaces_changed.emit()
        self.layers_changed.emit()
        self.masks_changed.emit()
        self.media_bin_changed.emit()
        self.cart_changed.emit()
        self.macros_changed.emit()
        self.scheduler_changed.emit()
        self.selection_changed.emit(self.selected_index)
        self.mark_clean()
        self.log(
            f"Projet chargé : {self.project_name} ({len(self.cues)} cues, {len(self.surfaces)} surfaces, "
            f"{len(self.layers)} layers, {len(self.masks)} masques, {len(self.macros)} macros)"
        )
        if missing_files:
            preview_missing = ", ".join(missing_files[:3])
            more = f" (+{len(missing_files) - 3} autres)" if len(missing_files) > 3 else ""
            self.log(f"⚠ Médias introuvables sur le disque : {preview_missing}{more}")

    def add_cue(self, cue_type: str) -> Cue:
        """Ajoute une nouvelle Cue (ou un séparateur 'Chapitre') après la sélection courante."""
        self.push_undo_state(f"Ajout Cue [{cue_type}]")
        next_num = "§" if cue_type == "Chapitre" else str(sum(1 for c in self.cues if c.is_playable()) + 1)
        defaults = {
            "Audio": ("Nouvelle Cue Audio", 120.0, ""),
            "Vidéo": ("Nouvelle Cue Vidéo", 30.0, ""),
            "Image": ("Nouvelle Cue Image", 0.0, ""),
            "OSC": ("Commande Réseau OSC", 0.0, ""),
            "Fade": ("Fade Audio", 3.0, ""),
            "Wait": ("Attente Régie", 5.0, ""),
            "Macro": ("Exécuter Macro", 0.0, ""),
            "Chapitre": ("ACTE I — Nouveau chapitre", 0.0, ""),
        }
        name, dur, fpath = defaults.get(cue_type, ("Nouvelle Cue", 10.0, ""))
        if cue_type == "Audio":
            fpath = ensure_demo_media(self.base_dir)

        default_macro_id = ""
        default_macro_num = 0
        if cue_type == "Macro" and self.macros:
            first_m = self.macros[0]
            default_macro_id = first_m.id
            default_macro_num = int(first_m.num)
            name = f"Macro #{first_m.num} — {first_m.name}"
            dur = first_m.total_wait_duration()

        default_fade = round(max(0.0, float(getattr(self.settings, "default_cue_fade_duration", 0.0))), 2)
        default_lyr = self.get_default_visual_layer()
        default_layer_name = default_lyr.name if default_lyr is not None else "Layer 1: Cyclo Fond"
        default_blend = "Normal" if cue_type == "Image" else (default_lyr.blend_mode if default_lyr is not None else "Normal")

        # Cible par défaut intelligente pour une Cue Fade (cible la Cue sélectionnée si média, sinon 1re Cue média)
        fade_target_num = ""
        fade_target_id = ""
        fade_aud_en = True
        fade_vid_en = False
        if cue_type == "Fade" and self.cues:
            ref_cue = self.current_cue()
            if ref_cue is None or ref_cue.cue_type not in ("Audio", "Vidéo", "Image"):
                ref_cue = next((c for c in self.cues if c.cue_type in ("Audio", "Vidéo", "Image")), None)
            if ref_cue is None:
                ref_cue = next((c for c in self.cues if c.is_playable()), None)
            if ref_cue is not None:
                fade_target_num = str(ref_cue.num)
                fade_target_id = str(ref_cue.id)
                if ref_cue.cue_type in ("Vidéo", "Image"):
                    fade_vid_en = True
                    fade_aud_en = (ref_cue.cue_type == "Vidéo")
                    name = "Fade Vidéo" if ref_cue.cue_type == "Image" else "Fade Audio/Vidéo"
                else:
                    fade_aud_en = True
                    fade_vid_en = False

        new_cue = Cue(
            num=next_num,
            name=name,
            cue_type=cue_type,
            file_path=fpath,
            duration=dur,
            layer_name=default_layer_name,
            blend_mode=default_blend,
            opacity=100,
            loop=(cue_type == "Vidéo"),
            fade_in_duration=default_fade if cue_type in ("Audio", "Vidéo", "Image") else 0.0,
            fade_out_duration=default_fade if cue_type in ("Audio", "Vidéo", "Image") else 0.0,
            target_cue_num=fade_target_num if cue_type == "Fade" else "",
            target_cue_id=fade_target_id if cue_type == "Fade" else "",
            macro_id=default_macro_id if cue_type == "Macro" else "",
            macro_num=default_macro_num if cue_type == "Macro" else 0,
            fade_audio_enabled=fade_aud_en,
            fade_video_enabled=fade_vid_en,
            chapter_color="#2A4365",
        )
        insert_idx = self.selected_index + 1 if 0 <= self.selected_index < len(self.cues) else len(self.cues)
        self.cues.insert(insert_idx, new_cue)
        self._renumber_cues()
        self.selected_index = insert_idx
        self.cue_added.emit(insert_idx)
        self.selection_changed.emit(self.selected_index)
        self._auto_commit_check(f"Ajout Cue [{cue_type}]")
        if cue_type == "Chapitre":
            self.log(f"Chapitre ajouté : {new_cue.name}")
        else:
            self.log(f"Cue ajoutée : [{cue_type}] Cue {new_cue.num} - {new_cue.name}")
        return new_cue

    def remove_cue(self, index: int):
        """Supprime la Cue à l'index indiqué."""
        if 0 <= index < len(self.cues):
            self.push_undo_state(f"Suppression Cue {self.cues[index].num}")
            removed = self.cues.pop(index)
            self._renumber_cues()
            if self.selected_index >= len(self.cues):
                self.selected_index = len(self.cues) - 1
            self.cue_removed.emit(index)
            self.selection_changed.emit(self.selected_index)
            self._auto_commit_check(f"Suppression Cue {removed.num}")
            self.log(f"Cue supprimée : Cue {removed.num} ({removed.name})")

    def rename_cue(self, index: int, new_name: str) -> bool:
        """Renomme une Cue de la conduite (annulable via Ctrl+Z)."""
        new_name = (new_name or "").strip()
        if not new_name or not (0 <= index < len(self.cues)):
            return False
        cue = self.cues[index]
        old_name = cue.name
        if old_name == new_name:
            return False
        self.push_undo_state(f"Renommage Cue {cue.num}")
        cue.name = new_name
        self.cue_updated.emit(index)
        self.log(f"Cue {cue.num} renommée : '{old_name}' -> '{new_name}'")
        return True

    def move_cue(self, from_index: int, to_index: int):
        """Déplace une Cue à la volée (glisser-déposer ou boutons Monter/Descendre)
        sans interrompre la lecture."""
        if not (0 <= from_index < len(self.cues)):
            return
        to_index = max(0, min(len(self.cues) - 1, to_index))
        if from_index == to_index:
            return
        self.push_undo_state(f"Déplacement Cue {self.cues[from_index].num}")
        cue = self.cues.pop(from_index)
        self.cues.insert(to_index, cue)
        self._renumber_cues()
        self.selected_index = to_index
        self.cues_reordered.emit()
        self.selection_changed.emit(self.selected_index)
        self._auto_commit_check(f"Déplacement Cue {cue.num}")
        self.mark_dirty()
        self.log(f"Cue déplacée en position #{cue.num} : {cue.name}")

    def _renumber_cues(self):
        id_to_num: Dict[str, str] = {}
        seq = 1
        for c in self.cues:
            if c.is_chapter():
                c.num = "§"
            else:
                c.num = str(seq)
                seq += 1
            id_to_num[c.id] = c.num
        # Mettre à jour les numéros de cible des Cues de type Fade
        for c in self.cues:
            if c.target_cue_id and c.target_cue_id in id_to_num:
                c.target_cue_num = id_to_num[c.target_cue_id]
        # Mettre à jour les numéros de cible du Planificateur horaire
        for ev in self.scheduled_events:
            cid = str(ev.get("cue_id", "")).strip()
            if cid and cid in id_to_num:
                ev["cue_num"] = id_to_num[cid]

    def _sync_linked_fades(self):
        """Conservé pour compatibilité API : chaque clip gère désormais son Fade-In et Fade-Out de façon strictement indépendante."""
        return

    def set_cue_fade_out(self, index: int, val: float):
        """Modifie le Fade-Out natif et indépendant de la Cue à 'index'."""
        if not (0 <= index < len(self.cues)):
            return
        val = round(max(0.0, float(val)), 2)
        self.cues[index].fade_out_duration = val
        self.cue_updated.emit(index)

    def set_cue_fade_in(self, index: int, val: float):
        """Modifie le Fade-In natif et indépendant de la Cue à 'index'."""
        if not (0 <= index < len(self.cues)):
            return
        val = round(max(0.0, float(val)), 2)
        self.cues[index].fade_in_duration = val
        self.cue_updated.emit(index)

    @staticmethod
    def is_cue_playable(cue: Optional[Cue]) -> bool:
        """Retourne True si la Cue est jouable (non None et différente de 'Chapitre')."""
        return cue is not None and cue.is_playable()

    def find_next_playable_index(self, start_idx: int, inclusive: bool = False) -> int:
        """Retourne l'index de la première Cue jouable (en ignorant les séparateurs 'Chapitre')
        à partir de `start_idx` (inclus si `inclusive=True`, strictement après sinon), ou -1."""
        if not self.cues:
            return -1
        begin = max(0, int(start_idx) if inclusive else int(start_idx) + 1)
        for idx in range(begin, len(self.cues)):
            if self.cues[idx].is_playable():
                return idx
        return -1

    def find_prev_playable_index(self, start_idx: int, inclusive: bool = False) -> int:
        """Retourne l'index de la précédente Cue jouable avant `start_idx` (en ignorant les 'Chapitre'), ou -1."""
        if not self.cues:
            return -1
        begin = min(len(self.cues) - 1, int(start_idx) if inclusive else int(start_idx) - 1)
        for idx in range(begin, -1, -1):
            if self.cues[idx].is_playable():
                return idx
        return -1

    def find_cue_index_by_num(self, num_str: str) -> int:
        """Retourne l'index exact d'une Cue jouable par son numéro (insensible aux espaces / zéros initiaux), ou -1."""
        needle = str(num_str or "").strip()
        if not needle:
            return -1
        needle_norm = needle.lstrip("0") or "0"
        for idx, c in enumerate(self.cues):
            if not c.is_playable():
                continue
            cnum = str(c.num).strip()
            if cnum == needle or (cnum.lstrip("0") or "0") == needle_norm:
                return idx
        return -1

    # --------------------------------------------------------------------------
    # PLANIFICATEUR HORAIRE (TIME SCHEDULER)
    # --------------------------------------------------------------------------
    def set_scheduler_enabled(self, enabled: bool):
        state = bool(enabled)
        if self.scheduler_enabled != state:
            self.push_undo_state("Activation Planificateur horaire" if state else "Désactivation Planificateur horaire")
            self.scheduler_enabled = state
            self.scheduler_changed.emit()

    def add_scheduled_event(
        self,
        time_hms: str,
        cue_id: str = "",
        cue_num: str = "",
        label: str = "",
        enabled: bool = True,
    ) -> Dict[str, Any]:
        """Ajoute un déclenchement horaire (HH:MM:SS -> Cue) dans le projet."""
        self.push_undo_state("Ajout déclenchement horaire")
        resolved_cue = self.get_cue_by_id(cue_id) if cue_id else self.get_cue_by_num(cue_num)
        ev = {
            "id": str(uuid.uuid4()),
            "time_hms": str(time_hms or "19:30:00").strip(),
            "cue_id": resolved_cue.id if resolved_cue is not None else str(cue_id or ""),
            "cue_num": resolved_cue.num if resolved_cue is not None else str(cue_num or ""),
            "label": str(label or (resolved_cue.name if resolved_cue is not None else "")).strip(),
            "enabled": bool(enabled),
        }
        self.scheduled_events.append(ev)
        self.scheduled_events.sort(key=lambda e: str(e.get("time_hms", "")))
        self.scheduler_changed.emit()
        self.log(f"⏰ Planificateur : {ev['time_hms']} -> Cue {ev['cue_num']} ({ev['label']})")
        return ev

    def remove_scheduled_event(self, event_id: str) -> bool:
        for idx, ev in enumerate(self.scheduled_events):
            if str(ev.get("id", "")) == str(event_id):
                self.push_undo_state("Suppression déclenchement horaire")
                self.scheduled_events.pop(idx)
                self.scheduler_changed.emit()
                return True
        return False

    def select_cue(self, index: int):
        if -1 <= index < len(self.cues) and index != self.selected_index:
            self.selected_index = index
            self.selection_changed.emit(index)

    def current_cue(self) -> Optional[Cue]:
        if 0 <= self.selected_index < len(self.cues):
            return self.cues[self.selected_index]
        return None

    def get_cue_by_num(self, num_str: str) -> Optional[Cue]:
        idx = self.find_cue_index_by_num(num_str)
        if 0 <= idx < len(self.cues):
            return self.cues[idx]
        return None

    def get_cue_by_id(self, cue_id: str) -> Optional[Cue]:
        for c in self.cues:
            if c.id == cue_id:
                return c
        return None

    def get_index_of_cue(self, cue: Cue) -> int:
        try:
            return self.cues.index(cue)
        except ValueError:
            return -1

    def notify_cue_updated(self, cue: Cue):
        idx = self.get_index_of_cue(cue)
        if idx >= 0:
            self.cue_updated.emit(idx)

    def notify_cue_runtime(self, cue: Cue):
        idx = self.get_index_of_cue(cue)
        if idx >= 0:
            self.cue_runtime_updated.emit(idx)

    def log(self, message: str):
        self.log_message.emit(message)
