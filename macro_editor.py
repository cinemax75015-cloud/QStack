# -*- coding: utf-8 -*-
"""
QStack - Système de Macros inspiré des consoles lumière (ETC Eos / grandMA2).

Contient :
- MacroRunner : moteur d'exécution non bloquant pas à pas avec délais Wait (s),
  garde anti-récursion et annulation globale (PANIC / fermeture).
- MacroEditorDialog : bibliothèque & éditeur non bloquant de Macros avec mode
  "Enregistrer (Learn)" capturant automatiquement les actions live dans QStack
  et glisser-déposer direct vers les pads du Cartouchier.
"""

from __future__ import annotations

import copy
import time
from typing import Any, Callable, Dict, List, Optional

from PyQt6.QtCore import Qt, QMimeData, QObject, QPoint, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from models import Macro, ProjectModel


MACRO_MIME_TYPE = "application/x-qstack-macro"

MACRO_COLOR_PALETTE: Dict[str, Dict[str, str]] = {
    "lavender": {"label": "Lavande", "bg": "#2B253A", "border": "#D6BCFA", "dot": "#D6BCFA", "text": "#FAF5FF"},
    "mint":     {"label": "Menthe",  "bg": "#1F332D", "border": "#68D391", "dot": "#68D391", "text": "#E6FFFA"},
    "sky":      {"label": "Ciel",    "bg": "#1E2F42", "border": "#90CDF4", "dot": "#90CDF4", "text": "#EBF8FF"},
    "amber":    {"label": "Ambre",   "bg": "#3A2D1E", "border": "#F6AD55", "dot": "#F6AD55", "text": "#FFFAF0"},
    "peach":    {"label": "Pêche",   "bg": "#3C2626", "border": "#FBD38D", "dot": "#FBD38D", "text": "#FFFBEB"},
    "coral":    {"label": "Corail",  "bg": "#432227", "border": "#FEB2B2", "dot": "#FEB2B2", "text": "#FFF5F5"},
    "sage":     {"label": "Sauge",   "bg": "#23332C", "border": "#81E6D9", "dot": "#81E6D9", "text": "#E6FFFA"},
    "slate":    {"label": "Ardoise", "bg": "#2B2F3A", "border": "#CBD5E1", "dot": "#CBD5E1", "text": "#F1F5F9"},
}

STEP_TYPE_LABELS: List[tuple] = [
    ("command",       "Commande / Transport QStack"),
    ("layer_visible", "Layer — Activer / Désactiver"),
    ("layer_opacity", "Layer — Régler l'opacité (%)"),
    ("mire",          "Sortie Vidéo — Mire de cadrage/calibration"),
    ("freeze",        "Sortie Vidéo — Freeze (Geler l'image)"),
    ("blackout",      "Sortie Vidéo — Blackout"),
    ("show_lock",     "Régie — Show Lock"),
    ("osc",           "Réseau — Envoyer OSC Out"),
    ("artnet",        "Réseau — Envoyer Art-Net DMX"),
    ("midi",          "Réseau — Envoyer MIDI Out"),
]

_STATE_LABELS = {
    "on": "Activer (ON)",
    "off": "Couper (OFF)",
    "toggle": "Basculer (Toggle)",
}


def format_macro_step_type(step_type: str) -> str:
    mapping = {
        "command": "Commande",
        "layer_visible": "Layer",
        "layer_opacity": "Opacité",
        "mire": "Mire",
        "freeze": "Freeze",
        "blackout": "Blackout",
        "show_lock": "Show Lock",
        "osc": "OSC Out",
        "artnet": "Art-Net",
        "midi": "MIDI Out",
    }
    return mapping.get(str(step_type or ""), str(step_type or "Action"))


def format_macro_step(step: Dict[str, Any]) -> str:
    """Retourne un résumé humain lisible d'une étape de Macro."""
    if not isinstance(step, dict):
        return "--"
    st = str(step.get("type", "command") or "command")
    if st == "command":
        cmd = str(step.get("command", "")).strip()
        return cmd or "(commande vide)"
    if st == "layer_visible":
        lyr = str(step.get("layer_name", "")).strip() or "Layer 1"
        mode = _STATE_LABELS.get(str(step.get("state", "toggle")), "Basculer")
        return f"{lyr} → {mode}"
    if st == "layer_opacity":
        lyr = str(step.get("layer_name", "")).strip() or "Layer 1"
        op = max(0, min(100, int(step.get("opacity", 100))))
        return f"{lyr} → Opacité {op}%"
    if st == "mire":
        mode = _STATE_LABELS.get(str(step.get("state", "toggle")), "Basculer")
        return f"Mire → {mode}"
    if st == "freeze":
        mode = _STATE_LABELS.get(str(step.get("state", "toggle")), "Basculer")
        return f"Freeze vidéo → {mode}"
    if st == "blackout":
        mode = _STATE_LABELS.get(str(step.get("state", "toggle")), "Basculer")
        return f"Blackout → {mode}"
    if st == "show_lock":
        mode = _STATE_LABELS.get(str(step.get("state", "toggle")), "Basculer")
        return f"Show Lock → {mode}"
    if st == "osc":
        ip = str(step.get("ip", "127.0.0.1")).strip()
        port = int(step.get("port", 53000) or 53000)
        addr = str(step.get("address", "/qstack/go")).strip()
        val = str(step.get("value", "")).strip()
        v_txt = f" [{val}]" if val != "" else ""
        return f"OSC {addr}{v_txt} → {ip}:{port}"
    if st == "artnet":
        ip = str(step.get("ip", "127.0.0.1")).strip()
        uni = int(step.get("universe", 0) or 0)
        ch = int(step.get("channel", 1) or 1)
        val = int(step.get("value", 255) or 0)
        return f"Art-Net U{uni} Ch{ch}={val} → {ip}"
    if st == "midi":
        mtype = str(step.get("msg_type", "Note")).strip()
        ch = int(step.get("channel", 1) or 1)
        num = int(step.get("number", 60) or 0)
        val = int(step.get("value", 127) or 0)
        dev = str(step.get("device", "")).strip()
        dev_txt = f" ({dev})" if dev else ""
        if mtype == "PC":
            return f"MIDI PC #{num} Ch{ch}{dev_txt}"
        return f"MIDI {mtype} #{num} Val {val} Ch{ch}{dev_txt}"
    return str(step)


def _make_color_dot_icon(hex_color: str, size: int = 12) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(hex_color))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


