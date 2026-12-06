# -*- coding: utf-8 -*-
"""
WinStage Studio - Moteur de Masques Vectoriels (SDF Shade/Feather) & Éditeur d'Effets Localisés (FX)
- Formes supportées : Triangle (3 pts), Rectangle (4 pts), Polygone libre (N points sans limite), Cercle / Ellipse
- Calcul vectorisé de champ de distance signée (SDF) avec fondu progressif des bords (Shade / Feather)
  mis en cache pour une exécution GPU OpenGL à 60 FPS sans artefacts durs
- 3 Modes temps réel :
  1. Soustractif (Découpe / Masque Noir)
  2. Additif (Cache / Zone Colorée avec Shade)
  3. Effet Localisé (FX : Flou, Luminosité, Contraste, Saturation, Chrominance/Teinte uniquement dans la zone masquée)
- Éditeur interactif complet (MaskEditorWidget / MaskEditorDialog) avec manipulation directe des sommets à la souris,
  double-clic pour insérer un point sur un segment, clic droit pour supprimer un point.
"""

from typing import Dict, List, Optional, Tuple
import numpy as np

from PyQt6.QtCore import Qt, QSize, QEvent
from PyQt6.QtGui import QColor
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
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from models import ProjectModel, VectorMask


# ==============================================================================
# GÉNÉRATEUR SDF VECTORISÉ (SHADE / FEATHER LISSE) & CACHE MÉMOIRE GPU
# ==============================================================================
class MaskFieldCache:
    """Calcule et met en cache la carte d'alpha (Shade / Feather) de chaque VectorMask
    sous forme de tampon RGBA (320x180) prêt à être téléversé en texture OpenGL 2D."""

    GRID_W = 320
    GRID_H = 180

    def __init__(self):
        self._cache: Dict[str, Tuple[tuple, bytes, int, int]] = {}
        # Pré-allouer la grille de coordonnées normalisées [0.0 .. 1.0]
        y_idx, x_idx = np.mgrid[0 : self.GRID_H, 0 : self.GRID_W]
        self._grid_x = (x_idx / float(self.GRID_W - 1)).astype(np.float32)
        self._grid_y = (y_idx / float(self.GRID_H - 1)).astype(np.float32)

    def get_mask_rgba_bytes(self, mask: VectorMask) -> Tuple[bytes, int, int, bool]:
        """Retourne (raw_rgba_bytes, width, height, was_recomputed) pour le masque indiqué."""
        sig = mask.revision_signature()
        cached = self._cache.get(mask.id)
        if cached is not None and cached[0] == sig:
            return cached[1], cached[2], cached[3], False

        alpha = self._compute_alpha_field(mask)
        rgba = np.zeros((self.GRID_H, self.GRID_W, 4), dtype=np.uint8)
        alpha_u8 = np.clip(alpha * 255.0, 0.0, 255.0).astype(np.uint8)
        rgba[..., 0] = 255
        rgba[..., 1] = 255
        rgba[..., 2] = 255
        rgba[..., 3] = alpha_u8
        raw_bytes = rgba.tobytes()
        self._cache[mask.id] = (sig, raw_bytes, self.GRID_W, self.GRID_H)
        return raw_bytes, self.GRID_W, self.GRID_H, True

    def _compute_alpha_field(self, mask: VectorMask) -> np.ndarray:
        gx = self._grid_x
        gy = self._grid_y
        feather = max(0.002, float(mask.feather))
        aspect = float(self.GRID_W) / max(1.0, float(self.GRID_H))

        if mask.shape_type == "circle" and len(mask.points) >= 3:
            cx, cy = float(mask.points[0][0]), float(mask.points[0][1])
            p1x, p1y = float(mask.points[1][0]), float(mask.points[1][1])
            p2x, p2y = float(mask.points[2][0]), float(mask.points[2][1])

            # Base orthonormée orientée en espace visuel (ratio 16:9) pour supporter la rotation fluide de l'ellipse
            u_ax = (p1x - cx) * aspect
            u_ay = p1y - cy
            v_ax = (p2x - cx) * aspect
            v_ay = p2y - cy
            rx_a = max(0.015 * aspect, float(np.hypot(u_ax, u_ay)))
            ry_a = max(0.015, float(np.hypot(v_ax, v_ay)))

            if float(np.hypot(u_ax, u_ay)) > 1e-6:
                ex = u_ax / rx_a
                ey = u_ay / rx_a
            else:
                ex, ey = 1.0, 0.0
            fx, fy = -ey, ex

            ax = (gx - cx) * aspect
            ay = gy - cy
            lx = (ax * ex + ay * ey) / rx_a
            ly = (ax * fx + ay * fy) / ry_a
            ell_dist = np.sqrt(lx * lx + ly * ly)
            # Distance approximative en espace écran normalisé pour un Shade homogène
            avg_r = max(0.02, 0.5 * ((rx_a / aspect) + ry_a))
            signed_dist = (1.0 - ell_dist) * avg_r
        else:
            raw_n = len(mask.points) if len(mask.points) >= 3 else 4
            segs = 4 if raw_n > 10 else 6
            pts = mask.effective_polygon_points(segments_per_corner=segs, aspect=aspect)
            n = len(pts)
            inside = np.zeros((self.GRID_H, self.GRID_W), dtype=bool)
            min_dist_sq = np.full((self.GRID_H, self.GRID_W), 1e9, dtype=np.float32)

            for i in range(n):
                x1, y1 = float(pts[i][0]), float(pts[i][1])
                x2, y2 = float(pts[(i + 1) % n][0]), float(pts[(i + 1) % n][1])

                # Test d'inclusion Ray-Casting (Even-Odd rule)
                cond = ((y1 > gy) != (y2 > gy)) & (
                    gx < (x2 - x1) * (gy - y1) / ((y2 - y1) + 1e-12) + x1
                )
                inside ^= cond

                # Distance minimale au segment [P1, P2]
                vx = x2 - x1
                vy = y2 - y1
                seg_len_sq = vx * vx + vy * vy
                if seg_len_sq < 1e-10:
                    d_sq = (gx - x1) ** 2 + (gy - y1) ** 2
                else:
                    t = np.clip(((gx - x1) * vx + (gy - y1) * vy) / seg_len_sq, 0.0, 1.0)
                    proj_x = x1 + t * vx
                    proj_y = y1 + t * vy
                    d_sq = (gx - proj_x) ** 2 + (gy - proj_y) ** 2
                min_dist_sq = np.minimum(min_dist_sq, d_sq)

            min_dist = np.sqrt(min_dist_sq)
            # Positif à l'intérieur du polygone, négatif à l'extérieur
            signed_dist = np.where(inside, min_dist, -min_dist)

        # Adoucissement Hermite Smoothstep sur la largeur de Shade (feather)
        if mask.feather <= 0.003:
            alpha = (signed_dist >= 0.0).astype(np.float32)
        else:
            # Transition centrée sur le bord [-feather*0.5 .. +feather*0.5]
            half_f = feather * 0.65
            t = np.clip((signed_dist + half_f) / (2.0 * half_f), 0.0, 1.0)
            alpha = (t * t * (3.0 - 2.0 * t)).astype(np.float32)

        if mask.inverted:
            alpha = 1.0 - alpha
        return alpha


