# -*- coding: utf-8 -*-
"""
QStack — Générateur de Fonds Visuels (Couleur unie, Dégradés géométriques & Textures)
Permet de générer des fonds haute définition (1920x1080, 3840x2160...) enregistrés dans le
sous-dossier 'Fonds' du projet pour garantir la portabilité du fichier .qst, ainsi qu'un fond
noir #000000 prêt à l'emploi pour les Cues de transition.
"""

import math
import os
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from models import ProjectModel


# ==============================================================================
# STOCKAGE PORTABLE DES FONDS GÉNÉRÉS ("Fonds/")
# ==============================================================================
def get_backgrounds_dir(model: ProjectModel, ensure_exists: bool = True) -> str:
    """Retourne le sous-dossier 'Fonds' à côté du projet actif (ou dans le dossier projets configuré)."""
    base = ""
    if getattr(model, "project_path", ""):
        parent = os.path.dirname(os.path.abspath(model.project_path))
        if parent and os.path.isdir(parent):
            base = parent
    if not base:
        base = model.get_projects_save_dir(ensure_exists=ensure_exists)
    fonds_dir = os.path.join(base, "Fonds")
    if ensure_exists:
        try:
            os.makedirs(fonds_dir, exist_ok=True)
        except Exception:
            fonds_dir = os.path.join(model.base_dir, "Fonds")
            os.makedirs(fonds_dir, exist_ok=True)
    return os.path.normpath(fonds_dir)


def _sanitize_filename_stem(raw_name: str, fallback: str = "Fond") -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in ("-", "_", " ")) else "_" for ch in (raw_name or "")).strip()
    cleaned = "_".join(cleaned.split())
    return cleaned or fallback


def ensure_black_background_file(model: ProjectModel, width: int = 1920, height: int = 1080) -> str:
    """Garantit l'existence d'un fond noir #000000 dans le sous-dossier 'Fonds' du projet
    et l'ajoute au Média Bin s'il n'y figure pas encore."""
    fonds_dir = get_backgrounds_dir(model, ensure_exists=True)
    target_path = os.path.normpath(os.path.join(fonds_dir, f"Noir_000000_{width}x{height}.png"))
    if not os.path.isfile(target_path):
        img = QImage(width, height, QImage.Format.Format_RGB888)
        img.fill(QColor("#000000"))
        img.save(target_path, "PNG")
    model.add_to_media_bin(target_path, emit_signal=True)
    return target_path


# ==============================================================================
# MOTEUR DE RENDU VECTORISÉ NUMPY (COULEUR UNIE, DÉGRADÉS & TEXTURES)
# ==============================================================================
def _hex_to_rgb_array(hex_color: str) -> np.ndarray:
    c = QColor(hex_color or "#000000")
    if not c.isValid():
        c = QColor("#000000")
    return np.array([float(c.red()), float(c.green()), float(c.blue())], dtype=np.float32)


