# -*- coding: utf-8 -*-
"""
WinStage Studio - Éditeur de Mapping 4 Coins (OpenGL), Moniteur Preview & Live Layer Stack
- MappingEditorWidget / MappingEditorDialog : fidèle à l'Image de référence 2 (liste des Surfaces,
  sélecteur d'écran/vidéoprojecteur, Mire de cadrage ON, Mire de calibration, matrice d'homographie 3x3
  en temps réel, canevas OpenGL avec poignées vertes manipulables à la souris ET champs numériques X/Y
  au pixel près + bouton 'Réinitialiser le mapping').
- PreviewMonitorPanel : moniteur 'Preview : Canvas vidéo en temps réel' en haut à droite de l'interface
  principale avec activation de la mire de calibration (Grid Test) et envoi plein écran sur 2e écran.
- LiveLayerStackPanel : pile verticale permanente des Layers actifs en bas à droite sous le Preview
  (œil de visibilité, cadenas, Surface cible, Blend Mode OpenGL, fader d'opacité en direct et vumètre).
"""

from typing import Callable, Dict, List, Optional
from PyQt6.QtCore import Qt, QSize, QTimer, QEvent, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QPainter, QBrush, QIcon, QPixmap, QPen
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from models import ProjectModel, ProjectionSurface, VideoLayer
from opengl_canvas import OpenGLStageCanvas, compute_surface_homographies, refresh_all_gl_canvases
from line_icons import get_line_icon, get_numbered_output_icon


def _make_surface_layers_icon(colors: List[str]) -> QIcon:
    """Crée une pastille icône représentant la ou les couleurs de Layers routés vers une Surface."""
    cols = [c for c in (colors or []) if c][:3]
    if not cols:
        pix = QPixmap(14, 14)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#475569"), 1.2))
        p.setBrush(QBrush(QColor("#1e293b")))
        p.drawEllipse(2, 2, 10, 10)
        p.end()
        return QIcon(pix)
    w = 14 + max(0, len(cols) - 1) * 7
    pix = QPixmap(w, 14)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, hex_c in enumerate(cols):
        p.setPen(QPen(QColor("#0f172a"), 1.2))
        p.setBrush(QBrush(QColor(hex_c)))
        p.drawEllipse(2 + i * 7, 2, 10, 10)
    p.end()
    return QIcon(pix)