class MacroRunner(QObject):
    """Moteur d'exécution séquentielle non bloquante des Macros QStack."""

    sig_macro_started = pyqtSignal(int, str)   # (macro_num, macro_name)
    sig_macro_finished = pyqtSignal(int, str)  # (macro_num, macro_name)
    sig_step_executed = pyqtSignal(str)        # résumé lisible

    MAX_RECURSION_DEPTH = 6

    def __init__(
        self,
        model: ProjectModel,
        on_command: Callable[[str], tuple],
        on_layer_visible: Callable[[str, str], str],
        on_layer_opacity: Callable[[str, int], str],
        on_mire: Callable[[str], str],
        on_freeze: Callable[[str], str],
        on_blackout: Callable[[str], str],
        on_show_lock: Callable[[str], str],
        on_osc: Callable[[str, int, str, str], str],
        on_artnet: Callable[[str, int, int, int], str],
        on_midi: Callable[[str, str, int, int, int], str],
        parent=None,
    ):
        super().__init__(parent)
        self.model = model
        self._on_command = on_command
        self._on_layer_visible = on_layer_visible
        self._on_layer_opacity = on_layer_opacity
        self._on_mire = on_mire
        self._on_freeze = on_freeze
        self._on_blackout = on_blackout
        self._on_show_lock = on_show_lock
        self._on_osc = on_osc
        self._on_artnet = on_artnet
        self._on_midi = on_midi
        self._active_timers: List[QTimer] = []
        self._current_depth: int = 0
        self._is_running_macro: bool = False
        self._run_generation: int = 0

    def is_executing(self) -> bool:
        return bool(self._is_running_macro or self._active_timers)

    def stop_all(self):
        """Interrompt immédiatement toutes les étapes de Macros encore en attente ou en cours (ex: PANIC ou fermeture)."""
        self._run_generation += 1
        for t in list(self._active_timers):
            try:
                t.stop()
                t.deleteLater()
            except Exception:
                pass
        self._active_timers.clear()
        self._current_depth = 0

    def run_macro(self, macro_num: int = 0, macro_id: str = "", source: str = "UI") -> tuple:
        """Lance l'exécution d'une Macro par ID ou numéro. Retourne (ok: bool, message: str)."""
        macro = self.model.resolve_macro(macro_num=macro_num, macro_id=macro_id)
        if macro is None:
            ref = f"#{macro_num}" if macro_num else "(inconnue)"
            msg = f"Macro {ref} introuvable dans le projet."
            self.model.log(f"⚡ {msg}")
            return False, msg

        if self._current_depth >= self.MAX_RECURSION_DEPTH:
            msg = f"Macro #{macro.num} ignorée : profondeur maximale d'imbrication atteinte ({self.MAX_RECURSION_DEPTH})."
            self.model.log(f"⚠ {msg}")
            return False, msg

        steps = copy.deepcopy(macro.steps or [])
        self.model.log(f"⚡ Exécution Macro #{macro.num} « {macro.name} » ({len(steps)} étape(s)) [{source}]")
        self.sig_macro_started.emit(int(macro.num), str(macro.name))

        if not steps:
            self.sig_macro_finished.emit(int(macro.num), str(macro.name))
            return True, f"Macro #{macro.num} ({macro.name}) : aucune étape."

        run_gen = self._run_generation
        self._schedule_step(macro.num, macro.name, steps, 0, self._current_depth + 1, run_gen)
        return True, f"Macro #{macro.num} — {macro.name} lancée ({len(steps)} étape(s))"

    def _schedule_step(
        self,
        macro_num: int,
        macro_name: str,
        steps: List[Dict[str, Any]],
        idx: int,
        depth: int,
        run_gen: int,
    ):
        if run_gen != self._run_generation:
            return
        if idx >= len(steps):
            self.sig_macro_finished.emit(int(macro_num), str(macro_name))
            return

        step = steps[idx]
        try:
            wait_sec = max(0.0, float(step.get("wait_sec", 0.0) or 0.0))
        except Exception:
            wait_sec = 0.0

        def _do_exec():
            if run_gen != self._run_generation:
                return
            prev_depth = self._current_depth
            prev_running = self._is_running_macro
            self._current_depth = depth
            self._is_running_macro = True
            try:
                self._execute_single_step(macro_num, idx, step)
            finally:
                self._current_depth = prev_depth
                self._is_running_macro = prev_running
            # Ne jamais poursuivre la séquence si cette étape (ex. PANIC) a appelé stop_all()
            if run_gen != self._run_generation:
                return
            self._schedule_step(macro_num, macro_name, steps, idx + 1, depth, run_gen)

        if wait_sec > 0.005:
            timer = QTimer(self)
            timer.setSingleShot(True)

            def _on_timeout(t=timer):
                if t in self._active_timers:
                    self._active_timers.remove(t)
                t.deleteLater()
                _do_exec()

            timer.timeout.connect(_on_timeout)
            self._active_timers.append(timer)
            timer.start(int(round(wait_sec * 1000.0)))
        else:
            _do_exec()

    def _execute_single_step(self, macro_num: int, step_idx: int, step: Dict[str, Any]):
        if not isinstance(step, dict):
            return
        st = str(step.get("type", "command") or "command")
        summary = ""
        try:
            if st == "command":
                cmd = str(step.get("command", "")).strip()
                if cmd:
                    ok, msg = self._on_command(cmd)
                    prefix = "✓" if ok else "⚠"
                    summary = f"{prefix} {msg or cmd}"
            elif st == "layer_visible":
                lyr = str(step.get("layer_name", "")).strip()
                state = str(step.get("state", "toggle")).strip().lower()
                summary = self._on_layer_visible(lyr, state)
            elif st == "layer_opacity":
                lyr = str(step.get("layer_name", "")).strip()
                op = max(0, min(100, int(step.get("opacity", 100))))
                summary = self._on_layer_opacity(lyr, op)
            elif st == "mire":
                state = str(step.get("state", "toggle")).strip().lower()
                summary = self._on_mire(state)
            elif st == "freeze":
                state = str(step.get("state", "toggle")).strip().lower()
                summary = self._on_freeze(state)
            elif st == "blackout":
                state = str(step.get("state", "toggle")).strip().lower()
                summary = self._on_blackout(state)
            elif st == "show_lock":
                state = str(step.get("state", "toggle")).strip().lower()
                summary = self._on_show_lock(state)
            elif st == "osc":
                ip = str(step.get("ip", "127.0.0.1")).strip() or "127.0.0.1"
                port = max(1, min(65535, int(step.get("port", 53000) or 53000)))
                addr = str(step.get("address", "/qstack/go")).strip() or "/qstack/go"
                val = str(step.get("value", "")).strip()
                summary = self._on_osc(ip, port, addr, val)
            elif st == "artnet":
                ip = str(step.get("ip", "127.0.0.1")).strip() or "127.0.0.1"
                uni = max(0, min(32767, int(step.get("universe", 0) or 0)))
                ch = max(1, min(512, int(step.get("channel", 1) or 1)))
                val = max(0, min(255, int(step.get("value", 255) or 0)))
                summary = self._on_artnet(ip, uni, ch, val)
            elif st == "midi":
                dev = str(step.get("device", "")).strip()
                mtype = str(step.get("msg_type", "Note")).strip()
                ch = max(1, min(16, int(step.get("channel", 1) or 1)))
                num = max(0, min(127, int(step.get("number", 60) or 0)))
                val = max(0, min(127, int(step.get("value", 127) or 0)))
                summary = self._on_midi(dev, mtype, ch, num, val)
        except Exception as exc:
            summary = f"Erreur étape #{step_idx + 1} : {exc}"

        if summary:
            self.sig_step_executed.emit(f"Macro #{macro_num} [{step_idx + 1}] : {summary}")
            self.model.log(f"  ↳ Macro #{macro_num} [{step_idx + 1}] : {summary}")