def render_background_qimage(config: Dict[str, Any], width: int, height: int) -> QImage:
    """Génère une QImage RGB888 haute netteté selon la configuration de fond demandée :
    - fill_type : 'solid' | 'gradient'
    - color1, color2, color3 : couleurs hex
    - use_mid_stop : bool (dégradé 3 stops si True, 2 stops sinon)
    - mid_pos : float [0.1..0.9]
    - geometry : 'linear' | 'radial' | 'square' | 'diamond' | 'triangle' | 'cone'
    - angle : float [0..360] (degrés)
    - vignette, grain, grid : int [0..100]
    """
    w = max(8, int(width))
    h = max(8, int(height))

    fill_type = str(config.get("fill_type", "solid"))
    c1 = _hex_to_rgb_array(str(config.get("color1", "#000000")))
    c2 = _hex_to_rgb_array(str(config.get("color2", "#1E3A8A")))
    c3 = _hex_to_rgb_array(str(config.get("color3", "#0F172A")))
    use_mid = bool(config.get("use_mid_stop", False))
    mid_pos = max(0.1, min(0.9, float(config.get("mid_pos", 0.5))))
    geometry = str(config.get("geometry", "linear"))
    angle_deg = float(config.get("angle", 90.0)) % 360.0
    vignette = max(0, min(100, int(config.get("vignette", 0))))
    grain = max(0, min(100, int(config.get("grain", 0))))
    grid = max(0, min(100, int(config.get("grid", 0))))

    # Optimisation directe pour couleur unie sans effets
    if fill_type == "solid" and vignette == 0 and grain == 0 and grid == 0:
        img = QImage(w, h, QImage.Format.Format_RGB888)
        img.fill(QColor(str(config.get("color1", "#000000"))))
        return img

    xs = np.linspace(0.0, 1.0, w, dtype=np.float32)
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    gx, gy = np.meshgrid(xs, ys)

    if fill_type == "solid":
        rgb = np.empty((h, w, 3), dtype=np.float32)
        rgb[..., 0] = c1[0]
        rgb[..., 1] = c1[1]
        rgb[..., 2] = c1[2]
    else:
        aspect = float(w) / float(h)
        cx = (gx - 0.5) * 2.0 * aspect
        cy = (gy - 0.5) * 2.0
        rad = math.radians(angle_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)

        if geometry == "linear":
            half_span = max(0.5, 0.5 * (abs(cos_a) + abs(sin_a)))
            t = ((gx - 0.5) * cos_a + (gy - 0.5) * sin_a) / (2.0 * half_span) + 0.5
        elif geometry == "radial":
            max_r = math.hypot(aspect, 1.0)
            t = np.sqrt(cx * cx + cy * cy) / max_r
        elif geometry == "square":
            rx = cx * cos_a + cy * sin_a
            ry = -cx * sin_a + cy * cos_a
            t = np.maximum(np.abs(rx), np.abs(ry)) / max(aspect, 1.0)
        elif geometry == "diamond":
            rx = cx * cos_a + cy * sin_a
            ry = -cx * sin_a + cy * cos_a
            t = (np.abs(rx) + np.abs(ry)) / (aspect + 1.0)
        elif geometry == "triangle":
            rx = cx * cos_a + cy * sin_a
            ry = -cx * sin_a + cy * cos_a
            d1 = -ry
            d2 = 0.8660254 * rx + 0.5 * ry
            d3 = -0.8660254 * rx + 0.5 * ry
            tri = np.maximum(np.maximum(d1, d2), d3)
            t = tri / max(aspect * 0.866, 1.0)
        elif geometry == "cone":
            rx = cx * cos_a + cy * sin_a
            ry = -cx * sin_a + cy * cos_a
            t = np.abs(np.arctan2(ry, rx)) / math.pi
        else:
            t = gy

        t = np.clip(t, 0.0, 1.0)
        if use_mid:
            t1 = np.clip(t / mid_pos, 0.0, 1.0)[..., None]
            t2 = np.clip((t - mid_pos) / (1.0 - mid_pos), 0.0, 1.0)[..., None]
            seg1 = c1 * (1.0 - t1) + c2 * t1
            seg2 = c2 * (1.0 - t2) + c3 * t2
            rgb = np.where((t <= mid_pos)[..., None], seg1, seg2)
        else:
            t3 = t[..., None]
            rgb = c1 * (1.0 - t3) + c3 * t3

    # 1. Vignettage doux
    if vignette > 0:
        vr = np.sqrt(((gx - 0.5) * 2.0) ** 2 + ((gy - 0.5) * 2.0) ** 2)
        vt = np.clip((vr - 0.42) / 0.98, 0.0, 1.0)
        vsmooth = vt * vt * (3.0 - 2.0 * vt)
        v_factor = 1.0 - (vignette / 100.0) * 0.88 * vsmooth
        rgb *= v_factor[..., None]

    # 2. Trame / Grille fine proportionnelle à la résolution
    if grid > 0:
        cell = max(12.0, w / 32.0)
        line_w = max(1.0, w / 1280.0)
        px_x = np.arange(w, dtype=np.float32)[None, :]
        px_y = np.arange(h, dtype=np.float32)[:, None]
        mx = px_x % cell
        my = px_y % cell
        dx = np.minimum(mx, cell - mx)
        dy = np.minimum(my, cell - my)
        g_mask = np.maximum(
            np.clip(1.0 - dx / line_w, 0.0, 1.0),
            np.clip(1.0 - dy / line_w, 0.0, 1.0),
        )
        mean_luma = float(np.mean(rgb))
        line_rgb = np.array([22.0, 26.0, 34.0], dtype=np.float32) if mean_luma > 150.0 else np.array([224.0, 236.0, 250.0], dtype=np.float32)
        alpha = ((grid / 100.0) * 0.48 * g_mask)[..., None]
        rgb = rgb * (1.0 - alpha) + line_rgb * alpha

    # 3. Grain / Bruit subtil déterministe
    if grain > 0:
        rng = np.random.default_rng(1337)
        sigma = (grain / 100.0) * 22.0
        noise = rng.normal(0.0, sigma, size=(h, w, 1)).astype(np.float32)
        rgb = rgb + noise

    out_u8 = np.ascontiguousarray(np.clip(rgb, 0.0, 255.0), dtype=np.uint8)
    qimg = QImage(out_u8.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
    return qimg.copy()


def save_generated_background(
    model: ProjectModel,
    name: str,
    config: Dict[str, Any],
    width: int,
    height: int,
) -> str:
    """Génère le fond en haute définition, l'enregistre dans 'Fonds/' et l'ajoute au Média Bin."""
    fonds_dir = get_backgrounds_dir(model, ensure_exists=True)
    stem = _sanitize_filename_stem(name, fallback="Fond_QStack")
    target_path = os.path.join(fonds_dir, f"{stem}.png")
    if os.path.exists(target_path):
        idx = 1
        while os.path.exists(os.path.join(fonds_dir, f"{stem}_{idx:02d}.png")):
            idx += 1
        target_path = os.path.join(fonds_dir, f"{stem}_{idx:02d}.png")

    img = render_background_qimage(config, width, height)
    if not img.save(target_path, "PNG"):
        raise OSError(f"Impossible d'enregistrer le fichier image : {target_path}")

    norm_path = os.path.normpath(target_path)
    model.add_to_media_bin(norm_path, emit_signal=True)
    model.log(f"🎨 Fond généré et ajouté au Média Bin : {os.path.basename(norm_path)} ({width}×{height})")
    return norm_path


# ==============================================================================
# WIDGET D'APERÇU 16:9 TEMPS RÉEL
# ==============================================================================
class BackgroundPreviewCanvas(QWidget):
    """Aperçu proportionnel 16:9 temps réel du fond généré."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image: Optional[QImage] = None
        self._badge_text: str = "1920 × 1080"
        self.setMinimumSize(360, 206)

    def set_preview_image(self, img: QImage, badge_text: str = ""):
        self._image = img
        if badge_text:
            self._badge_text = badge_text
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        painter.fillRect(self.rect(), QColor("#14161B"))
        avail_w = max(1, self.width() - 12)
        avail_h = max(1, self.height() - 12)
        target_ratio = 16.0 / 9.0
        if avail_w / float(avail_h) >= target_ratio:
            dh = float(avail_h)
            dw = dh * target_ratio
        else:
            dw = float(avail_w)
            dh = dw / target_ratio
        rx = (self.width() - dw) * 0.5
        ry = (self.height() - dh) * 0.5
        dst = QRectF(rx, ry, dw, dh)

        if self._image is not None and not self._image.isNull():
            painter.drawImage(dst, self._image)
        else:
            painter.fillRect(dst, QColor("#000000"))

        painter.setPen(QPen(QColor(255, 255, 255, 45), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(dst)

        if self._badge_text:
            badge_r = QRectF(dst.left() + 8.0, dst.bottom() - 26.0, min(dst.width() - 16.0, 210.0), 20.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(15, 23, 42, 195)))
            painter.drawRoundedRect(badge_r, 5.0, 5.0)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#E2E8F0"))
            painter.drawText(badge_r.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._badge_text)


# ==============================================================================
# DIALOGUE COMPACT : GÉNÉRATEUR DE FONDS (MÉDIA BIN)
# ==============================================================================
class BackgroundGeneratorDialog(QDialog):
    """Dialogue compact style Millumin permettant de générer un fond uni, un dégradé géométrique
    (Linéaire, Radial, Carré, Losange, Triangle, Cône) et des textures (Vignettage, Grain, Trame)."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.generated_path: Optional[str] = None
        self._updating = False

        self._color1 = "#0B2D6B"
        self._color2 = "#2A4365"
        self._color3 = "#090D16"

        self.setWindowTitle("Générateur de Fonds & Dégradés — QStack")
        self.resize(780, 515)
        self.setMinimumSize(700, 470)
        self.setStyleSheet("""
            QDialog {
                background-color: #1B1D23;
                color: #F1F5F9;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QLabel { color: #CBD5E1; font-size: 11px; }
            QLineEdit, QComboBox, QSpinBox {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 7px;
                padding: 4px 8px;
                min-height: 22px;
            }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
                border-color: #90CDF4;
            }
            QFrame#GenCard {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
            QPushButton {
                background-color: #2B2F3A;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 7px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #363C4D;
                border-color: rgba(144, 205, 244, 0.50);
            }
            QCheckBox { color: #E2E8F0; font-size: 11px; font-weight: 600; spacing: 6px; }
        """)

        self._build_ui()
        self._sync_controls_visibility()
        self._update_preview()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # En-tête
        hdr = QHBoxLayout()
        lbl_h = QLabel("Générateur de Fonds Visuels (Couleur unie, Dégradés & Textures)", self)
        lbl_h.setStyleSheet("font-size: 14px; font-weight: 700; color: #90CDF4;")
        hdr.addWidget(lbl_h)
        hdr.addStretch()
        lbl_dir = QLabel(f"Dossier : {get_backgrounds_dir(self.model, ensure_exists=False)}", self)
        lbl_dir.setStyleSheet("font-size: 10px; color: #64748B;")
        hdr.addWidget(lbl_dir)
        root.addLayout(hdr)

        body = QHBoxLayout()
        body.setSpacing(12)

        # ------------------------------------------------------------------
        # COLONNE GAUCHE : Aperçu temps réel 16:9 + Raccourcis rapides
        # ------------------------------------------------------------------
        left_col = QVBoxLayout()
        left_col.setSpacing(8)

        preview_card = QFrame(self)
        preview_card.setObjectName("GenCard")
        pv_lay = QVBoxLayout(preview_card)
        pv_lay.setContentsMargins(8, 8, 8, 8)
        pv_lay.setSpacing(6)

        lbl_pv = QLabel("APERÇU TEMPS RÉEL (16:9)", preview_card)
        lbl_pv.setStyleSheet("font-size: 10px; font-weight: 700; color: #94A3B8; letter-spacing: 0.5px;")
        pv_lay.addWidget(lbl_pv)

        self.preview_canvas = BackgroundPreviewCanvas(preview_card)
        pv_lay.addWidget(self.preview_canvas, 1)

        # Raccourcis rapides (Couleurs unies & Dégradés scène)
        lbl_pre = QLabel("Préréglages rapides :", preview_card)
        lbl_pre.setStyleSheet("font-size: 10px; color: #94A3B8;")
        pv_lay.addWidget(lbl_pre)

        presets_grid = QGridLayout()
        presets_grid.setSpacing(5)
        presets = [
            ("Noir #000",     "#000000", lambda: self._apply_preset("Noir", "solid", "#000000", "#000000", "#000000", False, "linear", 90, 0, 0, 0)),
            ("Blanc #FFF",    "#FFFFFF", lambda: self._apply_preset("Blanc", "solid", "#FFFFFF", "#FFFFFF", "#FFFFFF", False, "linear", 90, 0, 0, 0)),
            ("Bleu Cyclo",    "#0B2D6B", lambda: self._apply_preset("Bleu_Cyclo", "solid", "#0B2D6B", "#0B2D6B", "#0B2D6B", False, "linear", 90, 18, 0, 0)),
            ("Nuit Cyclo",    "#1E3A8A", lambda: self._apply_preset("Cyclo_Nuit", "gradient", "#061126", "#13346D", "#1E4D8C", True, "linear", 90, 22, 6, 0)),
            ("Halo Scène",    "#3B82F6", lambda: self._apply_preset("Halo_Scene", "gradient", "#3B82F6", "#1D4ED8", "#070B14", True, "radial", 0, 25, 8, 0)),
            ("Ambre Soir",    "#D97706", lambda: self._apply_preset("Ambre_Soir", "gradient", "#1A0B1E", "#9A3412", "#F59E0B", True, "linear", 270, 20, 6, 0)),
        ]
        for idx, (label, dot_hex, fn) in enumerate(presets):
            btn = QPushButton(label, preview_card)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #2B2F3A;
                    color: #E2E8F0;
                    border: 1px solid rgba(255, 255, 255, 0.10);
                    border-left: 5px solid {dot_hex};
                    border-radius: 7px;
                    padding: 4px 8px;
                    font-size: 10px;
                    text-align: left;
                }}
                QPushButton:hover {{
                    background-color: #363C4D;
                    border-color: #90CDF4;
                    border-left: 5px solid {dot_hex};
                }}
            """)
            btn.clicked.connect(fn)
            presets_grid.addWidget(btn, idx // 3, idx % 3)
        pv_lay.addLayout(presets_grid)

        left_col.addWidget(preview_card, 1)
        body.addLayout(left_col, 11)

        # ------------------------------------------------------------------
        # COLONNE DROITE : Paramètres (Nom, Résolution, Remplissage, Géométrie, Effets)
        # ------------------------------------------------------------------
        right_card = QFrame(self)
        right_card.setObjectName("GenCard")
        right_card.setFixedWidth(340)
        rc_lay = QVBoxLayout(right_card)
        rc_lay.setContentsMargins(12, 10, 12, 10)
        rc_lay.setSpacing(8)

        # 1. Nom & Résolution
        form_top = QFormLayout()
        form_top.setSpacing(6)
        self.ed_name = QLineEdit("Fond_Cyclo", right_card)
        self.ed_name.setPlaceholderText("Nom du fichier image...")
        form_top.addRow("Nom :", self.ed_name)

        self.cb_res = QComboBox(right_card)
        self.cb_res.addItem("1920 × 1080 (Full HD 16:9)", (1920, 1080))
        self.cb_res.addItem("3840 × 2160 (4K UHD 16:9)", (3840, 2160))
        self.cb_res.addItem("2560 × 1440 (QHD 16:9)", (2560, 1440))
        self.cb_res.addItem("1280 × 720 (HD 16:9)", (1280, 720))
        self.cb_res.currentIndexChanged.connect(self._update_preview)
        form_top.addRow("Résolution :", self.cb_res)

        self.cb_fill_type = QComboBox(right_card)
        self.cb_fill_type.addItem("Dégradé multi-couleurs", "gradient")
        self.cb_fill_type.addItem("Couleur unie", "solid")
        self.cb_fill_type.currentIndexChanged.connect(self._on_fill_type_changed)
        form_top.addRow("Remplissage :", self.cb_fill_type)
        rc_lay.addLayout(form_top)

        # 2. Couleurs (1 à 3 stops + bouton inverser)
        col_row = QHBoxLayout()
        col_row.setSpacing(6)
        self.btn_col1 = QPushButton("Couleur 1", right_card)
        self.btn_col1.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_col1.clicked.connect(lambda: self._pick_color(1))

        self.btn_col2 = QPushButton("Milieu", right_card)
        self.btn_col2.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_col2.clicked.connect(lambda: self._pick_color(2))

        self.btn_col3 = QPushButton("Couleur 2", right_card)
        self.btn_col3.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_col3.clicked.connect(lambda: self._pick_color(3))

        self.btn_swap = QPushButton("⇄", right_card)
        self.btn_swap.setFixedWidth(30)
        self.btn_swap.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_swap.setToolTip("Inverser les couleurs du dégradé")
        self.btn_swap.clicked.connect(self._swap_colors)

        col_row.addWidget(self.btn_col1, 1)
        col_row.addWidget(self.btn_col2, 1)
        col_row.addWidget(self.btn_col3, 1)
        col_row.addWidget(self.btn_swap)
        rc_lay.addLayout(col_row)

        self.chk_mid_stop = QCheckBox("Activer un 3ᵉ point couleur intermédiaire", right_card)
        self.chk_mid_stop.setChecked(False)
        self.chk_mid_stop.toggled.connect(self._on_mid_stop_toggled)
        rc_lay.addWidget(self.chk_mid_stop)

        # 3. Géométrie & Direction du dégradé
        self.grad_group = QWidget(right_card)
        gg_lay = QVBoxLayout(self.grad_group)
        gg_lay.setContentsMargins(0, 2, 0, 2)
        gg_lay.setSpacing(6)

        geo_form = QFormLayout()
        geo_form.setSpacing(6)
        self.cb_geometry = QComboBox(self.grad_group)
        self.cb_geometry.addItem("Linéaire (Direction / Angle)", "linear")
        self.cb_geometry.addItem("Radial (Cercle depuis le centre)", "radial")
        self.cb_geometry.addItem("Carré (Concentrique)", "square")
        self.cb_geometry.addItem("Losange (Diamant)", "diamond")
        self.cb_geometry.addItem("Triangle (Géométrique)", "triangle")
        self.cb_geometry.addItem("Cône (Balayage angulaire)", "cone")
        self.cb_geometry.currentIndexChanged.connect(self._on_geometry_changed)
        geo_form.addRow("Géométrie :", self.cb_geometry)
        gg_lay.addLayout(geo_form)

        # Raccourcis de direction + angle libre
        dir_row = QHBoxLayout()
        dir_row.setSpacing(4)
        for lbl_d, deg, tip_d in [
            ("↓", 90, "Haut → Bas (90°)"),
            ("↑", 270, "Bas → Haut (270°)"),
            ("→", 0, "Gauche → Droite (0°)"),
            ("↘", 45, "Diagonale ↘ (45°)"),
            ("↗", 315, "Diagonale ↗ (315°)"),
        ]:
            b_dir = QPushButton(lbl_d, self.grad_group)
            b_dir.setFixedSize(28, 24)
            b_dir.setCursor(Qt.CursorShape.PointingHandCursor)
            b_dir.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b_dir.setToolTip(tip_d)
            b_dir.clicked.connect(lambda checked=False, a=deg: self._set_angle(a))
            dir_row.addWidget(b_dir)

        self.sp_angle = QSpinBox(self.grad_group)
        self.sp_angle.setRange(0, 359)
        self.sp_angle.setSuffix("°")
        self.sp_angle.setValue(90)
        self.sp_angle.setFixedWidth(66)
        self.sp_angle.setToolTip("Angle d'orientation du dégradé (0° à 359°)")
        self.sp_angle.valueChanged.connect(self._on_angle_spin_changed)
        dir_row.addStretch()
        dir_row.addWidget(QLabel("Angle :", self.grad_group))
        dir_row.addWidget(self.sp_angle)
        gg_lay.addLayout(dir_row)

        self.sl_angle = QSlider(Qt.Orientation.Horizontal, self.grad_group)
        self.sl_angle.setRange(0, 359)
        self.sl_angle.setValue(90)
        self.sl_angle.valueChanged.connect(self._on_angle_slider_changed)
        gg_lay.addWidget(self.sl_angle)

        rc_lay.addWidget(self.grad_group)

        # 4. Effets & Textures optionnels
        lbl_fx = QLabel("EFFETS & TEXTURES OPTIONNELS", right_card)
        lbl_fx.setStyleSheet("font-size: 10px; font-weight: 700; color: #94A3B8; letter-spacing: 0.5px; margin-top: 4px;")
        rc_lay.addWidget(lbl_fx)

        fx_grid = QGridLayout()
        fx_grid.setVerticalSpacing(5)
        fx_grid.setHorizontalSpacing(6)
        self.sl_vignette, self.lbl_vignette = self._add_fx_row(fx_grid, 0, "Vignettage doux", 0)
        self.sl_grain, self.lbl_grain = self._add_fx_row(fx_grid, 1, "Grain / Bruit", 0)
        self.sl_grid, self.lbl_grid = self._add_fx_row(fx_grid, 2, "Trame / Grille", 0)
        rc_lay.addLayout(fx_grid)

        rc_lay.addStretch()
        body.addWidget(right_card)
        root.addLayout(body, 1)

        # Pied de dialogue
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch()

        btn_cancel = QPushButton("Annuler", self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)

        self.btn_generate = QPushButton("Générer et ajouter au Média Bin", self)
        self.btn_generate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_generate.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid #68D391;
                border-radius: 8px;
                padding: 6px 16px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #2A684B; border-color: #9AE6B4; }
        """)
        self.btn_generate.clicked.connect(self._on_accept_generate)

        footer.addWidget(btn_cancel)
        footer.addWidget(self.btn_generate)
        root.addLayout(footer)

        self._refresh_color_buttons()

    def _add_fx_row(self, grid: QGridLayout, row: int, title: str, initial: int) -> Tuple[QSlider, QLabel]:
        lbl = QLabel(f"{title} :", self)
        sl = QSlider(Qt.Orientation.Horizontal, self)
        sl.setRange(0, 100)
        sl.setValue(initial)
        val_lbl = QLabel(f"{initial}%", self)
        val_lbl.setFixedWidth(34)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val_lbl.setStyleSheet("color: #90CDF4; font-weight: 700; font-size: 11px;")
        sl.valueChanged.connect(lambda v, vl=val_lbl: (vl.setText(f"{v}%"), self._update_preview()))
        grid.addWidget(lbl, row, 0)
        grid.addWidget(sl, row, 1)
        grid.addWidget(val_lbl, row, 2)
        return sl, val_lbl

    @staticmethod
    def _swatch_button_style(hex_color: str) -> str:
        c = QColor(hex_color)
        luma = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
        fg = "#0F172A" if luma > 145 else "#F8FAFC"
        return (
            f"QPushButton {{ background-color: {hex_color}; color: {fg}; "
            f"border: 1px solid rgba(255, 255, 255, 0.30); border-radius: 7px; padding: 4px 6px; font-weight: 700; }}"
            f"QPushButton:hover {{ border-color: #90CDF4; }}"
        )

    def _refresh_color_buttons(self):
        is_solid = self.cb_fill_type.currentData() == "solid"
        self.btn_col1.setText("Couleur" if is_solid else "Début")
        self.btn_col1.setStyleSheet(self._swatch_button_style(self._color1))
        self.btn_col2.setStyleSheet(self._swatch_button_style(self._color2))
        self.btn_col3.setText("Fin")
        self.btn_col3.setStyleSheet(self._swatch_button_style(self._color3))

    def _sync_controls_visibility(self):
        is_grad = self.cb_fill_type.currentData() == "gradient"
        use_mid = is_grad and self.chk_mid_stop.isChecked()
        self.btn_col2.setVisible(use_mid)
        self.btn_col3.setVisible(is_grad)
        self.btn_swap.setVisible(is_grad)
        self.chk_mid_stop.setVisible(is_grad)
        self.grad_group.setVisible(is_grad)
        geo = str(self.cb_geometry.currentData() or "linear")
        angle_relevant = is_grad and geo != "radial"
        self.sp_angle.setEnabled(angle_relevant)
        self.sl_angle.setEnabled(angle_relevant)
        self._refresh_color_buttons()

    def _on_fill_type_changed(self):
        self._sync_controls_visibility()
        self._update_preview()

    def _on_mid_stop_toggled(self):
        self._sync_controls_visibility()
        self._update_preview()

    def _on_geometry_changed(self):
        self._sync_controls_visibility()
        self._update_preview()

    def _set_angle(self, deg: int):
        self._updating = True
        self.sp_angle.setValue(deg % 360)
        self.sl_angle.setValue(deg % 360)
        self._updating = False
        self._update_preview()

    def _on_angle_spin_changed(self, val: int):
        if self._updating:
            return
        self._updating = True
        self.sl_angle.setValue(val)
        self._updating = False
        self._update_preview()

    def _on_angle_slider_changed(self, val: int):
        if self._updating:
            return
        self._updating = True
        self.sp_angle.setValue(val)
        self._updating = False
        self._update_preview()

    def _pick_color(self, slot_num: int):
        cur = self._color1 if slot_num == 1 else (self._color2 if slot_num == 2 else self._color3)
        col = QColorDialog.getColor(QColor(cur), self, "Choisir une couleur")
        if col.isValid():
            hx = col.name().upper()
            if slot_num == 1:
                self._color1 = hx
            elif slot_num == 2:
                self._color2 = hx
            else:
                self._color3 = hx
            self._refresh_color_buttons()
            self._update_preview()

    def _swap_colors(self):
        self._color1, self._color3 = self._color3, self._color1
        self._refresh_color_buttons()
        self._update_preview()

    def _apply_preset(
        self,
        name: str,
        fill_type: str,
        c1: str,
        c2: str,
        c3: str,
        use_mid: bool,
        geometry: str,
        angle: int,
        vignette: int,
        grain: int,
        grid: int,
    ):
        self._updating = True
        self.ed_name.setText(name)
        self._color1, self._color2, self._color3 = c1, c2, c3
        for i in range(self.cb_fill_type.count()):
            if self.cb_fill_type.itemData(i) == fill_type:
                self.cb_fill_type.setCurrentIndex(i)
                break
        self.chk_mid_stop.setChecked(use_mid)
        for i in range(self.cb_geometry.count()):
            if self.cb_geometry.itemData(i) == geometry:
                self.cb_geometry.setCurrentIndex(i)
                break
        self.sp_angle.setValue(angle % 360)
        self.sl_angle.setValue(angle % 360)
        self.sl_vignette.setValue(vignette)
        self.sl_grain.setValue(grain)
        self.sl_grid.setValue(grid)
        self.lbl_vignette.setText(f"{vignette}%")
        self.lbl_grain.setText(f"{grain}%")
        self.lbl_grid.setText(f"{grid}%")
        self._updating = False
        self._sync_controls_visibility()
        self._update_preview()

    def current_config(self) -> Dict[str, Any]:
        return {
            "fill_type": str(self.cb_fill_type.currentData() or "gradient"),
            "color1": self._color1,
            "color2": self._color2,
            "color3": self._color3,
            "use_mid_stop": self.chk_mid_stop.isChecked(),
            "mid_pos": 0.5,
            "geometry": str(self.cb_geometry.currentData() or "linear"),
            "angle": float(self.sp_angle.value()),
            "vignette": int(self.sl_vignette.value()),
            "grain": int(self.sl_grain.value()),
            "grid": int(self.sl_grid.value()),
        }

    def _update_preview(self):
        if self._updating:
            return
        cfg = self.current_config()
        res = self.cb_res.currentData() or (1920, 1080)
        mode_lbl = "Uni" if cfg["fill_type"] == "solid" else self.cb_geometry.currentText().split(" ")[0]
        img = render_background_qimage(cfg, 480, 270)
        self.preview_canvas.set_preview_image(img, f"{res[0]} × {res[1]}  •  {mode_lbl}")

    def _on_accept_generate(self):
        name = self.ed_name.text().strip() or "Fond_QStack"
        res = self.cb_res.currentData() or (1920, 1080)
        try:
            self.generated_path = save_generated_background(
                self.model,
                name=name,
                config=self.current_config(),
                width=int(res[0]),
                height=int(res[1]),
            )
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, "Erreur de génération", f"Impossible de générer le fond :\n{exc}")