# ==============================================================================
# JAUGE D'ACTIVITÉ / VUMÈTRE TEMPS RÉEL POUR LE LIVE LAYER STACK
# ==============================================================================
class LayerActivityMeter(QWidget):
    """Vumètre / barre d'activité lumineuse verte (style Millumin Image 3) pour chaque Layer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(7)
        self._level: float = 0.0

    def set_level(self, val: float):
        v = max(0.0, min(1.0, float(val)))
        if abs(v - self._level) > 0.005:
            self._level = v
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#111317")))
        painter.drawRoundedRect(0, 0, w, h, 3, 3)

        if self._level > 0.005:
            fill_w = max(4, int(round(w * self._level)))
            color = QColor("#22c55e") if self._level < 0.88 else QColor("#a3e635")
            painter.setBrush(QBrush(color))
            painter.drawRoundedRect(0, 0, fill_w, h, 3, 3)
        painter.end()


# ==============================================================================
# ÉDITEUR DE MAPPING & SURFACES 4 COINS (STYLE IMAGE DE RÉFÉRENCE 2)
# ==============================================================================
class MappingEditorWidget(QWidget):
    """Panneau complet d'édition de Mapping & Surfaces (OpenGL) :
    peut être utilisé dans sa fenêtre dédiée (MappingEditorDialog) ET dans l'onglet Mapping de l'Inspecteur."""

    def __init__(self, model: ProjectModel, engine=None, parent=None, compact: bool = False):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.compact = compact
        self._updating_ui = False
        self._coord_cards = {}
        self._coord_card_titles = {}
        self._coord_card_spins = {}
        self._spin_to_handle = {}
        self._hovered_coord_handle = ""
        self._focused_coord_handle = ""

        self._build_ui()
        self._refresh_surface_list()
        self._load_selected_surface_into_ui()

        self.model.surfaces_changed.connect(self._on_surfaces_changed_external)
        self.model.layers_changed.connect(self._on_layers_changed_external)
        self.model.settings_changed.connect(self._on_settings_changed_external)
        self.model.project_loaded.connect(self._on_project_reloaded)

    def minimumSizeHint(self) -> QSize:
        return QSize(200, 90) if self.compact else super().minimumSizeHint()

    def sizeHint(self) -> QSize:
        return QSize(640, 175) if self.compact else super().sizeHint()

    def _build_ui(self):
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(8, 8, 8, 8)
        root_layout.setSpacing(10)

        # ----------------------------------------------------------------------
        # COLONNE GAUCHE : Liste des Surfaces, Écran, Mires, Matrice 3x3, Reset
        # ----------------------------------------------------------------------
        left_panel = QFrame(self)
        left_panel.setFixedWidth(235 if not self.compact else 210)
        left_panel.setStyleSheet("""
            QFrame {
                background-color: #1e2126;
                border: 1px solid #2e343d;
                border-radius: 5px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        left_vbox = QVBoxLayout(left_panel)
        left_vbox.setContentsMargins(10, 10, 10, 10)
        left_vbox.setSpacing(8)

        lbl_surf_title = QLabel("Surfaces", left_panel)
        lbl_surf_title.setStyleSheet("color: #f3f4f6; font-weight: bold; font-size: 13px;")
        left_vbox.addWidget(lbl_surf_title)

        self.list_surfaces = QListWidget(left_panel)
        self.list_surfaces.setMaximumHeight(115 if not self.compact else 85)
        self.list_surfaces.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.list_surfaces.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_surfaces.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list_surfaces.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.list_surfaces.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_surfaces.setToolTip(
            "Double-clic ou F2 : renommer en ligne (Entrée valide, Échap annule)\n"
            "Suppr : supprimer la Surface sélectionnée (Ctrl+Z annule) • Clic droit : routage & options"
        )
        self.list_surfaces.setStyleSheet("""
            QListWidget {
                background-color: #15171b;
                border: 1px solid #323842;
                border-radius: 4px;
                color: #d1d5db;
                font-size: 12px;
            }
            QListWidget::item {
                padding: 5px 8px;
            }
            QListWidget::item:selected {
                background-color: #374151;
                color: #ffffff;
                font-weight: bold;
                border-left: 3px solid #22c55e;
            }
            QListWidget QLineEdit {
                background-color: #262A35;
                color: #F1F5F9;
                border: 1px solid #90CDF4;
                border-radius: 3px;
                padding: 1px 4px;
                font-size: 12px;
                font-weight: 600;
            }
        """)
        self.list_surfaces.currentRowChanged.connect(self._on_surface_row_selected)
        self.list_surfaces.itemChanged.connect(self._on_surface_item_changed)
        self.list_surfaces.customContextMenuRequested.connect(self._on_surface_context_menu)
        self.list_surfaces.installEventFilter(self)
        self.list_surfaces.viewport().installEventFilter(self)
        left_vbox.addWidget(self.list_surfaces)

        # Bouton "+ Surface" pleine largeur (renommage direct par double-clic/F2, suppression par Suppr/clic droit + Ctrl+Z)
        btn_add_surf = QPushButton("+ Surface", left_panel)
        btn_add_surf.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_surf.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_add_surf.setToolTip("Créer une nouvelle Surface de projection")
        btn_add_surf.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                color: white;
                border-radius: 4px;
                padding: 5px 8px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
            }
        """)
        btn_add_surf.clicked.connect(self._action_add_surface)
        left_vbox.addWidget(btn_add_surf)

        # Indicateur de routage des Layers + avertissement discret si Surface masquée sous un calque supérieur
        self.lbl_surf_layers = QLabel("", left_panel)
        self.lbl_surf_layers.setWordWrap(True)
        self.lbl_surf_layers.setStyleSheet("color: #90CDF4; font-size: 10px; font-weight: 600;")
        left_vbox.addWidget(self.lbl_surf_layers)

        self.lbl_surf_occlusion = QLabel("", left_panel)
        self.lbl_surf_occlusion.setWordWrap(True)
        self.lbl_surf_occlusion.setStyleSheet(
            "color: #FDE68A; background-color: rgba(245, 158, 11, 28); "
            "border: 1px solid rgba(251, 211, 141, 0.45); border-radius: 5px; "
            "padding: 4px 6px; font-size: 10px; font-weight: 600;"
        )
        self.lbl_surf_occlusion.hide()
        left_vbox.addWidget(self.lbl_surf_occlusion)

        # Routage de la Surface vers une Sortie Vidéo (Sortie 1, Sortie 2, ..., ou Toutes les sorties)
        lbl_route = QLabel("Sortie vidéo cible (Routage)", left_panel)
        lbl_route.setStyleSheet("color: #9ca3af; font-size: 10px; font-weight: 600; margin-top: 2px;")
        left_vbox.addWidget(lbl_route)

        self.cb_display = QComboBox(left_panel)
        self.cb_display.setToolTip(
            "Choisir sur quelle sortie vidéo cette Surface est projetée\n"
            "(ex. Sortie 1 → Écran 1, Sortie 2 → Écran 2, ou Toutes les sorties en miroir)"
        )
        self._populate_displays_combo()
        self.cb_display.currentIndexChanged.connect(self._on_display_combo_changed)
        left_vbox.addWidget(self.cb_display)

        # Sélecteur de Résolution & Ratio proportionnel de la Surface (16:9, 16:10, 4:3, 9:16...)
        self.cb_surface_res = QComboBox(left_panel)
        self.cb_surface_res.setToolTip("Résolution et ratio physique de la Surface de projection (le canevas conserve toujours ces proportions)")
        self._surface_res_presets = [
            ("1920×1080 (16:9 Full HD)", 1920, 1080),
            ("3840×2160 (16:9 4K UHD)", 3840, 2160),
            ("1280×720 (16:9 HD)", 1280, 720),
            ("1920×1200 (16:10 WUXGA)", 1920, 1200),
            ("1024×768 (4:3 XGA)", 1024, 768),
            ("1400×1050 (4:3 SXGA+)", 1400, 1050),
            ("1080×1920 (9:16 Vertical)", 1080, 1920),
        ]
        for label, rw, rh in self._surface_res_presets:
            self.cb_surface_res.addItem(label, (rw, rh))
        self.cb_surface_res.currentIndexChanged.connect(self._on_surface_res_changed)
        left_vbox.addWidget(self.cb_surface_res)

        # Interrupteur Mire de réglage complète QStack (par surface + bascule rapide pour toute la sortie)
        mire_row = QHBoxLayout()
        mire_row.setContentsMargins(0, 0, 0, 0)
        mire_row.setSpacing(6)
        self.chk_mire = QCheckBox("Mire QStack", left_panel)
        self.chk_mire.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_mire.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chk_mire.setToolTip(
            "Afficher/masquer la mire complète QStack (grille carrée, logo QStack central, "
            "barres colorimétriques SMPTE/RVB, échelle de luminosité et aperçu Soft-Edge)"
        )
        self.chk_mire.setStyleSheet("""
            QCheckBox { color: #e5e7eb; font-weight: 600; font-size: 11px; spacing: 6px; padding: 2px 0px; }
            QCheckBox::indicator { width: 15px; height: 15px; border-radius: 3px; border: 1px solid #4b5563; background-color: #15171b; }
            QCheckBox::indicator:hover { border-color: #68D391; }
            QCheckBox::indicator:checked { background-color: #22c55e; border-color: #4ade80; }
        """)
        self.chk_mire.toggled.connect(self._on_mire_toggled)
        mire_row.addWidget(self.chk_mire, 1)

        self.btn_mire_output = QPushButton("Sortie", left_panel)
        self.btn_mire_output.setCheckable(True)
        self.btn_mire_output.setFixedHeight(22)
        self.btn_mire_output.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mire_output.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_mire_output.setToolTip(
            "Activer/désactiver la mire complète QStack sur toutes les surfaces routées vers cette sortie vidéo"
        )
        self.btn_mire_output.setStyleSheet("""
            QPushButton {
                background-color: #262b34;
                color: #cbd5e1;
                border: 1px solid #3c4352;
                border-radius: 4px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover { border-color: #4ade80; color: #ffffff; }
            QPushButton:checked { background-color: #14532d; color: #bbf7d0; border-color: #4ade80; }
        """)
        self.btn_mire_output.clicked.connect(self._on_mire_output_toggled)
        mire_row.addWidget(self.btn_mire_output)
        left_vbox.addLayout(mire_row)

        # Paramètres Soft-Edge GPU par surface (largeurs gauche/droite/haut/bas + courbe/gamma)
        se_frame = QFrame(left_panel)
        se_frame.setObjectName("softEdgeCard")
        se_frame.setStyleSheet("""
            QFrame#softEdgeCard {
                background-color: #171a20;
                border: 1px solid #2e343e;
                border-radius: 5px;
            }
            QFrame#softEdgeCard QLabel {
                color: #cbd5e1;
                font-size: 10px;
                font-weight: 600;
                border: none;
                background: transparent;
            }
        """)
        se_vbox = QVBoxLayout(se_frame)
        se_vbox.setContentsMargins(7, 5, 7, 6)
        se_vbox.setSpacing(4)

        se_hdr = QHBoxLayout()
        se_hdr.setContentsMargins(0, 0, 0, 0)
        se_hdr.setSpacing(4)
        lbl_se_title = QLabel("Soft-Edge (GPU)", se_frame)
        lbl_se_title.setStyleSheet("color: #fde68a; font-size: 10px; font-weight: 700; border: none; background: transparent;")
        se_hdr.addWidget(lbl_se_title, 1)

        btn_se_reset = QPushButton("↺", se_frame)
        btn_se_reset.setFixedSize(20, 18)
        btn_se_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_se_reset.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_se_reset.setToolTip("Réinitialiser le Soft-Edge de cette surface (0 %, gamma 2.0)")
        btn_se_reset.setStyleSheet("""
            QPushButton {
                background-color: #262b34;
                color: #cbd5e1;
                border: 1px solid #3c4352;
                border-radius: 3px;
                font-size: 11px;
                padding: 0px;
            }
            QPushButton:hover { background-color: #363c4d; color: #ffffff; border-color: #fde68a; }
        """)
        btn_se_reset.clicked.connect(self._reset_current_surface_soft_edge)
        se_hdr.addWidget(btn_se_reset)
        se_vbox.addLayout(se_hdr)

        se_grid = QGridLayout()
        se_grid.setContentsMargins(0, 0, 0, 0)
        se_grid.setHorizontalSpacing(5)
        se_grid.setVerticalSpacing(4)
        se_grid.setColumnStretch(1, 1)
        se_grid.setColumnStretch(3, 1)

        def _make_se_spin(tip: str) -> QDoubleSpinBox:
            sp = QDoubleSpinBox(se_frame)
            sp.setRange(0.0, 50.0)
            sp.setDecimals(1)
            sp.setSingleStep(1.0)
            sp.setSuffix("%")
            sp.setToolTip(tip)
            sp.valueChanged.connect(self._on_soft_edge_edited)
            return sp

        self.sp_se_left = _make_se_spin("Largeur du fondu Soft-Edge sur le bord Gauche (0 à 50 %)")
        self.sp_se_right = _make_se_spin("Largeur du fondu Soft-Edge sur le bord Droit (0 à 50 %)")
        self.sp_se_top = _make_se_spin("Largeur du fondu Soft-Edge sur le bord Haut (0 à 50 %)")
        self.sp_se_bottom = _make_se_spin("Largeur du fondu Soft-Edge sur le bord Bas (0 à 50 %)")

        se_grid.addWidget(QLabel("G :", se_frame), 0, 0)
        se_grid.addWidget(self.sp_se_left, 0, 1)
        se_grid.addWidget(QLabel("D :", se_frame), 0, 2)
        se_grid.addWidget(self.sp_se_right, 0, 3)
        se_grid.addWidget(QLabel("H :", se_frame), 1, 0)
        se_grid.addWidget(self.sp_se_top, 1, 1)
        se_grid.addWidget(QLabel("B :", se_frame), 1, 2)
        se_grid.addWidget(self.sp_se_bottom, 1, 3)
        se_vbox.addLayout(se_grid)

        se_gamma_row = QHBoxLayout()
        se_gamma_row.setContentsMargins(0, 0, 0, 0)
        se_gamma_row.setSpacing(6)
        se_gamma_row.addWidget(QLabel("Courbe / γ :", se_frame))
        self.sp_se_gamma = QDoubleSpinBox(se_frame)
        self.sp_se_gamma.setRange(0.50, 4.00)
        self.sp_se_gamma.setDecimals(2)
        self.sp_se_gamma.setSingleStep(0.10)
        self.sp_se_gamma.setValue(2.00)
        self.sp_se_gamma.setToolTip(
            "Exposant de courbe / gamma du Soft-Edge GPU (1.0 = linéaire, 2.0 = courbe douce recommandée pour recouvrement)"
        )
        self.sp_se_gamma.valueChanged.connect(self._on_soft_edge_edited)
        se_gamma_row.addWidget(self.sp_se_gamma, 1)
        se_vbox.addLayout(se_gamma_row)
        left_vbox.addWidget(se_frame)

        # Données d'homographie 3x3 (Non-editable homogrid coefficients)
        lbl_homo = QLabel("Données d'homographie\nNon-editable homogrid coefficients", left_panel)
        lbl_homo.setStyleSheet("color: #9ca3af; font-size: 10px; font-weight: 600; margin-top: 2px;")
        left_vbox.addWidget(lbl_homo)

        homo_frame = QFrame(left_panel)
        homo_frame.setStyleSheet("background-color: #14161a; border: 1px solid #2e343e; border-radius: 4px;")
        homo_grid = QGridLayout(homo_frame)
        homo_grid.setContentsMargins(4, 4, 4, 4)
        homo_grid.setSpacing(3)
        self._homo_labels: List[List[QLabel]] = []
        for r in range(3):
            row_lbls = []
            for c in range(3):
                cell = QLabel("0.000000", homo_frame)
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setStyleSheet(
                    "background-color: #1b1e24; color: #d1d5db; font-family: 'Consolas', monospace; "
                    "font-size: 10px; padding: 3px 2px; border: 1px solid #282c34; border-radius: 2px;"
                )
                homo_grid.addWidget(cell, r, c)
                row_lbls.append(cell)
            self._homo_labels.append(row_lbls)
        left_vbox.addWidget(homo_frame)

        left_vbox.addStretch()

        # Bouton Réinitialiser le mapping
        self.btn_reset_mapping = QPushButton("Réinitialiser le mapping", left_panel)
        self.btn_reset_mapping.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_mapping.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_reset_mapping.setStyleSheet("""
            QPushButton {
                background-color: #2d323b;
                color: #f3f4f6;
                border: 1px solid #4b5563;
                border-radius: 4px;
                padding: 6px 10px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #374151;
                border-color: #22c55e;
            }
        """)
        self.btn_reset_mapping.clicked.connect(self._reset_current_surface_mapping)
        left_vbox.addWidget(self.btn_reset_mapping)

        left_scroll = QScrollArea(self)
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.setFixedWidth(226 if self.compact else 238)
        left_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        left_scroll.setWidget(left_panel)
        root_layout.addWidget(left_scroll)

        # ----------------------------------------------------------------------
        # ZONE DROITE : Barre Transformations rapides (Haut) + Canevas OpenGL 4 coins + Coordonnées X/Y (Bas)
        # ----------------------------------------------------------------------
        right_col = QVBoxLayout()
        right_col.setSpacing(6)

        # Barre d'outils de transformations géométriques rapides (Scaling, Rotation, Trapèze, Centrer)
        tf_bar = QFrame(self)
        tf_bar.setStyleSheet("""
            QFrame {
                background-color: #1e2126;
                border: 1px solid #2e343d;
                border-radius: 5px;
            }
            QLabel { border: none; background: transparent; color: #cbd5e1; font-size: 10px; font-weight: 600; }
            QPushButton {
                background-color: #2b2f3a;
                color: #f1f5f9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 5px;
                padding: 2px 7px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #363c4d; border-color: #90cdf4; }
        """)
        tf_vbox = QVBoxLayout(tf_bar)
        tf_vbox.setContentsMargins(8, 5, 8, 5)
        tf_vbox.setSpacing(3)

        tf_row = QHBoxLayout()
        tf_row.setSpacing(5)

        # 1. Mise à l'échelle globale (Zoom / Scaling)
        tf_row.addWidget(QLabel("Échelle :", tf_bar))
        btn_sc_down = QPushButton("−", tf_bar)
        btn_sc_down.setFixedSize(24, 24)
        btn_sc_down.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sc_down.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_sc_down.setToolTip("Réduire la surface de 10 % autour de son centre")
        btn_sc_down.clicked.connect(lambda: self.gl_editor_canvas.apply_scale_factor(0.90))
        tf_row.addWidget(btn_sc_down)

        self.sp_scale_pct = QDoubleSpinBox(tf_bar)
        self.sp_scale_pct.setRange(5.0, 400.0)
        self.sp_scale_pct.setDecimals(1)
        self.sp_scale_pct.setSingleStep(5.0)
        self.sp_scale_pct.setSuffix(" %")
        self.sp_scale_pct.setValue(100.0)
        self.sp_scale_pct.setFixedWidth(74)
        self.sp_scale_pct.setKeyboardTracking(False)
        self.sp_scale_pct.setToolTip("Échelle globale proportionnelle de la surface autour de son barycentre (ou Molette sur le canevas)")
        self.sp_scale_pct.valueChanged.connect(self._on_scale_spin_committed)
        tf_row.addWidget(self.sp_scale_pct)

        btn_sc_up = QPushButton("+", tf_bar)
        btn_sc_up.setFixedSize(24, 24)
        btn_sc_up.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sc_up.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_sc_up.setToolTip("Agrandir la surface de 10 % autour de son centre")
        btn_sc_up.clicked.connect(lambda: self.gl_editor_canvas.apply_scale_factor(1.10))
        tf_row.addWidget(btn_sc_up)

        btn_sc_50 = QPushButton("50%", tf_bar)
        btn_sc_50.setFixedHeight(24)
        btn_sc_50.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sc_50.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_sc_50.setToolTip("Réduire instantanément la surface à 50 % (pratique pour un logo ou encart)")
        btn_sc_50.clicked.connect(lambda: self.gl_editor_canvas.apply_target_scale_percent(50.0))
        tf_row.addWidget(btn_sc_50)

        tf_row.addSpacing(6)

        # 2. Rotation globale (angle en degrés)
        tf_row.addWidget(QLabel("Rotation :", tf_bar))
        btn_rot_ccw = QPushButton("↺", tf_bar)
        btn_rot_ccw.setFixedSize(24, 24)
        btn_rot_ccw.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rot_ccw.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_rot_ccw.setToolTip("Pivoter de -90° autour du centre")
        btn_rot_ccw.clicked.connect(lambda: self.gl_editor_canvas.apply_rotation_delta_deg(-90.0))
        tf_row.addWidget(btn_rot_ccw)

        self.sp_rot_deg = QDoubleSpinBox(tf_bar)
        self.sp_rot_deg.setRange(-180.0, 180.0)
        self.sp_rot_deg.setDecimals(1)
        self.sp_rot_deg.setSingleStep(1.0)
        self.sp_rot_deg.setSuffix("°")
        self.sp_rot_deg.setValue(0.0)
        self.sp_rot_deg.setFixedWidth(72)
        self.sp_rot_deg.setKeyboardTracking(False)
        self.sp_rot_deg.setToolTip("Angle de rotation globale de la surface autour de son barycentre (ou poignée violette en haut)")
        self.sp_rot_deg.valueChanged.connect(self._on_rotation_spin_committed)
        tf_row.addWidget(self.sp_rot_deg)

        btn_rot_cw = QPushButton("↻", tf_bar)
        btn_rot_cw.setFixedSize(24, 24)
        btn_rot_cw.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rot_cw.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_rot_cw.setToolTip("Pivoter de +90° autour du centre")
        btn_rot_cw.clicked.connect(lambda: self.gl_editor_canvas.apply_rotation_delta_deg(90.0))
        tf_row.addWidget(btn_rot_cw)

        tf_row.addSpacing(6)

        # 3. Mode Trapèze symétrique (toggle dédié)
        self.btn_trapezoid_mode = QPushButton("⏢ Trapèze", tf_bar)
        self.btn_trapezoid_mode.setCheckable(True)
        self.btn_trapezoid_mode.setFixedHeight(24)
        self.btn_trapezoid_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_trapezoid_mode.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_trapezoid_mode.setToolTip(
            "Mode Trapèze symétrique : glissez une poignée de milieu de côté pour écarter ou rapprocher "
            "symétriquement les 2 coins adjacents (aussi activable à la volée avec Alt ou Maj)"
        )
        self.btn_trapezoid_mode.setStyleSheet("""
            QPushButton {
                background-color: #2b2f3a;
                color: #fde68a;
                border: 1px solid rgba(251, 211, 141, 0.35);
                border-radius: 5px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #3b3224; border-color: #fbbf24; }
            QPushButton:checked { background-color: #b45309; color: #ffffff; border-color: #fde68a; }
        """)
        self.btn_trapezoid_mode.toggled.connect(self._on_trapezoid_mode_toggled)
        tf_row.addWidget(self.btn_trapezoid_mode)

        # 4. Restaurer le rectangle droit au ratio d'origine (conserve position et échelle actuelles)
        self.btn_restore_ratio = QPushButton("Ratio d'origine", tf_bar)
        self.btn_restore_ratio.setIcon(get_line_icon("aspect_rect", "#BAE6FD", 14, stroke=1.8))
        self.btn_restore_ratio.setIconSize(QSize(14, 14))
        self.btn_restore_ratio.setFixedHeight(24)
        self.btn_restore_ratio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_restore_ratio.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_restore_ratio.setToolTip(
            "Restaurer le rectangle au ratio d'origine sans changer la position ni la taille"
        )
        self.btn_restore_ratio.setStyleSheet("""
            QPushButton {
                background-color: #233142;
                color: #BAE6FD;
                border: 1px solid rgba(144, 205, 244, 0.35);
                border-radius: 5px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #2A4365; color: #F0F9FF; border-color: #90CDF4; }
            QPushButton:pressed { background-color: #1E3A5F; border-color: #BAE6FD; }
        """)
        self.btn_restore_ratio.clicked.connect(lambda: self.gl_editor_canvas.restore_original_aspect_ratio())
        tf_row.addWidget(self.btn_restore_ratio)

        # 5. Centrer la forme sans changer ses dimensions
        btn_center = QPushButton("⌖ Centrer", tf_bar)
        btn_center.setFixedHeight(24)
        btn_center.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_center.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_center.setToolTip("Recentrer la surface au milieu du canevas sans modifier sa taille ni sa perspective")
        btn_center.clicked.connect(lambda: self.gl_editor_canvas.center_surface())
        tf_row.addWidget(btn_center)

        # 6. Aimantation / Guides d'alignement (bords, centre, autres surfaces)
        self.btn_snap_mode = QPushButton("🧲 Snap", tf_bar)
        self.btn_snap_mode.setCheckable(True)
        self.btn_snap_mode.setChecked(True)
        self.btn_snap_mode.setFixedHeight(24)
        self.btn_snap_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_snap_mode.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_snap_mode.setToolTip(
            "Aimantation & guides d'alignement vers les bords, le centre et les autres surfaces "
            "(maintenez Ctrl pendant le glisser pour désactiver temporairement)"
        )
        self.btn_snap_mode.setStyleSheet("""
            QPushButton {
                background-color: #2b2f3a;
                color: #94a3b8;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 5px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:checked {
                background-color: #1e3a5f;
                color: #bae6fd;
                border-color: #38bdf8;
            }
            QPushButton:hover { border-color: #90cdf4; }
        """)
        self.btn_snap_mode.toggled.connect(lambda ch: self.gl_editor_canvas.set_snap_enabled(ch))
        tf_row.addWidget(self.btn_snap_mode)

        tf_row.addStretch()
        tf_vbox.addLayout(tf_row)

        lbl_tf_hint = QLabel(
            "Espace + Glisser / Clic molette : Déplacer  •  Flèches (Maj = 10 px) : Décalage fin  •  "
            "Coins verts : Perspective (Alt = Zoom)  •  Violet : Rotation (Maj = 5°)  •  Molette : Zoom",
            tf_bar,
        )
        lbl_tf_hint.setWordWrap(True)
        lbl_tf_hint.setStyleSheet("color: #94a3b8; font-size: 9px; font-weight: 400; padding-top: 2px;")
        tf_vbox.addWidget(lbl_tf_hint)

        right_col.addWidget(tf_bar)

        self.gl_editor_canvas = OpenGLStageCanvas(
            model=self.model,
            engine=self.engine,
            parent=self,
            is_preview=False,
            editor_mode=True,
        )
        self.gl_editor_canvas.corner_dragged.connect(self._on_canvas_corner_dragged)
        self.gl_editor_canvas.active_handle_changed.connect(self._on_canvas_active_handle_changed)
        right_col.addWidget(self.gl_editor_canvas, 1)

        # Barre inférieure : 5 cartes individuelles délimitées (Centre + 4 coins) & Opacité séparée à droite
        bottom_bar = QFrame(self)
        bottom_bar.setObjectName("mappingBottomBar")
        bottom_bar.setStyleSheet("""
            QFrame#mappingBottomBar {
                background-color: #1e2126;
                border: 1px solid #2e343d;
                border-radius: 6px;
            }
            QLabel { border: none; background: transparent; }
        """)
        b_vbox = QVBoxLayout(bottom_bar)
        b_vbox.setContentsMargins(10, 7, 10, 8)
        b_vbox.setSpacing(7)

        # Ligne d'en-tête : Titre + badge point actif à gauche, Opacité du canevas isolée à droite
        top_coords_row = QHBoxLayout()
        top_coords_row.setSpacing(10)

        lbl_coords = QLabel("Coordonnées des Points (Pixels)", bottom_bar)
        lbl_coords.setStyleSheet("color: #e5e7eb; font-weight: 700; font-size: 11px;")
        top_coords_row.addWidget(lbl_coords)

        self.lbl_active_coord_hint = QLabel("", bottom_bar)
        self.lbl_active_coord_hint.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 600;")
        self.lbl_active_coord_hint.hide()
        top_coords_row.addWidget(self.lbl_active_coord_hint)

        top_coords_row.addStretch()

        opacity_box = QFrame(bottom_bar)
        opacity_box.setObjectName("canvasOpacityBox")
        opacity_box.setStyleSheet("""
            QFrame#canvasOpacityBox {
                background-color: #242933;
                border: 1px solid #323946;
                border-radius: 5px;
            }
            QFrame#canvasOpacityBox QLabel {
                border: none;
                background: transparent;
            }
        """)
        op_hbox = QHBoxLayout(opacity_box)
        op_hbox.setContentsMargins(8, 3, 8, 3)
        op_hbox.setSpacing(8)

        self.lbl_canvas_op = QLabel("Opacité du canevas (100%)", opacity_box)
        self.lbl_canvas_op.setStyleSheet("color: #cbd5e1; font-size: 10px; font-weight: 600;")
        op_hbox.addWidget(self.lbl_canvas_op)

        self.sl_canvas_opacity = QSlider(Qt.Orientation.Horizontal, opacity_box)
        self.sl_canvas_opacity.setRange(0, 100)
        self.sl_canvas_opacity.setValue(100)
        self.sl_canvas_opacity.setFixedWidth(110)
        self.sl_canvas_opacity.valueChanged.connect(self._on_numeric_coords_edited)
        op_hbox.addWidget(self.sl_canvas_opacity)

        top_coords_row.addWidget(opacity_box)
        b_vbox.addLayout(top_coords_row)

        # Ligne des 5 cartes encadrées : Position Globale (Centre) + 4 coins individuels
        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)

        center_tip = (
            "Position du centre (barycentre) de la surface en pixels.\n"
            "Modifier X ou Y translate les 4 coins ensemble sans changer la taille, l'angle ni la perspective."
        )
        self.sp_center_x, self.sp_center_y = self._create_coord_card(
            cards_row,
            handle_key="center",
            title="Position Globale (Centre)",
            range_x=(-3840, 7680),
            range_y=(-2160, 4320),
            slot=self._on_center_coords_edited,
            stretch=12,
            tooltip=center_tip,
        )
        self.sp_tl_x, self.sp_tl_y = self._create_coord_card(
            cards_row,
            handle_key="tl",
            title="Haut-Gauche",
            range_x=(-1920, 5760),
            range_y=(-1080, 3240),
            slot=self._on_numeric_coords_edited,
            stretch=10,
            tooltip="Coordonnées en pixels du sommet Haut-Gauche.",
        )
        self.sp_tr_x, self.sp_tr_y = self._create_coord_card(
            cards_row,
            handle_key="tr",
            title="Haut-Droite",
            range_x=(-1920, 5760),
            range_y=(-1080, 3240),
            slot=self._on_numeric_coords_edited,
            stretch=10,
            tooltip="Coordonnées en pixels du sommet Haut-Droite.",
        )
        self.sp_bl_x, self.sp_bl_y = self._create_coord_card(
            cards_row,
            handle_key="bl",
            title="Bas-Gauche",
            range_x=(-1920, 5760),
            range_y=(-1080, 3240),
            slot=self._on_numeric_coords_edited,
            stretch=10,
            tooltip="Coordonnées en pixels du sommet Bas-Gauche.",
        )
        self.sp_br_x, self.sp_br_y = self._create_coord_card(
            cards_row,
            handle_key="br",
            title="Bas-Droite",
            range_x=(-1920, 5760),
            range_y=(-1080, 3240),
            slot=self._on_numeric_coords_edited,
            stretch=10,
            tooltip="Coordonnées en pixels du sommet Bas-Droite.",
        )

        self._update_coord_card_styles()
        b_vbox.addLayout(cards_row)
        right_col.addWidget(bottom_bar)

        root_layout.addLayout(right_col, 1)

    def _create_coord_card(
        self,
        parent_hbox: QHBoxLayout,
        handle_key: str,
        title: str,
        range_x: tuple,
        range_y: tuple,
        slot,
        stretch: int = 10,
        tooltip: str = "",
    ):
        card = QFrame(self)
        card.setObjectName(f"coordCard_{handle_key}")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if tooltip:
            card.setToolTip(tooltip)

        card_vbox = QVBoxLayout(card)
        card_vbox.setContentsMargins(8, 5, 8, 6)
        card_vbox.setSpacing(4)

        lbl_title = QLabel(title, card)
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        card_vbox.addWidget(lbl_title)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)

        lbl_x = QLabel("X :", card)
        lbl_x.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 700; border: none; background: transparent;")
        spx = QSpinBox(card)
        spx.setRange(range_x[0], range_x[1])
        spx.setMinimumWidth(58)
        spx.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if tooltip:
            spx.setToolTip(tooltip)
        spx.valueChanged.connect(slot)

        lbl_y = QLabel("Y :", card)
        lbl_y.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 700; border: none; background: transparent;")
        spy = QSpinBox(card)
        spy.setRange(range_y[0], range_y[1])
        spy.setMinimumWidth(58)
        spy.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if tooltip:
            spy.setToolTip(tooltip)
        spy.valueChanged.connect(slot)

        grid.addWidget(lbl_x, 0, 0)
        grid.addWidget(spx, 0, 1)
        grid.addWidget(lbl_y, 1, 0)
        grid.addWidget(spy, 1, 1)
        card_vbox.addLayout(grid)

        parent_hbox.addWidget(card, stretch)

        self._coord_cards[handle_key] = card
        self._coord_card_titles[handle_key] = lbl_title
        self._coord_card_spins[handle_key] = (spx, spy)

        for sp in (spx, spy):
            self._spin_to_handle[sp] = handle_key
            sp.installEventFilter(self)
            le = sp.lineEdit()
            if le is not None:
                self._spin_to_handle[le] = handle_key
                le.installEventFilter(self)

        return spx, spy

    def _set_focused_coord_handle(self, handle_key: str):
        key = handle_key if handle_key in self._coord_cards else ""
        if key == self._focused_coord_handle:
            return
        self._focused_coord_handle = key
        if hasattr(self, "gl_editor_canvas") and self.gl_editor_canvas is not None:
            self.gl_editor_canvas.set_focused_handle(key)
        self._update_coord_card_styles()

    def _sync_focused_coord_handle(self):
        fw = QApplication.focusWidget()
        key = ""
        if fw is not None:
            key = self._spin_to_handle.get(fw, "")
            if not key and fw.parent() is not None:
                key = self._spin_to_handle.get(fw.parent(), "")
        self._set_focused_coord_handle(key)

    def _on_canvas_active_handle_changed(self, handle_key: str):
        key = handle_key if handle_key in self._coord_cards else ""
        if key == self._hovered_coord_handle:
            return
        self._hovered_coord_handle = key
        self._update_coord_card_styles()

    def _update_coord_card_styles(self):
        labels_fr = {
            "center": "Position Globale (Centre)",
            "tl": "Haut-Gauche",
            "tr": "Haut-Droite",
            "bl": "Bas-Gauche",
            "br": "Bas-Droite",
        }
        for key, card in self._coord_cards.items():
            is_center = (key == "center")
            is_focused = (key == self._focused_coord_handle)
            is_hovered = (key == self._hovered_coord_handle)

            if is_focused:
                if is_center:
                    bg, border, title_col, sp_bg, sp_border, sp_fg = (
                        "#17293c", "#38bdf8", "#bae6fd", "#0f1e2e", "#38bdf8", "#f0f9ff"
                    )
                else:
                    bg, border, title_col, sp_bg, sp_border, sp_fg = (
                        "#2c261c", "#f59e0b", "#fde68a", "#1c1914", "#f59e0b", "#fffbeb"
                    )
                border_w = "2px"
            elif is_hovered:
                if is_center:
                    bg, border, title_col, sp_bg, sp_border, sp_fg = (
                        "#17293c", "#38bdf8", "#bae6fd", "#102030", "#0ea5e9", "#e0f2fe"
                    )
                else:
                    bg, border, title_col, sp_bg, sp_border, sp_fg = (
                        "#1b2c24", "#4ade80", "#bbf7d0", "#13201a", "#22c55e", "#f0fdf4"
                    )
                border_w = "2px"
            else:
                if is_center:
                    bg, border, title_col, sp_bg, sp_border, sp_fg = (
                        "#1d2531", "#334459", "#93c5fd", "#141a24", "#2f435a", "#e0f2fe"
                    )
                else:
                    bg, border, title_col, sp_bg, sp_border, sp_fg = (
                        "#232730", "#353c48", "#cbd5e1", "#161920", "#343b47", "#e5e7eb"
                    )
                border_w = "2px"

            card.setStyleSheet(
                f"QFrame#coordCard_{key} {{"
                f"  background-color: {bg};"
                f"  border: {border_w} solid {border};"
                f"  border-radius: 6px;"
                f"}}"
            )
            lbl_title = self._coord_card_titles.get(key)
            if lbl_title is not None:
                lbl_title.setStyleSheet(
                    f"color: {title_col}; font-size: 10px; font-weight: 700; "
                    f"border: none; background: transparent;"
                )
            for sp in self._coord_card_spins.get(key, ()):
                sp.setStyleSheet(
                    f"QSpinBox {{"
                    f"  background-color: {sp_bg};"
                    f"  color: {sp_fg};"
                    f"  border: 1px solid {sp_border};"
                    f"  border-radius: 4px;"
                    f"  padding: 1px 4px;"
                    f"  font-size: 11px;"
                    f"  font-weight: 600;"
                    f"}}"
                )

        if hasattr(self, "lbl_active_coord_hint"):
            active_key = self._focused_coord_handle or self._hovered_coord_handle
            if active_key and active_key in labels_fr:
                if self._focused_coord_handle:
                    accent = "#7dd3fc" if active_key == "center" else "#fbbf24"
                    prefix = "Édition"
                else:
                    accent = "#7dd3fc" if active_key == "center" else "#4ade80"
                    prefix = "Point actif"
                self.lbl_active_coord_hint.setText(f"• {prefix} : {labels_fr[active_key]}")
                self.lbl_active_coord_hint.setStyleSheet(
                    f"color: {accent}; font-size: 10px; font-weight: 700; border: none; background: transparent;"
                )
                self.lbl_active_coord_hint.show()
            else:
                self.lbl_active_coord_hint.hide()

    def _format_output_label(self, output_index: int) -> str:
        if output_index < 0:
            return "Toutes les sorties (Miroir)"
        screens = QApplication.screens()
        scr_idx = self.model.settings.get_screen_for_output(output_index, len(screens) if screens else None)
        if 0 <= scr_idx < len(screens):
            s = screens[scr_idx]
            g = s.geometry()
            dpr = max(1.0, float(s.devicePixelRatio()))
            pw = int(round(g.width() * dpr))
            ph = int(round(g.height() * dpr))
            return f"Sortie {output_index + 1} → Écran {scr_idx + 1} ({pw}×{ph})"
        return f"Sortie {output_index + 1} → Écran {scr_idx + 1}"

    def _populate_displays_combo(self):
        self.cb_display.blockSignals(True)
        self.cb_display.clear()
        cfg = self.model.settings
        n_outputs = cfg.get_output_count()
        max_used = max([int(getattr(s, "output_index", 0)) for s in self.model.surfaces] + [0])
        total_slots = max(n_outputs, max_used + 1)
        for oidx in range(total_slots):
            self.cb_display.addItem(self._format_output_label(oidx), oidx)
        self.cb_display.addItem("Toutes les sorties (Miroir)", -1)

        surf = self.gl_editor_canvas.current_editor_surface() if hasattr(self, "gl_editor_canvas") else None
        target_oidx = int(getattr(surf, "output_index", 0)) if surf is not None else 0
        sel_idx = self.cb_display.findData(target_oidx)
        if sel_idx >= 0:
            self.cb_display.setCurrentIndex(sel_idx)
        self.cb_display.blockSignals(False)

    def _on_layers_changed_external(self):
        self._refresh_surface_list()
        self._refresh_surface_occlusion()
        if hasattr(self, "gl_editor_canvas") and self.gl_editor_canvas is not None:
            self.gl_editor_canvas.update()

    def _on_settings_changed_external(self):
        self._populate_displays_combo()
        self._refresh_surface_occlusion()

    def _on_display_combo_changed(self, idx: int):
        if self._updating_ui:
            return
        out_idx = self.cb_display.currentData()
        row = self.list_surfaces.currentRow()
        if out_idx is not None and 0 <= row < len(self.model.surfaces):
            self.model.set_surface_output_index(row, int(out_idx))
            self._refresh_surface_occlusion()
            self.gl_editor_canvas.update()
            refresh_all_gl_canvases()

    def _on_surface_res_changed(self, idx: int):
        if self._updating_ui:
            return
        surf = self.gl_editor_canvas.current_editor_surface()
        data = self.cb_surface_res.currentData()
        if surf is None or not data:
            return
        new_w, new_h = int(data[0]), int(data[1])
        old_w = max(1, int(surf.ref_width))
        old_h = max(1, int(surf.ref_height))
        if (new_w, new_h) != (old_w, old_h):
            sx = new_w / float(old_w)
            sy = new_h / float(old_h)
            surf.tl_x = int(round(surf.tl_x * sx))
            surf.tl_y = int(round(surf.tl_y * sy))
            surf.tr_x = int(round(surf.tr_x * sx))
            surf.tr_y = int(round(surf.tr_y * sy))
            surf.bl_x = int(round(surf.bl_x * sx))
            surf.bl_y = int(round(surf.bl_y * sy))
            surf.br_x = int(round(surf.br_x * sx))
            surf.br_y = int(round(surf.br_y * sy))
            surf.ref_width = new_w
            surf.ref_height = new_h
            self._load_selected_surface_into_ui()
            self.gl_editor_canvas.update()
            self.model.notify_surfaces_changed()

    def _refresh_surface_list(self):
        self._updating_ui = True
        prev_row = self.list_surfaces.currentRow()
        prev_name = self.list_surfaces.item(prev_row).text() if 0 <= prev_row < self.list_surfaces.count() else ""
        self.list_surfaces.clear()
        for surf in self.model.surfaces:
            routed_lyrs = self.model.get_layers_for_surface(surf.name)
            lyr_cols = [self.model.get_layer_color(l.name) for l in routed_lyrs]
            item = QListWidgetItem(_make_surface_layers_icon(lyr_cols), surf.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            out_lbl = self._format_output_label(int(getattr(surf, "output_index", 0)))
            lyr_txt = ", ".join(l.name for l in routed_lyrs) if routed_lyrs else "Aucun Layer routé"
            item.setToolTip(
                f"{surf.name}\nRoutage : {out_lbl} • Résolution : {surf.ref_width}×{surf.ref_height}\n"
                f"Layers : {lyr_txt}"
            )
            self.list_surfaces.addItem(item)

        target_row = -1
        if prev_name:
            for idx, surf in enumerate(self.model.surfaces):
                if surf.name == prev_name:
                    target_row = idx
                    break
        if target_row < 0 and self.list_surfaces.count() > 0:
            target_row = max(0, min(prev_row if prev_row >= 0 else 0, self.list_surfaces.count() - 1))

        if 0 <= target_row < self.list_surfaces.count():
            self.list_surfaces.setCurrentRow(target_row)
            self.gl_editor_canvas.set_selected_surface_index(target_row)
        self._updating_ui = False

    def eventFilter(self, obj, event):
        if obj in self._spin_to_handle:
            ev_type = event.type()
            if ev_type == QEvent.Type.FocusIn:
                self._set_focused_coord_handle(self._spin_to_handle[obj])
            elif ev_type == QEvent.Type.FocusOut:
                QTimer.singleShot(0, self, self._sync_focused_coord_handle)
            return False
        if obj in (self.list_surfaces, self.list_surfaces.viewport()) and event.type() == QEvent.Type.Wheel:
            hbar = self.list_surfaces.horizontalScrollBar()
            vbar = self.list_surfaces.verticalScrollBar()
            if hbar is not None and hbar.maximum() > hbar.minimum():
                angle = event.angleDelta()
                pixel = event.pixelDelta()
                shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                need_v = vbar is not None and vbar.maximum() > vbar.minimum()
                has_horiz = (angle.x() != 0) or (pixel.x() != 0)
                if has_horiz or shift_held or not need_v:
                    if pixel.x() != 0:
                        step = -int(pixel.x())
                    elif pixel.y() != 0:
                        step = -int(pixel.y())
                    else:
                        delta = angle.x() if angle.x() != 0 else angle.y()
                        step = int(round((-delta / 120.0) * 48.0))
                    if step != 0:
                        hbar.setValue(max(hbar.minimum(), min(hbar.maximum(), hbar.value() + step)))
                    event.accept()
                    return True
        if obj is self.list_surfaces:
            if self.list_surfaces.state() == QAbstractItemView.State.EditingState:
                return False
            if event.type() == QEvent.Type.KeyPress:
                key = event.key()
                if key == Qt.Key.Key_F2:
                    self._action_rename_surface()
                    return True
                if key == Qt.Key.Key_Delete:
                    self._action_delete_surface()
                    return True
                if key == Qt.Key.Key_Space:
                    if not event.isAutoRepeat():
                        self.gl_editor_canvas.set_space_pan_active(True)
                    return True
                if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                    step = 10 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1
                    dx = -step if key == Qt.Key.Key_Left else step
                    self.gl_editor_canvas.translate_surface_delta(dx, 0, record_undo=False)
                    return True
            elif event.type() == QEvent.Type.KeyRelease:
                if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
                    self.gl_editor_canvas.set_space_pan_active(False)
                    return True
        return super().eventFilter(obj, event)

    def _on_surface_row_selected(self, row: int):
        if self._updating_ui or row < 0:
            return
        self.gl_editor_canvas.set_selected_surface_index(row)
        self._load_selected_surface_into_ui()

    @staticmethod
    def _set_widget_value_blocked(widget, value):
        widget.blockSignals(True)
        widget.setValue(value)
        widget.blockSignals(False)

    @staticmethod
    def _surface_barycenter_int(surf: ProjectionSurface):
        cx = int(round((surf.tl_x + surf.tr_x + surf.bl_x + surf.br_x) * 0.25))
        cy = int(round((surf.tl_y + surf.tr_y + surf.bl_y + surf.br_y) * 0.25))
        return cx, cy

    def _sync_center_spins_from_surface(self, surf: ProjectionSurface):
        if hasattr(self, "sp_center_x") and hasattr(self, "sp_center_y"):
            cx, cy = self._surface_barycenter_int(surf)
            self._set_widget_value_blocked(self.sp_center_x, cx)
            self._set_widget_value_blocked(self.sp_center_y, cy)

    def _load_selected_surface_into_ui(self):
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        self._updating_ui = True
        try:
            self._populate_displays_combo()
            self.cb_surface_res.blockSignals(True)
            for i in range(self.cb_surface_res.count()):
                d = self.cb_surface_res.itemData(i)
                if d and int(d[0]) == int(surf.ref_width) and int(d[1]) == int(surf.ref_height):
                    self.cb_surface_res.setCurrentIndex(i)
                    break
            self.cb_surface_res.blockSignals(False)

            self._set_widget_value_blocked(self.sp_tl_x, surf.tl_x)
            self._set_widget_value_blocked(self.sp_tl_y, surf.tl_y)
            self._set_widget_value_blocked(self.sp_tr_x, surf.tr_x)
            self._set_widget_value_blocked(self.sp_tr_y, surf.tr_y)
            self._set_widget_value_blocked(self.sp_bl_x, surf.bl_x)
            self._set_widget_value_blocked(self.sp_bl_y, surf.bl_y)
            self._set_widget_value_blocked(self.sp_br_x, surf.br_x)
            self._set_widget_value_blocked(self.sp_br_y, surf.br_y)
            self._sync_center_spins_from_surface(surf)
            self._set_widget_value_blocked(self.sl_canvas_opacity, surf.canvas_opacity)
            self.lbl_canvas_op.setText(f"Opacité du canevas ({surf.canvas_opacity}%)")

            self.chk_mire.blockSignals(True)
            self.chk_mire.setChecked(surf.show_mire)
            self.chk_mire.blockSignals(False)

            if hasattr(self, "btn_mire_output"):
                oidx = int(getattr(surf, "output_index", 0))
                out_surfs = [s for s in self.model.surfaces if int(getattr(s, "output_index", 0)) == oidx]
                all_out_on = bool(out_surfs) and all(bool(s.show_mire) for s in out_surfs)
                self.btn_mire_output.blockSignals(True)
                self.btn_mire_output.setChecked(all_out_on)
                self.btn_mire_output.setText("Toutes" if oidx < 0 else f"Out {oidx + 1}")
                self.btn_mire_output.blockSignals(False)

            if hasattr(self, "sp_se_left"):
                self._set_widget_value_blocked(self.sp_se_left, round(float(getattr(surf, "soft_edge_left", 0.0) or 0.0) * 100.0, 1))
                self._set_widget_value_blocked(self.sp_se_right, round(float(getattr(surf, "soft_edge_right", 0.0) or 0.0) * 100.0, 1))
                self._set_widget_value_blocked(self.sp_se_top, round(float(getattr(surf, "soft_edge_top", 0.0) or 0.0) * 100.0, 1))
                self._set_widget_value_blocked(self.sp_se_bottom, round(float(getattr(surf, "soft_edge_bottom", 0.0) or 0.0) * 100.0, 1))
                self._set_widget_value_blocked(self.sp_se_gamma, round(float(getattr(surf, "soft_edge_gamma", 2.0) or 2.0), 2))

            if hasattr(self, "sp_scale_pct"):
                self._set_widget_value_blocked(self.sp_scale_pct, self.gl_editor_canvas.get_surface_scale_percent(surf))
            if hasattr(self, "sp_rot_deg"):
                self._set_widget_value_blocked(self.sp_rot_deg, self.gl_editor_canvas.get_surface_angle_deg(surf))
            self._update_homography_matrix_labels(surf)
            self._refresh_surface_occlusion()
        finally:
            self._updating_ui = False

    def _on_scale_spin_committed(self):
        if self._updating_ui:
            return
        self.gl_editor_canvas.apply_target_scale_percent(self.sp_scale_pct.value())

    def _on_rotation_spin_committed(self):
        if self._updating_ui:
            return
        self.gl_editor_canvas.apply_target_angle_deg(self.sp_rot_deg.value())

    def _on_trapezoid_mode_toggled(self, checked: bool):
        self.gl_editor_canvas.set_trapezoid_mode(checked)

    def _refresh_surface_occlusion(self):
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None or not hasattr(self, "lbl_surf_layers"):
            return
        n = len(self.model.layers)
        routed_html = []
        for idx, lyr in enumerate(self.model.layers):
            if lyr.surface_name == surf.name:
                pos = "Dessus" if idx == 0 else ("Fond" if idx == n - 1 and n > 1 else f"Plan {idx + 1}")
                lcol = self.model.get_layer_color(lyr.name)
                routed_html.append(
                    f"<span style='color:{lcol}; font-weight:800;'>●</span> "
                    f"<span style='color:#e2e8f0;'>{lyr.name}</span> "
                    f"<span style='color:#94a3b8;'>({pos})</span>"
                )
        out_idx = int(getattr(surf, "output_index", 0))
        out_tag = "Toutes sorties" if out_idx < 0 else f"Sortie {out_idx + 1}"
        self.lbl_surf_layers.setTextFormat(Qt.TextFormat.RichText)
        if routed_html:
            self.lbl_surf_layers.setText(f"<b>[{out_tag}]</b> Layers : " + " &nbsp;".join(routed_html))
        else:
            self.lbl_surf_layers.setText(f"<b>[{out_tag}]</b> Layers : <span style='color:#94a3b8;'>Aucun</span>")
        warn = self.model.get_surface_occlusion_warning(surf.name, engine=self.engine)
        if warn:
            self.lbl_surf_occlusion.setText(f"⚠ {warn}")
            self.lbl_surf_occlusion.show()
        else:
            self.lbl_surf_occlusion.hide()

    def _update_homography_matrix_labels(self, surf: ProjectionSurface):
        _, H_inv_norm, _ = compute_surface_homographies(surf)
        for r in range(3):
            for c in range(3):
                val = H_inv_norm[r, c]
                self._homo_labels[r][c].setText(f"{val:+.6f}" if abs(val) >= 1.0 else f"{val:.6f}")

    def _on_canvas_corner_dragged(self):
        """Appelé en temps réel pendant qu'une poignée verte est déplacée à la souris."""
        self._load_selected_surface_into_ui()

    def _on_numeric_coords_edited(self, *args):
        """Appelé lorsque l'utilisateur modifie les spinboxes X/Y au pixel près ou le slider d'opacité."""
        if self._updating_ui:
            return
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        surf.tl_x = self.sp_tl_x.value()
        surf.tl_y = self.sp_tl_y.value()
        surf.tr_x = self.sp_tr_x.value()
        surf.tr_y = self.sp_tr_y.value()
        surf.bl_x = self.sp_bl_x.value()
        surf.bl_y = self.sp_bl_y.value()
        surf.br_x = self.sp_br_x.value()
        surf.br_y = self.sp_br_y.value()
        surf.canvas_opacity = self.sl_canvas_opacity.value()
        self.lbl_canvas_op.setText(f"Opacité du canevas ({surf.canvas_opacity}%)")
        self._updating_ui = True
        try:
            self._sync_center_spins_from_surface(surf)
            if hasattr(self, "sp_scale_pct"):
                self._set_widget_value_blocked(self.sp_scale_pct, self.gl_editor_canvas.get_surface_scale_percent(surf))
            if hasattr(self, "sp_rot_deg"):
                self._set_widget_value_blocked(self.sp_rot_deg, self.gl_editor_canvas.get_surface_angle_deg(surf))
        finally:
            self._updating_ui = False
        self._update_homography_matrix_labels(surf)
        self.gl_editor_canvas.update()
        self.model.notify_surfaces_changed()

    def _on_center_coords_edited(self, *args):
        """Translate simultanément les 4 coins de la surface du même décalage ΔX / ΔY
        lorsque l'utilisateur ajuste Centre X ou Centre Y, en conservant taille, angle et perspective."""
        if self._updating_ui:
            return
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        cur_cx, cur_cy = self._surface_barycenter_int(surf)
        dx = int(self.sp_center_x.value()) - cur_cx
        dy = int(self.sp_center_y.value()) - cur_cy
        if dx == 0 and dy == 0:
            return
        surf.tl_x += dx
        surf.tl_y += dy
        surf.tr_x += dx
        surf.tr_y += dy
        surf.bl_x += dx
        surf.bl_y += dy
        surf.br_x += dx
        surf.br_y += dy

        self._updating_ui = True
        try:
            self._set_widget_value_blocked(self.sp_tl_x, surf.tl_x)
            self._set_widget_value_blocked(self.sp_tl_y, surf.tl_y)
            self._set_widget_value_blocked(self.sp_tr_x, surf.tr_x)
            self._set_widget_value_blocked(self.sp_tr_y, surf.tr_y)
            self._set_widget_value_blocked(self.sp_bl_x, surf.bl_x)
            self._set_widget_value_blocked(self.sp_bl_y, surf.bl_y)
            self._set_widget_value_blocked(self.sp_br_x, surf.br_x)
            self._set_widget_value_blocked(self.sp_br_y, surf.br_y)
            self._sync_center_spins_from_surface(surf)
        finally:
            self._updating_ui = False

        self._update_homography_matrix_labels(surf)
        self.gl_editor_canvas.update()
        self.model.notify_surfaces_changed()

    def _on_mire_toggled(self, *args):
        if self._updating_ui:
            return
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        new_state = self.chk_mire.isChecked()
        surf.show_mire = new_state
        # Resynchroniser global_test_grid sur les sorties si aucune surface n'a plus la mire active
        if not any(bool(s.show_mire) for s in self.model.surfaces):
            if self.engine is not None:
                for out in self.engine.get_all_stage_outputs():
                    out.gl_canvas.global_test_grid = False
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()
        self.model.notify_surfaces_changed()
        self._load_selected_surface_into_ui()

    def _on_mire_output_toggled(self, checked: bool):
        """Active ou désactive la Mire de calage GPU sur toutes les surfaces de la sortie active."""
        if self._updating_ui:
            return
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        oidx = int(getattr(surf, "output_index", 0))
        state = bool(checked)
        for s in self.model.surfaces:
            if oidx < 0 or int(getattr(s, "output_index", 0)) == oidx:
                s.show_mire = state
        if not any(bool(s.show_mire) for s in self.model.surfaces):
            if self.engine is not None:
                for out in self.engine.get_all_stage_outputs():
                    out.gl_canvas.global_test_grid = False
        self._load_selected_surface_into_ui()
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()
        self.model.notify_surfaces_changed()

    def _on_soft_edge_edited(self, *_args):
        """Met à jour en temps réel les paramètres Soft-Edge GPU (4 bords + courbe/gamma) de la surface sélectionnée."""
        if self._updating_ui:
            return
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        surf.soft_edge_left = round(max(0.0, min(0.5, float(self.sp_se_left.value()) / 100.0)), 4)
        surf.soft_edge_right = round(max(0.0, min(0.5, float(self.sp_se_right.value()) / 100.0)), 4)
        surf.soft_edge_top = round(max(0.0, min(0.5, float(self.sp_se_top.value()) / 100.0)), 4)
        surf.soft_edge_bottom = round(max(0.0, min(0.5, float(self.sp_se_bottom.value()) / 100.0)), 4)
        surf.soft_edge_gamma = round(max(0.5, min(4.0, float(self.sp_se_gamma.value()))), 2)
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()
        self.model.notify_surfaces_changed()

    def _reset_current_surface_soft_edge(self):
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        surf.reset_soft_edge()
        self._load_selected_surface_into_ui()
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()
        self.model.notify_surfaces_changed()
        self.model.log(f"Soft-Edge réinitialisé (0 %, γ=2.00) sur '{surf.name}'")

    def _on_grid_toggles_changed(self, *args):
        self._on_mire_toggled(*args)

    def _reset_current_surface_mapping(self):
        surf = self.gl_editor_canvas.current_editor_surface()
        if surf is None:
            return
        surf.reset_corners()
        surf.reset_soft_edge()
        surf.canvas_opacity = 100
        self._load_selected_surface_into_ui()
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()
        self.model.notify_surfaces_changed()
        self.model.log(f"Mapping 4 coins & Soft-Edge réinitialisés sur '{surf.name}'")

    def _action_add_surface(self):
        self.model.add_surface()
        self._refresh_surface_list()
        last_idx = len(self.model.surfaces) - 1
        if last_idx >= 0:
            self.list_surfaces.setCurrentRow(last_idx)
            self.gl_editor_canvas.set_selected_surface_index(last_idx)
            self._load_selected_surface_into_ui()

    def _action_rename_surface(self):
        item = self.list_surfaces.currentItem()
        if item is not None:
            self.list_surfaces.setFocus()
            self.list_surfaces.editItem(item)

    def _on_surface_item_changed(self, item: QListWidgetItem):
        if self._updating_ui or item is None:
            return
        row = self.list_surfaces.row(item)
        if not (0 <= row < len(self.model.surfaces)):
            return
        new_name = (item.text() or "").strip()
        old_name = self.model.surfaces[row].name
        if not new_name or new_name == old_name:
            self._updating_ui = True
            item.setText(old_name)
            self._updating_ui = False
            return
        self._updating_ui = True
        try:
            self.model.rename_surface(row, new_name)
            item.setText(self.model.surfaces[row].name)
        finally:
            self._updating_ui = False
        self._refresh_surface_occlusion()

    def _on_surface_context_menu(self, pos):
        item = self.list_surfaces.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            self.list_surfaces.setCurrentItem(item)
            act_ren = menu.addAction("Renommer\tF2")
            act_ren.triggered.connect(lambda: self.list_surfaces.editItem(item))

            act_dup = menu.addAction("Dupliquer la Surface\tCtrl+D")
            act_dup.triggered.connect(self._action_duplicate_surface)

            act_reset = menu.addAction("Réinitialiser le mapping (4 coins)")
            act_reset.triggered.connect(self._reset_current_surface_mapping)

            row = self.list_surfaces.row(item)
            if 0 <= row < len(self.model.surfaces):
                cur_oidx = int(getattr(self.model.surfaces[row], "output_index", 0))
                route_menu = menu.addMenu("Router vers Sortie vidéo")
                n_out = max(self.model.settings.get_output_count(), cur_oidx + 1 if cur_oidx >= 0 else 1)
                for oidx in range(n_out):
                    act_r = route_menu.addAction(self._format_output_label(oidx))
                    act_r.setCheckable(True)
                    act_r.setChecked(cur_oidx == oidx)
                    act_r.triggered.connect(lambda _chk=False, r=row, oi=oidx: self.model.set_surface_output_index(r, oi))
                route_menu.addSeparator()
                act_all = route_menu.addAction("Toutes les sorties (Miroir)")
                act_all.setCheckable(True)
                act_all.setChecked(cur_oidx < 0)
                act_all.triggered.connect(lambda _chk=False, r=row: self.model.set_surface_output_index(r, -1))

            menu.addSeparator()
            act_del = menu.addAction("Supprimer la Surface\tSuppr")
            act_del.setEnabled(len(self.model.surfaces) > 1)
            act_del.triggered.connect(self._action_delete_surface)
        else:
            act_add = menu.addAction("+ Ajouter une Surface")
            act_add.triggered.connect(self._action_add_surface)
        menu.exec(self.list_surfaces.viewport().mapToGlobal(pos))

    def _action_duplicate_surface(self):
        row = self.list_surfaces.currentRow()
        if 0 <= row < len(self.model.surfaces):
            dup = self.model.duplicate_surface(row)
            if dup is not None:
                self._refresh_surface_list()
                new_idx = min(len(self.model.surfaces) - 1, row + 1)
                self.list_surfaces.setCurrentRow(new_idx)
                self.gl_editor_canvas.set_selected_surface_index(new_idx)
                self._load_selected_surface_into_ui()
                self.gl_editor_canvas.update()
                refresh_all_gl_canvases()

    def _action_delete_surface(self):
        row = self.list_surfaces.currentRow()
        if row >= 0 and len(self.model.surfaces) > 1:
            self.model.remove_surface(row)
            self._refresh_surface_list()
            self._load_selected_surface_into_ui()
            self.gl_editor_canvas.update()

    def gl_editor_surface_or_none(self) -> Optional[ProjectionSurface]:
        return self.gl_editor_canvas.current_editor_surface()

    def _on_surfaces_changed_external(self):
        if self._updating_ui:
            return
        cur_names = [self.list_surfaces.item(i).text() for i in range(self.list_surfaces.count())]
        mod_names = [s.name for s in self.model.surfaces]
        if cur_names != mod_names:
            self._refresh_surface_list()
        self._load_selected_surface_into_ui()
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()

    def _on_project_reloaded(self):
        self._refresh_surface_list()
        self._load_selected_surface_into_ui()
        self.gl_editor_canvas.update()
        refresh_all_gl_canvases()


    def cleanup_resources(self):
        """Déconnecte les signaux modèle et libère proprement le canevas OpenGL + QTimer à la fermeture."""
        for sig, slot in (
            (self.model.surfaces_changed, self._on_surfaces_changed_external),
            (self.model.layers_changed, self._refresh_surface_occlusion),
            (self.model.settings_changed, self._on_settings_changed_external),
            (self.model.project_loaded, self._on_project_reloaded),
        ):
            try:
                sig.disconnect(slot)
            except Exception:
                pass
        if hasattr(self, "gl_editor_canvas") and self.gl_editor_canvas is not None:
            try:
                self.gl_editor_canvas.cleanup_gl()
            except Exception:
                pass


class MappingEditorDialog(QDialog):
    """Fenêtre dédiée 'Éditeur de Mapping & Surfaces 4 Coins (OpenGL) — QStack'."""

    def __init__(self, model: ProjectModel, engine=None, parent=None):
        super().__init__(parent)
        self.model = model
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle("📐 Éditeur de Mapping & Surfaces 4 Coins (OpenGL) — QStack")
        self.resize(1120, 680)
        self.setMinimumSize(920, 540)
        self.setStyleSheet("background-color: #16181c; color: #e5e7eb;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.editor_widget = MappingEditorWidget(model, engine, self, compact=False)
        layout.addWidget(self.editor_widget)

    def done(self, result: int):
        try:
            self.editor_widget.cleanup_resources()
        except Exception:
            pass
        super().done(result)

    def closeEvent(self, event):
        try:
            self.editor_widget.cleanup_resources()
        except Exception:
            pass
        super().closeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.editor_widget.gl_editor_canvas.setFocus()

    @staticmethod
    def _is_text_or_numeric_focus(widget) -> bool:
        if isinstance(widget, (QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QSlider)):
            return True
        if widget is not None and isinstance(widget.parentWidget(), (QSpinBox, QDoubleSpinBox, QComboBox)):
            return True
        return False

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        fw = QApplication.focusWidget()

        # Filet de sécurité Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z directement quand la fenêtre de mapping a le focus
        if (mods & Qt.KeyboardModifier.ControlModifier) and not (mods & Qt.KeyboardModifier.AltModifier):
            if key == Qt.Key.Key_Z and not event.isAutoRepeat():
                if isinstance(fw, QLineEdit) and fw.isUndoAvailable():
                    super().keyPressEvent(event)
                    return
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    self.model.redo()
                else:
                    self.model.undo()
                event.accept()
                return
            if key == Qt.Key.Key_Y and not event.isAutoRepeat():
                if isinstance(fw, QLineEdit) and fw.isRedoAvailable():
                    super().keyPressEvent(event)
                    return
                self.model.redo()
                event.accept()
                return
            if key == Qt.Key.Key_D and not event.isAutoRepeat():
                if not isinstance(fw, QLineEdit):
                    self.editor_widget._action_duplicate_surface()
                    event.accept()
                    return

        # Mode "Main" (Espace + glisser) accessible tant qu'aucun champ texte/numérique n'est en cours d'édition
        is_list_editing = self.editor_widget.list_surfaces.state() == QAbstractItemView.State.EditingState
        if key == Qt.Key.Key_Space and not is_list_editing and not self._is_text_or_numeric_focus(fw):
            if not event.isAutoRepeat():
                self.editor_widget.gl_editor_canvas.set_space_pan_active(True)
            event.accept()
            return

        # Déplacement fin au clavier (Flèches = 1 px, Maj + Flèches = 10 px) hors édition texte/spinbox
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            if not is_list_editing and not self._is_text_or_numeric_focus(fw):
                if fw is self.editor_widget.list_surfaces and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                    super().keyPressEvent(event)
                    return
                step = 10 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1
                dx = -step if key == Qt.Key.Key_Left else (step if key == Qt.Key.Key_Right else 0)
                dy = -step if key == Qt.Key.Key_Up else (step if key == Qt.Key.Key_Down else 0)
                self.editor_widget.gl_editor_canvas.translate_surface_delta(dx, dy, record_undo=False)
                event.accept()
                return

        # Ne pas fermer le dialogue sur Échap si une édition en ligne dans la liste Surfaces est en cours
        if key == Qt.Key.Key_Escape:
            if is_list_editing:
                event.ignore()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.editor_widget.gl_editor_canvas.set_space_pan_active(False)
            event.accept()
            return
        super().keyReleaseEvent(event)


# ==============================================================================
# CONTENEUR OPENGL DE PREVIEW (DOCKABLE ÉCRAN 2 OU FENÊTRE FLOTTANTE ÉCRAN 1)
# ==============================================================================
class PreviewViewportHost(QFrame):
    """Conteneur OpenGL autonome pour une vue de preview d'une sortie vidéo (Sortie 1, 2, 3...).
    Utilisable indifféremment dans un QDockWidget (Écran 2) ou une fenêtre flottante (Écran 1),
    avec reconstruction propre du contexte OpenGL sans fuite mémoire ni écran figé."""

    def __init__(
        self,
        model: ProjectModel,
        engine=None,
        parent=None,
        test_grid: bool = False,
        output_index: int = 0,
    ):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.output_index: int = max(0, int(output_index))
        self._test_grid: bool = bool(test_grid)
        self.preview_canvas: Optional[OpenGLStageCanvas] = None

        self.setObjectName(f"PreviewViewportHost_{self.output_index}")
        self.setMinimumSize(220, 140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(
            "QFrame { background-color: #12141A; border: none; }"
        )
        self._vbox = QVBoxLayout(self)
        self._vbox.setContentsMargins(4, 4, 4, 4)
        self._vbox.setSpacing(0)

        self._create_canvas()

    def _create_canvas(self):
        canvas = OpenGLStageCanvas(
            model=self.model,
            engine=self.engine,
            parent=self,
            is_preview=True,
            editor_mode=False,
            output_index=self.output_index,
        )
        canvas.global_test_grid = bool(self._test_grid)
        self.preview_canvas = canvas
        self._vbox.addWidget(canvas, 1)

    def set_test_grid(self, enabled: bool):
        self._test_grid = bool(enabled)
        if self.preview_canvas is not None:
            self.preview_canvas.global_test_grid = self._test_grid
            try:
                self.preview_canvas.update()
            except Exception:
                pass

    def rebuild_canvas(self):
        """Remplace proprement le canevas OpenGL par une instance neuve sur le contexte courant."""
        self.cleanup()
        self._create_canvas()
        if self.preview_canvas is not None:
            self.preview_canvas.show()
            QTimer.singleShot(0, self.preview_canvas.update)

    def ensure_gl_healthy(self):
        """Vérifie l'intégrité du contexte OpenGL (ex. après ancrage/détachement/changement d'onglet)
        et force un rafraîchissement ou une reconstruction propre si nécessaire."""
        if not self.isVisible():
            return
        canvas = self.preview_canvas
        if canvas is None:
            self._create_canvas()
            return
        try:
            ctx = canvas.context()
            shader = getattr(canvas, "_shader", None)
            if ctx is not None and not ctx.isValid():
                self.rebuild_canvas()
                return
            if ctx is not None and ctx.isValid() and (shader is None or not shader.isLinked()):
                canvas.makeCurrent()
                try:
                    canvas._init_gl_shader()
                finally:
                    canvas.doneCurrent()
            if hasattr(canvas, "_render_timer") and canvas._render_timer is not None and not canvas._render_timer.isActive():
                canvas._render_timer.start()
            canvas.update()
        except Exception:
            self.rebuild_canvas()

    def cleanup(self):
        """Libère proprement le contexte OpenGL, les textures et les signaux du canevas."""
        canvas = self.preview_canvas
        self.preview_canvas = None
        if canvas is not None:
            try:
                canvas.prepare_for_destroy()
            except Exception:
                try:
                    canvas.cleanup_gl()
                except Exception:
                    pass
            try:
                self._vbox.removeWidget(canvas)
                canvas.setParent(None)
                canvas.deleteLater()
            except Exception:
                pass


# ==============================================================================
# FENÊTRE PREVIEW EXTERNE À LA DEMANDE (RENDU GPU ACTIF UNIQUEMENT QUAND OUVERTE)
# ==============================================================================
class ExternalPreviewWindow(QDialog):
    """Fenêtre flottante de prévisualisation vidéo OpenGL 16:9 instanciée uniquement à la demande,
    dédiée à une sortie vidéo donnée (Sortie 1, Sortie 2, Sortie 3...).
    Peut être ancrée dans l'Espace de travail Écran 2 en 1 clic ou par glisser-déposer."""

    sig_closed = pyqtSignal(int)
    sig_dock_to_screen2 = pyqtSignal(int)
    sig_floating_drag_finished = pyqtSignal(int, object)  # (output_index, QPoint global)

    def __init__(
        self,
        model: ProjectModel,
        engine=None,
        parent=None,
        test_grid: bool = False,
        output_index: int = 0,
    ):
        super().__init__(parent)
        self.model = model
        self.output_index: int = max(0, int(output_index))
        self._suppress_close_signal: bool = False
        self._is_closing: bool = False
        self._was_moved: bool = False
        n_out = model.settings.get_output_count()
        screens = QApplication.screens()
        scr_idx = model.settings.get_screen_for_output(self.output_index, len(screens) if screens else None)
        if n_out > 1 or self.output_index > 0:
            self.setWindowTitle(f"Preview Sortie {self.output_index + 1} — QStack (OpenGL)")
            badge_txt = f"📺 Preview Sortie {self.output_index + 1}  •  Écran {scr_idx + 1}"
        else:
            self.setWindowTitle("Preview Vidéo — QStack (OpenGL 16:9)")
            badge_txt = f"📺 Preview Sortie 1  •  Écran {scr_idx + 1}"
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowMinMaxButtonsHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setStyleSheet("QDialog { background-color: #1B1D23; color: #F1F5F9; }")
        self.resize(640, 404)
        self.installEventFilter(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 6)
        lay.setSpacing(5)

        # Barre compacte supérieure : identification de sortie + ancrage en 1 clic sur Écran 2
        top_bar = QFrame(self)
        top_bar.setFixedHeight(28)
        top_bar.setStyleSheet(
            "QFrame { background-color: #23262F; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 7px; }"
        )
        tb_row = QHBoxLayout(top_bar)
        tb_row.setContentsMargins(8, 2, 5, 2)
        tb_row.setSpacing(6)

        self.lbl_output_badge = QLabel(badge_txt, top_bar)
        self.lbl_output_badge.setStyleSheet(
            "color: #BAE6FD; font-size: 11px; font-weight: 700; background: transparent; border: none;"
        )
        tb_row.addWidget(self.lbl_output_badge, 1)

        self.btn_dock_screen2 = QPushButton("🖥2 Ancrer sur Écran 2", top_bar)
        self.btn_dock_screen2.setFixedHeight(22)
        self.btn_dock_screen2.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dock_screen2.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_dock_screen2.setToolTip(
            "Ancrer (snap / dock) cette vue de preview dans l'Espace de travail Écran 2\n"
            "(Vous pouvez aussi glisser directement cette fenêtre sur l'Écran 2 lorsqu'il est ouvert)"
        )
        self.btn_dock_screen2.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 6px;
                padding: 0px 9px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #33537D;
                color: #FFFFFF;
                border-color: #90CDF4;
            }
        """)
        self.btn_dock_screen2.clicked.connect(lambda: self.sig_dock_to_screen2.emit(self.output_index))
        tb_row.addWidget(self.btn_dock_screen2)
        lay.addWidget(top_bar, 0)

        self.viewport_host = PreviewViewportHost(
            model=model,
            engine=engine,
            parent=self,
            test_grid=bool(test_grid),
            output_index=self.output_index,
        )
        lay.addWidget(self.viewport_host, 1)

    @property
    def preview_canvas(self) -> Optional[OpenGLStageCanvas]:
        if getattr(self, "viewport_host", None) is not None:
            return self.viewport_host.preview_canvas
        return None

    def showEvent(self, event):
        super().showEvent(event)
        self._was_moved = False

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.isVisible():
            self._was_moved = True

    def eventFilter(self, obj, event):
        if (
            obj is self
            and not self._is_closing
            and self._was_moved
            and event.type() in (
                QEvent.Type.NonClientAreaMouseButtonRelease,
                QEvent.Type.MouseButtonRelease,
            )
        ):
            self._was_moved = False
            pos = QCursor.pos()
            QTimer.singleShot(
                0,
                self,
                lambda p=pos: (
                    self.sig_floating_drag_finished.emit(self.output_index, p)
                    if not self._is_closing
                    else None
                ),
            )
        return super().eventFilter(obj, event)

    def close_for_transfer(self):
        """Ferme proprement cette fenêtre flottante lors d'un transfert vers un dock Écran 2
        sans désactiver le bouton de preview ni déclencher sig_closed."""
        self._suppress_close_signal = True
        self._is_closing = True
        self.close()

    def closeEvent(self, event):
        self._is_closing = True
        try:
            if getattr(self, "viewport_host", None) is not None:
                self.viewport_host.cleanup()
        except Exception:
            pass
        if not self._suppress_close_signal:
            self.sig_closed.emit(self.output_index)
        event.accept()
        super().closeEvent(event)


# ==============================================================================
# BARRE COMPACTE "SORTIE VIDÉO" EN HAUT DE LA COLONNE DROITE (MULTI-SORTIES)
# ==============================================================================
class PreviewMonitorPanel(QFrame):
    """Barre d'outils compacte 'Sortie Vidéo' placée en haut à droite de l'interface principale :
    - Adapte dynamiquement ses boutons vectoriels numérotés Preview (1, 2, 3...) et Output (1, 2, 3...)
      au nombre de sorties vidéo configuré dans QStack
    - Sélecteur d'écran / vidéoprojecteur cible par sortie
    - Boutons line icons : Mapping 4 coins, Masques FX et Mire de calibration (Grid Test)."""

    sig_open_mapping_editor = pyqtSignal()
    sig_open_mask_editor = pyqtSignal()
    sig_layout_size_changed = pyqtSignal()
    sig_preview_open_requested = pyqtSignal(int, str)          # (output_index, "secondary" | "main")
    sig_preview_dock_requested = pyqtSignal(int, object)       # (output_index, QPoint global ou None)
    sig_preview_close_docked_requested = pyqtSignal(int)       # (output_index ou -1 pour tous)

    _BTN_PREVIEW_QSS = """
        QPushButton {
            background-color: #2B2F3A;
            border: 1px solid rgba(144, 205, 244, 0.35);
            border-radius: 7px;
        }
        QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
        QPushButton:checked { background-color: #2A4365; border-color: #90CDF4; }
    """

    _BTN_OUTPUT_QSS = """
        QPushButton {
            background-color: #2A4365;
            border: 1px solid rgba(144, 205, 244, 0.50);
            border-radius: 7px;
        }
        QPushButton:hover {
            background-color: #33537D;
            border-color: #90CDF4;
        }
        QPushButton:checked {
            background-color: #22543D;
            border-color: #68D391;
        }
    """

    def __init__(self, model: ProjectModel, engine=None, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self._ext_preview_windows: Dict[int, ExternalPreviewWindow] = {}
        self._docked_preview_hosts: Dict[int, PreviewViewportHost] = {}
        self._is_secondary_workspace_open_cb: Optional[Callable[[], bool]] = None
        self._preview_buttons: Dict[int, QPushButton] = {}
        self._output_buttons: Dict[int, QPushButton] = {}
        self._selected_output_for_combo: int = 0
        self._grid_test_active: bool = False
        self.btn_ext_preview: Optional[QPushButton] = None
        self.btn_output_fs: Optional[QPushButton] = None
        self.setObjectName("InspectorCard")
        self.setMinimumWidth(332)
        self.setMinimumHeight(82)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build_ui()
        self.model.settings_changed.connect(self._on_settings_changed)
        if self.engine is not None and hasattr(self.engine, "sig_output_window_toggled"):
            try:
                self.engine.sig_output_window_toggled.connect(self._on_engine_output_toggled)
            except Exception:
                pass
        app = QApplication.instance()
        if app is not None:
            try:
                app.screenAdded.connect(lambda _s: self._refresh_screens_combo())
                app.screenRemoved.connect(lambda _s: self._refresh_screens_combo())
            except Exception:
                pass

    def set_secondary_workspace_checker(self, cb: Optional[Callable[[], bool]]):
        """Enregistre le prédicat indiquant si la fenêtre d'Espace de travail Écran 2 est actuellement ouverte."""
        self._is_secondary_workspace_open_cb = cb

    def _is_secondary_workspace_open(self) -> bool:
        cb = getattr(self, "_is_secondary_workspace_open_cb", None)
        if callable(cb):
            try:
                return bool(cb())
            except Exception:
                return False
        return False

    def register_docked_preview_host(self, output_index: int, host: Optional[PreviewViewportHost]):
        """Synchronise l'état d'une vue de preview ancrée dans l'Espace de travail Écran 2."""
        oidx = max(0, int(output_index))
        if host is None:
            self._docked_preview_hosts.pop(oidx, None)
        else:
            self._docked_preview_hosts[oidx] = host
        self._sync_preview_button_state(oidx)

    def is_preview_open(self, output_index: int) -> bool:
        oidx = max(0, int(output_index))
        return (oidx in self._ext_preview_windows) or (oidx in self._docked_preview_hosts)

    def is_preview_docked_on_secondary(self, output_index: int) -> bool:
        return max(0, int(output_index)) in self._docked_preview_hosts

    def _iter_all_preview_canvases(self):
        for win in list(self._ext_preview_windows.values()):
            canvas = getattr(win, "preview_canvas", None)
            if canvas is not None:
                yield canvas
        for host in list(self._docked_preview_hosts.values()):
            canvas = getattr(host, "preview_canvas", None)
            if canvas is not None:
                yield canvas

    def _sync_preview_button_state(self, output_index: int):
        oidx = max(0, int(output_index))
        btn = self._preview_buttons.get(oidx)
        if btn is None:
            return
        is_open = self.is_preview_open(oidx)
        on_sec = self.is_preview_docked_on_secondary(oidx)
        screens = QApplication.screens()
        scr_idx = self.model.settings.get_screen_for_output(oidx, len(screens) if screens else None)
        loc_txt = "Ancrée dans Écran 2" if on_sec else ("Fenêtre flottante" if is_open else "Fermée")
        btn.setToolTip(
            f"Preview Sortie {oidx + 1} ({loc_txt}) — Ouvrir/fermer la vue OpenGL\n"
            f"Écran associé : Écran {scr_idx + 1}\n"
            f"Clic droit : choisir Écran 1 (flottant) ou ancrer dans l'Espace Écran 2"
        )
        btn.blockSignals(True)
        btn.setChecked(is_open)
        btn.blockSignals(False)

    @property
    def _ext_preview_window(self) -> Optional[ExternalPreviewWindow]:
        """Alias rétrocompatible vers la fenêtre Preview de la Sortie 1."""
        return self._ext_preview_windows.get(0)

    @property
    def preview_canvas(self) -> Optional[OpenGLStageCanvas]:
        """Retourne le canevas OpenGL de la Preview (flottante ou ancrée sur Écran 2 — Sortie 1 ou 1re ouverte)."""
        host = self._docked_preview_hosts.get(0)
        if host is not None and host.preview_canvas is not None:
            return host.preview_canvas
        win = self._ext_preview_windows.get(0)
        if win is not None and win.preview_canvas is not None:
            return win.preview_canvas
        for canvas in self._iter_all_preview_canvases():
            return canvas
        return None

    def _build_ui(self):
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(10, 7, 10, 8)
        vbox.setSpacing(6)

        # Ligne 1 : Titre "Sortie Vidéo" + emplacements dynamiques mono-sortie + Mapping / Masques / Mire
        header_row = QHBoxLayout()
        header_row.setSpacing(5)
        self.lbl_title = QLabel("Sortie Vidéo", self)
        self.lbl_title.setToolTip("Contrôles de sortie vidéo OpenGL multi-écrans, prévisualisation externe, Mapping 4 coins et Masques FX")
        self.lbl_title.setStyleSheet("color: #F1F5F9; font-weight: 700; font-size: 11px; background: transparent; border: none;")
        header_row.addWidget(self.lbl_title)
        header_row.addStretch()

        # Conteneur inline pour les boutons Preview 1 / Output 1 lorsqu'une seule sortie est active
        self._inline_preview_host = QHBoxLayout()
        self._inline_preview_host.setContentsMargins(0, 0, 0, 0)
        self._inline_preview_host.setSpacing(4)
        header_row.addLayout(self._inline_preview_host)

        self.btn_map = QPushButton("", self)
        self.btn_map.setIcon(get_line_icon("mapping", "#A7F3D0", 16, stroke=1.9))
        self.btn_map.setIconSize(QSize(16, 16))
        self.btn_map.setFixedSize(30, 26)
        self.btn_map.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_map.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_map.setToolTip("Éditeur de Mapping 4 coins (OpenGL) — Ajuster la géométrie et le routage des surfaces")
        self.btn_map.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                border: 1px solid rgba(104, 211, 145, 0.50);
                border-radius: 7px;
            }
            QPushButton:hover { background-color: #2A684B; border-color: #68D391; }
        """)
        self.btn_map.clicked.connect(self.sig_open_mapping_editor.emit)
        header_row.addWidget(self.btn_map)

        self.btn_mask = QPushButton("", self)
        self.btn_mask.setIcon(get_line_icon("mask", "#FBD38D", 16, stroke=1.9))
        self.btn_mask.setIconSize(QSize(16, 16))
        self.btn_mask.setFixedSize(30, 26)
        self.btn_mask.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mask.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_mask.setToolTip("Éditeur de Masques Vectoriels & FX — Découpes, formes et effets localisés")
        self.btn_mask.setStyleSheet("""
            QPushButton {
                background-color: #3B3224;
                border: 1px solid rgba(251, 211, 141, 0.45);
                border-radius: 7px;
            }
            QPushButton:hover { background-color: #5F4322; border-color: #FBD38D; }
        """)
        self.btn_mask.clicked.connect(self.sig_open_mask_editor.emit)
        header_row.addWidget(self.btn_mask)

        self._inline_output_host = QHBoxLayout()
        self._inline_output_host.setContentsMargins(0, 0, 0, 0)
        self._inline_output_host.setSpacing(4)
        header_row.addLayout(self._inline_output_host)

        self.btn_grid_test = QPushButton("", self)
        self.btn_grid_test.setIcon(get_line_icon("grid_test", "#CBD5E1", 16, stroke=1.9))
        self.btn_grid_test.setIconSize(QSize(16, 16))
        self.btn_grid_test.setCheckable(True)
        self.btn_grid_test.setFixedSize(30, 26)
        self.btn_grid_test.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_grid_test.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_grid_test.setToolTip("Mire — Afficher/masquer la mire de cadrage et de calibration en temps réel")
        self.btn_grid_test.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 7px;
            }
            QPushButton:hover {
                background-color: #353B48;
                border-color: rgba(144, 205, 244, 0.45);
            }
            QPushButton:checked {
                background-color: #234E52;
                border-color: #81E6D9;
            }
        """)
        self.btn_grid_test.toggled.connect(self._on_grid_test_toggled)
        header_row.addWidget(self.btn_grid_test)

        vbox.addLayout(header_row)

        # Bandeau dédié multi-sorties (affiché dès que 2+ sorties sont configurées)
        self._multi_bar = QWidget(self)
        self._multi_bar.setStyleSheet("background: transparent; border: none;")
        multi_lay = QHBoxLayout(self._multi_bar)
        multi_lay.setContentsMargins(0, 0, 0, 0)
        multi_lay.setSpacing(4)
        self._multi_prev_layout = QHBoxLayout()
        self._multi_prev_layout.setContentsMargins(0, 0, 0, 0)
        self._multi_prev_layout.setSpacing(4)
        self._multi_out_layout = QHBoxLayout()
        self._multi_out_layout.setContentsMargins(0, 0, 0, 0)
        self._multi_out_layout.setSpacing(4)

        lbl_p = QLabel("Prev", self._multi_bar)
        lbl_p.setStyleSheet("color: #90CDF4; font-size: 9px; font-weight: 700; background: transparent; border: none;")
        multi_lay.addWidget(lbl_p)
        multi_lay.addLayout(self._multi_prev_layout)
        multi_lay.addSpacing(4)
        lbl_o = QLabel("Out", self._multi_bar)
        lbl_o.setStyleSheet("color: #68D391; font-size: 9px; font-weight: 700; background: transparent; border: none;")
        multi_lay.addWidget(lbl_o)
        multi_lay.addLayout(self._multi_out_layout)
        multi_lay.addStretch()
        vbox.addWidget(self._multi_bar)

        # Ligne 2 : Sélecteur rapide Sortie N (si multi-sorties) + Écran / vidéoprojecteur physique cible
        screen_row = QHBoxLayout()
        screen_row.setContentsMargins(0, 0, 0, 0)
        screen_row.setSpacing(5)

        self.cb_output_selector = QComboBox(self)
        self.cb_output_selector.setMinimumHeight(26)
        self.cb_output_selector.setFixedWidth(84)
        self.cb_output_selector.setToolTip("Choisir quelle sortie vidéo associer à un écran physique ci-contre")
        self.cb_output_selector.currentIndexChanged.connect(self._on_output_selector_changed)
        screen_row.addWidget(self.cb_output_selector)

        self.cb_output_screen = QComboBox(self)
        self.cb_output_screen.setMinimumHeight(26)
        self.cb_output_screen.setToolTip("Sélectionner l'écran ou le vidéoprojecteur physique cible pour cette sortie vidéo")
        self.cb_output_screen.currentIndexChanged.connect(self._on_screen_selected)
        screen_row.addWidget(self.cb_output_screen, 1)
        vbox.addLayout(screen_row)

        self._rebuild_output_controls()
        self.model.surfaces_changed.connect(self._sync_mire_button_from_model)

    @staticmethod
    def _clear_layout_widgets(layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_output_controls(self):
        """Reconstruit dynamiquement les boutons vectoriels numérotés Preview (1..N) et Output (1..N)."""
        count = self.model.settings.get_output_count()
        # Fermer les previews excédentaires si le nombre de sorties a diminué
        all_open_keys = set(self._ext_preview_windows.keys()) | set(self._docked_preview_hosts.keys())
        for oidx in list(all_open_keys):
            if oidx >= count:
                self.close_external_preview(oidx)

        self._clear_layout_widgets(self._inline_preview_host)
        self._clear_layout_widgets(self._inline_output_host)
        self._clear_layout_widgets(self._multi_prev_layout)
        self._clear_layout_widgets(self._multi_out_layout)
        self._preview_buttons.clear()
        self._output_buttons.clear()

        is_multi = count > 1
        self._multi_bar.setVisible(is_multi)
        self.cb_output_selector.setVisible(is_multi)
        self.lbl_title.setText(f"Sorties Vidéo ({count})" if is_multi else "Sortie Vidéo")

        prev_target = self._multi_prev_layout if is_multi else self._inline_preview_host
        out_target = self._multi_out_layout if is_multi else self._inline_output_host

        screens = QApplication.screens()
        for i in range(count):
            scr_idx = self.model.settings.get_screen_for_output(i, len(screens) if screens else None)
            btn_p = QPushButton("", self)
            btn_p.setIcon(get_numbered_output_icon("preview", i + 1, "#BAE6FD", 18, stroke=1.8, badge_bg="#1E293B"))
            btn_p.setIconSize(QSize(18, 18))
            btn_p.setCheckable(True)
            btn_p.setChecked(self.is_preview_open(i))
            btn_p.setFixedSize(30 if not is_multi else 28, 26)
            btn_p.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_p.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_p.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn_p.customContextMenuRequested.connect(
                lambda pos, idx=i, b=btn_p: self._open_preview_btn_context_menu(idx, b, pos)
            )
            btn_p.setStyleSheet(self._BTN_PREVIEW_QSS)
            btn_p.clicked.connect(lambda checked=False, idx=i: self.toggle_external_preview(checked, output_index=idx))
            prev_target.addWidget(btn_p)
            self._preview_buttons[i] = btn_p
            self._sync_preview_button_state(i)

            out_win = self.engine.get_stage_output(i) if self.engine is not None else None
            btn_o = QPushButton("", self)
            btn_o.setIcon(get_numbered_output_icon("screen", i + 1, "#EBF8FF", 18, stroke=1.8))
            btn_o.setIconSize(QSize(18, 18))
            btn_o.setCheckable(True)
            btn_o.setChecked(bool(out_win is not None and out_win.isVisible()))
            btn_o.setFixedSize(30 if not is_multi else 28, 26)
            btn_o.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_o.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_o.setToolTip(
                f"Sortie Vidéo {i + 1} (Mode Toggle) — Activer/masquer la sortie OpenGL sur Écran {scr_idx + 1}"
            )
            btn_o.setStyleSheet(self._BTN_OUTPUT_QSS)
            btn_o.clicked.connect(lambda checked=False, idx=i: self._toggle_output_window(checked, output_index=idx))
            out_target.addWidget(btn_o)
            self._output_buttons[i] = btn_o

        self.btn_ext_preview = self._preview_buttons.get(0)
        self.btn_output_fs = self._output_buttons.get(0)

        self.cb_output_selector.blockSignals(True)
        self.cb_output_selector.clear()
        for i in range(count):
            self.cb_output_selector.addItem(f"Sortie {i + 1}", i)
        if self._selected_output_for_combo >= count:
            self._selected_output_for_combo = 0
        self.cb_output_selector.setCurrentIndex(self._selected_output_for_combo)
        self.cb_output_selector.blockSignals(False)

        self._refresh_screens_combo()
        min_h = 114 if is_multi else 82
        self.setMinimumHeight(min_h)
        self.updateGeometry()
        self.sig_layout_size_changed.emit()

    def _on_settings_changed(self):
        count = self.model.settings.get_output_count()
        if count != len(self._output_buttons):
            self._rebuild_output_controls()
        else:
            self._refresh_screens_combo()
            self._sync_output_button_states()

    def _on_engine_output_toggled(self, output_index: int, is_visible: bool):
        btn = self._output_buttons.get(int(output_index))
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(bool(is_visible))
            btn.blockSignals(False)

    def _sync_output_button_states(self):
        if self.engine is None:
            return
        screens = QApplication.screens()
        for oidx, btn in self._output_buttons.items():
            out_win = self.engine.get_stage_output(oidx)
            scr_idx = self.model.settings.get_screen_for_output(oidx, len(screens) if screens else None)
            btn.setToolTip(f"Sortie Vidéo {oidx + 1} (Mode Toggle) — Activer/masquer la sortie OpenGL sur Écran {scr_idx + 1}")
            btn.blockSignals(True)
            btn.setChecked(bool(out_win is not None and out_win.isVisible()))
            btn.blockSignals(False)

    def _on_output_selector_changed(self, idx: int):
        data = self.cb_output_selector.currentData()
        if data is not None:
            self._selected_output_for_combo = max(0, int(data))
            self._refresh_screens_combo()

    def _sync_mire_button_from_model(self):
        any_mire = any(bool(s.show_mire) for s in self.model.surfaces)
        self._grid_test_active = any_mire
        if hasattr(self, "btn_grid_test") and self.btn_grid_test is not None:
            self.btn_grid_test.blockSignals(True)
            self.btn_grid_test.setChecked(any_mire)
            self.btn_grid_test.blockSignals(False)
        if not any_mire:
            if self.engine is not None:
                for out in self.engine.get_all_stage_outputs():
                    out.gl_canvas.global_test_grid = False
            for canvas in self._iter_all_preview_canvases():
                canvas.global_test_grid = False

    def _refresh_screens_combo(self):
        self.cb_output_screen.blockSignals(True)
        self.cb_output_screen.clear()
        screens = QApplication.screens()
        for idx, s in enumerate(screens):
            g = s.geometry()
            dpr = max(1.0, float(s.devicePixelRatio()))
            pw = int(round(g.width() * dpr))
            ph = int(round(g.height() * dpr))
            self.cb_output_screen.addItem(f"Écran {idx + 1} ({pw}×{ph})", idx)
        if len(screens) == 1:
            self.cb_output_screen.addItem("Écran 2 : Projecteur (Simulé)", 0)
        sel = self.model.settings.get_screen_for_output(self._selected_output_for_combo, len(screens) if screens else None)
        cb_idx = self.cb_output_screen.findData(sel)
        if cb_idx >= 0:
            self.cb_output_screen.setCurrentIndex(cb_idx)
        self.cb_output_screen.blockSignals(False)

    def _on_screen_selected(self, idx: int):
        data = self.cb_output_screen.currentData()
        if data is not None:
            oidx = self._selected_output_for_combo
            self.model.settings.set_screen_for_output(oidx, int(data))
            self.model.save_settings()
            if self.engine is not None:
                out = self.engine.get_stage_output(oidx)
                if out is not None and out.isVisible():
                    out.apply_window_settings()
            self.refresh_preview()
            refresh_all_gl_canvases()

    def _open_preview_btn_context_menu(self, output_index: int, btn: QPushButton, pos):
        """Menu contextuel clic droit sur un bouton Preview numéroté : choisir Écran 1 (flottant) ou ancrer sur Écran 2."""
        oidx = max(0, int(output_index))
        menu = QMenu(btn)
        on_sec = self.is_preview_docked_on_secondary(oidx)
        is_float = oidx in self._ext_preview_windows

        act_sec = menu.addAction(
            f"✓ Preview Sortie {oidx + 1} (déjà ancrée sur Écran 2)"
            if on_sec
            else f"🖥2 Ouvrir / Ancrer Preview Sortie {oidx + 1} sur Écran 2"
        )
        act_sec.triggered.connect(lambda _chk=False, idx=oidx: self.sig_preview_open_requested.emit(idx, "secondary"))

        act_main = menu.addAction(
            f"✓ Preview Sortie {oidx + 1} (flottante sur Écran 1)"
            if is_float
            else f"🪟 Ouvrir Preview Sortie {oidx + 1} en fenêtre flottante (Écran 1)"
        )
        act_main.triggered.connect(lambda _chk=False, idx=oidx: self.sig_preview_open_requested.emit(idx, "main"))

        if on_sec or is_float:
            menu.addSeparator()
            act_close = menu.addAction(f"✕ Fermer Preview Sortie {oidx + 1}")
            act_close.triggered.connect(lambda _chk=False, idx=oidx: self.close_external_preview(idx))

        menu.exec(btn.mapToGlobal(pos))

    def open_floating_preview(self, output_index: int = 0, force_screen1: bool = False):
        """Ouvre (ou met au premier plan) la fenêtre flottante ExternalPreviewWindow sur l'Écran 1."""
        oidx = max(0, int(output_index))
        existing = self._ext_preview_windows.get(oidx)
        if existing is None:
            win = ExternalPreviewWindow(
                model=self.model,
                engine=self.engine,
                parent=self.window(),
                test_grid=self._grid_test_active,
                output_index=oidx,
            )
            win.sig_closed.connect(self._on_ext_preview_closed)
            win.sig_dock_to_screen2.connect(lambda idx: self.sig_preview_dock_requested.emit(idx, None))
            win.sig_floating_drag_finished.connect(
                lambda idx, gpos: self.sig_preview_dock_requested.emit(idx, gpos)
            )
            self._ext_preview_windows[oidx] = win
            if force_screen1:
                screens = QApplication.screens()
                if screens:
                    ag = screens[0].availableGeometry()
                    w_px = min(680, max(360, ag.width() // 2))
                    h_px = min(420, max(240, ag.height() // 2))
                    px = ag.x() + max(24, (ag.width() - w_px) // 2 + oidx * 34)
                    py = ag.y() + max(24, (ag.height() - h_px) // 2 + oidx * 28)
                    win.setGeometry(px, py, w_px, h_px)
            elif oidx > 0:
                pos = win.pos()
                win.move(pos.x() + oidx * 34, pos.y() + oidx * 28)
            win.show()
            win.raise_()
        else:
            existing.show()
            existing.raise_()
            existing.activateWindow()
        self._sync_preview_button_state(oidx)

    def close_floating_preview_for_transfer(self, output_index: int) -> bool:
        """Ferme silencieusement la fenêtre flottante lors d'un transfert vers un dock Écran 2.
        Retourne True si une fenêtre flottante était ouverte."""
        oidx = max(0, int(output_index))
        win = self._ext_preview_windows.pop(oidx, None)
        if win is None:
            return False
        try:
            win.sig_closed.disconnect(self._on_ext_preview_closed)
        except Exception:
            pass
        try:
            win.close_for_transfer()
            win.deleteLater()
        except Exception:
            pass
        return True

    def toggle_external_preview(self, checked: Optional[bool] = None, output_index: int = 0):
        """Ouvre ou ferme la Preview vidéo pour la sortie `output_index`.
        Si l'Espace de travail Écran 2 est déjà ouvert, ancre directement la preview dedans."""
        oidx = max(0, int(output_index))
        is_open = self.is_preview_open(oidx)
        if checked is None:
            checked = not is_open
        if checked:
            if self._is_secondary_workspace_open():
                self.sig_preview_open_requested.emit(oidx, "secondary")
            else:
                self.open_floating_preview(oidx)
        else:
            self.close_external_preview(oidx)

    def close_external_preview(self, output_index: Optional[int] = None):
        """Ferme une Preview spécifique (flottante ou ancrée sur Écran 2) ou toutes si output_index is None."""
        all_keys = (
            sorted(set(self._ext_preview_windows.keys()) | set(self._docked_preview_hosts.keys()))
            if output_index is None
            else [max(0, int(output_index))]
        )
        for oidx in all_keys:
            win = self._ext_preview_windows.pop(oidx, None)
            if win is not None:
                try:
                    win.sig_closed.disconnect(self._on_ext_preview_closed)
                except Exception:
                    pass
                try:
                    win.close()
                    win.deleteLater()
                except Exception:
                    pass
            if oidx in self._docked_preview_hosts:
                self.sig_preview_close_docked_requested.emit(oidx)
            self._sync_preview_button_state(oidx)

    def _on_ext_preview_closed(self, output_index: int = 0):
        oidx = max(0, int(output_index))
        self._ext_preview_windows.pop(oidx, None)
        self._sync_preview_button_state(oidx)

    def refresh_preview(self):
        """Rafraîchit toutes les vues Preview actuellement ouvertes (flottantes Écran 1 & ancrées Écran 2)."""
        for canvas in self._iter_all_preview_canvases():
            try:
                canvas.update()
            except Exception:
                pass

    def _toggle_output_window(self, checked: Optional[bool] = None, output_index: int = 0):
        if self.engine is None:
            return
        oidx = max(0, int(output_index))
        out = self.engine.ensure_stage_output(oidx)
        if checked is None:
            checked = not out.isVisible()
        if checked:
            out.apply_window_settings()
            out.present_window()
        else:
            out.hide()
        btn = self._output_buttons.get(oidx)
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(bool(checked))
            btn.blockSignals(False)

    def _on_grid_test_toggled(self, checked: bool):
        self._grid_test_active = bool(checked)
        for s in self.model.surfaces:
            s.show_mire = checked
        if self.engine is not None:
            for out in self.engine.get_all_stage_outputs():
                out.gl_canvas.global_test_grid = checked
                out.gl_canvas.update()
        for canvas in self._iter_all_preview_canvases():
            canvas.global_test_grid = checked
            try:
                canvas.update()
            except Exception:
                pass
        for host in self._docked_preview_hosts.values():
            host._test_grid = checked
        self.model.notify_surfaces_changed()


# ==============================================================================
# PANNEAU "LIVE LAYER STACK" EN BAS À DROITE SOUS LE PREVIEW
# ==============================================================================
class LayerRowCard(QFrame):
    """Carte individuelle d'un Layer dans le panneau 'Live Layer Stack' :
    - Bouton Visibilité (œil 👁) et Cadenas (🔒)
    - Renommage direct en ligne par double-clic ou F2 (Entrée valide, Échap annule)
    - Suppression par Suppr ou clic droit (annulable via Ctrl+Z)
    - Ordre d'empilement (↑/↓), Surface cible, Blend Mode OpenGL, fader d'opacité et vumètre."""

    sig_card_selected = pyqtSignal(str)  # layer.id

    def __init__(self, layer: VideoLayer, model: ProjectModel, parent=None, engine=None):
        super().__init__(parent)
        self.layer = layer
        self.model = model
        self.engine = engine
        self._updating = False
        self._is_selected = False
        self._inline_editing = False
        self._show_lock_active = False

        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)

        self._build_ui()
        self.refresh_from_layer()

    def set_show_lock(self, locked: bool):
        """En mode Show Lock, conserve les faders d'opacité et l'œil de visibilité opérationnels
        tout en bloquant les modifications structurelles (renommage, suppression, ordre, routage)."""
        self._show_lock_active = bool(locked)
        if self._show_lock_active and self._inline_editing:
            self._cancel_inline_rename()
        self.refresh_from_layer()

    def set_selected(self, selected: bool):
        self._is_selected = selected
        lcol = self.model.get_layer_color(self.layer.name)
        if selected:
            self.setStyleSheet(f"""
                QFrame {{
                    background-color: #263447;
                    border: 1px solid rgba(144, 205, 244, 0.55);
                    border-left: 4px solid {lcol};
                    border-radius: 10px;
                }}
                QLabel {{ border: none; background: transparent; }}
            """)
        else:
            self.setStyleSheet(f"""
                QFrame {{
                    background-color: #2B2F3A;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-left: 4px solid {lcol};
                    border-radius: 10px;
                }}
                QLabel {{ border: none; background: transparent; }}
            """)

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.sig_card_selected.emit(self.layer.id)
            self.setFocus()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if not self._show_lock_active:
                self.start_inline_rename()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if self._inline_editing:
            super().keyPressEvent(event)
            return
        if self._show_lock_active and event.key() in (Qt.Key.Key_F2, Qt.Key.Key_Delete):
            event.accept()
            return
        if event.key() == Qt.Key.Key_F2:
            self.start_inline_rename()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete:
            self._action_delete_layer()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        if obj is getattr(self, "ed_name", None):
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self._cancel_inline_rename()
                return True
            if event.type() == QEvent.Type.FocusOut and self._inline_editing:
                self._commit_inline_rename()
        return super().eventFilter(obj, event)

    def _on_context_menu(self, pos):
        self.sig_card_selected.emit(self.layer.id)
        if self._show_lock_active:
            menu = QMenu(self)
            act_info = menu.addAction("🔒 Show Lock actif — Fader & visibilité actifs (structure verrouillée)")
            act_info.setEnabled(False)
            menu.exec(self.mapToGlobal(pos))
            return
        idx = self.model.get_layer_index(self.layer.name)
        n_lyrs = len(self.model.layers)
        enabled = not self.layer.locked
        menu = QMenu(self)
        act_ren = menu.addAction("Renommer\tF2")
        act_ren.setEnabled(enabled)
        act_ren.triggered.connect(self.start_inline_rename)

        act_col = menu.addAction("🎨 Couleur du Layer...")
        act_col.setEnabled(enabled)
        act_col.triggered.connect(self._action_pick_layer_color)

        menu.addSeparator()
        act_up = menu.addAction("↑ Monter vers le 1er plan (Dessus)")
        act_up.setEnabled(enabled and idx > 0)
        act_up.triggered.connect(lambda: self.model.move_layer_by_id(self.layer.id, -1))

        act_dn = menu.addAction("↓ Descendre vers le fond (Dessous)")
        act_dn.setEnabled(enabled and 0 <= idx < n_lyrs - 1)
        act_dn.triggered.connect(lambda: self.model.move_layer_by_id(self.layer.id, 1))

        menu.addSeparator()
        act_del = menu.addAction("Supprimer ce Layer\tSuppr")
        act_del.setEnabled(enabled and n_lyrs > 1)
        act_del.triggered.connect(self._action_delete_layer)
        menu.exec(self.mapToGlobal(pos))

    def _build_ui(self):
        self.set_selected(False)
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(6, 5, 6, 5)
        vbox.setSpacing(4)

        # Ligne 1 : Œil Visibilité | Cadenas | Nom du Layer (éditable en ligne) | ↑/↓ | Sélecteur Blend Mode
        top_row = QHBoxLayout()
        top_row.setSpacing(3)

        self.btn_eye = QPushButton("👁", self)
        self.btn_eye.setCheckable(True)
        self.btn_eye.setFixedSize(22, 20)
        self.btn_eye.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_eye.setToolTip("Afficher / Masquer ce Layer vidéo (Visibilité)")
        self.btn_eye.toggled.connect(self._on_eye_toggled)
        top_row.addWidget(self.btn_eye)

        self.btn_lock = QPushButton("🔓", self)
        self.btn_lock.setCheckable(True)
        self.btn_lock.setFixedSize(22, 20)
        self.btn_lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_lock.setToolTip("Verrouiller / Déverrouiller ce Layer")
        self.btn_lock.toggled.connect(self._on_lock_toggled)
        top_row.addWidget(self.btn_lock)

        self.btn_layer_color = QPushButton("", self)
        self.btn_layer_color.setFixedSize(14, 14)
        self.btn_layer_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_layer_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_layer_color.setToolTip("Choisir la couleur dédiée de ce Layer (reflétée sur les Surfaces/Maps)")
        self.btn_layer_color.clicked.connect(self._action_pick_layer_color)
        top_row.addWidget(self.btn_layer_color)

        self.lbl_name = QLabel(self.layer.name, self)
        self.lbl_name.setStyleSheet("color: #f3f4f6; font-weight: bold; font-size: 11px;")
        self.lbl_name.setToolTip(
            "Double-clic ou F2 : renommer en ligne • Suppr : supprimer (Ctrl+Z annule) • Clic droit : options"
        )
        top_row.addWidget(self.lbl_name, 1)

        self.ed_name = QLineEdit(self)
        self.ed_name.setProperty("qstack_inline_editor", True)
        self.ed_name.setFixedHeight(20)
        self.ed_name.setStyleSheet("""
            QLineEdit {
                background-color: #1B1D23;
                color: #F1F5F9;
                border: 1px solid #90CDF4;
                border-radius: 4px;
                padding: 0px 5px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        self.ed_name.returnPressed.connect(self._commit_inline_rename)
        self.ed_name.installEventFilter(self)
        self.ed_name.hide()
        top_row.addWidget(self.ed_name, 1)

        self.btn_up = QPushButton("↑", self)
        self.btn_up.setFixedSize(20, 20)
        self.btn_up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_up.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_up.setToolTip("Monter ce Layer vers le 1er plan (Dessus)")
        self.btn_up.setStyleSheet("""
            QPushButton {
                background-color: #262b33;
                color: #90CDF4;
                border: 1px solid #374151;
                border-radius: 3px;
                font-size: 11px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover { background-color: #2A4365; color: #ffffff; }
            QPushButton:disabled { color: #475569; background-color: #1f232b; border-color: #2a2f3a; }
        """)
        self.btn_up.clicked.connect(lambda: self.model.move_layer_by_id(self.layer.id, -1))
        top_row.addWidget(self.btn_up)

        self.btn_down = QPushButton("↓", self)
        self.btn_down.setFixedSize(20, 20)
        self.btn_down.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_down.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_down.setToolTip("Descendre ce Layer vers le fond (Dessous)")
        self.btn_down.setStyleSheet(self.btn_up.styleSheet())
        self.btn_down.clicked.connect(lambda: self.model.move_layer_by_id(self.layer.id, 1))
        top_row.addWidget(self.btn_down)

        self.cb_blend = QComboBox(self)
        self.cb_blend.addItems(["Normal", "Add", "Multiply", "Screen"])
        self.cb_blend.setToolTip("Mode de fusion OpenGL de ce Layer (Normal, Add, Multiply, Screen)")
        self.cb_blend.setFixedWidth(72)
        self.cb_blend.setStyleSheet("""
            QComboBox {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 5px;
                font-size: 10px;
                padding: 1px 4px;
                min-height: 18px;
            }
            QComboBox:focus { border-color: #90CDF4; }
            QComboBox::drop-down { border: none; background: transparent; width: 16px; }
            QComboBox QAbstractItemView {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.14);
                selection-background-color: #2A4365;
                selection-color: #EBF8FF;
            }
        """)
        self.cb_blend.currentTextChanged.connect(self._on_blend_changed)
        top_row.addWidget(self.cb_blend)

        vbox.addLayout(top_row)

        # Ligne 2 : Sélecteur de Surface cible + Fader d'opacité maître (0..100%)
        mid_row = QHBoxLayout()
        mid_row.setSpacing(6)

        self.cb_surface = QComboBox(self)
        self.cb_surface.setMaximumWidth(122)
        self.cb_surface.setToolTip("Surface de projection cible de ce Layer")
        self.cb_surface.setStyleSheet("""
            QComboBox {
                background-color: #132238;
                color: #7dd3fc;
                border: 1px solid #1d4ed8;
                border-radius: 5px;
                font-size: 10px;
                padding: 1px 4px;
                min-height: 18px;
            }
            QComboBox::drop-down { border: none; background: transparent; width: 16px; }
            QComboBox QAbstractItemView {
                background-color: #1B2538;
                color: #EBF8FF;
                border: 1px solid #1d4ed8;
                selection-background-color: #2A4365;
                selection-color: #FFFFFF;
            }
        """)
        self.cb_surface.currentTextChanged.connect(self._on_surface_changed)
        mid_row.addWidget(self.cb_surface)

        self.sl_opacity = QSlider(Qt.Orientation.Horizontal, self)
        self.sl_opacity.setRange(0, 100)
        self.sl_opacity.setValue(self.layer.opacity)
        self.sl_opacity.setToolTip("Opacité maître du Layer en direct (0 à 100 %)")
        self.sl_opacity.valueChanged.connect(self._on_opacity_changed)
        mid_row.addWidget(self.sl_opacity, 1)

        self.lbl_op_pct = QLabel(f"{self.layer.opacity}%", self)
        self.lbl_op_pct.setFixedWidth(32)
        self.lbl_op_pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_op_pct.setStyleSheet("color: #9ca3af; font-size: 10px; font-weight: bold;")
        mid_row.addWidget(self.lbl_op_pct)

        vbox.addLayout(mid_row)

        # Ligne 3 : Vumètre / jauge d'activité lumineuse verte du Layer
        self.meter = LayerActivityMeter(self)
        vbox.addWidget(self.meter)

        # Avertissement discret si ce calque est masqué sous un calque opaque plein écran supérieur
        self.lbl_occ_warn = QLabel("", self)
        self.lbl_occ_warn.setWordWrap(True)
        self.lbl_occ_warn.setStyleSheet(
            "color: #FDE68A; background-color: rgba(245, 158, 11, 28); "
            "border: 1px solid rgba(251, 211, 141, 0.40); border-radius: 5px; "
            "padding: 2px 5px; font-size: 9px;"
        )
        self.lbl_occ_warn.hide()
        vbox.addWidget(self.lbl_occ_warn)

    def update_occlusion_warning(self):
        warn = self.model.get_layer_occlusion_warning(self.layer.name, engine=self.engine)
        if warn:
            txt = f"⚠ {warn}"
            if self.lbl_occ_warn.text() != txt or not self.lbl_occ_warn.isVisible():
                self.lbl_occ_warn.setText(txt)
                self.lbl_occ_warn.show()
        elif self.lbl_occ_warn.isVisible():
            self.lbl_occ_warn.hide()

    def refresh_from_layer(self):
        self._updating = True
        idx = self.model.get_layer_index(self.layer.name)
        n_lyrs = len(self.model.layers)
        z_tag = " [Dessus]" if idx == 0 else (" [Fond]" if idx == n_lyrs - 1 and n_lyrs > 1 else "")
        self.lbl_name.setText(f"{self.layer.name}{z_tag}")
        lcol = self.model.get_layer_color(self.layer.name)
        if hasattr(self, "btn_layer_color"):
            self.btn_layer_color.setStyleSheet(
                f"QPushButton {{ background-color: {lcol}; border: 1px solid rgba(255,255,255,0.55); border-radius: 7px; padding: 0px; }}"
                f"QPushButton:hover {{ border: 2px solid #ffffff; }}"
            )
            self.btn_layer_color.setEnabled(not self.layer.locked)
        self.set_selected(self._is_selected)
        self.btn_eye.setChecked(self.layer.visible)
        self.btn_eye.setStyleSheet(
            "background-color: #15803d; color: white; border-radius: 3px; font-size: 11px;"
            if self.layer.visible
            else "background-color: #262930; color: #6b7280; border-radius: 3px; font-size: 11px;"
        )
        self.btn_lock.setChecked(self.layer.locked)
        self.btn_lock.setText("🔒" if self.layer.locked else "🔓")
        self.btn_lock.setStyleSheet(
            "background-color: #b45309; color: white; border-radius: 3px; font-size: 11px;"
            if self.layer.locked
            else "background-color: #262930; color: #9ca3af; border-radius: 3px; font-size: 11px;"
        )

        # Peupler les surfaces disponibles
        self.cb_surface.clear()
        for s in self.model.surfaces:
            self.cb_surface.addItem(s.name)
        self.cb_surface.setCurrentText(self.layer.surface_name)

        blend_short = "Add" if self.layer.blend_mode.startswith("Add") else self.layer.blend_mode
        self.cb_blend.setCurrentText(blend_short)
        self.sl_opacity.setValue(self.layer.opacity)
        self.lbl_op_pct.setText(f"{self.layer.opacity}%")

        # Verrouillage des contrôles : en Show Lock, garder les faders d'opacité & la visibilité opérationnels
        struct_enabled = (not self.layer.locked) and (not self._show_lock_active)
        live_enabled = not self.layer.locked
        if hasattr(self, "btn_layer_color"):
            self.btn_layer_color.setEnabled(struct_enabled)
        self.btn_lock.setEnabled(not self._show_lock_active)
        self.cb_blend.setEnabled(struct_enabled)
        self.cb_surface.setEnabled(struct_enabled)
        self.sl_opacity.setEnabled(live_enabled)
        self.btn_eye.setEnabled(True)
        self.btn_up.setEnabled(struct_enabled and idx > 0)
        self.btn_down.setEnabled(struct_enabled and 0 <= idx < n_lyrs - 1)
        self.update_occlusion_warning()
        self._updating = False

    def start_inline_rename(self):
        self.sig_card_selected.emit(self.layer.id)
        if self.layer.locked or self._show_lock_active or self._inline_editing:
            return
        self._inline_editing = True
        self.lbl_name.hide()
        self.ed_name.setText(self.layer.name)
        self.ed_name.show()
        self.ed_name.setFocus()
        self.ed_name.selectAll()

    def _commit_inline_rename(self):
        if not self._inline_editing:
            return
        self._inline_editing = False
        new_name = (self.ed_name.text() or "").strip()
        self.ed_name.hide()
        self.lbl_name.show()
        if new_name and new_name != self.layer.name:
            self.model.rename_layer(self.layer.id, new_name)
        else:
            self.refresh_from_layer()
            self.setFocus()

    def _cancel_inline_rename(self):
        if not self._inline_editing:
            return
        self._inline_editing = False
        self.ed_name.hide()
        self.lbl_name.show()
        self.refresh_from_layer()
        self.setFocus()

    def _action_rename_layer(self):
        self.start_inline_rename()

    def _action_pick_layer_color(self):
        self.sig_card_selected.emit(self.layer.id)
        if self.layer.locked or self._show_lock_active:
            return
        cur_col = QColor(self.model.get_layer_color(self.layer.name))
        picked = QColorDialog.getColor(cur_col, self, f"Couleur du Layer — {self.layer.name}")
        if picked.isValid():
            self.model.set_layer_color(self.layer.id, picked.name())

    def _action_delete_layer(self):
        self.sig_card_selected.emit(self.layer.id)
        if self.layer.locked or self._show_lock_active or len(self.model.layers) <= 1:
            return
        self.model.remove_layer_by_id(self.layer.id)

    def update_activity_meter(self):
        self.meter.set_level(self.layer.activity_level if self.layer.visible else 0.0)

    def _on_eye_toggled(self, checked: bool):
        if self._updating:
            return
        self.layer.visible = checked
        self.refresh_from_layer()
        self.model.notify_layers_changed()

    def _on_lock_toggled(self, checked: bool):
        if self._updating:
            return
        self.layer.locked = checked
        self.refresh_from_layer()
        self.model.notify_layers_changed()

    def _on_blend_changed(self, text: str):
        if self._updating:
            return
        self.layer.blend_mode = text
        self.model.notify_layers_changed()

    def _on_surface_changed(self, text: str):
        if self._updating or not text:
            return
        self.layer.surface_name = text
        self.model.notify_layers_changed()

    def _on_opacity_changed(self, val: int):
        if self._updating:
            return
        self.layer.opacity = val
        self.lbl_op_pct.setText(f"{val}%")
        self.model.notify_layers_changed()


class LiveLayerStackPanel(QFrame):
    """Panneau 'LIVE LAYER STACK' affiché en permanence en bas à droite sous le Moniteur Preview
    (y compris en mode Cue List)."""

    def __init__(self, model: ProjectModel, engine=None, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.setObjectName("InspectorCard")
        self.setMinimumWidth(295)
        self._cards: List[LayerRowCard] = []
        self._selected_layer_id: str = ""
        self._show_lock_active: bool = False

        self._build_ui()
        self.rebuild_stack()

        self.model.layers_changed.connect(self._on_layers_updated)
        self.model.surfaces_changed.connect(self._on_layers_updated)
        self.model.project_loaded.connect(self.rebuild_stack)

        # Timer 15 Hz pour animer les vumètres d'activité des Layers et de l'Audio Master sans surcharger le thread UI
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(66)
        self._meter_timer.timeout.connect(self._tick_meters)
        self._meter_timer.start()

    def _build_ui(self):
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(8, 6, 8, 6)
        vbox.setSpacing(5)

        header = QHBoxLayout()
        header.setSpacing(4)
        lbl = QLabel("LIVE LAYER STACK", self)
        lbl.setStyleSheet("color: #e5e7eb; font-weight: bold; font-size: 11px; letter-spacing: 0.5px;")
        header.addWidget(lbl)
        header.addStretch()

        btn_add = QPushButton("+ Layer", self)
        self.btn_add_layer = btn_add
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_add.setToolTip(
            "Ajouter un nouveau Layer en haut de la pile\n"
            "(Double-clic ou F2 sur un Layer pour renommer • Suppr ou clic droit pour supprimer)"
        )
        btn_add.setStyleSheet(
            "background-color: #2563eb; color: white; border-radius: 3px; padding: 2px 9px; font-size: 10px; font-weight: bold;"
        )
        btn_add.clicked.connect(lambda: self.model.add_layer())
        header.addWidget(btn_add)

        vbox.addLayout(header)

        # Zone scrollable contenant la pile verticale des Layers (Layer 3 en haut -> Layer 1 en bas)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { border: none; background-color: #23262F; }")
        self.scroll.viewport().setStyleSheet("background-color: #23262F;")
        self.cards_container = QWidget(self.scroll)
        self.cards_container.setStyleSheet("background-color: #23262F;")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 2, 0)
        self.cards_layout.setSpacing(5)
        self.scroll.setWidget(self.cards_container)
        vbox.addWidget(self.scroll, 1)

        # Bandeau Audio Master en bas de la pile (comme sur l'Image 3)
        audio_strip = QFrame(self)
        audio_strip.setStyleSheet("background-color: #16191e; border: 1px solid #2b313a; border-radius: 4px;")
        a_layout = QVBoxLayout(audio_strip)
        a_layout.setContentsMargins(6, 4, 6, 5)
        a_layout.setSpacing(3)
        a_top = QHBoxLayout()
        lbl_aud = QLabel("🔊 Audio Master", audio_strip)
        lbl_aud.setStyleSheet("color: #d1d5db; font-weight: bold; font-size: 10px; border: none;")
        self.lbl_aud_state = QLabel("Standby", audio_strip)
        self.lbl_aud_state.setStyleSheet("color: #4ade80; font-size: 10px; font-weight: bold; border: none;")
        a_top.addWidget(lbl_aud)
        a_top.addStretch()
        a_top.addWidget(self.lbl_aud_state)
        a_layout.addLayout(a_top)
        self.audio_meter = LayerActivityMeter(audio_strip)
        a_layout.addWidget(self.audio_meter)
        vbox.addWidget(audio_strip)

    def rebuild_stack(self):
        for card in self._cards:
            card.deleteLater()
        self._cards.clear()
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if self.model.layers and not any(l.id == self._selected_layer_id for l in self.model.layers):
            self._selected_layer_id = self.model.layers[0].id

        lbl_top = QLabel("▲ 1er plan / Dessus (rendu par-dessus)", self.cards_container)
        lbl_top.setStyleSheet("color: #90CDF4; font-size: 9px; font-weight: 700; letter-spacing: 0.4px; padding: 1px 4px;")
        self.cards_layout.addWidget(lbl_top)

        for layer in self.model.layers:
            card = LayerRowCard(layer, self.model, self.cards_container, engine=self.engine)
            card.set_show_lock(self._show_lock_active)
            card.set_selected(layer.id == self._selected_layer_id)
            card.sig_card_selected.connect(self._on_card_selected)
            self.cards_layout.addWidget(card)
            self._cards.append(card)

        lbl_bot = QLabel("▼ Fond / Dessous (rendu en arrière-plan)", self.cards_container)
        lbl_bot.setStyleSheet("color: #64748B; font-size: 9px; font-weight: 700; letter-spacing: 0.4px; padding: 1px 4px;")
        self.cards_layout.addWidget(lbl_bot)
        self.cards_layout.addStretch()

    def set_show_lock(self, locked: bool):
        """En mode Show Lock, conserve tous les faders de niveaux et boutons de visibilité Live Layers
        pleinement opérationnels tout en bloquant l'ajout, la suppression et le renommage de calques."""
        self._show_lock_active = bool(locked)
        if hasattr(self, "btn_add_layer") and self.btn_add_layer is not None:
            self.btn_add_layer.setEnabled(not self._show_lock_active)
        for card in self._cards:
            card.set_show_lock(self._show_lock_active)

    def _on_card_selected(self, layer_id: str):
        self._selected_layer_id = layer_id
        for card in self._cards:
            card.set_selected(card.layer.id == layer_id)

    def _on_layers_updated(self):
        cur_ids = [c.layer.id for c in self._cards]
        mod_ids = [l.id for l in self.model.layers]
        if cur_ids != mod_ids:
            self.rebuild_stack()
        else:
            for card in self._cards:
                card.refresh_from_layer()
                card.set_selected(card.layer.id == self._selected_layer_id)

    def keyPressEvent(self, event):
        if self._show_lock_active and event.key() in (Qt.Key.Key_F2, Qt.Key.Key_Delete):
            event.accept()
            return
        if event.key() == Qt.Key.Key_F2:
            self._rename_selected_layer()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete:
            self._remove_selected_layer()
            event.accept()
            return
        super().keyPressEvent(event)

    def _rename_selected_layer(self):
        if self._show_lock_active:
            return
        target_card = next((c for c in self._cards if c.layer.id == self._selected_layer_id), None)
        if target_card is None and self._cards:
            target_card = self._cards[0]
        if target_card is not None:
            target_card.start_inline_rename()

    def _remove_selected_layer(self):
        if self._show_lock_active or len(self.model.layers) <= 1:
            return
        target_card = next((c for c in self._cards if c.layer.id == self._selected_layer_id), None)
        if target_card is not None and target_card.layer.locked:
            return
        if self._selected_layer_id:
            self.model.remove_layer_by_id(self._selected_layer_id)
        else:
            self.model.remove_layer(0)
        self.rebuild_stack()

    def stop_timers(self):
        """Arrête proprement le timer des vumètres d'activité lors de la fermeture de l'application."""
        if hasattr(self, "_meter_timer") and self._meter_timer is not None:
            try:
                self._meter_timer.stop()
            except Exception:
                pass

    def _tick_meters(self):
        if not self.isVisible():
            return
        for card in self._cards:
            card.update_activity_meter()
            card.update_occlusion_warning()
        if self.engine is not None:
            lvl = self.engine.get_audio_activity_level()
            self.audio_meter.set_level(lvl)
            new_state = "Active" if lvl > 0.01 else "Standby"
            if self.lbl_aud_state.text() != new_state:
                self.lbl_aud_state.setText(new_state)
