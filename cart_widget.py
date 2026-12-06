# -*- coding: utf-8 -*-
"""
QStack — Module Cartouchier ("Cart")
Déclenchement instantané d'actions improvisées au plateau en parallèle de la conduite principale,
sans jamais interrompre la Cue active ni déplacer le curseur GO.
"""

import os
from typing import Dict, Optional

from PyQt6.QtCore import Qt, QPoint, QRectF, QSize, QMimeData, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QBrush, QFont, QFontMetrics, QKeySequence, QDrag, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel,
    QDialog, QFormLayout, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox,
    QCheckBox, QFileDialog, QMenu, QFrame, QSizePolicy, QKeySequenceEdit,
    QStackedWidget, QScrollArea,
)

from models import ProjectModel, CartPad, Cue
from media_engine import MediaEngine
from line_icons import draw_line_icon, get_line_icon
from macro_editor import MACRO_MIME_TYPE


CART_PAD_MIME_TYPE = "application/x-qstack-cart-pad-index"


# Palette pastel douce coordonnée au thème "macOS Dark Pastel" de QStack
CART_PASTEL_PALETTE: Dict[str, Dict[str, str]] = {
    "mint":     {"name": "Menthe",    "bg": "#213433", "bg_active": "#22543D", "dot": "#6EE7B7", "border": "#68D391", "text": "#F0FFF4"},
    "sage":     {"name": "Sauge",     "bg": "#23352D", "bg_active": "#276749", "dot": "#86EFAC", "border": "#68D391", "text": "#F0FFF4"},
    "sky":      {"name": "Bleu ciel", "bg": "#233142", "bg_active": "#2A4365", "dot": "#90CDF4", "border": "#90CDF4", "text": "#EBF8FF"},
    "amber":    {"name": "Ambre",     "bg": "#383123", "bg_active": "#5F4322", "dot": "#FBD38D", "border": "#FBD38D", "text": "#FFFBEB"},
    "peach":    {"name": "Pêche",     "bg": "#3B2C27", "bg_active": "#653723", "dot": "#FDBA74", "border": "#FDBA74", "text": "#FFF7ED"},
    "lavender": {"name": "Lavande",   "bg": "#2F2940", "bg_active": "#44337A", "dot": "#C4B5FD", "border": "#D6BCFA", "text": "#F5F3FF"},
    "coral":    {"name": "Corail",    "bg": "#3D2529", "bg_active": "#632B30", "dot": "#FEB2B2", "border": "#FEB2B2", "text": "#FFF5F5"},
    "slate":    {"name": "Ardoise",   "bg": "#2B2F3A", "bg_active": "#384152", "dot": "#CBD5E1", "border": "#94A3B8", "text": "#F1F5F9"},
}