GLOBAL_MASK_CACHE = MaskFieldCache()


def hex_to_rgb_floats(hex_str: str) -> Tuple[float, float, float]:
    c = QColor(hex_str or "#000000")
    if not c.isValid():
        return 0.0, 0.0, 0.0
    return c.redF(), c.greenF(), c.blueF()


# ==============================================================================
# INTERFACE D'ÉDITION DES MASQUES VECTORIELS & EFFETS LOCALISÉS (FX)
# ==============================================================================
class MaskEditorWidget(QWidget):
    """Panneau interactif complet de création et d'édition des Masques Vectoriels
    (Triangle, Rectangle, Polygone N-points, Cercle/Ellipse) et des Effets Localisés (FX)."""

    def __init__(self, model: ProjectModel, engine=None, parent=None, compact: bool = False):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.compact = compact
        self._updating_ui = False

        self._build_ui()
        self._refresh_mask_list()
        self._load_selected_mask_into_ui()

        self.model.masks_changed.connect(self._on_masks_changed_external)
        self.model.surfaces_changed.connect(self._refresh_target_surfaces_combo)
        self.model.layers_changed.connect(self._on_layers_changed_external)
        self.model.project_loaded.connect(self._on_project_reloaded)
        self._cleaned_up = False

    def cleanup_resources(self):
        """Déconnecte proprement les signaux du modèle et libère les ressources OpenGL du canevas."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        for sig, slot in (
            (self.model.masks_changed, self._on_masks_changed_external),
            (self.model.surfaces_changed, self._refresh_target_surfaces_combo),
            (self.model.layers_changed, self._on_layers_changed_external),
            (self.model.project_loaded, self._on_project_reloaded),
        ):
            try:
                sig.disconnect(slot)
            except Exception:
                pass
        if hasattr(self, "gl_mask_canvas") and self.gl_mask_canvas is not None:
            try:
                self.gl_mask_canvas.cleanup_gl()
            except Exception:
                pass

    def minimumSizeHint(self) -> QSize:
        return QSize(200, 90) if self.compact else super().minimumSizeHint()

    def sizeHint(self) -> QSize:
        return QSize(640, 175) if self.compact else super().sizeHint()

    def _build_ui(self):
        # Importer ici pour éviter tout import circulaire au chargement initial
        from opengl_canvas import OpenGLStageCanvas

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(8)

        # ----------------------------------------------------------------------
        # 1. COLONNE GAUCHE : Liste des Masques + Création rapide de Formes
        # ----------------------------------------------------------------------
        left_panel = QFrame(self)
        left_panel.setFixedWidth(235 if not self.compact else 205)
        left_panel.setStyleSheet("""
            QFrame {
                background-color: #1e2126;
                border: 1px solid #2e343d;
                border-radius: 5px;
            }
            QLabel { border: none; background: transparent; }
        """)
        left_vbox = QVBoxLayout(left_panel)
        left_vbox.setContentsMargins(8, 8, 8, 8)
        left_vbox.setSpacing(6)

        lbl_title = QLabel("🎭 Masques Vectoriels & FX", left_panel)
        lbl_title.setStyleSheet("color: #f3f4f6; font-weight: bold; font-size: 12px;")
        left_vbox.addWidget(lbl_title)

        # Boutons de création rapide par forme
        shapes_grid = QGridLayout()
        shapes_grid.setSpacing(4)
        for idx, (s_type, s_lbl, tip) in enumerate([
            ("triangle",  "▲ Triangle (3)",   "Créer un masque Triangle à 3 sommets"),
            ("rectangle", "▬ Rectangle (4)",  "Créer un masque Rectangle à 4 sommets"),
            ("polygon",   "⬢ Polygone (N)",   "Créer un masque Polygone libre à N sommets"),
            ("circle",    "◯ Cercle/Ellipse", "Créer un masque Cercle / Ellipse lisse"),
        ]):
            btn_s = QPushButton(s_lbl, left_panel)
            btn_s.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_s.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_s.setToolTip(tip)
            btn_s.setStyleSheet("""
                QPushButton {
                    background-color: #2563eb;
                    color: #ffffff;
                    border: 1px solid #3b82f6;
                    border-radius: 3px;
                    padding: 4px 4px;
                    font-size: 10px;
                    font-weight: bold;
                }
                QPushButton:hover { background-color: #1d4ed8; }
            """)
            btn_s.clicked.connect(lambda checked=False, st=s_type: self._action_create_mask(st))
            shapes_grid.addWidget(btn_s, idx // 2, idx % 2)
        left_vbox.addLayout(shapes_grid)

        # Bouton dédié "Tracé libre" (polygone cliqué point par point sur le canevas)
        self.btn_freehand_trace = QPushButton("✎ Tracé libre", left_panel)
        self.btn_freehand_trace.setCheckable(True)
        self.btn_freehand_trace.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_freehand_trace.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_freehand_trace.setToolTip(
            "Dessiner un masque point par point sur le canevas :\n"
            "• Clic gauche : poser un sommet\n"
            "• Cliquer sur le 1er sommet (vert) ou Entrée : fermer le masque\n"
            "• Clic droit / Retour arrière : annuler le dernier point • Échap : annuler"
        )
        self.btn_freehand_trace.setStyleSheet("""
            QPushButton {
                background-color: #233142;
                color: #fde68a;
                border: 1px solid rgba(251, 211, 141, 0.42);
                border-radius: 4px;
                padding: 5px 6px;
                font-size: 10px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #362e22; border-color: #fbbf24; color: #ffffff; }
            QPushButton:checked { background-color: #b45309; color: #ffffff; border-color: #fde68a; }
        """)
        self.btn_freehand_trace.toggled.connect(self._on_freehand_toggled)
        left_vbox.addWidget(self.btn_freehand_trace)

        self.list_masks = QListWidget(left_panel)
        self.list_masks.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.list_masks.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_masks.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list_masks.setToolTip(
            "Double-clic ou F2 : renommer  |  Clic droit : menu contextuel  |  "
            "Suppr : supprimer  |  Ctrl+D : dupliquer  |  Molette : défiler"
        )
        self.list_masks.setStyleSheet("""
            QListWidget {
                background-color: #15171b;
                border: 1px solid #323842;
                border-radius: 4px;
                color: #d1d5db;
                font-size: 11px;
            }
            QListWidget::item { padding: 4px 6px; }
            QListWidget::item:selected {
                background-color: #374151;
                color: #ffffff;
                font-weight: bold;
                border-left: 3px solid #f59e0b;
            }
        """)
        self.list_masks.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_masks.customContextMenuRequested.connect(self._on_mask_list_context_menu)
        self.list_masks.itemDoubleClicked.connect(lambda _it: self._action_rename_mask())
        self.list_masks.currentRowChanged.connect(self._on_mask_row_selected)
        self.list_masks.installEventFilter(self)
        self.list_masks.viewport().installEventFilter(self)
        left_vbox.addWidget(self.list_masks, 1)

        manage_row = QHBoxLayout()
        manage_row.setSpacing(6)
        self.chk_mask_enabled = QCheckBox("Actif", left_panel)
        self.chk_mask_enabled.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chk_mask_enabled.setStyleSheet("color: #4ade80; font-weight: bold; font-size: 11px;")
        self.chk_mask_enabled.toggled.connect(self._on_mask_params_edited)

        self.chk_mask_locked = QCheckBox("🔒", left_panel)
        self.chk_mask_locked.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chk_mask_locked.setToolTip("Verrouiller la position des sommets de ce masque")
        self.chk_mask_locked.toggled.connect(self._on_mask_params_edited)

        manage_row.addWidget(self.chk_mask_enabled)
        manage_row.addWidget(self.chk_mask_locked)
        manage_row.addStretch()
        left_vbox.addLayout(manage_row)

        root_layout.addWidget(left_panel)

        # ----------------------------------------------------------------------
        # 2. ZONE CENTRALE : Barre de transformations globales + Canevas OpenGL
        # ----------------------------------------------------------------------
        center_col = QVBoxLayout()
        center_col.setSpacing(5)

        tf_bar = QFrame(self)
        tf_bar.setStyleSheet("""
            QFrame {
                background-color: #1e2126;
                border: 1px solid #2e343d;
                border-radius: 6px;
            }
            QLabel { color: #cbd5e1; font-size: 10px; font-weight: 600; border: none; background: transparent; }
            QPushButton {
                background-color: #2b2f3a;
                color: #e2e8f0;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 5px;
                padding: 2px 7px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #383e4d; color: #ffffff; border-color: rgba(144, 205, 244, 0.45); }
            QDoubleSpinBox {
                background-color: #15171b;
                color: #f8fafc;
                border: 1px solid #323842;
                border-radius: 4px;
                padding: 1px 4px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        tf_vbox = QVBoxLayout(tf_bar)
        tf_vbox.setContentsMargins(8, 5, 8, 5)
        tf_vbox.setSpacing(3)

        tf_row = QHBoxLayout()
        tf_row.setSpacing(5)

        # 1. Échelle globale proportionnelle du masque
        tf_row.addWidget(QLabel("Échelle :", tf_bar))
        btn_scale_dn = QPushButton("−", tf_bar)
        btn_scale_dn.setFixedSize(24, 24)
        btn_scale_dn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_scale_dn.setToolTip("Réduire la taille du masque (-5 %) autour de son centre")
        btn_scale_dn.clicked.connect(lambda: self.gl_mask_canvas.apply_mask_scale_factor(0.95, record_undo=True))
        tf_row.addWidget(btn_scale_dn)

        self.sp_mask_scale = QDoubleSpinBox(tf_bar)
        self.sp_mask_scale.setRange(5.0, 400.0)
        self.sp_mask_scale.setDecimals(0)
        self.sp_mask_scale.setSingleStep(5.0)
        self.sp_mask_scale.setValue(100.0)
        self.sp_mask_scale.setSuffix(" %")
        self.sp_mask_scale.setFixedWidth(70)
        self.sp_mask_scale.setToolTip("Échelle proportionnelle globale du masque (100 % = taille par défaut)")
        self.sp_mask_scale.editingFinished.connect(self._on_mask_scale_committed)
        tf_row.addWidget(self.sp_mask_scale)

        btn_scale_up = QPushButton("+", tf_bar)
        btn_scale_up.setFixedSize(24, 24)
        btn_scale_up.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_scale_up.setToolTip("Agrandir la taille du masque (+5 %) autour de son centre")
        btn_scale_up.clicked.connect(lambda: self.gl_mask_canvas.apply_mask_scale_factor(1.05, record_undo=True))
        tf_row.addWidget(btn_scale_up)

        tf_row.addSpacing(6)

        # 2. Rotation globale autour du barycentre
        tf_row.addWidget(QLabel("Rotation :", tf_bar))
        btn_rot_ccw = QPushButton("↺", tf_bar)
        btn_rot_ccw.setFixedSize(24, 24)
        btn_rot_ccw.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_rot_ccw.setToolTip("Pivoter le masque de -15° autour de son centre")
        btn_rot_ccw.clicked.connect(lambda: self.gl_mask_canvas.apply_mask_rotation_delta_deg(-15.0, record_undo=True))
        tf_row.addWidget(btn_rot_ccw)

        self.sp_mask_rot = QDoubleSpinBox(tf_bar)
        self.sp_mask_rot.setRange(-180.0, 180.0)
        self.sp_mask_rot.setDecimals(1)
        self.sp_mask_rot.setSingleStep(5.0)
        self.sp_mask_rot.setSuffix("°")
        self.sp_mask_rot.setFixedWidth(72)
        self.sp_mask_rot.setToolTip("Angle de rotation globale du masque autour de son centre")
        self.sp_mask_rot.editingFinished.connect(self._on_mask_rot_committed)
        tf_row.addWidget(self.sp_mask_rot)

        btn_rot_cw = QPushButton("↻", tf_bar)
        btn_rot_cw.setFixedSize(24, 24)
        btn_rot_cw.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_rot_cw.setToolTip("Pivoter le masque de +15° autour de son centre")
        btn_rot_cw.clicked.connect(lambda: self.gl_mask_canvas.apply_mask_rotation_delta_deg(15.0, record_undo=True))
        tf_row.addWidget(btn_rot_cw)

        tf_row.addSpacing(6)

        # 3. Centrer le masque sans changer sa taille ni son orientation
        btn_center_mask = QPushButton("⌖ Centrer", tf_bar)
        btn_center_mask.setFixedHeight(24)
        btn_center_mask.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_center_mask.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_center_mask.setToolTip("Recentrer le masque au milieu du canevas sans modifier sa taille ni sa rotation")
        btn_center_mask.clicked.connect(lambda: self.gl_mask_canvas.center_mask())
        tf_row.addWidget(btn_center_mask)

        # 4. Aimantation / Guides d'alignement (bords, centre, autres masques)
        self.btn_mask_snap = QPushButton("🧲 Snap", tf_bar)
        self.btn_mask_snap.setCheckable(True)
        self.btn_mask_snap.setChecked(True)
        self.btn_mask_snap.setFixedHeight(24)
        self.btn_mask_snap.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mask_snap.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_mask_snap.setToolTip(
            "Aimantation & guides d'alignement vers les bords, le centre et les autres masques "
            "(maintenez Ctrl pendant le glisser pour désactiver temporairement)"
        )
        self.btn_mask_snap.setStyleSheet("""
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
        self.btn_mask_snap.toggled.connect(lambda ch: self.gl_mask_canvas.set_snap_enabled(ch))
        tf_row.addWidget(self.btn_mask_snap)

        tf_row.addStretch()
        tf_vbox.addLayout(tf_row)

        lbl_mask_hint = QLabel(
            "Intérieur / Espace+Glisser / Molette : Déplacer  •  Flèches (Maj=10 px) : Décalage fin  •  "
            "Vert : Échelle  •  Violet : Rotation (Maj=5°)  •  Double-clic bord : + Point  •  Clic droit point : Supprimer",
            tf_bar,
        )
        lbl_mask_hint.setWordWrap(True)
        lbl_mask_hint.setStyleSheet("color: #94a3b8; font-size: 9px; font-weight: 400; padding-top: 1px;")
        tf_vbox.addWidget(lbl_mask_hint)

        center_col.addWidget(tf_bar)

        self.gl_mask_canvas = OpenGLStageCanvas(
            model=self.model,
            engine=self.engine,
            parent=self,
            is_preview=False,
            editor_mode=False,
            mask_editor_mode=True,
        )
        self.gl_mask_canvas.mask_points_changed.connect(self._on_canvas_mask_dragged)
        self.gl_mask_canvas.freehand_state_changed.connect(self._on_canvas_freehand_state_changed)
        center_col.addWidget(self.gl_mask_canvas, 1)
        root_layout.addLayout(center_col, 1)

        # ----------------------------------------------------------------------
        # 3. COLONNE DROITE : Mode, Shade/Feather, Couleur & Effets Localisés (FX)
        # ----------------------------------------------------------------------
        right_panel = QFrame(self)
        right_panel.setFixedWidth(275 if not self.compact else 250)
        right_panel.setStyleSheet("""
            QFrame {
                background-color: #1e2126;
                border: 1px solid #2e343d;
                border-radius: 5px;
            }
            QLabel { border: none; background: transparent; }
        """)
        right_vbox = QVBoxLayout(right_panel)
        right_vbox.setContentsMargins(10, 8, 10, 8)
        right_vbox.setSpacing(6)

        # Mode & Surface Cible
        lbl_mode = QLabel("Mode du Masque & Contour (Shade)", right_panel)
        lbl_mode.setStyleSheet("color: #60a5fa; font-weight: bold; font-size: 11px;")
        right_vbox.addWidget(lbl_mode)

        self.cb_mask_mode = QComboBox(right_panel)
        self.cb_mask_mode.addItem("⬛ Découpe / Soustractif (Masque Noir)", "subtractive")
        self.cb_mask_mode.addItem("🎨 Couleur / Additif (Cache Coloré)", "additive")
        self.cb_mask_mode.addItem("✨ Effet Localisé (FX sur Image/Vidéo)", "fx")
        self.cb_mask_mode.currentIndexChanged.connect(self._on_mask_params_edited)
        right_vbox.addWidget(self.cb_mask_mode)

        surf_row = QHBoxLayout()
        surf_row.addWidget(QLabel("Surface :"))
        self.cb_target_surface = QComboBox(right_panel)
        self._refresh_target_surfaces_combo()
        self.cb_target_surface.currentTextChanged.connect(self._on_mask_params_edited)
        surf_row.addWidget(self.cb_target_surface, 1)
        right_vbox.addLayout(surf_row)

        # Cible de Layers : Tous les layers (Global) OU sélection d'un ou plusieurs layers spécifiques
        layers_mode_row = QHBoxLayout()
        layers_mode_row.addWidget(QLabel("Layers :"))
        self.cb_target_layers_mode = QComboBox(right_panel)
        self.cb_target_layers_mode.addItem("🌐 Tous les layers (Global)", "all")
        self.cb_target_layers_mode.addItem("🎯 Layers spécifiques…", "specific")
        self.cb_target_layers_mode.setToolTip(
            "Appliquer ce masque en surcouche globale sur tous les layers,\n"
            "ou uniquement sur un ou plusieurs layers spécifiques du projet."
        )
        self.cb_target_layers_mode.currentIndexChanged.connect(self._on_target_layers_mode_changed)
        layers_mode_row.addWidget(self.cb_target_layers_mode, 1)
        right_vbox.addLayout(layers_mode_row)

        self.frame_target_layers = QFrame(right_panel)
        self.frame_target_layers.setObjectName("maskTargetLayersBox")
        self.frame_target_layers.setStyleSheet("""
            QFrame#maskTargetLayersBox {
                background-color: #181b22;
                border: 1px solid #323946;
                border-radius: 5px;
            }
            QFrame#maskTargetLayersBox QLabel {
                border: none;
                background: transparent;
            }
        """)
        tl_vbox = QVBoxLayout(self.frame_target_layers)
        tl_vbox.setContentsMargins(6, 5, 6, 5)
        tl_vbox.setSpacing(4)

        self.lbl_target_layers_hint = QLabel("Sélectionnez les layers à masquer :", self.frame_target_layers)
        self.lbl_target_layers_hint.setStyleSheet("color: #93c5fd; font-size: 9px; font-weight: 600;")
        tl_vbox.addWidget(self.lbl_target_layers_hint)

        self.list_target_layers = QListWidget(self.frame_target_layers)
        self.list_target_layers.setMinimumHeight(54)
        self.list_target_layers.setMaximumHeight(92)
        self.list_target_layers.setStyleSheet("""
            QListWidget {
                background-color: #13161b;
                border: 1px solid #2d3340;
                border-radius: 4px;
                color: #e5e7eb;
                font-size: 10px;
            }
            QListWidget::item { padding: 2px 4px; }
            QListWidget::item:hover { background-color: #242936; }
        """)
        self.list_target_layers.itemChanged.connect(self._on_target_layers_item_changed)
        tl_vbox.addWidget(self.list_target_layers)

        self.frame_target_layers.hide()
        right_vbox.addWidget(self.frame_target_layers)

        # Changer de forme géométrique à la volée + Inversion
        shape_inv_row = QHBoxLayout()
        self.cb_shape_type = QComboBox(right_panel)
        self.cb_shape_type.addItem("▲ Triangle (3 pts)", "triangle")
        self.cb_shape_type.addItem("▬ Rectangle (4 pts)", "rectangle")
        self.cb_shape_type.addItem("⬢ Polygone libre (N pts)", "polygon")
        self.cb_shape_type.addItem("◯ Cercle / Ellipse", "circle")
        self.cb_shape_type.activated.connect(self._on_shape_combo_activated)
        shape_inv_row.addWidget(self.cb_shape_type, 1)

        self.chk_inverted = QCheckBox("Inverser", right_panel)
        self.chk_inverted.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chk_inverted.setToolTip("Inverser l'intérieur et l'extérieur du masque")
        self.chk_inverted.toggled.connect(self._on_mask_params_edited)
        shape_inv_row.addWidget(self.chk_inverted)
        right_vbox.addLayout(shape_inv_row)

        # Shade / Feather (Fondu progressif des bords)
        self.lbl_feather = QLabel("Shade / Feather (Fondu des bords) : 16%", right_panel)
        self.lbl_feather.setStyleSheet("color: #e5e7eb; font-size: 10px; font-weight: 600;")
        right_vbox.addWidget(self.lbl_feather)
        self.sl_feather = QSlider(Qt.Orientation.Horizontal, right_panel)
        self.sl_feather.setRange(0, 100)
        self.sl_feather.setValue(16)
        self.sl_feather.valueChanged.connect(self._on_mask_params_edited)
        right_vbox.addWidget(self.sl_feather)

        # Arrondi des angles (Courbes de Bézier quadratiques)
        self.lbl_corner_radius = QLabel("Arrondi des angles (Bézier) : 0%", right_panel)
        self.lbl_corner_radius.setStyleSheet("color: #93c5fd; font-size: 10px; font-weight: 600;")
        right_vbox.addWidget(self.lbl_corner_radius)
        self.sl_corner_radius = QSlider(Qt.Orientation.Horizontal, right_panel)
        self.sl_corner_radius.setRange(0, 100)
        self.sl_corner_radius.setValue(0)
        self.sl_corner_radius.setToolTip(
            "Arrondit les angles du masque par courbes de Bézier quadratiques (0 % = angles vifs, 100 % = courbure maximale)"
        )
        self.sl_corner_radius.valueChanged.connect(self._on_mask_params_edited)
        right_vbox.addWidget(self.sl_corner_radius)

        # Opacité & Couleur
        op_col_row = QHBoxLayout()
        self.lbl_opacity = QLabel("Opacité : 100%", right_panel)
        self.lbl_opacity.setStyleSheet("color: #e5e7eb; font-size: 10px; font-weight: 600;")
        self.sl_opacity = QSlider(Qt.Orientation.Horizontal, right_panel)
        self.sl_opacity.setRange(0, 100)
        self.sl_opacity.setValue(100)
        self.sl_opacity.valueChanged.connect(self._on_mask_params_edited)

        self.btn_color = QPushButton("🎨 Couleur", right_panel)
        self.btn_color.setFixedWidth(74)
        self.btn_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_color.clicked.connect(self._pick_mask_color)

        op_col_row.addWidget(self.lbl_opacity)
        op_col_row.addWidget(self.sl_opacity, 1)
        op_col_row.addWidget(self.btn_color)
        right_vbox.addLayout(op_col_row)

        # Section Traitement d'Image / Effets Localisés (FX)
        lbl_fx = QLabel("✨ Effets Localisés (Zone Masquée)", right_panel)
        lbl_fx.setStyleSheet("color: #f59e0b; font-weight: bold; font-size: 11px; margin-top: 4px;")
        right_vbox.addWidget(lbl_fx)

        fx_grid = QGridLayout()
        fx_grid.setVerticalSpacing(4)
        fx_grid.setHorizontalSpacing(6)

        self.sl_fx_blur, self.lbl_fx_blur = self._add_fx_slider(fx_grid, 0, "Flou (Blur) :", 0, 100, 0, "%")
        self.sl_fx_bright, self.lbl_fx_bright = self._add_fx_slider(fx_grid, 1, "Luminosité :", -100, 100, 0, "%")
        self.sl_fx_contrast, self.lbl_fx_contrast = self._add_fx_slider(fx_grid, 2, "Contraste :", 0, 250, 100, "%")
        self.sl_fx_sat, self.lbl_fx_sat = self._add_fx_slider(fx_grid, 3, "Saturation :", 0, 250, 100, "%")
        self.sl_fx_hue, self.lbl_fx_hue = self._add_fx_slider(fx_grid, 4, "Chrominance :", -180, 180, 0, "°")
        right_vbox.addLayout(fx_grid)

        btn_reset_fx = QPushButton("↺ Réinitialiser les Effets FX", right_panel)
        btn_reset_fx.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_reset_fx.setStyleSheet(
            "background-color: #2d323b; color: #d1d5db; border: 1px solid #4b5563; border-radius: 3px; padding: 3px; font-size: 10px;"
        )
        btn_reset_fx.clicked.connect(self._reset_fx_params)
        right_vbox.addWidget(btn_reset_fx)

        right_vbox.addStretch()
        right_scroll = QScrollArea(self)
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setFixedWidth(262 if self.compact else 286)
        right_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        right_scroll.setWidget(right_panel)
        root_layout.addWidget(right_scroll)

    def _add_fx_slider(self, grid: QGridLayout, row: int, title: str, min_v: int, max_v: int, def_v: int, unit: str):
        lbl = QLabel(title, self)
        lbl.setStyleSheet("color: #d1d5db; font-size: 10px;")
        sl = QSlider(Qt.Orientation.Horizontal, self)
        sl.setRange(min_v, max_v)
        sl.setValue(def_v)
        val_lbl = QLabel(f"{def_v}{unit}", self)
        val_lbl.setFixedWidth(38)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val_lbl.setStyleSheet("color: #f3f4f6; font-size: 10px; font-weight: bold;")
        sl.valueChanged.connect(self._on_mask_params_edited)
        grid.addWidget(lbl, row, 0)
        grid.addWidget(sl, row, 1)
        grid.addWidget(val_lbl, row, 2)
        return sl, val_lbl

    def _refresh_target_surfaces_combo(self):
        self._updating_ui = True
        cur = self.cb_target_surface.currentText()
        self.cb_target_surface.clear()
        self.cb_target_surface.addItem("Toutes les Surfaces")
        for s in self.model.surfaces:
            self.cb_target_surface.addItem(s.name)
        if cur:
            self.cb_target_surface.setCurrentText(cur)
        self._updating_ui = False

    def current_mask(self) -> Optional[VectorMask]:
        idx = self.list_masks.currentRow()
        if 0 <= idx < len(self.model.masks):
            return self.model.masks[idx]
        return self.model.masks[0] if self.model.masks else None

    @staticmethod
    def _format_mask_list_item(m: VectorMask) -> Tuple[str, str]:
        mode_badges = {
            "subtractive": "⬛ Découpe",
            "additive": "🎨 Couleur",
            "fx": "✨ FX",
        }
        state = "🟢" if m.enabled else "⚪"
        badge = mode_badges.get(m.mask_mode, m.mask_mode)
        n_pts = "Ellipse" if m.shape_type == "circle" else f"{len(m.points)} pts"
        if m.is_global_layers():
            scope_short = "🌐 Global"
            scope_tip = "Cible layers : Global (Tous les layers)"
        else:
            scope_short = f"🎯 {m.layer_scope_summary()}"
            scope_tip = "Cible layers : " + ", ".join(m.target_layers)
        text = f"{state} {m.name}\n    {badge} • {n_pts} • {scope_short}"
        tip = (
            f"{m.name} — {badge} ({n_pts})\n"
            f"Surface : {m.target_surface or 'Toutes les Surfaces'}\n"
            f"{scope_tip}"
        )
        return text, tip

    def _refresh_target_layers_list(self, mask: Optional[VectorMask] = None):
        if not hasattr(self, "list_target_layers"):
            return
        m = mask if mask is not None else self.current_mask()
        self.list_target_layers.blockSignals(True)
        self.list_target_layers.clear()
        checked_count = 0
        for lyr in self.model.layers:
            item = QListWidgetItem(lyr.name)
            item.setData(Qt.ItemDataRole.UserRole, lyr.name)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            is_checked = bool(
                m is not None
                and m.target_layers_mode == "specific"
                and any(t == lyr.name for t in (m.target_layers or []))
            )
            item.setCheckState(Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked)
            if is_checked:
                checked_count += 1
            self.list_target_layers.addItem(item)
        self.list_target_layers.blockSignals(False)

        if hasattr(self, "lbl_target_layers_hint"):
            if m is not None and m.target_layers_mode == "specific" and checked_count == 0:
                self.lbl_target_layers_hint.setText("⚠ Aucun layer coché (repli : Tous les layers)")
                self.lbl_target_layers_hint.setStyleSheet("color: #fbd38d; font-size: 9px; font-weight: 700;")
            else:
                self.lbl_target_layers_hint.setText(
                    f"Layers ciblés ({checked_count}/{len(self.model.layers)}) :"
                )
                self.lbl_target_layers_hint.setStyleSheet("color: #93c5fd; font-size: 9px; font-weight: 600;")

    def _on_target_layers_mode_changed(self, _idx: int):
        if self._updating_ui:
            return
        m = self.current_mask()
        if m is None:
            return
        new_mode = str(self.cb_target_layers_mode.currentData() or "all")
        self.model.push_undo_state(f"Cible layers '{m.name}'")
        if new_mode == "specific":
            m.target_layers_mode = "specific"
            if not m.target_layers and self.model.layers:
                # Pré-sélectionner le layer routé sur la surface cible si disponible, sinon le 1er layer
                preferred = None
                if m.target_surface and m.target_surface != "Toutes les Surfaces":
                    for lyr in self.model.layers:
                        if lyr.surface_name == m.target_surface:
                            preferred = lyr.name
                            break
                m.target_layers = [preferred or self.model.layers[0].name]
            self.frame_target_layers.show()
            self._refresh_target_layers_list(m)
        else:
            m.target_layers_mode = "all"
            m.target_layers = []
            self.frame_target_layers.hide()
            self._refresh_target_layers_list(m)

        self._refresh_mask_list()
        self.gl_mask_canvas.update()
        self._updating_ui = True
        try:
            self.model.notify_masks_changed()
        finally:
            self._updating_ui = False
        from opengl_canvas import refresh_all_gl_canvases
        refresh_all_gl_canvases()

    def _on_target_layers_item_changed(self, _item: QListWidgetItem):
        if self._updating_ui:
            return
        m = self.current_mask()
        if m is None:
            return
        selected_names: List[str] = []
        for i in range(self.list_target_layers.count()):
            it = self.list_target_layers.item(i)
            if it is not None and it.checkState() == Qt.CheckState.Checked:
                name = str(it.data(Qt.ItemDataRole.UserRole) or it.text()).strip()
                if name and name not in selected_names:
                    selected_names.append(name)

        self.model.push_undo_state(f"Layers ciblés '{m.name}'")
        m.target_layers_mode = "specific"
        m.target_layers = selected_names
        if hasattr(self, "lbl_target_layers_hint"):
            if not selected_names:
                self.lbl_target_layers_hint.setText("⚠ Aucun layer coché (repli : Tous les layers)")
                self.lbl_target_layers_hint.setStyleSheet("color: #fbd38d; font-size: 9px; font-weight: 700;")
            else:
                self.lbl_target_layers_hint.setText(
                    f"Layers ciblés ({len(selected_names)}/{len(self.model.layers)}) :"
                )
                self.lbl_target_layers_hint.setStyleSheet("color: #93c5fd; font-size: 9px; font-weight: 600;")

        self._refresh_mask_list()
        self.gl_mask_canvas.update()
        self._updating_ui = True
        try:
            self.model.notify_masks_changed()
        finally:
            self._updating_ui = False
        from opengl_canvas import refresh_all_gl_canvases
        refresh_all_gl_canvases()

    def _on_layers_changed_external(self):
        if self._updating_ui:
            return
        self._refresh_mask_list()
        self._load_selected_mask_into_ui()
        self.gl_mask_canvas.update()

    def _refresh_mask_list(self):
        self._updating_ui = True
        cur_idx = max(0, self.list_masks.currentRow())
        self.list_masks.clear()
        for m in self.model.masks:
            txt, tip = self._format_mask_list_item(m)
            item = QListWidgetItem(txt)
            item.setToolTip(tip)
            self.list_masks.addItem(item)
        if 0 <= cur_idx < self.list_masks.count():
            self.list_masks.setCurrentRow(cur_idx)
        elif self.list_masks.count() > 0:
            self.list_masks.setCurrentRow(0)
        self.gl_mask_canvas.set_selected_mask_index(self.list_masks.currentRow())
        self._updating_ui = False

    def _on_mask_row_selected(self, row: int):
        if self._updating_ui:
            return
        self.gl_mask_canvas.set_selected_mask_index(row)
        self._load_selected_mask_into_ui()

    def _load_selected_mask_into_ui(self):
        m = self.current_mask()
        self._updating_ui = True
        if m is None:
            if hasattr(self, "cb_target_layers_mode"):
                self.cb_target_layers_mode.setCurrentIndex(0)
            if hasattr(self, "frame_target_layers"):
                self.frame_target_layers.hide()
            self._updating_ui = False
            return

        self.chk_mask_enabled.setChecked(m.enabled)
        self.chk_mask_locked.setChecked(m.locked)
        self.chk_inverted.setChecked(m.inverted)

        for i in range(self.cb_mask_mode.count()):
            if self.cb_mask_mode.itemData(i) == m.mask_mode:
                self.cb_mask_mode.setCurrentIndex(i)
                break

        for i in range(self.cb_shape_type.count()):
            if self.cb_shape_type.itemData(i) == m.shape_type:
                self.cb_shape_type.setCurrentIndex(i)
                break

        self.cb_target_surface.setCurrentText(m.target_surface or "Toutes les Surfaces")

        target_mode = "specific" if m.target_layers_mode == "specific" else "all"
        for i in range(self.cb_target_layers_mode.count()):
            if self.cb_target_layers_mode.itemData(i) == target_mode:
                self.cb_target_layers_mode.setCurrentIndex(i)
                break
        self.frame_target_layers.setVisible(target_mode == "specific")
        self._refresh_target_layers_list(m)

        feather_pct = int(round((m.feather / 0.25) * 100.0))
        self.sl_feather.setValue(max(0, min(100, feather_pct)))
        self.lbl_feather.setText(f"Shade / Feather (Fondu des bords) : {self.sl_feather.value()}%")

        is_circle = (m.shape_type == "circle")
        cr_pct = int(round(max(0.0, min(1.0, float(getattr(m, "corner_radius", 0.0) or 0.0))) * 100.0))
        self.sl_corner_radius.setEnabled(not is_circle)
        self.sl_corner_radius.setValue(0 if is_circle else cr_pct)
        self.lbl_corner_radius.setText(
            "Arrondi des angles (Bézier) : N/A (Ellipse)"
            if is_circle
            else f"Arrondi des angles (Bézier) : {cr_pct}%"
        )

        op_pct = int(round(m.opacity * 100.0))
        self.sl_opacity.setValue(max(0, min(100, op_pct)))
        self.lbl_opacity.setText(f"Opacité : {op_pct}%")

        self.btn_color.setStyleSheet(
            f"background-color: {m.color}; color: #ffffff; border: 1px solid #9ca3af; border-radius: 3px; padding: 3px; font-weight: bold; font-size: 10px;"
        )

        fx = m.fx_params or {}
        b_val = int(round(float(fx.get("blur", 0.0)) * 100.0))
        br_val = int(round(float(fx.get("brightness", 0.0)) * 100.0))
        c_val = int(round(float(fx.get("contrast", 1.0)) * 100.0))
        s_val = int(round(float(fx.get("saturation", 1.0)) * 100.0))
        h_val = int(round(float(fx.get("hue_shift", 0.0))))

        self.sl_fx_blur.setValue(b_val)
        self.lbl_fx_blur.setText(f"{b_val}%")
        self.sl_fx_bright.setValue(br_val)
        self.lbl_fx_bright.setText(f"{br_val:+d}%")
        self.sl_fx_contrast.setValue(c_val)
        self.lbl_fx_contrast.setText(f"{c_val}%")
        self.sl_fx_sat.setValue(s_val)
        self.lbl_fx_sat.setText(f"{s_val}%")
        self.sl_fx_hue.setValue(h_val)
        self.lbl_fx_hue.setText(f"{h_val:+d}°")

        self._sync_transform_spins_from_mask(m)
        self._updating_ui = False

    def _sync_transform_spins_from_mask(self, m: Optional[VectorMask]):
        if m is None:
            return
        if hasattr(self, "sp_mask_scale"):
            self.sp_mask_scale.blockSignals(True)
            self.sp_mask_scale.setValue(self.gl_mask_canvas.get_mask_scale_percent(m))
            self.sp_mask_scale.blockSignals(False)
        if hasattr(self, "sp_mask_rot"):
            self.sp_mask_rot.blockSignals(True)
            self.sp_mask_rot.setValue(self.gl_mask_canvas.get_mask_angle_deg(m))
            self.sp_mask_rot.blockSignals(False)

    def _on_mask_scale_committed(self):
        if self._updating_ui:
            return
        self.gl_mask_canvas.apply_mask_target_scale_percent(self.sp_mask_scale.value())

    def _on_mask_rot_committed(self):
        if self._updating_ui:
            return
        self.gl_mask_canvas.apply_mask_target_angle_deg(self.sp_mask_rot.value())

    def _on_freehand_toggled(self, checked: bool):
        if self._updating_ui:
            return
        if checked:
            mode = str(self.cb_mask_mode.currentData() or "subtractive") if self.model.masks else "subtractive"
            self.gl_mask_canvas.start_freehand_trace(mask_mode=mode)
        else:
            self.gl_mask_canvas.cancel_freehand_trace()

    def _on_canvas_freehand_state_changed(self, active: bool):
        self._updating_ui = True
        try:
            if hasattr(self, "btn_freehand_trace"):
                self.btn_freehand_trace.setChecked(bool(active))
        finally:
            self._updating_ui = False
        if not active:
            target_idx = int(self.gl_mask_canvas.selected_mask_index)
            self._refresh_mask_list()
            if self.model.masks and 0 <= target_idx < self.list_masks.count():
                self._updating_ui = True
                try:
                    self.list_masks.setCurrentRow(target_idx)
                    self.gl_mask_canvas.set_selected_mask_index(target_idx)
                finally:
                    self._updating_ui = False
            self._load_selected_mask_into_ui()

    def _on_mask_params_edited(self, *args):
        if self._updating_ui:
            return
        m = self.current_mask()
        if m is None:
            return
        m.enabled = self.chk_mask_enabled.isChecked()
        m.locked = self.chk_mask_locked.isChecked()
        m.inverted = self.chk_inverted.isChecked()
        m.mask_mode = str(self.cb_mask_mode.currentData() or "subtractive")
        m.target_surface = self.cb_target_surface.currentText() or "Toutes les Surfaces"

        f_pct = self.sl_feather.value()
        m.feather = round((f_pct / 100.0) * 0.25, 4)
        self.lbl_feather.setText(f"Shade / Feather (Fondu des bords) : {f_pct}%")

        if m.shape_type != "circle":
            cr_pct = self.sl_corner_radius.value()
            m.corner_radius = round(cr_pct / 100.0, 4)
            self.lbl_corner_radius.setText(f"Arrondi des angles (Bézier) : {cr_pct}%")

        op_pct = self.sl_opacity.value()
        m.opacity = round(op_pct / 100.0, 3)
        self.lbl_opacity.setText(f"Opacité : {op_pct}%")

        b_val = self.sl_fx_blur.value()
        br_val = self.sl_fx_bright.value()
        c_val = self.sl_fx_contrast.value()
        s_val = self.sl_fx_sat.value()
        h_val = self.sl_fx_hue.value()

        self.lbl_fx_blur.setText(f"{b_val}%")
        self.lbl_fx_bright.setText(f"{br_val:+d}%")
        self.lbl_fx_contrast.setText(f"{c_val}%")
        self.lbl_fx_sat.setText(f"{s_val}%")
        self.lbl_fx_hue.setText(f"{h_val:+d}°")

        m.fx_params = {
            "blur": round(b_val / 100.0, 3),
            "brightness": round(br_val / 100.0, 3),
            "contrast": round(c_val / 100.0, 3),
            "saturation": round(s_val / 100.0, 3),
            "hue_shift": float(h_val),
        }
        self._refresh_mask_list()
        self.gl_mask_canvas.update()
        self._updating_ui = True
        try:
            self.model.notify_masks_changed()
        finally:
            self._updating_ui = False
        from opengl_canvas import refresh_all_gl_canvases
        refresh_all_gl_canvases()

    def _on_shape_combo_activated(self, idx: int):
        m = self.current_mask()
        if m is None:
            return
        new_shape = str(self.cb_shape_type.currentData() or "rectangle")
        if new_shape != m.shape_type:
            self.model.push_undo_state(f"Forme Masque '{m.name}'")
            m.set_shape_type(new_shape)
            self._refresh_mask_list()
            self._load_selected_mask_into_ui()
            self.gl_mask_canvas.update()
            self._updating_ui = True
            try:
                self.model.notify_masks_changed()
            finally:
                self._updating_ui = False
            from opengl_canvas import refresh_all_gl_canvases
            refresh_all_gl_canvases()

    def _pick_mask_color(self):
        m = self.current_mask()
        if m is None:
            return
        col = QColorDialog.getColor(QColor(m.color), self, "Choisir la couleur du masque")
        if col.isValid():
            self.model.push_undo_state(f"Couleur Masque '{m.name}'")
            m.color = col.name()
            if m.mask_mode == "subtractive" and m.color.lower() != "#000000":
                m.mask_mode = "additive"
            self._load_selected_mask_into_ui()
            self._refresh_mask_list()
            self.gl_mask_canvas.update()
            self._updating_ui = True
            try:
                self.model.notify_masks_changed()
            finally:
                self._updating_ui = False
            from opengl_canvas import refresh_all_gl_canvases
            refresh_all_gl_canvases()

    def _reset_fx_params(self):
        m = self.current_mask()
        if m is None:
            return
        self.model.push_undo_state(f"Réinitialisation FX '{m.name}'")
        m.fx_params = {
            "blur": 0.0,
            "brightness": 0.0,
            "contrast": 1.0,
            "saturation": 1.0,
            "hue_shift": 0.0,
        }
        self._load_selected_mask_into_ui()
        self.gl_mask_canvas.update()
        self._updating_ui = True
        try:
            self.model.notify_masks_changed()
        finally:
            self._updating_ui = False
        from opengl_canvas import refresh_all_gl_canvases
        refresh_all_gl_canvases()

    def _action_create_mask(self, shape_type: str):
        if self.gl_mask_canvas.is_freehand_active():
            self.gl_mask_canvas.cancel_freehand_trace()
        mode = str(self.cb_mask_mode.currentData() or "subtractive") if self.model.masks else "subtractive"
        self.model.add_mask(shape_type=shape_type, mask_mode=mode)
        self._refresh_mask_list()
        self.list_masks.setCurrentRow(len(self.model.masks) - 1)
        self._load_selected_mask_into_ui()
        self.gl_mask_canvas.update()
        from opengl_canvas import refresh_all_gl_canvases
        refresh_all_gl_canvases()

    def _action_rename_mask(self):
        m = self.current_mask()
        if m is None:
            return
        new_name, ok = QInputDialog.getText(self, "Renommer le Masque", "Nom du masque :", text=m.name)
        if ok and new_name.strip():
            self.model.push_undo_state(f"Renommage Masque '{m.name}'")
            m.name = new_name.strip()
            self._refresh_mask_list()
            self._updating_ui = True
            try:
                self.model.notify_masks_changed()
            finally:
                self._updating_ui = False

    def _action_delete_mask(self):
        row = self.list_masks.currentRow()
        if 0 <= row < len(self.model.masks):
            self.model.remove_mask(row)
            self._refresh_mask_list()
            self._load_selected_mask_into_ui()
            self.gl_mask_canvas.update()
            from opengl_canvas import refresh_all_gl_canvases
            refresh_all_gl_canvases()

    def _action_duplicate_mask(self):
        row = self.list_masks.currentRow()
        if 0 <= row < len(self.model.masks):
            dup = self.model.duplicate_mask(row)
            if dup is not None:
                self._refresh_mask_list()
                new_idx = min(len(self.model.masks) - 1, row + 1)
                self.list_masks.setCurrentRow(new_idx)
                self.gl_mask_canvas.set_selected_mask_index(new_idx)
                self._load_selected_mask_into_ui()
                self.gl_mask_canvas.update()
                from opengl_canvas import refresh_all_gl_canvases
                refresh_all_gl_canvases()

    def _on_mask_list_context_menu(self, pos):
        item = self.list_masks.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            self.list_masks.setCurrentItem(item)
            act_ren = menu.addAction("Renommer le Masque\tF2")
            act_ren.triggered.connect(self._action_rename_mask)

            act_dup = menu.addAction("Dupliquer le Masque\tCtrl+D")
            act_dup.triggered.connect(self._action_duplicate_mask)

            menu.addSeparator()
            act_del = menu.addAction("Supprimer le Masque\tSuppr")
            act_del.triggered.connect(self._action_delete_mask)
        else:
            act_add = menu.addAction("+ Nouveau Masque Rectangle")
            act_add.triggered.connect(lambda: self._action_create_mask("rectangle"))
        menu.exec(self.list_masks.viewport().mapToGlobal(pos))

    def _on_canvas_mask_dragged(self):
        m = self.current_mask()
        self._sync_transform_spins_from_mask(m)
        if self.list_masks.count() != len(self.model.masks):
            self._refresh_mask_list()
            if self.model.masks and 0 <= self.gl_mask_canvas.selected_mask_index < self.list_masks.count():
                self._updating_ui = True
                self.list_masks.setCurrentRow(self.gl_mask_canvas.selected_mask_index)
                self._updating_ui = False
        elif m is not None:
            row = self.list_masks.currentRow()
            item = self.list_masks.item(row) if 0 <= row < self.list_masks.count() else None
            if item is not None:
                new_lbl, new_tip = self._format_mask_list_item(m)
                if item.text() != new_lbl:
                    item.setText(new_lbl)
                if item.toolTip() != new_tip:
                    item.setToolTip(new_tip)

    def _on_masks_changed_external(self):
        if not self._updating_ui:
            self._refresh_mask_list()
            self._load_selected_mask_into_ui()
            self.gl_mask_canvas.update()
            from opengl_canvas import refresh_all_gl_canvases
            refresh_all_gl_canvases()

    def eventFilter(self, watched, event):
        if watched in (self.list_masks, self.list_masks.viewport()) and event.type() == QEvent.Type.Wheel:
            hbar = self.list_masks.horizontalScrollBar()
            vbar = self.list_masks.verticalScrollBar()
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
        return super().eventFilter(watched, event)

    def _on_project_reloaded(self):
        self._refresh_target_surfaces_combo()
        self._refresh_mask_list()
        self._load_selected_mask_into_ui()
        self.gl_mask_canvas.update()


class MaskEditorDialog(QDialog):
    """Fenêtre dédiée 'Éditeur de Masques Vectoriels & Effets Localisés (OpenGL) — QStack'."""

    def __init__(self, model: ProjectModel, engine=None, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("🎭 Éditeur de Masques Vectoriels & Effets Localisés (OpenGL) — QStack")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(1180, 700)
        self.setMinimumSize(940, 540)
        self.setStyleSheet("background-color: #16181c; color: #e5e7eb;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.editor_widget = MaskEditorWidget(model, engine, self, compact=False)
        layout.addWidget(self.editor_widget)

    def done(self, result: int):
        if hasattr(self, "editor_widget") and self.editor_widget is not None:
            self.editor_widget.cleanup_resources()
        super().done(result)

    def closeEvent(self, event):
        if hasattr(self, "editor_widget") and self.editor_widget is not None:
            self.editor_widget.cleanup_resources()
        super().closeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.editor_widget.gl_mask_canvas.setFocus()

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
        canvas = self.editor_widget.gl_mask_canvas

        # Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z directement lorsque la fenêtre de masquage a le focus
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
                    self.editor_widget._action_duplicate_mask()
                    event.accept()
                    return

        # Commandes clavier prioritaires pendant un Tracé libre (Entrée valide, Échap annule, Retour retire un point)
        if canvas.is_freehand_active():
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                canvas.finish_freehand_trace()
                event.accept()
                return
            if key == Qt.Key.Key_Escape:
                canvas.cancel_freehand_trace()
                event.accept()
                return
            if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
                canvas.undo_last_freehand_point()
                event.accept()
                return

        # Mode "Main" (Espace + glisser) hors édition texte/spinbox
        if key == Qt.Key.Key_Space and not self._is_text_or_numeric_focus(fw):
            if not event.isAutoRepeat():
                canvas.set_space_pan_active(True)
            event.accept()
            return

        # Déplacement fin du masque au clavier (Flèches = 1 px, Maj + Flèches = 10 px)
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            if not self._is_text_or_numeric_focus(fw):
                if fw is self.editor_widget.list_masks and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                    super().keyPressEvent(event)
                    return
                step = 10 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1
                dx = -step if key == Qt.Key.Key_Left else (step if key == Qt.Key.Key_Right else 0)
                dy = -step if key == Qt.Key.Key_Up else (step if key == Qt.Key.Key_Down else 0)
                canvas.translate_mask_delta_px(dx, dy, record_undo=False)
                event.accept()
                return

        # F2 sur la liste des masques renomme le masque sélectionné
        if key == Qt.Key.Key_F2 and fw is self.editor_widget.list_masks:
            self.editor_widget._action_rename_mask()
            event.accept()
            return

        # Suppr sur la liste des masques supprime le masque sélectionné (annulable via Ctrl+Z)
        if key == Qt.Key.Key_Delete and fw is self.editor_widget.list_masks:
            self.editor_widget._action_delete_mask()
            event.accept()
            return

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.editor_widget.gl_mask_canvas.set_space_pan_active(False)
            event.accept()
            return
        super().keyReleaseEvent(event)