class MacroListWidget(QListWidget):
    """Liste des Macros supportant le glisser-déposer direct vers un pad du Cartouchier."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._drag_start_pos: Optional[QPoint] = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (
            self._drag_start_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and (event.position().toPoint() - self._drag_start_pos).manhattanLength() >= 10
        ):
            item = self.currentItem()
            if item is not None:
                macro_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
                macro_num = int(item.data(Qt.ItemDataRole.UserRole + 1) or 0)
                if macro_id and macro_num > 0:
                    drag = QDrag(self)
                    mime = QMimeData()
                    payload = f"{macro_num}:{macro_id}".encode("utf-8")
                    mime.setData(MACRO_MIME_TYPE, payload)
                    mime.setText(f"MACRO #{macro_num}")
                    drag.setMimeData(mime)

                    # Petite étiquette visuelle propre pendant le drag
                    pm = QPixmap(168, 30)
                    pm.fill(Qt.GlobalColor.transparent)
                    p = QPainter(pm)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing)
                    p.setBrush(QColor("#2B253A"))
                    p.setPen(QColor("#D6BCFA"))
                    p.drawRoundedRect(1, 1, 166, 28, 7, 7)
                    f = QFont(self.font())
                    f.setPointSize(9)
                    f.setBold(True)
                    p.setFont(f)
                    p.setPen(QColor("#FAF5FF"))
                    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, f"⚡ MACRO #{macro_num}")
                    p.end()
                    drag.setPixmap(pm)
                    drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
                    self._drag_start_pos = None
                    drag.exec(Qt.DropAction.CopyAction)
                    return
        super().mouseMoveEvent(event)


class MacroEditorDialog(QDialog):
    """Fenêtre non bloquante de gestion, édition, test et enregistrement (Learn) des Macros."""

    sig_run_macro = pyqtSignal(int, str)        # (macro_num, macro_id)
    sig_stop_macros = pyqtSignal()
    sig_learning_changed = pyqtSignal(bool, int)  # (active, macro_num)

    def __init__(
        self,
        model: ProjectModel,
        list_midi_out_devices: Optional[Callable[[], List[str]]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.model = model
        self._list_midi_out_devices = list_midi_out_devices
        self._current_macro_id: str = ""
        self._updating_ui: bool = False
        self._suppress_list_reload: bool = False
        self._is_learning: bool = False
        self._last_learn_ts: float = 0.0
        self._color_buttons: Dict[str, QPushButton] = {}
        self._selected_color: str = "lavender"

        self.setWindowTitle("Éditeur de Macros — QStack (Console Lumière)")
        self.setModal(False)
        self.resize(980, 620)
        self.setMinimumSize(820, 520)

        self._apply_dialog_style()
        self._build_ui()

        self.model.macros_changed.connect(self._refresh_macro_list)
        self.model.layers_changed.connect(self._refresh_layer_combos)
        self.model.project_loaded.connect(self._on_project_loaded)

        self._refresh_layer_combos()
        self._refresh_macro_list()

    def _apply_dialog_style(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #1A1D24;
                color: #F1F5F9;
            }
            QFrame#MacroCard {
                background-color: #212530;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
            QLabel {
                color: #E2E8F0;
            }
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
                background-color: #161920;
                color: #F8FAFC;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 12px;
            }
            QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
                border-color: #D6BCFA;
            }
            QListWidget {
                background-color: #161920;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 4px;
                outline: none;
            }
            QListWidget::item {
                padding: 7px 8px;
                border-radius: 6px;
                margin-bottom: 2px;
            }
            QListWidget::item:selected {
                background-color: #2B253A;
                color: #FAF5FF;
                border: 1px solid rgba(214, 188, 250, 0.55);
            }
            QListWidget::item:hover:!selected {
                background-color: #232734;
            }
            QTableWidget {
                background-color: #161920;
                color: #F1F5F9;
                gridline-color: rgba(255, 255, 255, 0.06);
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                selection-background-color: #2A4365;
                selection-color: #FFFFFF;
            }
            QHeaderView::section {
                background-color: #222631;
                color: #94A3B8;
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
                padding: 5px 6px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #363C4D;
                border-color: rgba(214, 188, 250, 0.50);
            }
            QPushButton:disabled {
                color: #64748B;
                background-color: #20232C;
                border-color: rgba(255, 255, 255, 0.04);
            }
        """)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Barre supérieure titre + rappel OSC / Keypad
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)
        lbl_title = QLabel("⚡ Bibliothèque & Éditeur de Macros", self)
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #FAF5FF;")
        top_bar.addWidget(lbl_title)
        top_bar.addStretch()

        lbl_hint = QLabel("Keypad : Macro <n> Enter   •   OSC : /qstack/macro/<n>   •   Glissez sur le Cartouchier", self)
        lbl_hint.setStyleSheet(
            "font-size: 11px; color: #D6BCFA; background-color: #2B253A; "
            "border: 1px solid rgba(214,188,250,0.35); border-radius: 6px; padding: 3px 9px;"
        )
        top_bar.addWidget(lbl_hint)
        root.addLayout(top_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(6)

        # ------------------------------------------------------------------
        # PANNEAU GAUCHE : BIBLIOTHÈQUE DE MACROS
        # ------------------------------------------------------------------
        left_card = QFrame(splitter)
        left_card.setObjectName("MacroCard")
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(10, 10, 10, 10)
        left_lay.setSpacing(8)

        lbl_lib = QLabel("Macros du projet", left_card)
        lbl_lib.setStyleSheet("font-size: 12px; font-weight: 700; color: #CBD5E1;")
        left_lay.addWidget(lbl_lib)

        self.list_macros = MacroListWidget(left_card)
        self.list_macros.currentItemChanged.connect(self._on_macro_selected)
        left_lay.addWidget(self.list_macros, 1)

        btn_row1 = QHBoxLayout()
        btn_row1.setSpacing(6)
        self.btn_new = QPushButton("+ Nouvelle", left_card)
        self.btn_new.setStyleSheet("""
            QPushButton { background-color: #2B253A; color: #FAF5FF; border: 1px solid #D6BCFA; }
            QPushButton:hover { background-color: #3C3254; }
        """)
        self.btn_new.clicked.connect(self._on_new_macro)
        btn_row1.addWidget(self.btn_new, 1)

        self.btn_dup = QPushButton("Dupliquer", left_card)
        self.btn_dup.clicked.connect(self._on_duplicate_macro)
        btn_row1.addWidget(self.btn_dup)

        self.btn_del = QPushButton("Suppr.", left_card)
        self.btn_del.setStyleSheet("""
            QPushButton { background-color: #432227; color: #FFF5F5; border: 1px solid rgba(254,178,178,0.45); }
            QPushButton:hover { background-color: #5C2B32; }
        """)
        self.btn_del.clicked.connect(self._on_delete_macro)
        btn_row1.addWidget(self.btn_del)
        left_lay.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        btn_row2.setSpacing(6)
        self.btn_test = QPushButton("▶ Tester la Macro", left_card)
        self.btn_test.setStyleSheet("""
            QPushButton { background-color: #1F3A2F; color: #F0FFF4; border: 1px solid #68D391; }
            QPushButton:hover { background-color: #285240; }
        """)
        self.btn_test.clicked.connect(self._on_test_macro)
        btn_row2.addWidget(self.btn_test, 1)

        self.btn_stop_all = QPushButton("⏹ Stop", left_card)
        self.btn_stop_all.setToolTip("Interrompre toute Macro en attente de délai (Wait)")
        self.btn_stop_all.clicked.connect(self.sig_stop_macros.emit)
        btn_row2.addWidget(self.btn_stop_all)
        left_lay.addLayout(btn_row2)

        lbl_drag = QLabel("💡 Glissez une Macro de cette liste directement sur un pad du Cartouchier.", left_card)
        lbl_drag.setWordWrap(True)
        lbl_drag.setStyleSheet("font-size: 10px; color: #94A3B8;")
        left_lay.addWidget(lbl_drag)

        # ------------------------------------------------------------------
        # PANNEAU DROIT : PROPRIÉTÉS, LEARN, ÉTAPES & AJOUT D'ACTION
        # ------------------------------------------------------------------
        right_host = QWidget(splitter)
        right_lay = QVBoxLayout(right_host)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(8)

        # 1. Carte Propriétés + Mode Learn
        self.card_props = QFrame(right_host)
        self.card_props.setObjectName("MacroCard")
        props_v = QVBoxLayout(self.card_props)
        props_v.setContentsMargins(10, 10, 10, 10)
        props_v.setSpacing(8)

        row_id = QHBoxLayout()
        row_id.setSpacing(8)
        row_id.addWidget(QLabel("N° :", self.card_props))
        self.sp_num = QSpinBox(self.card_props)
        self.sp_num.setRange(1, 9999)
        self.sp_num.setFixedWidth(72)
        self.sp_num.valueChanged.connect(self._on_meta_changed)
        row_id.addWidget(self.sp_num)

        row_id.addWidget(QLabel("Nom :", self.card_props))
        self.ed_name = QLineEdit(self.card_props)
        self.ed_name.setPlaceholderText("ex. Mise en noir + Cue 10, Prep Entracte...")
        self.ed_name.textEdited.connect(self._on_meta_changed)
        row_id.addWidget(self.ed_name, 1)

        # Pastilles couleur pastel
        color_row = QHBoxLayout()
        color_row.setSpacing(4)
        for key, pal in MACRO_COLOR_PALETTE.items():
            b = QPushButton("", self.card_props)
            b.setFixedSize(20, 20)
            b.setToolTip(pal["label"])
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _chk=False, k=key: self._select_color(k))
            self._color_buttons[key] = b
            color_row.addWidget(b)
        row_id.addLayout(color_row)
        props_v.addLayout(row_id)

        # Barre Enregistrement (Learn)
        learn_row = QHBoxLayout()
        learn_row.setSpacing(8)
        self.btn_learn = QPushButton("🔴 Enregistrer (Learn)", self.card_props)
        self.btn_learn.setCheckable(True)
        self.btn_learn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_learn.setToolTip(
            "Active l'enregistrement en direct : vos actions dans QStack (Command Line, GO/Pause/Panic, "
            "Layers, Mire, Freeze, Show Lock, tests OSC/Art-Net/MIDI) s'ajoutent automatiquement comme étapes."
        )
        self.btn_learn.toggled.connect(self._on_learn_toggled)
        learn_row.addWidget(self.btn_learn)

        self.chk_capture_waits = QCheckBox("Capturer les délais réels (Wait)", self.card_props)
        self.chk_capture_waits.setChecked(False)
        self.chk_capture_waits.setStyleSheet("font-size: 11px; color: #CBD5E1;")
        learn_row.addWidget(self.chk_capture_waits)

        self.lbl_learn_status = QLabel("Prêt", self.card_props)
        self.lbl_learn_status.setStyleSheet("font-size: 11px; color: #94A3B8;")
        learn_row.addWidget(self.lbl_learn_status, 1)
        props_v.addLayout(learn_row)
        self._update_learn_button_style(False)

        right_lay.addWidget(self.card_props)

        # 2. Carte Séquence d'étapes
        self.card_steps = QFrame(right_host)
        self.card_steps.setObjectName("MacroCard")
        steps_v = QVBoxLayout(self.card_steps)
        steps_v.setContentsMargins(10, 10, 10, 10)
        steps_v.setSpacing(6)

        hdr_st = QHBoxLayout()
        self.lbl_steps_title = QLabel("Étapes de la Macro (exécutées pas à pas)", self.card_steps)
        self.lbl_steps_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #CBD5E1;")
        hdr_st.addWidget(self.lbl_steps_title)
        hdr_st.addStretch()

        self.btn_step_up = QPushButton("↑", self.card_steps)
        self.btn_step_up.setFixedWidth(30)
        self.btn_step_up.setToolTip("Monter l'étape sélectionnée")
        self.btn_step_up.clicked.connect(lambda: self._move_selected_step(-1))
        hdr_st.addWidget(self.btn_step_up)

        self.btn_step_down = QPushButton("↓", self.card_steps)
        self.btn_step_down.setFixedWidth(30)
        self.btn_step_down.setToolTip("Descendre l'étape sélectionnée")
        self.btn_step_down.clicked.connect(lambda: self._move_selected_step(1))
        hdr_st.addWidget(self.btn_step_down)

        self.btn_step_del = QPushButton("Suppr. étape", self.card_steps)
        self.btn_step_del.clicked.connect(self._remove_selected_step)
        hdr_st.addWidget(self.btn_step_del)

        self.btn_steps_clear = QPushButton("Vider", self.card_steps)
        self.btn_steps_clear.clicked.connect(self._clear_all_steps)
        hdr_st.addWidget(self.btn_steps_clear)
        steps_v.addLayout(hdr_st)

        self.tbl_steps = QTableWidget(0, 4, self.card_steps)
        self.tbl_steps.setHorizontalHeaderLabels(["#", "Type", "Action détaillée", "Wait (s)"])
        self.tbl_steps.verticalHeader().setVisible(False)
        self.tbl_steps.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_steps.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl_steps.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.tbl_steps.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tbl_steps.setColumnWidth(0, 34)
        self.tbl_steps.setColumnWidth(3, 86)
        steps_v.addWidget(self.tbl_steps, 1)

        right_lay.addWidget(self.card_steps, 1)

        # 3. Carte Ajouter une étape
        self.card_add = QFrame(right_host)
        self.card_add.setObjectName("MacroCard")
        add_v = QVBoxLayout(self.card_add)
        add_v.setContentsMargins(10, 10, 10, 10)
        add_v.setSpacing(8)

        add_top = QHBoxLayout()
        add_top.setSpacing(8)
        lbl_add = QLabel("Ajouter une étape :", self.card_add)
        lbl_add.setStyleSheet("font-size: 12px; font-weight: 700; color: #D6BCFA;")
        add_top.addWidget(lbl_add)

        self.cb_step_type = QComboBox(self.card_add)
        for key, label in STEP_TYPE_LABELS:
            self.cb_step_type.addItem(label, key)
        self.cb_step_type.currentIndexChanged.connect(self._on_step_type_changed)
        add_top.addWidget(self.cb_step_type, 1)

        add_top.addWidget(QLabel("Wait avant (s) :", self.card_add))
        self.sp_step_wait = QDoubleSpinBox(self.card_add)
        self.sp_step_wait.setRange(0.0, 600.0)
        self.sp_step_wait.setDecimals(2)
        self.sp_step_wait.setSingleStep(0.5)
        self.sp_step_wait.setSuffix(" s")
        self.sp_step_wait.setFixedWidth(84)
        add_top.addWidget(self.sp_step_wait)
        add_v.addLayout(add_top)

        self.step_stack = QStackedWidget(self.card_add)
        self._build_step_builder_pages()
        add_v.addWidget(self.step_stack)

        add_btn_row = QHBoxLayout()
        add_btn_row.addStretch()
        self.btn_add_step = QPushButton("+ Ajouter l'étape à la Macro", self.card_add)
        self.btn_add_step.setStyleSheet("""
            QPushButton { background-color: #2A4365; color: #EBF8FF; border: 1px solid #90CDF4; padding: 6px 14px; }
            QPushButton:hover { background-color: #345682; }
        """)
        self.btn_add_step.clicked.connect(self._on_add_step_clicked)
        add_btn_row.addWidget(self.btn_add_step)
        add_v.addLayout(add_btn_row)

        right_lay.addWidget(self.card_add)

        splitter.addWidget(left_card)
        splitter.addWidget(right_host)
        splitter.setSizes([270, 690])
        root.addWidget(splitter, 1)

    def _build_step_builder_pages(self):
        # 0: command
        p_cmd = QWidget()
        l_cmd = QHBoxLayout(p_cmd)
        l_cmd.setContentsMargins(0, 0, 0, 0)
        l_cmd.setSpacing(6)
        self.ed_cmd = QLineEdit(p_cmd)
        self.ed_cmd.setPlaceholderText("ex. go, pause, panic, goto cue 10 go, cue 2 thru 5 fade 2")
        self.ed_cmd.returnPressed.connect(self._on_add_step_clicked)
        l_cmd.addWidget(self.ed_cmd, 1)
        self.cb_cmd_preset = QComboBox(p_cmd)
        self.cb_cmd_preset.addItems([
            "Préréglages…",
            "go",
            "pause",
            "stop",
            "panic",
            "goto cue 1 go",
            "cue 1 thru 3 fade 2",
        ])
        self.cb_cmd_preset.currentTextChanged.connect(self._apply_cmd_preset)
        self.cb_cmd_preset.setFixedWidth(150)
        l_cmd.addWidget(self.cb_cmd_preset)
        self.step_stack.addWidget(p_cmd)

        # 1: layer_visible
        p_lv = QWidget()
        l_lv = QHBoxLayout(p_lv)
        l_lv.setContentsMargins(0, 0, 0, 0)
        l_lv.setSpacing(8)
        l_lv.addWidget(QLabel("Layer :"))
        self.cb_lv_layer = QComboBox(p_lv)
        l_lv.addWidget(self.cb_lv_layer, 1)
        l_lv.addWidget(QLabel("État :"))
        self.cb_lv_state = QComboBox(p_lv)
        self.cb_lv_state.addItem("Activer (ON)", "on")
        self.cb_lv_state.addItem("Couper (OFF)", "off")
        self.cb_lv_state.addItem("Basculer (Toggle)", "toggle")
        l_lv.addWidget(self.cb_lv_state)
        self.step_stack.addWidget(p_lv)

        # 2: layer_opacity
        p_lo = QWidget()
        l_lo = QHBoxLayout(p_lo)
        l_lo.setContentsMargins(0, 0, 0, 0)
        l_lo.setSpacing(8)
        l_lo.addWidget(QLabel("Layer :"))
        self.cb_lo_layer = QComboBox(p_lo)
        l_lo.addWidget(self.cb_lo_layer, 1)
        l_lo.addWidget(QLabel("Opacité :"))
        self.sp_lo_opacity = QSpinBox(p_lo)
        self.sp_lo_opacity.setRange(0, 100)
        self.sp_lo_opacity.setValue(100)
        self.sp_lo_opacity.setSuffix(" %")
        self.sp_lo_opacity.setFixedWidth(84)
        l_lo.addWidget(self.sp_lo_opacity)
        self.step_stack.addWidget(p_lo)

        # 3: mire / 4: freeze / 5: blackout / 6: show_lock (shared state selector builder)
        self._state_combos: Dict[str, QComboBox] = {}
        for key, desc in (
            ("mire", "Mire de cadrage et calibration :"),
            ("freeze", "Gel d'image (Freeze) sur la sortie vidéo :"),
            ("blackout", "Blackout vidéo :"),
            ("show_lock", "Verrouillage Show Lock :"),
        ):
            pw = QWidget()
            lh = QHBoxLayout(pw)
            lh.setContentsMargins(0, 0, 0, 0)
            lh.setSpacing(8)
            lh.addWidget(QLabel(desc))
            cb = QComboBox(pw)
            cb.addItem("Basculer (Toggle)", "toggle")
            cb.addItem("Activer (ON)", "on")
            cb.addItem("Couper (OFF)", "off")
            lh.addWidget(cb)
            lh.addStretch()
            self._state_combos[key] = cb
            self.step_stack.addWidget(pw)

        # 7: osc
        p_osc = QWidget()
        l_osc = QHBoxLayout(p_osc)
        l_osc.setContentsMargins(0, 0, 0, 0)
        l_osc.setSpacing(6)
        self.ed_osc_ip = QLineEdit("127.0.0.1", p_osc)
        self.ed_osc_ip.setFixedWidth(115)
        self.ed_osc_ip.setPlaceholderText("IP cible")
        self.sp_osc_port = QSpinBox(p_osc)
        self.sp_osc_port.setRange(1, 65535)
        self.sp_osc_port.setValue(53000)
        self.sp_osc_port.setFixedWidth(74)
        self.ed_osc_addr = QLineEdit("/eos/cue/1/fire", p_osc)
        self.ed_osc_addr.setPlaceholderText("Adresse OSC (ex. /eos/cue/1/fire)")
        self.ed_osc_val = QLineEdit("1", p_osc)
        self.ed_osc_val.setFixedWidth(68)
        self.ed_osc_val.setPlaceholderText("Valeur")
        l_osc.addWidget(QLabel("IP:"))
        l_osc.addWidget(self.ed_osc_ip)
        l_osc.addWidget(QLabel("Port:"))
        l_osc.addWidget(self.sp_osc_port)
        l_osc.addWidget(QLabel("Addr:"))
        l_osc.addWidget(self.ed_osc_addr, 1)
        l_osc.addWidget(QLabel("Val:"))
        l_osc.addWidget(self.ed_osc_val)
        self.step_stack.addWidget(p_osc)

        # 8: artnet
        p_art = QWidget()
        l_art = QHBoxLayout(p_art)
        l_art.setContentsMargins(0, 0, 0, 0)
        l_art.setSpacing(6)
        self.ed_art_ip = QLineEdit("127.0.0.1", p_art)
        self.ed_art_ip.setFixedWidth(120)
        self.sp_art_uni = QSpinBox(p_art)
        self.sp_art_uni.setRange(0, 32767)
        self.sp_art_uni.setValue(0)
        self.sp_art_uni.setFixedWidth(64)
        self.sp_art_ch = QSpinBox(p_art)
        self.sp_art_ch.setRange(1, 512)
        self.sp_art_ch.setValue(1)
        self.sp_art_ch.setFixedWidth(64)
        self.sp_art_val = QSpinBox(p_art)
        self.sp_art_val.setRange(0, 255)
        self.sp_art_val.setValue(255)
        self.sp_art_val.setFixedWidth(68)
        l_art.addWidget(QLabel("IP:"))
        l_art.addWidget(self.ed_art_ip)
        l_art.addWidget(QLabel("Univers:"))
        l_art.addWidget(self.sp_art_uni)
        l_art.addWidget(QLabel("Canal:"))
        l_art.addWidget(self.sp_art_ch)
        l_art.addWidget(QLabel("Valeur (0-255):"))
        l_art.addWidget(self.sp_art_val)
        l_art.addStretch()
        self.step_stack.addWidget(p_art)

        # 9: midi
        p_midi = QWidget()
        l_midi = QHBoxLayout(p_midi)
        l_midi.setContentsMargins(0, 0, 0, 0)
        l_midi.setSpacing(6)
        self.cb_midi_dev = QComboBox(p_midi)
        self.cb_midi_dev.setMinimumWidth(140)
        self._refresh_midi_devices()
        self.cb_midi_type = QComboBox(p_midi)
        self.cb_midi_type.addItems(["Note", "CC", "PC"])
        self.sp_midi_ch = QSpinBox(p_midi)
        self.sp_midi_ch.setRange(1, 16)
        self.sp_midi_ch.setValue(1)
        self.sp_midi_ch.setFixedWidth(54)
        self.sp_midi_num = QSpinBox(p_midi)
        self.sp_midi_num.setRange(0, 127)
        self.sp_midi_num.setValue(60)
        self.sp_midi_num.setFixedWidth(60)
        self.sp_midi_val = QSpinBox(p_midi)
        self.sp_midi_val.setRange(0, 127)
        self.sp_midi_val.setValue(127)
        self.sp_midi_val.setFixedWidth(60)
        l_midi.addWidget(QLabel("Sortie:"))
        l_midi.addWidget(self.cb_midi_dev, 1)
        l_midi.addWidget(self.cb_midi_type)
        l_midi.addWidget(QLabel("Ch:"))
        l_midi.addWidget(self.sp_midi_ch)
        l_midi.addWidget(QLabel("#:"))
        l_midi.addWidget(self.sp_midi_num)
        l_midi.addWidget(QLabel("Val:"))
        l_midi.addWidget(self.sp_midi_val)
        self.step_stack.addWidget(p_midi)

    def _refresh_midi_devices(self):
        cur = self.cb_midi_dev.currentText()
        self.cb_midi_dev.clear()
        self.cb_midi_dev.addItem("(Défaut)")
        if callable(self._list_midi_out_devices):
            try:
                for dev in self._list_midi_out_devices() or []:
                    if dev:
                        self.cb_midi_dev.addItem(str(dev))
            except Exception:
                pass
        if cur:
            idx = self.cb_midi_dev.findText(cur)
            if idx >= 0:
                self.cb_midi_dev.setCurrentIndex(idx)

    def _refresh_layer_combos(self):
        names = [l.name for l in (self.model.layers or [])] or ["Layer 1: Cyclo Fond"]
        for cb in (self.cb_lv_layer, self.cb_lo_layer):
            prev = cb.currentText()
            cb.clear()
            cb.addItems(names)
            idx = cb.findText(prev)
            if idx >= 0:
                cb.setCurrentIndex(idx)

    def _apply_cmd_preset(self, text: str):
        if text and not text.startswith("Préréglages"):
            self.ed_cmd.setText(text)
            self.cb_cmd_preset.setCurrentIndex(0)

    def _on_step_type_changed(self, idx: int):
        if 0 <= idx < self.step_stack.count():
            self.step_stack.setCurrentIndex(idx)
            if self.cb_step_type.itemData(idx) == "midi":
                self._refresh_midi_devices()

    # ------------------------------------------------------------------
    # LISTE & SÉLECTION DES MACROS
    # ------------------------------------------------------------------
    def _on_project_loaded(self):
        self.stop_learning()
        self._refresh_layer_combos()
        self._refresh_macro_list()

    def _current_macro(self) -> Optional[Macro]:
        return self.model.get_macro_by_id(self._current_macro_id)

    def _refresh_macro_list(self):
        if self._suppress_list_reload:
            return
        prev_id = self._current_macro_id
        self._updating_ui = True
        try:
            self.list_macros.clear()
            target_row = -1
            for row_i, m in enumerate(self.model.macros):
                pal = MACRO_COLOR_PALETTE.get(m.color, MACRO_COLOR_PALETTE["lavender"])
                n_steps = len(m.steps or [])
                txt = f"#{m.num}  {m.name}  ({n_steps} étape{'s' if n_steps > 1 else ''})"
                it = QListWidgetItem(_make_color_dot_icon(pal["dot"], 12), txt)
                it.setData(Qt.ItemDataRole.UserRole, m.id)
                it.setData(Qt.ItemDataRole.UserRole + 1, int(m.num))
                self.list_macros.addItem(it)
                if m.id == prev_id:
                    target_row = row_i
            if target_row < 0 and self.model.macros:
                target_row = 0
            if target_row >= 0:
                self.list_macros.setCurrentRow(target_row)
                self._current_macro_id = self.model.macros[target_row].id
            else:
                self._current_macro_id = ""
        finally:
            self._updating_ui = False
        self._sync_right_pane()

    def _on_macro_selected(self, current: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]):
        if self._updating_ui:
            return
        if self._is_learning:
            self.stop_learning()
        self._current_macro_id = str(current.data(Qt.ItemDataRole.UserRole) or "") if current is not None else ""
        self._sync_right_pane()

    def _sync_right_pane(self):
        m = self._current_macro()
        has_m = m is not None
        self.card_props.setEnabled(has_m)
        self.card_steps.setEnabled(has_m)
        self.card_add.setEnabled(has_m)
        self.btn_dup.setEnabled(has_m)
        self.btn_del.setEnabled(has_m)
        self.btn_test.setEnabled(has_m)

        self._updating_ui = True
        try:
            if not has_m:
                self.sp_num.setValue(1)
                self.ed_name.setText("")
                self.tbl_steps.setRowCount(0)
                self.lbl_steps_title.setText("Étapes de la Macro (sélectionnez ou créez une Macro)")
                self._refresh_color_buttons("lavender")
                return

            self.sp_num.setValue(int(m.num))
            self.ed_name.setText(str(m.name))
            self._selected_color = m.color if m.color in MACRO_COLOR_PALETTE else "lavender"
            self._refresh_color_buttons(self._selected_color)
            self._populate_steps_table(m)
        finally:
            self._updating_ui = False

    def _refresh_color_buttons(self, active_key: str):
        for k, b in self._color_buttons.items():
            pal = MACRO_COLOR_PALETTE[k]
            if k == active_key:
                b.setStyleSheet(
                    f"background-color: {pal['dot']}; border: 2px solid #FFFFFF; border-radius: 10px;"
                )
            else:
                b.setStyleSheet(
                    f"background-color: {pal['dot']}; border: 1px solid rgba(0,0,0,0.45); border-radius: 10px;"
                )

    def _select_color(self, key: str):
        m = self._current_macro()
        if m is None or key not in MACRO_COLOR_PALETTE:
            return
        self._selected_color = key
        m.color = key
        self._refresh_color_buttons(key)
        self.model.notify_macros_changed()

    def _on_meta_changed(self):
        if self._updating_ui:
            return
        m = self._current_macro()
        if m is None:
            return
        new_num = int(self.sp_num.value())
        num_changed = (new_num != int(m.num))
        if num_changed:
            conflict = self.model.get_macro_by_num(new_num)
            if conflict is not None and conflict.id != m.id:
                self.lbl_learn_status.setText(f"⚠ Le numéro #{new_num} est déjà utilisé par « {conflict.name} ».")
                self.lbl_learn_status.setStyleSheet("font-size: 11px; color: #FEB2B2;")
                return
            m.num = new_num
        raw_name = self.ed_name.text()
        m.name = raw_name if raw_name.strip() else f"Macro {m.num}"
        if not self._is_learning:
            self.lbl_learn_status.setText("Prêt")
            self.lbl_learn_status.setStyleSheet("font-size: 11px; color: #94A3B8;")
        # Mettre à jour le libellé en place sans écraser le curseur de ed_name ni détruire la table
        cur_item = self.list_macros.currentItem()
        if cur_item is not None and str(cur_item.data(Qt.ItemDataRole.UserRole) or "") == m.id:
            n_steps = len(m.steps or [])
            cur_item.setText(f"#{m.num}  {m.name}  ({n_steps} étape{'s' if n_steps > 1 else ''})")
            cur_item.setData(Qt.ItemDataRole.UserRole + 1, int(m.num))
        if num_changed:
            self.model.notify_macros_changed()
        else:
            self._suppress_list_reload = True
            try:
                self.model.notify_macros_changed()
            finally:
                self._suppress_list_reload = False

    def _populate_steps_table(self, m: Macro):
        steps = m.steps or []
        total_w = m.total_wait_duration()
        dur_txt = f" — Durée Wait cumulée : {total_w:.2f} s" if total_w > 0 else ""
        self.lbl_steps_title.setText(f"Étapes de Macro #{m.num} ({len(steps)} étape{'s' if len(steps) > 1 else ''}){dur_txt}")
        self.tbl_steps.setRowCount(len(steps))
        for row_i, step in enumerate(steps):
            self.tbl_steps.setRowHeight(row_i, 30)
            it_idx = QTableWidgetItem(str(row_i + 1))
            it_idx.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_steps.setItem(row_i, 0, it_idx)

            it_type = QTableWidgetItem(format_macro_step_type(step.get("type", "")))
            it_type.setForeground(QColor("#D6BCFA"))
            self.tbl_steps.setItem(row_i, 1, it_type)

            it_desc = QTableWidgetItem(format_macro_step(step))
            self.tbl_steps.setItem(row_i, 2, it_desc)

            sp_w = QDoubleSpinBox(self.tbl_steps)
            sp_w.setRange(0.0, 600.0)
            sp_w.setDecimals(2)
            sp_w.setSingleStep(0.5)
            sp_w.setSuffix("s")
            try:
                sp_w.setValue(max(0.0, float(step.get("wait_sec", 0.0) or 0.0)))
            except Exception:
                sp_w.setValue(0.0)
            sp_w.valueChanged.connect(lambda val, r=row_i: self._on_step_wait_changed(r, val))
            self.tbl_steps.setCellWidget(row_i, 3, sp_w)

    def _on_step_wait_changed(self, row_i: int, val: float):
        if self._updating_ui:
            return
        m = self._current_macro()
        if m is None or not (0 <= row_i < len(m.steps)):
            return
        m.steps[row_i]["wait_sec"] = round(max(0.0, float(val)), 2)
        total_w = m.total_wait_duration()
        dur_txt = f" — Durée Wait cumulée : {total_w:.2f} s" if total_w > 0 else ""
        self.lbl_steps_title.setText(f"Étapes de Macro #{m.num} ({len(m.steps)} étape{'s' if len(m.steps) > 1 else ''}){dur_txt}")
        # Éviter la reconstruction destructrice du QDoubleSpinBox actif pendant la saisie
        self._suppress_list_reload = True
        try:
            self.model.macros_changed.emit()
        finally:
            self._suppress_list_reload = False

    # ------------------------------------------------------------------
    # CRUD MACROS & ÉTAPES
    # ------------------------------------------------------------------
    def _on_new_macro(self):
        m = self.model.add_macro()
        self._current_macro_id = m.id
        self._refresh_macro_list()
        self.ed_name.setFocus()
        self.ed_name.selectAll()

    def _on_duplicate_macro(self):
        if not self._current_macro_id:
            return
        dup = self.model.duplicate_macro(self._current_macro_id)
        if dup is not None:
            self._current_macro_id = dup.id
            self._refresh_macro_list()

    def _on_delete_macro(self):
        m = self._current_macro()
        if m is None:
            return
        if self._is_learning:
            self.stop_learning()
        self.model.remove_macro(m.id)

    def _on_test_macro(self):
        m = self._current_macro()
        if m is None:
            return
        if self._is_learning:
            self.stop_learning()
        self.sig_run_macro.emit(int(m.num), str(m.id))

    def _build_step_from_form(self) -> Optional[Dict[str, Any]]:
        st = str(self.cb_step_type.currentData() or "command")
        wait_sec = round(max(0.0, float(self.sp_step_wait.value())), 2)
        if st == "command":
            cmd = self.ed_cmd.text().strip()
            if not cmd:
                QMessageBox.information(self, "Macro", "Saisissez une commande QStack (ex. go, goto cue 10 go, cue 2 thru 5 fade 2).")
                return None
            return {"type": "command", "command": cmd, "wait_sec": wait_sec}
        if st == "layer_visible":
            return {
                "type": "layer_visible",
                "layer_name": self.cb_lv_layer.currentText().strip(),
                "state": str(self.cb_lv_state.currentData() or "toggle"),
                "wait_sec": wait_sec,
            }
        if st == "layer_opacity":
            return {
                "type": "layer_opacity",
                "layer_name": self.cb_lo_layer.currentText().strip(),
                "opacity": int(self.sp_lo_opacity.value()),
                "wait_sec": wait_sec,
            }
        if st in ("mire", "freeze", "blackout", "show_lock"):
            cb = self._state_combos[st]
            return {"type": st, "state": str(cb.currentData() or "toggle"), "wait_sec": wait_sec}
        if st == "osc":
            addr = self.ed_osc_addr.text().strip() or "/qstack/go"
            if not addr.startswith("/"):
                addr = "/" + addr
            return {
                "type": "osc",
                "ip": self.ed_osc_ip.text().strip() or "127.0.0.1",
                "port": int(self.sp_osc_port.value()),
                "address": addr,
                "value": self.ed_osc_val.text().strip(),
                "wait_sec": wait_sec,
            }
        if st == "artnet":
            return {
                "type": "artnet",
                "ip": self.ed_art_ip.text().strip() or "127.0.0.1",
                "universe": int(self.sp_art_uni.value()),
                "channel": int(self.sp_art_ch.value()),
                "value": int(self.sp_art_val.value()),
                "wait_sec": wait_sec,
            }
        if st == "midi":
            dev = self.cb_midi_dev.currentText().strip()
            if dev == "(Défaut)":
                dev = ""
            return {
                "type": "midi",
                "device": dev,
                "msg_type": self.cb_midi_type.currentText().strip() or "Note",
                "channel": int(self.sp_midi_ch.value()),
                "number": int(self.sp_midi_num.value()),
                "value": int(self.sp_midi_val.value()),
                "wait_sec": wait_sec,
            }
        return None

    def _on_add_step_clicked(self):
        m = self._current_macro()
        if m is None:
            return
        step = self._build_step_from_form()
        if step is None:
            return
        self.model.push_undo_state(f"Ajout étape Macro #{m.num}")
        m.steps.append(step)
        self.model.macros_changed.emit()
        self._populate_steps_table(m)
        self.tbl_steps.selectRow(len(m.steps) - 1)
        if step.get("type") == "command":
            self.ed_cmd.clear()

    def _move_selected_step(self, delta: int):
        m = self._current_macro()
        if m is None:
            return
        row = self.tbl_steps.currentRow()
        target = row + int(delta)
        if not (0 <= row < len(m.steps)) or not (0 <= target < len(m.steps)):
            return
        self.model.push_undo_state(f"Réordonnancement Macro #{m.num}")
        m.steps[row], m.steps[target] = m.steps[target], m.steps[row]
        self.model.macros_changed.emit()
        self._populate_steps_table(m)
        self.tbl_steps.selectRow(target)

    def _remove_selected_step(self):
        m = self._current_macro()
        if m is None:
            return
        row = self.tbl_steps.currentRow()
        if not (0 <= row < len(m.steps)):
            return
        self.model.push_undo_state(f"Suppression étape Macro #{m.num}")
        m.steps.pop(row)
        self.model.macros_changed.emit()
        self._populate_steps_table(m)
        if m.steps:
            self.tbl_steps.selectRow(min(row, len(m.steps) - 1))

    def _clear_all_steps(self):
        m = self._current_macro()
        if m is None or not m.steps:
            return
        self.model.push_undo_state(f"Vidage étapes Macro #{m.num}")
        m.steps.clear()
        self.model.macros_changed.emit()
        self._populate_steps_table(m)

    # ------------------------------------------------------------------
    # MODE ENREGISTRER (LEARN)
    # ------------------------------------------------------------------
    def is_learning(self) -> bool:
        return bool(self._is_learning and self._current_macro() is not None)

    def stop_learning(self):
        if self._is_learning:
            self._is_learning = False
            self.btn_learn.blockSignals(True)
            self.btn_learn.setChecked(False)
            self.btn_learn.blockSignals(False)
            self._update_learn_button_style(False)
            self.lbl_learn_status.setText("Enregistrement arrêté.")
            self.lbl_learn_status.setStyleSheet("font-size: 11px; color: #94A3B8;")
            self.sig_learning_changed.emit(False, 0)

    def _on_learn_toggled(self, checked: bool):
        m = self._current_macro()
        if checked and m is None:
            self.btn_learn.setChecked(False)
            return
        self._is_learning = bool(checked)
        self._last_learn_ts = time.monotonic()
        self._update_learn_button_style(self._is_learning)
        if self._is_learning and m is not None:
            self.lbl_learn_status.setText(f"● REC actif sur Macro #{m.num} — Effectuez vos actions dans QStack…")
            self.lbl_learn_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #FEB2B2;")
            self.model.log(f"🔴 Macro Learn démarré sur Macro #{m.num} ({m.name})")
            self.sig_learning_changed.emit(True, int(m.num))
        else:
            self.lbl_learn_status.setText("Enregistrement arrêté.")
            self.lbl_learn_status.setStyleSheet("font-size: 11px; color: #94A3B8;")
            self.model.log("⏹ Macro Learn arrêté.")
            self.sig_learning_changed.emit(False, 0)

    def _update_learn_button_style(self, active: bool):
        if active:
            self.btn_learn.setText("⏹ Arrêter Learn (REC)")
            self.btn_learn.setStyleSheet("""
                QPushButton {
                    background-color: #7F1D1D;
                    color: #FFF5F5;
                    border: 1.5px solid #FEB2B2;
                    border-radius: 7px;
                    padding: 5px 12px;
                    font-weight: 700;
                }
                QPushButton:hover { background-color: #991B1B; }
            """)
        else:
            self.btn_learn.setText("🔴 Enregistrer (Learn)")
            self.btn_learn.setStyleSheet("""
                QPushButton {
                    background-color: #432227;
                    color: #FED7D7;
                    border: 1px solid rgba(254, 178, 178, 0.45);
                    border-radius: 7px;
                    padding: 5px 12px;
                    font-weight: 600;
                }
                QPushButton:hover { background-color: #5C2B32; border-color: #FEB2B2; }
            """)

    def record_action_step(self, step: Dict[str, Any], coalesce_same_layer_opacity: bool = True) -> bool:
        """Appelé par QStack en mode Learn pour capturer automatiquement une action live."""
        if not self.is_learning() or not isinstance(step, dict):
            return False
        m = self._current_macro()
        if m is None:
            return False
        now = time.monotonic()
        step_copy = copy.deepcopy(step)
        # Fusionner les glissements continus de fader d'opacité Layer (évite de créer 50 étapes pour un glissement)
        if (
            coalesce_same_layer_opacity
            and step_copy.get("type") == "layer_opacity"
            and m.steps
            and m.steps[-1].get("type") == "layer_opacity"
            and m.steps[-1].get("layer_name") == step_copy.get("layer_name")
            and (now - self._last_learn_ts) < 1.2
        ):
            m.steps[-1]["opacity"] = step_copy.get("opacity", 100)
            self._last_learn_ts = now
            self._suppress_list_reload = True
            try:
                self.model.macros_changed.emit()
            finally:
                self._suppress_list_reload = False
            self._populate_steps_table(m)
            self.tbl_steps.selectRow(len(m.steps) - 1)
            self.lbl_learn_status.setText(f"● REC (#{len(m.steps)}) : {format_macro_step(m.steps[-1])}")
            return True

        if "wait_sec" not in step_copy:
            if self.chk_capture_waits.isChecked() and len(m.steps) > 0:
                dt = max(0.0, now - self._last_learn_ts)
                step_copy["wait_sec"] = round(dt, 2) if dt >= 0.15 else 0.0
            else:
                step_copy["wait_sec"] = 0.0
        self._last_learn_ts = now
        self.model.push_undo_state(f"Capture Learn Macro #{m.num}")
        m.steps.append(step_copy)
        self.model.macros_changed.emit()
        self._populate_steps_table(m)
        self.tbl_steps.selectRow(len(m.steps) - 1)
        self.lbl_learn_status.setText(f"● REC (#{len(m.steps)}) : {format_macro_step(step_copy)}")
        return True

    def closeEvent(self, event):
        self.stop_learning()
        super().closeEvent(event)