class CartPadEditorDialog(QDialog):
    """Dialogue compact d'édition d'un Pad du Cartouchier (mode Édition uniquement)."""

    def __init__(self, model: ProjectModel, pad: CartPad, parent=None):
        super().__init__(parent)
        self.model = model
        self.pad = CartPad.from_dict(pad.to_dict())
        self._selected_color = self.pad.color if self.pad.color in CART_PASTEL_PALETTE else "mint"
        self.result_pad: Optional[CartPad] = None

        self.setWindowTitle(f"Configurer le Pad #{self.pad.index + 1} — Cartouchier")
        self.setMinimumWidth(420)
        self.setStyleSheet("""
            QDialog {
                background-color: #1B1D23;
                color: #F1F5F9;
            }
            QLabel {
                color: #CBD5E1;
                font-size: 11px;
            }
        """)
        self._build_ui()
        self._load_pad_values()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        form = QFormLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)

        self.ed_label = QLineEdit(self)
        self.ed_label.setPlaceholderText("Nom court affiché sur le pad (ex: Applaudissements, Noir...)")
        self.ed_label.setMinimumHeight(28)
        form.addRow("Libellé court :", self.ed_label)

        self.cb_action = QComboBox(self)
        self.cb_action.setMinimumHeight(28)
        self.cb_action.addItem("🔊 Fichier Média (Audio / Vidéo / Image)", "media")
        self.cb_action.addItem("▶ Cue existante du projet", "cue")
        self.cb_action.addItem("⚡ Macro du projet (Console Lumière)", "macro")
        self.cb_action.addItem("📡 Commande OSC (UDP)", "osc")
        self.cb_action.addItem("💡 Commande Art-Net DMX (6454)", "artnet")
        self.cb_action.addItem("⬛ Blackout Vidéo (Mode Toggle)", "blackout")
        self.cb_action.addItem("↩ Retour en arrière (Annuler — Ctrl+Z)", "undo")
        self.cb_action.addItem("🕘 Historique des actions...", "history")
        self.cb_action.currentIndexChanged.connect(self._on_action_type_changed)
        form.addRow("Action :", self.cb_action)

        root.addLayout(form)

        # Panneaux contextuels par type d'action
        self.stack = QStackedWidget(self)
        self.stack.setStyleSheet("""
            QStackedWidget {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
        """)

        # Page 0 : Média
        pg_media = QWidget()
        fm_m = QFormLayout(pg_media)
        fm_m.setContentsMargins(10, 10, 10, 10)
        fm_m.setSpacing(8)
        file_row = QHBoxLayout()
        file_row.setSpacing(6)
        self.ed_media_path = QLineEdit()
        self.ed_media_path.setMinimumHeight(28)
        self.ed_media_path.setPlaceholderText("Chemin du fichier Audio, Vidéo ou Image...")
        btn_browse = QPushButton("📂")
        btn_browse.setFixedSize(32, 28)
        btn_browse.setToolTip("Choisir un fichier média sur le disque")
        btn_browse.clicked.connect(self._browse_media)
        file_row.addWidget(self.ed_media_path, 1)
        file_row.addWidget(btn_browse)
        fm_m.addRow("Fichier :", file_row)

        self.cb_media_layer = QComboBox()
        self.cb_media_layer.setMinimumHeight(28)
        for lyr in self.model.layers:
            self.cb_media_layer.addItem(lyr.name)
        fm_m.addRow("Layer vidéo :", self.cb_media_layer)

        self.sp_media_vol = QDoubleSpinBox()
        self.sp_media_vol.setMinimumHeight(28)
        self.sp_media_vol.setRange(-60.0, 6.0)
        self.sp_media_vol.setSuffix(" dB")
        self.sp_media_vol.setSingleStep(1.0)
        fm_m.addRow("Gain audio :", self.sp_media_vol)

        self.chk_media_loop = QCheckBox("Lecture en boucle (Loop)")
        fm_m.addRow("", self.chk_media_loop)
        self.stack.addWidget(pg_media)

        # Page 1 : Cue existante
        pg_cue = QWidget()
        fm_c = QFormLayout(pg_cue)
        fm_c.setContentsMargins(10, 10, 10, 10)
        fm_c.setSpacing(8)
        self.cb_cue_pick = QComboBox()
        self.cb_cue_pick.setMinimumHeight(28)
        for c in self.model.cues:
            if c.is_chapter():
                continue
            self.cb_cue_pick.addItem(f"Cue {c.num} — {c.name} [{c.display_type()}]", c.id)
        fm_c.addRow("Cue liée :", self.cb_cue_pick)
        lbl_cue_note = QLabel("La Cue sera lancée en parallèle sans déplacer le curseur GO ni couper la conduite.")
        lbl_cue_note.setWordWrap(True)
        lbl_cue_note.setStyleSheet("color: #94A3B8; font-size: 10px;")
        fm_c.addRow("", lbl_cue_note)
        self.stack.addWidget(pg_cue)

        # Page 2 : OSC
        pg_osc = QWidget()
        fm_o = QFormLayout(pg_osc)
        fm_o.setContentsMargins(10, 10, 10, 10)
        fm_o.setSpacing(8)
        self.ed_osc_ip = QLineEdit()
        self.ed_osc_ip.setMinimumHeight(28)
        self.sp_osc_port = QSpinBox()
        self.sp_osc_port.setMinimumHeight(28)
        self.sp_osc_port.setRange(1, 65535)
        ip_row = QHBoxLayout()
        ip_row.addWidget(self.ed_osc_ip, 2)
        ip_row.addWidget(self.sp_osc_port, 1)
        fm_o.addRow("IP / Port :", ip_row)
        self.ed_osc_addr = QLineEdit()
        self.ed_osc_addr.setMinimumHeight(28)
        self.ed_osc_addr.setPlaceholderText("/eos/cue/1/fire")
        fm_o.addRow("Adresse OSC :", self.ed_osc_addr)
        self.stack.addWidget(pg_osc)

        # Page 3 : Art-Net DMX
        pg_dmx = QWidget()
        fm_d = QFormLayout(pg_dmx)
        fm_d.setContentsMargins(10, 10, 10, 10)
        fm_d.setSpacing(8)
        self.ed_dmx_ip = QLineEdit()
        self.ed_dmx_ip.setMinimumHeight(28)
        fm_d.addRow("IP Art-Net :", self.ed_dmx_ip)
        dmx_row = QHBoxLayout()
        self.sp_dmx_univ = QSpinBox()
        self.sp_dmx_univ.setMinimumHeight(28)
        self.sp_dmx_univ.setRange(0, 15)
        self.sp_dmx_univ.setPrefix("Univ ")
        self.sp_dmx_ch = QSpinBox()
        self.sp_dmx_ch.setMinimumHeight(28)
        self.sp_dmx_ch.setRange(1, 512)
        self.sp_dmx_ch.setPrefix("Ch ")
        self.sp_dmx_val = QSpinBox()
        self.sp_dmx_val.setMinimumHeight(28)
        self.sp_dmx_val.setRange(0, 255)
        self.sp_dmx_val.setPrefix("Val ")
        dmx_row.addWidget(self.sp_dmx_univ)
        dmx_row.addWidget(self.sp_dmx_ch)
        dmx_row.addWidget(self.sp_dmx_val)
        fm_d.addRow("Canal DMX :", dmx_row)
        self.stack.addWidget(pg_dmx)

        # Page 4 : Blackout
        pg_blk = QWidget()
        vb_b = QVBoxLayout(pg_blk)
        vb_b.setContentsMargins(12, 12, 12, 12)
        lbl_b = QLabel("⬛ Bascule instantanément le Noir Vidéo (Blackout) sur la sortie scène sans interrompre l'audio ni le curseur GO.")
        lbl_b.setWordWrap(True)
        lbl_b.setStyleSheet("color: #CBD5E1; font-size: 11px;")
        vb_b.addWidget(lbl_b)
        self.stack.addWidget(pg_blk)

        # Page 5 : Retour en arrière (Annuler)
        pg_undo = QWidget()
        vb_u = QVBoxLayout(pg_undo)
        vb_u.setContentsMargins(12, 12, 12, 12)
        lbl_u = QLabel("↩ Exécute immédiatement un Retour en arrière (Annuler / Ctrl+Z) sur la dernière modification du projet, avec mise à jour du dirty flag.")
        lbl_u.setWordWrap(True)
        lbl_u.setStyleSheet("color: #CBD5E1; font-size: 11px;")
        vb_u.addWidget(lbl_u)
        self.stack.addWidget(pg_undo)

        # Page 6 : Historique des actions
        pg_hist = QWidget()
        vb_h = QVBoxLayout(pg_hist)
        vb_h.setContentsMargins(12, 12, 12, 12)
        lbl_h = QLabel("🕘 Ouvre la fenêtre d'Historique des actions récentes pour revenir directement à une étape précise du projet.")
        lbl_h.setWordWrap(True)
        lbl_h.setStyleSheet("color: #CBD5E1; font-size: 11px;")
        vb_h.addWidget(lbl_h)
        self.stack.addWidget(pg_hist)

        # Page 7 : Macro QStack
        pg_macro = QWidget()
        fm_mac = QFormLayout(pg_macro)
        fm_mac.setContentsMargins(10, 10, 10, 10)
        fm_mac.setSpacing(8)
        self.cb_macro_pick = QComboBox()
        self.cb_macro_pick.setMinimumHeight(28)
        if self.model.macros:
            for m in self.model.macros:
                self.cb_macro_pick.addItem(f"Macro #{m.num} — {m.name} ({len(m.steps)} étape(s))", (int(m.num), m.id))
        else:
            self.cb_macro_pick.addItem("(Aucune Macro dans le projet — créez-en dans l'Éditeur de Macros)", (0, ""))
        fm_mac.addRow("Macro cible :", self.cb_macro_pick)
        lbl_mac_note = QLabel("⚡ Exécute instantanément la séquence d'étapes de la Macro en parallèle sans déplacer GO.")
        lbl_mac_note.setWordWrap(True)
        lbl_mac_note.setStyleSheet("color: #D6BCFA; font-size: 10px;")
        fm_mac.addRow("", lbl_mac_note)
        self.stack.addWidget(pg_macro)

        root.addWidget(self.stack)

        # Sélecteur de pastille couleur pastel
        color_row = QHBoxLayout()
        color_row.setSpacing(6)
        lbl_col = QLabel("Pastille :", self)
        color_row.addWidget(lbl_col)
        self._color_btns: Dict[str, QPushButton] = {}
        for c_key, pal in CART_PASTEL_PALETTE.items():
            b = QPushButton("", self)
            b.setCheckable(True)
            b.setFixedSize(22, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"Couleur pastel : {pal['name']}")
            b.setStyleSheet(f"""
                QPushButton {{
                    background-color: {pal['dot']};
                    border: 2px solid transparent;
                    border-radius: 11px;
                }}
                QPushButton:checked {{
                    border: 2px solid #FFFFFF;
                }}
            """)
            b.clicked.connect(lambda checked=False, k=c_key: self._select_color(k))
            color_row.addWidget(b)
            self._color_btns[c_key] = b
        color_row.addStretch()
        root.addLayout(color_row)

        # Raccourci clavier + Note MIDI optionnels
        trig_form = QFormLayout()
        trig_form.setHorizontalSpacing(10)
        trig_form.setVerticalSpacing(8)
        sc_row = QHBoxLayout()
        self.key_edit = QKeySequenceEdit(self)
        self.key_edit.setMinimumHeight(28)
        self.key_edit.setToolTip("Raccourci clavier optionnel pour déclencher ce pad instantanément (ex: F5, Ctrl+1)")
        btn_clr_sc = QPushButton("✕")
        btn_clr_sc.setFixedSize(28, 28)
        btn_clr_sc.setToolTip("Effacer le raccourci clavier")
        btn_clr_sc.clicked.connect(self.key_edit.clear)
        sc_row.addWidget(self.key_edit, 1)
        sc_row.addWidget(btn_clr_sc)
        trig_form.addRow("Raccourci clavier :", sc_row)

        self.sp_midi_note = QSpinBox(self)
        self.sp_midi_note.setMinimumHeight(28)
        self.sp_midi_note.setRange(-1, 127)
        self.sp_midi_note.setSpecialValueText("Aucun")
        self.sp_midi_note.setPrefix("Note MIDI ")
        self.sp_midi_note.setToolTip("Numéro de Note MIDI optionnel (0..127) déclenchant ce pad en direct (-1 = Aucun)")
        trig_form.addRow("Note MIDI :", self.sp_midi_note)
        root.addLayout(trig_form)

        # Boutons de validation
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_clear = QPushButton("🗑 Vider le pad", self)
        btn_clear.setFixedHeight(30)
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.setStyleSheet("""
            QPushButton {
                background-color: #4A2529;
                color: #FEB2B2;
                border: 1px solid rgba(254, 178, 178, 0.35);
                border-radius: 8px;
                padding: 2px 10px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #632B30; color: #FFF5F5; }
        """)
        btn_clear.clicked.connect(self._on_clear_pad)
        btn_row.addWidget(btn_clear)
        btn_row.addStretch()

        btn_cancel = QPushButton("Annuler", self)
        btn_cancel.setFixedHeight(30)
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("✓ Enregistrer", self)
        btn_ok.setFixedHeight(30)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid #68D391;
                border-radius: 8px;
                padding: 2px 14px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #2A684B; }
        """)
        btn_ok.clicked.connect(self._on_accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        root.addLayout(btn_row)

    def _select_color(self, c_key: str):
        self._selected_color = c_key
        for k, b in self._color_btns.items():
            b.blockSignals(True)
            b.setChecked(k == c_key)
            b.blockSignals(False)

    def _on_action_type_changed(self):
        act = str(self.cb_action.currentData() or "media")
        idx_map = {"media": 0, "cue": 1, "osc": 2, "artnet": 3, "blackout": 4, "undo": 5, "history": 6, "macro": 7}
        self.stack.setCurrentIndex(idx_map.get(act, 0))

    def _browse_media(self):
        file_filter = (
            "Tous les Médias Spectacle (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv *.jpg *.jpeg *.png *.bmp *.webp *.gif *.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Tous les fichiers (*.*)"
        )
        fpath, _ = QFileDialog.getOpenFileName(self, "Choisir un média pour ce Pad", self.model.base_dir, file_filter)
        if fpath and os.path.isfile(fpath):
            self.ed_media_path.setText(os.path.normpath(fpath))
            if not self.ed_label.text().strip():
                self.ed_label.setText(os.path.splitext(os.path.basename(fpath))[0][:22])

    def _load_pad_values(self):
        p = self.pad
        self.ed_label.setText(p.label)
        target_act = p.action_type if p.action_type != "empty" else "media"
        for i in range(self.cb_action.count()):
            if self.cb_action.itemData(i) == target_act:
                self.cb_action.setCurrentIndex(i)
                break
        self._on_action_type_changed()

        self.ed_media_path.setText(p.file_path)
        if p.layer_name:
            idx_l = self.cb_media_layer.findText(p.layer_name)
            if idx_l >= 0:
                self.cb_media_layer.setCurrentIndex(idx_l)
        self.sp_media_vol.setValue(float(p.volume_db))
        self.chk_media_loop.setChecked(bool(p.loop))

        if p.cue_id:
            for i in range(self.cb_cue_pick.count()):
                if self.cb_cue_pick.itemData(i) == p.cue_id:
                    self.cb_cue_pick.setCurrentIndex(i)
                    break

        if p.macro_id or p.macro_num > 0:
            for i in range(self.cb_macro_pick.count()):
                data = self.cb_macro_pick.itemData(i)
                if isinstance(data, tuple) and ((p.macro_id and data[1] == p.macro_id) or (p.macro_num > 0 and data[0] == p.macro_num)):
                    self.cb_macro_pick.setCurrentIndex(i)
                    break

        self.ed_osc_ip.setText(p.osc_ip or "192.168.1.50")
        self.sp_osc_port.setValue(int(p.osc_port or 53000))
        self.ed_osc_addr.setText(p.osc_address or f"/qstack/cart/{p.index + 1}")

        self.ed_dmx_ip.setText(p.osc_ip or "192.168.1.50")
        self.sp_dmx_univ.setValue(int(p.artnet_universe))
        self.sp_dmx_ch.setValue(max(1, int(p.artnet_channel)))
        self.sp_dmx_val.setValue(int(p.artnet_value))

        self._select_color(self._selected_color)
        if p.shortcut:
            self.key_edit.setKeySequence(QKeySequence(p.shortcut))
        self.sp_midi_note.setValue(int(p.midi_note))

    def _on_clear_pad(self):
        self.result_pad = CartPad(index=self.pad.index, action_type="empty")
        self.accept()

    def _on_accept(self):
        act = str(self.cb_action.currentData() or "media")
        label = self.ed_label.text().strip()
        p = CartPad(
            index=self.pad.index,
            action_type=act,
            color=self._selected_color,
            shortcut=self.key_edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText).strip(),
            midi_note=int(self.sp_midi_note.value()),
        )
        if act == "media":
            fp = self.ed_media_path.text().strip()
            p.file_path = os.path.normpath(fp) if fp else ""
            p.media_type = Cue.detect_media_type(p.file_path) if p.file_path else "Audio"
            p.layer_name = self.cb_media_layer.currentText()
            p.volume_db = float(self.sp_media_vol.value())
            p.loop = self.chk_media_loop.isChecked()
            p.label = label or (os.path.splitext(os.path.basename(p.file_path))[0][:22] if p.file_path else f"Média {p.index + 1}")
        elif act == "cue":
            p.cue_id = str(self.cb_cue_pick.currentData() or "")
            linked = next((c for c in self.model.cues if c.id == p.cue_id), None)
            p.label = label or (linked.name[:22] if linked else f"Cue #{p.index + 1}")
        elif act == "osc":
            p.osc_ip = self.ed_osc_ip.text().strip() or "192.168.1.50"
            p.osc_port = int(self.sp_osc_port.value())
            p.osc_address = self.ed_osc_addr.text().strip() or f"/qstack/cart/{p.index + 1}"
            p.label = label or p.osc_address.split("/")[-1] or "OSC"
        elif act == "artnet":
            p.osc_ip = self.ed_dmx_ip.text().strip() or "192.168.1.50"
            p.artnet_universe = int(self.sp_dmx_univ.value())
            p.artnet_channel = int(self.sp_dmx_ch.value())
            p.artnet_value = int(self.sp_dmx_val.value())
            p.label = label or f"DMX U{p.artnet_universe}·C{p.artnet_channel}"
        elif act == "blackout":
            p.label = label or "Blackout"
        elif act == "undo":
            p.label = label or "Annuler"
        elif act == "history":
            p.label = label or "Historique"
        elif act == "macro":
            data = self.cb_macro_pick.currentData()
            if isinstance(data, tuple):
                p.macro_num = int(data[0] or 0)
                p.macro_id = str(data[1] or "")
            m_obj = self.model.resolve_macro(macro_num=p.macro_num, macro_id=p.macro_id)
            if m_obj is not None:
                p.macro_num = int(m_obj.num)
                p.macro_id = str(m_obj.id)
                p.label = label or m_obj.name[:22]
            else:
                p.label = label or (f"Macro #{p.macro_num}" if p.macro_num > 0 else "Macro")
        self.result_pad = p
        self.accept()


class CartPadTile(QPushButton):
    """Case individuelle du Cartouchier :
    - Mode Édition : '+' discret sur case vide, glisser-déposer direct depuis le Média Bin ou réordonnancement par glisser-déposer, clic/clic droit pour configurer.
    - Mode Show : configuration verrouillée, clic simple = déclenchement parallèle immédiat (2e clic = arrêt), glisser-déposer = déplacer/échanger librement les pads (sauf Show Lock)."""

    sig_edit_requested = pyqtSignal(int)
    sig_trigger_requested = pyqtSignal(int)
    sig_clear_requested = pyqtSignal(int)
    sig_file_dropped = pyqtSignal(int, str)
    sig_macro_dropped = pyqtSignal(int, int, str)       # (pad_index, macro_num, macro_id)
    sig_pad_dropped = pyqtSignal(int, int)              # (src_pad_index, dst_pad_index)
    sig_open_macro_editor_requested = pyqtSignal()

    def __init__(self, pad_index: int, parent=None, model: Optional[ProjectModel] = None):
        super().__init__(parent)
        self.pad_index = int(pad_index)
        self.model = model
        self.pad: CartPad = CartPad(index=self.pad_index)
        self.is_show_mode: bool = False
        self._is_show_locked: bool = False
        self.is_active: bool = False
        self.progress: float = 0.0
        self._drag_hover: bool = False
        self._drag_hover_is_pad: bool = False
        self._is_drag_source: bool = False
        self._press_pos: Optional[QPoint] = None
        self._drag_in_progress: bool = False
        self._suppress_next_click: bool = False

        self.setMinimumSize(78, 52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
        self.clicked.connect(self._on_clicked)

    def set_pad_data(
        self,
        pad: CartPad,
        is_show_mode: bool,
        is_active: bool = False,
        progress: float = 0.0,
        is_show_locked: bool = False,
    ):
        self.pad = pad
        self.is_show_mode = bool(is_show_mode)
        self._is_show_locked = bool(is_show_locked)
        self.is_active = bool(is_active)
        self.progress = max(0.0, min(1.0, float(progress)))
        # Accepter le glisser-déposer de réordonnancement sur toutes les cases (vides et occupées), sauf en Show Lock
        self.setAcceptDrops(not self._is_show_locked)
        self._update_tooltip()
        self.update()

    def set_runtime_state(self, is_active: bool, progress: float):
        self.is_active = bool(is_active)
        self.progress = max(0.0, min(1.0, float(progress)))
        self.update()

    def _update_tooltip(self):
        if self.pad.is_empty():
            if self._is_show_locked:
                self.setToolTip(f"Pad #{self.pad_index + 1} (vide — verrouillé en Show Lock)")
            elif self.is_show_mode:
                self.setToolTip(
                    f"Pad #{self.pad_index + 1} vide\n"
                    f"Glissez un pad occupé ici pour le déplacer à cet emplacement."
                )
            else:
                self.setToolTip(
                    f"Pad #{self.pad_index + 1} vide\n"
                    f"Cliquez pour configurer une action, glissez un média depuis le Média Bin ou déplacez un pad ici."
                )
            return

        sc_str = f"  |  Raccourci : {self.pad.shortcut}" if self.pad.shortcut else ""
        midi_str = f"  |  MIDI : Note {self.pad.midi_note}" if self.pad.midi_note >= 0 else ""
        detail = ""
        if self.pad.action_type == "media":
            offline = " [⚠ OFFLINE]" if (not self.pad.file_path or not os.path.isfile(self.pad.file_path)) else ""
            detail = f"\nMédia ({self.pad.media_type}) : {os.path.basename(self.pad.file_path)}{offline}"
        elif self.pad.action_type == "osc":
            detail = f"\nOSC : {self.pad.osc_address} ({self.pad.osc_ip}:{self.pad.osc_port})"
        elif self.pad.action_type == "artnet":
            detail = f"\nArt-Net : Univ {self.pad.artnet_universe} Ch {self.pad.artnet_channel} = {self.pad.artnet_value}"
        elif self.pad.action_type == "blackout":
            detail = "\nAction : Bascule Noir Vidéo (Toggle)"
        elif self.pad.action_type == "undo":
            detail = "\nAction : Retour en arrière (Annuler — Ctrl+Z)"
        elif self.pad.action_type == "history":
            detail = "\nAction : Ouvrir l'Historique des actions"
        elif self.pad.action_type == "macro":
            m_num = int(getattr(self.pad, "macro_num", 0) or 0)
            detail = f"\nAction : Exécute la Macro #{m_num} en parallèle (sans déplacer GO)"
        elif self.pad.action_type == "cue":
            detail = "\nAction : Lance la Cue liée en parallèle (sans déplacer GO)"

        if self._is_show_locked:
            hint = "\nClic : déclencher / arrêter en parallèle (Show Lock actif)"
        elif self.is_show_mode:
            hint = "\nClic : déclencher / arrêter en parallèle  •  Glisser : déplacer ou échanger de case"
        else:
            hint = "\nClic : configurer  •  Glisser : déplacer / échanger  •  Clic droit : tester, éditer ou vider"
        self.setToolTip(f"Pad #{self.pad_index + 1} : {self.pad.label}{sc_str}{midi_str}{detail}{hint}")

    def _on_clicked(self):
        if self._suppress_next_click or self._drag_in_progress:
            self._suppress_next_click = False
            return
        if self.is_show_mode:
            if not self.pad.is_empty():
                self.sig_trigger_requested.emit(self.pad_index)
        else:
            self.sig_edit_requested.emit(self.pad_index)

    def _build_drag_pixmap(self) -> QPixmap:
        """Capture un aperçu visuel semi-transparent du pad déplacé pour accompagner le curseur."""
        raw = self.grab()
        if raw.isNull():
            return raw
        out = QPixmap(raw.size())
        out.setDevicePixelRatio(raw.devicePixelRatio())
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(0.88)
        painter.drawPixmap(0, 0, raw)
        painter.setOpacity(1.0)
        logical_w = raw.width() / max(1.0, raw.devicePixelRatio())
        logical_h = raw.height() / max(1.0, raw.devicePixelRatio())
        painter.setPen(QPen(QColor("#90CDF4"), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(1.0, 1.0, max(2.0, logical_w - 2.0), max(2.0, logical_h - 2.0)), 9.0, 9.0)
        painter.end()
        return out

    def _start_pad_drag(self):
        if self.pad.is_empty() or self._is_show_locked:
            return
        preview = self._build_drag_pixmap()
        mime = QMimeData()
        mime.setData(CART_PAD_MIME_TYPE, str(self.pad_index).encode("utf-8"))

        drag = QDrag(self)
        drag.setMimeData(mime)
        if not preview.isNull():
            drag.setPixmap(preview)
            if self._press_pos is not None:
                hx = max(4, min(self.width() - 4, self._press_pos.x()))
                hy = max(4, min(self.height() - 4, self._press_pos.y()))
                drag.setHotSpot(QPoint(hx, hy))
            else:
                drag.setHotSpot(QPoint(self.width() // 2, self.height() // 2))

        self._is_drag_source = True
        self.setDown(False)
        self.update()
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            try:
                self._is_drag_source = False
                self._press_pos = None
                self._drag_in_progress = False
                self._suppress_next_click = False
                self.setDown(False)
                self.update()
            except RuntimeError:
                pass

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.pad.is_empty() and not self._is_show_locked:
            self._press_pos = event.position().toPoint()
            self._drag_in_progress = False
            self._suppress_next_click = False
        else:
            self._press_pos = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (
            (event.buttons() & Qt.MouseButton.LeftButton)
            and self._press_pos is not None
            and not self._drag_in_progress
            and not self.pad.is_empty()
            and not self._is_show_locked
        ):
            dist = (event.position().toPoint() - self._press_pos).manhattanLength()
            if dist >= max(4, QApplication.startDragDistance()):
                self._drag_in_progress = True
                self._suppress_next_click = True
                self.setDown(False)
                self._start_pad_drag()
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._suppress_next_click and event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = None
            self._drag_in_progress = False
            self._suppress_next_click = False
            self.setDown(False)
            event.accept()
            return
        self._press_pos = None
        self._drag_in_progress = False
        super().mouseReleaseEvent(event)

    def _on_context_menu(self, pos):
        if self.is_show_mode:
            if not self.pad.is_empty():
                menu = QMenu(self)
                act_trig = menu.addAction("⏹ Arrêter ce pad" if self.is_active else "▶ Déclencher ce pad")
                act_trig.triggered.connect(lambda: self.sig_trigger_requested.emit(self.pad_index))
                menu.exec(self.mapToGlobal(pos))
            return

        menu = QMenu(self)
        if not self.pad.is_empty():
            act_test = menu.addAction("⏹ Arrêter le test" if self.is_active else "▶ Tester ce pad en parallèle")
            act_test.triggered.connect(lambda: self.sig_trigger_requested.emit(self.pad_index))
            act_edit = menu.addAction("✏ Configurer ce pad...")
            act_edit.triggered.connect(lambda: self.sig_edit_requested.emit(self.pad_index))
        else:
            act_cfg = menu.addAction("＋ Assigner une action à ce pad...")
            act_cfg.triggered.connect(lambda: self.sig_edit_requested.emit(self.pad_index))

        # Sous-menu dédié "Affecter une Macro..."
        mac_menu = menu.addMenu("⚡ Affecter une Macro...")
        macros_list = list(self.model.macros) if self.model is not None else []
        if macros_list:
            for m in macros_list:
                act_m = mac_menu.addAction(f"Macro #{m.num} — {m.name} ({len(m.steps)} étape(s))")
                act_m.triggered.connect(
                    lambda _chk=False, mn=int(m.num), mid=str(m.id): self.sig_macro_dropped.emit(self.pad_index, mn, mid)
                )
            mac_menu.addSeparator()
        act_open_ed = mac_menu.addAction("⚡ Ouvrir l'Éditeur de Macros...")
        act_open_ed.triggered.connect(self.sig_open_macro_editor_requested.emit)

        if not self.pad.is_empty():
            menu.addSeparator()
            act_clr = menu.addAction("🗑 Vider ce pad")
            act_clr.triggered.connect(lambda: self.sig_clear_requested.emit(self.pad_index))
        menu.exec(self.mapToGlobal(pos))

    @staticmethod
    def _parse_dragged_pad_index(mime_data: QMimeData) -> int:
        if mime_data is None or not mime_data.hasFormat(CART_PAD_MIME_TYPE):
            return -1
        try:
            raw = bytes(mime_data.data(CART_PAD_MIME_TYPE)).decode("utf-8", errors="ignore").strip()
            val = int(raw)
            return val if val >= 0 else -1
        except Exception:
            return -1

    def dragEnterEvent(self, event):
        if not self._is_show_locked and event.mimeData().hasFormat(CART_PAD_MIME_TYPE):
            src_idx = self._parse_dragged_pad_index(event.mimeData())
            if src_idx >= 0 and src_idx != self.pad_index:
                self._drag_hover = True
                self._drag_hover_is_pad = True
                self.update()
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
                return
            event.ignore()
            return
        if not self.is_show_mode and not self._is_show_locked:
            if event.mimeData().hasFormat(MACRO_MIME_TYPE):
                self._drag_hover = True
                self._drag_hover_is_pad = False
                self.update()
                event.acceptProposedAction()
                return
            if event.mimeData().hasUrls():
                for u in event.mimeData().urls():
                    if u.isLocalFile() and os.path.isfile(u.toLocalFile()):
                        self._drag_hover = True
                        self._drag_hover_is_pad = False
                        self.update()
                        event.acceptProposedAction()
                        return
        event.ignore()

    def dragMoveEvent(self, event):
        if not self._is_show_locked and event.mimeData().hasFormat(CART_PAD_MIME_TYPE):
            src_idx = self._parse_dragged_pad_index(event.mimeData())
            if src_idx >= 0 and src_idx != self.pad_index:
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
                return
            event.ignore()
            return
        if not self.is_show_mode and not self._is_show_locked:
            if event.mimeData().hasFormat(MACRO_MIME_TYPE) or event.mimeData().hasUrls():
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._drag_hover = False
        self._drag_hover_is_pad = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._drag_hover = False
        self._drag_hover_is_pad = False
        self.update()
        if not self._is_show_locked and event.mimeData().hasFormat(CART_PAD_MIME_TYPE):
            src_idx = self._parse_dragged_pad_index(event.mimeData())
            if src_idx >= 0 and src_idx != self.pad_index:
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
                self.sig_pad_dropped.emit(src_idx, self.pad_index)
                return
            event.ignore()
            return
        if not self.is_show_mode and not self._is_show_locked:
            if event.mimeData().hasFormat(MACRO_MIME_TYPE):
                try:
                    raw = bytes(event.mimeData().data(MACRO_MIME_TYPE)).decode("utf-8", errors="ignore").strip()
                    parts = raw.split(":", 1)
                    m_num = int(parts[0]) if parts and parts[0].isdigit() else 0
                    m_id = parts[1] if len(parts) > 1 else ""
                    if m_num > 0 or m_id:
                        self.sig_macro_dropped.emit(self.pad_index, m_num, m_id)
                        event.acceptProposedAction()
                        return
                except Exception:
                    pass
            if event.mimeData().hasUrls():
                for u in event.mimeData().urls():
                    if u.isLocalFile():
                        fp = u.toLocalFile()
                        if os.path.isfile(fp):
                            self.sig_file_dropped.emit(self.pad_index, fp)
                            event.acceptProposedAction()
                            return
        event.ignore()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.2, 1.2, -1.2, -1.2)
        hovered = self.underMouse()

        if self._is_drag_source:
            p.setOpacity(0.45)

        if self.pad.is_empty():
            bg = QColor("#262A35") if (hovered and not self.is_show_mode) else QColor("#1D2028")
            if self._drag_hover:
                bg = QColor("#243E5E")
            border_col = QColor("#90CDF4") if self._drag_hover else QColor(255, 255, 255, 28 if (hovered and not self.is_show_mode) else 15)
            p.setPen(QPen(border_col, 2.2 if self._drag_hover else 1.0, Qt.PenStyle.SolidLine if self._drag_hover else Qt.PenStyle.DashLine))
            p.setBrush(QBrush(bg))
            p.drawRoundedRect(rect, 9.0, 9.0)

            if not self.is_show_mode or self._drag_hover:
                plus_col = "#EBF8FF" if self._drag_hover else ("#90CDF4" if hovered else "#94A3B8")
                cx = rect.center().x()
                cy = rect.center().y()
                # Signe "+" centré en 26 px bold très net et lisible
                draw_line_icon(p, "plus", QRectF(cx - 13.0, cy - 13.0, 26.0, 26.0), color=plus_col, stroke=2.6)
            p.end()
            return

        pal = CART_PASTEL_PALETTE.get(self.pad.color, CART_PASTEL_PALETTE["mint"])
        is_offline = self.pad.action_type == "media" and (not self.pad.file_path or not os.path.isfile(self.pad.file_path))

        bg_col = QColor(pal["bg_active"]) if self.is_active else QColor(pal["bg"])
        if hovered and not self.is_active:
            bg_col = bg_col.lighter(112)
        if self._drag_hover:
            bg_col = QColor("#2A4365")

        if self._drag_hover:
            border_col = QColor("#90CDF4")
            border_w = 2.4
            border_style = Qt.PenStyle.SolidLine
        elif self._is_drag_source:
            border_col = QColor("#90CDF4")
            border_w = 1.4
            border_style = Qt.PenStyle.DashLine
        else:
            border_col = QColor("#FB923C") if is_offline else (
                QColor(pal["border"]) if (self.is_active or hovered) else QColor(255, 255, 255, 22)
            )
            border_w = 1.8 if self.is_active else 1.0
            border_style = Qt.PenStyle.SolidLine
        p.setPen(QPen(border_col, border_w, border_style))
        p.setBrush(QBrush(bg_col))
        p.drawRoundedRect(rect, 9.0, 9.0)

        # Surbrillance dédiée en cas d'échange de pads (repère visuel sur la case cible survolée)
        if self._drag_hover and self._drag_hover_is_pad:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(144, 205, 244, 34)))
            p.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 8.0, 8.0)

        # Pastille de couleur pastel (ou orange si média offline) en haut à gauche
        dot_col = QColor("#FB923C") if is_offline else QColor(pal["dot"])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(dot_col))
        p.drawEllipse(QRectF(rect.left() + 7, rect.top() + 7, 7, 7))

        # Badge distinctif 'MACRO #N' ou raccourci clavier / MIDI en haut à droite
        badge_txt = self.pad.shortcut or (f"M{self.pad.midi_note}" if self.pad.midi_note >= 0 else "")
        if self.pad.action_type == "macro":
            m_num = int(getattr(self.pad, "macro_num", 0) or 0)
            pill_txt = f"MACRO #{m_num}" if m_num > 0 else "MACRO"
            f_mac = QFont(self.font())
            f_mac.setPointSize(7)
            f_mac.setBold(True)
            p.setFont(f_mac)
            fm_mac = QFontMetrics(f_mac)
            pw = min(rect.width() - 22.0, fm_mac.horizontalAdvance(pill_txt) + 10.0)
            pill_rect = QRectF(rect.right() - pw - 5.0, rect.top() + 3.5, pw, 13.5)
            p.setPen(QPen(QColor(pal["border"]), 0.9))
            p.setBrush(QBrush(QColor(20, 16, 30, 175)))
            p.drawRoundedRect(pill_rect, 4.5, 4.5)
            p.setPen(QColor(pal["dot"]))
            p.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, pill_txt)
        elif self.is_active:
            draw_line_icon(p, "play", QRectF(rect.right() - 18.0, rect.top() + 4.5, 12.0, 12.0), color=pal["dot"], stroke=2.0)
        elif badge_txt:
            f_sc = QFont(self.font())
            f_sc.setPointSize(7)
            f_sc.setBold(True)
            p.setFont(f_sc)
            p.setPen(QColor("#94A3B8"))
            p.drawText(
                QRectF(rect.left() + 18, rect.top() + 4, rect.width() - 24, 13),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                badge_txt,
            )

        # Icône vectorielle au trait + libellé court centrés
        icon_name = {
            "cue": "play",
            "macro": "macro",
            "osc": "osc",
            "artnet": "dmx",
            "blackout": "blackout",
            "undo": "undo",
            "history": "reset",
        }.get(self.pad.action_type, "play")
        if self.pad.action_type == "media":
            icon_name = {"Vidéo": "video", "Image": "image", "Audio": "audio"}.get(self.pad.media_type, "audio")
        if is_offline:
            icon_name = "warning"

        fg_hex = "#FDBA74" if is_offline else pal["text"]
        icon_hex = "#FB923C" if is_offline else pal["dot"]

        f_lbl = QFont(self.font())
        f_lbl.setPointSize(8)
        f_lbl.setBold(True)
        p.setFont(f_lbl)
        fm = QFontMetrics(f_lbl)

        icon_sz = 14.0
        gap = 4.0
        avail_w = max(16.0, rect.width() - 14.0 - icon_sz - gap)
        elided = fm.elidedText(self.pad.label, Qt.TextElideMode.ElideRight, int(avail_w))
        txt_w = fm.horizontalAdvance(elided)
        total_w = icon_sz + gap + txt_w
        start_x = rect.left() + max(6.0, (rect.width() - total_w) * 0.5)
        mid_y = rect.top() + 17.0 + (rect.height() - 24.0) * 0.5

        draw_line_icon(p, icon_name, QRectF(start_x, mid_y - icon_sz * 0.5, icon_sz, icon_sz), color=icon_hex, stroke=1.9)
        p.setPen(QColor(fg_hex))
        p.drawText(
            QRectF(start_x + icon_sz + gap, rect.top() + 17.0, avail_w + 4.0, rect.height() - 24.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )

        # Fine barre de progression directement sur la case pendant l'exécution
        if self.is_active:
            bar_margin = 6.0
            bar_h = 3.5
            bar_w = max(4.0, rect.width() - 2 * bar_margin)
            bar_y = rect.bottom() - bar_h - 4.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(0, 0, 0, 95)))
            p.drawRoundedRect(QRectF(rect.left() + bar_margin, bar_y, bar_w, bar_h), 1.7, 1.7)
            fill_w = max(3.0, bar_w * max(0.03, min(1.0, self.progress)))
            p.setBrush(QBrush(QColor(pal["dot"])))
            p.drawRoundedRect(QRectF(rect.left() + bar_margin, bar_y, fill_w, bar_h), 1.7, 1.7)

        p.end()


class CartouchierWidget(QWidget):
    """Module Cartouchier ('Cart') : grille de pads configurables (3x4 par défaut, 4x4, 4x6)
    exécutés en parallèle sans interrompre la conduite principale ni déplacer GO."""

    sig_detach_requested = pyqtSignal()
    sig_send_screen2_requested = pyqtSignal()
    sig_open_macro_editor_requested = pyqtSignal()

    GRID_PRESETS = [(3, 4, "3 × 4 (12 pads)"), (4, 4, "4 × 4 (16 pads)"), (4, 6, "4 × 6 (24 pads)")]

    def __init__(self, model: ProjectModel, engine: MediaEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self._is_show_mode: bool = False
        self._is_show_locked: bool = False
        self._is_detached: bool = False
        self._tiles: Dict[int, CartPadTile] = {}

        self._build_ui()
        self.model.cart_changed.connect(self.rebuild_grid)
        self.model.macros_changed.connect(self.rebuild_grid)
        self.model.project_loaded.connect(self.rebuild_grid)
        self.engine.sig_cart_pad_state_changed.connect(self._on_pad_state_changed)
        self.engine.sig_blackout_changed.connect(self._on_blackout_changed)
        self.rebuild_grid()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # Mini barre d'en-tête compacte
        hdr = QHBoxLayout()
        hdr.setContentsMargins(2, 0, 2, 0)
        hdr.setSpacing(5)

        self.lbl_mode_badge = QLabel("✏ Édition", self)
        self.lbl_mode_badge.setToolTip("Mode actuel du Cartouchier : en Édition, cliquez pour configurer ; en Show, cliquez pour déclencher")
        self.lbl_mode_badge.setStyleSheet("""
            background-color: #2A4365;
            color: #EBF8FF;
            border: 1px solid rgba(144, 205, 244, 0.40);
            border-radius: 6px;
            padding: 1px 7px;
            font-size: 10px;
            font-weight: 600;
        """)
        hdr.addWidget(self.lbl_mode_badge)

        hdr.addStretch()

        # Mini-menu dimensions de grille (3x4, 4x4, 4x6)
        self.btn_grid_size = QPushButton(" 3×4", self)
        self.btn_grid_size.setIcon(get_line_icon("view_grid", "#CBD5E1", 13))
        self.btn_grid_size.setIconSize(QSize(13, 13))
        self.btn_grid_size.setFixedHeight(24)
        self.btn_grid_size.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_grid_size.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_grid_size.setToolTip("Changer la taille de la grille du Cartouchier (3×4, 4×4 ou 4×6)")
        self.btn_grid_size.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 7px;
                padding: 1px 8px;
                font-size: 10px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #363C4D;
                color: #F1F5F9;
                border-color: rgba(144, 205, 244, 0.45);
            }
        """)
        self.btn_grid_size.clicked.connect(self._open_grid_menu)
        hdr.addWidget(self.btn_grid_size)

        # Stop tous les pads actifs du Cart
        self.btn_stop_cart = QPushButton("", self)
        self.btn_stop_cart.setIcon(get_line_icon("stop", "#FEB2B2", 14))
        self.btn_stop_cart.setIconSize(QSize(14, 14))
        self.btn_stop_cart.setFixedSize(26, 24)
        self.btn_stop_cart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_cart.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_stop_cart.setToolTip("Arrêter tous les pads actifs du Cartouchier (sans couper la conduite principale)")
        self.btn_stop_cart.setStyleSheet("""
            QPushButton {
                background-color: #4A2529;
                border: 1px solid rgba(254, 178, 178, 0.40);
                border-radius: 7px;
            }
            QPushButton:hover { background-color: #632B30; border-color: #FEB2B2; }
        """)
        self.btn_stop_cart.clicked.connect(lambda: self.engine.stop_all_cart_pads(fade_duration=0.0))
        hdr.addWidget(self.btn_stop_cart)

        # Bouton détacher / raccrocher en fenêtre flottante (icône Pop-out ↗ / Dock ↙)
        self.btn_detach = QPushButton("", self)
        self.btn_detach.setIcon(get_line_icon("detach", "#CBD5E1", 15, stroke=1.8))
        self.btn_detach.setIconSize(QSize(15, 15))
        self.btn_detach.setFixedSize(26, 24)
        self.btn_detach.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detach.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_detach.setToolTip("Détacher dans une fenêtre flottante")
        self.btn_detach.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 7px;
            }
            QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
        """)
        self.btn_detach.clicked.connect(self.sig_detach_requested.emit)
        hdr.addWidget(self.btn_detach)

        root.addLayout(hdr)

        # Zone grille scrollable (pour 4x6 fluide même dans une colonne compacte)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.grid_host = QWidget(self.scroll)
        self.grid_host.setStyleSheet("background: transparent;")
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 2, 0, 2)
        self.grid_layout.setHorizontalSpacing(6)
        self.grid_layout.setVerticalSpacing(6)
        self.scroll.setWidget(self.grid_host)
        root.addWidget(self.scroll, 1)

    def set_detached_state(self, detached: bool):
        self._is_detached = bool(detached)
        self.btn_detach.setText("")
        self.btn_detach.setIcon(
            get_line_icon("dock" if detached else "detach", "#A7F3D0" if detached else "#CBD5E1", 15, stroke=1.8)
        )
        self.btn_detach.setToolTip(
            "Raccrocher le module"
            if detached
            else "Détacher dans une fenêtre flottante"
        )
        if detached:
            self.btn_detach.setStyleSheet("""
                QPushButton {
                    background-color: #1F3A2F;
                    border: 1px solid rgba(104, 211, 145, 0.50);
                    border-radius: 7px;
                }
                QPushButton:hover { background-color: #284B3C; border-color: #68D391; }
            """)
        else:
            self.btn_detach.setStyleSheet("""
                QPushButton {
                    background-color: #2B2F3A;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 7px;
                }
                QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
            """)

    def set_show_mode(self, is_show: bool):
        self._is_show_mode = bool(is_show)
        self._apply_effective_lock_ui()

    def set_show_lock(self, locked: bool):
        """Verrouille l'édition du Cartouchier en direct tout en laissant le déclenchement des pads 100 % actif."""
        self._is_show_locked = bool(locked)
        self._apply_effective_lock_ui()

    def _apply_effective_lock_ui(self):
        eff_show = bool(self._is_show_mode or self._is_show_locked)
        if self._is_show_locked:
            self.lbl_mode_badge.setText("🔒 Show Lock")
            self.lbl_mode_badge.setStyleSheet("""
                background-color: #632B30;
                color: #FFF5F5;
                border: 1px solid #FEB2B2;
                border-radius: 6px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: 700;
            """)
            self.btn_grid_size.setEnabled(False)
        elif self._is_show_mode:
            self.lbl_mode_badge.setText("🔒 Show")
            self.lbl_mode_badge.setStyleSheet("""
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid rgba(104, 211, 145, 0.55);
                border-radius: 6px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: 700;
            """)
            self.btn_grid_size.setEnabled(False)
        else:
            self.lbl_mode_badge.setText("✏ Édition")
            self.lbl_mode_badge.setStyleSheet("""
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.40);
                border-radius: 6px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: 600;
            """)
            self.btn_grid_size.setEnabled(True)
        for idx, tile in self._tiles.items():
            tile.set_pad_data(
                self.model.get_cart_pad(idx),
                eff_show,
                is_active=self.engine.is_cart_pad_active(idx),
                progress=tile.progress,
                is_show_locked=bool(self._is_show_locked),
            )

    def _open_grid_menu(self):
        if self._is_show_mode or self._is_show_locked:
            return
        menu = QMenu(self)
        for cols, rows, lbl in self.GRID_PRESETS:
            act = menu.addAction(lbl)
            act.setCheckable(True)
            act.setChecked(self.model.cart_cols == cols and self.model.cart_rows == rows)
            act.triggered.connect(lambda checked=False, c=cols, r=rows: self.model.set_cart_grid_size(c, r))
        menu.exec(self.btn_grid_size.mapToGlobal(self.btn_grid_size.rect().bottomLeft()))

    def rebuild_grid(self):
        cols = max(2, int(self.model.cart_cols))
        rows = max(2, int(self.model.cart_rows))
        self.btn_grid_size.setText(f" {cols}×{rows}")

        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._tiles.clear()

        for r in range(rows):
            self.grid_layout.setRowStretch(r, 1)
            for c in range(cols):
                self.grid_layout.setColumnStretch(c, 1)
                idx = r * cols + c
                tile = CartPadTile(idx, self.grid_host, model=self.model)
                tile.sig_edit_requested.connect(self._edit_pad)
                tile.sig_trigger_requested.connect(self.engine.trigger_cart_pad)
                tile.sig_clear_requested.connect(self._clear_pad)
                tile.sig_file_dropped.connect(self._on_file_dropped_on_pad)
                tile.sig_macro_dropped.connect(self._on_macro_assigned_to_pad)
                tile.sig_pad_dropped.connect(self._on_pad_moved_or_swapped)
                tile.sig_open_macro_editor_requested.connect(self.sig_open_macro_editor_requested.emit)
                pad = self.model.get_cart_pad(idx)
                tile.set_pad_data(
                    pad,
                    bool(self._is_show_mode or self._is_show_locked),
                    is_active=self.engine.is_cart_pad_active(idx),
                    progress=1.0 if self.engine.is_cart_pad_active(idx) else 0.0,
                    is_show_locked=bool(self._is_show_locked),
                )
                self.grid_layout.addWidget(tile, r, c)
                self._tiles[idx] = tile

    def _on_pad_moved_or_swapped(self, src_index: int, dst_index: int):
        """Déplace un pad vers une case vide ('+') ou échange deux pads occupés par glisser-déposer
        (différé sur le tick suivant pour laisser QDrag.exec() se terminer proprement avant rebuild_grid)."""
        if self._is_show_locked or src_index == dst_index:
            return
        QTimer.singleShot(0, lambda s=int(src_index), d=int(dst_index): self._commit_pad_move_or_swap(s, d))

    def _commit_pad_move_or_swap(self, src_index: int, dst_index: int):
        if self._is_show_locked or src_index == dst_index:
            return
        self.engine.remap_cart_pad_indices(src_index, dst_index)
        self.model.move_or_swap_cart_pad(src_index, dst_index)

    def _edit_pad(self, pad_index: int):
        if self._is_show_mode or self._is_show_locked:
            return
        pad = self.model.get_cart_pad(pad_index)
        dlg = CartPadEditorDialog(self.model, pad, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_pad is not None:
            self.model.set_cart_pad(pad_index, dlg.result_pad)

    def _clear_pad(self, pad_index: int):
        if self._is_show_mode or self._is_show_locked:
            return
        self.engine.stop_cart_pad(pad_index)
        self.model.clear_cart_pad(pad_index)

    def _on_file_dropped_on_pad(self, pad_index: int, file_path: str):
        if self._is_show_mode or self._is_show_locked or not file_path or not os.path.isfile(file_path):
            return
        mtype = Cue.detect_media_type(file_path)
        color_by_type = {"Audio": "mint", "Vidéo": "sage", "Image": "sky"}
        default_layer = self.model.layers[0].name if self.model.layers else "Layer 1: Cyclo Fond"
        pad = CartPad(
            index=pad_index,
            label=os.path.splitext(os.path.basename(file_path))[0][:22],
            action_type="media",
            file_path=os.path.normpath(file_path),
            media_type=mtype,
            volume_db=float(self.model.settings.default_volume_db),
            layer_name=default_layer,
            color=color_by_type.get(mtype, "mint"),
        )
        self.model.set_cart_pad(pad_index, pad)

    def _on_macro_assigned_to_pad(self, pad_index: int, macro_num: int, macro_id: str):
        if self._is_show_mode or self._is_show_locked:
            return
        m_obj = self.model.resolve_macro(macro_num=macro_num, macro_id=macro_id)
        if m_obj is None:
            return
        color = m_obj.color if m_obj.color in CART_PASTEL_PALETTE else "lavender"
        pad = CartPad(
            index=pad_index,
            label=m_obj.name[:22] or f"Macro #{m_obj.num}",
            action_type="macro",
            macro_id=m_obj.id,
            macro_num=int(m_obj.num),
            color=color,
        )
        self.model.set_cart_pad(pad_index, pad)

    def _on_pad_state_changed(self, pad_index: int, is_active: bool, progress: float):
        tile = self._tiles.get(int(pad_index))
        if tile is not None:
            tile.set_runtime_state(is_active, progress)

    def _on_blackout_changed(self, active: bool):
        for idx, tile in self._tiles.items():
            if tile.pad.action_type == "blackout":
                tile.set_runtime_state(active, 1.0 if active else 0.0)

    def trigger_by_shortcut(self, key_seq_str: str) -> bool:
        """Déclenche le premier pad configuré avec ce raccourci clavier (ex: 'F5', 'Ctrl+1')."""
        if not key_seq_str:
            return False
        norm = QKeySequence(key_seq_str).toString(QKeySequence.SequenceFormat.PortableText).lower()
        if not norm:
            return False
        total = self.model.cart_cols * self.model.cart_rows
        for idx in range(total):
            pad = self.model.get_cart_pad(idx)
            if not pad.is_empty() and pad.shortcut:
                p_norm = QKeySequence(pad.shortcut).toString(QKeySequence.SequenceFormat.PortableText).lower()
                if p_norm == norm:
                    self.engine.trigger_cart_pad(idx)
                    return True
        return False

    def trigger_by_midi_note(self, note_num: int) -> bool:
        """Déclenche tout pad configuré avec cette Note MIDI."""
        if note_num < 0:
            return False
        total = self.model.cart_cols * self.model.cart_rows
        triggered = False
        for idx in range(total):
            pad = self.model.get_cart_pad(idx)
            if not pad.is_empty() and pad.midi_note == note_num:
                self.engine.trigger_cart_pad(idx)
                triggered = True
        return triggered
