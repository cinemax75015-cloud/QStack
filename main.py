# -*- coding: utf-8 -*-
"""
QStack v1.2 - Régie Spectacle Hybride QLab + Millumin (Windows)
Point d'entrée principal, identité visuelle vectorielle QStack (.ico / QPainter),
écran d'accueil StartupDialog (.qst / .json) et interface graphique PyQt6 (Dark Mode / Noir OLED).
"""

import os
import sys
import math
import struct
import time
from datetime import datetime
from typing import Optional, List, Dict, Tuple, Any

from PyQt6.QtCore import (
    Qt, QPoint, QRect, QRectF, QPointF, QEvent, QObject, QSize, QTimer,
    QByteArray, QBuffer, QIODevice, QUrl, QMimeData, pyqtSignal
)
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QPainter, QPen, QBrush, QLinearGradient,
    QPainterPath, QAction, QIcon, QImage, QPixmap, QPolygonF, QCursor, QDrag, QKeySequence, QPalette
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QLabel, QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QStyledItemDelegate, QStyleOptionViewItem, QTabWidget, QTabBar, QComboBox, QDoubleSpinBox,
    QSpinBox, QSlider, QFileDialog, QSplitter, QFrame, QPlainTextEdit, QCheckBox,
    QAbstractItemView, QScrollArea, QSizePolicy, QInputDialog, QMessageBox,
    QDialog, QGroupBox, QFormLayout, QDockWidget, QToolBar, QSizeGrip,
    QListWidget, QListWidgetItem, QMenu, QKeySequenceEdit, QButtonGroup, QStyle,
    QStylePainter, QStyleOptionTab, QStatusBar, QColorDialog, QSpacerItem
)

from models import (
    Cue, ProjectModel, AppSettings, VideoLayer, ProjectionSurface,
    DEFAULT_MEDIA_OVERRIDES, normalize_media_overrides, has_custom_media_overrides,
    get_app_data_dir, get_resource_path,
)
from network_engine import NetworkEngine, MidiInputEngine, MidiOutputEngine, StateFeedbackManager
from media_engine import MediaEngine, extract_waveform_peaks
from mapping_editor import (
    PreviewMonitorPanel,
    PreviewViewportHost,
    LiveLayerStackPanel,
    MappingEditorDialog,
)
from opengl_canvas import stop_all_gl_render_timers, get_stage_render_fps, refresh_all_gl_canvases
from mask_renderer import MaskEditorDialog
from cart_widget import CartouchierWidget
from line_icons import get_line_icon, get_line_pixmap, draw_qstack_logo_png
from background_generator import BackgroundGeneratorDialog, ensure_black_background_file
from help_manual import HelpManualDialog, AboutQStackDialog
from show_tools import (
    GoToCueDialog,
    SchedulerDialog,
    export_cue_sheet_html,
    export_cue_sheet_csv,
)
from command_line import (
    CommandLineBar,
    LightingKeypadDialog,
    execute_parsed_command,
)
from macro_editor import (
    MacroRunner,
    MacroEditorDialog,
)
from updater import (
    UpdateAvailableDialog,
    UpdateCheckThread,
    UpdateDownloadDialog,
    launch_windows_installer,
    open_release_in_browser,
)

QSTACK_APP_NAME = "QStack"
QSTACK_VERSION = "1.2.2"
QSTACK_SUBTITLE = f"Version {QSTACK_VERSION} — Régie Hybride QLab / Millumin"
QSTACK_PROJECT_FILTER = "Projets QStack (*.qst);;Anciens projets JSON (*.json);;Tous les fichiers (*.*)"


# ==============================================================================
# RENDU VECTORIEL NATIF DU LOGOTYPE QSTACK (QPAINTER / QPAINTERPATH) & ICÔNE .ICO
# ==============================================================================
def _make_iso_rounded_diamond(cx: float, cy: float, rx: float, ry: float, round_t: float = 0.17) -> QPainterPath:
    """Construit un losange isométrique aux 4 sommets arrondis par courbes de Bézier quadratiques."""
    pts = [
        QPointF(cx, cy - ry),  # Sommet Haut
        QPointF(cx + rx, cy),  # Sommet Droite
        QPointF(cx, cy + ry),  # Sommet Bas
        QPointF(cx - rx, cy),  # Sommet Gauche
    ]
    path = QPainterPath()
    n = 4
    for i in range(n):
        prev_pt = pts[(i - 1) % n]
        cur_pt = pts[i]
        next_pt = pts[(i + 1) % n]
        p_in = QPointF(
            cur_pt.x() + (prev_pt.x() - cur_pt.x()) * round_t,
            cur_pt.y() + (prev_pt.y() - cur_pt.y()) * round_t,
        )
        p_out = QPointF(
            cur_pt.x() + (next_pt.x() - cur_pt.x()) * round_t,
            cur_pt.y() + (next_pt.y() - cur_pt.y()) * round_t,
        )
        if i == 0:
            path.moveTo(p_in)
        else:
            path.lineTo(p_in)
        path.quadTo(cur_pt, p_out)
    path.closeSubpath()
    return path


def _draw_iso_slab(
    painter: QPainter,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    thickness: float,
    top_color: QColor,
    side_color: QColor,
    round_t: float = 0.17,
):
    """Dessine une plaque isométrique 3D avec épaisseur (face latérale + face supérieure)."""
    top_path = _make_iso_rounded_diamond(cx, cy, rx, ry, round_t)
    bot_path = _make_iso_rounded_diamond(cx, cy + thickness, rx, ry, round_t)

    # Flancs verticaux reliant la face supérieure et la face inférieure aux extrémités gauche/droite
    span_x = rx * (1.0 - round_t * 0.45)
    wall_rect = QRectF(cx - span_x, cy, span_x * 2.0, thickness)

    side_path = QPainterPath()
    side_path.addPath(bot_path)
    wall_path = QPainterPath()
    wall_path.addRect(wall_rect)
    side_path = side_path.united(wall_path)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(side_color))
    painter.drawPath(side_path)

    painter.setBrush(QBrush(top_color))
    painter.drawPath(top_path)


def draw_qstack_isometric_icon(painter: QPainter, rect: QRectF):
    """Dessine vectoriellement l'icône QStack (pile isométrique de 4 calques + queue du Q + triangle vert)
    fidèle au visuel fourni et parfaitement nette à toutes les échelles DPI Windows."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    s = min(rect.width(), rect.height())
    cx = rect.center().x()
    cy_mid = rect.center().y() - s * 0.02

    rx = s * 0.415
    ry = s * 0.252

    # 1. Plaque inférieure (Couche 1 - Gris anthracite + Queue isométrique du "Q" en bas à droite)
    cy_0 = cy_mid + s * 0.175
    th_0 = s * 0.115
    _draw_iso_slab(
        painter, cx, cy_0, rx, ry, th_0,
        top_color=QColor("#787d83"),
        side_color=QColor("#6d7278"),
    )

    # Queue du "Q" sortant du flanc bas-droite de la base isométrique
    q_start = QPointF(cx + rx * 0.36, cy_0 + ry * 0.36)
    q_end = QPointF(cx + rx * 0.77, cy_0 + ry * 0.78)
    tail_width = max(2.0, s * 0.145)

    # Ombre/épaisseur 3D sous la queue du Q
    pen_tail_side = QPen(QColor("#64696f"), tail_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen_tail_side)
    painter.drawLine(QPointF(q_start.x(), q_start.y() + s * 0.022), QPointF(q_end.x(), q_end.y() + s * 0.022))

    # Dessus de la queue du Q
    pen_tail_top = QPen(QColor("#73787e"), tail_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen_tail_top)
    painter.drawLine(q_start, q_end)

    # 2. Plaque intermédiaire basse (Couche 2 - Gris moyen clair)
    cy_1 = cy_mid + s * 0.058
    th_1 = s * 0.072
    _draw_iso_slab(
        painter, cx, cy_1, rx, ry, th_1,
        top_color=QColor("#b2b7bd"),
        side_color=QColor("#a1a6ac"),
    )

    # 3. Plaque intermédiaire haute (Couche 3 - Gris acier)
    cy_2 = cy_mid - s * 0.042
    th_2 = s * 0.072
    _draw_iso_slab(
        painter, cx, cy_2, rx, ry, th_2,
        top_color=QColor("#9ea3a9"),
        side_color=QColor("#8e9399"),
    )

    # 4. Plaque supérieure (Couche 4 - Argent clair lumineux)
    cy_3 = cy_mid - s * 0.150
    th_3 = s * 0.082
    _draw_iso_slab(
        painter, cx, cy_3, rx, ry, th_3,
        top_color=QColor("#dce0e4"),
        side_color=QColor("#c6cbd1"),
    )

    # 5. Cavité circulaire centrale encastrée sur la face supérieure
    c_rx = rx * 0.455
    c_ry = rx * 0.405
    socket_rect = QRectF(cx - c_rx, cy_3 - c_ry, c_rx * 2.0, c_ry * 2.0)
    socket_path = QPainterPath()
    socket_path.addEllipse(socket_rect)

    # Fond biseauté gris de la cavité (visible en croissant sur le bord supérieur)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor("#adb2b8")))
    painter.drawPath(socket_path)

    # Disque blanc intérieur décalé légèrement vers le bas pour créer le relief d'encastrement
    painter.save()
    painter.setClipPath(socket_path)
    inner_disc_rect = QRectF(
        cx - c_rx * 0.98,
        cy_3 - c_ry * 0.84,
        c_rx * 1.96,
        c_ry * 1.96,
    )
    painter.setBrush(QBrush(QColor("#ffffff")))
    painter.drawEllipse(inner_disc_rect)
    painter.restore()

    # 6. Triangle vert émeraude QStack pointant vers le bas au centre du disque blanc
    tri_cy = cy_3 + s * 0.012
    tri_w = s * 0.088
    tri_top_y = tri_cy - s * 0.040
    tri_bot_y = tri_cy + s * 0.068

    t_pts = [
        QPointF(cx - tri_w, tri_top_y),
        QPointF(cx + tri_w, tri_top_y),
        QPointF(cx, tri_bot_y),
    ]
    tri_path = QPainterPath()
    rt = 0.20
    for i in range(3):
        p_prev = t_pts[(i - 1) % 3]
        p_cur = t_pts[i]
        p_next = t_pts[(i + 1) % 3]
        pin = QPointF(p_cur.x() + (p_prev.x() - p_cur.x()) * rt, p_cur.y() + (p_prev.y() - p_cur.y()) * rt)
        pout = QPointF(p_cur.x() + (p_next.x() - p_cur.x()) * rt, p_cur.y() + (p_next.y() - p_cur.y()) * rt)
        if i == 0:
            tri_path.moveTo(pin)
        else:
            tri_path.lineTo(pin)
        tri_path.quadTo(p_cur, pout)
    tri_path.closeSubpath()

    grad = QLinearGradient(cx, tri_top_y, cx, tri_bot_y)
    grad.setColorAt(0.0, QColor("#00b377"))
    grad.setColorAt(1.0, QColor("#009963"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawPath(tri_path)

    painter.restore()


def render_qstack_icon_qimage(size: int = 256) -> QImage:
    """Génère une QImage ARGB32 haute précision de l'icône QStack (PNG officiel ou repli vectoriel) à la résolution demandée."""
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pad = max(1.0, size * 0.04)
    target_rect = QRectF(pad, pad, size - 2.0 * pad, size - 2.0 * pad)
    if not draw_qstack_logo_png(painter, target_rect):
        draw_qstack_isometric_icon(painter, target_rect)
    painter.end()
    return img


def ensure_qstack_ico(base_dir: str) -> QIcon:
    """Génère le fichier multi-résolutions qstack.ico (16, 32, 48, 256 px) sur le disque
    et retourne l'objet QIcon prêt pour setWindowIcon."""
    ico_path = os.path.join(base_dir, "qstack.ico")
    sizes = [16, 32, 48, 256]
    app_icon = QIcon()
    png_frames = []

    for sz in sizes:
        img = render_qstack_icon_qimage(sz)
        app_icon.addPixmap(QPixmap.fromImage(img))
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        png_frames.append((sz, bytes(ba)))

    try:
        header = struct.pack("<HHH", 0, 1, len(png_frames))
        offset = 6 + 16 * len(png_frames)
        dir_entries = bytearray()
        payload_data = bytearray()
        for sz, raw_png in png_frames:
            wb = 0 if sz >= 256 else sz
            hb = 0 if sz >= 256 else sz
            dir_entries += struct.pack("<BBBBHHII", wb, hb, 0, 0, 1, 32, len(raw_png), offset)
            payload_data += raw_png
            offset += len(raw_png)
        with open(ico_path, "wb") as f:
            f.write(header)
            f.write(dir_entries)
            f.write(payload_data)
    except Exception:
        pass

    return app_icon


class QStackLogoWidget(QWidget):
    """Widget de logo vectoriel réutilisable QStack :
    - variant='icon' : icône seule (pile isométrique 3D avec queue du Q et triangle vert)
    - variant='horizontal' : icône + logotype typographique 'QStack' et sous-titre optionnel."""

    def __init__(self, variant: str = "horizontal", show_subtitle: bool = True, parent=None):
        super().__init__(parent)
        self.variant = variant
        self.show_subtitle = show_subtitle
        if self.variant == "icon":
            self.setMinimumSize(36, 36)
        else:
            self.setMinimumSize(180, 48)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())

        if self.variant == "icon":
            s = min(w, h) - 2.0
            r = QRectF((w - s) * 0.5, (h - s) * 0.5, s, s)
            if not draw_qstack_logo_png(painter, r):
                draw_qstack_isometric_icon(painter, r)
            painter.end()
            return

        # Variante horizontale : Icône QStack PNG à gauche + Logotype typographique "QStack" à droite
        icon_s = min(h - 4.0, w * 0.34)
        icon_rect = QRectF(4.0, (h - icon_s) * 0.5, icon_s, icon_s)
        if not draw_qstack_logo_png(painter, icon_rect):
            draw_qstack_isometric_icon(painter, icon_rect)

        tx = icon_rect.right() + max(8.0, icon_s * 0.16)
        title_px = max(14, int(round(icon_s * (0.48 if self.show_subtitle else 0.62))))
        f_title = QFont("Segoe UI", -1, QFont.Weight.Black)
        f_title.setPixelSize(title_px)
        painter.setFont(f_title)
        fm = QFontMetrics(f_title)

        q_w = fm.horizontalAdvance("Q")
        base_y = (h * 0.50) if self.show_subtitle else (h * 0.50 + fm.ascent() * 0.36)

        # Lettre "Q" en vert émeraude QStack (#10b981) et "Stack" en blanc pur (#f8fafc)
        painter.setPen(QColor("#10b981"))
        painter.drawText(QPointF(tx, base_y), "Q")
        painter.setPen(QColor("#f8fafc"))
        painter.drawText(QPointF(tx + q_w, base_y), "Stack")

        if self.show_subtitle:
            sub_px = max(9, int(round(icon_s * 0.18)))
            f_sub = QFont("Segoe UI", -1, QFont.Weight.DemiBold)
            f_sub.setPixelSize(sub_px)
            painter.setFont(f_sub)
            painter.setPen(QColor("#94a3b8"))
            painter.drawText(QPointF(tx + 1.0, base_y + sub_px + 4.0), QSTACK_SUBTITLE)

        painter.end()


# ==============================================================================
# FENÊTRE DE CRÉATION D'UN NOUVEAU PROJET (.QST) & ÉCRAN D'ACCUEIL (STARTUPDIALOG)
# ==============================================================================
class NewProjectDialog(QDialog):
    """Boîte de dialogue demandant le nom du spectacle et le dossier cible pour créer un fichier .qst propre."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.result_path: Optional[str] = None
        self.setWindowTitle("✨ Nouveau Projet — QStack")
        self.resize(540, 250)
        self.setStyleSheet("""
            QDialog {
                background-color: #101216;
                color: #f3f4f6;
            }
            QLabel {
                color: #e5e7eb;
                font-size: 12px;
            }
            QLineEdit {
                background-color: #181b21;
                color: #ffffff;
                border: 1px solid #334155;
                border-radius: 5px;
                padding: 6px 10px;
                font-size: 12px;
            }
            QLineEdit:focus {
                border: 1px solid #10b981;
            }
        """)
        self._build_ui()

    def _build_ui(self):
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(18, 16, 18, 16)
        vbox.setSpacing(12)

        hdr = QHBoxLayout()
        icon_w = QStackLogoWidget(variant="icon", show_subtitle=False, parent=self)
        icon_w.setFixedSize(42, 42)
        hdr.addWidget(icon_w)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        lbl_t = QLabel("✨ Créer un Nouveau Projet QStack (.qst)")
        lbl_t.setStyleSheet("font-size: 15px; font-weight: bold; color: #10b981;")
        lbl_s = QLabel("Choisissez le nom de votre spectacle et son dossier d'enregistrement.")
        lbl_s.setStyleSheet("font-size: 11px; color: #94a3b8;")
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_s)
        hdr.addLayout(title_col, 1)
        vbox.addLayout(hdr)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(12)

        default_qst = os.path.splitext(os.path.basename(self.model.next_available_project_path("Spectacle")))[0]
        self.ed_name = QLineEdit(default_qst, self)
        self.ed_name.setPlaceholderText("Ex: Spectacle_01 ou Creation_Automne")
        self.ed_name.textChanged.connect(self._update_preview_path)
        form.addRow("Nom du spectacle :", self.ed_name)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self.ed_folder = QLineEdit(self.model.get_projects_save_dir(ensure_exists=True), self)
        self.ed_folder.textChanged.connect(self._update_preview_path)
        btn_dir = QPushButton("📂 Parcourir...", self)
        btn_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_dir.setStyleSheet("""
            QPushButton {
                background-color: #1e293b;
                color: #e2e8f0;
                border: 1px solid #475569;
                border-radius: 5px;
                padding: 6px 12px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #334155; }
        """)
        btn_dir.clicked.connect(self._browse_folder)
        dir_row.addWidget(self.ed_folder, 1)
        dir_row.addWidget(btn_dir)
        form.addRow("Dossier cible :", dir_row)

        self.lbl_preview = QLabel("", self)
        self.lbl_preview.setStyleSheet("color: #38bdf8; font-family: Consolas; font-size: 11px;")
        form.addRow("Fichier .qst :", self.lbl_preview)
        vbox.addLayout(form)

        vbox.addStretch()

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Annuler", self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #1f242d;
                color: #d1d5db;
                border: 1px solid #374151;
                border-radius: 5px;
                padding: 7px 16px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #374151; }
        """)
        btn_cancel.clicked.connect(self.reject)

        btn_create = QPushButton("✨ Créer le projet (.qst) & Ouvrir la Régie", self)
        btn_create.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_create.setDefault(True)
        btn_create.setStyleSheet("""
            QPushButton {
                background-color: #059669;
                color: #ffffff;
                border: 1px solid #10b981;
                border-radius: 5px;
                padding: 7px 18px;
                font-weight: bold;
                font-size: 12px;
            }
            QPushButton:hover { background-color: #10b981; }
        """)
        btn_create.clicked.connect(self._on_create_clicked)

        btns.addWidget(btn_cancel)
        btns.addWidget(btn_create)
        vbox.addLayout(btns)

        self._update_preview_path()

    def _compute_full_path(self) -> str:
        raw_name = self.ed_name.text().strip() or "Spectacle_01"
        if not (raw_name.lower().endswith(".qst") or raw_name.lower().endswith(".json")):
            raw_name += ".qst"
        folder = self.ed_folder.text().strip() or self.model.get_projects_save_dir(ensure_exists=True)
        return os.path.abspath(os.path.join(folder, raw_name))

    def _update_preview_path(self):
        self.lbl_preview.setText(self._compute_full_path())

    def _browse_folder(self):
        cur = self.ed_folder.text().strip() or self.model.get_projects_save_dir(ensure_exists=True)
        chosen = QFileDialog.getExistingDirectory(self, "Choisir le dossier du projet QStack", cur)
        if chosen:
            self.ed_folder.setText(os.path.normpath(chosen))

    def _on_create_clicked(self):
        full_p = self._compute_full_path()
        if os.path.exists(full_p):
            rep = QMessageBox.question(
                self,
                "Fichier existant",
                f"Le fichier '{os.path.basename(full_p)}' existe déjà dans ce dossier.\nVoulez-vous le remplacer par un nouveau projet vierge ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if rep != QMessageBox.StandardButton.Yes:
                return
        self.result_path = full_p
        self.accept()


class StartupDialog(QDialog):
    """Fenêtre d'accueil moderne au démarrage de QStack (Noir Absolu OLED / Dark Mode Régie) :
    - Logotype vectoriel QStack, nom QStack et numéro de version (Version 1.2 — Régie Hybride QLab / Millumin)
    - Bouton '✨ Nouveau Projet' (demande nom du spectacle + dossier, crée un .qst propre et ouvre la régie)
    - Liste '🕒 Projets Récents' (10 derniers projets .qst et .json présents sur le disque avec nom, chemin complet et date)
    - Double-clic ou bouton '▶ Ouvrir la sélection'
    - Bouton '📂 Parcourir / Ouvrir ailleurs...'
    - Case à cocher 'Afficher cet écran d'accueil au démarrage' (sauvegardée dans settings.json)."""

    def __init__(self, model: ProjectModel, engine: Optional[MediaEngine] = None, app_icon: Optional[QIcon] = None, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.selected_project_path: Optional[str] = None
        self.action_taken: str = "continue"  # "new", "open", "continue"

        self.setWindowTitle(f"{QSTACK_APP_NAME} — Écran d'Accueil & Gestion de Projets (.qst)")
        if app_icon is not None:
            self.setWindowIcon(app_icon)
        self.resize(840, 520)
        self.setMinimumSize(720, 440)
        self.setStyleSheet("""
            QDialog {
                background-color: #0b0d10;
                color: #f3f4f6;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QFrame#HeaderBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #11151c, stop:1 #161d26);
                border: 1px solid #222a36;
                border-radius: 8px;
            }
            QFrame#LeftActionsCard, QFrame#RightRecentCard {
                background-color: #12151b;
                border: 1px solid #232934;
                border-radius: 8px;
            }
            QLabel {
                background: transparent;
                border: none;
            }
            QListWidget {
                background-color: #0d0f14;
                border: 1px solid #262d3a;
                border-radius: 6px;
                color: #e5e7eb;
                padding: 4px;
            }
            QListWidget::item {
                padding: 8px 10px;
                border-bottom: 1px solid #191d26;
                border-radius: 4px;
            }
            QListWidget::item:selected {
                background-color: #16302b;
                color: #ffffff;
                border: 1px solid #10b981;
            }
            QListWidget::item:hover:!selected {
                background-color: #171c24;
            }
        """)
        self._build_ui()
        self._populate_recent_projects()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(14)

        # 1. BANDEAU D'EN-TÊTE : Logotype vectoriel QStack + Nom + Version 1.2
        header_card = QFrame(self)
        header_card.setObjectName("HeaderBanner")
        header_card.setFixedHeight(92)
        h_hbox = QHBoxLayout(header_card)
        h_hbox.setContentsMargins(16, 10, 18, 10)
        h_hbox.setSpacing(14)

        self.logo_widget = QStackLogoWidget(variant="horizontal", show_subtitle=True, parent=header_card)
        self.logo_widget.setMinimumWidth(420)
        h_hbox.addWidget(self.logo_widget, 1)

        badge_col = QVBoxLayout()
        badge_col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lbl_ver_badge = QLabel(f"  {QSTACK_APP_NAME} v{QSTACK_VERSION} • Format .qst (JSON UTF-8)  ", header_card)
        lbl_ver_badge.setStyleSheet("""
            background-color: #064e3b;
            color: #6ee7b7;
            border: 1px solid #10b981;
            border-radius: 4px;
            padding: 4px 8px;
            font-weight: bold;
            font-size: 11px;
        """)
        lbl_engine_info = QLabel("Moteur Vidéo OpenGL 60 FPS • Audio WASAPI • Mapping 4 Coins • Masques & FX", header_card)
        lbl_engine_info.setStyleSheet("color: #94a3b8; font-size: 10px;")
        lbl_engine_info.setAlignment(Qt.AlignmentFlag.AlignRight)
        badge_col.addWidget(lbl_ver_badge, 0, Qt.AlignmentFlag.AlignRight)
        badge_col.addWidget(lbl_engine_info, 0, Qt.AlignmentFlag.AlignRight)
        h_hbox.addLayout(badge_col)

        root.addWidget(header_card)

        # 2. CORPS CENTRAL : Colonne Actions (Gauche) + Liste des 10 Projets Récents (Droite)
        mid_hbox = QHBoxLayout()
        mid_hbox.setSpacing(14)

        # Colonne Gauche : Actions rapides
        left_card = QFrame(self)
        left_card.setObjectName("LeftActionsCard")
        left_card.setFixedWidth(255)
        l_vbox = QVBoxLayout(left_card)
        l_vbox.setContentsMargins(14, 14, 14, 14)
        l_vbox.setSpacing(10)

        lbl_act = QLabel("DÉMARRAGE RAPIDE", left_card)
        lbl_act.setStyleSheet("color: #10b981; font-weight: bold; font-size: 11px; letter-spacing: 0.8px;")
        l_vbox.addWidget(lbl_act)

        self.btn_new = QPushButton("✨ Nouveau Projet", left_card)
        self.btn_new.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new.setFixedHeight(44)
        self.btn_new.setToolTip("Créer un nouveau fichier spectacle .qst vierge et ouvrir la régie")
        self.btn_new.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #10b981, stop:1 #059669);
                color: #ffffff;
                border: 1px solid #34d399;
                border-radius: 6px;
                font-size: 13px;
                font-weight: bold;
                text-align: left;
                padding-left: 14px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #34d399, stop:1 #10b981);
            }
        """)
        self.btn_new.clicked.connect(self._action_new_project)
        l_vbox.addWidget(self.btn_new)

        self.btn_browse = QPushButton("📂 Parcourir / Ouvrir ailleurs...", left_card)
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse.setFixedHeight(40)
        self.btn_browse.setToolTip("Ouvrir l'explorateur Windows pour sélectionner un fichier .qst ou .json")
        self.btn_browse.setStyleSheet("""
            QPushButton {
                background-color: #1b222d;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 6px;
                font-size: 12px;
                font-weight: bold;
                text-align: left;
                padding-left: 14px;
            }
            QPushButton:hover {
                background-color: #263142;
                border-color: #38bdf8;
                color: #ffffff;
            }
        """)
        self.btn_browse.clicked.connect(self._action_browse_project)
        l_vbox.addWidget(self.btn_browse)

        l_vbox.addSpacing(8)
        info_box = QLabel(
            "💡 Format .qst :\n"
            "• Les projets QStack utilisent l'extension dédiée .qst (JSON UTF-8).\n"
            "• Compatibilité 100 % assurée avec tous vos anciens fichiers .json.\n"
            "• Vous pouvez aussi glisser-déposer ou passer un fichier .qst en argument.",
            left_card,
        )
        info_box.setWordWrap(True)
        info_box.setStyleSheet("color: #94a3b8; font-size: 11px; line-height: 1.35;")
        l_vbox.addWidget(info_box)
        l_vbox.addStretch()

        mid_hbox.addWidget(left_card)

        # Colonne Droite : Liste "🕒 Projets Récents"
        right_card = QFrame(self)
        right_card.setObjectName("RightRecentCard")
        r_vbox = QVBoxLayout(right_card)
        r_vbox.setContentsMargins(14, 14, 14, 14)
        r_vbox.setSpacing(8)

        r_hdr = QHBoxLayout()
        lbl_rec = QLabel("🕒 Projets Récents (.qst & .json)", right_card)
        lbl_rec.setStyleSheet("color: #f8fafc; font-weight: bold; font-size: 13px;")
        lbl_rec_hint = QLabel("Double-cliquez sur un projet pour l'ouvrir", right_card)
        lbl_rec_hint.setStyleSheet("color: #64748b; font-size: 11px;")
        r_hdr.addWidget(lbl_rec)
        r_hdr.addStretch()
        r_hdr.addWidget(lbl_rec_hint)
        r_vbox.addLayout(r_hdr)

        self.list_recent = QListWidget(right_card)
        self.list_recent.itemDoubleClicked.connect(self._on_recent_item_double_clicked)
        r_vbox.addWidget(self.list_recent, 1)

        r_btns = QHBoxLayout()
        r_btns.addStretch()
        self.btn_open_selected = QPushButton("▶ Ouvrir la sélection", right_card)
        self.btn_open_selected.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_selected.setFixedHeight(36)
        self.btn_open_selected.setDefault(True)
        self.btn_open_selected.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                color: #ffffff;
                border: 1px solid #60a5fa;
                border-radius: 5px;
                padding: 6px 18px;
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1d4ed8; }
        """)
        self.btn_open_selected.clicked.connect(self._action_open_selected_recent)
        r_btns.addWidget(self.btn_open_selected)
        r_vbox.addLayout(r_btns)

        mid_hbox.addWidget(right_card, 1)
        root.addLayout(mid_hbox, 1)

        # 3. PIED DE PAGE : Case à cocher "Afficher cet écran d'accueil au démarrage" + Bouton Accéder à la régie
        footer = QHBoxLayout()
        self.chk_show_on_startup = QCheckBox("Afficher cet écran d'accueil au démarrage", self)
        self.chk_show_on_startup.setChecked(bool(self.model.settings.show_startup_dialog))
        self.chk_show_on_startup.setStyleSheet("color: #cbd5e1; font-size: 11px; font-weight: 600;")
        self.chk_show_on_startup.toggled.connect(self._on_startup_checkbox_toggled)
        footer.addWidget(self.chk_show_on_startup)

        footer.addStretch()

        btn_skip = QPushButton(f"Continuer avec [{self.model.project_name}] ➔", self)
        btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_skip.setStyleSheet("""
            QPushButton {
                background-color: #1e232c;
                color: #cbd5e1;
                border: 1px solid #334155;
                border-radius: 5px;
                padding: 6px 14px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #2d3748; color: #ffffff; }
        """)
        btn_skip.clicked.connect(self.accept)
        footer.addWidget(btn_skip)
        root.addLayout(footer)

    def _populate_recent_projects(self):
        self.list_recent.clear()
        recents = self.model.get_valid_recent_projects(10)
        for entry in recents:
            name = entry.get("name", "")
            path = entry.get("path", "")
            dt = entry.get("last_opened", "")
            ext_badge = "🟢 .QST" if name.lower().endswith(".qst") else "🔵 .JSON"
            display_txt = f"{ext_badge}   {name}     —     🕒 {dt}\n📁 {path}"
            item = QListWidgetItem(display_txt)
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.list_recent.addItem(item)

        if self.list_recent.count() > 0:
            self.list_recent.setCurrentRow(0)
            self.btn_open_selected.setEnabled(True)
        else:
            self.btn_open_selected.setEnabled(False)

    def _on_startup_checkbox_toggled(self, checked: bool):
        self.model.settings.show_startup_dialog = bool(checked)
        self.model.save_settings()

    def _action_new_project(self):
        dlg = NewProjectDialog(self.model, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_path:
            if self.engine is not None:
                self.engine.trigger_panic()
            self.model.create_new_project(dlg.result_path)
            self.selected_project_path = dlg.result_path
            self.action_taken = "new"
            self.accept()

    def _action_browse_project(self):
        start_dir = self.model.get_projects_save_dir(ensure_exists=False)
        if not os.path.isdir(start_dir):
            start_dir = self.model.base_dir
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "Ouvrir un projet QStack (.qst ou .json)",
            start_dir,
            QSTACK_PROJECT_FILTER,
        )
        if fpath and os.path.isfile(fpath):
            if self.engine is not None:
                self.engine.trigger_panic()
            self.model.load_from_file(fpath)
            self.selected_project_path = fpath
            self.action_taken = "open"
            self.accept()

    def _action_open_selected_recent(self):
        item = self.list_recent.currentItem()
        if item is not None:
            self._open_recent_path(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    def _on_recent_item_double_clicked(self, item: QListWidgetItem):
        if item is not None:
            self._open_recent_path(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    def _open_recent_path(self, path: str):
        if path and os.path.isfile(path):
            if self.engine is not None:
                self.engine.trigger_panic()
            self.model.load_from_file(path)
            self.selected_project_path = path
            self.action_taken = "open"
            self.accept()




# ==============================================================================
# COULEURS DES PALETTES RÉGIE (MACOS DARK PASTEL & LUMINEUSE)
# ==============================================================================
CUE_ROW_COLORS = {
    "Audio":       {"bg": QColor("#213433"), "bg_alt": QColor("#274140"), "border": QColor(110, 231, 183, 75), "accent": QColor("#6EE7B7")},  # Menthe douce
    "Vidéo":       {"bg": QColor("#23352D"), "bg_alt": QColor("#2A4238"), "border": QColor(134, 239, 172, 75), "accent": QColor("#86EFAC")},  # Vert sauge pastel
    "Image":       {"bg": QColor("#233142"), "bg_alt": QColor("#2B3D54"), "border": QColor(144, 205, 244, 80), "accent": QColor("#90CDF4")},  # Bleu ciel pastel
    "Fade":        {"bg": QColor("#383123"), "bg_alt": QColor("#453C2A"), "border": QColor(251, 211, 141, 80), "accent": QColor("#FBD38D")},  # Ambre miel doux
    "OSC":         {"bg": QColor("#3B2C27"), "bg_alt": QColor("#4A362F"), "border": QColor(253, 186, 116, 80), "accent": QColor("#FDBA74")},  # Pêche pastel
    "OSC/Art-Net": {"bg": QColor("#3B2C27"), "bg_alt": QColor("#4A362F"), "border": QColor(253, 186, 116, 80), "accent": QColor("#FDBA74")},  # Pêche pastel
    "Wait":        {"bg": QColor("#2F2940"), "bg_alt": QColor("#3B3352"), "border": QColor(196, 181, 253, 80), "accent": QColor("#C4B5FD")},  # Lavande pastel
    "Macro":       {"bg": QColor("#322543"), "bg_alt": QColor("#402F57"), "border": QColor(214, 188, 250, 115), "accent": QColor("#D6BCFA")},  # Violet Macro
    "Chapitre":    {"bg": QColor("#2A4365"), "bg_alt": QColor("#33537D"), "border": QColor(144, 205, 244, 120), "accent": QColor("#90CDF4")},  # Bandeau Chapitre
}

CUE_ROW_COLORS_LIGHT = {
    "Audio":       {"bg": QColor("#dbeafe"), "bg_alt": QColor("#bfdbfe"), "border": QColor("#60a5fa")},
    "Vidéo":       {"bg": QColor("#dcfce7"), "bg_alt": QColor("#bbf7d0"), "border": QColor("#4ade80")},
    "Image":       {"bg": QColor("#cffafe"), "bg_alt": QColor("#a5f3fc"), "border": QColor("#06b6d4")},
    "Fade":        {"bg": QColor("#fef9c3"), "bg_alt": QColor("#fef08a"), "border": QColor("#eab308")},
    "OSC":         {"bg": QColor("#ffedd5"), "bg_alt": QColor("#fed7aa"), "border": QColor("#f97316")},
    "OSC/Art-Net": {"bg": QColor("#ffedd5"), "bg_alt": QColor("#fed7aa"), "border": QColor("#f97316")},
    "Wait":        {"bg": QColor("#f3e8ff"), "bg_alt": QColor("#e9d5ff"), "border": QColor("#a855f7")},
    "Macro":       {"bg": QColor("#ede9fe"), "bg_alt": QColor("#ddd6fe"), "border": QColor("#8b5cf6")},
    "Chapitre":    {"bg": QColor("#cbd5e1"), "bg_alt": QColor("#94a3b8"), "border": QColor("#475569")},
}


# ==============================================================================
# BOUTONS & LABELS À POLICE AUTO-ADAPTATIVE (ANTI-COUPURE DE TEXTE DPI WINDOWS)
# ==============================================================================
class AutoFitLabel(QLabel):
    """QLabel dont la police s'adapte automatiquement aux dimensions réelles du widget."""

    def __init__(self, text: str = "", parent=None, max_px: int = 24, min_px: int = 8, bold: bool = True, mono: bool = False):
        super().__init__(text, parent)
        self.max_px = max_px
        self.min_px = min_px
        self.bold = bold
        self.mono = mono

    def setText(self, text: str):
        super().setText(text)
        self._fit_font()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_font()

    def _fit_font(self):
        txt = self.text()
        if not txt or self.width() <= 10 or self.height() <= 6:
            return
        avail_w = max(8, self.width() - 8)
        avail_h = max(6, self.height() - 2)
        lines = txt.split("\n")
        family = "Consolas" if self.mono else "Segoe UI"
        best_px = self.min_px
        for px in range(self.max_px, self.min_px - 1, -1):
            f = QFont(family)
            f.setPixelSize(px)
            f.setBold(self.bold)
            fm = QFontMetrics(f)
            max_line_w = max(fm.horizontalAdvance(line) for line in lines)
            total_h = fm.lineSpacing() * len(lines)
            if max_line_w <= avail_w and total_h <= avail_h:
                best_px = px
                break
        f = QFont(family)
        f.setPixelSize(best_px)
        f.setBold(self.bold)
        self.setFont(f)


class AutoFitButton(QPushButton):
    """QPushButton dont la taille de police s'adapte automatiquement à la taille du bouton
    pour qu'aucun texte ne soit jamais coupé (quel que soit le zoom d'écran Windows)."""

    def __init__(self, text: str = "", parent=None, max_px: int = 13, min_px: int = 8, bold: bool = True, pad_w: int = 16, pad_h: int = 8):
        super().__init__(text, parent)
        self.max_px = max_px
        self.min_px = min_px
        self.bold = bold
        self.pad_w = pad_w
        self.pad_h = pad_h

    def setText(self, text: str):
        super().setText(text)
        self._fit_font()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_font()

    def _fit_font(self):
        txt = self.text()
        if not txt or self.width() <= 12 or self.height() <= 8:
            return
        avail_w = max(10, self.width() - self.pad_w)
        avail_h = max(8, self.height() - self.pad_h)
        lines = txt.split("\n")
        best_px = self.min_px
        for px in range(self.max_px, self.min_px - 1, -1):
            f = QFont("Segoe UI")
            f.setPixelSize(px)
            f.setBold(self.bold)
            fm = QFontMetrics(f)
            max_line_w = max(fm.horizontalAdvance(line) for line in lines)
            total_h = fm.lineSpacing() * len(lines)
            if max_line_w <= avail_w and total_h <= avail_h:
                best_px = px
                break
        f = QFont("Segoe UI")
        f.setPixelSize(best_px)
        f.setBold(self.bold)
        self.setFont(f)


# ==============================================================================
# WIDGETS PERSONNALISÉS DE L'INSPECTEUR (WAVEFORM TRIM & COURBES S-CURVE)
# ==============================================================================
class WaveformTrimWidget(QWidget):
    """Affiche la forme d'onde audio avec poignées orange Start / End interactives."""

    trim_changed = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(82)
        self.setMaximumHeight(96)
        self.peaks: List[float] = []
        self.total_duration: float = 45.2
        self.trim_start: float = 0.0
        self.trim_end: float = 45.2
        self._dragging: Optional[str] = None  # "start" ou "end"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_file("")

    def load_file(self, file_path: str, trim_start: float = 0.0, trim_end: float = 0.0):
        self.peaks, detected_dur = extract_waveform_peaks(file_path, num_buckets=150)
        self.total_duration = max(1.0, detected_dur)
        self.trim_start = max(0.0, min(trim_start, self.total_duration))
        if trim_end <= 0.0 or trim_end > self.total_duration:
            self.trim_end = self.total_duration
        else:
            self.trim_end = max(self.trim_start + 0.1, trim_end)
        self.update()

    def _sec_to_x(self, sec: float, rect: QRectF) -> float:
        ratio = max(0.0, min(1.0, sec / max(0.01, self.total_duration)))
        return rect.left() + ratio * rect.width()

    def _x_to_sec(self, x: float, rect: QRectF) -> float:
        ratio = max(0.0, min(1.0, (x - rect.left()) / max(1.0, rect.width())))
        return round(ratio * self.total_duration, 2)

    def _wave_rect(self) -> QRectF:
        return QRectF(10.0, 6.0, max(20.0, self.width() - 20.0), max(24.0, self.height() - 34.0))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            rect = self._wave_rect()
            sx = self._sec_to_x(self.trim_start, rect)
            ex = self._sec_to_x(self.trim_end, rect)
            mx = event.position().x()
            if abs(mx - sx) <= abs(mx - ex):
                self._dragging = "start"
            else:
                self._dragging = "end"
            self._update_from_mouse(mx)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._update_from_mouse(event.position().x())

    def mouseReleaseEvent(self, event):
        self._dragging = None

    def _update_from_mouse(self, mx: float):
        rect = self._wave_rect()
        sec = self._x_to_sec(mx, rect)
        if self._dragging == "start":
            self.trim_start = min(sec, max(0.0, self.trim_end - 0.2))
        elif self._dragging == "end":
            self.trim_end = max(sec, min(self.total_duration, self.trim_start + 0.2))
        self.update()
        self.trim_changed.emit(self.trim_start, self.trim_end)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self._wave_rect()
        # Fond sombre de la boîte waveform
        painter.setPen(QPen(QColor("#33363b"), 1))
        painter.setBrush(QBrush(QColor("#181a1d")))
        painter.drawRoundedRect(rect, 4, 4)

        sx = self._sec_to_x(self.trim_start, rect)
        ex = self._sec_to_x(self.trim_end, rect)

        # Zone active entre Start et End légèrement éclaircie
        active_rect = QRectF(sx, rect.top() + 1, max(1.0, ex - sx), rect.height() - 2)
        painter.fillRect(active_rect, QColor(255, 255, 255, 10))

        # Ligne centrale
        cy = rect.center().y()
        painter.setPen(QPen(QColor("#383c42"), 1))
        painter.drawLine(QPointF(rect.left(), cy), QPointF(rect.right(), cy))

        # Dessin des crêtes audio
        if self.peaks:
            n = len(self.peaks)
            step = rect.width() / float(n)
            max_h = (rect.height() * 0.44)
            for i, p in enumerate(self.peaks):
                bx = rect.left() + i * step
                in_trim = (sx <= bx <= ex)
                color = QColor("#9ca3af") if in_trim else QColor("#4b5563")
                painter.setPen(QPen(color, max(1.0, step * 0.75)))
                h = p * max_h
                painter.drawLine(QPointF(bx, cy - h), QPointF(bx, cy + h))

        # Barres verticales orange Start et End + poignées rondes
        orange_pen = QPen(QColor("#f59e0b"), 2)
        painter.setPen(orange_pen)
        painter.drawLine(QPointF(sx, rect.top()), QPointF(sx, rect.bottom()))
        painter.drawLine(QPointF(ex, rect.top()), QPointF(ex, rect.bottom()))

        painter.setBrush(QBrush(QColor("#f59e0b")))
        painter.drawEllipse(QPointF(sx, rect.bottom()), 4.5, 4.5)
        painter.drawEllipse(QPointF(ex, rect.bottom()), 4.5, 4.5)

        # Textes Start / End sous la waveform
        font = QFont("Segoe UI", 8)
        painter.setFont(font)
        painter.setPen(QColor("#f59e0b"))
        painter.drawText(QRectF(4, rect.bottom() + 2, 70, 14), Qt.AlignmentFlag.AlignLeft, "Start")
        painter.drawText(QRectF(self.width() - 74, rect.bottom() + 2, 70, 14), Qt.AlignmentFlag.AlignRight, "End")

        painter.setPen(QColor("#9ca3af"))
        painter.drawText(QRectF(4, rect.bottom() + 14, 70, 14), Qt.AlignmentFlag.AlignLeft, f"{self.trim_start:.1f}s")
        painter.drawText(QRectF(self.width() - 74, rect.bottom() + 14, 70, 14), Qt.AlignmentFlag.AlignRight, f"{self.trim_end:.1f}s")


class SCurveWidget(QWidget):
    """Affiche les deux courbes de fondu S-Curve (Fade-In et Fade-Out) côte à côte."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(80)
        self.setMaximumHeight(98)
        self.curve_type: str = "S-Curve"

    def set_curve_type(self, curve_type: str):
        self.curve_type = curve_type
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        gap = 10.0
        w = (self.width() - gap) / 2.0
        h = self.height() - 8.0
        r1 = QRectF(0, 2, w, h)
        r2 = QRectF(w + gap, 2, w, h)

        for idx, rect in enumerate((r1, r2)):
            # Fond et grille
            painter.setPen(QPen(QColor("#33363b"), 1))
            painter.setBrush(QBrush(QColor("#181a1d")))
            painter.drawRoundedRect(rect, 4, 4)

            # Grille interne 2x2
            grid_pen = QPen(QColor("#26292e"), 1)
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()))
            painter.drawLine(QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y()))

            # Dessin de la courbe S-Curve bleue lumineuse
            path = QPainterPath()
            steps = 40
            for s in range(steps + 1):
                t = s / float(steps)
                if self.curve_type == "Linear":
                    val = t
                else:
                    val = t * t * (3.0 - 2.0 * t)
                px = rect.left() + 4 + t * (rect.width() - 8)
                py = rect.bottom() - 4 - val * (rect.height() - 8)
                if s == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)

            # Remplissage léger sous la courbe
            fill_path = QPainterPath(path)
            fill_path.lineTo(rect.right() - 4, rect.bottom() - 4)
            fill_path.lineTo(rect.left() + 4, rect.bottom() - 4)
            fill_path.closeSubpath()
            painter.fillPath(fill_path, QColor(59, 130, 246, 26))

            painter.setPen(QPen(QColor("#60a5fa"), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

            # Petit point de contrôle au milieu bas
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#64748b")))
            painter.drawEllipse(QPointF(rect.center().x(), rect.bottom()), 3.5, 3.5)


# ==============================================================================
# DELEGATE POUR LA BARRE DE PROGRESSION VISUELLE DE PRÉ-ATTENTE (PRE-WAIT)
# ==============================================================================
class CueTableDelegate(QStyledItemDelegate):
    """Dessine les lignes colorées style QLab, met en évidence de façon ultra-repérable
    la Cue en cours de lecture au plateau (indépendamment de la Cue sélectionnée pour édition),
    et affiche la barre de progression dans la colonne Pré-attente."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.project_model = model

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index):
        row = index.row()
        col = index.column()
        if not (0 <= row < len(self.project_model.cues)):
            super().paint(painter, option, index)
            return

        cue = self.project_model.cues[row]
        theme_name = self.project_model.settings.ui_theme or ""
        is_light = ("Lumineux" in theme_name or "Clair" in theme_name)
        pal_dict = CUE_ROW_COLORS_LIGHT if is_light else CUE_ROW_COLORS
        palette_info = pal_dict.get(cue.cue_type, pal_dict["Audio"])
        is_selected = (row == self.project_model.selected_index)
        is_playing = (cue.status == "Active")
        is_paused = (cue.status == "Paused")
        is_prewait = (cue.status == "Pre-Wait")

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        base_bg = QColor("#f8fafc") if is_light else QColor("#1B1D23")
        painter.fillRect(option.rect, base_bg)

        # COLONNE 0 : Fin repère vertical continu de la couleur du chapitre parent actif
        if col == 0:
            ch_cue, _ch_ord = self.project_model.get_parent_chapter_for_index(row)
            if ch_cue is not None:
                ch_hex = str(getattr(ch_cue, "chapter_color", "#2A4365") or "#2A4365")
                rail_c = QColor(ch_hex)
                if not rail_c.isValid():
                    rail_c = QColor("#2A4365")
                # Éclaircir légèrement les teintes très sombres pour rester bien lisible sur fond ardoise
                if not is_light and rail_c.lightness() < 95:
                    rail_c = rail_c.lighter(145)
                next_is_same_ch = (
                    row + 1 < len(self.project_model.cues)
                    and not self.project_model.cues[row + 1].is_chapter()
                )
                r_opt = QRectF(option.rect)
                bar_w = 4.5
                bx = r_opt.left() + (r_opt.width() - bar_w) * 0.5
                top_y = r_opt.top() + (3.0 if cue.is_chapter() else 0.0)
                bot_y = r_opt.bottom() - (0.0 if next_is_same_ch else 3.0)
                bar_rect = QRectF(bx, top_y, bar_w, max(4.0, bot_y - top_y))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(rail_c))
                if cue.is_chapter() or not next_is_same_ch:
                    painter.drawRoundedRect(bar_rect, 2.2, 2.2)
                else:
                    painter.fillRect(bar_rect, rail_c)
            painter.restore()
            return

        # 1. FOND DE LA LIGNE (Colonnes de données visibles — gère le réordonnancement drag-and-drop & masquage)
        parent_tbl = self.parent()
        hdr = parent_tbl.horizontalHeader() if isinstance(parent_tbl, QTableWidget) else None
        if hdr is not None:
            vis_data_cols = [
                hdr.logicalIndex(v) for v in range(hdr.count())
                if hdr.logicalIndex(v) > 0 and not hdr.isSectionHidden(hdr.logicalIndex(v))
            ]
            is_first_data_col = bool(vis_data_cols and col == vis_data_cols[0])
            is_last_data_col = bool(vis_data_cols and col == vis_data_cols[-1])
        else:
            is_first_data_col = (col == 1)
            is_last_data_col = (col == 8)
        row_rect = QRectF(option.rect).adjusted(
            3.0 if is_first_data_col else 0.0,
            2.0,
            -4.0 if is_last_data_col else 0.0,
            -2.0,
        )

        # Rendu dédié des lignes de type 'Chapitre' : bandeau intercalaire compact, sobre et très distinct des Cues
        if cue.is_chapter():
            ch_hex = str(getattr(cue, "chapter_color", "#2A4365") or "#2A4365")
            base_c = QColor(ch_hex)
            if not base_c.isValid():
                base_c = QColor("#2A4365")
            accent_ch = base_c.lighter(145) if (not is_light and base_c.lightness() < 105) else base_c

            # Fond ardoise sombre subtilement teinté (~22%) par la couleur du chapitre
            slate = QColor("#E2E8F0") if is_light else QColor("#1F242E")
            mix = 0.30 if is_selected else 0.22
            bg_ch = QColor(
                int(round(slate.red() * (1.0 - mix) + base_c.red() * mix)),
                int(round(slate.green() * (1.0 - mix) + base_c.green() * mix)),
                int(round(slate.blue() * (1.0 - mix) + base_c.blue() * mix)),
            )

            is_spanned_ch = bool(
                isinstance(parent_tbl, QTableWidget)
                and (parent_tbl.columnSpan(row, col) > 1 or (is_first_data_col and is_last_data_col))
            )
            rad = 6.0
            if is_spanned_ch:
                # Bandeau complet fusionné sur l'ensemble des colonnes visibles
                ch_rect = QRectF(option.rect).adjusted(3.0, 2.0, -4.0, -2.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(bg_ch))
                painter.drawRoundedRect(ch_rect, rad, rad)

                # Liseré gauche de la couleur du chapitre
                stripe = QRectF(ch_rect.left() + 1.5, ch_rect.top() + 3.0, 3.5, max(4.0, ch_rect.height() - 6.0))
                painter.setBrush(QBrush(accent_ch))
                painter.drawRoundedRect(stripe, 1.8, 1.8)

                # Bordure douce complète
                border_c = QColor("#90CDF4") if is_selected else QColor(accent_ch.red(), accent_ch.green(), accent_ch.blue(), 155)
                painter.setPen(QPen(border_c, 1.4 if is_selected else 1.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(ch_rect, rad, rad)

                # Contenu du bandeau : §  TITRE DU CHAPITRE  [CHAPITRE]  📝 note
                x_cur = ch_rect.left() + 11.0
                x_right_limit = ch_rect.right() - 8.0

                f_sym = QFont("Segoe UI", 10, QFont.Weight.Bold)
                painter.setFont(f_sym)
                painter.setPen(accent_ch if not is_light else base_c.darker(120))
                sym_w = 16.0
                painter.drawText(QRectF(x_cur, ch_rect.top(), sym_w, ch_rect.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "§")
                x_cur += sym_w + 4.0

                pill_w = 66.0 if (x_right_limit - x_cur) > 165.0 else 0.0
                note_raw = (getattr(cue, "notes", "") or "").strip()
                note_first = note_raw.splitlines()[0].strip() if note_raw else ""

                f_title = QFont("Segoe UI", 9, QFont.Weight.Bold)
                fm_t = QFontMetrics(f_title)
                title_up = cue.name.upper()
                max_title_w = max(30.0, (x_right_limit - x_cur) - (pill_w + 14.0 if pill_w else 0.0))
                if note_first and max_title_w > 220.0:
                    natural_tw = float(fm_t.horizontalAdvance(title_up)) + 10.0
                    draw_title_w = min(natural_tw, max_title_w * 0.62)
                else:
                    natural_tw = float(fm_t.horizontalAdvance(title_up)) + 10.0
                    draw_title_w = min(natural_tw, max_title_w)

                painter.setFont(f_title)
                painter.setPen(QColor("#0F172A") if is_light else QColor("#F8FAFC"))
                txt_ch = fm_t.elidedText(title_up, Qt.TextElideMode.ElideRight, max(20, int(draw_title_w)))
                painter.drawText(
                    QRectF(x_cur, ch_rect.top(), draw_title_w, ch_rect.height()),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    txt_ch,
                )
                x_cur += min(float(fm_t.horizontalAdvance(txt_ch)) + 12.0, draw_title_w + 6.0)

                if pill_w > 0.0 and (x_cur + pill_w) <= x_right_limit:
                    pill = QRectF(x_cur, ch_rect.top() + 3.5, pill_w, max(12.0, ch_rect.height() - 7.0))
                    painter.setPen(QPen(QColor(accent_ch.red(), accent_ch.green(), accent_ch.blue(), 145), 1.0))
                    painter.setBrush(QBrush(QColor(accent_ch.red(), accent_ch.green(), accent_ch.blue(), 38)))
                    painter.drawRoundedRect(pill, 5.0, 5.0)
                    f_p = QFont("Segoe UI", 7, QFont.Weight.Bold)
                    painter.setFont(f_p)
                    painter.setPen(accent_ch.lighter(120) if not is_light else base_c.darker(130))
                    painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, "CHAPITRE")
                    x_cur += pill_w + 12.0

                if note_first and (x_right_limit - x_cur) > 60.0:
                    f_n = QFont("Segoe UI", 8)
                    f_n.setItalic(True)
                    painter.setFont(f_n)
                    painter.setPen(QColor("#B45309") if is_light else QColor("#FDE68A"))
                    n_rect = QRectF(x_cur, ch_rect.top(), x_right_limit - x_cur, ch_rect.height())
                    el_n = QFontMetrics(f_n).elidedText(
                        f"📝 {note_first}", Qt.TextElideMode.ElideRight, max(20, int(n_rect.width()))
                    )
                    painter.drawText(n_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, el_n)

                painter.restore()
                return

            ch_rect = QRectF(option.rect).adjusted(
                3.0 if is_first_data_col else 0.0,
                2.0,
                -4.0 if is_last_data_col else 0.0,
                -2.0,
            )
            ch_path = QPainterPath()
            if is_first_data_col and is_last_data_col:
                ch_path.addRoundedRect(ch_rect, rad, rad)
            elif is_first_data_col:
                ch_path.moveTo(ch_rect.right(), ch_rect.top())
                ch_path.lineTo(ch_rect.left() + rad, ch_rect.top())
                ch_path.quadTo(ch_rect.left(), ch_rect.top(), ch_rect.left(), ch_rect.top() + rad)
                ch_path.lineTo(ch_rect.left(), ch_rect.bottom() - rad)
                ch_path.quadTo(ch_rect.left(), ch_rect.bottom(), ch_rect.left() + rad, ch_rect.bottom())
                ch_path.lineTo(ch_rect.right(), ch_rect.bottom())
                ch_path.closeSubpath()
            elif is_last_data_col:
                ch_path.moveTo(ch_rect.left(), ch_rect.top())
                ch_path.lineTo(ch_rect.right() - rad, ch_rect.top())
                ch_path.quadTo(ch_rect.right(), ch_rect.top(), ch_rect.right(), ch_rect.top() + rad)
                ch_path.lineTo(ch_rect.right(), ch_rect.bottom() - rad)
                ch_path.quadTo(ch_rect.right(), ch_rect.bottom(), ch_rect.right() - rad, ch_rect.bottom())
                ch_path.lineTo(ch_rect.left(), ch_rect.bottom())
                ch_path.closeSubpath()
            else:
                ch_path.addRect(ch_rect)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bg_ch))
            painter.drawPath(ch_path)

            # Liseré gauche de la couleur du chapitre sur le début du bandeau
            if is_first_data_col:
                stripe = QRectF(ch_rect.left() + 1.5, ch_rect.top() + 3.0, 3.5, max(4.0, ch_rect.height() - 6.0))
                painter.setBrush(QBrush(accent_ch))
                painter.drawRoundedRect(stripe, 1.8, 1.8)

            # Bordures haut / bas fines teintées par le chapitre
            border_c = QColor("#90CDF4") if is_selected else QColor(accent_ch.red(), accent_ch.green(), accent_ch.blue(), 155)
            painter.setPen(QPen(border_c, 1.4 if is_selected else 1.0))
            painter.drawLine(
                QPointF(ch_rect.left() + (rad if is_first_data_col else 0), ch_rect.top()),
                QPointF(ch_rect.right() - (rad if is_last_data_col else 0), ch_rect.top()),
            )
            painter.drawLine(
                QPointF(ch_rect.left() + (rad if is_first_data_col else 0), ch_rect.bottom()),
                QPointF(ch_rect.right() - (rad if is_last_data_col else 0), ch_rect.bottom()),
            )

            if col == 1:
                f_sym = QFont("Segoe UI", 10, QFont.Weight.Bold)
                painter.setFont(f_sym)
                painter.setPen(accent_ch if not is_light else base_c.darker(120))
                painter.drawText(ch_rect.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignCenter, "§")
            elif col == 2:
                f_title = QFont("Segoe UI", 9, QFont.Weight.Bold)
                painter.setFont(f_title)
                painter.setPen(QColor("#0F172A") if is_light else QColor("#F8FAFC"))
                title_rect = ch_rect.adjusted(8, 0, -4, 0)
                fm_t = QFontMetrics(f_title)
                txt_ch = fm_t.elidedText(cue.name.upper(), Qt.TextElideMode.ElideRight, max(20, int(title_rect.width())))
                painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt_ch)
            elif col == 3:
                pill = ch_rect.adjusted(10, 4, -10, -4)
                painter.setPen(QPen(QColor(accent_ch.red(), accent_ch.green(), accent_ch.blue(), 145), 1.0))
                painter.setBrush(QBrush(QColor(accent_ch.red(), accent_ch.green(), accent_ch.blue(), 38)))
                painter.drawRoundedRect(pill, 5, 5)
                f_p = QFont("Segoe UI", 7, QFont.Weight.Bold)
                painter.setFont(f_p)
                painter.setPen(accent_ch.lighter(120) if not is_light else base_c.darker(130))
                painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, "CHAPITRE")
            elif col == 4 and (getattr(cue, "notes", "") or "").strip():
                f_n = QFont("Segoe UI", 8)
                f_n.setItalic(True)
                painter.setFont(f_n)
                painter.setPen(QColor("#B45309") if is_light else QColor("#FDE68A"))
                note_first = cue.notes.strip().splitlines()[0].strip()
                n_rect = ch_rect.adjusted(8, 0, -6, 0)
                el_n = QFontMetrics(f_n).elidedText(f"📝 {note_first}", Qt.TextElideMode.ElideRight, max(20, int(n_rect.width())))
                painter.drawText(n_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, el_n)
            painter.restore()
            return

        if is_playing:
            bg_color = QColor("#22543D") if not is_selected else QColor("#276247")
        elif is_paused:
            bg_color = QColor("#5F4322") if not is_selected else QColor("#6E4E28")
        elif is_prewait:
            bg_color = QColor("#4A3F23") if not is_selected else QColor("#594B2A")
        else:
            bg_color = palette_info["bg_alt"] if is_selected else palette_info["bg"]

        # Forme arrondie aux extrémités de ligne (gauche/droite des colonnes visibles) pour un rendu carte douce macOS
        row_path = QPainterPath()
        rad = 8.0
        if is_first_data_col and is_last_data_col:
            row_path.addRoundedRect(row_rect, rad, rad)
        elif is_first_data_col:
            row_path.moveTo(row_rect.right(), row_rect.top())
            row_path.lineTo(row_rect.left() + rad, row_rect.top())
            row_path.quadTo(row_rect.left(), row_rect.top(), row_rect.left(), row_rect.top() + rad)
            row_path.lineTo(row_rect.left(), row_rect.bottom() - rad)
            row_path.quadTo(row_rect.left(), row_rect.bottom(), row_rect.left() + rad, row_rect.bottom())
            row_path.lineTo(row_rect.right(), row_rect.bottom())
            row_path.closeSubpath()
        elif is_last_data_col:
            row_path.moveTo(row_rect.left(), row_rect.top())
            row_path.lineTo(row_rect.right() - rad, row_rect.top())
            row_path.quadTo(row_rect.right(), row_rect.top(), row_rect.right(), row_rect.top() + rad)
            row_path.lineTo(row_rect.right(), row_rect.bottom() - rad)
            row_path.quadTo(row_rect.right(), row_rect.bottom(), row_rect.right() - rad, row_rect.bottom())
            row_path.lineTo(row_rect.left(), row_rect.bottom())
            row_path.closeSubpath()
        else:
            row_path.addRect(row_rect)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg_color))
        painter.drawPath(row_path)

        if is_playing:
            eff_dur = (cue.trim_end - cue.trim_start) if (cue.cue_type in ("Audio", "Vidéo") and cue.trim_end > cue.trim_start) else cue.duration
            if eff_dur > 0 and col in (2, 6):
                prog_ratio = max(0.0, min(1.0, cue.elapsed_time / eff_dur))
                prog_w = row_rect.width() * prog_ratio
                if prog_w > 1.0:
                    painter.fillRect(
                        QRectF(row_rect.left(), row_rect.top(), prog_w, row_rect.height()),
                        QColor(104, 211, 145, 55),
                    )

        # 2. MARQUEUR PASTEL GAUCHE (Première colonne visible de données)
        if is_first_data_col:
            if is_playing:
                accent_c = QColor("#68D391")
            elif is_paused:
                accent_c = QColor("#FBD38D")
            elif is_prewait:
                accent_c = QColor("#FDE68A")
            elif is_selected:
                accent_c = QColor("#90CDF4")
            else:
                accent_c = palette_info.get("accent", QColor("#94A3B8"))
            pill_bar = QRectF(row_rect.left() + 2.5, row_rect.top() + 5.0, 3.5, max(6.0, row_rect.height() - 10.0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(accent_c))
            painter.drawRoundedRect(pill_bar, 2.0, 2.0)

        # 3. BORDURES SUBTILES HAUT / BAS (Pastel si Active/Pause/Sélectionnée, sinon 1px rgba doux)
        if is_playing:
            border_pen = QPen(QColor("#68D391"), 1.5)
        elif is_paused:
            border_pen = QPen(QColor("#FBD38D"), 1.5)
        elif is_selected:
            border_pen = QPen(QColor("#90CDF4"), 1.5)
        else:
            border_pen = QPen(QColor(255, 255, 255, 20) if not is_light else palette_info["border"], 1.0)
        painter.setPen(border_pen)
        painter.drawLine(QPointF(row_rect.left() + (rad if is_first_data_col else 0), row_rect.top()),
                         QPointF(row_rect.right() - (rad if is_last_data_col else 0), row_rect.top()))
        painter.drawLine(QPointF(row_rect.left() + (rad if is_first_data_col else 0), row_rect.bottom()),
                         QPointF(row_rect.right() - (rad if is_last_data_col else 0), row_rect.bottom()))

        # Séparateur vertical ultra-léger entre colonnes de données
        if not is_last_data_col:
            painter.setPen(QPen(QColor(255, 255, 255, 14) if not is_light else QColor(148, 163, 184, 60), 1))
            painter.drawLine(QPointF(row_rect.right(), row_rect.top() + 5), QPointF(row_rect.right(), row_rect.bottom() - 5))

        # Colonne 5 : Pré-attente avec barre de progression pastel arrondie
        if col == 5 and cue.pre_wait > 0.0:
            if cue.status == "Pre-Wait":
                ratio = max(0.0, min(1.0, cue.pre_wait_elapsed / max(0.01, cue.pre_wait)))
                elapsed_disp = cue.pre_wait_elapsed
            elif cue.status == "Active":
                ratio = 1.0
                elapsed_disp = cue.pre_wait
            else:
                ratio = 0.0
                elapsed_disp = 0.0

            if ratio > 0.0 or cue.status == "Pre-Wait":
                bar_rect = QRectF(
                    row_rect.left() + 10,
                    row_rect.top() + 4,
                    row_rect.width() - 20,
                    13,
                )
                painter.setPen(QPen(QColor(255, 255, 255, 24), 1))
                painter.setBrush(QBrush(QColor("#1B1D23")))
                painter.drawRoundedRect(bar_rect, 6, 6)

                fill_w = max(6.0, bar_rect.width() * ratio)
                fill_rect = QRectF(bar_rect.left(), bar_rect.top(), fill_w, bar_rect.height())
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor("#48BB78")))
                painter.drawRoundedRect(fill_rect, 6, 6)

                pct_font = QFont("Segoe UI", 8, QFont.Weight.Bold)
                painter.setFont(pct_font)
                painter.setPen(QColor("#F0FFF4"))
                painter.drawText(bar_rect, Qt.AlignmentFlag.AlignCenter, f"{int(round(ratio * 100))}%")

                sub_rect = QRectF(
                    row_rect.left() + 4,
                    row_rect.top() + 18,
                    row_rect.width() - 8,
                    14,
                )
                sub_font = QFont("Segoe UI", 8)
                painter.setFont(sub_font)
                painter.setPen(QColor("#A7F3D0"))
                sub_text = f"{Cue.format_time_short(elapsed_disp)} / {Cue.format_time_short(cue.pre_wait)}"
                painter.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, sub_text)
                painter.restore()
                return

        # Colonne 8 (Statut) : Pastille pilule pastel douce
        if col == 8 and (is_playing or is_paused or is_prewait):
            pill_rect = QRectF(row_rect.adjusted(6, 5, -8, -5))
            if is_playing:
                painter.setPen(QPen(QColor("#68D391"), 1.2))
                painter.setBrush(QBrush(QColor("#22543D")))
                pill_txt = "▶ EN COURS"
                txt_col = QColor("#F0FFF4")
            elif is_paused:
                painter.setPen(QPen(QColor("#FBD38D"), 1.2))
                painter.setBrush(QBrush(QColor("#5F4322")))
                pill_txt = "⏸ PAUSE"
                txt_col = QColor("#FFFBEB")
            else:
                painter.setPen(QPen(QColor("#FDE68A"), 1.2))
                painter.setBrush(QBrush(QColor("#4A3F23")))
                pill_txt = "⏳ WAIT"
                txt_col = QColor("#FEF3C7")
            painter.drawRoundedRect(pill_rect, 7, 7)
            pfont = QFont("Segoe UI", 8, QFont.Weight.Bold)
            painter.setFont(pfont)
            painter.setPen(txt_col)
            painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, pill_txt)
            painter.restore()
            return

        # Rendu du texte de la cellule
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        if col == 1:
            if is_playing:
                text = f"▶ {text}"
            elif is_paused:
                text = f"⏸ {text}"
            elif is_selected:
                text = f"• {text}"

        font = QFont("Segoe UI", 10)
        if col in (1, 2) or is_playing or is_paused or (col == 6 and text.strip() == "∞"):
            font.setBold(True)
        if col == 6 and text.strip() == "∞":
            font.setPointSize(13)

        if is_playing:
            painter.setPen(QColor("#9AE6B4") if col in (1, 6) else QColor("#F0FFF4"))
        elif is_paused:
            painter.setPen(QColor("#FBD38D"))
        elif is_selected and col == 1:
            painter.setPen(QColor("#1d4ed8") if is_light else QColor("#90CDF4"))
        elif col == 6 and text.strip() == "∞":
            painter.setPen(QColor("#0284c7") if is_light else QColor("#7DD3FC"))
        elif col == 10:
            font.setItalic(True)
            font.setPointSize(9)
            painter.setPen(QColor("#b45309") if is_light else QColor("#FDE68A"))
        else:
            painter.setPen(QColor("#0f172a") if is_light else (QColor("#94A3B8") if col in (3, 5, 7, 8, 9) else QColor("#F1F5F9")))

        painter.setFont(font)
        align = Qt.AlignmentFlag.AlignVCenter
        if col == 2 and (getattr(cue, "notes", "") or "").strip():
            note_first = (cue.notes or "").strip().splitlines()[0].strip()
            name_rect = row_rect.adjusted(12, 2, -6, -max(14.0, row_rect.height() * 0.44))
            note_rect = row_rect.adjusted(12, max(16.0, row_rect.height() * 0.50), -6, -2)
            fm_name = QFontMetrics(font)
            elided_name = fm_name.elidedText(text, Qt.TextElideMode.ElideRight, max(20, int(name_rect.width())))
            painter.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_name)
            note_font = QFont("Segoe UI", 8)
            note_font.setItalic(True)
            painter.setFont(note_font)
            painter.setPen(QColor("#b45309") if is_light else QColor("#FDE68A"))
            fm_note = QFontMetrics(note_font)
            elided_note = fm_note.elidedText(f"📝 {note_first}", Qt.TextElideMode.ElideRight, max(20, int(note_rect.width())))
            painter.drawText(note_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_note)
        else:
            if col in (2, 4, 10):
                align |= Qt.AlignmentFlag.AlignLeft
                text_rect = row_rect.adjusted(12 if is_first_data_col else 10, 0, -6, 0)
            else:
                align |= Qt.AlignmentFlag.AlignCenter
                text_rect = row_rect.adjusted(10 if is_first_data_col else 4, 0, -6 if is_last_data_col else -4, 0)
            painter.drawText(text_rect, align, text)
        painter.restore()

    def createEditor(self, parent, option, index):
        row = index.row()
        is_ch = (0 <= row < len(self.project_model.cues) and self.project_model.cues[row].is_chapter())
        if index.column() != 2 and not is_ch:
            return None
        editor = QLineEdit(parent)
        editor.setProperty("qstack_inline_editor", True)
        editor.setStyleSheet("""
            QLineEdit {
                background-color: #262A35;
                color: #F1F5F9;
                border: 1px solid #90CDF4;
                border-radius: 5px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        return editor


def _apply_horizontal_wheel_scroll(view, event, px_per_notch: int = 72) -> bool:
    """Redirige un événement molette (angleDelta().y(), angleDelta().x() ou pixelDelta())
    vers la horizontalScrollBar() d'une vue scrollable (QTableWidget, QListWidget, QScrollArea)
    de manière fluide, tout en gardant l'en-tête horizontal synchronisé."""
    hbar = view.horizontalScrollBar() if hasattr(view, "horizontalScrollBar") else None
    if hbar is None or hbar.maximum() <= hbar.minimum():
        return False

    px = event.pixelDelta()
    ang = event.angleDelta()

    if abs(px.x()) >= abs(px.y()) and px.x() != 0:
        px_delta = px.x()
    elif px.y() != 0:
        px_delta = px.y()
    else:
        px_delta = 0

    if abs(ang.x()) >= abs(ang.y()) and ang.x() != 0:
        ang_delta = ang.x()
    elif ang.y() != 0:
        ang_delta = ang.y()
    else:
        ang_delta = 0

    if px_delta == 0 and ang_delta == 0:
        return False

    h_mode_fn = getattr(view, "horizontalScrollMode", None)
    is_pixel_mode = (not callable(h_mode_fn)) or (h_mode_fn() == QAbstractItemView.ScrollMode.ScrollPerPixel)
    if is_pixel_mode:
        if px_delta != 0:
            step = -int(round(px_delta))
        else:
            raw = -(float(ang_delta) / 120.0) * float(px_per_notch)
            step = int(round(raw))
            if step == 0:
                step = -1 if ang_delta > 0 else 1
    else:
        ref = px_delta if px_delta != 0 else ang_delta
        step = -1 if ref > 0 else 1

    new_val = max(hbar.minimum(), min(hbar.maximum(), hbar.value() + step))
    if new_val != hbar.value():
        hbar.setValue(new_val)
    hdr_fn = getattr(view, "horizontalHeader", None)
    hdr = hdr_fn() if callable(hdr_fn) else None
    if hdr is not None and hdr.viewport() is not None:
        hdr.viewport().update()
    event.accept()
    return True


class ReorderableCueTable(QTableWidget):
    """Tableau de Cues permettant :
    - De réordonner les Cues à la volée par simple cliqué-déplacé (Drag & Drop interne des lignes)
    - De renommer une Cue en ligne (double-clic sur la colonne Nom ou F2) et de la supprimer via Suppr (+ Ctrl+Z)
    - De défiler horizontalement à la molette (Maj + Molette, molette horizontale, ou molette directe lorsque
      la barre verticale n'a pas besoin de défiler, y compris dans l'espace vide sous la dernière Cue)
    - De glisser-déposer directement un média depuis le Media Bin ou l'Explorateur Windows
      sur une ligne existante (affectation) ou dans la zone libre (création d'une nouvelle Cue Audio/Vidéo/Image)."""

    sig_row_moved = pyqtSignal(int, int)
    sig_external_files_dropped = pyqtSignal(int, list)  # (target_row, [file_paths])
    sig_delete_requested = pyqtSignal()
    sig_rename_requested = pyqtSignal()

    def __init__(self, rows: int, cols: int, parent=None):
        super().__init__(rows, cols, parent)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.viewport().installEventFilter(self)
        hdr = self.horizontalHeader()
        if hdr is not None:
            hdr.installEventFilter(self)
            if hdr.viewport() is not None:
                hdr.viewport().installEventFilter(self)
        self._drag_source_row: int = -1
        self._drag_hover_row: int = -1
        self._ext_drop_hover_row: int = -1
        self._drag_start_pos = None
        self._edit_locked: bool = False

    def _handle_wheel_event(self, event) -> bool:
        hbar = self.horizontalScrollBar()
        if hbar is None or hbar.maximum() <= hbar.minimum():
            return False
        vbar = self.verticalScrollBar()
        can_v = (vbar is not None and vbar.maximum() > vbar.minimum())
        mods = event.modifiers()
        is_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        ang = event.angleDelta()
        px = event.pixelDelta()
        is_native_h = (abs(ang.x()) > abs(ang.y()) and ang.x() != 0) or (
            abs(px.x()) > abs(px.y()) and px.x() != 0
        )
        if is_shift or is_native_h or (not can_v):
            return _apply_horizontal_wheel_scroll(self, event, px_per_notch=68)
        return False

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            hdr = self.horizontalHeader()
            hdr_vp = hdr.viewport() if hdr is not None else None
            if obj in (self.viewport(), hdr, hdr_vp):
                if self._handle_wheel_event(event):
                    return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event):
        if self._handle_wheel_event(event):
            return
        super().wheelEvent(event)

    def set_edit_locked(self, locked: bool):
        self._edit_locked = bool(locked)
        self.setAcceptDrops(not self._edit_locked)
        self.viewport().setAcceptDrops(not self._edit_locked)

    def keyPressEvent(self, event):
        if self.state() == QAbstractItemView.State.EditingState:
            super().keyPressEvent(event)
            return
        if self._edit_locked and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_F2):
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete:
            self.sig_delete_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_F2:
            self.sig_rename_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if self._edit_locked:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if self._edit_locked:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            row = self.rowAt(int(event.position().y()))
            if row != self._ext_drop_hover_row:
                self._ext_drop_hover_row = row
                self.viewport().update()
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event):
        self._ext_drop_hover_row = -1
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        if self._edit_locked:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            target_row = self.rowAt(int(event.position().y()))
            self._ext_drop_hover_row = -1
            self.viewport().update()
            files = [
                u.toLocalFile()
                for u in event.mimeData().urls()
                if u.isLocalFile() and os.path.isfile(u.toLocalFile())
            ]
            if files:
                self.sig_external_files_dropped.emit(target_row, files)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def mousePressEvent(self, event):
        if self.state() == QAbstractItemView.State.EditingState:
            super().mousePressEvent(event)
            return
        if not self._edit_locked and event.button() == Qt.MouseButton.LeftButton:
            row = self.rowAt(int(event.position().y()))
            if row >= 0:
                self._drag_source_row = row
                self._drag_hover_row = row
                self._drag_start_pos = event.position()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.state() == QAbstractItemView.State.EditingState:
            super().mouseMoveEvent(event)
            return
        if (event.buttons() & Qt.MouseButton.LeftButton) and self._drag_source_row >= 0 and self._drag_start_pos is not None:
            if (event.position() - self._drag_start_pos).manhattanLength() > 10:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                hover = self.rowAt(int(event.position().y()))
                if hover < 0:
                    hover = self.rowCount() - 1 if event.position().y() > 0 else 0
                if hover != self._drag_hover_row:
                    self._drag_hover_row = hover
                    self.viewport().update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.state() == QAbstractItemView.State.EditingState:
            self._drag_source_row = -1
            self._drag_hover_row = -1
            self._drag_start_pos = None
            super().mouseReleaseEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton and self._drag_source_row >= 0:
            self.unsetCursor()
            src = self._drag_source_row
            dst = self._drag_hover_row
            self._drag_source_row = -1
            self._drag_hover_row = -1
            self._drag_start_pos = None
            self.viewport().update()
            if src >= 0 and dst >= 0 and src != dst:
                self.sig_row_moved.emit(src, dst)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drag_source_row >= 0 and self._drag_hover_row >= 0 and self._drag_source_row != self._drag_hover_row:
            painter = QPainter(self.viewport())
            painter.setPen(QPen(QColor("#38bdf8"), 3))
            rect = self.visualRect(self.model().index(self._drag_hover_row, 0))
            y = rect.bottom() if self._drag_hover_row > self._drag_source_row else rect.top()
            painter.drawLine(0, y, self.viewport().width(), y)
        elif self._ext_drop_hover_row >= 0 and self._ext_drop_hover_row < self.rowCount():
            painter = QPainter(self.viewport())
            r_left = self.visualRect(self.model().index(self._ext_drop_hover_row, 0))
            row_rect = QRectF(2, r_left.top() + 1, self.viewport().width() - 4, r_left.height() - 2)
            painter.setPen(QPen(QColor("#38bdf8"), 2))
            painter.setBrush(QBrush(QColor(56, 189, 248, 35)))
            painter.drawRoundedRect(row_rect, 4, 4)


# ==============================================================================
# VUE 2 : DASHBOARD MATRIX (STYLE MILLUMIN) SYNCHRONISÉE EN TEMPS RÉEL
# ==============================================================================
class DashboardLayerHeaderWidget(QFrame):
    """Panneau de contrôle gauche d'une ligne Layer Vidéo dans le Dashboard Millumin :
    - Pastille couleur dédiée au Layer (cliquable, reflétée sur les Surfaces/Maps)
    - Œil de visibilité (👁) & Cadenas de verrouillage (🔒)
    - Sélection explicite du Layer au clic (mise en surbrillance + édition dans l'Inspecteur)
    - Fader d'opacité (0..100%), Blend Mode et Surface cible."""

    sig_layer_selected = pyqtSignal(str)  # layer.id

    def __init__(self, layer: VideoLayer, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.layer = layer
        self.model = model
        self._updating = False
        self._inline_editing = False
        self._is_selected = False
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
        self._build_ui()

    def set_selected(self, selected: bool):
        self._is_selected = bool(selected)
        lcol = self.model.get_layer_color(self.layer.name)
        if self._is_selected:
            self.setStyleSheet(f"""
                QFrame {{
                    background-color: #273549;
                    border-left: 4px solid {lcol};
                    border-top: 1px solid {lcol};
                    border-bottom: 1px solid {lcol};
                    border-right: 2px solid {lcol};
                }}
                QLabel {{ background: transparent; border: none; }}
            """)
        else:
            self.setStyleSheet(f"""
                QFrame {{
                    background-color: #23262F;
                    border-left: 4px solid {lcol};
                    border-right: 1px solid rgba(255, 255, 255, 0.08);
                    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
                }}
                QLabel {{ background: transparent; border: none; }}
            """)

    def _build_ui(self):
        self.set_selected(False)
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(6, 5, 8, 5)
        vbox.setSpacing(4)

        # Ligne 1 : Pastille couleur + Œil + Cadenas + Nom du Layer + ↑/↓ + Badge Surface cible
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        self.btn_layer_color = QPushButton("", self)
        self.btn_layer_color.setFixedSize(14, 14)
        self.btn_layer_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_layer_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_layer_color.setToolTip("Choisir la couleur dédiée de ce Layer (reflétée sur les Surfaces/Maps)")
        self.btn_layer_color.clicked.connect(self._pick_layer_color)

        self.btn_eye = QPushButton("👁", self)
        self.btn_eye.setCheckable(True)
        self.btn_eye.setChecked(self.layer.visible)
        self.btn_eye.setFixedSize(23, 21)
        self.btn_eye.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eye.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_eye.setToolTip("Afficher / Masquer ce Layer vidéo en temps réel")
        self.btn_eye.toggled.connect(self._on_eye_toggled)

        self.btn_lock = QPushButton("🔒" if self.layer.locked else "🔓", self)
        self.btn_lock.setCheckable(True)
        self.btn_lock.setChecked(self.layer.locked)
        self.btn_lock.setFixedSize(23, 21)
        self.btn_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_lock.setToolTip("Verrouiller / Déverrouiller ce Layer")
        self.btn_lock.toggled.connect(self._on_lock_toggled)

        self.lbl_name = QLabel(f"🎬 {self.layer.name}", self)
        self.lbl_name.setStyleSheet("color: #F1F5F9; font-weight: 600; font-size: 11px;")
        self.lbl_name.setToolTip(
            "Double-clic ou F2 : renommer en ligne • Suppr : supprimer (Ctrl+Z annule) • Clic droit : options"
        )

        self.ed_name = QLineEdit(self)
        self.ed_name.setProperty("qstack_inline_editor", True)
        self.ed_name.setFixedHeight(20)
        self.ed_name.setStyleSheet("""
            QLineEdit {
                background-color: #1B1D23;
                color: #F1F5F9;
                border: 1px solid #90CDF4;
                border-radius: 5px;
                padding: 0px 5px;
                min-height: 18px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        self.ed_name.returnPressed.connect(self._commit_inline_rename)
        self.ed_name.installEventFilter(self)
        self.ed_name.hide()

        self.btn_move_up = QPushButton("↑", self)
        self.btn_move_up.setFixedSize(18, 20)
        self.btn_move_up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_move_up.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_move_up.setToolTip("Monter ce Layer vers le 1er plan (Dessus)")
        self.btn_move_up.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #90CDF4;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 5px;
                font-size: 10px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
            QPushButton:disabled { color: #475569; background-color: #20232B; }
        """)
        self.btn_move_up.clicked.connect(lambda: self.model.move_layer_by_id(self.layer.id, -1))

        self.btn_move_down = QPushButton("↓", self)
        self.btn_move_down.setFixedSize(18, 20)
        self.btn_move_down.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_move_down.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_move_down.setToolTip("Descendre ce Layer vers le fond (Dessous)")
        self.btn_move_down.setStyleSheet(self.btn_move_up.styleSheet())
        self.btn_move_down.clicked.connect(lambda: self.model.move_layer_by_id(self.layer.id, 1))

        self.btn_surface_badge = QPushButton(self._short_surface_name(self.layer.surface_name), self)
        self.btn_surface_badge.setFixedHeight(20)
        self.btn_surface_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_surface_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_surface_badge.setToolTip(
            f"Surface cible : {self.layer.surface_name}\nCliquez pour router ce Layer vers une autre Surface de mapping."
        )
        self.btn_surface_badge.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 6px;
                padding: 1px 6px;
                font-size: 9px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #34537D;
                border-color: #90CDF4;
            }
        """)
        self.btn_surface_badge.clicked.connect(self._on_surface_badge_clicked)

        top_row.addWidget(self.btn_layer_color)
        top_row.addWidget(self.btn_eye)
        top_row.addWidget(self.btn_lock)
        top_row.addWidget(self.lbl_name, 1)
        top_row.addWidget(self.ed_name, 1)
        top_row.addWidget(self.btn_move_up)
        top_row.addWidget(self.btn_move_down)
        top_row.addWidget(self.btn_surface_badge)
        vbox.addLayout(top_row)

        # Ligne 2 : Fader d'opacité (0..100%) + Valeur % + Sélecteur Blend Mode
        self.bot_widget = QWidget(self)
        self.bot_widget.setStyleSheet("background: transparent; border: none;")
        bot_row = QHBoxLayout(self.bot_widget)
        bot_row.setContentsMargins(0, 0, 0, 0)
        bot_row.setSpacing(5)

        lbl_op_icon = QLabel("Op:", self.bot_widget)
        lbl_op_icon.setStyleSheet("color: #9ca3af; font-size: 10px;")

        self.sl_opacity = QSlider(Qt.Orientation.Horizontal, self.bot_widget)
        self.sl_opacity.setRange(0, 100)
        self.sl_opacity.setValue(int(self.layer.opacity))
        self.sl_opacity.setFixedHeight(16)
        self.sl_opacity.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sl_opacity.setToolTip("Fader d'opacité maître du Layer (0 à 100 % — pilotable en OSC via /layer/{name}/opacity)")
        self.sl_opacity.setStyleSheet("""
            QSlider::groove:horizontal {
                height: 4px;
                background: #2d333b;
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal {
                background: #38bdf8;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #e0f2fe;
                border: 1px solid #0284c7;
                width: 10px;
                margin: -4px 0;
                border-radius: 5px;
            }
        """)
        self.sl_opacity.valueChanged.connect(self._on_opacity_changed)

        self.lbl_opacity_val = QLabel(f"{int(self.layer.opacity)}%", self.bot_widget)
        self.lbl_opacity_val.setFixedWidth(32)
        self.lbl_opacity_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_opacity_val.setStyleSheet("color: #7dd3fc; font-weight: bold; font-size: 10px;")

        self.cb_blend = QComboBox(self.bot_widget)
        self.cb_blend.addItems(["Normal", "Add", "Multiply", "Screen"])
        cur_bm = "Add" if "Add" in self.layer.blend_mode else self.layer.blend_mode
        self.cb_blend.setCurrentText(cur_bm if cur_bm in ("Normal", "Add", "Multiply", "Screen") else "Normal")
        self.cb_blend.setFixedHeight(20)
        self.cb_blend.setFixedWidth(74)
        self.cb_blend.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cb_blend.setToolTip("Mode de fusion (Blend Mode) GPU du Layer")
        self.cb_blend.setStyleSheet("""
            QComboBox {
                background-color: #232830;
                color: #e5e7eb;
                border: 1px solid #374151;
                border-radius: 3px;
                padding: 1px 4px;
                font-size: 10px;
                min-height: 16px;
            }
        """)
        self.cb_blend.currentTextChanged.connect(self._on_blend_changed)

        bot_row.addWidget(lbl_op_icon)
        bot_row.addWidget(self.sl_opacity, 1)
        bot_row.addWidget(self.lbl_opacity_val)
        bot_row.addWidget(self.cb_blend)
        vbox.addWidget(self.bot_widget)

        self._apply_button_styles()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "bot_widget"):
            self.bot_widget.setVisible(self.height() >= 48)

    @staticmethod
    def _short_surface_name(surf_name: str) -> str:
        if not surf_name:
            return "Surface 1"
        return surf_name if len(surf_name) <= 18 else surf_name[:17] + "…"

    def _apply_button_styles(self):
        if self.layer.visible:
            self.btn_eye.setStyleSheet("""
                QPushButton {
                    background-color: #14532d;
                    color: #86efac;
                    border: 1px solid #22c55e;
                    border-radius: 3px;
                    font-size: 11px;
                }
            """)
        else:
            self.btn_eye.setStyleSheet("""
                QPushButton {
                    background-color: #27272a;
                    color: #71717a;
                    border: 1px solid #3f3f46;
                    border-radius: 3px;
                    font-size: 11px;
                }
            """)
        if self.layer.locked:
            self.btn_lock.setText("🔒")
            self.btn_lock.setStyleSheet("""
                QPushButton {
                    background-color: #7c2d12;
                    color: #fdba74;
                    border: 1px solid #f97316;
                    border-radius: 3px;
                    font-size: 10px;
                }
            """)
        else:
            self.btn_lock.setText("🔓")
            self.btn_lock.setStyleSheet("""
                QPushButton {
                    background-color: #232830;
                    color: #9ca3af;
                    border: 1px solid #374151;
                    border-radius: 3px;
                    font-size: 10px;
                }
            """)
        self.sl_opacity.setEnabled(not self.layer.locked)
        self.cb_blend.setEnabled(not self.layer.locked)
        lcol = self.model.get_layer_color(self.layer.name)
        if hasattr(self, "btn_layer_color"):
            self.btn_layer_color.setStyleSheet(
                f"QPushButton {{ background-color: {lcol}; border: 1px solid rgba(255,255,255,0.55); border-radius: 7px; padding: 0px; }}"
                f"QPushButton:hover {{ border: 2px solid #ffffff; }}"
            )
            self.btn_layer_color.setEnabled(not self.layer.locked)
        if hasattr(self, "btn_surface_badge"):
            self.btn_surface_badge.setStyleSheet(f"""
                QPushButton {{
                    background-color: #243247;
                    color: #EBF8FF;
                    border: 1px solid {lcol};
                    border-radius: 6px;
                    padding: 1px 6px;
                    font-size: 9px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #34537D;
                    border-color: #FFFFFF;
                }}
            """)
        self.set_selected(self._is_selected)
        idx = self.model.get_layer_index(self.layer.name)
        n_lyrs = len(self.model.layers)
        if hasattr(self, "btn_move_up"):
            self.btn_move_up.setEnabled(not self.layer.locked and idx > 0)
        if hasattr(self, "btn_move_down"):
            self.btn_move_down.setEnabled(not self.layer.locked and 0 <= idx < n_lyrs - 1)

    def sync_from_layer(self):
        self._updating = True
        self.btn_eye.setChecked(self.layer.visible)
        self.btn_lock.setChecked(self.layer.locked)
        self.lbl_name.setText(f"🎬 {self.layer.name}")
        self.btn_surface_badge.setText(self._short_surface_name(self.layer.surface_name))
        self.btn_surface_badge.setToolTip(
            f"Surface cible : {self.layer.surface_name}\nCliquez pour router ce Layer vers une autre Surface de mapping."
        )
        self.sl_opacity.setValue(int(self.layer.opacity))
        self.lbl_opacity_val.setText(f"{int(self.layer.opacity)}%")
        cur_bm = "Add" if "Add" in self.layer.blend_mode else self.layer.blend_mode
        self.cb_blend.setCurrentText(cur_bm if cur_bm in ("Normal", "Add", "Multiply", "Screen") else "Normal")
        self._apply_button_styles()
        self._updating = False

    def _on_eye_toggled(self, checked: bool):
        if self._updating:
            return
        self.layer.visible = checked
        self._apply_button_styles()
        self.model.notify_layers_changed()

    def _on_lock_toggled(self, checked: bool):
        if self._updating:
            return
        self.layer.locked = checked
        self._apply_button_styles()
        self.model.notify_layers_changed()

    def _on_opacity_changed(self, val: int):
        if self._updating:
            return
        self.layer.opacity = int(val)
        self.lbl_opacity_val.setText(f"{int(val)}%")
        self.model.notify_layers_changed()

    def _on_blend_changed(self, txt: str):
        if self._updating:
            return
        self.layer.blend_mode = txt
        self.model.notify_layers_changed()

    def _on_surface_badge_clicked(self):
        if self.layer.locked or not self.model.surfaces:
            return
        names = [s.name for s in self.model.surfaces]
        try:
            cur_idx = names.index(self.layer.surface_name)
        except ValueError:
            cur_idx = 0
        next_surf = names[(cur_idx + 1) % len(names)]
        self.layer.surface_name = next_surf
        self.sync_from_layer()
        self.model.notify_layers_changed()

    def _pick_layer_color(self):
        self.sig_layer_selected.emit(self.layer.id)
        if self.layer.locked:
            return
        cur_col = QColor(self.model.get_layer_color(self.layer.name))
        picked = QColorDialog.getColor(cur_col, self, f"Couleur du Layer — {self.layer.name}")
        if picked.isValid():
            self.model.set_layer_color(self.layer.id, picked.name())

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.sig_layer_selected.emit(self.layer.id)
            self.setFocus()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_inline_rename()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if self._inline_editing:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_F2:
            self.start_inline_rename()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete:
            self._on_delete_clicked()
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
        idx = self.model.get_layer_index(self.layer.name)
        n_lyrs = len(self.model.layers)
        enabled = not self.layer.locked
        menu = QMenu(self)
        act_ren = menu.addAction("Renommer\tF2")
        act_ren.setEnabled(enabled)
        act_ren.triggered.connect(self.start_inline_rename)

        act_col = menu.addAction("🎨 Couleur du Layer...")
        act_col.setEnabled(enabled)
        act_col.triggered.connect(self._pick_layer_color)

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
        act_del.triggered.connect(self._on_delete_clicked)
        menu.exec(self.mapToGlobal(pos))

    def start_inline_rename(self):
        if self.layer.locked or self._inline_editing:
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
            self.sync_from_layer()
            self.setFocus()

    def _cancel_inline_rename(self):
        if not self._inline_editing:
            return
        self._inline_editing = False
        self.ed_name.hide()
        self.lbl_name.show()
        self.sync_from_layer()
        self.setFocus()

    def _on_rename_clicked(self):
        self.start_inline_rename()

    def _on_delete_clicked(self):
        if self.layer.locked or len(self.model.layers) <= 1:
            return
        self.model.remove_layer_by_id(self.layer.id)


class DashboardStaticTrackHeaderWidget(QFrame):
    """En-tête gauche pour les pistes 'Audio Master' et 'OSC / Art-Net' dans le Dashboard,
    incluant également un cadenas de verrouillage (🔒) pour éviter toute modification accidentelle."""

    def __init__(self, track_kind: str, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.track_kind = track_kind  # "audio" ou "network"
        self.model = model
        self._build_ui()

    def _is_locked(self) -> bool:
        if self.track_kind == "audio":
            return bool(getattr(self.model.settings, "audio_track_locked", False))
        return bool(getattr(self.model.settings, "network_track_locked", False))

    def _set_locked(self, locked: bool):
        if self.track_kind == "audio":
            self.model.settings.audio_track_locked = bool(locked)
            t_name = "Audio Master"
        else:
            self.model.settings.network_track_locked = bool(locked)
            t_name = "OSC / Art-Net"
        self._apply_lock_style()
        self.model.notify_layers_changed()
        self.model.log(f"Piste '{t_name}' {'verrouillée (🔒)' if locked else 'déverrouillée (🔓)'}")

    def _build_ui(self):
        self.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border-right: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            }
            QLabel {
                background: transparent;
                border: none;
            }
        """)
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(8, 5, 8, 5)
        vbox.setSpacing(3)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(5)

        self.btn_lock = QPushButton("🔒" if self._is_locked() else "🔓", self)
        self.btn_lock.setCheckable(True)
        self.btn_lock.setChecked(self._is_locked())
        self.btn_lock.setFixedSize(22, 20)
        self.btn_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_lock.setToolTip("Verrouiller / Déverrouiller cette piste contre les modifications accidentelles")
        self.btn_lock.toggled.connect(self._set_locked)

        if self.track_kind == "audio":
            title = QLabel("🔊 Audio Master", self)
            title.setStyleSheet("color: #A7F3D0; font-weight: 700; font-size: 11px;")
            badge = QLabel("Waveform", self)
            badge.setStyleSheet("""
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid rgba(104, 211, 145, 0.45);
                border-radius: 6px;
                padding: 1px 6px;
                font-size: 9px;
                font-weight: 600;
            """)
            dev_txt = self.model.settings.default_audio_device or "WASAPI Master"
            self.lbl_sub = QLabel(f"Sortie : {dev_txt}", self)
            self.lbl_sub.setStyleSheet("color: #94A3B8; font-size: 10px;")
        else:
            title = QLabel("🌐 OSC / Art-Net", self)
            title.setStyleSheet("color: #FDBA74; font-weight: 700; font-size: 11px;")
            badge = QLabel("DMX • 6454", self)
            badge.setStyleSheet("""
                background-color: #3D2E29;
                color: #FED7AA;
                border: 1px solid rgba(253, 186, 116, 0.45);
                border-radius: 6px;
                padding: 1px 6px;
                font-size: 9px;
                font-weight: 600;
            """)
            self.lbl_sub = QLabel(f"OSC In:{self.model.osc_listen_port} | Art-Net Univ {self.model.artnet_universe}", self)
            self.lbl_sub.setStyleSheet("color: #94A3B8; font-size: 10px;")

        top_row.addWidget(self.btn_lock)
        top_row.addWidget(title)
        top_row.addStretch()
        top_row.addWidget(badge)
        vbox.addLayout(top_row)
        vbox.addWidget(self.lbl_sub)
        self._apply_lock_style()

    def _apply_lock_style(self):
        locked = self._is_locked()
        self.btn_lock.blockSignals(True)
        self.btn_lock.setChecked(locked)
        self.btn_lock.blockSignals(False)
        if locked:
            self.btn_lock.setText("🔒")
            self.btn_lock.setStyleSheet("""
                QPushButton {
                    background-color: #5F4322;
                    color: #FBD38D;
                    border: 1px solid rgba(251, 211, 141, 0.50);
                    border-radius: 6px;
                    font-size: 10px;
                }
            """)
        else:
            self.btn_lock.setText("🔓")
            self.btn_lock.setStyleSheet("""
                QPushButton {
                    background-color: #2B2F3A;
                    color: #94A3B8;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 6px;
                    font-size: 10px;
                }
                QPushButton:hover {
                    background-color: #353B48;
                    color: #F1F5F9;
                }
            """)

    def sync_lock_state(self):
        self._apply_lock_style()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "lbl_sub"):
            self.lbl_sub.setVisible(self.height() >= 48)


class DashboardMatrixDelegate(QStyledItemDelegate):
    """Dessine chaque cellule de la grille matricielle Millumin :
    - Contour vert lumineux (#22c55e) encadrant toute la Colonne lorsqu'elle est ACTIVE
    - Flèche de continuité inter-colonnes '->' ('Continuer le média de la colonne précédente') sur les Layers vidéo
    - Dessin de la Waveform audio en temps réel dans la piste 'Audio Master'
    - Badges DMX (Univers, Canal 1-512, Valeur 0-255, Fade DMX) et commandes OSC dans la piste 'OSC / Art-Net'."""

    def __init__(self, dashboard: "DashboardMatrixWidget", parent=None):
        super().__init__(parent)
        self.dashboard = dashboard
        self._waveform_cache: Dict[str, List[float]] = {}

    def _get_cached_peaks(self, file_path: str) -> List[float]:
        key = file_path or "__default__"
        if key not in self._waveform_cache:
            peaks, _ = extract_waveform_peaks(file_path, num_buckets=44)
            self._waveform_cache[key] = peaks
        return self._waveform_cache[key]

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index):
        col = index.column()
        row = index.row()
        if col == 0:
            # La colonne 0 contient les widgets de contrôle de piste (Layers, Audio Master, OSC/Art-Net)
            return

        model = self.dashboard.model
        cue_idx = self.dashboard._col_to_cue_idx(col)
        if not (0 <= cue_idx < len(model.cues)):
            super().paint(painter, option, index)
            return

        cue = model.cues[cue_idx]
        num_layers = len(model.layers)
        total_rows = num_layers + 2
        is_col_active = (cue.status == "Active")
        is_col_prewait = (cue.status == "Pre-Wait")
        is_col_paused = (cue.status == "Paused")
        is_col_selected = (cue_idx == model.selected_index)

        theme_name = model.settings.ui_theme or ""
        is_light = ("Lumineux" in theme_name or "Clair" in theme_name)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect)

        # 1. Fond de base de la cellule : colonne en lecture teintée vert pâle lisible, reste sobre sans surcharge jaune
        is_row_locked = self.dashboard.is_row_locked(row)
        if is_col_active:
            base_bg = QColor("#203B2F") if not is_light else QColor("#DCFCE7")
        elif is_row_locked:
            base_bg = QColor("#292321") if not is_light else QColor("#fef3c7")
        else:
            base_bg = QColor("#1D2028") if not is_light else QColor("#f8fafc")
        painter.fillRect(r, base_bg)

        # Grille fine et subtile
        grid_col = QColor(251, 211, 141, 45) if is_row_locked else (QColor(255, 255, 255, 18) if not is_light else QColor("#cbd5e1"))
        painter.setPen(QPen(grid_col, 1))
        painter.drawRect(r.adjusted(0, 0, -1, -1))

        # Filigrane discret du nom du Layer dans chaque cellule vide
        track_short = self.dashboard.get_row_track_label(row)
        if 0 <= row < num_layers and self.dashboard.get_media_span_at(row, cue_idx) is None:
            painter.setFont(QFont("Segoe UI", 8))
            wm_col = QColor(251, 211, 141, 115) if is_row_locked else (QColor(148, 163, 184, 58) if not is_light else QColor(100, 116, 139, 95))
            painter.setPen(wm_col)
            wm_txt = f"🔒 {track_short}" if is_row_locked else track_short
            painter.drawText(r.adjusted(8, 2, -8, -4), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, wm_txt)

        # 2. Contenu spécifique selon la piste (Layer Vidéo / Audio Master / OSC & Art-Net)
        if 0 <= row < num_layers:
            layer = model.layers[row]
            self._paint_video_layer_cell(painter, r, row, cue, cue_idx, layer, is_light)
        elif row == num_layers:
            self._paint_audio_master_cell(painter, r, cue, cue_idx, is_light)
        elif row == num_layers + 1:
            self._paint_network_cell(painter, r, cue, cue_idx, is_light)

        # Indicateur visuel de verrouillage (🔒) pastel arrondi
        if is_row_locked:
            lock_pill = QRectF(r.right() - 24, r.top() + 4, 19, 16)
            painter.setPen(QPen(QColor("#FBD38D"), 1))
            painter.setBrush(QBrush(QColor(95, 67, 34, 215)))
            painter.drawRoundedRect(lock_pill, 5, 5)
            painter.setFont(QFont("Segoe UI", 7))
            painter.setPen(QColor("#FFFBEB"))
            painter.drawText(lock_pill, Qt.AlignmentFlag.AlignCenter, "🔒")

        # 3. États visuels de la Colonne :
        # - En lecture / Pause / Pre-Wait : léger filet vert pastel (ou ambre en pause)
        # - La sélection de colonne est portée exclusivement par le remplissage jaune complet de l'en-tête (zéro surcharge sur le corps)
        if is_col_active or is_col_prewait or is_col_paused:
            if is_col_active:
                frame_color = QColor("#4ADE80")
                top_bar_c = QColor("#4ADE80")
            elif is_col_paused:
                frame_color = QColor("#FBD38D")
                top_bar_c = QColor("#FBD38D")
            else:
                frame_color = QColor("#FDE68A")
                top_bar_c = QColor("#FDE68A")

            pen_main = QPen(QColor(frame_color.red(), frame_color.green(), frame_color.blue(), 155), 1.5)
            painter.setPen(pen_main)
            painter.drawLine(QPointF(r.left() + 1, r.top()), QPointF(r.left() + 1, r.bottom()))
            painter.drawLine(QPointF(r.right() - 1, r.top()), QPointF(r.right() - 1, r.bottom()))
            if row == 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(top_bar_c))
                painter.drawRoundedRect(QRectF(r.left() + 2, r.top() + 1, max(8.0, r.width() - 4), 4.0), 2.0, 2.0)
            if row == total_rows - 1:
                painter.setPen(pen_main)
                painter.drawLine(QPointF(r.left() + 1, r.bottom() - 1), QPointF(r.right() - 1, r.bottom() - 1))

        painter.restore()

    def _find_inherited_media_for_layer(self, col_idx: int, layer_name: str) -> str:
        """Remonte les colonnes précédentes pour trouver le nom du média qui continue via '->'."""
        cues = self.dashboard.model.cues
        for idx in range(col_idx - 1, -1, -1):
            c = cues[idx]
            if c.is_chapter():
                continue
            cell = c.get_cell_for_layer(layer_name)
            if cell and cell.get("file_path"):
                return os.path.basename(str(cell["file_path"]))
            if not c.is_layer_continued(layer_name):
                break
        return "Média col. précédente"

    def _paint_video_layer_cell(self, painter: QPainter, r: QRectF, row: int, cue: Cue, cue_idx: int, layer: VideoLayer, is_light: bool):
        span = self.dashboard.get_media_span_at(row, cue_idx)
        if span is None:
            return

        start_idx, end_idx, cell_data = span
        cues = self.dashboard.model.cues
        span_len = sum(1 for k in range(start_idx, end_idx + 1) if 0 <= k < len(cues) and not cues[k].is_chapter())
        is_start = (cue_idx == start_idx)
        is_end = (cue_idx == end_idx)
        is_span_active = any(
            0 <= k < len(cues) and not cues[k].is_chapter() and cues[k].status == "Active"
            for k in range(start_idx, end_idx + 1)
        )

        mtype = str(cell_data.get("media_type", "Vidéo"))
        fpath = str(cell_data.get("file_path", ""))
        head_cue = cues[start_idx] if 0 <= start_idx < len(cues) else cue
        cell_title = str(cell_data.get("name") or os.path.splitext(os.path.basename(fpath))[0] or head_cue.name)
        cell_op = int(cell_data.get("opacity", head_cue.opacity))
        cell_loop = bool(cell_data.get("loop", head_cue.loop))

        # Géométrie continue du bloc média d'une colonne à l'autre avec coins arrondis macOS (9px)
        left_pad = 6.0 if is_start else 0.0
        right_pad = -6.0 if is_end else 0.0
        card = r.adjusted(left_pad, 5.0, right_pad, -5.0)

        # Teintes pastel douces + bordure/accent de la couleur dédiée du Layer + mise en évidence si ce Média est sélectionné
        lyr_col = QColor(self.dashboard.model.get_layer_color(layer.name))
        sel_media_ref = getattr(self.dashboard, "_selected_media_ref", None)
        is_media_selected = (
            getattr(self.dashboard, "_selection_kind", "column") == "media"
            and sel_media_ref == (row, start_idx)
        )
        has_local_ov = has_custom_media_overrides(cell_data.get("media_overrides"))

        if is_span_active:
            bg_col = QColor("#22543D")
            border_col = QColor("#68D391")
            sub_col = QColor("#C6F6D5")
        elif mtype == "Image":
            bg_col = QColor("#26384D")
            border_col = lyr_col if lyr_col.isValid() else QColor("#90CDF4")
            sub_col = QColor("#BEE3F8")
        else:
            bg_col = QColor("#253633")
            border_col = lyr_col if lyr_col.isValid() else QColor("#86EFAC")
            sub_col = QColor("#D1FAE5")

        if is_media_selected:
            border_col = QColor("#38BDF8")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg_col))
        if is_start and is_end:
            painter.drawRoundedRect(card, 9, 9)
        else:
            painter.drawRect(card)

        # Liseré discret de couleur du Layer sur le bord supérieur du bloc média
        if lyr_col.isValid():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(lyr_col.red(), lyr_col.green(), lyr_col.blue(), 195)))
            painter.drawRect(QRectF(card.left() + (4.0 if is_start else 0.0), card.top() + 1.0,
                                    max(4.0, card.width() - (4.0 if is_start else 0.0) - (4.0 if is_end else 0.0)), 2.5))

        # Bordures fines et douces (contour plus net si ce média précis est sélectionné)
        pen_w = 2.4 if is_media_selected else 1.3
        painter.setPen(QPen(border_col, pen_w))
        if is_start and is_end:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(card, 9, 9)
        else:
            painter.drawLine(QPointF(card.left(), card.top()), QPointF(card.right(), card.top()))
            painter.drawLine(QPointF(card.left(), card.bottom()), QPointF(card.right(), card.bottom()))
            if is_start:
                painter.drawLine(QPointF(card.left(), card.top()), QPointF(card.left(), card.bottom()))
            if is_end:
                painter.drawLine(QPointF(card.right(), card.top()), QPointF(card.right(), card.bottom()))

        # Poignée d'étirement GAUCHE
        if is_start and not layer.locked:
            lh_rect = QRectF(card.left() + 2, card.top() + 3, 11, card.height() - 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 20)))
            painter.drawRoundedRect(lh_rect, 4, 4)
            painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            painter.setPen(sub_col)
            painter.drawText(lh_rect, Qt.AlignmentFlag.AlignCenter, "◀")

        # Poignée d'étirement DROITE
        if is_end and not layer.locked:
            rh_rect = QRectF(card.right() - 13, card.top() + 3, 11, card.height() - 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 20)))
            painter.drawRoundedRect(rh_rect, 4, 4)
            painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            painter.setPen(sub_col)
            painter.drawText(rh_rect, Qt.AlignmentFlag.AlignCenter, "▶")

        is_compact = (card.height() < 42)
        short_lyr = layer.name.split(":")[0].strip() if ":" in layer.name else layer.name

        if is_start:
            # Barre de progression temps réel en lecture
            eff_dur = MediaEngine._get_effective_duration(head_cue)
            if head_cue.status == "Active" and eff_dur > 0:
                prog = max(0.0, min(1.0, head_cue.elapsed_time / eff_dur))
                prog_rect = QRectF(card.left() + 1, card.top() + 1, (card.width() - 2) * prog, card.height() - 2)
                painter.fillRect(prog_rect, QColor(104, 211, 145, 55))

            icon = "🎬" if mtype == "Vidéo" else "🖼"
            media_name = os.path.basename(fpath) if fpath else cell_title
            painter.setFont(QFont("Segoe UI", 8 if is_compact else 9, QFont.Weight.Bold))
            painter.setPen(QColor("#F1F5F9"))
            painter.drawText(
                card.adjusted(16, 2 if is_compact else 4, -16, -4 if is_compact else -22),
                Qt.AlignmentFlag.AlignLeft | (Qt.AlignmentFlag.AlignVCenter if is_compact else Qt.AlignmentFlag.AlignTop),
                f"{icon} {cell_title}",
            )

            if not is_compact:
                painter.setFont(QFont("Segoe UI", 8))
                painter.setPen(sub_col)
                loop_tag = "🔁 Loop" if cell_loop else "1x"
                painter.drawText(
                    card.adjusted(16, 20, -16, -14),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{media_name}",
                )

                if layer.locked:
                    meta_txt = f"🔒 {short_lyr} • {cell_op}%"
                elif span_len > 1:
                    meta_txt = f"[{short_lyr}] ↔ {span_len} col. • {cell_op}%"
                else:
                    meta_txt = f"[{short_lyr}] {cell_op}% • {loop_tag}"
                if has_local_ov:
                    meta_txt = "✦ FX • " + meta_txt
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
                painter.setPen(QColor("#38BDF8") if is_media_selected else (QColor("#FBD38D") if layer.locked else sub_col))
                painter.drawText(
                    card.adjusted(16, 34, -16, -3),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                    meta_txt,
                )
        else:
            # Prolongation visuelle continue sans texte répété « Continuer » :
            # ligne de continuité fine + petite flèche vectorielle discrète
            cy = card.center().y()
            arrow_start_x = card.left()
            arrow_end_x = card.right() - (16.0 if is_end else 4.0)
            line_col = QColor(border_col.red(), border_col.green(), border_col.blue(), 135)
            painter.setPen(QPen(line_col, 1.4, Qt.PenStyle.SolidLine))
            painter.drawLine(QPointF(arrow_start_x, cy), QPointF(arrow_end_x, cy))

            # Petite flèche vectorielle discrète vers la droite
            cx_arr = card.center().x() if not is_end else (arrow_end_x - 2.0)
            chev = QPainterPath()
            chev.moveTo(cx_arr - 4.0, cy - 4.0)
            chev.lineTo(cx_arr + 2.0, cy)
            chev.lineTo(cx_arr - 4.0, cy + 4.0)
            painter.setPen(QPen(border_col, 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(chev)

    def _paint_audio_master_cell(self, painter: QPainter, r: QRectF, cue: Cue, cue_idx: int, is_light: bool):
        card = r.adjusted(6, 5, -6, -5)
        if cue.cue_type == "Audio":
            bg_col = QColor("#22543D") if cue.status == "Active" else QColor("#213837")
            border_col = QColor("#68D391") if cue.status == "Active" else QColor("#6EE7B7")
            painter.setPen(QPen(border_col, 1.3))
            painter.setBrush(QBrush(bg_col))
            painter.drawRoundedRect(card, 9, 9)

            wave_box = QRectF(card.left() + 6, card.top() + 20, card.width() - 12, max(16.0, card.height() - 36))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(27, 29, 35, 160)))
            painter.drawRoundedRect(wave_box, 5, 5)

            peaks = self._get_cached_peaks(cue.file_path)
            eff_dur = MediaEngine._get_effective_duration(cue)
            prog_ratio = (cue.elapsed_time / eff_dur) if (cue.status == "Active" and eff_dur > 0) else 0.0
            if peaks:
                n = len(peaks)
                step = wave_box.width() / float(max(1, n))
                cy = wave_box.center().y()
                max_h = wave_box.height() * 0.45
                for i, pk in enumerate(peaks):
                    bx = wave_box.left() + i * step + step * 0.5
                    played = (cue.status == "Active" and (i / float(n)) <= prog_ratio)
                    bar_col = QColor("#68D391") if played else QColor("#A7F3D0")
                    painter.setPen(QPen(bar_col, max(1.2, step * 0.65)))
                    h = max(1.5, pk * max_h)
                    painter.drawLine(QPointF(bx, cy - h), QPointF(bx, cy + h))

            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#F1F5F9"))
            painter.drawText(
                card.adjusted(8, 3, -48, -2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                f"🔊 {cue.name}",
            )
            painter.setPen(QColor("#A7F3D0"))
            painter.drawText(
                card.adjusted(6, 3, -8, -2),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                f"{cue.volume_db:+.1f} dB",
            )

            fname = os.path.basename(cue.file_path) if cue.file_path else "audio.wav"
            painter.setFont(QFont("Segoe UI", 7))
            painter.setPen(QColor("#D1FAE5"))
            painter.drawText(
                card.adjusted(8, 0, -8, -3),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                f"{fname}  (In:{cue.fade_in_duration:.1f}s / Out:{cue.fade_out_duration:.1f}s)",
            )

        elif cue.cue_type == "Fade":
            painter.setPen(QPen(QColor("#FBD38D"), 1.3))
            painter.setBrush(QBrush(QColor("#3E3524")))
            painter.drawRoundedRect(card, 9, 9)

            curve_box = QRectF(card.left() + 8, card.top() + 20, card.width() - 16, max(14.0, card.height() - 36))
            path = QPainterPath()
            for s in range(21):
                t = s / 20.0
                val = t if cue.fade_curve == "Linear" else (t * t * (3.0 - 2.0 * t))
                px = curve_box.left() + t * curve_box.width()
                py = curve_box.top() + val * curve_box.height()
                if s == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            painter.setPen(QPen(QColor("#FBD38D"), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFBEB"))
            cible = f"Cue {cue.target_cue_num}" if cue.target_cue_num else "Cue 1"
            painter.drawText(
                card.adjusted(8, 3, -8, -2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                f"📉 Fade -> {cible} ({cue.target_volume_db:+.0f} dB)",
            )
            painter.setFont(QFont("Segoe UI", 7))
            painter.setPen(QColor("#FDE68A"))
            painter.drawText(
                card.adjusted(8, 0, -8, -3),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                f"Durée : {cue.duration:.1f}s ({cue.fade_curve})",
            )

    def _paint_network_cell(self, painter: QPainter, r: QRectF, cue: Cue, cue_idx: int, is_light: bool):
        card = r.adjusted(6, 5, -6, -5)
        if cue.cue_type in ("OSC", "OSC/Art-Net"):
            painter.setPen(QPen(QColor("#FDBA74"), 1.3))
            painter.setBrush(QBrush(QColor("#3D2E29")))
            painter.drawRoundedRect(card, 9, 9)

            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#FFF7ED"))
            painter.drawText(
                card.adjusted(8, 4, -8, -2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                f"🌐 {cue.osc_address}",
            )

            dmx_pill = QRectF(card.left() + 6, card.top() + 23, card.width() - 12, 19)
            painter.setPen(QPen(QColor("#FBD38D"), 1))
            painter.setBrush(QBrush(QColor("#4F3B24")))
            painter.drawRoundedRect(dmx_pill, 6, 6)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFBEB"))
            painter.drawText(
                dmx_pill,
                Qt.AlignmentFlag.AlignCenter,
                f"💡 DMX Univ {cue.artnet_universe} • Ch {cue.artnet_channel} = {cue.artnet_value}",
            )

            painter.setFont(QFont("Segoe UI", 7))
            painter.setPen(QColor("#FED7AA"))
            painter.drawText(
                card.adjusted(8, 0, -8, -3),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                f"UDP {cue.osc_ip}:{cue.osc_port} & Art-Net :6454",
            )

        elif cue.cue_type == "Fade" and getattr(cue, "artnet_fade_enabled", True) and cue.artnet_channel >= 1:
            painter.setPen(QPen(QColor("#FBD38D"), 1.2, Qt.PenStyle.DashLine))
            painter.setBrush(QBrush(QColor("#383022")))
            painter.drawRoundedRect(card, 9, 9)

            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFBEB"))
            painter.drawText(
                card.adjusted(8, 5, -8, -2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                f"💡 Fade Art-Net DMX ({cue.duration:.1f}s)",
            )
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(QColor("#FDE68A"))
            painter.drawText(
                card.adjusted(8, 23, -8, -4),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"Univ {cue.artnet_universe} • Canal {cue.artnet_channel} ➔ {cue.artnet_value}/255",
            )


class DashboardColumnHeaderView(QHeaderView):
    """En-tête horizontal personnalisé du Dashboard :
    - Remplit entièrement la cellule d'en-tête de la colonne sélectionnée en jaune pastel / ambré soutenu
      avec un texte sombre à fort contraste, sans surcharger le corps de la colonne en dessous.
    - Garde un repère visuel sobre pour la colonne active (vert pâle) ou en pause/attente."""

    def __init__(self, dashboard: "DashboardMatrixWidget", parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.dashboard = dashboard
        self._hover_section: int = -1
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setMouseTracking(True)
        self.setStyleSheet("QHeaderView { background-color: #23262F; border: none; }")
        if self.viewport() is not None:
            self.viewport().setMouseTracking(True)
        self.setToolTip("Clic : sélectionner et préparer la colonne  •  Double-clic (ou GO / Espace) : lancer la colonne")

    def mouseMoveEvent(self, event):
        sec = self.logicalIndexAt(event.position().toPoint())
        if sec != self._hover_section:
            self._hover_section = sec
            if self.viewport() is not None:
                self.viewport().update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_section != -1:
            self._hover_section = -1
            if self.viewport() is not None:
                self.viewport().update()
        super().leaveEvent(event)

    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int):
        if not rect.isValid() or logicalIndex <= 0:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(rect)

        proj_model = self.dashboard.model
        cue_idx = self.dashboard._col_to_cue_idx(logicalIndex)
        cue = proj_model.cues[cue_idx] if (0 <= cue_idx < len(proj_model.cues)) else None

        is_selected = (cue is not None and cue_idx == proj_model.selected_index)
        is_active = (cue is not None and cue.status == "Active")
        is_paused = (cue is not None and cue.status == "Paused")
        is_prewait = (cue is not None and cue.status == "Pre-Wait")
        is_hovered = (logicalIndex == self._hover_section)

        theme_name = proj_model.settings.ui_theme or ""
        is_light = ("Lumineux" in theme_name or "Clair" in theme_name)

        if is_selected:
            bg_col = QColor("#FDE068") if is_hovered else QColor("#F6D55C")
            fg_col = QColor("#111827")
            border_right = QColor(17, 24, 39, 55)
            border_bottom = QColor("#16A34A") if is_active else QColor("#CA8A04")
            bottom_h = 3.0 if is_active else 2.0
            font_bold = True
        elif is_active:
            bg_col = QColor("#254A3B") if (is_hovered and not is_light) else (
                QColor("#1F3D31") if not is_light else (QColor("#BBF7D0") if is_hovered else QColor("#DCFCE7"))
            )
            fg_col = QColor("#A7F3D0") if not is_light else QColor("#14532D")
            border_right = QColor(255, 255, 255, 22) if not is_light else QColor("#86EFAC")
            border_bottom = QColor("#4ADE80")
            bottom_h = 2.0
            font_bold = True
        elif is_paused or is_prewait:
            bg_col = QColor("#3E3423") if (is_hovered and not is_light) else (
                QColor("#332B1E") if not is_light else QColor("#FEF3C7")
            )
            fg_col = QColor("#FDE68A") if not is_light else QColor("#92400E")
            border_right = QColor(255, 255, 255, 20) if not is_light else QColor("#FCD34D")
            border_bottom = QColor("#FBD38D")
            bottom_h = 2.0
            font_bold = True
        else:
            if is_light:
                bg_col = QColor("#CBD5E1") if is_hovered else QColor("#E2E8F0")
                fg_col = QColor("#0F172A")
                border_right = QColor("#CBD5E1")
                border_bottom = QColor("#94A3B8")
            else:
                bg_col = QColor("#2B2F3A") if is_hovered else QColor("#23262F")
                fg_col = QColor("#F1F5F9") if is_hovered else QColor("#94A3B8")
                border_right = QColor(255, 255, 255, 18)
                border_bottom = QColor(255, 255, 255, 24)
            bottom_h = 1.0
            font_bold = False

        # Remplissage complet de la cellule d'en-tête
        painter.fillRect(r, bg_col)

        # Séparateur droit et filet inférieur
        painter.setPen(QPen(border_right, 1.0))
        painter.drawLine(QPointF(r.right() - 0.5, r.top()), QPointF(r.right() - 0.5, r.bottom()))
        painter.fillRect(QRectF(r.left(), r.bottom() - bottom_h, r.width(), bottom_h), border_bottom)

        # Libellé de la colonne ("Col X: Nom de la Cue") avec fort contraste
        raw_txt = ""
        if self.model() is not None:
            raw_txt = str(self.model().headerData(logicalIndex, self.orientation(), Qt.ItemDataRole.DisplayRole) or "")
        font = QFont("Segoe UI", 9, QFont.Weight.Bold if font_bold else QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(fg_col)
        text_rect = r.adjusted(8.0, 1.0, -8.0, -bottom_h)
        fm = QFontMetrics(font)
        elided = fm.elidedText(raw_txt, Qt.TextElideMode.ElideRight, max(20, int(text_rect.width())))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, elided)
        painter.restore()


class DashboardMatrixTable(QTableWidget):
    """QTableWidget matricielle du Dashboard supportant :
    - L'étirement naturel d'un média d'une colonne à l'autre (vers la colonne d'avant '◀' ou celle d'après '▶')
      pour créer ou ajuster une lecture continue sur plusieurs colonnes.
    - Le déplacement d'un bloc média dans sa totalité (s'il s'étend sur 3 colonnes, il continue de s'étendre
      sur 3 colonnes lorsqu'on le déplace sur la timeline ou sur un autre Layer).
    - Le glisser-déposer de fichiers depuis le Media Bin ou l'Explorateur Windows."""

    sig_cell_dropped = pyqtSignal(int, int, int, int)                # (src_row, src_col, dst_row, dst_col)
    sig_span_resized = pyqtSignal(int, int, int, int, int)           # (row, old_start_col, old_end_col, new_start_col, new_end_col)
    sig_span_moved = pyqtSignal(int, int, int, int, int)             # (src_row, old_start_col, old_end_col, dst_row, new_start_col)
    sig_external_files_dropped = pyqtSignal(int, int, list)          # (dst_row, dst_col, [file_paths])

    def __init__(self, rows: int, cols: int, dashboard: "DashboardMatrixWidget", parent=None):
        super().__init__(rows, cols, parent)
        self.dashboard = dashboard
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.viewport().installEventFilter(self)
        hdr = self.horizontalHeader()
        if hdr is not None:
            hdr.installEventFilter(self)
            if hdr.viewport() is not None:
                hdr.viewport().installEventFilter(self)
        self._drag_src_row: int = -1
        self._drag_src_col: int = -1
        self._drag_hover_row: int = -1
        self._drag_hover_col: int = -1
        self._drag_start_pos: Optional[QPointF] = None
        self._is_dragging_cell: bool = False
        self._drag_mode: str = "none"  # "none" | "resize_left" | "resize_right" | "move_span" | "move_cell"
        self._span_start_col: int = -1
        self._span_end_col: int = -1

    def setHorizontalHeader(self, header: QHeaderView):
        super().setHorizontalHeader(header)
        if header is not None:
            header.installEventFilter(self)
            if header.viewport() is not None:
                header.viewport().installEventFilter(self)

    def _detect_interaction_at(self, pos_pt) -> Tuple[str, int, int]:
        """Détecte si la souris survole la poignée d'étirement gauche ('resize_left'),
        la poignée droite ('resize_right') ou le corps d'un bloc média ('move_span').
        Retourne 'locked' si la piste survolée est verrouillée (🔒)."""
        r = self.rowAt(pos_pt.y())
        c = self.columnAt(pos_pt.x())
        if r < 0 or c < 1 or self.dashboard is None:
            return ("none", c, c)
        if self.dashboard.is_row_locked(r):
            return ("locked", c, c)
        num_layers = len(self.dashboard.model.layers)
        if 0 <= r < num_layers:
            cue_idx = self.dashboard._col_to_cue_idx(c)
            span = self.dashboard.get_media_span_at(r, cue_idx) if cue_idx >= 0 else None
            if span is not None:
                start_idx, end_idx, _ = span
                sc = self.dashboard._cue_idx_to_col(start_idx)
                ec = self.dashboard._cue_idx_to_col(end_idx)
                if sc < 1 or ec < 1:
                    return ("move_cell", c, c)
                rect = self.visualRect(self.model().index(r, c))
                lx = pos_pt.x() - rect.left()
                rx = rect.right() - pos_pt.x()
                handle_w = 22
                if c == ec and rx <= handle_w:
                    return ("resize_right", sc, ec)
                if c == sc and lx <= handle_w:
                    return ("resize_left", sc, ec)
                return ("move_span", sc, ec)
        return ("move_cell", c, c)

    def _handle_wheel_event(self, event, from_header: bool = False) -> bool:
        """Défilement horizontal fluide à la molette / pavé tactile et zoom sur le Dashboard :
        - Maj + Molette, molette horizontale / pavé tactile (angleDelta().x() / pixelDelta().x()),
          molette sur l'en-tête de colonnes, ou molette directe sans défilement vertical nécessaire :
          défilement horizontal fluide jusqu'à la toute dernière colonne
        - Ctrl + Molette : Zoom global (Largeur Colonnes + Hauteur Lignes)
        - Alt + Molette : Hauteur des Lignes."""
        mods = event.modifiers()
        ang = event.angleDelta()
        px = event.pixelDelta()
        delta = ang.y() or ang.x()
        if delta != 0 and self.dashboard is not None:
            step = 1 if delta > 0 else -1
            if mods & Qt.KeyboardModifier.ControlModifier:
                self.dashboard.step_zoom_scale(col_step=step * 14, row_step=step * 5)
                event.accept()
                return True
            if mods & Qt.KeyboardModifier.AltModifier:
                self.dashboard.step_zoom_scale(col_step=0, row_step=step * 6)
                event.accept()
                return True

        is_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        is_native_h = (abs(ang.x()) > abs(ang.y()) and ang.x() != 0) or (
            abs(px.x()) > abs(px.y()) and px.x() != 0
        )
        vbar = self.verticalScrollBar()
        can_v = (vbar is not None and vbar.maximum() > vbar.minimum())

        if from_header or is_shift or is_native_h or (not can_v):
            if _apply_horizontal_wheel_scroll(self, event, px_per_notch=84):
                return True
        return False

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            hdr = self.horizontalHeader()
            hdr_vp = hdr.viewport() if hdr is not None else None
            if obj in (hdr, hdr_vp):
                if self._handle_wheel_event(event, from_header=True):
                    return True
            elif obj is self.viewport():
                if self._handle_wheel_event(event, from_header=False):
                    return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event):
        if self._handle_wheel_event(event):
            return
        super().wheelEvent(event)

    def _compute_preview_cols(self) -> Tuple[int, int]:
        """Calcule la plage de colonnes [start_col, end_col] prévisualisée pendant le glisser-déposer."""
        max_col = max(1, self.columnCount() - 1)
        hc = max(1, min(max_col, self._drag_hover_col))
        sc = self._span_start_col
        ec = self._span_end_col
        if self._drag_mode == "resize_right":
            if hc >= sc:
                return (sc, hc)
            else:
                return (hc, sc)
        elif self._drag_mode == "resize_left":
            if hc <= ec:
                return (hc, ec)
            else:
                return (ec, hc)
        elif self._drag_mode == "move_span":
            span_len = max(1, ec - sc + 1)
            delta = hc - self._drag_src_col
            new_sc = max(1, min(max(1, max_col - span_len + 1), sc + delta))
            new_ec = min(max_col, new_sc + span_len - 1)
            return (new_sc, new_ec)
        return (hc, hc)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos_pt = event.position().toPoint()
            r = self.rowAt(pos_pt.y())
            c = self.columnAt(pos_pt.x())
            if r >= 0 and c >= 1:
                mode, sc, ec = self._detect_interaction_at(pos_pt)
                if mode == "locked":
                    self._reset_drag()
                    if self.dashboard is not None and not getattr(self.dashboard, "_show_lock_active", False):
                        t_lbl = self.dashboard.get_row_track_label(r)
                        self.dashboard.model.log(
                            f"🔒 Piste '{t_lbl}' verrouillée : cliquez sur le cadenas (🔒) à gauche pour la déverrouiller."
                        )
                    super().mousePressEvent(event)
                    return
                self._drag_src_row = r
                self._drag_src_col = c
                self._drag_hover_row = r
                self._drag_hover_col = c
                self._drag_start_pos = event.position()
                self._is_dragging_cell = False
                self._drag_mode = mode
                self._span_start_col = sc
                self._span_end_col = ec
            else:
                self._reset_drag()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos_pt = event.position().toPoint()
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            # Mise à jour dynamique du curseur au survol des poignées d'étirement ◀ / ▶ ou du corps du média
            mode, _, _ = self._detect_interaction_at(pos_pt)
            if mode in ("resize_left", "resize_right"):
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            elif mode == "move_span":
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            elif mode == "locked":
                self.setCursor(Qt.CursorShape.ForbiddenCursor)
            else:
                self.unsetCursor()
            super().mouseMoveEvent(event)
            return

        if self._drag_src_col >= 1 and self._drag_start_pos is not None:
            if not self._is_dragging_cell and (event.position() - self._drag_start_pos).manhattanLength() > 7:
                self._is_dragging_cell = True
                if self._drag_mode in ("resize_left", "resize_right"):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                else:
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)

            if self._is_dragging_cell:
                hr = self.rowAt(pos_pt.y())
                hc = self.columnAt(pos_pt.x())
                if hr < 0:
                    hr = max(0, min(self.rowCount() - 1, self._drag_hover_row))
                if hc < 1:
                    hc = max(1, min(self.columnCount() - 1, self._drag_hover_col))
                if self._drag_mode in ("resize_left", "resize_right"):
                    # L'étirement se fait sur le même Layer
                    hr = self._drag_src_row
                elif self._drag_mode == "move_span" and self.dashboard is not None:
                    # Le déplacement d'un bloc vidéo reste dans les lignes Layers vidéo
                    num_layers = len(self.dashboard.model.layers)
                    if num_layers > 0:
                        hr = max(0, min(num_layers - 1, hr))
                if hr != self._drag_hover_row or hc != self._drag_hover_col:
                    self._drag_hover_row = hr
                    self._drag_hover_col = hc
                    self.viewport().update()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_src_col >= 1:
            was_dragging = self._is_dragging_cell
            mode = self._drag_mode
            sr, sc = self._drag_src_row, self._drag_src_col
            dr, dc = self._drag_hover_row, self._drag_hover_col
            old_sc, old_ec = self._span_start_col, self._span_end_col
            new_sc, new_ec = self._compute_preview_cols()
            self._reset_drag()
            self.unsetCursor()
            self.viewport().update()

            if was_dragging and sr >= 0 and sc >= 1 and dr >= 0 and dc >= 1:
                if self.dashboard is not None and (self.dashboard.is_row_locked(sr) or self.dashboard.is_row_locked(dr)):
                    self.dashboard.model.log("🔒 Action annulée : la piste cible ou source est verrouillée (🔒).")
                    return
                if mode in ("resize_left", "resize_right"):
                    if (new_sc, new_ec) != (old_sc, old_ec):
                        self.sig_span_resized.emit(sr, old_sc, old_ec, new_sc, new_ec)
                    return
                elif mode == "move_span":
                    if dr != sr or new_sc != old_sc:
                        self.sig_span_moved.emit(sr, old_sc, old_ec, dr, new_sc)
                    return
                elif sr != dr or sc != dc:
                    self.sig_cell_dropped.emit(sr, sc, dr, dc)
                    return
        super().mouseReleaseEvent(event)

    def _reset_drag(self):
        self._drag_src_row = -1
        self._drag_src_col = -1
        self._drag_hover_row = -1
        self._drag_hover_col = -1
        self._drag_start_pos = None
        self._is_dragging_cell = False
        self._drag_mode = "none"
        self._span_start_col = -1
        self._span_end_col = -1

    def keyPressEvent(self, event):
        if (
            event.key() == Qt.Key.Key_Delete
            and self.dashboard is not None
            and getattr(self.dashboard, "_show_lock_active", False)
        ):
            self.dashboard.model.log("🔒 Show Lock actif : suppression bloquée dans le Dashboard.")
            event.accept()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if self.dashboard is not None and getattr(self.dashboard, "_show_lock_active", False):
            event.ignore()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.dashboard is not None and getattr(self.dashboard, "_show_lock_active", False):
            event.ignore()
            return
        if event.mimeData().hasUrls():
            pos_pt = event.position().toPoint()
            hr = self.rowAt(pos_pt.y())
            hc = self.columnAt(pos_pt.x())
            if hr >= 0 and hc >= 1:
                self._drag_hover_row = hr
                self._drag_hover_col = hc
                self.viewport().update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._reset_drag()
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        if self.dashboard is not None and getattr(self.dashboard, "_show_lock_active", False):
            self._reset_drag()
            event.ignore()
            return
        if event.mimeData().hasUrls():
            pos_pt = event.position().toPoint()
            dr = self.rowAt(pos_pt.y())
            dc = self.columnAt(pos_pt.x())
            self._reset_drag()
            self.viewport().update()
            files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
            if not files:
                event.ignore()
                return
            if self.dashboard is not None:
                if dc < 1:
                    # Dépôt à droite des colonnes existantes : créer une nouvelle Colonne (Cue) automatiquement
                    mtype = Cue.detect_media_type(files[0])
                    self.dashboard.model.add_cue(mtype if mtype in ("Audio", "Vidéo", "Image") else "Vidéo")
                    dc = len(self.dashboard.model.cues)
                if dr < 0:
                    mtype = Cue.detect_media_type(files[0])
                    dr = len(self.dashboard.model.layers) if mtype == "Audio" else max(0, len(self.dashboard.model.layers) - 1)
                if dr >= 0 and self.dashboard.is_row_locked(dr):
                    self.dashboard.model.log("🔒 Dépôt refusé : cette piste est verrouillée (🔒).")
                    event.ignore()
                    return
            if dr >= 0 and dc >= 1:
                self.sig_external_files_dropped.emit(dr, dc, files)
                event.acceptProposedAction()
                return
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._is_dragging_cell and self._drag_src_col >= 1 and self._drag_hover_col >= 1:
            new_sc, new_ec = self._compute_preview_cols()
            if (
                self._drag_mode in ("resize_left", "resize_right")
                and (new_sc, new_ec) == (self._span_start_col, self._span_end_col)
            ):
                return
            if (
                self._drag_mode == "move_span"
                and self._drag_hover_row == self._drag_src_row
                and new_sc == self._span_start_col
            ):
                return
            if (
                self._drag_mode == "move_cell"
                and self._drag_src_row == self._drag_hover_row
                and self._drag_src_col == self._drag_hover_col
            ):
                return

            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            # Rectangle englobant le bloc d'origine [old_sc .. old_ec]
            r_old_left = QRectF(self.visualRect(self.model().index(self._drag_src_row, max(1, self._span_start_col))))
            r_old_right = QRectF(self.visualRect(self.model().index(self._drag_src_row, max(1, self._span_end_col))))
            src_span_rect = QRectF(r_old_left.left() + 4, r_old_left.top() + 4, (r_old_right.right() - r_old_left.left()) - 8, r_old_left.height() - 8)

            # Rectangle englobant la destination [new_sc .. new_ec] sur _drag_hover_row
            target_row = self._drag_src_row if self._drag_mode in ("resize_left", "resize_right") else self._drag_hover_row
            dst_locked = (self.dashboard is not None and self.dashboard.is_row_locked(target_row))
            r_new_left = QRectF(self.visualRect(self.model().index(target_row, new_sc)))
            r_new_right = QRectF(self.visualRect(self.model().index(target_row, new_ec)))
            dst_span_rect = QRectF(r_new_left.left() + 3, r_new_left.top() + 3, (r_new_right.right() - r_new_left.left()) - 6, r_new_left.height() - 6)

            # Contour pointillé sur le bloc d'origine
            painter.setPen(QPen(QColor("#94a3b8"), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(QBrush(QColor(15, 23, 42, 80)))
            painter.drawRoundedRect(src_span_rect, 5, 5)

            # Cadre lumineux cyan/émeraude (ou rouge/orange si la piste cible est verrouillée 🔒)
            if dst_locked:
                accent = QColor("#ef4444")
                fill_col = QColor(239, 68, 68, 55)
            elif self._drag_mode in ("resize_left", "resize_right"):
                accent = QColor("#22c55e")
                fill_col = QColor(34, 197, 94, 50)
            else:
                accent = QColor("#38bdf8")
                fill_col = QColor(56, 189, 248, 50)
            painter.setPen(QPen(accent, 2.6))
            painter.setBrush(QBrush(fill_col))
            painter.drawRoundedRect(dst_span_rect, 6, 6)

            span_count = new_ec - new_sc + 1
            if dst_locked:
                lbl = "🔒 Piste verrouillée (Déplacement interdit)"
            elif self._drag_mode in ("resize_left", "resize_right"):
                if span_count > 1:
                    lbl = f"↔ Étirer lecture continue : Col {new_sc} ➔ Col {new_ec} ({span_count} colonnes)"
                else:
                    lbl = f"↔ Réduire sur Col {new_sc} (1 colonne)"
            elif self._drag_mode == "move_span":
                if span_count > 1:
                    lbl = f"🎯 Déplacer bloc complet ({span_count} col.) ➔ Col {new_sc} à Col {new_ec}"
                else:
                    lbl = f"🎯 Déplacer média ➔ Col {new_sc}"
            else:
                lbl = f"⇄ Déplacer en Col {new_sc}"

            badge_w = min(dst_span_rect.width() - 12, max(150.0, len(lbl) * 6.5))
            badge = QRectF(dst_span_rect.center().x() - badge_w * 0.5, dst_span_rect.center().y() - 11, badge_w, 22)
            painter.setPen(QPen(accent, 1.2))
            painter.setBrush(QBrush(QColor(88, 18, 18, 235) if dst_locked else QColor(12, 50, 78, 235)))
            painter.drawRoundedRect(badge, 4, 4)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, lbl)
            painter.end()


class MediaBinListWidget(QListWidget):
    """Liste de médias du Media Bin (Chutier) supportant :
    - Le renommage direct en ligne (double-clic ou F2) et la suppression via Suppr (+ Ctrl+Z)
    - Le glisser-déposer (QDrag avec QUrl.fromLocalFile) vers n'importe quelle cellule (Layer / Colonne) du Dashboard
    - Le dépôt de fichiers externes depuis l'Explorateur Windows pour les importer dans le Bin."""

    sig_files_dropped_in_bin = pyqtSignal(list)
    sig_delete_requested = pyqtSignal()
    sig_rename_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.viewport().installEventFilter(self)

    def _handle_wheel_event(self, event) -> bool:
        hbar = self.horizontalScrollBar()
        if hbar is None or hbar.maximum() <= hbar.minimum():
            return False
        vbar = self.verticalScrollBar()
        can_v = (vbar is not None and vbar.maximum() > vbar.minimum())
        mods = event.modifiers()
        is_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        ang = event.angleDelta()
        px = event.pixelDelta()
        has_horiz = (ang.x() != 0) or (px.x() != 0)
        if has_horiz or is_shift or not can_v:
            return _apply_horizontal_wheel_scroll(self, event, px_per_notch=56)
        return False

    def wheelEvent(self, event):
        if self._handle_wheel_event(event):
            return
        super().wheelEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.viewport() and event.type() == QEvent.Type.Wheel:
            if self._handle_wheel_event(event):
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if self.state() == QAbstractItemView.State.EditingState:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Delete:
            self.sig_delete_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_F2:
            self.sig_rename_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def startDrag(self, supportedActions):
        if self.state() == QAbstractItemView.State.EditingState:
            return
        item = self.currentItem()
        if item is None:
            return
        fpath = item.data(Qt.ItemDataRole.UserRole)
        if not fpath:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(fpath))])
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
            if files:
                self.sig_files_dropped_in_bin.emit(files)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class MediaBinWidget(QFrame):
    """Panneau latéral gauche repliable 'MÉDIA BIN' (Chutier Médias) :
    - Permet d'importer des vidéos, images et sons
    - Supporte le glisser-déposer (Drag & Drop) direct vers la Cue List ou vers n'importe quelle cellule/layer du Dashboard."""

    sig_assign_media_to_selection = pyqtSignal(str)  # file_path
    sig_send_to_screen2 = pyqtSignal()
    sig_collapse_requested = pyqtSignal()

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self._active_filter: str = "Tous"
        self._last_availability_sig = None
        self._updating_bin: bool = False
        self.setMinimumWidth(215)
        self.setMaximumWidth(320)
        self._build_ui()
        self.model.media_bin_changed.connect(self.refresh_bin)
        self.model.project_loaded.connect(self.refresh_bin)
        self.refresh_bin()

        # Surveillance légère (toutes les 4 s) pour détecter un fichier devenu Offline ou revenu Online
        self._availability_timer = QTimer(self)
        self._availability_timer.setInterval(4000)
        self._availability_timer.timeout.connect(self._check_availability_changes)
        self._availability_timer.start()

    def _build_ui(self):
        self.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
            QLabel { background: transparent; border: none; }
        """)
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        # En-tête du Media Bin (line icons minimalistes + badge Offline cliquable + tooltips)
        hdr = QHBoxLayout()
        hdr.setSpacing(5)
        lbl_bin_ico = QLabel(self)
        lbl_bin_ico.setPixmap(get_line_pixmap("folder", "#90CDF4", 15, stroke=1.8))
        lbl_bin_ico.setFixedSize(16, 16)
        lbl_bin_ico.setStyleSheet("background: transparent; border: none;")
        hdr.addWidget(lbl_bin_ico)

        lbl_title = QLabel("BIN", self)
        lbl_title.setStyleSheet("color: #F1F5F9; font-weight: bold; font-size: 11px; letter-spacing: 0.4px;")
        lbl_title.setToolTip("Média Bin : chutier des fichiers médias du projet (clic droit sur un média pour le re-linker)")
        hdr.addWidget(lbl_title)

        self.btn_offline_badge = QPushButton(" 0", self)
        self.btn_offline_badge.setIcon(get_line_icon("warning", "#FDBA74", 13, stroke=2.0))
        self.btn_offline_badge.setIconSize(QSize(13, 13))
        self.btn_offline_badge.setFixedHeight(22)
        self.btn_offline_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_offline_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_offline_badge.setToolTip("Médias Offline introuvables — Cliquez pour re-linker automatiquement depuis un dossier")
        self.btn_offline_badge.setStyleSheet("""
            QPushButton {
                background-color: #5F370E;
                color: #FDBA74;
                border: 1px solid #FB923C;
                border-radius: 7px;
                padding: 1px 6px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #7C4412;
                color: #FFF7ED;
            }
        """)
        self.btn_offline_badge.clicked.connect(lambda: self._prompt_auto_relink_folder(only_item_id=None))
        self.btn_offline_badge.hide()
        hdr.addWidget(self.btn_offline_badge)

        hdr.addStretch()

        self.btn_bin_collapse = QPushButton("◂", self)
        self.btn_bin_collapse.setFixedSize(24, 26)
        self.btn_bin_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bin_collapse.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_bin_collapse.setToolTip("Replier le panneau BIN en tiroir latéral")
        self.btn_bin_collapse.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #90CDF4;
                border: 1px solid rgba(144, 205, 244, 0.28);
                border-radius: 6px;
                font-size: 12px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #2A4365;
                color: #FFFFFF;
                border-color: #90CDF4;
            }
        """)
        self.btn_bin_collapse.clicked.connect(self.sig_collapse_requested.emit)
        hdr.addWidget(self.btn_bin_collapse)

        self.btn_bin_screen2 = QPushButton("🖥2", self)
        self.btn_bin_screen2.setFixedSize(30, 26)
        self.btn_bin_screen2.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bin_screen2.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_bin_screen2.setToolTip("Détacher et ancrer le Média Bin dans l'espace de travail de l'Écran 2")
        self.btn_bin_screen2.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #90CDF4;
                border: 1px solid rgba(144, 205, 244, 0.30);
                border-radius: 6px;
                font-size: 10px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #2A4365;
                color: #EBF8FF;
                border-color: #90CDF4;
            }
        """)
        self.btn_bin_screen2.clicked.connect(self.sig_send_to_screen2.emit)
        hdr.addWidget(self.btn_bin_screen2)

        self.btn_import = QPushButton("", self)
        self.btn_import.setIcon(get_line_icon("plus", "#EBF8FF", 20, stroke=2.8))
        self.btn_import.setIconSize(QSize(20, 20))
        self.btn_import.setFixedSize(30, 28)
        self.btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_import.setToolTip("Importer un ou plusieurs fichiers Vidéo, Image ou Audio dans le Média Bin")
        self.btn_import.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.60);
                border-radius: 8px;
            }
            QPushButton:hover { background-color: #35547D; border-color: #90CDF4; }
        """)
        self.btn_import.clicked.connect(self.prompt_import_files)
        hdr.addWidget(self.btn_import)

        self.btn_gen_bg = QPushButton("", self)
        self.btn_gen_bg.setIcon(get_line_icon("bg_gen", "#DDD6FE", 16, stroke=1.9))
        self.btn_gen_bg.setIconSize(QSize(16, 16))
        self.btn_gen_bg.setFixedSize(28, 28)
        self.btn_gen_bg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_gen_bg.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_gen_bg.setToolTip("Générer un fond uni, dégradé ou texturé")
        self.btn_gen_bg.setStyleSheet("""
            QPushButton {
                background-color: #2F2940;
                color: #DDD6FE;
                border: 1px solid rgba(196, 181, 253, 0.50);
                border-radius: 8px;
            }
            QPushButton:hover { background-color: #3E3556; border-color: #C4B5FD; }
        """)
        self.btn_gen_bg.clicked.connect(self.open_background_generator)
        hdr.addWidget(self.btn_gen_bg)
        vbox.addLayout(hdr)

        # Filtres par type en line icons minimalistes + mise en évidence pastel
        flt_row = QHBoxLayout()
        flt_row.setSpacing(5)
        self._filter_btns: Dict[str, QPushButton] = {}
        filter_specs = [
            ("Tous",  "all",   "#E2E8F0", "#2A4365", "#90CDF4", "Afficher tous les médias du Bin (Vidéo, Image et Audio)"),
            ("Vidéo", "video", "#BBF7D0", "#23352D", "#86EFAC", "Filtrer : Vidéos uniquement"),
            ("Image", "image", "#BAE6FD", "#233142", "#90CDF4", "Filtrer : Images uniquement"),
            ("Audio", "audio", "#A7F3D0", "#213433", "#6EE7B7", "Filtrer : Fichiers Audio uniquement"),
        ]
        for f_key, f_icon, f_col, f_bg, f_border, f_tip in filter_specs:
            b = QPushButton("", self)
            b.setIcon(get_line_icon(f_icon, f_col, 15, stroke=1.8))
            b.setIconSize(QSize(15, 15))
            b.setCheckable(True)
            b.setChecked(f_key == "Tous")
            b.setFixedHeight(26)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setToolTip(f_tip)
            b.setStyleSheet(f"""
                QPushButton {{
                    background-color: #2B2F3A;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 8px;
                    padding: 2px 4px;
                }}
                QPushButton:checked {{
                    background-color: {f_bg};
                    border: 1px solid {f_border};
                }}
                QPushButton:hover:!checked {{
                    background-color: #363C4D;
                    border-color: rgba(255, 255, 255, 0.20);
                }}
            """)
            b.clicked.connect(lambda checked=False, k=f_key: self._set_filter(k))
            flt_row.addWidget(b, 1)
            self._filter_btns[f_key] = b
        vbox.addLayout(flt_row)

        # Liste glisser-déposer des médias
        self.list_widget = MediaBinListWidget(self)
        self.list_widget.setIconSize(QSize(15, 15))
        self.list_widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list_widget.setToolTip(
            "Double-clic ou F2 : renommer en ligne (Entrée valide, Échap annule)\n"
            "Suppr : retirer du Bin (Ctrl+Z annule) • Glisser-déposer ou bouton ➔ : affecter"
        )
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #1B1D23;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 4px;
                font-size: 11px;
            }
            QListWidget::item {
                padding: 6px 8px;
                border-radius: 6px;
                margin-bottom: 2px;
            }
            QListWidget::item:selected {
                background-color: #2A4365;
                color: #EBF8FF;
                font-weight: 600;
            }
            QListWidget::item:hover:!selected {
                background-color: #2B2F3A;
            }
            QListWidget QLineEdit {
                background-color: #262A35;
                color: #F1F5F9;
                border: 1px solid #90CDF4;
                border-radius: 4px;
                padding: 1px 5px;
                min-height: 18px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._on_context_menu)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_widget.itemChanged.connect(self._on_bin_item_changed)
        self.list_widget.itemDelegate().closeEditor.connect(self._on_bin_editor_closed)
        self.list_widget.sig_files_dropped_in_bin.connect(self._import_file_list)
        self.list_widget.sig_delete_requested.connect(self._remove_selected_item)
        self.list_widget.sig_rename_requested.connect(self._start_rename_selected_item)
        vbox.addWidget(self.list_widget, 1)

        # Bouton d'insertion rapide compact en line icon
        self.btn_assign = QPushButton("", self)
        self.btn_assign.setIcon(get_line_icon("assign", "#90CDF4", 16, stroke=2.0))
        self.btn_assign.setIconSize(QSize(16, 16))
        self.btn_assign.setFixedHeight(28)
        self.btn_assign.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_assign.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_assign.setToolTip(
            "Affecter le média sélectionné à la Cue active (Cue List) ou à la cellule sélectionnée (Dashboard).\n"
            "Astuce : vous pouvez aussi glisser-déposer directement un média depuis cette liste."
        )
        self.btn_assign.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(144, 205, 244, 0.35);
                border-radius: 8px;
                padding: 2px 8px;
            }
            QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
        """)
        self.btn_assign.clicked.connect(self._assign_current_to_selection)
        vbox.addWidget(self.btn_assign)

    def wheelEvent(self, event):
        if hasattr(self, "list_widget") and self.list_widget is not None:
            if self.list_widget._handle_wheel_event(event):
                return
        super().wheelEvent(event)

    def _set_filter(self, f_key: str):
        self._active_filter = f_key
        for k, b in self._filter_btns.items():
            b.blockSignals(True)
            b.setChecked(k == f_key)
            b.blockSignals(False)
        self.refresh_bin()

    def _compute_availability_sig(self):
        return tuple(
            (str(e.get("id", "")), str(e.get("file_path", "")), bool(e.get("file_path") and os.path.isfile(str(e.get("file_path", "")))))
            for e in self.model.media_bin
        )

    def stop_timers(self):
        """Arrête proprement le timer de surveillance des médias Offline lors de la fermeture."""
        if hasattr(self, "_availability_timer") and self._availability_timer is not None:
            try:
                self._availability_timer.stop()
            except Exception:
                pass

    def _check_availability_changes(self):
        if not self.isVisible():
            return
        sig = self._compute_availability_sig()
        if sig != self._last_availability_sig:
            self.refresh_bin()

    def refresh_bin(self):
        cur_item = self.list_widget.currentItem()
        prev_id = str(cur_item.data(Qt.ItemDataRole.UserRole + 1) or "") if cur_item is not None else ""
        self._updating_bin = True
        self.list_widget.clear()
        icon_names = {"Vidéo": "video", "Image": "image", "Audio": "audio"}
        colors = {"Vidéo": "#BBF7D0", "Image": "#BAE6FD", "Audio": "#A7F3D0"}
        offline_count = 0
        restored_row = -1
        for entry in self.model.media_bin:
            fpath = str(entry.get("file_path", "")).strip()
            is_online = bool(fpath and os.path.isfile(fpath))
            if not is_online:
                offline_count += 1
            mtype = str(entry.get("media_type", "Vidéo"))
            if self._active_filter != "Tous" and mtype != self._active_filter:
                continue
            name = str(entry.get("name") or os.path.basename(fpath) or "(Sans nom)")
            ico_name = icon_names.get(mtype, "video")
            ico_col = colors.get(mtype, "#F1F5F9")
            if is_online:
                item = QListWidgetItem(get_line_icon(ico_name, ico_col, 15, stroke=1.8), f"{name}")
                item.setForeground(QBrush(QColor(ico_col)))
                item.setToolTip(
                    f"Disponible (Online)\n"
                    f"Fichier : {name}\nType : {mtype}\nChemin : {fpath}\n"
                    f"(Double-clic ou F2 pour renommer • Suppr pour retirer • Glisser-déposer ou ➔ pour affecter)"
                )
            else:
                item = QListWidgetItem(get_line_icon("warning", "#FB923C", 15, stroke=2.0), f"{name}  [OFFLINE]")
                item.setForeground(QBrush(QColor("#FB923C")))
                item.setBackground(QBrush(QColor(245, 158, 11, 38)))
                item.setToolTip(
                    f"MÉDIA OFFLINE (Fichier introuvable sur le disque)\n"
                    f"Fichier : {name}\nType : {mtype}\nChemin attendu : {fpath or '(vide)'}\n"
                    f"Double-clic ou F2 pour renommer • Clic droit pour re-linker • Suppr pour retirer."
                )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            item.setData(Qt.ItemDataRole.UserRole, fpath)
            item.setData(Qt.ItemDataRole.UserRole + 1, entry.get("id", ""))
            item.setData(Qt.ItemDataRole.UserRole + 2, is_online)
            item.setData(Qt.ItemDataRole.UserRole + 3, name)
            self.list_widget.addItem(item)
            if prev_id and str(entry.get("id", "")) == prev_id:
                restored_row = self.list_widget.count() - 1
        if 0 <= restored_row < self.list_widget.count():
            self.list_widget.setCurrentRow(restored_row)
        self._updating_bin = False

        self._last_availability_sig = self._compute_availability_sig()
        if hasattr(self, "btn_offline_badge") and self.btn_offline_badge is not None:
            if offline_count > 0:
                self.btn_offline_badge.setText(f" {offline_count}")
                self.btn_offline_badge.setToolTip(
                    f"{offline_count} média(s) Offline introuvable(s) dans le Bin.\n"
                    f"Cliquez ici pour rechercher et re-linker automatiquement depuis un dossier."
                )
                self.btn_offline_badge.show()
            else:
                self.btn_offline_badge.hide()

    def _on_context_menu(self, pos):
        item = self.list_widget.itemAt(pos)
        menu = QMenu(self)
        offline_total = self.model.count_offline_media_bin()

        if item is not None:
            self.list_widget.setCurrentItem(item)
            fpath = str(item.data(Qt.ItemDataRole.UserRole) or "")
            item_id = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
            is_online = bool(fpath and os.path.isfile(fpath))

            if not is_online:
                act_relink = menu.addAction("🔗 Re-linker ce média...")
                act_relink.triggered.connect(lambda: self._prompt_relink_item(item_id, fpath))

                act_find_folder = menu.addAction("📂 Rechercher ce fichier dans un dossier...")
                act_find_folder.triggered.connect(lambda: self._prompt_auto_relink_folder(only_item_id=item_id))

                if offline_total > 1:
                    act_relink_all = menu.addAction(f"🔄 Re-linker TOUS les médias offline ({offline_total}) depuis un dossier...")
                    act_relink_all.triggered.connect(lambda: self._prompt_auto_relink_folder(only_item_id=None))

                menu.addSeparator()
                act_rename = menu.addAction("Renommer\tF2")
                act_rename.triggered.connect(lambda: self._start_rename_item(item))

                act_verify = menu.addAction("🔍 Vérifier la disponibilité")
                act_verify.triggered.connect(self.refresh_bin)

                act_copy = menu.addAction("📋 Copier l'ancien chemin attendu")
                act_copy.triggered.connect(lambda: self._copy_path_to_clipboard(fpath))

                menu.addSeparator()
                act_remove = menu.addAction("Retirer du Média Bin\tSuppr")
                act_remove.triggered.connect(lambda: self.model.remove_from_media_bin(item_id))
            else:
                act_assign = menu.addAction("➔ Affecter à la sélection (Cue / Dashboard)")
                act_assign.triggered.connect(lambda: self.sig_assign_media_to_selection.emit(fpath))

                act_rename = menu.addAction("Renommer\tF2")
                act_rename.triggered.connect(lambda: self._start_rename_item(item))

                act_replace = menu.addAction("🔗 Remplacer / Re-linker le fichier...")
                act_replace.triggered.connect(lambda: self._prompt_relink_item(item_id, fpath))

                act_reveal = menu.addAction("📁 Ouvrir l'emplacement dans l'Explorateur")
                act_reveal.triggered.connect(lambda: self._reveal_in_explorer(fpath))

                act_copy = menu.addAction("📋 Copier le chemin du fichier")
                act_copy.triggered.connect(lambda: self._copy_path_to_clipboard(fpath))

                if offline_total > 0:
                    menu.addSeparator()
                    act_relink_all = menu.addAction(f"🔄 Re-linker les médias offline ({offline_total}) depuis un dossier...")
                    act_relink_all.triggered.connect(lambda: self._prompt_auto_relink_folder(only_item_id=None))

                menu.addSeparator()
                act_verify = menu.addAction("🔍 Actualiser la disponibilité")
                act_verify.triggered.connect(self.refresh_bin)

                act_remove = menu.addAction("Retirer du Média Bin\tSuppr")
                act_remove.triggered.connect(lambda: self.model.remove_from_media_bin(item_id))
        else:
            act_imp = menu.addAction("＋ Importer des médias...")
            act_imp.triggered.connect(self.prompt_import_files)
            act_gen = menu.addAction("🎨 Générer un fond uni, dégradé ou texturé...")
            act_gen.triggered.connect(self.open_background_generator)
            if offline_total > 0:
                act_relink_all = menu.addAction(f"🔄 Re-linker les médias offline ({offline_total}) depuis un dossier...")
                act_relink_all.triggered.connect(lambda: self._prompt_auto_relink_folder(only_item_id=None))
            act_verify = menu.addAction("🔍 Vérifier la disponibilité des médias")
            act_verify.triggered.connect(self.refresh_bin)

        menu.exec(self.list_widget.viewport().mapToGlobal(pos))

    def open_background_generator(self):
        """Ouvre le générateur de fonds visuels (uni, dégradés géométriques & textures) et sélectionne le fond créé."""
        dlg = BackgroundGeneratorDialog(self.model, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.generated_path:
            if self._active_filter not in ("Tous", "Image"):
                self._set_filter("Tous")
            else:
                self.refresh_bin()
            target_norm = os.path.normcase(os.path.normpath(dlg.generated_path))
            for i in range(self.list_widget.count()):
                it = self.list_widget.item(i)
                p = str(it.data(Qt.ItemDataRole.UserRole) or "")
                if p and os.path.normcase(os.path.normpath(p)) == target_norm:
                    self.list_widget.setCurrentRow(i)
                    self.list_widget.scrollToItem(it)
                    break

    def _prompt_relink_item(self, item_id: str, old_path: str):
        if not item_id:
            return
        start_dir = os.path.dirname(old_path) if old_path and os.path.isdir(os.path.dirname(old_path)) else self.model.base_dir
        old_name = os.path.basename(old_path) if old_path else "média"
        file_filter = (
            "Tous les Médias Spectacle (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv *.jpg *.jpeg *.png *.bmp *.webp *.gif *.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Fichiers Vidéo (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv);;"
            "Fichiers Image (*.jpg *.jpeg *.png *.bmp *.webp *.gif);;"
            "Fichiers Audio (*.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Tous les fichiers (*.*)"
        )
        new_path, _ = QFileDialog.getOpenFileName(
            self,
            f"Re-linker le média : {old_name}",
            start_dir,
            file_filter,
        )
        if new_path and os.path.isfile(new_path):
            updated = self.model.relink_media_bin_item(item_id, new_path)
            # Re-link par lot automatique : scanner le dossier du fichier choisi pour reconnecter tous les autres médias Offline
            chosen_dir = os.path.dirname(os.path.abspath(new_path))
            extra_relinked = self.model.auto_relink_offline_in_folder(chosen_dir, push_undo=False)
            self.refresh_bin()
            extra_txt = (
                f"\n\n🔗 Re-link par lot : {extra_relinked} autre(s) média(s) manquant(s) trouvé(s) et reconnecté(s) "
                f"dans le même dossier !"
                if extra_relinked > 0
                else ""
            )
            if updated > 0 or extra_relinked > 0:
                QMessageBox.information(
                    self,
                    "Média re-linké",
                    f"Le média '{os.path.basename(new_path)}' a été re-linké avec succès.\n"
                    f"{updated} Cue(s) du spectacle ont été mises à jour automatiquement.{extra_txt}",
                )

    def _prompt_auto_relink_folder(self, only_item_id: Optional[str] = None):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choisir le dossier où rechercher les médias Offline",
            self.model.base_dir,
        )
        if not folder or not os.path.isdir(folder):
            return
        relinked = self.model.auto_relink_offline_in_folder(folder, only_item_id=only_item_id)
        self.refresh_bin()
        if relinked > 0:
            QMessageBox.information(
                self,
                "Re-link automatique terminé",
                f"{relinked} média(s) Offline retrouvé(s) et re-linké(s) automatiquement !",
            )
        else:
            QMessageBox.warning(
                self,
                "Aucun média retrouvé",
                f"Aucun fichier correspondant aux médias Offline n'a été trouvé dans :\n{folder}",
            )

    @staticmethod
    def _copy_path_to_clipboard(fpath: str):
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(fpath or "")

    @staticmethod
    def _reveal_in_explorer(fpath: str):
        if not fpath or not os.path.exists(fpath):
            return
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(fpath)])
        except Exception:
            try:
                os.startfile(os.path.dirname(fpath))
            except Exception:
                pass

    def prompt_import_files(self):
        file_filter = (
            "Tous les Médias Spectacle (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv *.jpg *.jpeg *.png *.bmp *.webp *.gif *.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Fichiers Vidéo (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv);;"
            "Fichiers Image (*.jpg *.jpeg *.png *.bmp *.webp *.gif);;"
            "Fichiers Audio (*.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Tous les fichiers (*.*)"
        )
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Importer des Médias dans le Media Bin",
            self.model.base_dir,
            file_filter,
        )
        if files:
            self._import_file_list(files)

    def _import_file_list(self, files: list):
        added = 0
        for fp in files:
            if fp and os.path.isfile(fp):
                self.model.add_to_media_bin(fp, emit_signal=False)
                added += 1
        if added > 0:
            self.model.media_bin_changed.emit()
            self.model.log(f"Media Bin : {added} média(s) importé(s) dans le chutier.")

    def _remove_selected_item(self):
        item = self.list_widget.currentItem()
        if item is None:
            return
        item_id = item.data(Qt.ItemDataRole.UserRole + 1)
        if item_id:
            self.model.remove_from_media_bin(str(item_id))

    def _start_rename_selected_item(self):
        item = self.list_widget.currentItem()
        if item is not None:
            self._start_rename_item(item)

    def _start_rename_item(self, item: QListWidgetItem):
        if item is None:
            return
        raw_name = str(item.data(Qt.ItemDataRole.UserRole + 3) or item.text()).strip()
        if raw_name.endswith("[OFFLINE]"):
            raw_name = raw_name[:-9].strip()
        self._updating_bin = True
        item.setText(raw_name)
        self._updating_bin = False
        self.list_widget.setCurrentItem(item)
        self.list_widget.setFocus()
        self.list_widget.editItem(item)

    def _on_bin_item_changed(self, item: QListWidgetItem):
        if self._updating_bin or item is None:
            return
        item_id = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
        is_online = bool(item.data(Qt.ItemDataRole.UserRole + 2))
        old_name = str(item.data(Qt.ItemDataRole.UserRole + 3) or "")
        new_name = (item.text() or "").strip()
        if new_name.endswith("[OFFLINE]"):
            new_name = new_name[:-9].strip()
        if not item_id or not new_name or new_name == old_name:
            self._updating_bin = True
            item.setText(old_name if is_online else f"{old_name}  [OFFLINE]")
            self._updating_bin = False
            return
        self._updating_bin = True
        item.setData(Qt.ItemDataRole.UserRole + 3, new_name)
        item.setText(new_name if is_online else f"{new_name}  [OFFLINE]")
        self._updating_bin = False
        QTimer.singleShot(0, lambda iid=item_id, nm=new_name: self.model.rename_media_bin_item(iid, nm))

    def _on_bin_editor_closed(self, _editor, _hint):
        """Restaure le tag [OFFLINE] si l'utilisateur annule le renommage d'un média offline par Échap."""
        item = self.list_widget.currentItem()
        if item is None:
            return
        is_online = bool(item.data(Qt.ItemDataRole.UserRole + 2))
        raw_name = str(item.data(Qt.ItemDataRole.UserRole + 3) or "")
        if not is_online and raw_name and not item.text().endswith("[OFFLINE]"):
            self._updating_bin = True
            item.setText(f"{raw_name}  [OFFLINE]")
            self._updating_bin = False

    def _on_item_double_clicked(self, item: QListWidgetItem):
        if item is None:
            return
        self._start_rename_item(item)

    def _assign_current_to_selection(self):
        item = self.list_widget.currentItem()
        if item is None:
            self.prompt_import_files()
            return
        fpath = str(item.data(Qt.ItemDataRole.UserRole) or "")
        item_id = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
        if fpath and not os.path.isfile(fpath):
            self._prompt_relink_item(item_id, fpath)
            return
        if fpath:
            self.sig_assign_media_to_selection.emit(fpath)


class DashboardMatrixWidget(QWidget):
    """Grille matricielle par colonnes (Mode Millumin synchronisé à la volée) :
    - Lignes de haut en bas : Layers vidéo (avec œil, cadenas, fader d'opacité, Blend Mode et badge Surface cible),
      puis piste 'Audio Master' (avec dessin de la waveform) et piste 'OSC / Art-Net'.
    - Colonnes : États/Cues du spectacle (encadrées d'un contour vert lumineux lorsqu'actives).
    - Continuité inter-colonnes '->' ('Continuer média') et Crossfade global réglable."""

    sig_toggle_media_bin = pyqtSignal(bool)
    sig_dashboard_selection_changed = pyqtSignal(str, dict)  # ("column"|"layer"|"media", info_dict)

    def __init__(self, model: ProjectModel, engine: MediaEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self._layer_header_widgets: List[DashboardLayerHeaderWidget] = []
        self._visible_cue_indices: List[int] = []
        self._last_struct_sig = None
        self._show_lock_active: bool = False
        self._selection_kind: str = "column"
        self._selected_layer_id: str = ""
        self._selected_media_ref: Optional[Tuple[int, int]] = None  # (row, start_cue_idx)
        self._last_header_dblclick_ts: float = 0.0
        self._last_cell_dblclick_ts: float = 0.0
        self._build_ui()

        self.model.project_loaded.connect(self.rebuild_matrix)
        self.model.cues_reordered.connect(self.rebuild_matrix)
        self.model.cue_added.connect(lambda _: self.rebuild_matrix())
        self.model.cue_removed.connect(lambda _: self.rebuild_matrix())
        self.model.layers_changed.connect(self._on_layers_or_surfaces_changed)
        self.model.surfaces_changed.connect(self._on_layers_or_surfaces_changed)
        self.model.cue_updated.connect(self._on_cue_updated)
        self.model.cue_runtime_updated.connect(self._on_runtime_update)
        self.model.selection_changed.connect(self._on_selection_changed)
        self.model.history_changed.connect(self._on_history_changed)
        self._on_history_changed(self.model.can_undo(), self.model.can_redo())

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Barre supérieure d'outils Dashboard (Style macOS Dark Pastel — sans bouton Media Bin)
        top_bar = QFrame(self)
        top_bar.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
            QLabel { background: transparent; border: none; }
        """)
        top_bar.setFixedHeight(42)
        header_bar = QHBoxLayout(top_bar)
        header_bar.setContentsMargins(10, 4, 10, 4)
        header_bar.setSpacing(6)

        self.btn_trig_col = QPushButton("", top_bar)
        self.btn_trig_col.setIcon(get_line_icon("play", "#F0FFF4", 16, stroke=2.0))
        self.btn_trig_col.setIconSize(QSize(16, 16))
        self.btn_trig_col.setFixedSize(36, 28)
        self.btn_trig_col.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_trig_col.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_trig_col.setToolTip("Lancer la colonne sélectionnée — Déclenche simultanément toutes les cellules de la colonne (Barre Espace)")
        self.btn_trig_col.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                border: 1px solid #68D391;
                border-radius: 8px;
            }
            QPushButton:hover { background-color: #2A684C; border-color: #9AE6B4; }
        """)
        self.btn_trig_col.clicked.connect(self._trigger_selected_column)
        header_bar.addWidget(self.btn_trig_col)

        # Réglage du temps de transition (Crossfade) global inter-colonnes
        lbl_cf = QLabel(top_bar)
        lbl_cf.setPixmap(get_line_pixmap("crossfade", "#94A3B8", 16, stroke=1.8))
        lbl_cf.setFixedSize(20, 20)
        lbl_cf.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_cf.setToolTip("Durée du fondu enchaîné (Crossfade) global inter-colonnes")
        header_bar.addWidget(lbl_cf)

        self.sp_global_crossfade = QDoubleSpinBox(top_bar)
        self.sp_global_crossfade.setRange(0.0, 60.0)
        self.sp_global_crossfade.setDecimals(1)
        self.sp_global_crossfade.setSingleStep(0.5)
        self.sp_global_crossfade.setSuffix(" s")
        self.sp_global_crossfade.setFixedWidth(74)
        self.sp_global_crossfade.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.sp_global_crossfade.setValue(float(self.model.settings.dashboard_crossfade_sec))
        self.sp_global_crossfade.setToolTip("Temps de transition (Crossfade) global appliqué lors du déclenchement d'une Colonne")
        self.sp_global_crossfade.valueChanged.connect(self._on_global_crossfade_changed)
        header_bar.addWidget(self.sp_global_crossfade)

        # Bouton de continuité inter-colonnes Millumin — Line icon compacte
        self.btn_toggle_continuity = QPushButton("", top_bar)
        self.btn_toggle_continuity.setIcon(get_line_icon("continue", "#EBF8FF", 17, stroke=2.0))
        self.btn_toggle_continuity.setIconSize(QSize(17, 17))
        self.btn_toggle_continuity.setFixedSize(36, 28)
        self.btn_toggle_continuity.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_continuity.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_toggle_continuity.setToolTip(
            "Continuer le média — Active ou désactive la continuité du Layer sur la cellule sélectionnée"
        )
        self.btn_toggle_continuity.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                border: 1px solid rgba(144, 205, 244, 0.55);
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #35547D;
                border-color: #90CDF4;
            }
        """)
        self.btn_toggle_continuity.clicked.connect(self._toggle_continuity_on_current_cell)
        header_bar.addWidget(self.btn_toggle_continuity)

        self.btn_add_layer = QPushButton("", top_bar)
        self.btn_add_layer.setIcon(get_line_icon("layers_plus", "#E2E8F0", 17, stroke=1.9))
        self.btn_add_layer.setIconSize(QSize(17, 17))
        self.btn_add_layer.setFixedSize(36, 28)
        self.btn_add_layer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_layer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_add_layer.setToolTip("Ajouter un nouveau Layer vidéo au projet (synchronisé avec la Cue List et le Preview)")
        self.btn_add_layer.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 8px;
            }
            QPushButton:hover { background-color: #363C4D; border-color: rgba(144, 205, 244, 0.55); }
        """)
        self.btn_add_layer.clicked.connect(lambda: self.model.add_layer())
        header_bar.addWidget(self.btn_add_layer)

        header_bar.addStretch()

        # Contrôles d'échelle des Colonnes (↔) et des Lignes (↕) orientés icônes + Reset
        lbl_col_scale = QLabel("↔", top_bar)
        lbl_col_scale.setToolTip("Largeur des colonnes du Dashboard")
        lbl_col_scale.setStyleSheet("color: #94A3B8; font-weight: 700; font-size: 13px;")
        header_bar.addWidget(lbl_col_scale)

        self.sl_col_scale = QSlider(Qt.Orientation.Horizontal, top_bar)
        self.sl_col_scale.setRange(95, 380)
        self.sl_col_scale.setFixedWidth(68)
        self.sl_col_scale.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sl_col_scale.setValue(int(getattr(self.model.settings, "dashboard_col_width", 210)))
        self.sl_col_scale.setToolTip("Ajuster la largeur des Colonnes (Ctrl + Molette sur la grille • Molette / Maj + Molette : défilement horizontal)")
        self.sl_col_scale.valueChanged.connect(self._on_col_scale_slider_changed)
        header_bar.addWidget(self.sl_col_scale)

        lbl_row_scale = QLabel("↕", top_bar)
        lbl_row_scale.setToolTip("Hauteur des lignes/pistes du Dashboard")
        lbl_row_scale.setStyleSheet("color: #94A3B8; font-weight: 700; font-size: 13px;")
        header_bar.addWidget(lbl_row_scale)

        self.sl_row_scale = QSlider(Qt.Orientation.Horizontal, top_bar)
        self.sl_row_scale.setRange(38, 125)
        self.sl_row_scale.setFixedWidth(68)
        self.sl_row_scale.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sl_row_scale.setValue(int(getattr(self.model.settings, "dashboard_row_height", 64)))
        self.sl_row_scale.setToolTip("Ajuster la hauteur des Lignes/Pistes (ou Alt + Molette / Ctrl + Molette sur la grille)")
        self.sl_row_scale.valueChanged.connect(self._on_row_scale_slider_changed)
        header_bar.addWidget(self.sl_row_scale)

        self.btn_reset_scale = QPushButton("", top_bar)
        self.btn_reset_scale.setIcon(get_line_icon("reset", "#E2E8F0", 15, stroke=1.9))
        self.btn_reset_scale.setIconSize(QSize(15, 15))
        self.btn_reset_scale.setFixedSize(28, 26)
        self.btn_reset_scale.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_scale.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_reset_scale.setToolTip("Réinitialiser le zoom du Dashboard à 100 % (Colonnes 210 px, Lignes 64 px)")
        self.btn_reset_scale.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
            }
            QPushButton:hover { background-color: #363C4D; border-color: rgba(144, 205, 244, 0.50); }
        """)
        self.btn_reset_scale.clicked.connect(self._reset_matrix_scale)
        header_bar.addWidget(self.btn_reset_scale)

        layout.addWidget(top_bar)

        # Bandeau discret de Chapitre actif au-dessus de la grille (les Chapitres n'occupent plus de colonne)
        self.chapter_banner = QFrame(self)
        self.chapter_banner.setFixedHeight(26)
        self.chapter_banner.setStyleSheet("""
            QFrame {
                background-color: #1F242E;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 7px;
            }
            QLabel { background: transparent; border: none; }
        """)
        ch_lay = QHBoxLayout(self.chapter_banner)
        ch_lay.setContentsMargins(10, 2, 10, 2)
        ch_lay.setSpacing(8)
        self.lbl_dash_ch_dot = QLabel("", self.chapter_banner)
        self.lbl_dash_ch_dot.setFixedSize(10, 10)
        self.lbl_dash_ch_dot.setStyleSheet("background-color: #475569; border-radius: 5px;")
        ch_lay.addWidget(self.lbl_dash_ch_dot)

        self.lbl_dash_ch_prefix = QLabel("CHAPITRE", self.chapter_banner)
        self.lbl_dash_ch_prefix.setStyleSheet("color: #94A3B8; font-size: 9px; font-weight: 700; letter-spacing: 0.6px;")
        ch_lay.addWidget(self.lbl_dash_ch_prefix)

        self.lbl_dash_ch_name = QLabel("Hors chapitre", self.chapter_banner)
        self.lbl_dash_ch_name.setStyleSheet("color: #CBD5E1; font-size: 11px; font-weight: 700;")
        ch_lay.addWidget(self.lbl_dash_ch_name, 1)

        self.lbl_dash_ch_hint = QLabel("", self.chapter_banner)
        self.lbl_dash_ch_hint.setStyleSheet("color: #64748B; font-size: 10px;")
        ch_lay.addWidget(self.lbl_dash_ch_hint)
        layout.addWidget(self.chapter_banner)

        # Conteneur de la matrice : Pistes figées à gauche + languette fléchée (◂ / ▸) + Colonnes défilables à droite
        self.setMinimumWidth(0)
        matrix_box = QWidget(self)
        matrix_box.setMinimumWidth(0)
        matrix_hlayout = QHBoxLayout(matrix_box)
        matrix_hlayout.setContentsMargins(0, 0, 0, 0)
        matrix_hlayout.setSpacing(0)

        header_qss = """
            QHeaderView::section {
                background-color: #23262F;
                color: #94A3B8;
                font-weight: 600;
                font-size: 11px;
                padding: 7px 10px;
                border: none;
                border-right: 1px solid rgba(255, 255, 255, 0.06);
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            }
            QHeaderView::section:hover {
                background-color: #2B2F3A;
                color: #F1F5F9;
            }
        """

        # 1. Table figée à gauche : garde le nom et les contrôles des pistes/layers visibles (repliable via la languette ◂ / ▸)
        self.frozen_tracks_table = QTableWidget(0, 1, matrix_box)
        self.frozen_tracks_table.setFixedWidth(278)
        self.frozen_tracks_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.frozen_tracks_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.frozen_tracks_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.frozen_tracks_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frozen_tracks_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frozen_tracks_table.verticalHeader().setVisible(False)
        self.frozen_tracks_table.horizontalHeader().setStretchLastSection(True)
        self.frozen_tracks_table.horizontalHeader().setFixedHeight(34)
        self.frozen_tracks_table.horizontalHeader().setStyleSheet(header_qss)
        self.frozen_tracks_table.setHorizontalHeaderLabels(["📌 PISTES / LAYERS (Haut = 1er plan)"])
        self.frozen_tracks_table.setStyleSheet("""
            QTableWidget {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-top-left-radius: 10px;
                border-bottom-left-radius: 10px;
                border-top-right-radius: 0px;
                border-bottom-right-radius: 0px;
            }
        """)
        matrix_hlayout.addWidget(self.frozen_tracks_table)

        # Petite languette verticale fléchée (◂ / ▸) pour replier/déployer le volet des pistes en 1 clic
        self.btn_tracks_collapse_handle = QPushButton("◂", matrix_box)
        self.btn_tracks_collapse_handle.setFixedWidth(16)
        self.btn_tracks_collapse_handle.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.btn_tracks_collapse_handle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tracks_collapse_handle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_tracks_collapse_handle.setToolTip("Replier / Déployer le panneau des pistes et layers")
        self.btn_tracks_collapse_handle.setStyleSheet("""
            QPushButton {
                background-color: #23262F;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-left: none;
                border-top-right-radius: 8px;
                border-bottom-right-radius: 8px;
                border-top-left-radius: 0px;
                border-bottom-left-radius: 0px;
                padding: 0px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2A4365;
                color: #EBF8FF;
                border-color: rgba(144, 205, 244, 0.40);
            }
        """)
        self.btn_tracks_collapse_handle.clicked.connect(self._toggle_tracks_panel)
        matrix_hlayout.addWidget(self.btn_tracks_collapse_handle)
        matrix_hlayout.addSpacing(4)

        # 2. Table matricielle scrollable : Col 0 masquée (car figée dans frozen_tracks_table), Col 1..N = Colonnes du spectacle
        self.grid_table = DashboardMatrixTable(0, 1, self, matrix_box)
        self.grid_table.setMinimumWidth(120)
        self.grid_table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.grid_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.grid_table.setStyleSheet("""
            QTableWidget {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-top-right-radius: 10px;
                border-bottom-right-radius: 10px;
                border-top-left-radius: 0px;
                border-bottom-left-radius: 0px;
            }
            QScrollBar:horizontal {
                background: #14171F;
                height: 12px;
                margin: 0px 2px 1px 2px;
                border-top: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 6px;
            }
            QScrollBar::handle:horizontal {
                background: #4E5B74;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 5px;
                min-width: 48px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #7FA7D6;
                border-color: #90CDF4;
            }
            QScrollBar::handle:horizontal:pressed {
                background: #90CDF4;
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                border: none;
                background: none;
                width: 0px;
            }
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
                background: transparent;
            }
        """)
        self.dashboard_col_header = DashboardColumnHeaderView(self, self.grid_table)
        self.grid_table.setHorizontalHeader(self.dashboard_col_header)
        self.grid_table.verticalHeader().setVisible(False)
        self.grid_table.verticalHeader().setDefaultSectionSize(64)
        self.dashboard_col_header.setStretchLastSection(False)
        self.dashboard_col_header.setFixedHeight(34)
        self.dashboard_col_header.setDefaultSectionSize(210)
        self.dashboard_col_header.setMinimumSectionSize(85)
        self.grid_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.grid_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.grid_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid_table.customContextMenuRequested.connect(self._on_context_menu)
        self.dashboard_col_header.sectionClicked.connect(self._on_column_header_clicked)
        self.dashboard_col_header.sectionDoubleClicked.connect(self._on_column_header_double_clicked)
        self.dashboard_col_header.sectionResized.connect(self._on_column_section_resized)
        self.grid_table.cellClicked.connect(self._on_cell_clicked)
        self.grid_table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.grid_table.sig_cell_dropped.connect(self._on_cell_dropped)
        self.grid_table.sig_span_resized.connect(self._on_span_resized)
        self.grid_table.sig_span_moved.connect(self._on_span_moved)
        self.grid_table.sig_external_files_dropped.connect(self._on_external_files_dropped)

        # Synchronisation verticale 1:1 entre la colonne figée des pistes et la grille des colonnes
        self.grid_table.verticalScrollBar().valueChanged.connect(
            self.frozen_tracks_table.verticalScrollBar().setValue
        )
        self.frozen_tracks_table.verticalScrollBar().valueChanged.connect(
            self.grid_table.verticalScrollBar().setValue
        )
        # Relayer aussi la molette sur la zone vide sous les pistes figées (ou avec Maj/molette horizontale) vers le défilement horizontal
        self.frozen_tracks_table.viewport().installEventFilter(self)

        self.matrix_delegate = DashboardMatrixDelegate(self, self.grid_table)
        self.grid_table.setItemDelegate(self.matrix_delegate)
        matrix_hlayout.addWidget(self.grid_table, 1)

        layout.addWidget(matrix_box, 1)
        self._updating_scale = False
        self.rebuild_matrix()

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.Wheel
            and hasattr(self, "frozen_tracks_table")
            and obj is self.frozen_tracks_table.viewport()
            and hasattr(self, "grid_table")
            and self.grid_table is not None
        ):
            vbar = self.frozen_tracks_table.verticalScrollBar()
            can_v = (vbar is not None and vbar.maximum() > vbar.minimum())
            mods = event.modifiers()
            ang = event.angleDelta()
            px = event.pixelDelta()
            is_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            is_native_h = (abs(ang.x()) > abs(ang.y()) and ang.x() != 0) or (
                abs(px.x()) > abs(px.y()) and px.x() != 0
            )
            if is_shift or is_native_h or (not can_v):
                if self.grid_table._handle_wheel_event(event):
                    return True
        return super().eventFilter(obj, event)

    def set_tracks_panel_visible(self, visible: bool):
        vis = bool(visible)
        self.frozen_tracks_table.setVisible(vis)
        self.btn_tracks_collapse_handle.setText("◂" if vis else "▸")
        self.btn_tracks_collapse_handle.setToolTip(
            "Replier le panneau des pistes et layers" if vis else "Déployer le panneau des pistes et layers"
        )
        if vis:
            self.btn_tracks_collapse_handle.setStyleSheet("""
                QPushButton {
                    background-color: #23262F;
                    color: #94A3B8;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-left: none;
                    border-top-right-radius: 8px;
                    border-bottom-right-radius: 8px;
                    border-top-left-radius: 0px;
                    border-bottom-left-radius: 0px;
                    padding: 0px;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #2A4365;
                    color: #EBF8FF;
                    border-color: rgba(144, 205, 244, 0.40);
                }
            """)
        else:
            self.btn_tracks_collapse_handle.setStyleSheet("""
                QPushButton {
                    background-color: #23262F;
                    color: #90CDF4;
                    border: 1px solid rgba(144, 205, 244, 0.30);
                    border-radius: 8px;
                    padding: 0px;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #2A4365;
                    color: #EBF8FF;
                    border-color: rgba(144, 205, 244, 0.65);
                }
            """)
        QTimer.singleShot(0, self.sync_horizontal_scrollbar)

    def _toggle_tracks_panel(self):
        self.set_tracks_panel_visible(self.frozen_tracks_table.isHidden())

    def sync_horizontal_scrollbar(self):
        """Synchronise la géométrie de l'en-tête et la plage complète de la barre de défilement horizontale
        afin de toujours pouvoir défiler jusqu'à la toute dernière colonne à droite (même panneaux latéraux ouverts)."""
        grid = getattr(self, "grid_table", None)
        if grid is None:
            return
        hdr = grid.horizontalHeader()
        if hdr is not None:
            hdr.setStretchLastSection(False)
            hdr.updateGeometries()
        grid.updateGeometries()
        hbar = grid.horizontalScrollBar()
        vp = grid.viewport()
        if hbar is not None and vp is not None:
            vp_w = max(1, int(vp.width()))
            total_w = 0
            for col in range(1, grid.columnCount()):
                if not grid.isColumnHidden(col):
                    total_w += max(0, int(grid.columnWidth(col)))
            expected_max = max(0, total_w - vp_w)
            hbar.setSingleStep(48)
            hbar.setPageStep(max(120, vp_w - 40))
            if hbar.maximum() < expected_max:
                hbar.setRange(0, expected_max)
        if hdr is not None and hdr.viewport() is not None:
            hdr.viewport().update()
        grid.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sync_horizontal_scrollbar()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.sync_horizontal_scrollbar)

    def set_show_lock(self, locked: bool):
        """Verrouille les modifications du Dashboard en mode Show Lock tout en laissant le déclenchement des colonnes actif."""
        self._show_lock_active = bool(locked)
        for attr in ("sp_global_crossfade", "btn_toggle_continuity", "btn_add_layer", "frozen_tracks_table"):
            w = getattr(self, attr, None)
            if w is not None:
                w.setEnabled(not self._show_lock_active)
        if hasattr(self, "grid_table") and self.grid_table is not None:
            self.grid_table.setAcceptDrops(not self._show_lock_active)
            self.grid_table.viewport().update()

    def is_row_locked(self, row: int) -> bool:
        """Retourne True si la piste à la ligne `row` est verrouillée (🔒) contre toute modification accidentelle."""
        if getattr(self, "_show_lock_active", False):
            return True
        num_layers = len(self.model.layers)
        if 0 <= row < num_layers:
            return bool(self.model.layers[row].locked)
        if row == num_layers:
            return bool(getattr(self.model.settings, "audio_track_locked", False))
        if row == num_layers + 1:
            return bool(getattr(self.model.settings, "network_track_locked", False))
        return False

    def get_row_track_label(self, row: int) -> str:
        """Retourne le nom court de la piste sur la ligne `row` (pour rappel permanent dans les cellules)."""
        num_layers = len(self.model.layers)
        if 0 <= row < num_layers:
            return self.model.layers[row].name
        if row == num_layers:
            return "Audio Master"
        if row == num_layers + 1:
            return "OSC / Art-Net"
        return ""

    def _on_col_scale_slider_changed(self, val: int):
        if getattr(self, "_updating_scale", False):
            return
        self.model.settings.dashboard_col_width = max(95, min(380, int(val)))
        self.apply_matrix_scale()

    def _on_row_scale_slider_changed(self, val: int):
        if getattr(self, "_updating_scale", False):
            return
        self.model.settings.dashboard_row_height = max(38, min(125, int(val)))
        self.apply_matrix_scale()

    def _reset_matrix_scale(self):
        self.model.settings.dashboard_col_width = 210
        self.model.settings.dashboard_row_height = 64
        self._updating_scale = True
        self.sl_col_scale.setValue(210)
        self.sl_row_scale.setValue(64)
        self._updating_scale = False
        self.apply_matrix_scale()

    def step_zoom_scale(self, col_step: int, row_step: int):
        """Zoom progressif des colonnes et/ou des lignes via Ctrl/Shift/Alt + Molette."""
        new_col_w = max(95, min(380, int(getattr(self.model.settings, "dashboard_col_width", 210)) + col_step))
        new_row_h = max(38, min(125, int(getattr(self.model.settings, "dashboard_row_height", 64)) + row_step))
        self.model.settings.dashboard_col_width = new_col_w
        self.model.settings.dashboard_row_height = new_row_h
        self._updating_scale = True
        self.sl_col_scale.setValue(new_col_w)
        self.sl_row_scale.setValue(new_row_h)
        self._updating_scale = False
        self.apply_matrix_scale()

    def _on_column_section_resized(self, logical_index: int, old_size: int, new_size: int):
        """Permet aussi de redimensionner directement une colonne à la souris sur son bord d'en-tête."""
        if logical_index <= 0 or getattr(self, "_updating_scale", False):
            return
        self.sync_horizontal_scrollbar()

    def apply_matrix_scale(self):
        """Applique la largeur des colonnes et la hauteur des lignes sur la table figée et la grille."""
        self._updating_scale = True
        col_w = max(95, min(380, int(getattr(self.model.settings, "dashboard_col_width", 210))))
        row_h = max(38, min(125, int(getattr(self.model.settings, "dashboard_row_height", 64))))

        total_rows = self.grid_table.rowCount()
        total_cols = self.grid_table.columnCount()

        self.grid_table.verticalHeader().setDefaultSectionSize(row_h)
        self.frozen_tracks_table.verticalHeader().setDefaultSectionSize(row_h)
        for r in range(total_rows):
            self.grid_table.setRowHeight(r, row_h)
            self.frozen_tracks_table.setRowHeight(r, row_h)

        for col in range(1, total_cols):
            self.grid_table.setColumnWidth(col, col_w)

        self._updating_scale = False
        self.frozen_tracks_table.viewport().update()
        self.sync_horizontal_scrollbar()

    def _col_to_cue_idx(self, col: int) -> int:
        """Convertit un index de colonne Dashboard (1..N) en index réel dans self.model.cues (hors Chapitres)."""
        pos = int(col) - 1
        if 0 <= pos < len(self._visible_cue_indices):
            return self._visible_cue_indices[pos]
        return -1

    def _cue_idx_to_col(self, cue_idx: int) -> int:
        """Convertit un index réel dans self.model.cues en colonne Dashboard (1..N), ou -1 si c'est un Chapitre."""
        try:
            return self._visible_cue_indices.index(int(cue_idx)) + 1
        except ValueError:
            return -1

    def _refresh_active_chapter_banner(self):
        """Met à jour le bandeau discret au-dessus du Dashboard affichant le chapitre actif (couleur + titre)."""
        if not hasattr(self, "chapter_banner") or self.chapter_banner is None:
            return
        ref_idx = -1
        if self.engine is not None:
            playing = self.engine.get_primary_active_cue()
            if playing is not None:
                ref_idx = self.model.get_index_of_cue(playing)
        if ref_idx < 0:
            ref_idx = self.model.selected_index
        ch_cue, ch_ord = self.model.get_parent_chapter_for_index(ref_idx) if ref_idx >= 0 else (None, 0)
        if ch_cue is not None:
            ch_hex = str(getattr(ch_cue, "chapter_color", "#2A4365") or "#2A4365")
            base_c = QColor(ch_hex)
            if not base_c.isValid():
                base_c = QColor("#2A4365")
            accent_c = base_c.lighter(145) if base_c.lightness() < 105 else base_c
            self.chapter_banner.setStyleSheet(
                f"QFrame {{ background-color: rgba({base_c.red()}, {base_c.green()}, {base_c.blue()}, 55); "
                f"border: 1px solid rgba({accent_c.red()}, {accent_c.green()}, {accent_c.blue()}, 140); "
                f"border-left: 4px solid {accent_c.name()}; border-radius: 7px; }} "
                f"QLabel {{ background: transparent; border: none; }}"
            )
            self.lbl_dash_ch_dot.setStyleSheet(f"background-color: {accent_c.name()}; border-radius: 5px;")
            self.lbl_dash_ch_name.setText(f"§ {ch_cue.name}")
            self.lbl_dash_ch_name.setStyleSheet("color: #F8FAFC; font-size: 11px; font-weight: 700;")
            self.lbl_dash_ch_hint.setText(f"Chapitre {ch_ord}")
            self.chapter_banner.setToolTip(f"Chapitre actif : § Chapitre {ch_ord} — {ch_cue.name}")
        else:
            self.chapter_banner.setStyleSheet(
                "QFrame { background-color: #1F242E; border: 1px solid rgba(255, 255, 255, 0.08); "
                "border-left: 4px solid #475569; border-radius: 7px; } "
                "QLabel { background: transparent; border: none; }"
            )
            self.lbl_dash_ch_dot.setStyleSheet("background-color: #475569; border-radius: 5px;")
            self.lbl_dash_ch_name.setText("Hors chapitre")
            self.lbl_dash_ch_name.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600;")
            self.lbl_dash_ch_hint.setText("")
            self.chapter_banner.setToolTip("Aucun chapitre parent avant cette Cue")

    def _struct_signature(self) -> tuple:
        layer_ids = tuple((l.id, l.name) for l in self.model.layers)
        cue_sig = tuple((c.id, c.is_chapter()) for c in self.model.cues)
        return (layer_ids, cue_sig)

    def refresh_matrix(self):
        """Rafraîchit le Dashboard (reconstruit la grille si le nombre de Layers ou de Colonnes a changé,
        sinon met à jour les en-têtes et redessine la matrice instantanément)."""
        if self._struct_signature() != self._last_struct_sig:
            self.rebuild_matrix()
        else:
            self._sync_layer_headers()
            self._update_column_headers()
            self._refresh_active_chapter_banner()
            self.frozen_tracks_table.viewport().update()
            self.grid_table.viewport().update()

    def rebuild_matrix(self):
        """Reconstruit la structure des lignes (Layers vidéo + Audio Master + OSC/Art-Net) et des colonnes
        (uniquement les Cues jouables : les Chapitres sont affichés dans le bandeau supérieur)."""
        self._last_struct_sig = self._struct_signature()
        self._visible_cue_indices = [i for i, c in enumerate(self.model.cues) if not c.is_chapter()]
        layers = self.model.layers
        total_rows = len(layers) + 2
        total_cols = 1 + len(self._visible_cue_indices)

        self.frozen_tracks_table.setRowCount(total_rows)
        self.frozen_tracks_table.setColumnCount(1)
        self.frozen_tracks_table.setHorizontalHeaderLabels(["📌 PISTES / LAYERS (Haut = 1er plan)"])

        self.grid_table.setRowCount(total_rows)
        self.grid_table.setColumnCount(total_cols)
        # La colonne 0 de grid_table est masquée car les en-têtes de pistes sont figés dans self.frozen_tracks_table
        self.grid_table.setColumnHidden(0, True)

        # Colonne figée à gauche : Widgets de contrôle de chaque Layer vidéo + Audio Master + OSC / Art-Net
        self._layer_header_widgets.clear()
        for r, layer in enumerate(layers):
            w_lyr = DashboardLayerHeaderWidget(layer, self.model, self.frozen_tracks_table)
            w_lyr.sig_layer_selected.connect(self._on_layer_header_selected)
            w_lyr.set_selected(self._selection_kind == "layer" and layer.id == self._selected_layer_id)
            self.frozen_tracks_table.setCellWidget(r, 0, w_lyr)
            self._layer_header_widgets.append(w_lyr)

        self.w_audio_header = DashboardStaticTrackHeaderWidget("audio", self.model, self.frozen_tracks_table)
        self.frozen_tracks_table.setCellWidget(len(layers), 0, self.w_audio_header)

        self.w_net_header = DashboardStaticTrackHeaderWidget("network", self.model, self.frozen_tracks_table)
        self.frozen_tracks_table.setCellWidget(len(layers) + 1, 0, self.w_net_header)

        # S'assurer que chaque cellule (r, col>=1) possède un QTableWidgetItem et que les colonnes sont redimensionnables
        self.grid_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for col in range(1, total_cols):
            for r in range(total_rows):
                if self.grid_table.item(r, col) is None:
                    self.grid_table.setItem(r, col, QTableWidgetItem())

        self._update_column_headers()
        self._refresh_active_chapter_banner()
        self.matrix_delegate._waveform_cache.clear()
        self.apply_matrix_scale()

    def _on_history_changed(self, can_undo: bool, can_redo: bool):
        if hasattr(self, "btn_dash_undo") and self.btn_dash_undo is not None:
            self.btn_dash_undo.setEnabled(can_undo)
            u_lbl = self.model.undo_Action_label() if can_undo else ""
            self.btn_dash_undo.setToolTip(
                f"↩ Annuler : {u_lbl} (Ctrl+Z)" if u_lbl else "↩ Annuler la dernière action (Ctrl+Z)"
            )
        if hasattr(self, "btn_dash_redo") and self.btn_dash_redo is not None:
            self.btn_dash_redo.setEnabled(can_redo)
            r_lbl = self.model.redo_action_label() if can_redo else ""
            self.btn_dash_redo.setToolTip(
                f"↪ Rétablir : {r_lbl} (Ctrl+Y / Ctrl+Shift+Z)" if r_lbl else "↪ Rétablir l'action annulée (Ctrl+Y)"
            )

    def _sync_layer_headers(self):
        for w in self._layer_header_widgets:
            w.sync_from_layer()
        if hasattr(self, "w_audio_header") and self.w_audio_header is not None:
            self.w_audio_header.sync_lock_state()
        if hasattr(self, "w_net_header") and self.w_net_header is not None:
            self.w_net_header.sync_lock_state()

    def _update_column_headers(self):
        headers = ["PISTES / LAYERS (CONTRÔLES)"]
        for cue_idx in self._visible_cue_indices:
            if not (0 <= cue_idx < len(self.model.cues)):
                continue
            cue = self.model.cues[cue_idx]
            if cue.status == "Active":
                tag = " [ACTIVE]"
            elif cue.status == "Pre-Wait":
                tag = " [WAIT]"
            elif cue.status == "Paused":
                tag = " [PAUSE]"
            else:
                tag = ""
            headers.append(f"Col {cue.num}: {cue.name}{tag}")
        self.grid_table.setHorizontalHeaderLabels(headers)
        if self.grid_table.horizontalHeader() is not None and self.grid_table.horizontalHeader().viewport() is not None:
            self.grid_table.horizontalHeader().viewport().update()
        self.sp_global_crossfade.blockSignals(True)
        self.sp_global_crossfade.setValue(float(self.model.settings.dashboard_crossfade_sec))
        self.sp_global_crossfade.blockSignals(False)

    def _on_layers_or_surfaces_changed(self):
        if self._struct_signature() != self._last_struct_sig:
            self.rebuild_matrix()
        else:
            self._sync_layer_headers()
            self.grid_table.viewport().update()

    def _on_cue_updated(self, index: int):
        if self._struct_signature() != self._last_struct_sig:
            self.rebuild_matrix()
            return
        self.matrix_delegate._waveform_cache.clear()
        self._update_column_headers()
        self._refresh_active_chapter_banner()
        self.grid_table.viewport().update()

    def _on_runtime_update(self, index: int):
        col = self._cue_idx_to_col(index)
        if 1 <= col < self.grid_table.columnCount() and 0 <= index < len(self.model.cues):
            cue = self.model.cues[index]
            tag = " [ACTIVE]" if cue.status == "Active" else (" [WAIT]" if cue.status == "Pre-Wait" else (" [PAUSE]" if cue.status == "Paused" else ""))
            expected = f"Col {cue.num}: {cue.name}{tag}"
            h_item = self.grid_table.horizontalHeaderItem(col)
            if h_item is not None and h_item.text() != expected:
                h_item.setText(expected)
            self._refresh_active_chapter_banner()
            if self.grid_table.horizontalHeader() is not None and self.grid_table.horizontalHeader().viewport() is not None:
                self.grid_table.horizontalHeader().viewport().update()
            self.grid_table.viewport().update()

    def _on_selection_changed(self, index: int):
        self._refresh_active_chapter_banner()
        if self.grid_table.horizontalHeader() is not None and self.grid_table.horizontalHeader().viewport() is not None:
            self.grid_table.horizontalHeader().viewport().update()
        self.grid_table.viewport().update()

    def _on_global_crossfade_changed(self, val: float):
        self.model.settings.dashboard_crossfade_sec = round(max(0.0, float(val)), 2)

    def _trigger_selected_column(self):
        idx = self.model.selected_index
        if 0 <= idx < len(self.model.cues):
            p_idx = self.model.find_next_playable_index(idx, inclusive=True)
            if p_idx >= 0:
                self.engine.trigger_dashboard_column(p_idx)

    def _set_explicit_selection(self, kind: str, layer_id: str = "", media_ref: Optional[Tuple[int, int]] = None, info: Optional[Dict[str, Any]] = None):
        self._selection_kind = kind
        self._selected_layer_id = layer_id if kind == "layer" else ""
        self._selected_media_ref = media_ref if kind == "media" else None
        for w in self._layer_header_widgets:
            w.set_selected(self._selection_kind == "layer" and w.layer.id == self._selected_layer_id)
        if self.grid_table.horizontalHeader() is not None and self.grid_table.horizontalHeader().viewport() is not None:
            self.grid_table.horizontalHeader().viewport().update()
        self.grid_table.viewport().update()
        self.sig_dashboard_selection_changed.emit(kind, dict(info or {}))

    def _on_layer_header_selected(self, layer_id: str):
        self._set_explicit_selection("layer", layer_id=layer_id, info={"layer_id": layer_id})

    def _on_column_header_clicked(self, col_idx: int):
        """Simple clic sur l'en-tête de colonne : sélectionne et prépare la colonne/Cue sans jamais lancer la lecture."""
        if col_idx <= 0:
            return
        if (time.monotonic() - getattr(self, "_last_header_dblclick_ts", 0.0)) < 0.35:
            return
        cue_idx = self._col_to_cue_idx(col_idx)
        if 0 <= cue_idx < len(self.model.cues):
            self.model.select_cue(cue_idx)
            self._set_explicit_selection("column", info={"cue_index": cue_idx})

    def _on_column_header_double_clicked(self, col_idx: int):
        """Double-clic sur l'en-tête de colonne : déclenche immédiatement la lecture de cette colonne/Cue."""
        if col_idx <= 0:
            return
        cue_idx = self._col_to_cue_idx(col_idx)
        if 0 <= cue_idx < len(self.model.cues):
            self._last_header_dblclick_ts = time.monotonic()
            self._set_explicit_selection("column", info={"cue_index": cue_idx})
            self.engine.trigger_dashboard_column(cue_idx)

    def get_media_span_at(self, row: int, cue_idx: int) -> Optional[Tuple[int, int, Dict]]:
        """Retourne (start_cue_idx, end_cue_idx, cell_dict) si la case (row, cue_idx) fait partie
        d'un bloc média (1 colonne ou étendu en lecture continue sur plusieurs colonnes, en sautant les Chapitres)."""
        if not (0 <= row < len(self.model.layers)) or not (0 <= cue_idx < len(self.model.cues)):
            return None
        layer_name = self.model.layers[row].name
        cues = self.model.cues
        cur_cue = cues[cue_idx]
        if cur_cue.is_chapter():
            return None
        cur_cell = cur_cue.get_cell_for_layer(layer_name)
        has_media = bool(cur_cell and cur_cell.get("file_path"))
        is_cont = cur_cue.is_layer_continued(layer_name)
        if not has_media and not is_cont:
            return None

        # 1. Remonter vers la colonne de début du bloc média (start_idx) en sautant les Chapitres
        start_idx = cue_idx
        head_cell = cur_cell if has_media else None
        if not has_media:
            for k in range(cue_idx - 1, -1, -1):
                c = cues[k]
                if c.is_chapter():
                    continue
                c_cell = c.get_cell_for_layer(layer_name)
                if c_cell and c_cell.get("file_path"):
                    start_idx = k
                    head_cell = c_cell
                    break
                if not c.is_layer_continued(layer_name):
                    break
            if head_cell is None:
                return None

        # 2. Avancer vers la dernière colonne continue du bloc média (end_idx) en sautant les Chapitres
        end_idx = start_idx
        for k in range(start_idx + 1, len(cues)):
            c = cues[k]
            if c.is_chapter():
                continue
            next_cell = c.get_cell_for_layer(layer_name)
            if next_cell and next_cell.get("file_path"):
                break
            if c.is_layer_continued(layer_name):
                end_idx = k
            else:
                break

        return (start_idx, end_idx, dict(head_cell))

    def _on_span_resized(self, row: int, old_start_col: int, old_end_col: int, new_start_col: int, new_end_col: int):
        """Étend ou réduit un bloc média en lecture continue d'une colonne Dashboard à une autre (hors Chapitres)."""
        if not (0 <= row < len(self.model.layers)) or not self._visible_cue_indices:
            return
        if self.is_row_locked(row):
            self.model.log(f"🔒 Piste '{self.get_row_track_label(row)}' verrouillée : déverrouillez-la (🔓) pour étirer ce média.")
            return
        cues = self.model.cues
        n_vis = len(self._visible_cue_indices)
        old_sp = max(0, min(n_vis - 1, old_start_col - 1))
        old_ep = max(old_sp, min(n_vis - 1, old_end_col - 1))
        new_sp = max(0, min(n_vis - 1, new_start_col - 1))
        new_ep = max(new_sp, min(n_vis - 1, new_end_col - 1))

        old_s = self._visible_cue_indices[old_sp]
        new_s = self._visible_cue_indices[new_sp]
        new_e = self._visible_cue_indices[new_ep]

        layer = self.model.layers[row]
        span = self.get_media_span_at(row, old_s)
        if span is None:
            return
        _, _, head_cell = span

        self.model.push_undo_state(f"Étirement média '{head_cell.get('name', '')}'")

        # 1. Nettoyer l'ancienne plage visible [old_sp .. old_ep] sur ce Layer
        touched = set()
        for p in range(old_sp, old_ep + 1):
            ci = self._visible_cue_indices[p]
            cues[ci].remove_cell_for_layer(layer.name)
            cues[ci].set_layer_continued(layer.name, False)
            touched.add(ci)

        # 2. Placer la tête du média sur new_s (en préservant ses réglages locaux media_overrides)
        new_cell = cues[new_s].set_cell_for_layer(
            layer.name,
            file_path=str(head_cell.get("file_path", "")),
            media_type=str(head_cell.get("media_type", "Vidéo")),
            name=str(head_cell.get("name", "")),
            opacity=int(head_cell.get("opacity", 100)),
            loop=bool(head_cell.get("loop", True)),
            hold_last_frame=bool(head_cell.get("hold_last_frame", True)),
            blend_mode=str(head_cell.get("blend_mode", layer.blend_mode)),
        )
        if isinstance(head_cell.get("media_overrides"), dict):
            new_cell["media_overrides"] = normalize_media_overrides(head_cell.get("media_overrides"))
        cues[new_s].set_layer_continued(layer.name, False)
        touched.add(new_s)

        # 3. Activer la lecture continue sur les colonnes visibles suivantes [new_sp + 1 .. new_ep]
        for p in range(new_sp + 1, new_ep + 1):
            ci = self._visible_cue_indices[p]
            cues[ci].remove_cell_for_layer(layer.name)
            cues[ci].set_layer_continued(layer.name, True)
            touched.add(ci)

        for ci in sorted(touched):
            self.model.notify_cue_updated(cues[ci])

        span_count = new_ep - new_sp + 1
        self.model.log(
            f"Dashboard : Média '{head_cell.get('name')}' étendu en lecture continue de Col {cues[new_s].num} à Col {cues[new_e].num} ({span_count} col.)"
        )
        self.grid_table.viewport().update()

    def _on_span_moved(self, src_row: int, old_start_col: int, old_end_col: int, dst_row: int, new_start_col: int):
        """Déplace un bloc média dans sa TOTALITÉ sur la grille Dashboard (hors Chapitres)."""
        num_layers = len(self.model.layers)
        cues = self.model.cues
        n_vis = len(self._visible_cue_indices)
        if not (0 <= src_row < num_layers) or not (0 <= dst_row < num_layers) or n_vis == 0:
            return
        if self.is_row_locked(src_row) or self.is_row_locked(dst_row):
            locked_lbl = self.get_row_track_label(src_row if self.is_row_locked(src_row) else dst_row)
            self.model.log(f"🔒 Piste '{locked_lbl}' verrouillée : déplacement annulé.")
            return

        old_sp = max(0, min(n_vis - 1, old_start_col - 1))
        old_ep = max(old_sp, min(n_vis - 1, old_end_col - 1))
        span_len = old_ep - old_sp + 1
        new_sp = max(0, min(max(0, n_vis - span_len), new_start_col - 1))
        new_ep = min(n_vis - 1, new_sp + span_len - 1)

        if src_row == dst_row and old_sp == new_sp:
            return

        old_s = self._visible_cue_indices[old_sp]
        new_s = self._visible_cue_indices[new_sp]
        new_e = self._visible_cue_indices[new_ep]

        src_layer = self.model.layers[src_row]
        dst_layer = self.model.layers[dst_row]
        span = self.get_media_span_at(src_row, old_s)
        if span is None:
            return
        _, _, head_cell = span

        self.model.push_undo_state(f"Déplacement média '{head_cell.get('name', '')}'")

        touched = set()
        for p in range(old_sp, old_ep + 1):
            ci = self._visible_cue_indices[p]
            cues[ci].remove_cell_for_layer(src_layer.name)
            cues[ci].set_layer_continued(src_layer.name, False)
            touched.add(ci)

        moved_cell = cues[new_s].set_cell_for_layer(
            dst_layer.name,
            file_path=str(head_cell.get("file_path", "")),
            media_type=str(head_cell.get("media_type", "Vidéo")),
            name=str(head_cell.get("name", "")),
            opacity=int(head_cell.get("opacity", 100)),
            loop=bool(head_cell.get("loop", True)),
            hold_last_frame=bool(head_cell.get("hold_last_frame", True)),
            blend_mode=str(head_cell.get("blend_mode", dst_layer.blend_mode)),
        )
        if isinstance(head_cell.get("media_overrides"), dict):
            moved_cell["media_overrides"] = normalize_media_overrides(head_cell.get("media_overrides"))
        cues[new_s].set_layer_continued(dst_layer.name, False)
        touched.add(new_s)

        for p in range(new_sp + 1, new_ep + 1):
            ci = self._visible_cue_indices[p]
            cues[ci].remove_cell_for_layer(dst_layer.name)
            cues[ci].set_layer_continued(dst_layer.name, True)
            touched.add(ci)

        for ci in sorted(touched):
            self.model.notify_cue_updated(cues[ci])

        self.model.select_cue(new_s)
        self.grid_table.setCurrentCell(dst_row, new_sp + 1)
        self.grid_table.viewport().update()
        self.model.log(
            f"Dashboard : Bloc média '{head_cell.get('name')}' ({span_len} col.) déplacé sur {dst_layer.name} (Col {cues[new_s].num} à Col {cues[new_e].num})"
        )

    def _on_cell_clicked(self, row: int, col: int):
        if col <= 0:
            return
        if (time.monotonic() - getattr(self, "_last_cell_dblclick_ts", 0.0)) < 0.35:
            return
        cue_idx = self._col_to_cue_idx(col)
        if not (0 <= cue_idx < len(self.model.cues)):
            return
        self.model.select_cue(cue_idx)

        # Distinguer explicitement la sélection d'un Média (clip/cellule) vs la sélection d'une Colonne vide
        if 0 <= row < len(self.model.layers):
            layer = self.model.layers[row]
            span = self.get_media_span_at(row, cue_idx)
            if span is not None:
                start_idx, _, cell_data = span
                head_cue = self.model.cues[start_idx]
                media_name = str(
                    cell_data.get("name")
                    or os.path.splitext(os.path.basename(str(cell_data.get("file_path", ""))))[0]
                    or head_cue.name
                )
                self._set_explicit_selection(
                    "media",
                    media_ref=(row, start_idx),
                    info={
                        "cue_index": start_idx,
                        "cue_id": head_cue.id,
                        "layer_name": layer.name,
                        "media_name": media_name,
                    },
                )
                return
        self._set_explicit_selection("column", info={"cue_index": cue_idx})

    def _on_cell_double_clicked(self, row: int, col: int):
        if col <= 0:
            return
        cue_idx = self._col_to_cue_idx(col)
        if 0 <= cue_idx < len(self.model.cues):
            self._last_cell_dblclick_ts = time.monotonic()
            self.engine.trigger_dashboard_column(cue_idx)

    def _toggle_continuity_on_current_cell(self):
        cue = self.model.current_cue()
        if cue is None or cue.is_chapter():
            return
        cue_idx = self.model.get_index_of_cue(cue)
        cur_row = self.grid_table.currentRow()
        if not (0 <= cur_row < len(self.model.layers)):
            cur_row = max(0, len(self.model.layers) - 1)
        if self.is_row_locked(cur_row):
            self.model.log(f"🔒 Piste '{self.get_row_track_label(cur_row)}' verrouillée : modification de continuité bloquée.")
            return
        span = self.get_media_span_at(cur_row, cue_idx)
        if span is not None:
            s_idx, e_idx, _ = span
            sc = self._cue_idx_to_col(s_idx)
            ec = self._cue_idx_to_col(e_idx)
            if sc >= 1 and ec >= 1:
                if ec < len(self._visible_cue_indices):
                    self._on_span_resized(cur_row, sc, ec, sc, ec + 1)
                    return
                elif ec > sc:
                    self._on_span_resized(cur_row, sc, ec, sc, ec - 1)
                    return
        cur_col = self._cue_idx_to_col(cue_idx)
        if cur_col > 1:
            target_layer = self.model.layers[cur_row].name
            self.model.push_undo_state(f"Continuité (->) sur {target_layer}")
            new_state = cue.toggle_layer_continued(target_layer)
            state_txt = "activée (->)" if new_state else "désactivée"
            self.model.log(f"Continuité Millumin '{target_layer}' sur Col {cue.num} ({cue.name}) : {state_txt}")
            self.model.notify_cue_updated(cue)

    def _move_cue_to_layer(self, cue: Cue, new_layer_name: str, src_layer_name: str = ""):
        """Déplace un bloc média complet (avec toutes ses colonnes étendues) vers un autre Layer."""
        if not cue or not new_layer_name or cue.is_chapter():
            return
        cue_idx = self.model.get_index_of_cue(cue)
        if cue_idx < 0:
            return
        src_row = -1
        dst_row = -1
        old_ln = src_layer_name or cue.layer_name
        for r, lyr in enumerate(self.model.layers):
            if MediaEngine._layer_matches(old_ln, lyr.name):
                src_row = r
            if MediaEngine._layer_matches(new_layer_name, lyr.name):
                dst_row = r
        if src_row >= 0 and dst_row >= 0:
            span = self.get_media_span_at(src_row, cue_idx)
            if span is not None:
                s_idx, e_idx, _ = span
                sc = self._cue_idx_to_col(s_idx)
                ec = self._cue_idx_to_col(e_idx)
                if sc >= 1 and ec >= 1:
                    self._on_span_moved(src_row, sc, ec, dst_row, sc)
                return

    def _shift_selected_media_layer(self, row_delta: int):
        """Monte (row_delta = -1) ou descend (row_delta = +1) le bloc média sélectionné (dans sa totalité) d'un Layer."""
        cue = self.model.current_cue()
        if cue is None or cue.is_chapter() or not self.model.layers:
            return
        cue_idx = self.model.get_index_of_cue(cue)
        cur_row = self.grid_table.currentRow()
        if not (0 <= cur_row < len(self.model.layers)) or self.get_media_span_at(cur_row, cue_idx) is None:
            for r in range(len(self.model.layers)):
                if self.get_media_span_at(r, cue_idx) is not None:
                    cur_row = r
                    break
        span = self.get_media_span_at(cur_row, cue_idx)
        if span is None:
            self.model.log("Sélectionnez un média Vidéo ou Image dans le Dashboard pour changer son Layer.")
            return
        s_idx, e_idx, _ = span
        sc = self._cue_idx_to_col(s_idx)
        ec = self._cue_idx_to_col(e_idx)
        new_row = max(0, min(len(self.model.layers) - 1, cur_row + row_delta))
        if new_row != cur_row and sc >= 1 and ec >= 1:
            self._on_span_moved(cur_row, sc, ec, new_row, sc)

    def _on_cell_dropped(self, src_row: int, src_col: int, dst_row: int, dst_col: int):
        """Gère le glisser-déposer (Drag & Drop) à la volée d'une cellule dans le Dashboard :
        - Changement de Layer vidéo (verticalement : d'un Layer à un autre)
        - Déplacement de média entre deux Colonnes et/ou deux Layers."""
        if self.is_row_locked(src_row) or self.is_row_locked(dst_row):
            locked_lbl = self.get_row_track_label(src_row if self.is_row_locked(src_row) else dst_row)
            self.model.log(f"🔒 Piste '{locked_lbl}' verrouillée : modification bloquée.")
            return
        src_cue_idx = self._col_to_cue_idx(src_col)
        dst_cue_idx = self._col_to_cue_idx(dst_col)
        if not (0 <= src_cue_idx < len(self.model.cues)) or not (0 <= dst_cue_idx < len(self.model.cues)):
            return

        src_cue = self.model.cues[src_cue_idx]
        dst_cue = self.model.cues[dst_cue_idx]
        num_layers = len(self.model.layers)

        # Cas 1 : Déplacement vertical entre deux Layers au sein de la MÊME Colonne
        if src_cue_idx == dst_cue_idx and 0 <= src_row < num_layers and 0 <= dst_row < num_layers:
            src_layer = self.model.layers[src_row]
            dst_layer = self.model.layers[dst_row]
            if src_cue.get_cell_for_layer(src_layer.name):
                self._move_cue_to_layer(src_cue, dst_layer.name, src_layer_name=src_layer.name)
            elif src_cue.is_layer_continued(src_layer.name):
                self.model.push_undo_state(f"Déplacement continuité (->) vers {dst_layer.name}")
                src_cue.set_layer_continued(src_layer.name, False)
                src_cue.set_layer_continued(dst_layer.name, True)
                self.model.notify_cue_updated(src_cue)
                self.model.log(f"Dashboard : Continuité ('->') déplacée de {src_layer.name} vers {dst_layer.name}")
            self.grid_table.setCurrentCell(dst_row, dst_col)
            self.grid_table.viewport().update()
            return

        # Cas 2 : Déplacement d'une cellule Layer vers une AUTRE Colonne (et éventuellement un autre Layer)
        if dst_cue_idx != src_cue_idx and 0 <= src_row < num_layers and 0 <= dst_row < num_layers:
            src_layer = self.model.layers[src_row]
            dst_layer = self.model.layers[dst_row]
            cell = src_cue.get_cell_for_layer(src_layer.name)
            if cell and cell.get("file_path"):
                self.model.push_undo_state(f"Déplacement média '{cell.get('name', '')}'")
                src_cue.remove_cell_for_layer(src_layer.name)
                dst_cue.set_cell_for_layer(
                    dst_layer.name,
                    file_path=str(cell.get("file_path", "")),
                    media_type=str(cell.get("media_type", "Vidéo")),
                    name=str(cell.get("name", "")),
                    opacity=int(cell.get("opacity", 100)),
                    loop=bool(cell.get("loop", True)),
                    hold_last_frame=bool(cell.get("hold_last_frame", True)),
                    blend_mode=str(cell.get("blend_mode", dst_layer.blend_mode)),
                )
                self.model.notify_cue_updated(src_cue)
                self.model.notify_cue_updated(dst_cue)
                self.model.select_cue(dst_cue_idx)
                self.grid_table.setCurrentCell(dst_row, dst_col)
                self.grid_table.viewport().update()
                self.model.log(
                    f"Dashboard : Média '{cell.get('name')}' déplacé vers Col {dst_cue.num} sur {dst_layer.name}"
                )
                return

        # Cas 3 : Réordonnancement de Colonne complète (ex: ligne Audio Master ou OSC/Art-Net)
        if dst_cue_idx != src_cue_idx:
            self.model.move_cue(src_cue_idx, dst_cue_idx)
        else:
            self.model.select_cue(dst_cue_idx)

        self.grid_table.setCurrentCell(dst_row, dst_col)
        self.grid_table.viewport().update()

    def _assign_media_file_to_cell(self, dst_row: int, dst_col: int, fpath: str):
        """Assigne un fichier média (depuis le Media Bin ou l'Explorateur) à une cellule précise (Layer + Colonne)
        sans écraser les médias des autres Layers de cette même Colonne."""
        if self.is_row_locked(dst_row):
            self.model.log(f"🔒 Piste '{self.get_row_track_label(dst_row)}' verrouillée : impossible d'y déposer un média.")
            return
        cue_idx = self._col_to_cue_idx(dst_col)
        if not (0 <= cue_idx < len(self.model.cues)) or not fpath:
            return
        cue = self.model.cues[cue_idx]
        fpath = os.path.normpath(fpath)
        self.model.push_undo_state(f"Placement '{os.path.basename(fpath)}'")
        self.model.add_to_media_bin(fpath)
        mtype = Cue.detect_media_type(fpath)
        num_layers = len(self.model.layers)

        if 0 <= dst_row < num_layers and mtype in ("Vidéo", "Image"):
            target_layer = self.model.layers[dst_row]
            if self.model.surfaces and not any(s.name == target_layer.surface_name for s in self.model.surfaces):
                target_layer.surface_name = self.model.surfaces[0].name
            cue.set_cell_for_layer(
                target_layer.name,
                file_path=fpath,
                media_type=mtype,
                opacity=100,
                loop=(mtype == "Vidéo"),
                hold_last_frame=True,
                blend_mode=target_layer.blend_mode or "Normal",
            )
            if mtype == "Image" and cue.cue_type == "Image":
                cue.duration = 0.0
            self.engine.preload_cue(cue)
            self.model.select_cue(cue_idx)
            self.model.notify_cue_updated(cue)
            self.grid_table.setCurrentCell(dst_row, dst_col)
            self.model.log(f"Dashboard : '{os.path.basename(fpath)}' [{mtype}] placé sur {target_layer.name} (Col {cue.num})")
            return

        if mtype == "Audio" or dst_row == num_layers:
            if self.is_row_locked(num_layers):
                self.model.log("🔒 Piste 'Audio Master' verrouillée : impossible d'y déposer un fichier audio.")
                return
            cue.cue_type = "Audio"
            cue.file_path = fpath
            cue.trim_start = 0.0
            cue.trim_end = 0.0
            self.engine.preload_cue(cue)
            self.model.select_cue(cue_idx)
            self.model.notify_cue_updated(cue)
            self.grid_table.setCurrentCell(num_layers, dst_col)
            self.model.log(f"Dashboard : Audio '{os.path.basename(fpath)}' placé sur Audio Master (Col {cue.num})")
            return

        # Si un fichier Vidéo/Image a été déposé hors d'une ligne Layer, le placer sur un Layer valide & visible par défaut
        if mtype in ("Vidéo", "Image") and self.model.layers:
            default_lyr = self.model.get_default_visual_layer()
            if default_lyr is None:
                return
            lyr_idx = self.model.get_layer_index(default_lyr.name)
            if lyr_idx >= 0 and self.is_row_locked(lyr_idx):
                self.model.log(f"🔒 Piste '{default_lyr.name}' verrouillée.")
                return
            cue.set_cell_for_layer(
                default_lyr.name,
                file_path=fpath,
                media_type=mtype,
                opacity=100,
                loop=(mtype == "Vidéo"),
                hold_last_frame=True,
                blend_mode=default_lyr.blend_mode or "Normal",
            )
            if mtype == "Image" and cue.cue_type == "Image":
                cue.duration = 0.0
            self.engine.preload_cue(cue)
            self.model.select_cue(cue_idx)
            self.model.notify_cue_updated(cue)
            self.model.log(f"Dashboard : '{os.path.basename(fpath)}' placé sur {default_lyr.name} (Col {cue.num})")

    def _assign_media_to_current_cell(self, fpath: str):
        """Appelé par double-clic ou bouton '➔ Placer sur la cellule sélectionnée' dans le Media Bin."""
        cur_row = self.grid_table.currentRow()
        cur_col = self.grid_table.currentColumn()
        if cur_col < 1:
            mapped_col = self._cue_idx_to_col(self.model.selected_index)
            if mapped_col < 1 and self._visible_cue_indices:
                mapped_col = 1
            cur_col = mapped_col
        if cur_col < 1:
            return
        if cur_row < 0:
            cur_row = max(0, len(self.model.layers) - 1)
        self._assign_media_file_to_cell(cur_row, cur_col, fpath)

    def _on_external_files_dropped(self, dst_row: int, dst_col: int, files: list):
        """Permet de déposer un fichier média depuis le Media Bin ou l'Explorateur Windows directement sur un Layer et une Colonne."""
        if not files:
            return
        for idx, fpath in enumerate(files):
            target_row = min(len(self.model.layers) - 1, dst_row + idx) if 0 <= dst_row < len(self.model.layers) else dst_row
            self._assign_media_file_to_cell(target_row, dst_col, fpath)

    def _prompt_browse_media_for_cell(self, dst_row: int, dst_col: int):
        if self.is_row_locked(dst_row):
            self.model.log(f"🔒 Piste '{self.get_row_track_label(dst_row)}' verrouillée.")
            return
        file_filter = (
            "Tous les Médias Spectacle (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv *.jpg *.jpeg *.png *.bmp *.webp *.gif *.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Fichiers Vidéo (*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv);;"
            "Fichiers Image (*.jpg *.jpeg *.png *.bmp *.webp *.gif);;"
            "Fichiers Audio (*.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Tous les fichiers (*.*)"
        )
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "Choisir un fichier Média pour cette cellule",
            self.model.base_dir,
            file_filter,
        )
        if fpath:
            self._assign_media_file_to_cell(dst_row, dst_col, fpath)

    def _toggle_row_lock(self, row: int):
        """Verrouille ou déverrouille la piste à la ligne `row`."""
        num_layers = len(self.model.layers)
        if 0 <= row < num_layers:
            lyr = self.model.layers[row]
            lyr.locked = not lyr.locked
            self.model.layers_changed.emit()
        elif row == num_layers and hasattr(self, "w_audio_header"):
            self.w_audio_header.btn_lock.click()
        elif row == num_layers + 1 and hasattr(self, "w_net_header"):
            self.w_net_header.btn_lock.click()

    def _clear_cell_on_layer(self, cue: Cue, layer_name: str):
        self.model.push_undo_state(f"Vider média sur {layer_name} (Col {cue.num})")
        cue.remove_cell_for_layer(layer_name)
        self.model.notify_cue_updated(cue)

    def _set_cell_continuity(self, cue: Cue, layer_name: str, enabled: bool):
        self.model.push_undo_state(f"Continuité (->) sur {layer_name} (Col {cue.num})")
        cue.set_layer_continued(layer_name, enabled)
        self.model.notify_cue_updated(cue)

    def _on_context_menu(self, pos):
        idx = self.grid_table.indexAt(pos)
        if not idx.isValid() or idx.column() <= 0:
            return
        row = idx.row()
        col = idx.column()
        cue_idx = self._col_to_cue_idx(col)
        if not (0 <= cue_idx < len(self.model.cues)):
            return

        self.model.select_cue(cue_idx)
        cue = self.model.cues[cue_idx]
        menu = QMenu(self)

        act_trig = menu.addAction(f"▶ Lancer la Colonne {cue.num} : {cue.name} (GO)")
        act_trig.triggered.connect(lambda: self.engine.trigger_dashboard_column(cue_idx))
        if getattr(self, "_show_lock_active", False):
            menu.addSeparator()
            act_lock_info = menu.addAction("🔒 Show Lock actif (Ctrl+L pour déverrouiller)")
            act_lock_info.setEnabled(False)
            menu.exec(self.grid_table.viewport().mapToGlobal(pos))
            return
        menu.addSeparator()

        u_lbl = self.model.undo_Action_label()
        act_undo = menu.addAction(f"↩ Annuler : {u_lbl} (Ctrl+Z)" if u_lbl else "↩ Annuler (Ctrl+Z)")
        act_undo.setEnabled(self.model.can_undo())
        act_undo.triggered.connect(self.model.undo)

        r_lbl = self.model.redo_action_label()
        act_redo = menu.addAction(f"↪ Rétablir : {r_lbl} (Ctrl+Y)" if r_lbl else "↪ Rétablir (Ctrl+Y)")
        act_redo.setEnabled(self.model.can_redo())
        act_redo.triggered.connect(self.model.redo)
        menu.addSeparator()

        track_lbl = self.get_row_track_label(row)
        row_locked = self.is_row_locked(row)
        lock_action_txt = f"🔓 Déverrouiller la piste '{track_lbl}'" if row_locked else f"🔒 Verrouiller la piste '{track_lbl}'"
        act_lock = menu.addAction(lock_action_txt)
        act_lock.triggered.connect(lambda checked=False, r=row: self._toggle_row_lock(r))

        if row_locked:
            menu.exec(self.grid_table.viewport().mapToGlobal(pos))
            return

        menu.addSeparator()

        if 0 <= row < len(self.model.layers):
            layer = self.model.layers[row]
            cell_on_this_layer = cue.get_cell_for_layer(layer.name)

            # 1. Assigner un média depuis le Media Bin ou depuis le disque sur CE Layer (sans écraser les autres Layers !)
            if self.model.media_bin:
                sub_bin = menu.addMenu(f"🗂 Placer un média du Media Bin sur {layer.name} ➔")
                for entry in self.model.media_bin:
                    mtype = str(entry.get("media_type", "Vidéo"))
                    if mtype not in ("Vidéo", "Image"):
                        continue
                    fp = str(entry.get("file_path", ""))
                    nm = str(entry.get("name") or os.path.basename(fp))
                    ic = "🎬" if mtype == "Vidéo" else "🖼"
                    act_b = sub_bin.addAction(f"{ic} {nm}")
                    act_b.triggered.connect(lambda checked=False, r=row, c=col, p=fp: self._assign_media_file_to_cell(r, c, p))

            act_browse = menu.addAction(f"📂 Importer un fichier Vidéo / Image sur {layer.name}...")
            act_browse.triggered.connect(lambda checked=False, r=row, c=col: self._prompt_browse_media_for_cell(r, c))

            if cell_on_this_layer and cell_on_this_layer.get("file_path"):
                sub_layers = menu.addMenu("🎬 Déplacer ce média vers un autre Layer ➔")
                for lyr in self.model.layers:
                    act_l = sub_layers.addAction(f"{lyr.name}{' 🔒' if lyr.locked else ''}  ({lyr.surface_name})")
                    act_l.setCheckable(True)
                    act_l.setChecked(MediaEngine._layer_matches(layer.name, lyr.name))
                    act_l.setEnabled(not lyr.locked)
                    act_l.triggered.connect(
                        lambda checked=False, c=cue, dst_ln=lyr.name, src_ln=layer.name: self._move_cue_to_layer(c, dst_ln, src_layer_name=src_ln)
                    )

                act_clear = menu.addAction(f"🗑 Vider le média de {layer.name} sur cette Colonne")
                act_clear.triggered.connect(
                    lambda checked=False, c=cue, ln=layer.name: self._clear_cell_on_layer(c, ln)
                )

            menu.addSeparator()
            if cue_idx > 0:
                is_cont = cue.is_layer_continued(layer.name)
                act_cont = menu.addAction(f"➔ Continuer le média de la colonne précédente (->) sur {layer.name}")
                act_cont.setCheckable(True)
                act_cont.setChecked(is_cont)
                act_cont.triggered.connect(
                    lambda checked=False, c=cue, ln=layer.name, st=not is_cont: self._set_cell_continuity(c, ln, st)
                )
        elif row == len(self.model.layers):
            act_browse_aud = menu.addAction("📂 Importer un fichier Audio sur cette Colonne...")
            act_browse_aud.triggered.connect(lambda checked=False, r=row, c=col: self._prompt_browse_media_for_cell(r, c))

        menu.exec(self.grid_table.viewport().mapToGlobal(pos))


# ==============================================================================
# FILTRE CLAVIER GLOBAL POUR SÉCURISER LA BARRE ESPACE (GO) ET ÉCHAP (PANIC)
# ==============================================================================
class StageKeyEventFilter(QObject):
    """Intercepte les raccourcis clavier de régie au niveau de l'application :
    - Ctrl + Z : Annuler (Undo)
    - Ctrl + Y / Ctrl + Shift + Z : Rétablir (Redo)
    - Barre Espace : GO (désactivé automatiquement si un QLineEdit a le focus clavier)
    - Touche P : PAUSE / REPRENDRE
    - Flèches Haut / Bas : monter / descendre de Cue en Cue SANS les activer
    - Touche Entrée : lance immédiatement la Cue sélectionnée (ou valide la saisie d'un QLineEdit)
    - Touche Retour Arrière (Backspace) : GO BACK (revient et lance la Cue précédente)
    - Touche Échap : PANIC (1 appui = Fade Out, 2 appuis = Hard Cut)."""

    sig_space_go = pyqtSignal()
    sig_goback = pyqtSignal()
    sig_pause_toggle = pyqtSignal()
    sig_escape_panic = pyqtSignal()
    sig_arrow_up = pyqtSignal()
    sig_arrow_down = pyqtSignal()
    sig_enter_trigger = pyqtSignal()
    sig_focus_lock_changed = pyqtSignal(bool)
    sig_undo = pyqtSignal()
    sig_redo = pyqtSignal()
    sig_goto_cue_dialog = pyqtSignal()
    sig_toggle_keypad = pyqtSignal()
    sig_open_macro_editor = pyqtSignal()
    sig_quick_goto_digit = pyqtSignal(str)
    sig_quick_goto_backspace = pyqtSignal()
    sig_quick_goto_commit = pyqtSignal()
    sig_quick_goto_cancel = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._main_window = parent
        self.cart_shortcut_handler = None
        self.escape_fullscreen_guard = None
        self.show_lock_active: bool = False
        self.quick_goto_buffer_active: bool = False

    def _is_utility_window_active(self) -> bool:
        """Retourne True si une fenêtre utilitaire secondaire non modale (ex. Éditeur de Macros, Manuel F1)
        est active, afin d'éviter qu'Échap/Entrée/Espace ne déclenchent PANIC ou GO en régie."""
        active_win = QApplication.activeWindow()
        if active_win is None or self._main_window is None:
            return False
        if active_win is self._main_window:
            return False
        if active_win is getattr(self._main_window, "_keypad_dialog", None):
            return False
        if active_win is getattr(self._main_window, "_cart_floating_window", None):
            return False
        if active_win is getattr(self._main_window, "secondary_workspace_window", None):
            return False
        if isinstance(active_win, QDockWidget):
            return False
        return True

    def _get_command_line_bar(self):
        return getattr(self._main_window, "command_line_bar", None) if self._main_window is not None else None

    @staticmethod
    def _is_inline_editor(widget) -> bool:
        """Retourne True si le widget est un champ d'édition en ligne (liste, tableau, carte Layer)."""
        if not isinstance(widget, QLineEdit):
            return False
        if bool(widget.property("qstack_inline_editor")):
            return True
        p = widget.parentWidget()
        if p is not None:
            if isinstance(p, QAbstractItemView):
                return True
            gp = p.parentWidget()
            if isinstance(gp, QAbstractItemView):
                return True
        return False

    @staticmethod
    def _is_standalone_lineedit(widget) -> bool:
        if isinstance(widget, QKeySequenceEdit):
            return True
        if isinstance(widget, QPlainTextEdit) and not widget.isReadOnly():
            return True
        if not isinstance(widget, QLineEdit):
            return False
        parent = widget.parentWidget()
        if isinstance(parent, (QSpinBox, QDoubleSpinBox, QKeySequenceEdit)):
            return False
        return True

    @staticmethod
    def _is_input_control(widget) -> bool:
        if isinstance(widget, QPlainTextEdit) and not widget.isReadOnly():
            return True
        if isinstance(widget, (QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit)):
            return True
        if widget is not None and isinstance(widget.parentWidget(), (QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit)):
            return True
        return False

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress:
            fw = QApplication.focusWidget()
            is_inside_fw = (obj is fw) or (isinstance(fw, QPlainTextEdit) and obj is fw.viewport())
            if self._is_standalone_lineedit(fw) and not is_inside_fw:
                if isinstance(obj, QWidget) and not self._is_standalone_lineedit(obj):
                    fw.clearFocus()
                    self.sig_focus_lock_changed.emit(False)

        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            fw = QApplication.focusWidget()
            is_cmd_line = bool(isinstance(fw, QLineEdit) and fw.property("qstack_command_line"))
            if is_cmd_line and not fw.text().strip():
                is_text_input = False
            else:
                is_text_input = self._is_standalone_lineedit(fw)
            self.sig_focus_lock_changed.emit(is_text_input)

        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            mods = event.modifiers()
            fw = QApplication.focusWidget()

            # Raccourcis globaux Annuler (Ctrl+Z) et Rétablir (Ctrl+Y / Ctrl+Shift+Z)
            # Fonctionnent partout, y compris lorsque MappingEditorDialog a le focus
            if (mods & Qt.KeyboardModifier.ControlModifier) and not (mods & Qt.KeyboardModifier.AltModifier):
                if key == Qt.Key.Key_Z and not event.isAutoRepeat():
                    if self.show_lock_active:
                        return True
                    if self._is_standalone_lineedit(fw):
                        if isinstance(fw, QLineEdit) and fw.isUndoAvailable():
                            return False
                        if isinstance(fw, QPlainTextEdit) and fw.document() is not None and fw.document().isUndoAvailable():
                            return False
                    if mods & Qt.KeyboardModifier.ShiftModifier:
                        self.sig_redo.emit()
                    else:
                        self.sig_undo.emit()
                    return True
                if key == Qt.Key.Key_Y and not event.isAutoRepeat():
                    if self.show_lock_active:
                        return True
                    if self._is_standalone_lineedit(fw):
                        if isinstance(fw, QLineEdit) and fw.isRedoAvailable():
                            return False
                        if isinstance(fw, QPlainTextEdit) and fw.document() is not None and fw.document().isRedoAvailable():
                            return False
                    self.sig_redo.emit()
                    return True
                if key == Qt.Key.Key_G and not event.isAutoRepeat():
                    if QApplication.activeModalWidget() is None:
                        self.sig_goto_cue_dialog.emit()
                        return True
                if key == Qt.Key.Key_K and not event.isAutoRepeat():
                    if QApplication.activeModalWidget() is None:
                        self.sig_toggle_keypad.emit()
                        return True
                if key == Qt.Key.Key_M and not event.isAutoRepeat():
                    if QApplication.activeModalWidget() is None:
                        self.sig_open_macro_editor.emit()
                        return True

            # Garde-fou contextuel Échap : si une sortie vidéo est en plein écran sur le même écran
            # que MainWindow (ou en mono-écran), quitter immédiatement le plein écran avant toute autre action.
            # Sur un écran externe dédié (distinct de MainWindow), le verrouillage plein écran est conservé.
            if key == Qt.Key.Key_Escape and not event.isAutoRepeat():
                guard = getattr(self, "escape_fullscreen_guard", None)
                if callable(guard):
                    try:
                        if guard():
                            return True
                    except Exception:
                        pass

            # Pendant un renommage en ligne (QListWidget, QTableWidget, LayerRowCard, DashboardLayerHeaderWidget) :
            # laisser Entrée valider et Échap annuler nativement sans déclencher GO ni PANIC.
            if self._is_inline_editor(fw):
                return False

            # Lorsqu'une fenêtre modale (ex. Éditeur de Mapping, Paramètres) ou une fenêtre utilitaire
            # secondaire (ex. Éditeur de Macros, Manuel F1) a le focus :
            # laisser ses raccourcis locaux (Échap, Entrée, Flèches, Suppr, F2...) fonctionner normalement.
            if QApplication.activeModalWidget() is not None or self._is_utility_window_active():
                return False

            # Ligne de commande (CommandLineEdit) focalisée :
            # - Espace = GO reste 100 % actif si la ligne est vide !
            # - Entrée / Échap / Flèches Haut-Bas sont gérés nativement par CommandLineEdit (validation, clear, historique)
            is_cmd_line = bool(isinstance(fw, QLineEdit) and fw.property("qstack_command_line"))
            if is_cmd_line:
                if key == Qt.Key.Key_Space and not event.isAutoRepeat() and not fw.text().strip():
                    self.sig_space_go.emit()
                    return True
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape, Qt.Key.Key_Up, Qt.Key.Key_Down):
                    return False

            cmd_bar = self._get_command_line_bar()
            cmd_has_text = bool(cmd_bar is not None and cmd_bar.current_text().strip())

            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.isAutoRepeat():
                if isinstance(fw, QPlainTextEdit) and not fw.isReadOnly():
                    if mods & Qt.KeyboardModifier.ControlModifier:
                        fw.clearFocus()
                        self.sig_focus_lock_changed.emit(False)
                        return True
                    return False
                if self._is_standalone_lineedit(fw):
                    fw.clearFocus()
                    self.sig_focus_lock_changed.emit(False)
                    return True
                if not self._is_input_control(fw):
                    if cmd_has_text:
                        cmd_bar.submit()
                        return True
                    if self.quick_goto_buffer_active:
                        self.sig_quick_goto_commit.emit()
                        return True
                    self.sig_enter_trigger.emit()
                    return True

            if key == Qt.Key.Key_Up and not self._is_input_control(fw):
                if isinstance(fw, QListWidget):
                    return False
                self.sig_arrow_up.emit()
                return True

            if key == Qt.Key.Key_Down and not self._is_input_control(fw):
                if isinstance(fw, QListWidget):
                    return False
                self.sig_arrow_down.emit()
                return True

            if key == Qt.Key.Key_Backspace and not event.isAutoRepeat() and not self._is_input_control(fw):
                if self.quick_goto_buffer_active:
                    self.sig_quick_goto_backspace.emit()
                    return True
                self.sig_goback.emit()
                return True

            if key == Qt.Key.Key_Escape:
                if cmd_has_text:
                    cmd_bar.clear_line()
                    return True
                if self.quick_goto_buffer_active:
                    self.sig_quick_goto_cancel.emit()
                    return True
                if isinstance(fw, QLineEdit):
                    fw.clearFocus()
                    self.sig_focus_lock_changed.emit(False)
                self.sig_escape_panic.emit()
                return True

            # Saisie directe d'un numéro de Cue au clavier (0..9) hors champ texte -> Go To Cue rapide + Entrée
            if (
                not self._is_input_control(fw)
                and not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier))
                and Qt.Key.Key_0 <= key <= Qt.Key.Key_9
            ):
                digit = str(key - Qt.Key.Key_0)
                self.sig_quick_goto_digit.emit(digit)
                return True

            if key == Qt.Key.Key_Space and not event.isAutoRepeat():
                if self._is_input_control(fw):
                    return False
                self.sig_space_go.emit()
                return True

            if key == Qt.Key.Key_P and not event.isAutoRepeat():
                if self._is_input_control(fw):
                    return False
                self.sig_pause_toggle.emit()
                return True

            # Raccourcis clavier optionnels des pads du Cartouchier ("Cart")
            if (
                self.cart_shortcut_handler is not None
                and not event.isAutoRepeat()
                and not self._is_input_control(fw)
                and QApplication.activeModalWidget() is None
                and key not in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta)
            ):
                try:
                    seq_str = QKeySequence(event.keyCombination()).toString(QKeySequence.SequenceFormat.PortableText).strip()
                    if seq_str and self.cart_shortcut_handler(seq_str):
                        return True
                except Exception:
                    pass

        return super().eventFilter(obj, event)


# ==============================================================================
# MODULE DOCKABLE, DÉTACHABLE MULTI-ÉCRANS & FERMABLE EN 1 CLIC (CROIX ✕)
# ==============================================================================
class CenteredIconTabBar(QTabBar):
    """QTabBar dédié aux onglets à icônes seules (Inspecteur Contextuel) :
    centre géométriquement chaque icône horizontalement et verticalement dans son onglet,
    à l'état actif comme inactif, sans décalage lié à la zone de texte vide de Qt."""

    def __init__(self, parent=None, tab_w: int = 54, tab_h: int = 36):
        super().__init__(parent)
        self._tab_w = int(tab_w)
        self._tab_h = int(tab_h)
        self.setDrawBase(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def tabSizeHint(self, index: int) -> QSize:
        icon_sz = self.iconSize()
        w = max(self._tab_w, icon_sz.width() + 30)
        h = max(self._tab_h, icon_sz.height() + 12)
        return QSize(w, h)

    def minimumTabSizeHint(self, index: int) -> QSize:
        return self.tabSizeHint(index)

    def paintEvent(self, event):
        painter = QStylePainter(self)
        selected_idx = self.currentIndex()
        paint_order = [i for i in range(self.count()) if i != selected_idx]
        if 0 <= selected_idx < self.count():
            paint_order.append(selected_idx)

        for i in paint_order:
            opt = QStyleOptionTab()
            self.initStyleOption(opt, i)
            draw_rect = QRect(opt.rect) if not opt.rect.isEmpty() else self.tabRect(i)
            # Peindre uniquement la forme QSS de l'onglet (fond, bordure, survol, état actif)
            opt.text = ""
            opt.icon = QIcon()
            painter.drawControl(QStyle.ControlElement.CE_TabBarTabShape, opt)

            icon = self.tabIcon(i)
            if icon.isNull():
                continue
            icon_sz = self.iconSize()
            iw = max(1, icon_sz.width())
            ih = max(1, icon_sz.height())
            ix = draw_rect.x() + (draw_rect.width() - iw) // 2
            iy = draw_rect.y() + (draw_rect.height() - ih) // 2
            is_selected = (i == selected_idx)
            mode = QIcon.Mode.Active if is_selected else QIcon.Mode.Normal
            state = QIcon.State.On if is_selected else QIcon.State.Off
            icon.paint(painter, QRect(ix, iy, iw, ih), Qt.AlignmentFlag.AlignCenter, mode, state)


class FlexibleTabWidget(QTabWidget):
    """QTabWidget librement redimensionnable : n'impose jamais la hauteur maximale
    des grands onglets (Mapping / Masques) aux autres onglets de l'Inspecteur."""

    def __init__(self, parent=None, centered_icon_tabs: bool = False):
        super().__init__(parent)
        if centered_icon_tabs:
            self.setTabBar(CenteredIconTabBar(self))

    def sizeHint(self) -> QSize:
        return QSize(720, 215)

    def minimumSizeHint(self) -> QSize:
        return QSize(240, 110)

    def add_form_scroll_tab(self, widget: QWidget, label: str, min_w: int = 285, min_h: int = 146):
        """Enveloppe un onglet 2D (Général, Audio, Vidéo, Réseau — sans QOpenGLWidget) dans un QScrollArea
        sans jamais écraser verticalement les champs ni provoquer de chevauchements."""
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        widget.setMinimumWidth(min_w)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        scroll.setWidget(widget)
        self.addTab(scroll, label)


class VerticalDrawerButton(QPushButton):
    """Bandeau vertical cliquable minimaliste pour tiroir latéral replié (gauche ou droite) :
    - En mode `chevron_only=True` : fine languette de 14 px avec chevron (◂ / ▸)
    - En mode `chevron_only=False` : bandeau vertical de 26 px affichant chevron + titre pivoté à 90°."""

    def __init__(
        self,
        label: str = "",
        chevron: str = "▸",
        side: str = "left",
        chevron_only: bool = False,
        parent=None,
    ):
        super().__init__("", parent)
        self._drawer_label = label
        self._chevron = chevron
        self._side = "right" if side == "right" else "left"
        self._chevron_only = bool(chevron_only)
        self._hovered = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self._apply_dimensions()

    def set_drawer_state(
        self,
        *,
        label: Optional[str] = None,
        chevron: Optional[str] = None,
        chevron_only: Optional[bool] = None,
        tooltip: Optional[str] = None,
    ):
        if label is not None:
            self._drawer_label = str(label)
        if chevron is not None:
            self._chevron = str(chevron)
        if chevron_only is not None:
            self._chevron_only = bool(chevron_only)
        if tooltip is not None:
            self.setToolTip(tooltip)
        self._apply_dimensions()
        self.update()

    def _apply_dimensions(self):
        if self._chevron_only:
            self.setFixedWidth(15)
            self.setMinimumHeight(28)
        else:
            self.setFixedWidth(26)
            fm = QFontMetrics(QFont("Segoe UI", 8, QFont.Weight.Bold))
            txt_len = fm.horizontalAdvance(self._drawer_label) if self._drawer_label else 0
            self.setMinimumHeight(max(64, txt_len + 36))

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        if self._hovered:
            bg = QColor("#2A4365")
            border = QColor("#90CDF4")
            fg = QColor("#FFFFFF")
            chev_fg = QColor("#EBF8FF")
        elif self._chevron_only:
            bg = QColor("#23262F")
            border = QColor(255, 255, 255, 22)
            fg = QColor("#94A3B8")
            chev_fg = QColor("#94A3B8")
        else:
            bg = QColor("#23262F")
            border = QColor(144, 205, 244, 90)
            fg = QColor("#E2E8F0")
            chev_fg = QColor("#90CDF4")

        p.setPen(QPen(border, 1.0))
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(r, 7.0, 7.0)

        if self._chevron_only or not self._drawer_label:
            p.setPen(chev_fg)
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._chevron)
            p.end()
            return

        # Chevron en haut + libellé vertical centré en dessous
        chev_rect = QRectF(r.left(), r.top() + 5.0, r.width(), 16.0)
        p.setPen(chev_fg)
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(chev_rect, Qt.AlignmentFlag.AlignCenter, self._chevron)

        # Filet discret séparateur
        p.setPen(QPen(QColor(144, 205, 244, 55), 1.0))
        p.drawLine(QPointF(r.left() + 5.0, r.top() + 23.0), QPointF(r.right() - 5.0, r.top() + 23.0))

        # Texte vertical net (pivoté -90° à gauche, +90° à droite)
        text_zone = QRectF(r.left(), r.top() + 27.0, r.width(), max(12.0, r.height() - 32.0))
        p.save()
        p.translate(text_zone.center())
        p.rotate(-90.0 if self._side == "left" else 90.0)
        font = QFont("Segoe UI", 8, QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(fg)
        fm = QFontMetrics(font)
        avail = max(16, int(text_zone.height()) - 4)
        elided = fm.elidedText(self._drawer_label, Qt.TextElideMode.ElideRight, avail)
        p.drawText(
            QRectF(-text_zone.height() * 0.5, -text_zone.width() * 0.5, text_zone.height(), text_zone.width()),
            Qt.AlignmentFlag.AlignCenter,
            elided,
        )
        p.restore()
        p.end()


class StageDockPanel(QDockWidget):
    """Panneau modulable de régie muni de 4 boutons explicites :
    - Bouton Chevron (▸ / ◂ / ▾) : replier / déplier en tiroir minimaliste sans fermer ni détacher
    - Bouton Écran (🖥2 / 🖥1) : transférer et ancrer librement entre l'Écran 1 et l'espace dockable de l'Écran 2
    - Bouton Détacher (↗) / Raccrocher (↙) : fenêtre flottante ou ré-ancrage immédiat
    - Bouton Fermer (×) : masquer le module."""

    sig_closed_by_user = pyqtSignal(str)
    sig_send_to_screen2 = pyqtSignal(object)
    sig_redock_requested = pyqtSignal(object)
    sig_collapse_requested = pyqtSignal(object)
    sig_floating_drag_finished = pyqtSignal(object, object)  # (dock, QPoint global)
    sig_titlebar_context_menu = pyqtSignal(object, object)   # (dock, QPoint global)

    def __init__(self, panel_key: str, title: str, content_widget: QWidget, parent=None):
        super().__init__(title, parent)
        self.panel_key = panel_key
        self._content_widget = content_widget
        self._host_target: str = "main"
        self._is_inline_collapsed: bool = False
        self._saved_inline_height: int = 0
        self._saved_min_h: int = 110
        self._saved_max_h: int = 16777215
        self.setObjectName(f"Dock_{panel_key}")
        self.setMinimumSize(200, 110)
        content_widget.setMinimumSize(
            max(180, content_widget.minimumWidth()),
            max(85, content_widget.minimumHeight()),
        )
        content_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )

        # Barre de titre personnalisée macOS Dark Pastel (arrondie, subtile)
        title_bar = QFrame(self)
        self._title_bar = title_bar
        title_bar.setFixedHeight(30)
        title_bar.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: none;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }
        """)
        title_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        title_bar.customContextMenuRequested.connect(
            lambda pos: self.sig_titlebar_context_menu.emit(self, title_bar.mapToGlobal(pos))
        )
        title_bar.installEventFilter(self)
        self.installEventFilter(self)
        tb_layout = QHBoxLayout(title_bar)
        tb_layout.setContentsMargins(10, 4, 6, 3)
        tb_layout.setSpacing(4)

        self.lbl_title = QLabel(f"⠿  {title}", title_bar)
        self.lbl_title.setStyleSheet("color: #F1F5F9; font-weight: 600; font-size: 11px; border: none; background: transparent;")
        self.lbl_title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        tb_layout.addWidget(self.lbl_title, 1)

        # Bouton Chevron : Replier / Déplier en tiroir (sans fermer ni détacher le dock)
        self.btn_collapse = QPushButton("▸", title_bar)
        self.btn_collapse.setFixedSize(22, 22)
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_collapse.setToolTip("Replier ce panneau en tiroir minimaliste")
        self.btn_collapse.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #90CDF4;
                border: 1px solid rgba(144, 205, 244, 0.28);
                border-radius: 6px;
                font-size: 11px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #2A4365;
                color: #FFFFFF;
                border-color: #90CDF4;
            }
        """)
        self.btn_collapse.clicked.connect(lambda: self.sig_collapse_requested.emit(self))
        tb_layout.addWidget(self.btn_collapse)

        # Bouton 0 : Envoyer / Ancrer dans l'Écran 2 (ou réintégrer sur Écran 1)
        self.btn_screen_transfer = QPushButton("🖥2", title_bar)
        self.btn_screen_transfer.setFixedSize(28, 22)
        self.btn_screen_transfer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_screen_transfer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_screen_transfer.clicked.connect(lambda: self.sig_send_to_screen2.emit(self))
        tb_layout.addWidget(self.btn_screen_transfer)

        # Bouton 1 : Détacher (Pop-out ↗) / Raccrocher (Dock ↙)
        self.btn_float = QPushButton("", title_bar)
        self.btn_float.setFixedSize(24, 22)
        self.btn_float.setIconSize(QSize(15, 15))
        self.btn_float.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_float.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_float.clicked.connect(self._on_float_or_redock_clicked)
        tb_layout.addWidget(self.btn_float)

        # Bouton 2 : Fermer / Masquer (croix × nette sur fond rouge ardoise pastel subtil au survol)
        self.btn_close = QPushButton("", title_bar)
        self.btn_close.setIcon(get_line_icon("close", "#CBD5E1", 14, stroke=1.8))
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setFixedSize(24, 22)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_close.setToolTip("Fermer / Masquer le module")
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #542B31;
                border-color: rgba(254, 178, 178, 0.55);
            }
            QPushButton:pressed {
                background-color: #632B30;
                border-color: #FEB2B2;
            }
        """)
        self.btn_close.clicked.connect(self._close_by_user)
        tb_layout.addWidget(self.btn_close)

        # Conteneur interne incluant une poignée de redimensionnement (QSizeGrip) visible en mode flottant
        wrapper = QWidget(self)
        w_vbox = QVBoxLayout(wrapper)
        w_vbox.setContentsMargins(0, 0, 0, 0)
        w_vbox.setSpacing(0)
        w_vbox.addWidget(content_widget, 1)

        self._grip_bar = QFrame(wrapper)
        self._grip_bar.setFixedHeight(14)
        self._grip_bar.setStyleSheet("background-color: #181a1e; border-top: 1px solid #2b3038;")
        grip_hbox = QHBoxLayout(self._grip_bar)
        grip_hbox.setContentsMargins(6, 0, 2, 0)
        grip_hbox.setSpacing(4)
        lbl_grip_hint = QLabel("Déposez sur la fenêtre Écran 1 ou Écran 2 pour ancrer • 🖥2/🖥1 pour transférer • Tirez ◢ pour redimensionner", self._grip_bar)
        lbl_grip_hint.setStyleSheet("color: #9ca3af; font-size: 9px;")
        grip_hbox.addWidget(lbl_grip_hint)
        grip_hbox.addStretch()
        self._size_grip = QSizeGrip(self._grip_bar)
        self._size_grip.setFixedSize(14, 14)
        grip_hbox.addWidget(self._size_grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        self._grip_bar.hide()
        w_vbox.addWidget(self._grip_bar)

        self.setTitleBarWidget(title_bar)
        self.setWidget(wrapper)

        self.topLevelChanged.connect(self._update_floating_ui)
        self.set_host_target("main")
        self._update_floating_ui(self.isFloating())

    def set_host_target(self, host: str):
        """Met à jour l'indicateur de transfert d'écran ('main' = Écran 1, 'secondary' = Écran 2)."""
        self._host_target = "secondary" if host == "secondary" else "main"
        if self._host_target == "secondary":
            self.btn_screen_transfer.setText("🖥1")
            self.btn_screen_transfer.setToolTip("Réintégrer et ancrer ce panneau dans la fenêtre principale (Écran 1)")
            self.btn_screen_transfer.setStyleSheet("""
                QPushButton {
                    background-color: #1F3A2F;
                    color: #A7F3D0;
                    border: 1px solid rgba(104, 211, 145, 0.45);
                    border-radius: 6px;
                    font-size: 9px;
                    font-weight: 700;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #284B3C;
                    color: #FFFFFF;
                    border-color: #68D391;
                }
            """)
        else:
            self.btn_screen_transfer.setText("🖥2")
            self.btn_screen_transfer.setToolTip("Envoyer et ancrer ce panneau dans l'espace de travail de l'Écran 2")
            self.btn_screen_transfer.setStyleSheet("""
                QPushButton {
                    background-color: #2B2F3A;
                    color: #90CDF4;
                    border: 1px solid rgba(144, 205, 244, 0.28);
                    border-radius: 6px;
                    font-size: 9px;
                    font-weight: 700;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #2A4365;
                    color: #EBF8FF;
                    border-color: #90CDF4;
                }
            """)

    def set_collapse_chevron(self, symbol: str, tooltip: str = ""):
        if hasattr(self, "btn_collapse") and self.btn_collapse is not None:
            self.btn_collapse.setText(symbol)
            if tooltip:
                self.btn_collapse.setToolTip(tooltip)

    def set_inline_collapsed(self, collapsed: bool):
        """Replie ou déplie le panneau sur place (bandeau compact de 30 px cliquable)
        pour les docks flottants, en bas ou sur Écran 2."""
        collapsed = bool(collapsed)
        if collapsed == self._is_inline_collapsed:
            return
        self._is_inline_collapsed = collapsed
        if collapsed:
            if self.height() > 50:
                self._saved_inline_height = self.height()
            self._saved_min_h = max(110, self.minimumHeight())
            self._saved_max_h = self.maximumHeight()
            self._content_widget.hide()
            self._grip_bar.hide()
            self.setMinimumHeight(32)
            self.setMaximumHeight(34)
            self.set_collapse_chevron("▸", "Déplier ce panneau")
        else:
            self.setMaximumHeight(self._saved_max_h if self._saved_max_h > 50 else 16777215)
            self.setMinimumHeight(max(110, self._saved_min_h))
            self._content_widget.show()
            if self.isFloating():
                self._grip_bar.show()
                if self._saved_inline_height > 60:
                    self.resize(self.width(), self._saved_inline_height)
            self.set_collapse_chevron("▾", "Replier ce panneau")

    def eventFilter(self, obj, event):
        ev_t = event.type()
        if (
            obj is self._title_bar
            and self._is_inline_collapsed
            and ev_t == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.sig_collapse_requested.emit(self)
            return True
        if self.isFloating() and ev_t in (
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.NonClientAreaMouseButtonRelease,
        ):
            pos = QCursor.pos()
            QTimer.singleShot(0, self, lambda p=pos: self.sig_floating_drag_finished.emit(self, p))
        return super().eventFilter(obj, event)

    def _update_floating_ui(self, is_floating: bool):
        """Met à jour le bouton Détacher (↗) / Raccrocher (↙) et la poignée de redimensionnement selon l'état flottant."""
        if is_floating:
            self.btn_float.setText("")
            self.btn_float.setIcon(get_line_icon("dock", "#A7F3D0", 15, stroke=1.8))
            self.btn_float.setFixedSize(24, 22)
            self.btn_float.setToolTip("Raccrocher le module")
            self.btn_float.setStyleSheet("""
                QPushButton {
                    background-color: #1F3A2F;
                    border: 1px solid rgba(104, 211, 145, 0.50);
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #284B3C;
                    border-color: #68D391;
                }
            """)
            self._grip_bar.show()
        else:
            self.btn_float.setText("")
            self.btn_float.setIcon(get_line_icon("detach", "#CBD5E1", 15, stroke=1.8))
            self.btn_float.setFixedSize(24, 22)
            self.btn_float.setToolTip("Détacher dans une fenêtre flottante")
            self.btn_float.setStyleSheet("""
                QPushButton {
                    background-color: #2B2F3A;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #2A4365;
                    border-color: #90CDF4;
                }
            """)
            self._grip_bar.hide()

    def _on_float_or_redock_clicked(self):
        if self.isFloating():
            # Demander à la fenêtre principale un ré-ancrage propre et immédiat
            self.sig_redock_requested.emit(self)
        else:
            self.setFloating(True)
            default_w = 680 if self.panel_key == "inspector" else 420
            default_h = 240 if self.panel_key == "inspector" else 280
            self.resize(default_w, default_h)
            self.show()
            self.raise_()

    def _close_by_user(self):
        self.hide()
        self.sig_closed_by_user.emit(self.panel_key)


class SecondaryWorkspaceWindow(QMainWindow):
    """Véritable fenêtre secondaire ancrable (dockable) sur l'Écran 2 :
    comportement strictement identique à la fenêtre principale de l'Écran 1
    (zones gauche, droite, haut, bas, onglets empilables, redimensionnement par séparateurs)."""

    def __init__(self, main_window: "WinStageMainWindow"):
        super().__init__(None)
        self.main_window = main_window
        self.setObjectName("SecondaryWorkspaceWindow")
        self.setWindowTitle(f"{QSTACK_APP_NAME} v{QSTACK_VERSION} — Espace de travail Écran 2")
        if hasattr(main_window, "app_icon") and main_window.app_icon is not None:
            self.setWindowIcon(main_window.app_icon)
        self.setMinimumSize(720, 480)
        self.setDockNestingEnabled(True)
        self.setDockOptions(
            QMainWindow.DockOption.AllowNestedDocks
            | QMainWindow.DockOption.AllowTabbedDocks
            | QMainWindow.DockOption.AnimatedDocks
        )
        self.setStyleSheet("""
            QMainWindow#SecondaryWorkspaceWindow {
                background-color: #1B1D23;
                color: #F1F5F9;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QMainWindow#SecondaryWorkspaceWindow::separator {
                background-color: #2B2F3A;
                width: 5px;
                height: 5px;
            }
            QMainWindow#SecondaryWorkspaceWindow::separator:hover {
                background-color: #90CDF4;
            }
        """)

        # Barre supérieure discrète de contrôle Écran 2
        tb = QToolBar("Barre Écran 2", self)
        tb.setObjectName("SecondaryWorkspaceToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        tb.setStyleSheet(
            "QToolBar { background-color: #23262F; border-bottom: 1px solid rgba(255,255,255,0.08); "
            "padding: 4px 10px; spacing: 8px; }"
        )
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        lbl_badge = QLabel("🖥 ÉCRAN 2 — ESPACE ANCRABLE", tb)
        lbl_badge.setStyleSheet(
            "color: #90CDF4; font-weight: 700; font-size: 11px; letter-spacing: 0.6px; "
            "background: transparent; border: none;"
        )
        tb.addWidget(lbl_badge)

        lbl_hint = QLabel("• Glissez un panneau sur le bas/haut/côté/centre d'un autre (ou clic droit sur son titre) pour diviser / empiler", tb)
        lbl_hint.setStyleSheet("color: #94A3B8; font-size: 11px; background: transparent; border: none;")
        tb.addWidget(lbl_hint)

        spacer = QWidget(tb)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        spacer.setStyleSheet("background: transparent;")
        tb.addWidget(spacer)

        self.btn_pull_preview = QPushButton("📺 Previews ▾", tb)
        self.btn_pull_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pull_preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_pull_preview.setFixedHeight(26)
        self.btn_pull_preview.setToolTip(
            "Ouvrir ou amener et ancrer directement les vues de Preview (Sortie 1, 2, 3...) dans l'Écran 2"
        )
        self.btn_pull_preview.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 7px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #33537D; color: #FFFFFF; border-color: #90CDF4; }
        """)
        self.btn_pull_preview.clicked.connect(self._open_pull_preview_menu)
        tb.addWidget(self.btn_pull_preview)

        self.btn_pull_panel = QPushButton("＋ Amener un panneau ▾", tb)
        self.btn_pull_panel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pull_panel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_pull_panel.setFixedHeight(26)
        self.btn_pull_panel.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(144, 205, 244, 0.32);
                border-radius: 7px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #2A4365; color: #FFFFFF; border-color: #90CDF4; }
        """)
        self.btn_pull_panel.clicked.connect(self._open_pull_panel_menu)
        tb.addWidget(self.btn_pull_panel)

        self.cb_target_screen = QComboBox(tb)
        self.cb_target_screen.setFixedHeight(26)
        self.cb_target_screen.setMinimumWidth(145)
        self.cb_target_screen.setToolTip("Choisir l'écran physique pour cette fenêtre secondaire")
        self.cb_target_screen.setStyleSheet(
            "QComboBox { background-color: #2B2F3A; color: #F1F5F9; border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 7px; padding: 2px 8px; font-size: 11px; }"
        )
        self._refresh_screen_combo()
        self.cb_target_screen.currentIndexChanged.connect(self._on_screen_selected)
        tb.addWidget(self.cb_target_screen)

        self.btn_return_all = QPushButton("↙ Tout réintégrer sur Écran 1", tb)
        self.btn_return_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_return_all.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_return_all.setFixedHeight(26)
        self.btn_return_all.setStyleSheet("""
            QPushButton {
                background-color: #1F3A2F;
                color: #A7F3D0;
                border: 1px solid rgba(104, 211, 145, 0.45);
                border-radius: 7px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #284B3C; color: #FFFFFF; border-color: #68D391; }
        """)
        self.btn_return_all.clicked.connect(self.main_window.redock_all_modules)
        tb.addWidget(self.btn_return_all)

        # Zone centrale de guidage (automatiquement masquée dès qu'au moins 1 dock est ancré afin que les docks occupent 100 % de l'écran)
        self._central_placeholder = QFrame(self)
        self._central_placeholder.setStyleSheet("QFrame { background-color: #181B22; border: none; }")
        pv = QVBoxLayout(self._central_placeholder)
        pv.setContentsMargins(40, 40, 40, 40)
        pv.addStretch()
        card = QFrame(self._central_placeholder)
        card.setMaximumWidth(560)
        card.setStyleSheet(
            "QFrame { background-color: #23262F; border: 1px dashed rgba(144, 205, 244, 0.38); border-radius: 14px; }"
        )
        cv = QVBoxLayout(card)
        cv.setContentsMargins(28, 24, 28, 24)
        cv.setSpacing(10)
        t1 = QLabel("Espace d'accueil ancrable — Écran 2", card)
        t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t1.setStyleSheet("color: #90CDF4; font-size: 16px; font-weight: 700; border: none; background: transparent;")
        t2 = QLabel(
            "Cliquez sur « 🖥2 » sur n'importe quel panneau de l'Écran 1 (Inspecteur, Live Layers,\n"
            "Sortie Vidéo | En cours & Cart, Console Log, Média Bin) ou utilisez « 📺 Previews ▾ »\n"
            "pour ancrer vos vues Preview (Sortie 1, 2, 3...), les empiler en onglets ou les diviser librement.",
            card,
        )
        t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t2.setWordWrap(True)
        t2.setStyleSheet("color: #CBD5E1; font-size: 12px; border: none; background: transparent;")
        cv.addWidget(t1)
        cv.addWidget(t2)
        pv.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        pv.addStretch()
        self.setCentralWidget(self._central_placeholder)

    def _refresh_screen_combo(self):
        self.cb_target_screen.blockSignals(True)
        self.cb_target_screen.clear()
        screens = QApplication.screens()
        for idx, s in enumerate(screens):
            g = s.geometry()
            self.cb_target_screen.addItem(f"Écran {idx + 1} ({g.width()}×{g.height()})", idx)
        cur_idx = int(getattr(self.main_window.model.settings, "secondary_workspace_screen_index", 1) or 1)
        if not (0 <= cur_idx < len(screens)):
            cur_idx = 1 if len(screens) > 1 else 0
        pos = self.cb_target_screen.findData(cur_idx)
        if pos >= 0:
            self.cb_target_screen.setCurrentIndex(pos)
        self.cb_target_screen.blockSignals(False)

    def _on_screen_selected(self, _idx: int):
        scr_idx = self.cb_target_screen.currentData()
        if scr_idx is None:
            return
        self.main_window.model.settings.secondary_workspace_screen_index = int(scr_idx)
        self.main_window.model.save_settings()
        self.show_maximized_on_target_screen(int(scr_idx))

    def _open_pull_preview_menu(self):
        menu = QMenu(self)
        n_out = self.main_window.model.settings.get_output_count()
        screens = QApplication.screens()
        any_on_sec = False
        for oidx in range(n_out):
            scr_idx = self.main_window.model.settings.get_screen_for_output(oidx, len(screens) if screens else None)
            on_sec = self.main_window.is_preview_on_secondary(oidx)
            is_float = oidx in getattr(self.main_window.preview_panel, "_ext_preview_windows", {})
            if on_sec:
                any_on_sec = True
                lbl = f"✓ Preview Sortie {oidx + 1} (Écran {scr_idx + 1}) — ancrée (Afficher)"
            elif is_float:
                lbl = f"➔ Amener & ancrer : Preview Sortie {oidx + 1} (Écran {scr_idx + 1})"
            else:
                lbl = f"＋ Ouvrir & ancrer : Preview Sortie {oidx + 1} (Écran {scr_idx + 1})"
            act = menu.addAction(lbl)
            act.triggered.connect(lambda _chk=False, idx=oidx: self.main_window.open_preview_on_secondary(idx))

        if n_out > 1:
            menu.addSeparator()
            act_all = menu.addAction(f"📺 Ouvrir & ancrer toutes les Previews ({n_out})")
            act_all.triggered.connect(self.main_window.open_all_previews_on_secondary)

        if any_on_sec:
            menu.addSeparator()
            act_ret = menu.addAction("↙ Ramener toutes les Previews sur Écran 1")
            act_ret.triggered.connect(self.main_window.move_all_previews_to_screen1)

        menu.exec(self.btn_pull_preview.mapToGlobal(self.btn_pull_preview.rect().bottomLeft()))

    def _open_pull_panel_menu(self):
        menu = QMenu(self)
        panels = [
            ("preview",   "🎬 Sortie Vidéo | En cours & Cart"),
            ("inspector", "🎛 Inspecteur Contextuel"),
            ("layers",    "📚 Live Layers"),
            ("console",   "📋 Console Log Régie"),
            ("media_bin", "🗂 Média Bin (Chutier)"),
        ]
        for key, label in panels:
            on_sec = self.main_window.is_panel_on_secondary(key)
            act = menu.addAction(f"✓ {label} (déjà sur Écran 2)" if on_sec else f"➔ Amener : {label}")
            act.setEnabled(not on_sec)
            act.triggered.connect(lambda _chk=False, k=key: self.main_window.move_panel_to_host(k, "secondary"))

        menu.addSeparator()
        n_out = self.main_window.model.settings.get_output_count()
        screens = QApplication.screens()
        for oidx in range(n_out):
            scr_idx = self.main_window.model.settings.get_screen_for_output(oidx, len(screens) if screens else None)
            on_sec = self.main_window.is_preview_on_secondary(oidx)
            act_p = menu.addAction(
                f"✓ 📺 Preview Sortie {oidx + 1} (Écran {scr_idx + 1}) — ancrée"
                if on_sec
                else f"➔ 📺 Preview Sortie {oidx + 1} (Écran {scr_idx + 1})"
            )
            act_p.triggered.connect(lambda _chk=False, idx=oidx: self.main_window.open_preview_on_secondary(idx))

        menu.exec(self.btn_pull_panel.mapToGlobal(self.btn_pull_panel.rect().bottomLeft()))

    def update_placeholder_state(self):
        """Masque la zone centrale dès qu'au moins un dock est ancré dans Écran 2 pour libérer 100 % de la surface."""
        hosted = [
            d for d in self.findChildren(QDockWidget)
            if d.parent() is self and not d.isHidden() and not d.isFloating()
        ]
        if hosted:
            self._central_placeholder.setMaximumSize(0, 0)
            self._central_placeholder.hide()
        else:
            self._central_placeholder.setMaximumSize(16777215, 16777215)
            self._central_placeholder.show()

    def show_maximized_on_target_screen(self, screen_index: Optional[int] = None):
        """Positionne la fenêtre secondaire sur l'écran cible (Écran 2 par défaut) et l'ouvre maximisée."""
        screens = QApplication.screens()
        if screen_index is None:
            screen_index = int(getattr(self.main_window.model.settings, "secondary_workspace_screen_index", 1) or 1)
        if not (0 <= screen_index < len(screens)):
            screen_index = 1 if len(screens) > 1 else 0
        self._refresh_screen_combo()
        if screens and 0 <= screen_index < len(screens):
            target_scr = screens[screen_index]
            ag = target_scr.availableGeometry()
            if self.isMaximized():
                self.showNormal()
            self.setGeometry(ag.x() + 20, ag.y() + 20, max(760, ag.width() - 40), max(500, ag.height() - 40))
            try:
                self.winId()
                wh = self.windowHandle()
                if wh is not None:
                    wh.setScreen(target_scr)
            except Exception:
                pass
        self.update_placeholder_state()
        self.showMaximized()
        self.raise_()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if hasattr(self.main_window, "_schedule_save_workspace_layout"):
            self.main_window._schedule_save_workspace_layout()

    def closeEvent(self, event):
        if getattr(self.main_window, "_is_closing", False):
            event.accept()
            return
        self.main_window._on_secondary_workspace_closed()
        event.accept()


# ==============================================================================
# BOÎTE DE DIALOGUE DES PARAMÈTRES GÉNÉRAUX (TIMECODE, VIDÉO, AFFICHAGE, CONDUITE)
# ==============================================================================
class SettingsDialog(QDialog):
    """Menu complet de personnalisation de l'application QStack."""

    def __init__(self, model: ProjectModel, engine: MediaEngine, network: NetworkEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.network = network
        self.cfg = model.settings
        self.setWindowTitle("⚙ Paramètres de l'Application — QStack")
        self.resize(760, 560)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("⚙ Centre de Paramétrage & Personnalisation Régie")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #60a5fa;")
        layout.addWidget(title)

        tabs = QTabWidget(self)
        tabs.addTab(self._build_tab_timecode(), "⏱ Timecode & Compteurs")
        tabs.addTab(self._build_tab_video_output(), "🖥 Sortie Vidéo & Écran")
        tabs.addTab(self._build_tab_interface(), "🎨 Affichage & Boutons")
        tabs.addTab(self._build_tab_conduite_network(), "⚡ Conduite & Réseau")
        layout.addWidget(tabs, 1)

        btn_row = QHBoxLayout()
        btn_reset = QPushButton("↺ Réinitialiser par défaut")
        btn_reset.clicked.connect(self._reset_defaults)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()

        btn_close = QPushButton("✓ Enregistrer & Fermer")
        btn_close.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                color: #ffffff;
                font-weight: bold;
                padding: 6px 18px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #1d4ed8; }
        """)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

    def _build_tab_timecode(self) -> QWidget:
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setSpacing(12)

        grp_fmt = QGroupBox("Format d'Affichage du Timecode (Afficheurs & Tableau)")
        form = QFormLayout(grp_fmt)
        form.setVerticalSpacing(10)

        self.cb_tc_format = QComboBox()
        self.cb_tc_format.addItem("Classique Centièmes (HH:MM:SS.cc — ex: 00:02:45.50)", "classic")
        self.cb_tc_format.addItem("SMPTE Timecode + Images (HH:MM:SS:FF — ex: 00:02:45:12)", "smpte")
        self.cb_tc_format.addItem("Mixte : Timecode + Images + Secondes (02:45:12 | 165.5s)", "mixed")
        self.cb_tc_format.addItem("Secondes Uniquement (SS.cc s — ex: 165.50 s)", "seconds")
        self.cb_tc_format.addItem("Images Uniquement (Frames totaux — ex: 4137 img)", "frames")
        for i in range(self.cb_tc_format.count()):
            if self.cb_tc_format.itemData(i) == self.cfg.timecode_format:
                self.cb_tc_format.setCurrentIndex(i)
                break
        self.cb_tc_format.currentIndexChanged.connect(self._apply_live)
        form.addRow("Mode de Timecode :", self.cb_tc_format)

        self.cb_tc_fps = QComboBox()
        for fps_val, label in [
            (24, "24 fps (Cinéma)"),
            (25, "25 fps (PAL / Europe Spectacle)"),
            (30, "30 fps (NTSC / Web)"),
            (50, "50 fps (Haute Cadence PAL)"),
            (60, "60 fps (Haute Cadence 60Hz)"),
        ]:
            self.cb_tc_fps.addItem(label, fps_val)
        for i in range(self.cb_tc_fps.count()):
            if self.cb_tc_fps.itemData(i) == self.cfg.timecode_fps:
                self.cb_tc_fps.setCurrentIndex(i)
                break
        self.cb_tc_fps.currentIndexChanged.connect(self._apply_live)
        form.addRow("Cadence d'images (FPS) :", self.cb_tc_fps)

        self.lbl_tc_preview = QLabel()
        self.lbl_tc_preview.setStyleSheet("color: #38bdf8; font-family: Consolas; font-size: 14px; font-weight: bold;")
        form.addRow("Aperçu temps réel (pour 165.5s) :", self.lbl_tc_preview)
        vbox.addWidget(grp_fmt)

        grp_warn = QGroupBox("Alertes Visuelles de Fin de Média (Afficheur Temps Restant)")
        form_w = QFormLayout(grp_warn)
        self.sp_warn_orange = QDoubleSpinBox()
        self.sp_warn_orange.setRange(1.0, 120.0)
        self.sp_warn_orange.setSuffix(" s avant la fin")
        self.sp_warn_orange.setValue(self.cfg.warn_orange_sec)
        self.sp_warn_orange.valueChanged.connect(self._apply_live)
        form_w.addRow("Passage en Orange (Pré-alerte) :", self.sp_warn_orange)

        self.sp_warn_red = QDoubleSpinBox()
        self.sp_warn_red.setRange(0.5, 60.0)
        self.sp_warn_red.setSuffix(" s avant la fin")
        self.sp_warn_red.setValue(self.cfg.warn_red_sec)
        self.sp_warn_red.valueChanged.connect(self._apply_live)
        form_w.addRow("Passage en Rouge (Fin imminente) :", self.sp_warn_red)
        vbox.addWidget(grp_warn)

        vbox.addStretch()
        self._update_tc_preview()
        return w

    def _build_tab_video_output(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setSpacing(10)

        grp_win = QGroupBox("Fenêtres de Sortie Vidéo / Image & Multi-Écrans (1, 2, 3+ sorties)")
        form_v = QFormLayout(grp_win)

        self.sp_vid_output_count = QSpinBox()
        self.sp_vid_output_count.setRange(1, 6)
        self.sp_vid_output_count.setSuffix(" sortie(s) vidéo")
        self.sp_vid_output_count.setValue(self.cfg.get_output_count())
        self.sp_vid_output_count.setToolTip(
            "Choisir le nombre de sorties vidéo indépendantes (1, 2, 3 jusqu'à 6).\n"
            "L'interface crée automatiquement les boutons numérotés Preview et Sortie correspondants."
        )
        self.sp_vid_output_count.valueChanged.connect(self._on_vid_output_count_changed)
        form_v.addRow("Nombre de sorties vidéo :", self.sp_vid_output_count)

        self.cb_vid_mode = QComboBox()
        self.cb_vid_mode.addItem("Fenêtré (avec barre de titre, redimensionnable)", "windowed")
        self.cb_vid_mode.addItem("Fenêtré Sans Bordure (Borderless)", "borderless")
        self.cb_vid_mode.addItem("Plein Écran (Fullscreen)", "fullscreen")
        for i in range(self.cb_vid_mode.count()):
            if self.cb_vid_mode.itemData(i) == self.cfg.video_display_mode:
                self.cb_vid_mode.setCurrentIndex(i)
                break
        self.cb_vid_mode.currentIndexChanged.connect(self._apply_live)
        form_v.addRow("Mode d'affichage :", self.cb_vid_mode)

        # Association dynamique Sortie N -> Écran physique détecté
        self._outputs_screens_container = QWidget()
        self._outputs_screens_form = QFormLayout(self._outputs_screens_container)
        self._outputs_screens_form.setContentsMargins(0, 2, 0, 2)
        self._outputs_screens_form.setSpacing(6)
        self._output_screen_combos: List[QComboBox] = []
        self.cb_vid_screen: Optional[QComboBox] = None
        form_v.addRow("Affectation des écrans :", self._outputs_screens_container)

        size_row = QHBoxLayout()
        self.sp_vid_w = QSpinBox()
        self.sp_vid_w.setRange(320, 7680)
        self.sp_vid_w.setValue(self.cfg.video_window_width)
        self.sp_vid_w.setSuffix(" px")
        self.sp_vid_w.valueChanged.connect(self._apply_live)
        self.sp_vid_h = QSpinBox()
        self.sp_vid_h.setRange(240, 4320)
        self.sp_vid_h.setValue(self.cfg.video_window_height)
        self.sp_vid_h.setSuffix(" px")
        self.sp_vid_h.valueChanged.connect(self._apply_live)
        size_row.addWidget(QLabel("Largeur :"))
        size_row.addWidget(self.sp_vid_w)
        size_row.addWidget(QLabel("Hauteur :"))
        size_row.addWidget(self.sp_vid_h)
        form_v.addRow("Taille (si mode Fenêtré) :", size_row)
        vbox.addWidget(grp_win)

        # Routage clair Surfaces / Maps -> Sorties Vidéo
        grp_route = QGroupBox("Routage Surfaces / Maps → Sorties Vidéo")
        route_vbox = QVBoxLayout(grp_route)
        route_vbox.setSpacing(6)
        lbl_route_info = QLabel(
            "Affectez chaque Surface de projection (Mapping) à la Sortie vidéo souhaitée "
            "(ex. Surface 1 → Sortie 1, Surface 2 → Sortie 2, ou Miroir sur toutes les sorties)."
        )
        lbl_route_info.setWordWrap(True)
        lbl_route_info.setStyleSheet("color: #94A3B8; font-size: 11px;")
        route_vbox.addWidget(lbl_route_info)
        self._surface_routing_container = QWidget()
        self._surface_routing_form = QFormLayout(self._surface_routing_container)
        self._surface_routing_form.setContentsMargins(0, 2, 0, 2)
        self._surface_routing_form.setSpacing(6)
        self._surface_route_combos: List[Tuple[int, QComboBox]] = []
        route_vbox.addWidget(self._surface_routing_container)
        vbox.addWidget(grp_route)

        self._rebuild_output_screen_rows()
        self._rebuild_surface_routing_rows()

        grp_beh = QGroupBox("Comportement de l'Écran (Son seul, Noir entre les Cues & Proportions)")
        form_b = QFormLayout(grp_beh)

        self.cb_audio_screen = QComboBox()
        self.cb_audio_screen.addItem("⬛ Maintenir / Ouvrir un Écran NOIR pendant l'envoi du son", "black_screen")
        self.cb_audio_screen.addItem("🖼 Conserver la dernière image ou vidéo affichée à l'écran", "keep_last")
        self.cb_audio_screen.addItem("🚫 Masquer la fenêtre vidéo si aucun visuel n'est actif", "no_window")
        for i in range(self.cb_audio_screen.count()):
            if self.cb_audio_screen.itemData(i) == self.cfg.audio_screen_behavior:
                self.cb_audio_screen.setCurrentIndex(i)
                break
        self.cb_audio_screen.currentIndexChanged.connect(self._apply_live)
        form_b.addRow("Si une Cue envoie du SON :", self.cb_audio_screen)

        self.chk_black_between = QCheckBox("Écran Noir automatique en fin de vidéo (si Hold Last Frame est désactivé)")
        self.chk_black_between.setChecked(self.cfg.black_screen_between_cues)
        self.chk_black_between.toggled.connect(self._apply_live)
        form_b.addRow("", self.chk_black_between)

        self.chk_always_black = QCheckBox("Ouvrir les écrans de sortie Noirs en permanence (Fond Noir Régie actif)")
        self.chk_always_black.setChecked(self.cfg.always_open_black_output)
        self.chk_always_black.toggled.connect(self._apply_live)
        form_b.addRow("", self.chk_always_black)

        self.chk_keep_aspect = QCheckBox("Respecter les proportions de l'image/vidéo (Keep Aspect Ratio - bandes noires)")
        self.chk_keep_aspect.setChecked(self.cfg.keep_aspect_ratio)
        self.chk_keep_aspect.toggled.connect(self._apply_live)
        form_b.addRow("", self.chk_keep_aspect)

        act_row = QHBoxLayout()
        btn_open_out = QPushButton("🖥 Ouvrir / Afficher toutes les Sorties Vidéo")
        btn_open_out.clicked.connect(self._open_all_configured_outputs)
        btn_force_black = QPushButton("⬛ Forcer le Noir (Blackout Vidéo)")
        btn_force_black.clicked.connect(self.engine.force_blackout_screen)
        act_row.addWidget(btn_open_out)
        act_row.addWidget(btn_force_black)
        form_b.addRow("Actions directes :", act_row)

        vbox.addWidget(grp_beh)
        vbox.addStretch()
        scroll.setWidget(w)
        return scroll

    def _open_all_configured_outputs(self):
        for i in range(self.cfg.get_output_count()):
            self.engine.present_stage_output(i)

    def _rebuild_output_screen_rows(self):
        while self._outputs_screens_form.rowCount() > 0:
            self._outputs_screens_form.removeRow(0)
        self._output_screen_combos.clear()
        screens = QApplication.screens()
        n_out = self.sp_vid_output_count.value() if hasattr(self, "sp_vid_output_count") else self.cfg.get_output_count()
        for oidx in range(n_out):
            cb = QComboBox()
            for sidx, scr in enumerate(screens):
                g = scr.geometry()
                dpr = max(1.0, float(scr.devicePixelRatio()))
                pw = int(round(g.width() * dpr))
                ph = int(round(g.height() * dpr))
                cb.addItem(f"Écran {sidx + 1} : {scr.name()} ({pw}×{ph})", sidx)
            if not screens:
                cb.addItem("Écran 1 (Par défaut)", 0)
            target_s = self.cfg.get_screen_for_output(oidx, len(screens) if screens else None)
            pos = cb.findData(target_s)
            if pos >= 0:
                cb.setCurrentIndex(pos)
            cb.currentIndexChanged.connect(self._apply_live)
            self._outputs_screens_form.addRow(f"Sortie {oidx + 1} →", cb)
            self._output_screen_combos.append(cb)
        self.cb_vid_screen = self._output_screen_combos[0] if self._output_screen_combos else None

    def _rebuild_surface_routing_rows(self):
        while self._surface_routing_form.rowCount() > 0:
            self._surface_routing_form.removeRow(0)
        self._surface_route_combos.clear()
        n_out = self.sp_vid_output_count.value() if hasattr(self, "sp_vid_output_count") else self.cfg.get_output_count()
        for s_idx, surf in enumerate(self.model.surfaces):
            cb = QComboBox()
            cur_oidx = int(getattr(surf, "output_index", 0))
            max_o = max(n_out, cur_oidx + 1 if cur_oidx >= 0 else 1)
            for oidx in range(max_o):
                scr_idx = self.cfg.get_screen_for_output(oidx)
                cb.addItem(f"Sortie {oidx + 1} (Écran {scr_idx + 1})", oidx)
            cb.addItem("Toutes les sorties (Miroir)", -1)
            pos = cb.findData(cur_oidx)
            if pos >= 0:
                cb.setCurrentIndex(pos)
            cb.currentIndexChanged.connect(
                lambda _i, idx=s_idx, combo=cb: self._on_surface_route_combo_changed(idx, combo)
            )
            self._surface_routing_form.addRow(f"{surf.name} :", cb)
            self._surface_route_combos.append((s_idx, cb))

    def _on_surface_route_combo_changed(self, surf_idx: int, combo: QComboBox):
        val = combo.currentData()
        if val is not None and 0 <= surf_idx < len(self.model.surfaces):
            self.model.set_surface_output_index(surf_idx, int(val))
            refresh_all_gl_canvases()

    def _on_vid_output_count_changed(self, new_count: int):
        screens = QApplication.screens()
        self.cfg.set_output_count(int(new_count), available_screens=max(1, len(screens)))
        self._rebuild_output_screen_rows()
        self._rebuild_surface_routing_rows()
        self._apply_live()

    def _build_tab_interface(self) -> QWidget:
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setSpacing(12)

        grp_vis = QGroupBox("Afficher / Masquer les Boutons, Afficheurs et Panneaux")
        grid = QGridLayout(grp_vis)

        self.chk_show_pause = QCheckBox("Bouton ⏸ PAUSE")
        self.chk_show_pause.setChecked(self.cfg.show_pause_btn)
        self.chk_show_goback = QCheckBox("Bouton ⏮ GO BACK")
        self.chk_show_goback.setChecked(self.cfg.show_goback_btn)
        self.chk_show_elapsed = QCheckBox("Afficheur TEMPS PASSÉ")
        self.chk_show_elapsed.setChecked(self.cfg.show_elapsed_display)
        self.chk_show_remaining = QCheckBox("Afficheur TEMPS RESTANT")
        self.chk_show_remaining.setChecked(self.cfg.show_remaining_display)
        self.chk_show_clock = QCheckBox("Afficheur HEURE ACTUELLE (Horloge)")
        self.chk_show_clock.setChecked(self.cfg.show_wall_clock)
        self.chk_show_badges = QCheckBox("Voyants Réseau (OSC & Art-Net)")
        self.chk_show_badges.setChecked(self.cfg.show_network_badges)
        self.chk_show_search = QCheckBox("Barre de recherche rapide")
        self.chk_show_search.setChecked(self.cfg.show_search_bar)
        self.chk_show_toolbar = QCheckBox("Barre d'outils rapide (Ajouter Cue...)")
        self.chk_show_toolbar.setChecked(self.cfg.show_quick_toolbar)
        self.chk_show_inspector = QCheckBox("Module Inspecteur de Cue & Mapping")
        self.chk_show_inspector.setChecked(self.cfg.show_inspector)
        self.chk_show_log = QCheckBox("Module Console Log des événements")
        self.chk_show_log.setChecked(self.cfg.show_console_log)
        self.chk_show_tech_statusbar = QCheckBox("Barre d'état technique en bas (FPS / Audio / OSC-MIDI)")
        self.chk_show_tech_statusbar.setChecked(bool(getattr(self.cfg, "show_tech_status_bar", False)))
        self.chk_show_preview = QCheckBox("Module Moniteur Preview Vidéo (16:9)")
        self.chk_show_preview.setChecked(self.cfg.show_preview_panel)
        self.chk_show_layers = QCheckBox("Module Live Layer Stack (Pile de calques)")
        self.chk_show_layers.setChecked(self.cfg.show_layer_stack_panel)
        self.chk_show_startup = QCheckBox("Écran d'accueil QStack au démarrage (.qst)")
        self.chk_show_startup.setChecked(self.cfg.show_startup_dialog)

        for idx, chk in enumerate([
            self.chk_show_pause, self.chk_show_goback, self.chk_show_elapsed, self.chk_show_remaining,
            self.chk_show_clock, self.chk_show_badges, self.chk_show_search,
            self.chk_show_toolbar, self.chk_show_preview, self.chk_show_layers,
            self.chk_show_inspector, self.chk_show_log, self.chk_show_tech_statusbar, self.chk_show_startup
        ]):
            chk.toggled.connect(self._apply_live)
            grid.addWidget(chk, idx // 2, idx % 2)
        vbox.addWidget(grp_vis)

        grp_ws = QGroupBox("🖥🖥 Affichage Régie sur 2 Écrans & Mémoires d'Interface (Phases de Travail)")
        form_ws = QFormLayout(grp_ws)

        self.cb_ws_preset = QComboBox()
        for key, label in [
            ("creation",    "🛠 Phase 1 : Création & Encodage (Tous les modules ancrés)"),
            ("repetition",  "🎭 Phase 2 : Répétitions (Cue List + Inspecteur + Preview)"),
            ("restitution", "🎬 Phase 3 : Restitution / Show Live (Cue List géante + Preview)"),
            ("mapping",     "📐 Phase 4 : Calage Vidéo & Mapping 4 Coins"),
            ("dual_screen", "🖥🖥 Mode Régie 2 Écrans (Conduite Écran 1 / Vidéo & Layers Écran 2)"),
            ("custom_1",    "⭐ Mémoire Personnalisée 1"),
            ("custom_2",    "⭐ Mémoire Personnalisée 2"),
        ]:
            self.cb_ws_preset.addItem(label, key)
        for i in range(self.cb_ws_preset.count()):
            if self.cb_ws_preset.itemData(i) == self.cfg.active_workspace_preset:
                self.cb_ws_preset.setCurrentIndex(i)
                break
        self.cb_ws_preset.currentIndexChanged.connect(self._apply_live)
        form_ws.addRow("Mémoire d'interface :", self.cb_ws_preset)

        self.chk_dual_ws = QCheckBox("Activer l'Affichage Régie sur 2 Écrans (détache les modules Vidéo/Layers sur le 2ᵉ écran)")
        self.chk_dual_ws.setChecked(self.cfg.dual_screen_workspace)
        self.chk_dual_ws.toggled.connect(self._on_dual_ws_checkbox)
        form_ws.addRow("", self.chk_dual_ws)

        self.cb_sec_ws_screen = QComboBox()
        screens = QApplication.screens()
        for idx, scr in enumerate(screens):
            g = scr.geometry()
            self.cb_sec_ws_screen.addItem(f"Écran {idx + 1} : {scr.name()} ({g.width()}x{g.height()})", idx)
        if len(screens) == 1:
            self.cb_sec_ws_screen.addItem("Écran 2 : Moniteur Régie Secondaire (Simulé)", 0)
        if 0 <= self.cfg.secondary_workspace_screen_index < self.cb_sec_ws_screen.count():
            self.cb_sec_ws_screen.setCurrentIndex(self.cfg.secondary_workspace_screen_index)
        self.cb_sec_ws_screen.currentIndexChanged.connect(self._apply_live)
        form_ws.addRow("Écran cible pour modules détachés :", self.cb_sec_ws_screen)
        vbox.addWidget(grp_ws)

        grp_style = QGroupBox("Apparence, Thème (Sombre / Lumineux) & Taille des Lignes / Polices")
        form_s = QFormLayout(grp_style)

        self.cb_theme = QComboBox()
        self.cb_theme.addItems([
            "Sombre Classique WinStage",
            "Noir Absolu OLED (Théâtre)",
            "Lumineux Clair (Jour / Plein Soleil)",
            "Bleu Nuit Broadcast",
            "Contraste Élevé Régie",
        ])
        self.cb_theme.setCurrentText(self.cfg.ui_theme)
        self.cb_theme.currentTextChanged.connect(self._apply_live)
        form_s.addRow("Thème visuel de régie :", self.cb_theme)

        self.sp_row_height = QSpinBox()
        self.sp_row_height.setRange(26, 72)
        self.sp_row_height.setSuffix(" px")
        self.sp_row_height.setValue(self.cfg.table_row_height)
        self.sp_row_height.valueChanged.connect(self._apply_live)
        form_s.addRow("Hauteur des lignes de la Cue List :", self.sp_row_height)

        self.sp_font_scale = QSpinBox()
        self.sp_font_scale.setRange(80, 140)
        self.sp_font_scale.setSingleStep(5)
        self.sp_font_scale.setSuffix(" %")
        self.sp_font_scale.setValue(self.cfg.ui_font_scale)
        self.sp_font_scale.valueChanged.connect(self._apply_live)
        form_s.addRow("Échelle globale des polices :", self.sp_font_scale)

        vbox.addWidget(grp_style)
        vbox.addStretch()
        return w

    def _build_tab_conduite_network(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setSpacing(12)

        grp_cond = QGroupBox("Sécurité de Conduite (GO & PANIC)")
        form_c = QFormLayout(grp_cond)

        self.sp_go_debounce = QSpinBox()
        self.sp_go_debounce.setRange(50, 2000)
        self.sp_go_debounce.setSingleStep(50)
        self.sp_go_debounce.setSuffix(" ms")
        self.sp_go_debounce.setValue(self.cfg.go_debounce_ms)
        self.sp_go_debounce.valueChanged.connect(self._apply_live)
        form_c.addRow("Délai anti-rebond du bouton GO :", self.sp_go_debounce)

        self.sp_panic_fade = QDoubleSpinBox()
        self.sp_panic_fade.setRange(0.2, 15.0)
        self.sp_panic_fade.setSingleStep(0.5)
        self.sp_panic_fade.setSuffix(" s")
        self.sp_panic_fade.setValue(self.cfg.panic_fade_duration)
        self.sp_panic_fade.valueChanged.connect(self._apply_live)
        form_c.addRow("Durée du Fade Out général (1 appui PANIC) :", self.sp_panic_fade)

        default_fade_row = QHBoxLayout()
        default_fade_row.setSpacing(6)
        self.sp_default_cue_fade = QDoubleSpinBox()
        self.sp_default_cue_fade.setRange(0.0, 30.0)
        self.sp_default_cue_fade.setDecimals(1)
        self.sp_default_cue_fade.setSingleStep(0.5)
        self.sp_default_cue_fade.setSuffix(" s")
        self.sp_default_cue_fade.setValue(float(getattr(self.cfg, "default_cue_fade_duration", 0.0)))
        self.sp_default_cue_fade.setToolTip(
            "Durée de fondu enchaîné (Fade) appliquée par défaut entre 2 Cues lorsqu'aucun fade spécifique n'est défini,\n"
            "et valeur initiale attribuée automatiquement à chaque nouvelle Cue ajoutée."
        )
        self.sp_default_cue_fade.valueChanged.connect(self._apply_live)
        btn_apply_all_fades = QPushButton("Appliquer aux Cues actuelles")
        btn_apply_all_fades.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply_all_fades.setToolTip("Appliquer immédiatement cette durée de fade à toutes les Cues déjà présentes dans le projet (annulable via Ctrl+Z)")
        btn_apply_all_fades.clicked.connect(self._apply_default_fade_to_all_cues)
        default_fade_row.addWidget(self.sp_default_cue_fade, 1)
        default_fade_row.addWidget(btn_apply_all_fades)
        form_c.addRow("Fade par défaut entre 2 Cues :", default_fade_row)

        self.chk_auto_adv = QCheckBox("Avancer automatiquement la sélection sur la Cue suivante après chaque GO")
        self.chk_auto_adv.setChecked(self.cfg.auto_advance_on_go)
        self.chk_auto_adv.toggled.connect(self._apply_live)
        form_c.addRow("", self.chk_auto_adv)

        self.chk_exclusive_go = QCheckBox(
            "Mode Exclusif (GoTo / GoBack) : un nouveau GO arrête la Cue précédente et passe directement à la Cue demandée"
        )
        self.chk_exclusive_go.setChecked(self.cfg.exclusive_go_mode)
        self.chk_exclusive_go.toggled.connect(self._apply_live)
        form_c.addRow("", self.chk_exclusive_go)

        self.cb_excl_stop = QComboBox()
        self.cb_excl_stop.addItem("Fondu enchaîné selon le Fade-Out de la Cue précédente (Crossfade doux)", "fade_out")
        self.cb_excl_stop.addItem("Coupure franche immédiate (Hard Cut de la Cue précédente)", "hard_cut")
        for i in range(self.cb_excl_stop.count()):
            if self.cb_excl_stop.itemData(i) == self.cfg.exclusive_stop_mode:
                self.cb_excl_stop.setCurrentIndex(i)
                break
        self.cb_excl_stop.currentIndexChanged.connect(self._apply_live)
        form_c.addRow("Transition lors d'un GoTo / GoBack :", self.cb_excl_stop)

        self.cb_cart_grid = QComboBox()
        self.cb_cart_grid.setToolTip("Dimensions de la grille de pads du Cartouchier ('Cart')")
        cur_pair = (int(self.model.cart_cols), int(self.model.cart_rows))
        for cols, rows, lbl in [(3, 4, "3 × 4 (12 pads — Défaut)"), (4, 4, "4 × 4 (16 pads)"), (4, 6, "4 × 6 (24 pads)")]:
            self.cb_cart_grid.addItem(lbl, (cols, rows))
            if (cols, rows) == cur_pair:
                self.cb_cart_grid.setCurrentIndex(self.cb_cart_grid.count() - 1)
        self.cb_cart_grid.currentIndexChanged.connect(self._apply_live)
        form_c.addRow("Grille du Cartouchier (Cart) :", self.cb_cart_grid)

        vbox.addWidget(grp_cond)

        grp_save = QGroupBox("Projets & Sauvegarde Automatique (Style MagicQ)")
        form_s = QFormLayout(grp_save)
        save_dir_row = QHBoxLayout()
        save_dir_row.setSpacing(6)
        self.ed_projects_save_dir = QLineEdit(self.model.get_projects_save_dir(ensure_exists=False))
        self.ed_projects_save_dir.setPlaceholderText(self.model.get_default_projects_dir())
        self.ed_projects_save_dir.setToolTip(
            "Dossier centralisé utilisé par défaut lors de l'enregistrement et de la création de vos projets (.qst)"
        )
        self.ed_projects_save_dir.editingFinished.connect(self._apply_live)

        btn_browse_save = QPushButton("Parcourir...")
        btn_browse_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse_save.setToolTip("Choisir le dossier centralisé des projets / sauvegardes")
        btn_browse_save.clicked.connect(self._browse_projects_save_dir)

        btn_def_save = QPushButton("Défaut")
        btn_def_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_def_save.setToolTip(f"Revenir au dossier par défaut ({self.model.get_default_projects_dir()})")
        btn_def_save.clicked.connect(self._reset_projects_save_dir)

        save_dir_row.addWidget(self.ed_projects_save_dir, 1)
        save_dir_row.addWidget(btn_browse_save)
        save_dir_row.addWidget(btn_def_save)
        form_s.addRow("Dossier des projets / sauvegardes :", save_dir_row)

        self.chk_autosave_enabled = QCheckBox(
            "Sauvegarde automatique toutes les 5 minutes dans le sous-dossier « Autosaves » (rotation 20 sauvegardes max)"
        )
        self.chk_autosave_enabled.setChecked(bool(getattr(self.cfg, "autosave_enabled", True)))
        self.chk_autosave_enabled.setToolTip(
            "Enregistre une copie horodatée atomique toutes les 5 minutes uniquement si le projet a été modifié,\n"
            "et supprime automatiquement les sauvegardes au-delà des 20 plus récentes."
        )
        self.chk_autosave_enabled.toggled.connect(self._apply_live)
        form_s.addRow("", self.chk_autosave_enabled)

        self.chk_auto_check_updates = QCheckBox(
            "Vérifier automatiquement les mises à jour au démarrage (silencieux hors ligne et bloqué en spectacle)"
        )
        self.chk_auto_check_updates.setChecked(bool(getattr(self.cfg, "auto_check_updates", True)))
        self.chk_auto_check_updates.setToolTip(
            "Interroge GitHub Releases en arrière-plan (timeout 3 s) sans jamais bloquer le démarrage ni interrompre une Cue."
        )
        self.chk_auto_check_updates.toggled.connect(self._apply_live)
        form_s.addRow("", self.chk_auto_check_updates)
        vbox.addWidget(grp_save)

        grp_net = QGroupBox("Serveur OSC & Audio par Défaut")
        form_n = QFormLayout(grp_net)
        self.sp_srv_osc_port = QSpinBox()
        self.sp_srv_osc_port.setRange(1024, 65535)
        self.sp_srv_osc_port.setValue(self.model.osc_listen_port)
        btn_apply_port = QPushButton("Redémarrer Serveur OSC sur ce port")
        btn_apply_port.clicked.connect(self._apply_osc_port)
        port_row = QHBoxLayout()
        port_row.addWidget(self.sp_srv_osc_port)
        port_row.addWidget(btn_apply_port)
        form_n.addRow("Port UDP d'écoute OSC :", port_row)
        vbox.addWidget(grp_net)

        grp_fb = QGroupBox("Retour d'état événementiel (Feedback OSC & MIDI — Companion / nanoKONTROL)")
        form_fb = QFormLayout(grp_fb)

        self.chk_osc_fb_enabled = QCheckBox(
            "Activer le retour d'état OSC événementiel (sur changement réel, temps restant ≤ 10 Hz)"
        )
        self.chk_osc_fb_enabled.setChecked(bool(getattr(self.cfg, "osc_feedback_enabled", False)))
        self.chk_osc_fb_enabled.toggled.connect(self._apply_live)
        form_fb.addRow("", self.chk_osc_fb_enabled)

        osc_fb_row = QHBoxLayout()
        osc_fb_row.setSpacing(6)
        self.ed_osc_fb_ip = QLineEdit(str(getattr(self.cfg, "osc_feedback_ip", "127.0.0.1") or "127.0.0.1"))
        self.ed_osc_fb_ip.setPlaceholderText("127.0.0.1")
        self.ed_osc_fb_ip.setToolTip("Adresse IP cible du retour d'état OSC (ex. 127.0.0.1 ou IP Bitfocus Companion)")
        self.ed_osc_fb_ip.editingFinished.connect(self._apply_live)
        self.sp_osc_fb_port = QSpinBox()
        self.sp_osc_fb_port.setRange(1, 65535)
        self.sp_osc_fb_port.setValue(int(getattr(self.cfg, "osc_feedback_port", 53001) or 53001))
        self.sp_osc_fb_port.setFixedWidth(92)
        self.sp_osc_fb_port.setToolTip("Port UDP cible pour le retour d'état OSC")
        self.sp_osc_fb_port.valueChanged.connect(self._apply_live)
        osc_fb_row.addWidget(self.ed_osc_fb_ip, 1)
        osc_fb_row.addWidget(QLabel("Port UDP :"))
        osc_fb_row.addWidget(self.sp_osc_fb_port)
        form_fb.addRow("Cible retour OSC (IP / Port) :", osc_fb_row)

        lbl_osc_fb_info = QLabel(
            "Adresses émises uniquement sur changement : /qstack/cue/active, /qstack/cue/next, "
            "/qstack/state/playing, /qstack/state/paused, /qstack/state/locked, /qstack/time/remaining (≤ 10 Hz)."
        )
        lbl_osc_fb_info.setWordWrap(True)
        lbl_osc_fb_info.setStyleSheet("color: #94A3B8; font-size: 10px;")
        form_fb.addRow("", lbl_osc_fb_info)

        self.chk_midi_fb_enabled = QCheckBox(
            "Activer le retour MIDI événementiel vers le port de sortie configuré (LEDs & faders/layers ≤ 25 Hz)"
        )
        self.chk_midi_fb_enabled.setChecked(bool(getattr(self.cfg, "midi_feedback_enabled", False)))
        self.chk_midi_fb_enabled.toggled.connect(self._apply_live)
        form_fb.addRow("", self.chk_midi_fb_enabled)

        midi_fb_row = QHBoxLayout()
        midi_fb_row.setSpacing(6)
        self.cb_midi_fb_device = QComboBox()
        self.cb_midi_fb_device.setToolTip("Port MIDI de sortie utilisé pour le retour d'état (contrôleur / nanoKONTROL / loopMIDI)")
        self._populate_midi_fb_devices()
        self.cb_midi_fb_device.currentIndexChanged.connect(self._apply_live)

        btn_refresh_midi_fb = QPushButton("↻")
        btn_refresh_midi_fb.setFixedWidth(28)
        btn_refresh_midi_fb.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh_midi_fb.setToolTip("Actualiser la liste des ports MIDI de sortie")
        btn_refresh_midi_fb.clicked.connect(self._populate_midi_fb_devices)

        self.sp_midi_fb_channel = QSpinBox()
        self.sp_midi_fb_channel.setRange(1, 16)
        self.sp_midi_fb_channel.setValue(int(getattr(self.cfg, "midi_feedback_channel", 1) or 1))
        self.sp_midi_fb_channel.setFixedWidth(64)
        self.sp_midi_fb_channel.setToolTip("Canal MIDI par défaut (1..16) pour le retour d'état des LEDs et Live Layers")
        self.sp_midi_fb_channel.valueChanged.connect(self._apply_live)

        midi_fb_row.addWidget(self.cb_midi_fb_device, 1)
        midi_fb_row.addWidget(btn_refresh_midi_fb)
        midi_fb_row.addWidget(QLabel("Canal :"))
        midi_fb_row.addWidget(self.sp_midi_fb_channel)
        form_fb.addRow("Port de sortie MIDI (Feedback) :", midi_fb_row)
        vbox.addWidget(grp_fb)

        vbox.addStretch()
        scroll.setWidget(w)
        return scroll

    def _populate_midi_fb_devices(self):
        if not hasattr(self, "cb_midi_fb_device"):
            return
        cur_sel = str(getattr(self.cfg, "midi_feedback_device", "") or "").strip()
        if self.cb_midi_fb_device.count() > 0:
            cur_data = self.cb_midi_fb_device.currentData()
            if cur_data is not None:
                cur_sel = str(cur_data)
        self.cb_midi_fb_device.blockSignals(True)
        self.cb_midi_fb_device.clear()
        self.cb_midi_fb_device.addItem("(Par défaut — 1er port MIDI Out)", "")
        for _idx, name in MidiOutputEngine.list_output_devices():
            if self.cb_midi_fb_device.findData(name) < 0:
                self.cb_midi_fb_device.addItem(name, name)
        if cur_sel:
            pos = self.cb_midi_fb_device.findData(cur_sel)
            if pos < 0:
                self.cb_midi_fb_device.addItem(f"{cur_sel} (hors ligne)", cur_sel)
                pos = self.cb_midi_fb_device.count() - 1
            self.cb_midi_fb_device.setCurrentIndex(pos)
        else:
            self.cb_midi_fb_device.setCurrentIndex(0)
        self.cb_midi_fb_device.blockSignals(False)

    def _apply_osc_port(self):
        new_port = self.sp_srv_osc_port.value()
        changed = (new_port != self.model.osc_listen_port)
        self.model.osc_listen_port = new_port
        if changed:
            self.model.mark_dirty()
        self.network.start_osc_server(new_port)
        parent = self.parent()
        help_win = getattr(parent, "_help_manual_window", None)
        if help_win is not None and hasattr(help_win, "refresh_active_osc_port"):
            help_win.refresh_active_osc_port()

    def _browse_projects_save_dir(self):
        cur = self.ed_projects_save_dir.text().strip() or self.model.get_projects_save_dir(ensure_exists=False)
        if not os.path.isdir(cur):
            cur = os.path.expanduser("~")
        chosen = QFileDialog.getExistingDirectory(self, "Choisir le dossier des projets / sauvegardes QStack", cur)
        if chosen:
            self.ed_projects_save_dir.setText(os.path.normpath(chosen))
            self._apply_live()

    def _reset_projects_save_dir(self):
        self.ed_projects_save_dir.setText(self.model.get_default_projects_dir())
        self._apply_live()

    def _apply_default_fade_to_all_cues(self):
        val = round(max(0.0, float(self.sp_default_cue_fade.value())), 2)
        if not self.model.cues:
            return
        self.model.push_undo_state(f"Fade par défaut ({val:.1f}s) sur toutes les Cues")
        for idx, cue in enumerate(self.model.cues):
            cue.fade_out_duration = val
            cue.fade_in_duration = val
            self.model.cue_updated.emit(idx)
        self.model._sync_linked_fades()
        self.model.log(f"Fade par défaut ({val:.1f} s) appliqué à toutes les Cues du projet.")

    def _update_tc_preview(self):
        sample = 165.50
        self.lbl_tc_preview.setText(
            f"Long : {Cue.format_time_long(sample)}   |   Court : {Cue.format_time_short(sample)}"
        )

    def _on_dual_ws_checkbox(self, checked: bool):
        if checked:
            for i in range(self.cb_ws_preset.count()):
                if self.cb_ws_preset.itemData(i) == "dual_screen":
                    self.cb_ws_preset.setCurrentIndex(i)
                    break
        self._apply_live()

    def _apply_live(self, *args):
        self.cfg.timecode_format = self.cb_tc_format.currentData()
        self.cfg.timecode_fps = int(self.cb_tc_fps.currentData())
        self.cfg.warn_orange_sec = self.sp_warn_orange.value()
        self.cfg.warn_red_sec = self.sp_warn_red.value()

        self.cfg.video_display_mode = self.cb_vid_mode.currentData()
        if hasattr(self, "sp_vid_output_count"):
            screens = QApplication.screens()
            self.cfg.set_output_count(int(self.sp_vid_output_count.value()), available_screens=max(1, len(screens)))
        if hasattr(self, "_output_screen_combos") and self._output_screen_combos:
            for oidx, cb in enumerate(self._output_screen_combos):
                self.cfg.set_screen_for_output(oidx, int(cb.currentData() or 0))
        elif self.cb_vid_screen is not None:
            self.cfg.set_screen_for_output(0, int(self.cb_vid_screen.currentData() or 0))
        self.cfg.video_window_width = self.sp_vid_w.value()
        self.cfg.video_window_height = self.sp_vid_h.value()
        self.cfg.audio_screen_behavior = self.cb_audio_screen.currentData()
        self.cfg.black_screen_between_cues = self.chk_black_between.isChecked()
        self.cfg.always_open_black_output = self.chk_always_black.isChecked()
        self.cfg.keep_aspect_ratio = self.chk_keep_aspect.isChecked()

        self.cfg.show_pause_btn = self.chk_show_pause.isChecked()
        self.cfg.show_goback_btn = self.chk_show_goback.isChecked()
        self.cfg.show_elapsed_display = self.chk_show_elapsed.isChecked()
        self.cfg.show_remaining_display = self.chk_show_remaining.isChecked()
        self.cfg.show_wall_clock = self.chk_show_clock.isChecked()
        self.cfg.show_network_badges = self.chk_show_badges.isChecked()
        self.cfg.show_search_bar = self.chk_show_search.isChecked()
        self.cfg.show_quick_toolbar = self.chk_show_toolbar.isChecked()
        self.cfg.show_inspector = self.chk_show_inspector.isChecked()
        self.cfg.show_console_log = self.chk_show_log.isChecked()
        if hasattr(self, "chk_show_tech_statusbar"):
            self.cfg.show_tech_status_bar = self.chk_show_tech_statusbar.isChecked()
        self.cfg.show_preview_panel = self.chk_show_preview.isChecked()
        self.cfg.show_layer_stack_panel = self.chk_show_layers.isChecked()
        self.cfg.show_startup_dialog = self.chk_show_startup.isChecked()

        self.cfg.active_workspace_preset = str(self.cb_ws_preset.currentData() or "creation")
        self.cfg.dual_screen_workspace = self.chk_dual_ws.isChecked() or (self.cfg.active_workspace_preset == "dual_screen")
        self.cfg.secondary_workspace_screen_index = int(self.cb_sec_ws_screen.currentData() or 0)

        self.cfg.ui_theme = self.cb_theme.currentText()
        self.cfg.table_row_height = self.sp_row_height.value()
        self.cfg.ui_font_scale = self.sp_font_scale.value()

        self.cfg.go_debounce_ms = self.sp_go_debounce.value()
        self.cfg.panic_fade_duration = self.sp_panic_fade.value()
        self.cfg.default_cue_fade_duration = round(self.sp_default_cue_fade.value(), 2)
        self.cfg.auto_advance_on_go = self.chk_auto_adv.isChecked()
        self.cfg.exclusive_go_mode = self.chk_exclusive_go.isChecked()
        self.cfg.exclusive_stop_mode = self.cb_excl_stop.currentData()
        if hasattr(self, "ed_projects_save_dir"):
            self.cfg.projects_save_dir = self.ed_projects_save_dir.text().strip()
        if hasattr(self, "chk_autosave_enabled"):
            self.cfg.autosave_enabled = self.chk_autosave_enabled.isChecked()
        if hasattr(self, "chk_auto_check_updates"):
            self.cfg.auto_check_updates = self.chk_auto_check_updates.isChecked()
        if hasattr(self, "chk_osc_fb_enabled"):
            self.cfg.osc_feedback_enabled = self.chk_osc_fb_enabled.isChecked()
            self.cfg.osc_feedback_ip = self.ed_osc_fb_ip.text().strip() or "127.0.0.1"
            self.cfg.osc_feedback_port = int(self.sp_osc_fb_port.value())
        if hasattr(self, "chk_midi_fb_enabled"):
            self.cfg.midi_feedback_enabled = self.chk_midi_fb_enabled.isChecked()
            self.cfg.midi_feedback_device = str(self.cb_midi_fb_device.currentData() or "")
            self.cfg.midi_feedback_channel = int(self.sp_midi_fb_channel.value())
        cart_pair = self.cb_cart_grid.currentData()
        if isinstance(cart_pair, tuple) and len(cart_pair) == 2:
            self.cfg.cart_default_cols = int(cart_pair[0])
            self.cfg.cart_default_rows = int(cart_pair[1])
            self.model.set_cart_grid_size(int(cart_pair[0]), int(cart_pair[1]))

        self._update_tc_preview()
        self.model.save_settings()

    def _reset_defaults(self):
        defaults = AppSettings()
        for k, v in defaults.to_dict().items():
            setattr(self.cfg, k, v)
        self.model.save_settings()
        self.accept()


# ==============================================================================
# MINI LOGICIEL DE PARAMÉTRAGE & APPRENTISSAGE MIDI ("MIDI LEARN STUDIO")
# ==============================================================================
MIDI_ACTIONS_CATALOG = [
    ("go",               "▶ GO (Lancer la Cue & avancer)",             "Bouton / Note"),
    ("goback",           "⏮ GO BACK (Revenir & lancer Cue précédente)", "Bouton / Note"),
    ("pause",            "⏸ PAUSE / REPRENDRE",                        "Bouton / Note"),
    ("panic",            "🛑 PANIC / STOP ALL (Fade Out / Hard Cut)",  "Bouton / Note"),
    ("select_next",      "⬇ Descendre Sélection (Flèche Bas sans GO)", "Bouton / Note"),
    ("select_prev",      "⬆ Monter Sélection (Flèche Haut sans GO)",   "Bouton / Note"),
    ("trigger_selected", "⏎ Lancer la Cue Sélectionnée (Entrée)",      "Bouton / Note"),
    ("blackout",         "⬛ Forcer Écran Noir Vidéo (Blackout)",       "Bouton / Note"),
    ("fader_volume",     "🎚 Fader Volume Cue Active / Sélection (dB)", "Fader CC (0-127)"),
    ("fader_fade_out",   "📉 Fader Durée du Fade-Out (0s à 15s)",      "Fader CC (0-127)"),
    ("fader_opacity",    "🎬 Fader Opacité Vidéo / Image (0 à 100%)",  "Fader CC (0-127)"),
]


class MidiMappingDialog(QDialog):
    """Mini logiciel intégré de paramétrage et d'apprentissage MIDI (MIDI Learn)
    pour piloter GO, GO BACK, PAUSE, STOP/PANIC, la navigation et les Fades."""

    def __init__(self, model: ProjectModel, midi_engine: MidiInputEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.midi_engine = midi_engine
        self.cfg = model.settings
        self._learning_action_key: Optional[str] = None
        self._row_widgets: dict = {}

        self.setWindowTitle("🎹 Studio de Paramétrage Contrôle MIDI (MIDI Learn) — QStack")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(860, 580)
        self._build_ui()
        self.midi_engine.sig_midi_message.connect(self._on_midi_in)

    def _disconnect_midi_signal(self):
        try:
            self.midi_engine.sig_midi_message.disconnect(self._on_midi_in)
        except Exception:
            pass

    def done(self, result: int):
        self._disconnect_midi_signal()
        super().done(result)

    def closeEvent(self, event):
        self._disconnect_midi_signal()
        super().closeEvent(event)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # En-tête + Sélecteur de périphérique MIDI
        top_grp = QGroupBox("Périphérique d'Entrée MIDI & Moniteur Temps Réel")
        top_vbox = QVBoxLayout(top_grp)

        dev_row = QHBoxLayout()
        dev_row.addWidget(QLabel("Contrôleur MIDI Windows :"))
        self.cb_midi_dev = QComboBox()
        self._populate_devices()
        dev_row.addWidget(self.cb_midi_dev, 1)

        btn_refresh = QPushButton("🔄 Rafraîchir")
        btn_refresh.clicked.connect(self._populate_devices)
        dev_row.addWidget(btn_refresh)

        btn_connect = QPushButton("🔌 Connecter ce contrôleur")
        btn_connect.setStyleSheet("background-color: #1d4ed8; color: white; font-weight: bold; padding: 4px 12px; border-radius: 4px;")
        btn_connect.clicked.connect(self._connect_selected_device)
        dev_row.addWidget(btn_connect)
        top_vbox.addLayout(dev_row)

        self.lbl_midi_monitor = QLabel("Signal MIDI reçu : En attente d'appui sur votre contrôleur MIDI (ou utilisez les boutons [▶ Tester])...")
        self.lbl_midi_monitor.setStyleSheet("color: #38bdf8; font-family: Consolas; font-weight: bold; padding: 4px; background: #101215; border-radius: 4px;")
        top_vbox.addWidget(self.lbl_midi_monitor)
        layout.addWidget(top_grp)

        # Tableau des commandes MIDI
        lbl_hint = QLabel(
            "Astuce : Cliquez sur [🎯 MIDI Learn] en face d'une commande puis appuyez sur une touche ou bougez un fader de votre contrôleur MIDI pour l'assigner automatiquement."
        )
        lbl_hint.setStyleSheet("color: #9ca3af; font-style: italic;")
        layout.addWidget(lbl_hint)

        self.table = QTableWidget(len(MIDI_ACTIONS_CATALOG), 7, self)
        self.table.setHorizontalHeaderLabels([
            "Actif", "Fonction / Commande QStack", "Type MIDI", "Canal (0=Tous)", "Note / CC #", "Apprentissage", "Test Direct"
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 52)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 105)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 105)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 95)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 130)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(6, 95)

        for row, (act_key, act_label, default_kind) in enumerate(MIDI_ACTIONS_CATALOG):
            mapping = self.cfg.midi_mappings.get(act_key, {
                "msg_type": "CC" if "CC" in default_kind else "Note",
                "channel": 0,
                "number": 60 + row,
                "enabled": True,
            })
            self.cfg.midi_mappings[act_key] = mapping

            chk = QCheckBox()
            chk.setChecked(bool(mapping.get("enabled", True)))
            chk_w = QWidget()
            chk_l = QHBoxLayout(chk_w)
            chk_l.setContentsMargins(0, 0, 0, 0)
            chk_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_l.addWidget(chk)
            self.table.setCellWidget(row, 0, chk_w)

            lbl_item = QTableWidgetItem(act_label)
            lbl_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 1, lbl_item)

            cb_type = QComboBox()
            cb_type.addItems(["Note", "CC", "PC"])
            cb_type.setCurrentText(str(mapping.get("msg_type", "Note")))
            self.table.setCellWidget(row, 2, cb_type)

            sp_ch = QSpinBox()
            sp_ch.setRange(0, 16)
            sp_ch.setSpecialValueText("Tous (0)")
            sp_ch.setValue(int(mapping.get("channel", 0)))
            self.table.setCellWidget(row, 3, sp_ch)

            sp_num = QSpinBox()
            sp_num.setRange(0, 127)
            sp_num.setValue(int(mapping.get("number", 60)))
            self.table.setCellWidget(row, 4, sp_num)

            btn_learn = QPushButton("🎯 MIDI Learn")
            btn_learn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_learn.clicked.connect(lambda checked=False, k=act_key: self._toggle_learn(k))
            self.table.setCellWidget(row, 5, btn_learn)

            btn_test = QPushButton("▶ Tester")
            btn_test.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_test.clicked.connect(lambda checked=False, k=act_key: self._simulate_action(k))
            self.table.setCellWidget(row, 6, btn_test)

            chk.toggled.connect(self._save_table_mappings)
            cb_type.currentTextChanged.connect(self._save_table_mappings)
            sp_ch.valueChanged.connect(self._save_table_mappings)
            sp_num.valueChanged.connect(self._save_table_mappings)

            self._row_widgets[act_key] = {
                "chk": chk,
                "cb_type": cb_type,
                "sp_ch": sp_ch,
                "sp_num": sp_num,
                "btn_learn": btn_learn,
            }

        layout.addWidget(self.table, 1)

        footer = QHBoxLayout()
        footer.addStretch()
        btn_ok = QPushButton("✓ Enregistrer & Fermer le Studio MIDI")
        btn_ok.setStyleSheet("background-color: #2563eb; color: white; font-weight: bold; padding: 6px 18px; border-radius: 4px;")
        btn_ok.clicked.connect(self.accept)
        footer.addWidget(btn_ok)
        layout.addLayout(footer)

    def _populate_devices(self):
        self.cb_midi_dev.clear()
        devs = self.midi_engine.list_input_devices()
        if not devs:
            self.cb_midi_dev.addItem("Aucun périphérique MIDI matériel détecté (Mode Simulation actif)", "")
        else:
            for idx, name in devs:
                self.cb_midi_dev.addItem(f"[{idx}] {name}", name)
                if self.cfg.midi_device_name and self.cfg.midi_device_name.lower() in name.lower():
                    self.cb_midi_dev.setCurrentIndex(self.cb_midi_dev.count() - 1)

    def _connect_selected_device(self):
        dev_name = self.cb_midi_dev.currentData() or ""
        self.cfg.midi_device_name = dev_name
        self.midi_engine.open_device_by_name(dev_name)
        self.model.save_settings()

    def _toggle_learn(self, action_key: str):
        if self._learning_action_key == action_key:
            self._learning_action_key = None
        else:
            self._learning_action_key = action_key

        for k, widgets in self._row_widgets.items():
            btn = widgets["btn_learn"]
            if k == self._learning_action_key:
                btn.setText("⏳ Appuyez MIDI...")
                btn.setStyleSheet("background-color: #f59e0b; color: #111827; font-weight: bold;")
            else:
                btn.setText("🎯 MIDI Learn")
                btn.setStyleSheet("")

    def _on_midi_in(self, msg_type: str, channel: int, number: int, value: int):
        self.lbl_midi_monitor.setText(
            f"Signal MIDI reçu : Type={msg_type} | Canal={channel} | Note/CC #{number} | Valeur={value}"
        )
        if self._learning_action_key and self._learning_action_key in self._row_widgets:
            w = self._row_widgets[self._learning_action_key]
            w["cb_type"].setCurrentText(msg_type)
            w["sp_ch"].setValue(channel)
            w["sp_num"].setValue(number)
            w["chk"].setChecked(True)
            self._toggle_learn(self._learning_action_key)  # Désactive le mode Learn après capture
            self._save_table_mappings()

    def _save_table_mappings(self, *args):
        for k, w in self._row_widgets.items():
            self.cfg.midi_mappings[k] = {
                "enabled": w["chk"].isChecked(),
                "msg_type": w["cb_type"].currentText(),
                "channel": w["sp_ch"].value(),
                "number": w["sp_num"].value(),
            }
        self.model.save_settings()

    def _simulate_action(self, action_key: str):
        w = self._row_widgets.get(action_key)
        if not w:
            return
        mtype = w["cb_type"].currentText()
        ch = w["sp_ch"].value() or 1
        num = w["sp_num"].value()
        val = 100 if mtype == "CC" else 127
        self.midi_engine.simulate_message(mtype, ch, num, val)


# ==============================================================================
# DIALOGUE : RESTAURER UNE SAUVEGARDE AUTOMATIQUE (ROTATION 20 BACKUPS)
# ==============================================================================
class RestoreAutosaveDialog(QDialog):
    """Liste les sauvegardes automatiques récentes (sous-dossier 'Autosaves') pour restaurer
    rapidement un état antérieur en cas de fausse manœuvre."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.selected_path: Optional[str] = None
        self.setWindowTitle(f"Restaurer une sauvegarde automatique — {QSTACK_APP_NAME}")
        self.resize(660, 420)
        self.setStyleSheet("""
            QDialog { background-color: #1B1D23; color: #F1F5F9; }
            QLabel { color: #F1F5F9; }
        """)
        self._build_ui()
        self._populate()

    def _build_ui(self):
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(16, 14, 16, 14)
        vbox.setSpacing(10)

        lbl_title = QLabel("Sauvegardes automatiques récentes (rotation 20 max)", self)
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #90CDF4;")
        vbox.addWidget(lbl_title)

        lbl_dir = QLabel(f"Dossier actif : {self.model.get_autosave_dir(ensure_exists=False)}", self)
        lbl_dir.setStyleSheet("font-size: 11px; color: #94A3B8;")
        lbl_dir.setWordWrap(True)
        vbox.addWidget(lbl_dir)

        self.list_widget = QListWidget(self)
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 10px;
                padding: 6px;
                font-size: 12px;
            }
            QListWidget::item {
                padding: 8px 10px;
                border-radius: 7px;
                margin-bottom: 3px;
            }
            QListWidget::item:selected {
                background-color: #2A4365;
                color: #EBF8FF;
                font-weight: 600;
            }
            QListWidget::item:hover:!selected {
                background-color: #2B2F3A;
            }
        """)
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._on_restore())
        vbox.addWidget(self.list_widget, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_now = QPushButton("Créer une sauvegarde maintenant", self)
        btn_now.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_now.setToolTip("Forcer la création immédiate d'une copie horodatée dans Autosaves")
        btn_now.clicked.connect(self._on_create_now)
        btn_row.addWidget(btn_now)
        btn_row.addStretch()

        btn_cancel = QPushButton("Fermer", self)
        btn_cancel.clicked.connect(self.reject)
        self.btn_restore = QPushButton("Restaurer la sauvegarde sélectionnée", self)
        self.btn_restore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_restore.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid #68D391;
                border-radius: 8px;
                padding: 6px 14px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #2A684B; }
            QPushButton:disabled { background-color: #2B2F3A; color: #64748B; border-color: rgba(255,255,255,0.08); }
        """)
        self.btn_restore.clicked.connect(self._on_restore)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_restore)
        vbox.addLayout(btn_row)

    def _populate(self):
        self.list_widget.clear()
        entries = self.model.list_autosaves()
        if not entries:
            it = QListWidgetItem("Aucune sauvegarde automatique disponible pour le moment.\n(Les sauvegardes automatiques sont créées toutes les 5 minutes dès que le projet est modifié.)")
            it.setForeground(QBrush(QColor("#94A3B8")))
            it.setData(Qt.ItemDataRole.UserRole, "")
            self.list_widget.addItem(it)
            self.btn_restore.setEnabled(False)
            return
        for e in entries:
            txt = f"{e['name']}   —   {e['date_str']}  ({e['size_kb']} Ko)\n{e['folder']}"
            it = QListWidgetItem(txt)
            it.setData(Qt.ItemDataRole.UserRole, e["path"])
            self.list_widget.addItem(it)
        self.list_widget.setCurrentRow(0)
        self.btn_restore.setEnabled(True)

    def _on_create_now(self):
        self.model.create_autosave(force=True)
        self._populate()

    def _on_restore(self):
        it = self.list_widget.currentItem()
        if it is None:
            return
        path = str(it.data(Qt.ItemDataRole.UserRole) or "")
        if path and os.path.isfile(path):
            self.selected_path = path
            self.accept()


# ==============================================================================
# DIALOGUE : EXPORTER LE PROJET AVEC SES MÉDIAS (DOSSIER AUTONOME PORTABLE)
# ==============================================================================
class ExportProjectBundleDialog(QDialog):
    """Regroupe le fichier .qst et tous les médias référencés (audio, vidéo, images, fonds)
    dans un dossier autonome portable avec chemins relatifs ('Medias/...'), sans affecter
    le projet en cours ni la lecture."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.export_result: Optional[Dict[str, Any]] = None
        self.setWindowTitle(f"Exporter le projet avec ses médias — {QSTACK_APP_NAME}")
        self.resize(680, 480)
        self.setMinimumSize(580, 420)
        self.setStyleSheet("""
            QDialog { background-color: #1B1D23; color: #F1F5F9; font-family: 'Segoe UI', Arial, sans-serif; }
            QLabel { color: #CBD5E1; font-size: 11px; }
            QLineEdit {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 7px;
                padding: 5px 8px;
            }
            QLineEdit:focus { border-color: #90CDF4; }
            QPushButton {
                background-color: #2B2F3A;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 7px;
                padding: 5px 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #363C4D; border-color: #90CDF4; }
            QCheckBox { color: #E2E8F0; font-size: 11px; font-weight: 600; spacing: 6px; }
        """)
        self._build_ui()
        self._refresh_inventory()

    @staticmethod
    def _fmt_bytes(num_bytes: int) -> str:
        val = float(max(0, num_bytes))
        if val < 1024:
            return f"{int(val)} o"
        if val < 1024 * 1024:
            return f"{val / 1024.0:.1f} Ko"
        if val < 1024 * 1024 * 1024:
            return f"{val / (1024.0 * 1024.0):.1f} Mo"
        return f"{val / (1024.0 * 1024.0 * 1024.0):.2f} Go"

    def _build_ui(self):
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(16, 14, 16, 14)
        vbox.setSpacing(10)

        lbl_title = QLabel("Exporter le projet avec ses médias (dossier autonome portable)", self)
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #90CDF4;")
        vbox.addWidget(lbl_title)

        lbl_desc = QLabel(
            "Copie tous les fichiers médias dans un sous-dossier « Medias/ » et génère un fichier .qst "
            "aux chemins relatifs portables. Le projet ouvert et la lecture en cours restent intacts.",
            self,
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 11px; color: #94A3B8;")
        vbox.addWidget(lbl_desc)

        # Dossier parent + nom du dossier autonome
        default_parent = self.model.get_projects_save_dir(ensure_exists=False)
        if not default_parent or not os.path.isdir(default_parent):
            default_parent = os.path.dirname(os.path.abspath(self.model.project_path)) if self.model.project_path else self.model.base_dir
        raw_stem = os.path.splitext(self.model.project_name or "Projet_QStack")[0]
        safe_stem = "".join(ch if (ch.isalnum() or ch in ("-", "_", " ")) else "_" for ch in raw_stem).strip() or "Projet_QStack"
        safe_stem = "_".join(safe_stem.split())

        form = QFormLayout()
        form.setSpacing(8)

        dest_row = QHBoxLayout()
        dest_row.setSpacing(6)
        self.ed_parent_dir = QLineEdit(default_parent, self)
        self.ed_parent_dir.textChanged.connect(self._update_preview_path)
        btn_browse = QPushButton("Parcourir...", self)
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_parent_dir)
        dest_row.addWidget(self.ed_parent_dir, 1)
        dest_row.addWidget(btn_browse)
        form.addRow("Dossier destination :", dest_row)

        self.ed_bundle_name = QLineEdit(f"{safe_stem}_Portable", self)
        self.ed_bundle_name.textChanged.connect(self._update_preview_path)
        form.addRow("Nom du dossier export :", self.ed_bundle_name)
        vbox.addLayout(form)

        self.lbl_target_preview = QLabel("", self)
        self.lbl_target_preview.setWordWrap(True)
        self.lbl_target_preview.setStyleSheet("font-size: 10px; color: #94A3B8; padding: 2px 4px;")
        vbox.addWidget(self.lbl_target_preview)

        self.chk_include_bin = QCheckBox(
            "Inclure aussi tous les médias du Média Bin (dont les fonds générés non encore placés)",
            self,
        )
        self.chk_include_bin.setChecked(True)
        self.chk_include_bin.toggled.connect(self._refresh_inventory)
        vbox.addWidget(self.chk_include_bin)

        # Résumé des médias détectés
        self.lbl_summary = QLabel("", self)
        self.lbl_summary.setStyleSheet(
            "background-color: #23262F; border: 1px solid rgba(144, 205, 244, 0.30); "
            "border-radius: 8px; padding: 8px 10px; color: #E2E8F0; font-weight: 600;"
        )
        self.lbl_summary.setWordWrap(True)
        vbox.addWidget(self.lbl_summary)

        # Liste des fichiers valides et/ou introuvables (Offline)
        self.list_report = QListWidget(self)
        self.list_report.setStyleSheet("""
            QListWidget {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
                padding: 4px;
                font-size: 11px;
            }
            QListWidget::item { padding: 4px 8px; border-radius: 5px; margin-bottom: 2px; }
        """)
        vbox.addWidget(self.list_report, 1)

        # Boutons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        btn_cancel = QPushButton("Annuler", self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)

        self.btn_export = QPushButton("Exporter le projet autonome", self)
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setStyleSheet("""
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
        self.btn_export.clicked.connect(self._run_export)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_export)
        vbox.addLayout(btn_row)
        self._update_preview_path()

    def _browse_parent_dir(self):
        start = self.ed_parent_dir.text().strip()
        if not start or not os.path.isdir(start):
            start = self.model.get_projects_save_dir(ensure_exists=False)
        chosen = QFileDialog.getExistingDirectory(self, "Choisir le dossier de destination pour l'export", start)
        if chosen:
            self.ed_parent_dir.setText(os.path.normpath(chosen))

    def _target_bundle_dir(self) -> str:
        parent = self.ed_parent_dir.text().strip() or self.model.get_projects_save_dir(ensure_exists=False)
        sub = self.ed_bundle_name.text().strip()
        if sub:
            safe_sub = "".join(ch if (ch.isalnum() or ch in ("-", "_", " ", ".")) else "_" for ch in sub).strip()
            if safe_sub:
                return os.path.normpath(os.path.join(parent, safe_sub))
        return os.path.normpath(parent)

    def _update_preview_path(self):
        bdir = self._target_bundle_dir()
        qname = self.model.project_name or "Projet_QStack.qst"
        if qname.lower().endswith(".json"):
            qname = os.path.splitext(qname)[0] + ".qst"
        self.lbl_target_preview.setText(f"Sortie : {os.path.join(bdir, qname)}   +   {os.path.join(bdir, 'Medias')}")

    def _refresh_inventory(self):
        rep = self.model.collect_referenced_media(include_media_bin=self.chk_include_bin.isChecked())
        found = rep["found"]
        missing = rep["missing"]
        size_txt = self._fmt_bytes(rep["total_size_bytes"])

        if missing:
            self.lbl_summary.setText(
                f"✓ {len(found)} média(s) valide(s) à copier ({size_txt})   •   "
                f"⚠ {len(missing)} fichier(s) introuvable(s) (Offline) — signalés ci-dessous sans bloquer l'export."
            )
            self.lbl_summary.setStyleSheet(
                "background-color: #362C1E; border: 1px solid rgba(251, 211, 141, 0.55); "
                "border-radius: 8px; padding: 8px 10px; color: #FDE68A; font-weight: 600;"
            )
        else:
            self.lbl_summary.setText(
                f"✓ {len(found)} média(s) valide(s) prêts à être copiés ({size_txt})   •   Aucun fichier manquant."
            )
            self.lbl_summary.setStyleSheet(
                "background-color: #1F322A; border: 1px solid rgba(104, 211, 145, 0.45); "
                "border-radius: 8px; padding: 8px 10px; color: #A7F3D0; font-weight: 600;"
            )

        self.list_report.clear()
        for m in missing:
            srcs = ", ".join(m["sources"][:3]) + (f" (+{len(m['sources']) - 3})" if len(m["sources"]) > 3 else "")
            it = QListWidgetItem(f"⚠ [OFFLINE] {m['name']}   —   {srcs}\n    {m['path']}")
            it.setForeground(QBrush(QColor("#FBD38D")))
            it.setBackground(QBrush(QColor(245, 158, 11, 32)))
            self.list_report.addItem(it)

        for f in found:
            srcs = ", ".join(f["sources"][:3]) + (f" (+{len(f['sources']) - 3})" if len(f["sources"]) > 3 else "")
            it = QListWidgetItem(f"✓ {f['name']} ({self._fmt_bytes(f['size_bytes'])})   —   {srcs}")
            it.setForeground(QBrush(QColor("#CBD5E1")))
            self.list_report.addItem(it)

        if not found and not missing:
            it = QListWidgetItem("Aucun fichier média référencé dans ce projet (seul le fichier .qst sera exporté).")
            it.setForeground(QBrush(QColor("#94A3B8")))
            self.list_report.addItem(it)

    def _run_export(self):
        target_dir = self._target_bundle_dir()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            self.export_result = self.model.export_portable_bundle(
                target_folder=target_dir,
                include_media_bin=self.chk_include_bin.isChecked(),
            )
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Erreur d'export", f"Impossible d'exporter le projet autonome :\n{exc}")
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

        self.accept()


# ==============================================================================
# DIALOGUE : HISTORIQUE DES ACTIONS (MENU ÉDITION & ACTION CART)
# ==============================================================================
class ActionHistoryDialog(QDialog):
    """Affiche la chronologie des modifications récentes (Annuler / Rétablir) et permet
    de revenir directement à une étape précise en mettant à jour le dirty flag."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle(f"Historique des actions — {QSTACK_APP_NAME}")
        self.resize(480, 440)
        self.setStyleSheet("""
            QDialog { background-color: #1B1D23; color: #F1F5F9; }
            QLabel { color: #F1F5F9; }
        """)
        self._build_ui()
        self.model.history_changed.connect(self._refresh)
        self._refresh()

    def _build_ui(self):
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(14, 12, 14, 14)
        vbox.setSpacing(10)

        lbl_t = QLabel("Historique des actions récentes", self)
        lbl_t.setStyleSheet("font-size: 14px; font-weight: 700; color: #90CDF4;")
        vbox.addWidget(lbl_t)

        lbl_sub = QLabel("Double-cliquez sur une étape ou cliquez sur « Revenir à cette étape » pour restaurer cet état.", self)
        lbl_sub.setStyleSheet("font-size: 11px; color: #94A3B8;")
        lbl_sub.setWordWrap(True)
        vbox.addWidget(lbl_sub)

        self.list_history = QListWidget(self)
        self.list_history.setStyleSheet("""
            QListWidget {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 10px;
                padding: 6px;
                font-size: 12px;
            }
            QListWidget::item {
                padding: 6px 10px;
                border-radius: 6px;
                margin-bottom: 2px;
            }
            QListWidget::item:selected {
                background-color: #2A4365;
                color: #EBF8FF;
                font-weight: 600;
            }
            QListWidget::item:hover:!selected {
                background-color: #2B2F3A;
            }
        """)
        self.list_history.itemDoubleClicked.connect(self._on_jump_selected)
        vbox.addWidget(self.list_history, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_undo = QPushButton("↩ Annuler", self)
        self.btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo.setToolTip("Annuler la dernière modification (Ctrl+Z)")
        self.btn_undo.clicked.connect(self.model.undo)

        self.btn_redo = QPushButton("↪ Rétablir", self)
        self.btn_redo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_redo.setToolTip("Rétablir l'action annulée (Ctrl+Y / Ctrl+Maj+Z)")
        self.btn_redo.clicked.connect(self.model.redo)

        row.addWidget(self.btn_undo)
        row.addWidget(self.btn_redo)
        row.addStretch()

        self.btn_jump = QPushButton("Revenir à cette étape", self)
        self.btn_jump.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_jump.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid #68D391;
                border-radius: 8px;
                padding: 5px 12px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #2A684B; }
        """)
        self.btn_jump.clicked.connect(self._on_jump_selected)
        row.addWidget(self.btn_jump)

        btn_close = QPushButton("Fermer", self)
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_close)
        vbox.addLayout(row)

    def _refresh(self, *_args):
        entries, cur_idx = self.model.get_history_entries()
        self.list_history.clear()
        for e in entries:
            idx = int(e["index"])
            ts = f"  [{e['ts']}]" if e.get("ts") else ""
            if e["kind"] == "current":
                prefix = "● "
                suffix = "   (État actuel)"
                fg = QColor("#A7F3D0")
            elif e["kind"] == "past":
                prefix = "   "
                suffix = ""
                fg = QColor("#E2E8F0")
            else:
                prefix = "↪ "
                suffix = "   (Annulé)"
                fg = QColor("#94A3B8")
            it = QListWidgetItem(f"{prefix}#{idx} — {e['label']}{ts}{suffix}")
            it.setForeground(QBrush(fg))
            it.setData(Qt.ItemDataRole.UserRole, idx)
            self.list_history.addItem(it)
        if 0 <= cur_idx < self.list_history.count():
            self.list_history.setCurrentRow(cur_idx)
            self.list_history.scrollToItem(self.list_history.item(cur_idx))
        self.btn_undo.setEnabled(self.model.can_undo())
        self.btn_redo.setEnabled(self.model.can_redo())

    def _on_jump_selected(self, *_args):
        it = self.list_history.currentItem()
        if it is None:
            return
        idx = it.data(Qt.ItemDataRole.UserRole)
        if isinstance(idx, int):
            self.model.jump_to_history_index(idx)
            self._refresh()

    def done(self, r: int):
        try:
            self.model.history_changed.disconnect(self._refresh)
        except Exception:
            pass
        super().done(r)


# ==============================================================================
# CURSEUR DE SCRUBBING FLUIDE (CLIC DIRECT + DRAG TEMPS RÉEL)
# ==============================================================================
class ScrubSlider(QSlider):
    """Curseur de lecture horizontal avec saut immédiat au clic et glissement fluide temps réel."""

    sig_scrub_started = pyqtSignal()
    sig_scrub_moved = pyqtSignal(int)
    sig_scrub_finished = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self._dragging = False
        self.setRange(0, 1000)
        self.setSingleStep(5)
        self.setPageStep(50)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _pos_to_val(self, x_pos: float) -> int:
        span = max(1, self.width() - 10)
        rel_x = max(0, min(span, int(round(x_pos - 5.0))))
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), rel_x, span, False)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._dragging = True
            val = self._pos_to_val(event.position().x())
            self.setValue(val)
            self.sig_scrub_started.emit()
            self.sig_scrub_moved.emit(val)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging and self.isEnabled():
            val = self._pos_to_val(event.position().x())
            if val != self.value():
                self.setValue(val)
            self.sig_scrub_moved.emit(val)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            val = self._pos_to_val(event.position().x())
            self.setValue(val)
            self.sig_scrub_finished.emit(val)
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ==============================================================================
# PANNEAU LÉGER "EN COURS" + MINI-LECTEUR DE TRANSPORT & FIN DE LECTURE
# ==============================================================================
class RunningStagePanel(QFrame):
    """Vue 'En cours' (onglet de la colonne droite) :
    - Mini-lecteur de transport & scrubbing en temps réel sur le média actif (Vidéo ou Audio)
    - Sélecteur direct du comportement en fin de lecture (Boucle / Cue suivante / Freeze)
    - Liste temps réel des Cues actives / en pause / figées au plateau (zéro rendu GPU redondant)."""

    sig_cue_clicked = pyqtSignal(int)

    def __init__(self, model: ProjectModel, engine: MediaEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self._last_sig = None
        self._preferred_cue_id: str = ""
        self._active_media_info: Optional[Dict[str, Any]] = None
        self._is_scrubbing: bool = False
        self._last_scrub_seek_ts: float = 0.0
        self._last_transport_state: Optional[tuple] = None

        self.setMinimumWidth(326)
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border: none;
            }
        """)
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(6, 6, 6, 6)
        vbox.setSpacing(5)

        self.lbl_blackout_pill = QLabel("NOIR VIDÉO ACTIF (Blackout)", self)
        self.lbl_blackout_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_blackout_pill.setFixedHeight(22)
        self.lbl_blackout_pill.setStyleSheet("""
            background-color: #632B30;
            color: #FFF5F5;
            border: 1px solid #FEB2B2;
            border-radius: 6px;
            font-size: 10px;
            font-weight: 700;
        """)
        self.lbl_blackout_pill.hide()
        vbox.addWidget(self.lbl_blackout_pill)

        # ------------------------------------------------------------------
        # MINI-LECTEUR DE TRANSPORT & COMPORTEMENT EN FIN DE LECTURE
        # ------------------------------------------------------------------
        self.transport_card = QFrame(self)
        self.transport_card.setObjectName("MiniTransportCard")
        self.transport_card.setMinimumHeight(114)
        self.transport_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.transport_card.setStyleSheet("""
            QFrame#MiniTransportCard {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.09);
                border-radius: 8px;
            }
            QFrame#MiniTransportCard QLabel {
                background: transparent;
                border: none;
            }
        """)
        tc_vbox = QVBoxLayout(self.transport_card)
        tc_vbox.setContentsMargins(8, 6, 8, 6)
        tc_vbox.setSpacing(4)

        # Ligne 1 : Icône type + Nom du média actif + Badge état + Temps écoulé / Durée totale
        row_hdr = QHBoxLayout()
        row_hdr.setContentsMargins(0, 0, 0, 0)
        row_hdr.setSpacing(5)

        self.lbl_media_icon = QLabel(self.transport_card)
        self.lbl_media_icon.setFixedSize(15, 15)
        self.lbl_media_icon.setPixmap(get_line_pixmap("video", "#64748B", 14, stroke=1.9))
        row_hdr.addWidget(self.lbl_media_icon)

        self.lbl_media_title = QLabel("Aucun média audio/vidéo actif", self.transport_card)
        self.lbl_media_title.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600;")
        self.lbl_media_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.lbl_media_title.setMinimumWidth(60)
        row_hdr.addWidget(self.lbl_media_title, 1)

        self.lbl_media_state = QLabel("", self.transport_card)
        self.lbl_media_state.setFixedHeight(16)
        self.lbl_media_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_media_state.hide()
        row_hdr.addWidget(self.lbl_media_state)

        self.lbl_media_time = QLabel("--:-- / --:--", self.transport_card)
        self.lbl_media_time.setStyleSheet(
            "color: #64748B; font-family: 'Consolas', 'Courier New', monospace; font-size: 10px; font-weight: 700;"
        )
        self.lbl_media_time.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row_hdr.addWidget(self.lbl_media_time)
        tc_vbox.addLayout(row_hdr)

        # Ligne 2 : Curseur de scrubbing fluide
        self.scrub_slider = ScrubSlider(self.transport_card)
        self.scrub_slider.setFixedHeight(16)
        self.scrub_slider.setToolTip("Glisser ou cliquer pour se déplacer en temps réel dans le média actif")
        self.scrub_slider.setStyleSheet("""
            QSlider::groove:horizontal {
                height: 4px;
                background: #2B2F3A;
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal {
                background: #90CDF4;
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal:disabled {
                background: #334155;
            }
            QSlider::handle:horizontal {
                background: #F1F5F9;
                border: 2px solid #90CDF4;
                width: 10px;
                height: 10px;
                margin: -5px 0;
                border-radius: 7px;
            }
            QSlider::handle:horizontal:hover {
                background: #FFFFFF;
                border-color: #BEE3F8;
            }
            QSlider::handle:horizontal:disabled {
                background: #475569;
                border-color: #334155;
            }
        """)
        self.scrub_slider.sig_scrub_started.connect(self._on_scrub_started)
        self.scrub_slider.sig_scrub_moved.connect(self._on_scrub_moved)
        self.scrub_slider.sig_scrub_finished.connect(self._on_scrub_finished)
        tc_vbox.addWidget(self.scrub_slider)

        # Ligne 3 : Transport (-5s, Lecture/Pause, +5s) + Sous-libellé (Audio / Layer vidéo)
        row_tr = QHBoxLayout()
        row_tr.setContentsMargins(0, 0, 0, 0)
        row_tr.setSpacing(4)

        skip_qss = """
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 6px;
                font-size: 10px;
                font-weight: 700;
                padding: 0px 4px;
            }
            QPushButton:hover:enabled {
                background-color: #353B48;
                border-color: rgba(144, 205, 244, 0.55);
                color: #FFFFFF;
            }
            QPushButton:pressed:enabled {
                background-color: #23262F;
            }
            QPushButton:disabled {
                background-color: #20232B;
                color: #475569;
                border-color: rgba(255, 255, 255, 0.05);
            }
        """

        self.btn_skip_back = QPushButton("−5s", self.transport_card)
        self.btn_skip_back.setFixedSize(38, 24)
        self.btn_skip_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_skip_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip_back.setToolTip("Reculer de 5 secondes sur le média actif")
        self.btn_skip_back.setStyleSheet(skip_qss)
        self.btn_skip_back.clicked.connect(lambda: self._on_skip(-5.0))
        row_tr.addWidget(self.btn_skip_back)

        self.btn_play_pause = QPushButton("", self.transport_card)
        self.btn_play_pause.setFixedSize(38, 24)
        self.btn_play_pause.setIconSize(QSize(14, 14))
        self.btn_play_pause.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_pause.setToolTip("Lecture / Pause sur le média actif")
        self.btn_play_pause.clicked.connect(self._on_play_pause_clicked)
        row_tr.addWidget(self.btn_play_pause)

        self.btn_skip_fwd = QPushButton("+5s", self.transport_card)
        self.btn_skip_fwd.setFixedSize(38, 24)
        self.btn_skip_fwd.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_skip_fwd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip_fwd.setToolTip("Avancer de 5 secondes sur le média actif")
        self.btn_skip_fwd.setStyleSheet(skip_qss)
        self.btn_skip_fwd.clicked.connect(lambda: self._on_skip(5.0))
        row_tr.addWidget(self.btn_skip_fwd)

        row_tr.addSpacing(4)
        self.lbl_media_sub = QLabel("", self.transport_card)
        self.lbl_media_sub.setStyleSheet("color: #64748B; font-size: 10px;")
        self.lbl_media_sub.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_media_sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row_tr.addWidget(self.lbl_media_sub, 1)
        tc_vbox.addLayout(row_tr)

        # Ligne 4 : Sélecteur exclusif de comportement en fin de lecture (Boucle / Cue suivante / Freeze)
        row_end = QHBoxLayout()
        row_end.setContentsMargins(0, 1, 0, 0)
        row_end.setSpacing(4)

        self.end_mode_group = QButtonGroup(self)
        self.end_mode_group.setExclusive(True)

        self.btn_end_loop = QPushButton(" Boucle", self.transport_card)
        self.btn_end_loop.setCheckable(True)
        self.btn_end_loop.setFixedHeight(23)
        self.btn_end_loop.setMinimumWidth(68)
        self.btn_end_loop.setIcon(get_line_icon("loop", "#A7F3D0", 12, stroke=1.9))
        self.btn_end_loop.setIconSize(QSize(12, 12))
        self.btn_end_loop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_end_loop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_end_loop.setToolTip("Boucle — Lecture en boucle continue (synchronisé avec la Cue et l'Inspecteur)")
        self.btn_end_loop.setStyleSheet("""
            QPushButton {
                background-color: #23262F;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                font-size: 10px;
                font-weight: 600;
                padding: 0px 4px;
            }
            QPushButton:hover:enabled {
                background-color: #2B2F3A;
                color: #E2E8F0;
            }
            QPushButton:checked:enabled {
                background-color: #22543D;
                color: #F0FFF4;
                border-color: #68D391;
                font-weight: 700;
            }
            QPushButton:disabled {
                background-color: #1F222A;
                color: #475569;
                border-color: rgba(255, 255, 255, 0.04);
            }
        """)
        self.btn_end_loop.clicked.connect(lambda: self._on_end_mode_clicked("loop"))

        self.btn_end_next = QPushButton(" Cue suivante", self.transport_card)
        self.btn_end_next.setCheckable(True)
        self.btn_end_next.setFixedHeight(23)
        self.btn_end_next.setMinimumWidth(98)
        self.btn_end_next.setIcon(get_line_icon("next_cue", "#90CDF4", 12, stroke=1.9))
        self.btn_end_next.setIconSize(QSize(12, 12))
        self.btn_end_next.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_end_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_end_next.setToolTip("Cue suivante (Follow) — Déclenche automatiquement la Cue suivante en fin de lecture")
        self.btn_end_next.setStyleSheet("""
            QPushButton {
                background-color: #23262F;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                font-size: 10px;
                font-weight: 600;
                padding: 0px 4px;
            }
            QPushButton:hover:enabled {
                background-color: #2B2F3A;
                color: #E2E8F0;
            }
            QPushButton:checked:enabled {
                background-color: #2A4365;
                color: #EBF8FF;
                border-color: #90CDF4;
                font-weight: 700;
            }
            QPushButton:disabled {
                background-color: #1F222A;
                color: #475569;
                border-color: rgba(255, 255, 255, 0.04);
            }
        """)
        self.btn_end_next.clicked.connect(lambda: self._on_end_mode_clicked("next"))

        self.btn_end_freeze = QPushButton(" Freeze", self.transport_card)
        self.btn_end_freeze.setCheckable(True)
        self.btn_end_freeze.setFixedHeight(23)
        self.btn_end_freeze.setMinimumWidth(68)
        self.btn_end_freeze.setIcon(get_line_icon("freeze", "#FBD38D", 12, stroke=1.9))
        self.btn_end_freeze.setIconSize(QSize(12, 12))
        self.btn_end_freeze.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_end_freeze.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_end_freeze.setToolTip("Freeze — Maintient la dernière image (vidéo) ou arrête sans relance (audio) en fin de lecture")
        self.btn_end_freeze.setStyleSheet("""
            QPushButton {
                background-color: #23262F;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                font-size: 10px;
                font-weight: 600;
                padding: 0px 4px;
            }
            QPushButton:hover:enabled {
                background-color: #2B2F3A;
                color: #E2E8F0;
            }
            QPushButton:checked:enabled {
                background-color: #5F4322;
                color: #FFFBEB;
                border-color: #FBD38D;
                font-weight: 700;
            }
            QPushButton:disabled {
                background-color: #1F222A;
                color: #475569;
                border-color: rgba(255, 255, 255, 0.04);
            }
        """)
        self.btn_end_freeze.clicked.connect(lambda: self._on_end_mode_clicked("freeze"))

        self.end_mode_group.addButton(self.btn_end_loop)
        self.end_mode_group.addButton(self.btn_end_next)
        self.end_mode_group.addButton(self.btn_end_freeze)

        row_end.addWidget(self.btn_end_loop, 9)
        row_end.addWidget(self.btn_end_next, 12)
        row_end.addWidget(self.btn_end_freeze, 9)
        tc_vbox.addLayout(row_end)

        vbox.addWidget(self.transport_card, 0)

        # Liste des Cues actives / en pause / figées au plateau (hauteur minimale garantissant la ligne d'état visible)
        self.list_active = QListWidget(self)
        self.list_active.setMinimumHeight(48)
        self.list_active.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.list_active.setIconSize(QSize(15, 15))
        self.list_active.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list_active.setToolTip("Cues actuellement actives, en pause ou figées au plateau — Cliquez pour cibler la Cue")
        self.list_active.setStyleSheet("""
            QListWidget {
                background-color: #1B1D23;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 4px;
                font-size: 11px;
            }
            QListWidget::item {
                padding: 5px 7px;
                border-radius: 6px;
                margin-bottom: 2px;
            }
            QListWidget::item:hover {
                background-color: #2B2F3A;
            }
        """)
        self.list_active.itemClicked.connect(self._on_item_clicked)
        vbox.addWidget(self.list_active, 1)

        # Rafraîchissement fluide du curseur de scrubbing (120 ms, inactif si onglet caché)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(120)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        self._poll_timer.start()

        self.model.cue_runtime_updated.connect(lambda _idx: self.refresh())
        self.model.cue_updated.connect(lambda _idx: self._sync_mini_player(force=True))
        self.model.project_loaded.connect(self.refresh)
        self.model.cues_reordered.connect(self.refresh)
        self.engine.sig_blackout_changed.connect(lambda _act: self.refresh())
        self.engine.sig_pause_state_changed.connect(lambda _p: self._sync_mini_player(force=True))
        self.engine.sig_playing_cue_changed.connect(lambda _st, _txt: self.refresh())
        self.refresh()

    @staticmethod
    def _fmt_mmss(seconds: float) -> str:
        s = max(0, int(round(float(seconds or 0.0))))
        hrs = s // 3600
        mins = (s % 3600) // 60
        secs = s % 60
        if hrs > 0:
            return f"{hrs:d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"

    def stop_timers(self):
        """Arrête proprement le timer du mini-lecteur lors de la fermeture de l'application."""
        if hasattr(self, "_poll_timer") and self._poll_timer is not None:
            try:
                self._poll_timer.stop()
            except Exception:
                pass

    def _on_poll_tick(self):
        if not self.isVisible():
            return
        self._sync_mini_player(force=False)

    def _on_item_clicked(self, item: QListWidgetItem):
        idx = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(idx, int) and 0 <= idx < len(self.model.cues):
            cue = self.model.cues[idx]
            if cue.cue_type in ("Audio", "Vidéo"):
                self._preferred_cue_id = cue.id
                self._sync_mini_player(force=True)
            self.sig_cue_clicked.emit(idx)

    def _on_scrub_started(self):
        self._is_scrubbing = True
        self._last_scrub_seek_ts = 0.0

    def _on_scrub_moved(self, slider_val: int):
        info = self._active_media_info
        if not info:
            return
        dur = float(info.get("duration") or 0.0)
        if dur <= 0.05:
            return
        target_sec = (max(0, min(1000, int(slider_val))) / 1000.0) * dur
        self.lbl_media_time.setText(f"{self._fmt_mmss(target_sec)} / {self._fmt_mmss(dur)}")
        now = time.monotonic()
        if (now - self._last_scrub_seek_ts) >= 0.06:
            self._last_scrub_seek_ts = now
            self.engine.seek_active_media(target_sec, preferred_cue_id=str(info.get("cue_id") or ""))

    def _on_scrub_finished(self, slider_val: int):
        info = self._active_media_info
        self._is_scrubbing = False
        if not info:
            return
        dur = float(info.get("duration") or 0.0)
        if dur > 0.05:
            target_sec = (max(0, min(1000, int(slider_val))) / 1000.0) * dur
            self.engine.seek_active_media(target_sec, preferred_cue_id=str(info.get("cue_id") or ""))
        self._sync_mini_player(force=True)

    def _on_skip(self, delta_sec: float):
        cid = str(self._active_media_info.get("cue_id") or "") if self._active_media_info else self._preferred_cue_id
        if self.engine.skip_active_media(delta_sec, preferred_cue_id=cid):
            self._sync_mini_player(force=True)

    def _on_play_pause_clicked(self):
        cid = str(self._active_media_info.get("cue_id") or "") if self._active_media_info else self._preferred_cue_id
        if self.engine.toggle_play_pause_active_media(preferred_cue_id=cid):
            self._sync_mini_player(force=True)
            self.refresh()

    def _on_end_mode_clicked(self, mode: str):
        cid = str(self._active_media_info.get("cue_id") or "") if self._active_media_info else self._preferred_cue_id
        if self.engine.set_active_media_end_mode(mode, preferred_cue_id=cid):
            self._sync_mini_player(force=True)
            self.refresh()

    def _set_mini_play_button_style(self, state: str, enabled: bool):
        if not enabled:
            self.btn_play_pause.setIcon(get_line_icon("play", "#475569", 13, stroke=1.9))
            self.btn_play_pause.setToolTip("Aucun média audio/vidéo en lecture")
            self.btn_play_pause.setStyleSheet("""
                QPushButton {
                    background-color: #20232B;
                    border: 1px solid rgba(255, 255, 255, 0.05);
                    border-radius: 6px;
                }
            """)
            return
        if state == "playing":
            self.btn_play_pause.setIcon(get_line_icon("pause", "#FFFBEB", 13, stroke=2.0))
            self.btn_play_pause.setToolTip("Mettre en pause la lecture active (P)")
            self.btn_play_pause.setStyleSheet("""
                QPushButton {
                    background-color: #5F4322;
                    border: 1px solid #FBD38D;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #72512A;
                    border-color: #FEEBC8;
                }
            """)
        else:
            self.btn_play_pause.setIcon(get_line_icon("play", "#F0FFF4", 13, stroke=2.0))
            self.btn_play_pause.setToolTip(
                "Relancer la lecture après Freeze" if state == "frozen" else "Reprendre la lecture (P)"
            )
            self.btn_play_pause.setStyleSheet("""
                QPushButton {
                    background-color: #22543D;
                    border: 1px solid #68D391;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #2A684B;
                    border-color: #9AE6B4;
                }
            """)

    def _sync_mini_player(self, force: bool = False):
        info = self.engine.get_active_media_info(preferred_cue_id=self._preferred_cue_id)
        self._active_media_info = info

        if info is None:
            self._preferred_cue_id = ""
            idle_sig = ("idle",)
            if not force and idle_sig == self._last_transport_state:
                return
            self._last_transport_state = idle_sig
            self.lbl_media_icon.setPixmap(get_line_pixmap("video", "#64748B", 14, stroke=1.9))
            self.lbl_media_title.setText("Aucun média audio/vidéo actif")
            self.lbl_media_title.setToolTip("")
            self.lbl_media_title.setStyleSheet("color: #64748B; font-size: 11px; font-weight: 600;")
            self.lbl_media_state.hide()
            self.lbl_media_time.setText("--:-- / --:--")
            self.lbl_media_time.setStyleSheet(
                "color: #64748B; font-family: 'Consolas', 'Courier New', monospace; font-size: 10px; font-weight: 700;"
            )
            self.lbl_media_sub.setText("")
            if not self._is_scrubbing:
                self.scrub_slider.blockSignals(True)
                self.scrub_slider.setValue(0)
                self.scrub_slider.setEnabled(False)
                self.scrub_slider.blockSignals(False)
            self.btn_skip_back.setEnabled(False)
            self.btn_play_pause.setEnabled(False)
            self.btn_skip_fwd.setEnabled(False)
            self._set_mini_play_button_style("idle", False)
            self.end_mode_group.setExclusive(False)
            for b in (self.btn_end_loop, self.btn_end_next, self.btn_end_freeze):
                b.blockSignals(True)
                b.setChecked(False)
                b.setEnabled(False)
                b.blockSignals(False)
            self.end_mode_group.setExclusive(True)
            return

        cid = str(info["cue_id"])
        mtype = str(info["media_type"])
        state = str(info["state"])
        pos = float(info["position"])
        dur = float(info["duration"])
        end_mode = str(info["end_mode"])
        can_seek = bool(info["can_seek"])
        cue_num = str(info["cue_num"])
        name = str(info["name"])
        lyr_name = str(info.get("layer_name") or "")

        state_sig = (cid, mtype, state, round(pos, 1), round(dur, 1), end_mode, can_seek, name, lyr_name)
        if not force and state_sig == self._last_transport_state:
            return
        self._last_transport_state = state_sig

        # Icône et couleur selon type Audio / Vidéo
        if mtype == "Audio":
            self.lbl_media_icon.setPixmap(get_line_pixmap("audio", "#A7F3D0", 14, stroke=1.9))
            sub_txt = "Audio"
        else:
            self.lbl_media_icon.setPixmap(get_line_pixmap("video", "#90CDF4", 14, stroke=1.9))
            short_lyr = lyr_name.split(":")[0].strip() if ":" in lyr_name else lyr_name
            sub_txt = f"Vidéo • {short_lyr}" if short_lyr else "Vidéo"

        full_title = f"Cue {cue_num} • {name}"
        fm = QFontMetrics(self.lbl_media_title.font())
        avail_w = max(85, self.lbl_media_title.width() - 4)
        self.lbl_media_title.setText(fm.elidedText(full_title, Qt.TextElideMode.ElideRight, avail_w))
        self.lbl_media_title.setToolTip(f"{full_title} ({info.get('file_name') or mtype})")
        self.lbl_media_title.setStyleSheet("color: #F1F5F9; font-size: 11px; font-weight: 700;")

        # Badge état compact (PAUSE / FREEZE)
        if state == "paused":
            self.lbl_media_state.setText("PAUSE")
            self.lbl_media_state.setStyleSheet(
                "background-color: #5F4322; color: #FDE68A; border: 1px solid #FBD38D; "
                "border-radius: 4px; padding: 0px 4px; font-size: 9px; font-weight: 700;"
            )
            self.lbl_media_state.show()
        elif state == "frozen":
            self.lbl_media_state.setText("FREEZE")
            self.lbl_media_state.setStyleSheet(
                "background-color: #3B3224; color: #FBD38D; border: 1px solid rgba(251, 211, 141, 0.7); "
                "border-radius: 4px; padding: 0px 4px; font-size: 9px; font-weight: 700;"
            )
            self.lbl_media_state.show()
        else:
            self.lbl_media_state.hide()

        self.lbl_media_sub.setText(sub_txt)

        if not self._is_scrubbing:
            dur_txt = self._fmt_mmss(dur) if dur > 0.05 else "--:--"
            self.lbl_media_time.setText(f"{self._fmt_mmss(pos)} / {dur_txt}")
            self.lbl_media_time.setStyleSheet(
                "color: #90CDF4; font-family: 'Consolas', 'Courier New', monospace; font-size: 10px; font-weight: 700;"
            )
            self.scrub_slider.blockSignals(True)
            self.scrub_slider.setEnabled(can_seek)
            if dur > 0.05:
                s_val = max(0, min(1000, int(round((pos / dur) * 1000.0))))
            else:
                s_val = 0
            self.scrub_slider.setValue(s_val)
            self.scrub_slider.blockSignals(False)

        self.btn_skip_back.setEnabled(can_seek)
        self.btn_skip_fwd.setEnabled(can_seek)
        self.btn_play_pause.setEnabled(True)
        self._set_mini_play_button_style(state, True)

        # Synchroniser les 3 boutons exclusifs de fin de lecture
        mode_map = {
            "loop": self.btn_end_loop,
            "next": self.btn_end_next,
            "freeze": self.btn_end_freeze,
        }
        self.end_mode_group.setExclusive(False)
        for key, btn in mode_map.items():
            btn.blockSignals(True)
            btn.setEnabled(True)
            btn.setChecked(key == end_mode)
            btn.blockSignals(False)
        self.end_mode_group.setExclusive(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._active_media_info is not None:
            self._sync_mini_player(force=True)

    def refresh(self):
        is_blackout = bool(getattr(self.engine, "_force_blackout", False))
        self.lbl_blackout_pill.setVisible(is_blackout)
        self._sync_mini_player(force=False)

        active_rows = []
        active_ids = set()
        for idx, cue in enumerate(self.model.cues):
            if cue.status in ("Active", "Paused", "Pre-Wait"):
                active_ids.add(cue.id)
                active_rows.append((idx, cue.num, cue.name, cue.cue_type, cue.status, round(cue.elapsed_time, 1), round(cue.duration, 1)))

        # Inclure également les vidéos figées en Freeze sur la sortie OpenGL
        for fz in self.engine.get_held_frozen_entries():
            if fz["cue_id"] not in active_ids:
                active_rows.append((fz["index"], fz["num"], fz["name"], "Vidéo", "Frozen", 0.0, 0.0))

        sig = (is_blackout, tuple(active_rows))
        if sig == self._last_sig:
            return
        self._last_sig = sig

        self.list_active.clear()
        if not active_rows:
            it = QListWidgetItem("Aucune Cue en lecture au plateau")
            it.setForeground(QBrush(QColor("#64748B")))
            it.setData(Qt.ItemDataRole.UserRole, -1)
            self.list_active.addItem(it)
            return

        ico_map = {
            "Audio": ("audio", "#A7F3D0"),
            "Vidéo": ("video", "#BBF7D0"),
            "Image": ("image", "#BAE6FD"),
            "Fade":  ("fade",  "#FDE68A"),
            "OSC":   ("osc",   "#FED7AA"),
            "OSC/Art-Net": ("osc", "#FED7AA"),
            "Wait":  ("wait",  "#DDD6FE"),
        }
        for idx, num, name, ctype, status, elapsed, dur in active_rows:
            ico_name, ico_col = ico_map.get(ctype, ("play", "#F1F5F9"))
            if status == "Paused":
                state_tag = "PAUSE"
                fg = "#FDE68A"
            elif status == "Frozen":
                state_tag = "FREEZE"
                fg = "#FBD38D"
            elif status == "Pre-Wait":
                state_tag = "WAIT"
                fg = "#DDD6FE"
            else:
                state_tag = f"{elapsed:.1f}s/{dur:.1f}s" if dur > 0 else f"{elapsed:.1f}s"
                fg = "#A7F3D0"
            item = QListWidgetItem(get_line_icon(ico_name, ico_col, 15, stroke=1.9), f"Cue {num} • {name}  [{state_tag}]")
            item.setForeground(QBrush(QColor(fg)))
            item.setData(Qt.ItemDataRole.UserRole, idx)
            self.list_active.addItem(item)


# ==============================================================================
# BANDEAU MODE SHOW : CUE EN COURS & NOTE DE RÉGIE EN GROS CARACTÈRES
# ==============================================================================
class ShowCueNoteBanner(QFrame):
    """Box dédiée sous la Cue List (visible automatiquement en mode Show, masquée en mode Édition) :
    - Bloc gauche : Infos clés de la Cue active (N°/Nom, badge Type, fichier/cible, enchaînement Stop/Follow, rappel Suivante)
    - Bloc droit principal : Note de régie de la Cue en jeu affichée en grande police haute lisibilité (18 pt)."""

    _TYPE_BADGE_STYLES = {
        "Audio":       ("#1E3A5F", "#BAE6FD", "rgba(144, 205, 244, 0.55)"),
        "Vidéo":       ("#1F4735", "#BBF7D0", "rgba(104, 211, 145, 0.55)"),
        "Image":       ("#1B3E52", "#BAE6FD", "rgba(125, 211, 252, 0.55)"),
        "Fade":        ("#4E3C1E", "#FDE68A", "rgba(251, 211, 141, 0.55)"),
        "OSC":         ("#532B2E", "#FEB2B2", "rgba(254, 178, 178, 0.55)"),
        "OSC/Art-Net": ("#532B2E", "#FEB2B2", "rgba(254, 178, 178, 0.55)"),
        "Wait":        ("#3B2D54", "#E9D5FF", "rgba(214, 188, 250, 0.55)"),
        "Macro":       ("#3B2654", "#FAF5FF", "rgba(214, 188, 250, 0.70)"),
    }

    def __init__(self, model: ProjectModel, engine: MediaEngine, parent=None):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self._last_sig = None

        self.setObjectName("ShowCueNoteBanner")
        self.setMinimumHeight(124)
        self.setMaximumHeight(176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet("""
            QFrame#ShowCueNoteBanner {
                background-color: #23262F;
                border: 1px solid rgba(144, 205, 244, 0.22);
                border-radius: 12px;
            }
            QLabel {
                background: transparent;
                border: none;
            }
        """)
        self._build_ui()
        self.refresh(force=True)

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 9, 10, 9)
        root.setSpacing(10)

        # ------------------------------------------------------------------
        # BLOC GAUCHE : INFOS DE BASE DE LA CUE ACTIVE + RAPPEL SUIVANTE
        # ------------------------------------------------------------------
        self.left_card = QFrame(self)
        self.left_card.setObjectName("ShowInfoCard")
        self.left_card.setMinimumWidth(315)
        self.left_card.setMaximumWidth(400)
        self.left_card.setStyleSheet("""
            QFrame#ShowInfoCard {
                background-color: #1D212B;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-left: 4px solid #64748B;
                border-radius: 9px;
            }
        """)
        lv = QVBoxLayout(self.left_card)
        lv.setContentsMargins(11, 8, 10, 8)
        lv.setSpacing(5)

        # Ligne 1 : Pastille statut + Badge Type + Badge Enchaînement (Stop / Follow)
        badges_row = QHBoxLayout()
        badges_row.setContentsMargins(0, 0, 0, 0)
        badges_row.setSpacing(6)

        self.lbl_status_pill = QLabel("⏹ EN ATTENTE", self.left_card)
        self.lbl_status_pill.setStyleSheet(
            "background-color: #2B2F3A; color: #94A3B8; border: 1px solid rgba(255, 255, 255, 0.12); "
            "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
        )
        badges_row.addWidget(self.lbl_status_pill)

        self.lbl_type_pill = QLabel("Standby", self.left_card)
        self.lbl_type_pill.setStyleSheet(
            "background-color: #252A36; color: #CBD5E1; border: 1px solid rgba(255, 255, 255, 0.10); "
            "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
        )
        badges_row.addWidget(self.lbl_type_pill)

        self.lbl_chain_pill = QLabel("Stop", self.left_card)
        self.lbl_chain_pill.setStyleSheet(
            "background-color: #252A36; color: #94A3B8; border: 1px solid rgba(255, 255, 255, 0.08); "
            "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 600;"
        )
        badges_row.addWidget(self.lbl_chain_pill)
        badges_row.addStretch()
        lv.addLayout(badges_row)

        # Ligne 2 : Numéro et Nom de la Cue active
        self.lbl_cue_title = QLabel("Aucune Cue en lecture", self.left_card)
        self.lbl_cue_title.setStyleSheet("color: #94A3B8; font-size: 14px; font-weight: 700;")
        lv.addWidget(self.lbl_cue_title)

        # Ligne 3 : Nom du fichier / cible
        self.lbl_cue_target = QLabel("En attente de GO (Espace)", self.left_card)
        self.lbl_cue_target.setStyleSheet("color: #CBD5E1; font-size: 11px; font-weight: 500;")
        lv.addWidget(self.lbl_cue_target)

        lv.addStretch(1)

        # Ligne 4 : Rappel de la Cue suivante prête ("Suivante : #...")
        self.lbl_next_reminder = QLabel("Suivante : —", self.left_card)
        self.lbl_next_reminder.setStyleSheet(
            "background-color: #202938; color: #90CDF4; border: 1px solid rgba(144, 205, 244, 0.25); "
            "border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )
        lv.addWidget(self.lbl_next_reminder)

        root.addWidget(self.left_card, 0)

        # ------------------------------------------------------------------
        # BLOC DROIT PRINCIPAL : NOTE DE RÉGIE EN GROS CARACTÈRES (18 PT)
        # ------------------------------------------------------------------
        self.right_card = QFrame(self)
        self.right_card.setObjectName("ShowNoteCard")
        self.right_card.setStyleSheet("""
            QFrame#ShowNoteCard {
                background-color: #181B22;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 9px;
            }
        """)
        rv = QVBoxLayout(self.right_card)
        rv.setContentsMargins(14, 7, 14, 8)
        rv.setSpacing(4)

        self.lbl_note_hdr = QLabel("📝 NOTE DE RÉGIE", self.right_card)
        self.lbl_note_hdr.setStyleSheet(
            "color: #64748B; font-size: 10px; font-weight: 700; letter-spacing: 0.9px;"
        )
        rv.addWidget(self.lbl_note_hdr)

        self.note_scroll = QScrollArea(self.right_card)
        self.note_scroll.setWidgetResizable(True)
        self.note_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.note_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.note_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.note_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.lbl_note_body = QLabel("Aucune note de régie", self.note_scroll)
        self.lbl_note_body.setWordWrap(True)
        self.lbl_note_body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_note_body.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.lbl_note_body.setStyleSheet(
            "color: #64748B; font-size: 14pt; font-style: italic; font-weight: 500; background: transparent;"
        )
        self.note_scroll.setWidget(self.lbl_note_body)
        rv.addWidget(self.note_scroll, 1)

        root.addWidget(self.right_card, 1)

    def _resolve_next_cue(self, active_cue: Optional[Cue]) -> Optional[Cue]:
        """Détermine la prochaine Cue jouable prête pour le prochain GO (en ignorant les Chapitres)."""
        if not self.model.cues:
            return None
        sel_idx = self.model.selected_index
        p_sel_idx = self.model.find_next_playable_index(max(0, sel_idx), inclusive=True)
        sel = self.model.cues[p_sel_idx] if 0 <= p_sel_idx < len(self.model.cues) else None
        if active_cue is None:
            return sel
        if sel is not None and sel is not active_cue:
            return sel
        idx = self.model.get_index_of_cue(active_cue)
        nxt_idx = self.model.find_next_playable_index(idx, inclusive=False)
        if 0 <= nxt_idx < len(self.model.cues):
            return self.model.cues[nxt_idx]
        return None

    @staticmethod
    def _elide_text(label: QLabel, raw: str, fallback_w: int = 260) -> str:
        w = label.width() if label.width() > 30 else fallback_w
        fm = QFontMetrics(label.font())
        return fm.elidedText(raw, Qt.TextElideMode.ElideRight, max(40, w - 6))

    def refresh(self, force: bool = False):
        """Met à jour instantanément les infos de la Cue active, le rappel Suivante et la Note de régie en gros."""
        active_cue = self.engine.get_primary_active_cue() if self.engine is not None else None
        next_cue = self._resolve_next_cue(active_cue)

        if active_cue is not None:
            status = "Paused" if (self.engine._is_paused or active_cue.status == "Paused") else active_cue.status
            act_sig = (
                active_cue.id,
                str(active_cue.num),
                active_cue.name,
                active_cue.cue_type,
                active_cue.display_target(),
                active_cue.next_action,
                status,
                (getattr(active_cue, "notes", "") or "").strip(),
            )
        else:
            status = "Idle"
            act_sig = None

        next_sig = (next_cue.id, str(next_cue.num), next_cue.name) if next_cue is not None else None
        sig = (act_sig, next_sig)
        if not force and sig == self._last_sig:
            return
        self._last_sig = sig

        # 1. Rappel de la Cue suivante prête ("Suivante : #...")
        if next_cue is not None:
            next_full = f"Suivante : #{next_cue.num} — {next_cue.name}"
            self.lbl_next_reminder.setText(self._elide_text(self.lbl_next_reminder, next_full, fallback_w=320))
            self.lbl_next_reminder.setToolTip(next_full)
            self.lbl_next_reminder.setStyleSheet(
                "background-color: #202938; color: #90CDF4; border: 1px solid rgba(144, 205, 244, 0.30); "
                "border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.lbl_next_reminder.setText("Suivante : Fin de conduite")
            self.lbl_next_reminder.setToolTip("")
            self.lbl_next_reminder.setStyleSheet(
                "background-color: #1B1E26; color: #64748B; border: 1px solid rgba(255, 255, 255, 0.06); "
                "border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 500;"
            )

        # 2. État inactif (Standby / Stop / PANIC)
        if active_cue is None:
            self.left_card.setStyleSheet("""
                QFrame#ShowInfoCard {
                    background-color: #1D212B;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-left: 4px solid #64748B;
                    border-radius: 9px;
                }
            """)
            self.lbl_status_pill.setText("⏹ EN ATTENTE")
            self.lbl_status_pill.setStyleSheet(
                "background-color: #2B2F3A; color: #94A3B8; border: 1px solid rgba(255, 255, 255, 0.12); "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
            )
            self.lbl_type_pill.setText("Standby")
            self.lbl_type_pill.setStyleSheet(
                "background-color: #252A36; color: #94A3B8; border: 1px solid rgba(255, 255, 255, 0.08); "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 600;"
            )
            self.lbl_chain_pill.setText("—")
            self.lbl_chain_pill.setStyleSheet(
                "background-color: #252A36; color: #64748B; border: 1px solid rgba(255, 255, 255, 0.06); "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 600;"
            )
            self.lbl_cue_title.setText("Aucune Cue en lecture")
            self.lbl_cue_title.setToolTip("")
            self.lbl_cue_title.setStyleSheet("color: #94A3B8; font-size: 14px; font-weight: 700;")
            self.lbl_cue_target.setText("Appuyez sur GO (Espace) pour lancer la conduite")
            self.lbl_cue_target.setToolTip("")
            self.lbl_cue_target.setStyleSheet("color: #64748B; font-size: 11px; font-weight: 500;")
            self._set_note_display("")
            return

        # 3. Cue active en lecture / pause / pré-wait
        if status == "Paused":
            accent = "#FBD38D"
            self.lbl_status_pill.setText("⏸ PAUSE")
            self.lbl_status_pill.setStyleSheet(
                "background-color: #5F4322; color: #FFFBEB; border: 1px solid #FBD38D; "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
            )
        elif status == "Pre-Wait":
            accent = "#FDE68A"
            self.lbl_status_pill.setText("⏳ PRÉ-WAIT")
            self.lbl_status_pill.setStyleSheet(
                "background-color: #4D381B; color: #FEF3C7; border: 1px solid #FDE68A; "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
            )
        else:
            accent = "#68D391"
            self.lbl_status_pill.setText("▶ EN COURS")
            self.lbl_status_pill.setStyleSheet(
                "background-color: #22543D; color: #F0FFF4; border: 1px solid #68D391; "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
            )

        self.left_card.setStyleSheet(f"""
            QFrame#ShowInfoCard {{
                background-color: #1D212B;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-left: 4px solid {accent};
                border-radius: 9px;
            }}
        """)

        t_bg, t_fg, t_bd = self._TYPE_BADGE_STYLES.get(
            active_cue.cue_type, ("#252A36", "#E2E8F0", "rgba(255, 255, 255, 0.16)")
        )
        self.lbl_type_pill.setText(active_cue.display_type())
        self.lbl_type_pill.setStyleSheet(
            f"background-color: {t_bg}; color: {t_fg}; border: 1px solid {t_bd}; "
            f"border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
        )

        chain_raw = active_cue.next_action or "Stop"
        if chain_raw == "Follow":
            chain_txt = "Follow ➔"
            c_style = (
                "background-color: #233B34; color: #A7F3D0; border: 1px solid rgba(104, 211, 145, 0.40); "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
            )
        elif chain_raw in ("Auto-Continue", "Continue"):
            chain_txt = f"{chain_raw} ↓"
            c_style = (
                "background-color: #26354D; color: #BAE6FD; border: 1px solid rgba(144, 205, 244, 0.40); "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
            )
        else:
            chain_txt = "Stop"
            c_style = (
                "background-color: #2B2F3A; color: #CBD5E1; border: 1px solid rgba(255, 255, 255, 0.12); "
                "border-radius: 5px; padding: 1px 7px; font-size: 10px; font-weight: 600;"
            )
        self.lbl_chain_pill.setText(chain_txt)
        self.lbl_chain_pill.setStyleSheet(c_style)

        title_full = f"#{active_cue.num}  {active_cue.name}"
        self.lbl_cue_title.setText(self._elide_text(self.lbl_cue_title, title_full, fallback_w=320))
        self.lbl_cue_title.setToolTip(title_full)
        self.lbl_cue_title.setStyleSheet("color: #F8FAFC; font-size: 14px; font-weight: 700;")

        target_full = active_cue.display_target()
        self.lbl_cue_target.setText(self._elide_text(self.lbl_cue_target, target_full, fallback_w=320))
        self.lbl_cue_target.setToolTip(target_full)
        self.lbl_cue_target.setStyleSheet("color: #CBD5E1; font-size: 11px; font-weight: 500;")

        # 4. Note de régie en gros caractères (18 pt, fort contraste)
        self._set_note_display((getattr(active_cue, "notes", "") or "").strip())

    def _set_note_display(self, note_text: str):
        if note_text:
            self.right_card.setStyleSheet("""
                QFrame#ShowNoteCard {
                    background-color: #1A1E27;
                    border: 1px solid rgba(251, 211, 141, 0.42);
                    border-radius: 9px;
                }
            """)
            self.lbl_note_hdr.setStyleSheet(
                "color: #FBD38D; font-size: 10px; font-weight: 700; letter-spacing: 0.9px;"
            )
            self.lbl_note_body.setText(note_text)
            self.lbl_note_body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.lbl_note_body.setStyleSheet(
                "color: #FFFBEB; font-size: 18pt; font-weight: 700; background: transparent;"
            )
        else:
            self.right_card.setStyleSheet("""
                QFrame#ShowNoteCard {
                    background-color: #181B22;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 9px;
                }
            """)
            self.lbl_note_hdr.setStyleSheet(
                "color: #64748B; font-size: 10px; font-weight: 700; letter-spacing: 0.9px;"
            )
            self.lbl_note_body.setText("Aucune note de régie")
            self.lbl_note_body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.lbl_note_body.setStyleSheet(
                "color: #64748B; font-size: 14pt; font-style: italic; font-weight: 500; background: transparent;"
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh(force=True)


class NetworkSendCard(QFrame):
    """Carte modulaire d'un envoi réseau/contrôle (OSC UDP, Art-Net DMX ou MIDI Out)
    empilable à la demande dans l'onglet Réseau de l'Inspecteur."""

    sig_changed = pyqtSignal(dict)
    sig_test_requested = pyqtSignal(dict)
    sig_duplicate_requested = pyqtSignal(str)
    sig_delete_requested = pyqtSignal(str)

    def __init__(self, send_cfg: Dict[str, Any], parent=None):
        super().__init__(parent)
        self._cfg = dict(send_cfg)
        self.send_id = str(self._cfg.get("id") or "")
        self.protocol = str(self._cfg.get("protocol") or "OSC")
        self._updating = False

        proto_styles = {
            "OSC":     ("#16324A", "#7DD3FC", "rgba(125, 211, 252, 0.40)", "📡 OSC UDP"),
            "Art-Net": ("#423018", "#FBD38D", "rgba(251, 211, 141, 0.42)", "💡 ART-NET DMX"),
            "MIDI":    ("#34244A", "#D6BCFA", "rgba(214, 188, 250, 0.42)", "🎹 MIDI OUT"),
        }
        badge_bg, badge_fg, border_rgba, badge_txt = proto_styles.get(self.protocol, proto_styles["OSC"])

        self.setObjectName("NetworkSendCard")
        self.setStyleSheet(f"""
            QFrame#NetworkSendCard {{
                background-color: #1D212B;
                border: 1px solid {border_rgba};
                border-radius: 9px;
            }}
            QFrame#NetworkSendCard QLabel {{
                background: transparent;
                border: none;
                color: #CBD5E1;
                font-size: 10px;
            }}
        """)

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(8, 6, 8, 7)
        vbox.setSpacing(5)

        # Barre supérieure de carte : [Actif] [Badge Protocole] ... [▶ Test] [⧉ Dupliquer] [✕ Supprimer]
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(4)

        self.chk_enabled = QCheckBox("", self)
        self.chk_enabled.setChecked(bool(self._cfg.get("enabled", True)))
        self.chk_enabled.setToolTip("Activer / désactiver cet envoi au déclenchement de la Cue")
        self.chk_enabled.toggled.connect(self._emit_updated)
        hdr.addWidget(self.chk_enabled)

        lbl_badge = QLabel(badge_txt, self)
        lbl_badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_fg}; border: 1px solid {border_rgba}; "
            f"border-radius: 5px; padding: 1px 7px; font-size: 9px; font-weight: 800;"
        )
        hdr.addWidget(lbl_badge)
        hdr.addStretch()

        btn_qss = """
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 5px;
                font-size: 10px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover { background-color: #363C4D; border-color: #90CDF4; }
        """
        btn_test = QPushButton("▶", self)
        btn_test.setFixedSize(24, 22)
        btn_test.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_test.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_test.setToolTip("Tester immédiatement cet envoi")
        btn_test.setStyleSheet(btn_qss)
        btn_test.clicked.connect(lambda: self.sig_test_requested.emit(self.current_config()))
        hdr.addWidget(btn_test)

        btn_dup = QPushButton("⧉", self)
        btn_dup.setFixedSize(24, 22)
        btn_dup.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_dup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_dup.setToolTip("Dupliquer cet envoi")
        btn_dup.setStyleSheet(btn_qss)
        btn_dup.clicked.connect(lambda: self.sig_duplicate_requested.emit(self.send_id))
        hdr.addWidget(btn_dup)

        btn_del = QPushButton("✕", self)
        btn_del.setFixedSize(24, 22)
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_del.setToolTip("Supprimer cet envoi")
        btn_del.setStyleSheet("""
            QPushButton {
                background-color: #3B2327;
                color: #FEB2B2;
                border: 1px solid rgba(254, 178, 178, 0.30);
                border-radius: 5px;
                font-size: 10px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover { background-color: #632B30; color: #FFFFFF; border-color: #FEB2B2; }
        """)
        btn_del.clicked.connect(lambda: self.sig_delete_requested.emit(self.send_id))
        hdr.addWidget(btn_del)
        vbox.addLayout(hdr)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)

        if self.protocol == "OSC":
            grid.addWidget(QLabel("IP / Port :"), 0, 0)
            r0 = QHBoxLayout()
            r0.setSpacing(4)
            self.ed_ip = QLineEdit(str(self._cfg.get("ip") or "127.0.0.1"), self)
            self.ed_ip.setPlaceholderText("127.0.0.1")
            self.ed_ip.textEdited.connect(self._emit_updated)
            self.sp_port = QSpinBox(self)
            self.sp_port.setRange(1, 65535)
            self.sp_port.setValue(max(1, min(65535, int(self._cfg.get("port", 53000) or 53000))))
            self.sp_port.valueChanged.connect(self._emit_updated)
            r0.addWidget(self.ed_ip, 2)
            r0.addWidget(self.sp_port, 1)
            grid.addLayout(r0, 0, 1)

            grid.addWidget(QLabel("Adresse :"), 1, 0)
            r1 = QHBoxLayout()
            r1.setSpacing(4)
            self.ed_addr = QLineEdit(str(self._cfg.get("address") or "/osc/cue/1/start"), self)
            self.ed_addr.setPlaceholderText("/eos/cue/1/fire")
            self.ed_addr.textEdited.connect(self._emit_updated)
            self.ed_val = QLineEdit(str(self._cfg.get("value") or ""), self)
            self.ed_val.setPlaceholderText("Val (1)")
            self.ed_val.setFixedWidth(56)
            self.ed_val.setToolTip("Argument OSC optionnel (ex. 1, 0.5, texte — défaut : 1)")
            self.ed_val.textEdited.connect(self._emit_updated)
            r1.addWidget(self.ed_addr, 1)
            r1.addWidget(self.ed_val)
            grid.addLayout(r1, 1, 1)

        elif self.protocol == "Art-Net":
            grid.addWidget(QLabel("IP / Univ :"), 0, 0)
            r0 = QHBoxLayout()
            r0.setSpacing(4)
            self.ed_ip = QLineEdit(str(self._cfg.get("ip") or "127.0.0.1"), self)
            self.ed_ip.setPlaceholderText("127.0.0.1")
            self.ed_ip.textEdited.connect(self._emit_updated)
            self.sp_univ = QSpinBox(self)
            self.sp_univ.setRange(0, 15)
            self.sp_univ.setPrefix("U")
            self.sp_univ.setValue(max(0, min(15, int(self._cfg.get("universe", 0) or 0))))
            self.sp_univ.valueChanged.connect(self._emit_updated)
            self.sp_chan = QSpinBox(self)
            self.sp_chan.setRange(1, 512)
            self.sp_chan.setPrefix("Ch ")
            self.sp_chan.setValue(max(1, min(512, int(self._cfg.get("channel", 1) or 1))))
            self.sp_chan.valueChanged.connect(self._emit_updated)
            r0.addWidget(self.ed_ip, 2)
            r0.addWidget(self.sp_univ, 1)
            r0.addWidget(self.sp_chan, 1)
            grid.addLayout(r0, 0, 1)

            grid.addWidget(QLabel("Valeur :"), 1, 0)
            r1 = QHBoxLayout()
            r1.setSpacing(4)
            init_val = max(0, min(255, int(self._cfg.get("value", 255) if self._cfg.get("value") is not None else 255)))
            self.sl_val = QSlider(Qt.Orientation.Horizontal, self)
            self.sl_val.setRange(0, 255)
            self.sl_val.setValue(init_val)
            self.sp_val = QSpinBox(self)
            self.sp_val.setRange(0, 255)
            self.sp_val.setValue(init_val)
            self.sl_val.valueChanged.connect(self.sp_val.setValue)
            self.sp_val.valueChanged.connect(self.sl_val.setValue)
            self.sp_val.valueChanged.connect(self._emit_updated)
            r1.addWidget(self.sl_val, 1)
            r1.addWidget(self.sp_val)
            grid.addLayout(r1, 1, 1)

            self.chk_fade = QCheckBox("Fondu DMX progressif (sur Cue Fade)", self)
            self.chk_fade.setChecked(bool(self._cfg.get("fade_enabled", False)))
            self.chk_fade.toggled.connect(self._emit_updated)
            grid.addWidget(self.chk_fade, 2, 0, 1, 2)

        else:  # MIDI
            grid.addWidget(QLabel("Port MIDI :"), 0, 0)
            r0 = QHBoxLayout()
            r0.setSpacing(4)
            self.cb_device = QComboBox(self)
            self._populate_midi_devices(str(self._cfg.get("device") or ""))
            self.cb_device.currentTextChanged.connect(self._emit_updated)
            btn_ref = QPushButton("↻", self)
            btn_ref.setFixedSize(24, 24)
            btn_ref.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn_ref.setToolTip("Actualiser les ports MIDI Out")
            btn_ref.clicked.connect(lambda: self._populate_midi_devices(self.cb_device.currentText()))
            r0.addWidget(self.cb_device, 1)
            r0.addWidget(btn_ref)
            grid.addLayout(r0, 0, 1)

            grid.addWidget(QLabel("Msg / Ch :"), 1, 0)
            r1 = QHBoxLayout()
            r1.setSpacing(4)
            self.cb_mtype = QComboBox(self)
            self.cb_mtype.addItems(["Note", "CC", "PC"])
            mtype = str(self._cfg.get("msg_type") or "Note")
            self.cb_mtype.setCurrentText(mtype if mtype in ("Note", "CC", "PC") else "Note")
            self.cb_mtype.currentTextChanged.connect(self._on_midi_type_changed)
            self.sp_mchan = QSpinBox(self)
            self.sp_mchan.setRange(1, 16)
            self.sp_mchan.setPrefix("Ch ")
            self.sp_mchan.setValue(max(1, min(16, int(self._cfg.get("channel", 1) or 1))))
            self.sp_mchan.valueChanged.connect(self._emit_updated)
            self.sp_mnum = QSpinBox(self)
            self.sp_mnum.setRange(0, 127)
            self.sp_mnum.setPrefix("#")
            self.sp_mnum.setValue(max(0, min(127, int(self._cfg.get("number", 60) if self._cfg.get("number") is not None else 60))))
            self.sp_mnum.valueChanged.connect(self._emit_updated)
            self.sp_mval = QSpinBox(self)
            self.sp_mval.setRange(0, 127)
            self.sp_mval.setPrefix("V ")
            self.sp_mval.setValue(max(0, min(127, int(self._cfg.get("value", 127) if self._cfg.get("value") is not None else 127))))
            self.sp_mval.setEnabled(self.cb_mtype.currentText() != "PC")
            self.sp_mval.valueChanged.connect(self._emit_updated)
            r1.addWidget(self.cb_mtype)
            r1.addWidget(self.sp_mchan)
            r1.addWidget(self.sp_mnum)
            r1.addWidget(self.sp_mval)
            grid.addLayout(r1, 1, 1)

        vbox.addLayout(grid)

    def _populate_midi_devices(self, selected: str = ""):
        self.cb_device.blockSignals(True)
        self.cb_device.clear()
        self.cb_device.addItem("(Par défaut)")
        for _idx, name in MidiOutputEngine.list_output_devices():
            if self.cb_device.findText(name) < 0:
                self.cb_device.addItem(name)
        if selected and selected != "(Par défaut)":
            if self.cb_device.findText(selected) < 0:
                self.cb_device.addItem(selected)
            self.cb_device.setCurrentText(selected)
        else:
            self.cb_device.setCurrentIndex(0)
        self.cb_device.blockSignals(False)

    def _on_midi_type_changed(self, text: str):
        self.sp_mval.setEnabled(text != "PC")
        self._emit_updated()

    def current_config(self) -> Dict[str, Any]:
        if self.protocol == "OSC":
            return Cue.make_network_send(
                "OSC",
                id=self.send_id,
                enabled=self.chk_enabled.isChecked(),
                ip=self.ed_ip.text().strip() or "127.0.0.1",
                port=self.sp_port.value(),
                address=self.ed_addr.text().strip() or "/osc/cue/1/start",
                value=self.ed_val.text().strip(),
            )
        if self.protocol == "Art-Net":
            return Cue.make_network_send(
                "Art-Net",
                id=self.send_id,
                enabled=self.chk_enabled.isChecked(),
                ip=self.ed_ip.text().strip() or "127.0.0.1",
                universe=self.sp_univ.value(),
                channel=self.sp_chan.value(),
                value=self.sp_val.value(),
                fade_enabled=self.chk_fade.isChecked(),
            )
        dev_txt = self.cb_device.currentText().strip()
        return Cue.make_network_send(
            "MIDI",
            id=self.send_id,
            enabled=self.chk_enabled.isChecked(),
            device="" if dev_txt == "(Par défaut)" else dev_txt,
            msg_type=self.cb_mtype.currentText(),
            channel=self.sp_mchan.value(),
            number=self.sp_mnum.value(),
            value=self.sp_mval.value(),
        )

    def _emit_updated(self, *_args):
        if not self._updating:
            self.sig_changed.emit(self.current_config())


def _build_dark_pastel_palette(
    bg_window: str = "#1B1D23",
    bg_panel: str = "#23262F",
    bg_input: str = "#2B2F3A",
) -> QPalette:
    """Construit une QPalette sombre ardoise globale pour QApplication afin d'éliminer tout fond blanc natif Windows."""
    pal = QPalette()
    c_win = QColor(bg_window)
    c_panel = QColor(bg_panel)
    c_input = QColor(bg_input)
    c_text = QColor("#F1F5F9")
    c_muted = QColor("#94A3B8")
    c_dis = QColor("#64748B")
    c_hi = QColor("#2A4365")
    c_hi_txt = QColor("#EBF8FF")

    for grp in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        pal.setColor(grp, QPalette.ColorRole.Window, c_win)
        pal.setColor(grp, QPalette.ColorRole.WindowText, c_text)
        pal.setColor(grp, QPalette.ColorRole.Base, c_input)
        pal.setColor(grp, QPalette.ColorRole.AlternateBase, c_panel)
        pal.setColor(grp, QPalette.ColorRole.ToolTipBase, c_panel)
        pal.setColor(grp, QPalette.ColorRole.ToolTipText, c_text)
        pal.setColor(grp, QPalette.ColorRole.Text, c_text)
        pal.setColor(grp, QPalette.ColorRole.Button, c_input)
        pal.setColor(grp, QPalette.ColorRole.ButtonText, c_text)
        pal.setColor(grp, QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
        pal.setColor(grp, QPalette.ColorRole.Highlight, c_hi)
        pal.setColor(grp, QPalette.ColorRole.HighlightedText, c_hi_txt)
        pal.setColor(grp, QPalette.ColorRole.Light, QColor("#363C4D"))
        pal.setColor(grp, QPalette.ColorRole.Midlight, c_input)
        pal.setColor(grp, QPalette.ColorRole.Mid, c_panel)
        pal.setColor(grp, QPalette.ColorRole.Dark, QColor("#14161B"))
        pal.setColor(grp, QPalette.ColorRole.Shadow, QColor("#0E1014"))
        if hasattr(QPalette.ColorRole, "PlaceholderText"):
            pal.setColor(grp, QPalette.ColorRole.PlaceholderText, c_muted)

    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Window, c_win)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, c_dis)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, c_panel)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.AlternateBase, c_win)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, c_dis)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, c_panel)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, c_dis)
    return pal


def _build_light_palette() -> QPalette:
    """Construit une QPalette lumineuse cohérente lorsque le thème Clair est sélectionné."""
    pal = QPalette()
    c_win = QColor("#F1F5F9")
    c_base = QColor("#FFFFFF")
    c_alt = QColor("#E2E8F0")
    c_text = QColor("#0F172A")
    c_hi = QColor("#2563EB")
    c_hi_txt = QColor("#FFFFFF")
    for grp in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        pal.setColor(grp, QPalette.ColorRole.Window, c_win)
        pal.setColor(grp, QPalette.ColorRole.WindowText, c_text)
        pal.setColor(grp, QPalette.ColorRole.Base, c_base)
        pal.setColor(grp, QPalette.ColorRole.AlternateBase, c_alt)
        pal.setColor(grp, QPalette.ColorRole.ToolTipBase, c_base)
        pal.setColor(grp, QPalette.ColorRole.ToolTipText, c_text)
        pal.setColor(grp, QPalette.ColorRole.Text, c_text)
        pal.setColor(grp, QPalette.ColorRole.Button, c_alt)
        pal.setColor(grp, QPalette.ColorRole.ButtonText, c_text)
        pal.setColor(grp, QPalette.ColorRole.Highlight, c_hi)
        pal.setColor(grp, QPalette.ColorRole.HighlightedText, c_hi_txt)
    return pal


def _repolish_widget_tree(widget: Optional[QWidget]):
    """Force le recalcul immédiat des règles QSS et de la QPalette après reparentation d'un QDockWidget."""
    if widget is None:
        return
    try:
        st = widget.style()
        if st is not None:
            st.unpolish(widget)
            st.polish(widget)
        for child in widget.findChildren(QWidget):
            if isinstance(
                child,
                (
                    QLineEdit,
                    QComboBox,
                    QSpinBox,
                    QDoubleSpinBox,
                    QTabWidget,
                    QTabBar,
                    QScrollArea,
                    QFrame,
                    QCheckBox,
                    QPushButton,
                ),
            ):
                cst = child.style()
                if cst is not None:
                    cst.unpolish(child)
                    cst.polish(child)
                child.update()
        widget.update()
    except Exception:
        pass


# ==============================================================================
# FENÊTRE PRINCIPALE : QSTACK V1.2
# ==============================================================================
class WinStageMainWindow(QMainWindow):
    """Fenêtre principale de régie QStack (Régie Spectacle Hybride QLab + Millumin)."""

    def __init__(self, startup_file: Optional[str] = None):
        super().__init__()
        self.base_dir = get_app_data_dir(os.path.dirname(os.path.abspath(__file__)))
        self.app_icon = ensure_qstack_ico(self.base_dir)
        self.setWindowIcon(self.app_icon)

        # Initialisation du Modèle, du Moteur Réseau OSC, du Moteur MIDI et du Moteur Audio Polyphonique
        self.model = ProjectModel(self.base_dir, self)
        self.network = NetworkEngine(listen_port=53000, parent=self)
        self.feedback = StateFeedbackManager(self.network)
        self._last_fb_playing_state: str = "idle"
        self.midi = MidiInputEngine(self)
        self.engine = MediaEngine(self.model, self.network, self)

        self._updating_inspector = False
        self._is_closing = False
        self._confirming_close = False
        self._show_lock_active = False
        self._help_manual_window: Optional[HelpManualDialog] = None
        self._keypad_dialog: Optional[LightingKeypadDialog] = None
        self._macro_editor_dialog: Optional[MacroEditorDialog] = None
        self._update_check_thread: Optional[UpdateCheckThread] = None
        self._update_check_manual: bool = False
        self.secondary_workspace_window: Optional[SecondaryWorkspaceWindow] = None
        self.dock_media_bin: Optional[StageDockPanel] = None
        self._media_bin_on_secondary: bool = False
        self._dock_host_map: Dict[str, str] = {}
        self._preview_output_docks: Dict[int, StageDockPanel] = {}
        self._preview_output_hosts: Dict[int, PreviewViewportHost] = {}
        self._restoring_layout: bool = False
        self._layout_save_timer = QTimer(self)
        self._layout_save_timer.setSingleShot(True)
        self._layout_save_timer.setInterval(320)
        self._layout_save_timer.timeout.connect(self._on_debounced_layout_save)
        self._inspector_selection_kind: str = "column"
        self._inspector_selected_layer_id: str = ""
        self._inspector_media_ctx: Optional[Dict[str, Any]] = None
        self.macro_runner = MacroRunner(
            self.model,
            on_command=self._macro_exec_command,
            on_layer_visible=self._macro_exec_layer_visible,
            on_layer_opacity=self._macro_exec_layer_opacity,
            on_mire=self._macro_exec_mire,
            on_freeze=self._macro_exec_freeze,
            on_blackout=self._macro_exec_blackout,
            on_show_lock=self._macro_exec_show_lock,
            on_osc=self._macro_exec_osc,
            on_artnet=self._macro_exec_artnet,
            on_midi=self._macro_exec_midi,
            parent=self,
        )
        self._learn_layers_snapshot: Dict[str, Tuple[bool, int]] = {}
        self._learn_surfaces_mire: bool = False
        self._suppress_learn_side_effects: bool = False
        self._quick_goto_buffer: str = ""
        self._scheduler_fired_log: Dict[str, str] = {}
        self._quick_goto_timer = QTimer(self)
        self._quick_goto_timer.setSingleShot(True)
        self._quick_goto_timer.setInterval(3500)
        self._quick_goto_timer.timeout.connect(self._cancel_quick_goto)

        self.setWindowTitle(f"{QSTACK_APP_NAME} v{QSTACK_VERSION} - [{self.model.project_name}]")
        self.resize(1380, 860)
        self.setMinimumSize(1100, 720)
        self.setAcceptDrops(True)
        self._last_browse_dir = os.path.expanduser("~")

        self._apply_dark_theme()
        self._build_menu_bar()
        self._build_ui()
        self._connect_signals()

        # Installer le filtre clavier de sécurité régie (Espace=GO, Backspace=GO BACK, P=Pause, Échap=Panic, Flèches=Sélection, Entrée=Lancer sélection)
        self.key_filter = StageKeyEventFilter(self)
        self.key_filter.sig_space_go.connect(self._trigger_go_with_learn)
        self.key_filter.sig_goback.connect(self.engine.trigger_goback)
        self.key_filter.sig_pause_toggle.connect(self._trigger_pause_with_learn)
        self.key_filter.sig_escape_panic.connect(self._trigger_panic_with_learn)
        self.key_filter.sig_enter_trigger.connect(self.engine.trigger_selected_cue)
        self.key_filter.sig_arrow_up.connect(self._select_previous_cue_no_trigger)
        self.key_filter.sig_arrow_down.connect(self._select_next_cue_no_trigger)
        self.key_filter.sig_focus_lock_changed.connect(self._on_text_focus_lock_changed)
        self.key_filter.sig_undo.connect(self.model.undo)
        self.key_filter.sig_redo.connect(self.model.redo)
        self.key_filter.sig_goto_cue_dialog.connect(self.open_goto_cue_dialog)
        self.key_filter.sig_toggle_keypad.connect(self.toggle_lighting_keypad)
        self.key_filter.sig_open_macro_editor.connect(self.open_macro_editor_dialog)
        self.key_filter.sig_quick_goto_digit.connect(self._on_quick_goto_digit)
        self.key_filter.sig_quick_goto_backspace.connect(self._on_quick_goto_backspace)
        self.key_filter.sig_quick_goto_commit.connect(self._commit_quick_goto)
        self.key_filter.sig_quick_goto_cancel.connect(self._cancel_quick_goto)
        self.key_filter.cart_shortcut_handler = self.cart_widget.trigger_by_shortcut
        self.key_filter.escape_fullscreen_guard = self._on_escape_fullscreen_guard
        self.model.history_changed.connect(self._on_main_history_changed)
        QApplication.instance().installEventFilter(self.key_filter)

        # Charger le projet (.qst / .json), démarrer le serveur OSC et le contrôleur MIDI
        self.model.init_or_load_default(startup_file=startup_file)
        self._on_main_history_changed(self.model.can_undo(), self.model.can_redo())
        self.network.start_osc_server(self.model.osc_listen_port)
        self.midi.open_device_by_name(self.model.settings.midi_device_name)
        self.apply_app_settings()

        # Pré-remplir la Console Log avec les événements initiaux comme sur la maquette
        self._init_demo_console_log()

        # Donner le focus initial au tableau de Cues pour que GO soit immédiatement actif au lancement
        self.cue_table.setFocus()
        self._on_text_focus_lock_changed(False)

        # Minuteur de sauvegarde automatique toutes les 5 minutes (300 s) dans le sous-dossier Autosaves (rotation à 20 sauvegardes)
        self._autosave_timer = QTimer(self)
        interval_min = max(1, int(getattr(self.model.settings, "autosave_interval_minutes", 5) or 5))
        self._autosave_timer.setInterval(interval_min * 60 * 1000)
        self._autosave_timer.timeout.connect(self._on_autosave_tick)
        self._autosave_timer.start()

    def _build_menu_bar(self):
        menubar = self.menuBar()
        menubar.setStyleSheet("""
            QMenuBar {
                background-color: #16181c;
                color: #e5e7eb;
                border-bottom: 1px solid #2b3038;
                padding: 2px 6px;
            }
            QMenuBar::item {
                padding: 4px 12px;
                background: transparent;
                border-radius: 3px;
            }
            QMenuBar::item:selected {
                background-color: #2563eb;
                color: #ffffff;
            }
            QMenu {
                background-color: #1f2329;
                color: #e5e7eb;
                border: 1px solid #374151;
                padding: 4px;
            }
            QMenu::item {
                padding: 6px 24px;
            }
            QMenu::item:selected {
                background-color: #2563eb;
                color: #ffffff;
            }
        """)

        # Menu Fichier
        menu_file = menubar.addMenu("📁 Fichier")
        act_home = QAction("🏠 Écran d'Accueil QStack & Projets Récents...", self)
        act_home.triggered.connect(self.open_startup_dialog)
        menu_file.addAction(act_home)

        menu_file.addSeparator()
        act_new = QAction("✨ Créer un nouveau projet (.qst)...", self)
        act_new.setShortcut("Ctrl+N")
        act_new.triggered.connect(self.action_new_project)
        menu_file.addAction(act_new)

        act_open = QAction("📂 Ouvrir un projet (.qst / .json)...", self)
        act_open.setShortcut("Ctrl+O")
        act_open.triggered.connect(self.action_load_project)
        menu_file.addAction(act_open)

        self.menu_recent = menu_file.addMenu("🕒 Projets Récents (.qst / .json)")
        self.menu_recent.aboutToShow.connect(self._populate_recent_menu)

        menu_file.addSeparator()
        act_qsave = QAction("💾 Enregistrer le projet (.qst)", self)
        act_qsave.setShortcut("Ctrl+S")
        act_qsave.triggered.connect(self.action_quick_save_project)
        menu_file.addAction(act_qsave)

        act_save = QAction("💾 Enregistrer le projet sous (.qst / .json)...", self)
        act_save.setShortcut("Ctrl+Shift+S")
        act_save.triggered.connect(self.action_save_project)
        menu_file.addAction(act_save)

        act_export_bundle = QAction("📦 Exporter le projet avec ses médias...", self)
        act_export_bundle.triggered.connect(self.action_export_project_bundle)
        menu_file.addAction(act_export_bundle)

        act_export_sheet = QAction("📄 Exporter le conducteur régie (HTML / CSV)...", self)
        act_export_sheet.triggered.connect(self.action_export_cue_sheet)
        menu_file.addAction(act_export_sheet)

        menu_file.addSeparator()
        act_restore_autosave = QAction("🕒 Restaurer une sauvegarde automatique...", self)
        act_restore_autosave.triggered.connect(self.open_restore_autosave_dialog)
        menu_file.addAction(act_restore_autosave)

        menu_file.addSeparator()
        act_quit = QAction(f"Quitter {QSTACK_APP_NAME}", self)
        act_quit.triggered.connect(self.close)
        menu_file.addAction(act_quit)

        # Menu Édition (Annuler Ctrl+Z / Rétablir Ctrl+Y / Historique des actions)
        menu_edit = menubar.addMenu("✏ Édition")
        self.act_menu_undo = QAction("↩ Annuler\tCtrl+Z", self)
        self.act_menu_undo.triggered.connect(self.model.undo)
        menu_edit.addAction(self.act_menu_undo)

        self.act_menu_redo = QAction("↪ Rétablir\tCtrl+Y / Ctrl+Maj+Z", self)
        self.act_menu_redo.triggered.connect(self.model.redo)
        menu_edit.addAction(self.act_menu_redo)

        menu_edit.addSeparator()
        self.act_menu_history = QAction("🕘 Historique des actions...", self)
        self.act_menu_history.setShortcut("Ctrl+H")
        self.act_menu_history.triggered.connect(self.open_action_history_dialog)
        menu_edit.addAction(self.act_menu_history)

        menu_edit.addSeparator()
        act_goto = QAction("🎯 Go To Cue (Aller à la Cue n°)...", self)
        act_goto.setShortcut("Ctrl+G")
        act_goto.triggered.connect(self.open_goto_cue_dialog)
        menu_edit.addAction(act_goto)

        act_keypad = QAction("⌨ Clavier virtuel pupitre lumière (Keypad)\tCtrl+K", self)
        act_keypad.triggered.connect(self.toggle_lighting_keypad)
        menu_edit.addAction(act_keypad)

        act_macros = QAction("⚡ Éditeur de Macros (Console Lumière)...\tCtrl+M", self)
        act_macros.triggered.connect(self.open_macro_editor_dialog)
        menu_edit.addAction(act_macros)

        act_sched = QAction("⏰ Planificateur horaire (Déclenchements auto)...", self)
        act_sched.triggered.connect(self.open_scheduler_dialog)
        menu_edit.addAction(act_sched)

        # Menu Affichage (regroupe les Vues Cue List / Dashboard, les Modules dockables, les Mémoires d'Interface et les Thèmes)
        menu_view = menubar.addMenu("🎨 Affichage")
        act_v1 = QAction("☰ Vue Cue List (QLab)\tCtrl+1", self)
        act_v1.setShortcut("Ctrl+1")
        act_v1.triggered.connect(lambda: self.switch_central_view("cuelist"))
        menu_view.addAction(act_v1)

        act_v2 = QAction("⊞ Vue Dashboard (Millumin)\tCtrl+2", self)
        act_v2.setShortcut("Ctrl+2")
        act_v2.triggered.connect(lambda: self.switch_central_view("dashboard"))
        menu_view.addAction(act_v2)

        menu_view.addSeparator()
        self._menu_module_actions = {}
        for p_key, p_lbl, sc in [
            ("preview",   "🎬 Moniteur Preview (16:9)",            "F9"),
            ("layers",    "📚 Live Layer Stack (Pile de calques)", "F10"),
            ("inspector", "🎛 Inspecteur de Cue & Mapping",        "F11"),
            ("console",   "📋 Console Log Régie",                  "F12"),
        ]:
            act_mod = QAction(p_lbl, self)
            act_mod.setCheckable(True)
            act_mod.setShortcut(sc)
            act_mod.triggered.connect(lambda checked=False, k=p_key: self.toggle_module_visibility(k))
            menu_view.addAction(act_mod)
            self._menu_module_actions[p_key] = act_mod

        act_open_sec = QAction("🖥 Ouvrir l'espace dockable Écran 2", self)
        act_open_sec.triggered.connect(self.open_secondary_workspace_window)
        menu_view.addAction(act_open_sec)

        act_redock_all = QAction("⚓ Ré-ancrer tous les modules (Écran 2 / flottants) sur Écran 1", self)
        act_redock_all.triggered.connect(self.redock_all_modules)
        menu_view.addAction(act_redock_all)

        menu_view.addSeparator()
        self.act_toggle_tech_statusbar = QAction("📊 Barre d'état technique (FPS / Audio / OSC-MIDI)", self)
        self.act_toggle_tech_statusbar.setCheckable(True)
        self.act_toggle_tech_statusbar.setChecked(bool(getattr(self.model.settings, "show_tech_status_bar", False)))
        self.act_toggle_tech_statusbar.toggled.connect(self.set_tech_status_bar_visible)
        menu_view.addAction(self.act_toggle_tech_statusbar)

        self.act_toggle_show_lock = QAction("🔒 Mode Show Lock (Verrouiller l'édition en spectacle)\tCtrl+L", self)
        self.act_toggle_show_lock.setCheckable(True)
        self.act_toggle_show_lock.setChecked(False)
        self.act_toggle_show_lock.setShortcut("Ctrl+L")
        self.act_toggle_show_lock.toggled.connect(self.set_show_lock)
        menu_view.addAction(self.act_toggle_show_lock)

        menu_view.addSeparator()
        menu_presets = menu_view.addMenu("📐 Espaces de travail (Mémoires d'Interface)")
        self._menu_custom_ws_actions = {}
        for p_key, p_lbl in [
            ("creation",    "🛠 Phase 1 : Création & Encodage (Complet)"),
            ("repetition",  "🎭 Phase 2 : Répétitions (Sobre : Cue List + Inspecteur)"),
            ("restitution", "🎬 Phase 3 : Restitution / Spectacle Live (Épuré)"),
            ("mapping",     "📐 Phase 4 : Calage Vidéo & Mapping 4 Coins"),
            ("dual_screen", "🖥🖥 Mode Régie 2 Écrans (Conduite Écran 1 / Vidéo Écran 2)"),
            ("custom_1",    "⭐ Rappeler Espace de travail 1"),
            ("custom_2",    "⭐ Rappeler Espace de travail 2"),
        ]:
            act_p = QAction(p_lbl, self)
            act_p.triggered.connect(lambda checked=False, k=p_key: self.apply_workspace_preset(k))
            menu_presets.addAction(act_p)
            if p_key in ("custom_1", "custom_2"):
                self._menu_custom_ws_actions[p_key] = act_p

        menu_presets.aboutToShow.connect(self._refresh_workspace_menu_labels)

        menu_presets.addSeparator()
        act_save_m1 = QAction("💾 Enregistrer l'espace de travail actuel → Perso 1", self)
        act_save_m1.triggered.connect(lambda: self.save_custom_workspace_memory("custom_1"))
        menu_presets.addAction(act_save_m1)

        act_save_m2 = QAction("💾 Enregistrer l'espace de travail actuel → Perso 2", self)
        act_save_m2.triggered.connect(lambda: self.save_custom_workspace_memory("custom_2"))
        menu_presets.addAction(act_save_m2)

        self.act_toggle_ws_bar = QAction("Barre d'Espaces de travail en bas", self)
        self.act_toggle_ws_bar.setCheckable(True)
        self.act_toggle_ws_bar.setChecked(False)
        self.act_toggle_ws_bar.toggled.connect(
            lambda checked: self.workspace_bar.setVisible(checked) if hasattr(self, "workspace_bar") else None
        )
        menu_presets.addSeparator()
        menu_presets.addAction(self.act_toggle_ws_bar)

        menu_themes = menu_view.addMenu("🌓 Thème Visuel (Sombre / Lumineux)")
        for t_val, t_lbl in [
            ("Sombre Classique WinStage",            "🌙 Thème Sombre Classique QStack"),
            ("Noir Absolu OLED (Théâtre)",           "🌑 Thème Noir Absolu OLED (Théâtre)"),
            ("Lumineux Clair (Jour / Plein Soleil)", "☀ Thème Lumineux Clair (Jour / Plein Soleil)"),
            ("Bleu Nuit Broadcast",                  "🌌 Thème Bleu Nuit Broadcast"),
            ("Contraste Élevé Régie",                "⚡ Thème Contraste Élevé Régie"),
        ]:
            act_t = QAction(t_lbl, self)
            act_t.triggered.connect(lambda checked=False, tv=t_val: self.set_ui_theme_directly(tv))
            menu_themes.addAction(act_t)

        menu_view.addSeparator()
        act_cfg_view = QAction("⚙ Personnaliser l'Affichage & les Timecodes...", self)
        act_cfg_view.triggered.connect(self.open_settings_dialog)
        menu_view.addAction(act_cfg_view)

        # Menu Sortie Vidéo (Multi-sorties 1, 2, 3+ & Routage Surfaces)
        menu_video = menubar.addMenu("🖥 Sortie Vidéo")
        self.menu_video_count = menu_video.addMenu("🔢 Nombre de sorties vidéo")
        self.menu_video_count.aboutToShow.connect(self._populate_video_count_menu)

        self.menu_video_outputs = menu_video.addMenu("🖥 Sorties Vidéo (Output 1, 2, 3...)")
        self.menu_video_outputs.aboutToShow.connect(self._populate_video_outputs_menu)

        self.menu_video_previews = menu_video.addMenu("👁 Fenêtres Preview (1, 2, 3...)")
        self.menu_video_previews.aboutToShow.connect(self._populate_video_previews_menu)

        self.menu_video_routing = menu_video.addMenu("🔀 Routage Surfaces → Sorties")
        self.menu_video_routing.aboutToShow.connect(self._populate_video_routing_menu)

        menu_video.addSeparator()
        act_open_map = QAction("📐 Ouvrir l'Éditeur de Mapping & Surfaces 4 Coins (OpenGL)...", self)
        act_open_map.triggered.connect(self.open_mapping_dialog)
        menu_video.addAction(act_open_map)

        act_open_mask = QAction("🎭 Ouvrir l'Éditeur de Masques Vectoriels & Effets Localisés (OpenGL)...", self)
        act_open_mask.triggered.connect(self.open_mask_dialog)
        menu_video.addAction(act_open_mask)

        self.act_menu_blackout = QAction("⬛ Noir Régie (Blackout Vidéo — Mode Toggle)", self)
        self.act_menu_blackout.setCheckable(True)
        self.act_menu_blackout.triggered.connect(self.engine.force_blackout_screen)
        menu_video.addAction(self.act_menu_blackout)

        menu_video.addSeparator()
        act_fs = QAction("Basculer les sorties en Plein Écran (Fullscreen)", self)
        act_fs.triggered.connect(lambda: self._set_quick_video_mode("fullscreen"))
        menu_video.addAction(act_fs)

        act_win = QAction("Basculer les sorties en Mode Fenêtré", self)
        act_win.triggered.connect(lambda: self._set_quick_video_mode("windowed"))
        menu_video.addAction(act_win)

        menu_video.addSeparator()
        act_cfg_vid = QAction("⚙ Configurer les Sorties Vidéo, Écrans & Routage...", self)
        act_cfg_vid.triggered.connect(self.open_settings_dialog)
        menu_video.addAction(act_cfg_vid)

        # Menu Contrôle MIDI
        menu_midi = menubar.addMenu("🎹 Contrôle MIDI")
        act_open_midi = QAction("🎹 Ouvrir le Studio de Paramétrage MIDI (MIDI Learn)...", self)
        act_open_midi.triggered.connect(self.open_midi_dialog)
        menu_midi.addAction(act_open_midi)

        menu_midi.addSeparator()
        act_rescan_midi = QAction("🔄 Réinitialiser / Reconnecter le Périphérique MIDI", self)
        act_rescan_midi.triggered.connect(lambda: self.midi.open_device_by_name(self.model.settings.midi_device_name))
        menu_midi.addAction(act_rescan_midi)

        # Menu Paramètres
        menu_settings = menubar.addMenu("⚙ Paramètres")
        act_open_settings = QAction("⚙ Ouvrir les Paramètres de l'Application...", self)
        act_open_settings.triggered.connect(self.open_settings_dialog)
        menu_settings.addAction(act_open_settings)

        act_open_midi_2 = QAction("🎹 Configurer les Contrôles MIDI...", self)
        act_open_midi_2.triggered.connect(self.open_midi_dialog)
        menu_settings.addAction(act_open_midi_2)

        menu_settings.addSeparator()
        self.act_auto_check_updates = QAction("Vérifier automatiquement les mises à jour au démarrage", self)
        self.act_auto_check_updates.setCheckable(True)
        self.act_auto_check_updates.setChecked(bool(getattr(self.model.settings, "auto_check_updates", True)))
        self.act_auto_check_updates.toggled.connect(self._on_auto_check_updates_toggled)
        menu_settings.addAction(self.act_auto_check_updates)

        # Menu Aide (Manuel utilisateur intégré F1, Raccourcis clavier, Mises à jour, À propos)
        menu_help = menubar.addMenu("❓ Aide")
        act_manual = QAction("📖 Manuel utilisateur QStack...", self)
        act_manual.setShortcut("F1")
        act_manual.triggered.connect(lambda: self.open_help_manual())
        menu_help.addAction(act_manual)

        act_shortcuts = QAction("⌨ Raccourcis clavier", self)
        act_shortcuts.triggered.connect(lambda: self.open_help_manual("ch8"))
        menu_help.addAction(act_shortcuts)

        menu_help.addSeparator()
        act_check_updates = QAction("🔄 Rechercher des mises à jour...", self)
        act_check_updates.triggered.connect(lambda: self.check_for_updates(manual=True))
        menu_help.addAction(act_check_updates)

        menu_help.addSeparator()
        act_about = QAction(f"ℹ À propos de {QSTACK_APP_NAME}", self)
        act_about.triggered.connect(self.open_about_dialog)
        menu_help.addAction(act_about)

    def _apply_dark_theme(
        self,
        bg_main: str = "#1B1D23",
        bg_panel: str = "#23262F",
        bg_input: str = "#2B2F3A",
    ):
        """Thème global 'macOS Dark Pastel' appliqué sur QApplication (QSS + QPalette) :
        la fenêtre Écran 1, la fenêtre dockable Écran 2 et tous les QDockWidget détachés ou reparentés
        héritent automatiquement du thème sombre ardoise sans aucun fond blanc natif Windows."""
        dark_qss = f"""
            QMainWindow, QDialog, QDockWidget, QWidget {{
                background-color: {bg_main};
                color: #F1F5F9;
                font-family: 'Segoe UI', Arial, sans-serif;
            }}
            QMainWindow::separator {{
                background-color: {bg_input};
                width: 5px;
                height: 5px;
            }}
            QMainWindow::separator:hover {{
                background-color: #90CDF4;
            }}
            QLabel {{
                background: transparent;
                border: none;
                color: #F1F5F9;
            }}
            QFrame#TopBarFrame {{
                background-color: {bg_panel};
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
            }}
            QFrame#QuickToolbarFrame {{
                background-color: {bg_panel};
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }}
            QFrame#InspectorCard {{
                background-color: {bg_panel};
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }}
            QFrame#InspectorCard QWidget#InspectorGroup {{
                background: transparent;
                border: none;
            }}
            QFrame#InspectorCard QLabel {{
                background: transparent;
                border: none;
            }}
            QFrame#InspectorCard QLabel#InspectorSectionHeader {{
                background-color: {bg_main};
                color: #90CDF4;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                padding: 4px 8px;
                font-weight: 700;
                font-size: 10px;
                letter-spacing: 0.5px;
            }}
            QScrollArea, QScrollArea > QWidget > QWidget {{
                background-color: {bg_panel};
                border: none;
            }}
            QGroupBox {{
                background-color: {bg_panel};
                color: #90CDF4;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 8px;
                font-weight: 600;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0px 6px;
            }}
            QTableWidget {{
                background-color: {bg_main};
                alternate-background-color: #1F222A;
                gridline-color: rgba(255, 255, 255, 0.06);
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
                selection-background-color: transparent;
            }}
            QHeaderView::section {{
                background-color: {bg_panel};
                color: #94A3B8;
                font-weight: 600;
                font-size: 11px;
                padding: 7px 10px;
                border: none;
                border-right: 1px solid rgba(255, 255, 255, 0.06);
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            }}
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QAbstractSpinBox {{
                background-color: {bg_input};
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
                padding: 4px 10px;
                min-height: 24px;
                selection-background-color: #2A4365;
                selection-color: #EBF8FF;
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
                border: 1px solid rgba(144, 205, 244, 0.65);
                background-color: #262A35;
            }}
            QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
                background-color: {bg_panel};
                color: #64748B;
                border: 1px solid rgba(255, 255, 255, 0.06);
            }}
            QComboBox::drop-down {{
                border: none;
                background: transparent;
                width: 22px;
                border-top-right-radius: 8px;
                border-bottom-right-radius: 8px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {bg_panel};
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 8px;
                selection-background-color: #2A4365;
                selection-color: #EBF8FF;
                padding: 4px;
                outline: none;
            }}
            QSpinBox::up-button, QDoubleSpinBox::up-button {{
                width: 18px;
                background-color: {bg_panel};
                border-left: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: 1px solid rgba(255, 255, 255, 0.06);
                border-top-right-radius: 7px;
            }}
            QSpinBox::down-button, QDoubleSpinBox::down-button {{
                width: 18px;
                background-color: {bg_panel};
                border-left: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom-right-radius: 7px;
            }}
            QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
            QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
                background-color: #363C4D;
            }}
            QTabWidget {{
                background-color: {bg_panel};
                border: none;
            }}
            QTabWidget::pane {{
                border: 1px solid rgba(255, 255, 255, 0.08);
                background-color: {bg_panel};
                border-radius: 10px;
                top: -1px;
            }}
            QTabWidget::tab-bar {{
                background-color: {bg_panel};
                border: none;
            }}
            QTabBar {{
                background-color: {bg_panel};
                border: none;
            }}
            QAbstractScrollArea::corner {{
                background-color: {bg_panel};
                border: none;
            }}
            QTabBar::tab {{
                background-color: {bg_input};
                color: #94A3B8;
                padding: 5px 9px;
                font-size: 11px;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: none;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 3px;
                font-weight: 600;
            }}
            QTabBar::tab:selected {{
                background-color: #2A4365;
                color: #EBF8FF;
                border-color: rgba(144, 205, 244, 0.45);
            }}
            QTabBar::tab:hover:!selected {{
                background-color: #353A47;
                color: #F1F5F9;
            }}
            QMenuBar {{
                background-color: {bg_main};
                color: #F1F5F9;
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
                padding: 3px 8px;
            }}
            QMenuBar::item {{
                padding: 5px 12px;
                background: transparent;
                border-radius: 7px;
            }}
            QMenuBar::item:selected {{
                background-color: #2A4365;
                color: #EBF8FF;
            }}
            QMenu {{
                background-color: {bg_panel};
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 10px;
                padding: 5px;
            }}
            QMenu::item {{
                padding: 6px 24px;
                border-radius: 6px;
            }}
            QMenu::item:selected {{
                background-color: #2A4365;
                color: #EBF8FF;
            }}
            QPushButton {{
                background-color: {bg_input};
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background-color: #353A47;
                border-color: rgba(255, 255, 255, 0.16);
            }}
            QPushButton.QuickCueBtn {{
                background-color: {bg_input};
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 4px 12px;
                font-weight: 600;
            }}
            QPushButton.QuickCueBtn:hover {{
                background-color: #363C4D;
                border-color: rgba(144, 205, 244, 0.45);
            }}
            QPushButton.DeleteCueBtn {{
                background-color: #4A2529;
                color: #FEB2B2;
                border: 1px solid rgba(254, 178, 178, 0.35);
                border-radius: 8px;
                padding: 4px 12px;
                font-weight: 600;
            }}
            QPushButton.DeleteCueBtn:hover {{
                background-color: #632B30;
                color: #FFF5F5;
                border-color: #FEB2B2;
            }}
            QSlider::groove:horizontal {{
                border: 1px solid rgba(255, 255, 255, 0.08);
                height: 6px;
                background: {bg_main};
                border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{
                background: #90CDF4;
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                background: #F1F5F9;
                border: 1px solid #94A3B8;
                width: 14px;
                margin-top: -5px;
                margin-bottom: -5px;
                border-radius: 7px;
            }}
            QCheckBox {{
                spacing: 8px;
                color: #F1F5F9;
                font-weight: 500;
                background: transparent;
            }}
            QCheckBox::indicator {{
                width: 34px;
                height: 18px;
                border-radius: 9px;
                border: 1px solid rgba(255, 255, 255, 0.12);
                background-color: {bg_input};
            }}
            QCheckBox::indicator:checked {{
                background-color: #22543D;
                border-color: #68D391;
            }}
            QToolTip {{
                background-color: {bg_panel};
                color: #F1F5F9;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 7px;
                padding: 5px 9px;
                font-size: 11px;
            }}
            QScrollBar:vertical, QScrollBar:horizontal {{
                background: {bg_main};
                width: 10px;
                height: 10px;
                border-radius: 5px;
            }}
            QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
                background: #465066;
                border-radius: 5px;
                min-height: 28px;
                min-width: 28px;
            }}
            QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
                background: #64748B;
            }}
            QScrollBar::handle:vertical:pressed, QScrollBar::handle:horizontal:pressed {{
                background: #90CDF4;
            }}
            QScrollBar::add-line, QScrollBar::sub-line {{
                border: none;
                background: none;
                width: 0px;
                height: 0px;
            }}
        """
        app = QApplication.instance()
        if app is not None:
            app.setPalette(_build_dark_pastel_palette(bg_main, bg_panel, bg_input))
            app.setStyleSheet(dark_qss)
        self.setStyleSheet("")
        if getattr(self, "secondary_workspace_window", None) is not None:
            _repolish_widget_tree(self.secondary_workspace_window)

    def _build_ui(self):
        self._current_view_mode = "cuelist"
        self.setDockNestingEnabled(True)
        self.setDockOptions(
            QMainWindow.DockOption.AllowNestedDocks
            | QMainWindow.DockOption.AllowTabbedDocks
            | QMainWindow.DockOption.AnimatedDocks
        )
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.BottomDockWidgetArea)

        # 1. BARRE SUPÉRIEURE DE TRANSPORT (macOS Dark Pastel)
        self._build_top_transport_bar()

        # 2. ZONE CENTRALE : Panneau latéral gauche repliable par languette fléchée (◂ / ▸) + Vues (Cue List / Dashboard)
        central = QWidget(self)
        self._central_widget = central
        self.setCentralWidget(central)
        views_layout = QVBoxLayout(central)
        views_layout.setContentsMargins(10, 10, 10, 8)
        views_layout.setSpacing(8)

        # Conteneur horizontal : [Média Bin + languette ◂/▸] à gauche + Zone de conduite (Cue List ou Dashboard) à droite
        body_row = QHBoxLayout()
        self._body_row = body_row
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)

        # État des tiroirs latéraux repliables (persistant dans settings.json)
        self._collapsed_right_docks: set = set()
        self._saved_dock_widths: Dict[str, int] = dict(getattr(self.model.settings, "saved_dock_widths", {}) or {})
        self._saved_right_docks = {"preview": True, "inspector": True, "layers": True}

        # Panneau latéral gauche MÉDIA BIN (repliable en 1 clic par son chevron ou la languette verticale)
        self.media_bin_widget = MediaBinWidget(self.model, central)
        _init_bin_w = max(180, min(420, int(self._saved_dock_widths.get("media_bin", 235) or 235)))
        self.media_bin_widget.setFixedWidth(_init_bin_w)
        self.media_bin_widget.sig_assign_media_to_selection.connect(self._on_media_bin_assign_to_selection)
        self.media_bin_widget.sig_send_to_screen2.connect(lambda: self.move_panel_to_host("media_bin", "secondary"))
        self.media_bin_widget.sig_collapse_requested.connect(lambda: self.set_media_bin_visible(False))
        body_row.addWidget(self.media_bin_widget)

        # Bandeau / languette verticale cliquable du MÉDIA BIN (fine languette ◂ déployé, bandeau vertical "▸ BIN" replié)
        self.btn_bin_collapse_handle = VerticalDrawerButton(
            label="BIN",
            chevron="◂",
            side="left",
            chevron_only=True,
            parent=central,
        )
        self.btn_bin_collapse_handle.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.btn_bin_collapse_handle.setToolTip("Replier le panneau MÉDIA BIN")
        self.btn_bin_collapse_handle.clicked.connect(
            lambda: self.set_media_bin_visible(self.media_bin_widget.isHidden())
        )
        body_row.addWidget(self.btn_bin_collapse_handle)
        body_row.addSpacing(8)

        # Conteneur des 2 vues principales propres (Cue List ou Dashboard — Split View supprimé)
        self.views_splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self.views_splitter.setMinimumWidth(0)
        self.views_splitter.setChildrenCollapsible(False)
        self._build_cue_list_view(self.views_splitter)
        self.dashboard_widget = DashboardMatrixWidget(self.model, self.engine, self.views_splitter)
        self.views_splitter.addWidget(self.dashboard_widget)
        self.dashboard_widget.hide()  # Par défaut : Vue Cue List
        body_row.addWidget(self.views_splitter, 1)
        body_row.addSpacing(8)

        # Rail vertical de tiroir à droite : languette globale ▸/◂ + bandeaux verticaux cliquables des docks repliés
        self.right_drawer_rail_widget = QWidget(central)
        self.right_drawer_rail_widget.setStyleSheet("background: transparent; border: none;")
        self.right_drawer_rail_widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._right_drawer_rail_layout = QVBoxLayout(self.right_drawer_rail_widget)
        self._right_drawer_rail_layout.setContentsMargins(0, 0, 0, 0)
        self._right_drawer_rail_layout.setSpacing(4)

        self.btn_right_collapse_handle = VerticalDrawerButton(
            label="PANNEAUX",
            chevron="▸",
            side="right",
            chevron_only=True,
            parent=self.right_drawer_rail_widget,
        )
        self.btn_right_collapse_handle.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.btn_right_collapse_handle.setToolTip("Replier la colonne de droite (Sortie Vidéo, Inspecteur & Live Layers)")
        self.btn_right_collapse_handle.clicked.connect(self.toggle_right_panel)
        self._right_drawer_rail_layout.addWidget(self.btn_right_collapse_handle, 1)

        self._right_drawer_buttons: Dict[str, VerticalDrawerButton] = {}
        for _rk, _rlbl in (
            ("preview", "Sortie Vidéo"),
            ("inspector", "Inspecteur"),
            ("layers", "Live Layers"),
        ):
            _rbtn = VerticalDrawerButton(
                label=_rlbl,
                chevron="◂",
                side="right",
                chevron_only=False,
                parent=self.right_drawer_rail_widget,
            )
            _rbtn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            _rbtn.setToolTip(f"Déployer le panneau {_rlbl}")
            _rbtn.clicked.connect(lambda _chk=False, pk=_rk: self.set_dock_collapsed(pk, False))
            _rbtn.hide()
            self._right_drawer_buttons[_rk] = _rbtn
            self._right_drawer_rail_layout.addWidget(_rbtn, 0)

        self._right_drawer_spacer_item = QSpacerItem(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self._right_drawer_rail_layout.addItem(self._right_drawer_spacer_item)
        body_row.addWidget(self.right_drawer_rail_widget)

        views_layout.addLayout(body_row, 1)

        # Barre de ligne de commande style pupitre lumière (Command Line : goto, thru, time/fade/delay, copy/move, label, delete)
        self.command_line_bar = CommandLineBar(central)
        self.command_line_bar.sig_command_submitted.connect(lambda cmd: self.execute_command_line(cmd, source=""))
        self.command_line_bar.sig_toggle_keypad.connect(self.toggle_lighting_keypad)
        self.command_line_bar.sig_text_changed_sync.connect(self._on_command_line_text_sync)
        self.command_line_bar.sig_cleared_or_cancelled.connect(lambda: self.cue_table.setFocus())
        views_layout.addWidget(self.command_line_bar)

        # Barre d'outils rapide (visible uniquement en Vue Cue List en mode Édition)
        self._build_quick_toolbar(views_layout)

        # Box dédiée "Cue en cours & Note de régie" sous la Cue List (affichée automatiquement en mode Show, masquée en mode Édition)
        self.show_cue_note_banner = ShowCueNoteBanner(self.model, self.engine, central)
        self.show_cue_note_banner.hide()
        views_layout.addWidget(self.show_cue_note_banner)

        # 3. ARCHITECTURE 3 ZONES (STYLE MACOS DARK PASTEL) :
        # - Gauche (Volet repliable ◂/▸) : MÉDIA BIN
        # - Centre (Pleine hauteur) : Cue List ou Dashboard
        # - Colonne Droite Unifiée (min 320 px, repliable ▸/◂) :
        #     * Haut : Barre compacte "Sortie Vidéo" (sans canevas OpenGL permanent) + Onglets [ En cours | Cart ]
        #     * Bas  : Inspecteur Contextuel 4 onglets & Live Layers
        self.preview_panel = PreviewMonitorPanel(self.model, self.engine, self)
        self.preview_panel.set_secondary_workspace_checker(self.is_secondary_workspace_open)
        self.preview_panel.sig_open_mapping_editor.connect(self.open_mapping_dialog)
        self.preview_panel.sig_open_mask_editor.connect(self.open_mask_dialog)
        self.preview_panel.sig_preview_open_requested.connect(self._on_preview_open_requested)
        self.preview_panel.sig_preview_dock_requested.connect(self._on_preview_dock_to_secondary_requested)
        self.preview_panel.sig_preview_close_docked_requested.connect(self._on_preview_close_docked_requested)

        self.running_stage_panel = RunningStagePanel(self.model, self.engine, self)
        self.running_stage_panel.sig_cue_clicked.connect(self.model.select_cue)

        self.cart_widget = CartouchierWidget(self.model, self.engine, self)
        self.cart_widget.sig_detach_requested.connect(self.toggle_detach_cart)
        self.cart_widget.sig_send_screen2_requested.connect(self.send_cart_to_second_screen)
        self.cart_widget.sig_open_macro_editor_requested.connect(self.open_macro_editor_dialog)
        self._cart_floating_window: Optional[QDialog] = None

        self.right_top_tabs = QTabWidget(self)
        self.right_top_tabs.setObjectName("RightTopTabs")
        self.right_top_tabs.setDocumentMode(True)
        self.right_top_tabs.setStyleSheet("""
            QTabWidget#RightTopTabs {
                background-color: #23262F;
                border: none;
            }
            QTabWidget#RightTopTabs::pane {
                border: none;
                background-color: #23262F;
            }
            QTabWidget#RightTopTabs::tab-bar {
                background-color: #23262F;
                border: none;
            }
            QTabWidget#RightTopTabs QTabBar {
                background-color: #23262F;
                border: none;
            }
            QTabWidget#RightTopTabs QTabBar::tab {
                background-color: #1B1D23;
                color: #94A3B8;
                padding: 4px 12px;
                font-size: 11px;
                font-weight: 600;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: none;
                border-top-left-radius: 7px;
                border-top-right-radius: 7px;
                margin-right: 3px;
            }
            QTabWidget#RightTopTabs QTabBar::tab:selected {
                background-color: #2A4365;
                color: #EBF8FF;
                border-color: rgba(144, 205, 244, 0.50);
            }
            QTabWidget#RightTopTabs QTabBar::tab:hover:!selected {
                background-color: #2B2F3A;
                color: #F1F5F9;
            }
        """)
        self.right_top_tabs.addTab(self.running_stage_panel, "En cours")
        self.right_top_tabs.addTab(self.cart_widget, "Cart")
        self.right_top_tabs.setTabToolTip(0, "Cues actuellement en cours au plateau (zéro rendu GPU redondant)")
        self.right_top_tabs.setTabToolTip(1, "Cartouchier ('Cart') — Pads d'actions instantanées en parallèle de la conduite")

        # Petit bouton dans l'en-tête d'onglets pour détacher/ré-ancrer le Cart en 1 clic
        corner_box = QWidget(self.right_top_tabs)
        corner_box.setStyleSheet("background-color: #23262F; border: none;")
        corner_row = QHBoxLayout(corner_box)
        corner_row.setContentsMargins(0, 0, 4, 2)
        corner_row.setSpacing(3)
        self.btn_corner_detach_cart = QPushButton("", corner_box)
        self.btn_corner_detach_cart.setIcon(get_line_icon("detach", "#CBD5E1", 15, stroke=1.8))
        self.btn_corner_detach_cart.setIconSize(QSize(15, 15))
        self.btn_corner_detach_cart.setFixedSize(24, 22)
        self.btn_corner_detach_cart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_corner_detach_cart.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_corner_detach_cart.setToolTip("Détacher dans une fenêtre flottante")
        self.btn_corner_detach_cart.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 6px;
            }
            QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
        """)
        self.btn_corner_detach_cart.clicked.connect(self.toggle_detach_cart)
        corner_row.addWidget(self.btn_corner_detach_cart)
        self.right_top_tabs.setCornerWidget(corner_box, Qt.Corner.TopRightCorner)

        right_top_host = QWidget(self)
        right_top_host.setObjectName("RightTopHost")
        right_top_host.setStyleSheet("QWidget#RightTopHost { background-color: #23262F; border: none; }")
        self._right_top_host = right_top_host
        right_top_vbox = QVBoxLayout(right_top_host)
        right_top_vbox.setContentsMargins(0, 0, 0, 0)
        right_top_vbox.setSpacing(6)
        right_top_vbox.addWidget(self.preview_panel, 0)
        right_top_vbox.addWidget(self.right_top_tabs, 1)

        self.dock_preview = StageDockPanel("preview", "Sortie Vidéo  |  En cours & Cart", right_top_host, self)
        self.dock_preview.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.dock_preview.setMinimumWidth(350)
        self.dock_preview.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding)
        self.dock_preview.sig_closed_by_user.connect(self._on_dock_closed_by_user)
        self.dock_preview.sig_redock_requested.connect(self.redock_single_module)
        self.dock_preview.sig_send_to_screen2.connect(self._toggle_dock_screen_host)
        self.dock_preview.sig_collapse_requested.connect(self._on_dock_collapse_requested)
        self.dock_preview.sig_floating_drag_finished.connect(self._on_dock_floating_drag_finished)
        self.dock_preview.sig_titlebar_context_menu.connect(self._on_dock_titlebar_context_menu)
        self.dock_preview.topLevelChanged.connect(lambda _f: (self._sync_module_buttons(), self._schedule_save_workspace_layout()))
        self.dock_preview.dockLocationChanged.connect(self._schedule_save_workspace_layout)
        self.preview_panel.sig_layout_size_changed.connect(self._sync_right_top_dock_min_size)
        self._sync_right_top_dock_min_size()
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_preview)

        # Inspecteur Contextuel Vertical ancré à droite sous le Moniteur Preview
        self._build_inspector_panel()
        self.dock_inspector = StageDockPanel("inspector", "🎛 Inspecteur Contextuel", self.inspector_container, self)
        self.dock_inspector.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.dock_inspector.setMinimumWidth(350)
        self.dock_inspector.setMinimumHeight(210)
        self.dock_inspector.sig_closed_by_user.connect(self._on_dock_closed_by_user)
        self.dock_inspector.sig_redock_requested.connect(self.redock_single_module)
        self.dock_inspector.sig_send_to_screen2.connect(self._toggle_dock_screen_host)
        self.dock_inspector.sig_collapse_requested.connect(self._on_dock_collapse_requested)
        self.dock_inspector.sig_floating_drag_finished.connect(self._on_dock_floating_drag_finished)
        self.dock_inspector.sig_titlebar_context_menu.connect(self._on_dock_titlebar_context_menu)
        self.dock_inspector.topLevelChanged.connect(lambda _f: (self._sync_module_buttons(), self._schedule_save_workspace_layout()))
        self.dock_inspector.dockLocationChanged.connect(self._schedule_save_workspace_layout)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_inspector)
        self.splitDockWidget(self.dock_preview, self.dock_inspector, Qt.Orientation.Vertical)

        # Live Layer Stack groupé en onglet avec l'Inspecteur dans la colonne de droite
        self.layer_stack_panel = LiveLayerStackPanel(self.model, self.engine, self)
        self.dock_layers = StageDockPanel("layers", "📚 Live Layers", self.layer_stack_panel, self)
        self.dock_layers.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.dock_layers.setMinimumWidth(350)
        self.dock_layers.sig_closed_by_user.connect(self._on_dock_closed_by_user)
        self.dock_layers.sig_redock_requested.connect(self.redock_single_module)
        self.dock_layers.sig_send_to_screen2.connect(self._toggle_dock_screen_host)
        self.dock_layers.sig_collapse_requested.connect(self._on_dock_collapse_requested)
        self.dock_layers.sig_floating_drag_finished.connect(self._on_dock_floating_drag_finished)
        self.dock_layers.sig_titlebar_context_menu.connect(self._on_dock_titlebar_context_menu)
        self.dock_layers.topLevelChanged.connect(lambda _f: (self._sync_module_buttons(), self._schedule_save_workspace_layout()))
        self.dock_layers.dockLocationChanged.connect(self._schedule_save_workspace_layout)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_layers)
        self.tabifyDockWidget(self.dock_inspector, self.dock_layers)
        self.dock_inspector.raise_()

        # Console Log Régie (masquée par défaut, ouvrable via F12)
        self._build_console_log_panel()
        self.dock_console = StageDockPanel("console", "📋 Console Log Régie (F12)", self.log_frame, self)
        self.dock_console.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.dock_console.sig_closed_by_user.connect(self._on_dock_closed_by_user)
        self.dock_console.sig_redock_requested.connect(self.redock_single_module)
        self.dock_console.sig_send_to_screen2.connect(self._toggle_dock_screen_host)
        self.dock_console.sig_collapse_requested.connect(self._on_dock_collapse_requested)
        self.dock_console.set_collapse_chevron("▾", "Replier / Déplier la Console Log")
        self.dock_console.sig_floating_drag_finished.connect(self._on_dock_floating_drag_finished)
        self.dock_console.sig_titlebar_context_menu.connect(self._on_dock_titlebar_context_menu)
        self.dock_console.topLevelChanged.connect(lambda _f: (self._sync_module_buttons(), self._schedule_save_workspace_layout()))
        self.dock_console.dockLocationChanged.connect(self._schedule_save_workspace_layout)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_console)
        self.dock_console.hide()

        # Proportions initiales : Colonne droite de 370 px (Sortie Vidéo + [En cours | Cart] en haut, Inspecteur 4 onglets en bas)
        self.resizeDocks([self.dock_preview, self.dock_inspector], [370, 370], Qt.Orientation.Horizontal)
        self.resizeDocks(
            [self.dock_preview, self.dock_inspector],
            [max(340, self.dock_preview.minimumHeight()), 440],
            Qt.Orientation.Vertical,
        )

        # 4. BARRE D'ÉTAT TECHNIQUE OPTIONNELLE (FPS / Audio / OSC-MIDI / Autosave / Offline)
        self._build_tech_status_bar()

    def _build_tech_status_bar(self):
        """Construit la barre d'état technique optionnelle en bas de fenêtre (masquée par défaut)."""
        sb = QStatusBar(self)
        self.tech_status_bar = sb
        sb.setSizeGripEnabled(False)
        sb.setFixedHeight(25)
        sb.setStyleSheet("""
            QStatusBar {
                background-color: #16181F;
                color: #94A3B8;
                border-top: 1px solid rgba(255, 255, 255, 0.08);
                font-size: 10px;
            }
            QStatusBar::item { border: none; }
        """)

        def _make_pill(text: str, color: str = "#CBD5E1") -> QLabel:
            lbl = QLabel(text, sb)
            lbl.setStyleSheet(
                f"color: {color}; background-color: #20242E; border: 1px solid rgba(255, 255, 255, 0.08); "
                f"border-radius: 5px; padding: 1px 8px; font-size: 10px; font-weight: 600;"
            )
            return lbl

        self.lbl_tech_fps = _make_pill("🎬 Vidéo : Veille", "#94A3B8")
        self.lbl_tech_audio = _make_pill("🔊 Audio : Prêt (WASAPI)", "#A7F3D0")
        self.lbl_tech_net = _make_pill("📡 OSC / MIDI : --", "#BAE6FD")
        self.lbl_tech_autosave = _make_pill("💾 Autosave : En attente", "#CBD5E1")
        self.btn_tech_offline = QPushButton("✓ Médias OK", sb)
        self.btn_tech_offline.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tech_offline.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_tech_offline.setFixedHeight(19)
        self.btn_tech_offline.setToolTip("État de disponibilité des fichiers médias (cliquer pour ouvrir le Média Bin)")
        self.btn_tech_offline.setStyleSheet("""
            QPushButton {
                background-color: #1F3A2F;
                color: #A7F3D0;
                border: 1px solid rgba(104, 211, 145, 0.40);
                border-radius: 5px;
                padding: 0px 8px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover { border-color: #68D391; }
        """)
        self.btn_tech_offline.clicked.connect(lambda: self.set_media_bin_visible(True))

        sb.addWidget(self.lbl_tech_fps)
        sb.addWidget(self.lbl_tech_audio)
        sb.addWidget(self.lbl_tech_net)
        sb.addPermanentWidget(self.lbl_tech_autosave)
        sb.addPermanentWidget(self.btn_tech_offline)
        self.setStatusBar(sb)

        vis = bool(getattr(self.model.settings, "show_tech_status_bar", False))
        sb.setVisible(vis)

        self._tech_status_timer = QTimer(self)
        self._tech_status_timer.setInterval(750)
        self._tech_status_timer.timeout.connect(self._refresh_tech_status_bar)
        self._tech_status_timer.start()

    def set_tech_status_bar_visible(self, visible: bool):
        vis = bool(visible)
        self.model.settings.show_tech_status_bar = vis
        if hasattr(self, "tech_status_bar") and self.tech_status_bar is not None:
            self.tech_status_bar.setVisible(vis)
        if hasattr(self, "act_toggle_tech_statusbar") and self.act_toggle_tech_statusbar is not None:
            self.act_toggle_tech_statusbar.blockSignals(True)
            self.act_toggle_tech_statusbar.setChecked(vis)
            self.act_toggle_tech_statusbar.blockSignals(False)
        if vis:
            self._refresh_tech_status_bar()
        self.model.save_settings()

    def _refresh_tech_status_bar(self):
        """Met à jour de façon légère et fiable la barre d'état technique lorsqu'elle est affichée."""
        if not hasattr(self, "tech_status_bar") or not self.tech_status_bar.isVisible():
            return

        # 1. FPS vidéo réel (sortie OpenGL)
        fps, state = get_stage_render_fps()
        if state == "output":
            fps_txt = f"🎬 Output : {fps:.0f} FPS"
            fps_col = "#A7F3D0" if fps >= 24.0 else "#FBD38D"
        elif state == "preview":
            fps_txt = f"🎬 Preview : {fps:.0f} FPS"
            fps_col = "#BAE6FD"
        elif state == "veille":
            fps_txt = "🎬 Vidéo : Veille (0 FPS)"
            fps_col = "#94A3B8"
        else:
            fps_txt = "🎬 Sortie : Fermée"
            fps_col = "#94A3B8"
        self.lbl_tech_fps.setText(fps_txt)
        self.lbl_tech_fps.setStyleSheet(
            f"color: {fps_col}; background-color: #20242E; border: 1px solid rgba(255, 255, 255, 0.08); "
            f"border-radius: 5px; padding: 1px 8px; font-size: 10px; font-weight: 600;"
        )

        # 2. Moteur Audio
        aud_txt, aud_act = self.engine.get_audio_engine_status()
        aud_col = "#68D391" if aud_act else "#CBD5E1"
        self.lbl_tech_audio.setText(f"🔊 {aud_txt}")
        self.lbl_tech_audio.setStyleSheet(
            f"color: {aud_col}; background-color: #20242E; border: 1px solid rgba(255, 255, 255, 0.08); "
            f"border-radius: 5px; padding: 1px 8px; font-size: 10px; font-weight: 600;"
        )

        # 3. État OSC / Companion / MIDI
        osc_ok = bool(getattr(self.network, "osc_ok", False))
        osc_port = int(getattr(self.network, "listen_port", self.model.osc_listen_port))
        recent_rx = (time.monotonic() - float(getattr(self.network, "last_osc_rx_ts", 0.0))) < 2.5
        osc_str = f"OSC/Companion :{osc_port} {'● RX' if recent_rx else ('OK' if osc_ok else 'OFF')}"
        midi_open = bool(getattr(self.midi, "_is_open", False))
        midi_name = str(getattr(self.midi, "_active_device_name", "") or "")
        midi_short = (midi_name[:18] + "…") if len(midi_name) > 19 else midi_name
        midi_str = f"MIDI : {midi_short}" if (midi_open and midi_short) else "MIDI : Veille"
        net_col = "#A7F3D0" if recent_rx else ("#BAE6FD" if osc_ok else "#FEB2B2")
        self.lbl_tech_net.setText(f"📡 {osc_str}  •  {midi_str}")
        self.lbl_tech_net.setStyleSheet(
            f"color: {net_col}; background-color: #20242E; border: 1px solid rgba(255, 255, 255, 0.08); "
            f"border-radius: 5px; padding: 1px 8px; font-size: 10px; font-weight: 600;"
        )

        # 4. Dernière Autosave
        if not bool(getattr(self.model.settings, "autosave_enabled", True)):
            as_txt = "💾 Autosave : Désactivée"
            as_col = "#94A3B8"
        elif self.model.last_autosave_time:
            as_txt = f"💾 Autosave : {self.model.last_autosave_time}"
            as_col = "#A7F3D0"
        else:
            as_txt = "💾 Autosave : Prête (5 min)"
            as_col = "#CBD5E1"
        self.lbl_tech_autosave.setText(as_txt)
        self.lbl_tech_autosave.setStyleSheet(
            f"color: {as_col}; background-color: #20242E; border: 1px solid rgba(255, 255, 255, 0.08); "
            f"border-radius: 5px; padding: 1px 8px; font-size: 10px; font-weight: 600;"
        )

        # 5. Médias introuvables (Offline)
        offline_n = self.model.count_all_offline_media()
        if offline_n > 0:
            self.btn_tech_offline.setText(f"⚠ {offline_n} média{'s' if offline_n > 1 else ''} Offline")
            self.btn_tech_offline.setStyleSheet("""
                QPushButton {
                    background-color: #632B30;
                    color: #FFF5F5;
                    border: 1px solid #FEB2B2;
                    border-radius: 5px;
                    padding: 0px 8px;
                    font-size: 10px;
                    font-weight: 700;
                }
                QPushButton:hover { background-color: #7A353B; }
            """)
        else:
            self.btn_tech_offline.setText("✓ Médias OK")
            self.btn_tech_offline.setStyleSheet("""
                QPushButton {
                    background-color: #1F3A2F;
                    color: #A7F3D0;
                    border: 1px solid rgba(104, 211, 145, 0.40);
                    border-radius: 5px;
                    padding: 0px 8px;
                    font-size: 10px;
                    font-weight: 700;
                }
                QPushButton:hover { border-color: #68D391; }
            """)

    def _apply_inspector_show_lock(self, locked: bool):
        """Passe tous les champs de l'Inspecteur Contextuel en lecture seule lorsque Show Lock est actif,
        tout en laissant la navigation entre onglets et le défilement pleinement consultables."""
        locked = bool(locked)
        roots: List[QWidget] = []
        if hasattr(self, "inspector_tabs") and self.inspector_tabs is not None:
            for i in range(self.inspector_tabs.count()):
                w = self.inspector_tabs.widget(i)
                if isinstance(w, QScrollArea) and w.widget() is not None:
                    roots.append(w.widget())
                elif w is not None:
                    roots.append(w)
        if hasattr(self, "layer_inspector_card") and self.layer_inspector_card is not None:
            roots.append(self.layer_inspector_card)

        for root in roots:
            root.setEnabled(True)
            for child in root.findChildren(QWidget):
                if isinstance(child, (QLineEdit, QPlainTextEdit)):
                    child.setReadOnly(locked)
                elif isinstance(child, (QSpinBox, QDoubleSpinBox)):
                    child.setReadOnly(locked)
                    child.setButtonSymbols(
                        QSpinBox.ButtonSymbols.NoButtons if locked else QSpinBox.ButtonSymbols.UpDownArrows
                    )
                elif isinstance(child, (QComboBox, QSlider, QCheckBox, QPushButton, WaveformTrimWidget)):
                    if isinstance(child, QPushButton) and child.text() == "✕ Cue":
                        continue
                    child.setEnabled(not locked)

    def set_show_lock(self, locked: bool):
        """Active ou désactive le mode 'Show Lock' : bloque le glisser-déposer, la suppression (Suppr) et l'édition
        (Cue List, Dashboard, Cart, Inspecteur en lecture seule, Mapping, Masques) tout en laissant 100 % actifs
        GO/Espace, Pause, Stop/PANIC, les faders Live Layers, le déclenchement des pads Cart et OSC/MIDI."""
        locked = bool(locked)
        if locked == self._show_lock_active:
            return
        self._show_lock_active = locked
        if hasattr(self, "key_filter") and self.key_filter is not None:
            self.key_filter.show_lock_active = locked

        if hasattr(self, "btn_show_lock") and self.btn_show_lock is not None:
            self.btn_show_lock.blockSignals(True)
            self.btn_show_lock.setChecked(locked)
            self.btn_show_lock.setText("🔒 LOCKED" if locked else "🔓 Lock")
            self.btn_show_lock.blockSignals(False)
        if hasattr(self, "act_toggle_show_lock") and self.act_toggle_show_lock is not None:
            self.act_toggle_show_lock.blockSignals(True)
            self.act_toggle_show_lock.setChecked(locked)
            self.act_toggle_show_lock.blockSignals(False)

        # 1. Cue List & Barre d'ajout rapide (bloque drag & drop, Suppr, F2)
        if hasattr(self, "cue_table") and self.cue_table is not None:
            self.cue_table.set_edit_locked(locked)
        if hasattr(self, "quick_toolbar") and self.quick_toolbar is not None:
            self.quick_toolbar.setEnabled(not locked)

        # 2. Cartouchier (bloque drag & drop, édition, suppression mais conserve le déclenchement des pads actif)
        if hasattr(self, "cart_widget") and self.cart_widget is not None:
            self.cart_widget.set_show_lock(locked)

        # 3. Inspecteur Contextuel : lecture seule sur tous les champs (onglets et défilement restent navigables)
        self._apply_inspector_show_lock(locked)
        if not locked:
            self._load_cue_into_inspector(self.model.current_cue())

        # 4. Média Bin verrouillé ; Live Layer Stack garde les faders / niveaux et la visibilité 100 % opérationnels
        if hasattr(self, "media_bin_widget") and self.media_bin_widget is not None:
            self.media_bin_widget.setEnabled(not locked)
        if hasattr(self, "layer_stack_panel") and self.layer_stack_panel is not None:
            self.layer_stack_panel.setEnabled(True)
            self.layer_stack_panel.set_show_lock(locked)

        # 5. Dashboard (bloque drag & drop, Suppr, structure) & Boutons Mapping / Masques
        if hasattr(self, "dashboard_widget") and self.dashboard_widget is not None:
            self.dashboard_widget.set_show_lock(locked)
        if hasattr(self, "preview_panel") and self.preview_panel is not None:
            for attr in ("btn_map", "btn_mask"):
                b = getattr(self.preview_panel, attr, None)
                if b is not None:
                    b.setEnabled(not locked)

        # 6. Actions d'historique (Undo / Redo / Historique) dans le menu Édition & Keypad
        self._on_main_history_changed(self.model.can_undo(), self.model.can_redo())
        if hasattr(self, "act_menu_history") and self.act_menu_history is not None:
            self.act_menu_history.setEnabled(not locked)
        if getattr(self, "_keypad_dialog", None) is not None:
            self._keypad_dialog.set_show_lock_state(locked)

        self._update_window_title()
        self._emit_feedback_transport()
        if not getattr(self, "_suppress_learn_side_effects", False):
            self._learn_record_step({"type": "show_lock", "state": "on" if locked else "off"})
        self.model.log(
            "🔒 SHOW LOCK ACTIVÉ — Édition verrouillée (GO, PAUSE, PANIC, faders Live Layers, pads Cart & OSC/MIDI actifs)"
            if locked
            else "🔓 SHOW LOCK DÉSACTIVÉ — Édition déverrouillée"
        )

    # --------------------------------------------------------------------------
    # 1. BARRE SUPÉRIEURE DE TRANSPORT (STYLE MACOS DARK PASTEL)
    # --------------------------------------------------------------------------
    def _build_top_transport_bar(self, parent_layout: Optional[QVBoxLayout] = None):
        top_frame = QFrame(self)
        top_frame.setObjectName("TopBarFrame")
        top_frame.setFixedHeight(72)
        hbox = QHBoxLayout(top_frame)
        hbox.setContentsMargins(12, 8, 12, 8)
        hbox.setSpacing(8)

        # Icône vectorielle QStack en haut à gauche (clic = ouvre l'écran d'accueil QStack)
        self.top_logo_widget = QStackLogoWidget(variant="icon", show_subtitle=False, parent=top_frame)
        self.top_logo_widget.setFixedSize(42, 42)
        self.top_logo_widget.setCursor(Qt.CursorShape.PointingHandCursor)
        self.top_logo_widget.setToolTip(f"{QSTACK_APP_NAME} v{QSTACK_VERSION} — Cliquez pour ouvrir l'écran d'accueil & les projets récents (.qst)")
        self.top_logo_widget.mousePressEvent = lambda e: self.open_startup_dialog()
        hbox.addWidget(self.top_logo_widget)

        # Bouton GO (Vert sauge / menthe pastel doux — reste immédiatement identifiable)
        self.btn_go = QPushButton("", top_frame)
        self.btn_go.setMinimumSize(88, 52)
        self.btn_go.setMaximumHeight(52)
        self.btn_go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_go.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        go_layout = QVBoxLayout(self.btn_go)
        go_layout.setContentsMargins(6, 3, 6, 3)
        go_layout.setSpacing(0)
        self.lbl_go_main = AutoFitLabel("GO", self.btn_go, max_px=20, min_px=12, bold=True)
        self.lbl_go_main.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_go_main.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_go_sub = AutoFitLabel("Espace", self.btn_go, max_px=9, min_px=7, bold=True)
        self.lbl_go_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_go_sub.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        go_layout.addWidget(self.lbl_go_main, 3)
        go_layout.addWidget(self.lbl_go_sub, 2)
        self._set_go_button_style(locked=False)
        self.btn_go.clicked.connect(self._trigger_go_with_learn)
        hbox.addWidget(self.btn_go)

        # Bouton GO BACK — Line icon compacte (Bleu ardoise pastel doux)
        self.btn_goback = QPushButton("", top_frame)
        self.btn_goback.setIcon(get_line_icon("prev", "#EBF8FF", 20, stroke=2.0))
        self.btn_goback.setIconSize(QSize(20, 20))
        self.btn_goback.setFixedSize(44, 52)
        self.btn_goback.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_goback.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_goback.setToolTip("Cue précédente (Go Back) — Revenir et lancer la Cue précédente\nRaccourci : Retour arrière (Backspace)")
        self.btn_goback.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                border: 1px solid #90CDF4;
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #33537D;
                border-color: #BEE3F8;
            }
            QPushButton:pressed {
                background-color: #1F3450;
            }
        """)
        self.btn_goback.clicked.connect(self.engine.trigger_goback)
        hbox.addWidget(self.btn_goback)

        # Bouton PAUSE / REPRENDRE — Line icon compacte (Ambre miel pastel doux)
        self.btn_pause = QPushButton("", top_frame)
        self.btn_pause.setIconSize(QSize(20, 20))
        self.btn_pause.setFixedSize(44, 52)
        self.btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._set_pause_button_style(paused=False)
        self.btn_pause.clicked.connect(self._trigger_pause_with_learn)
        hbox.addWidget(self.btn_pause)

        # Bouton PANIC / STOP ALL — Line icon compacte (Corail pastel doux)
        self.btn_panic = QPushButton("", top_frame)
        self.btn_panic.setIcon(get_line_icon("stop", "#FFF5F5", 20, stroke=2.0))
        self.btn_panic.setIconSize(QSize(20, 20))
        self.btn_panic.setFixedSize(44, 52)
        self.btn_panic.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_panic.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_panic.setToolTip("PANIC / Stop All — Arrêter toutes les lectures en cours avec fondu d'urgence\nRaccourci : Échap (Esc)")
        self.btn_panic.setStyleSheet("""
            QPushButton {
                background-color: #632B30;
                border: 1px solid #FEB2B2;
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #7A353B;
                border-color: #FED7D7;
            }
            QPushButton:pressed {
                background-color: #4D2024;
            }
        """)
        self.btn_panic.clicked.connect(self._trigger_panic_with_learn)
        hbox.addWidget(self.btn_panic)

        # Afficheur 1 : TEMPS PASSÉ (ÉCOULÉ SUR LA CUE)
        self.el_frame = QFrame(top_frame)
        self.el_frame.setMinimumSize(118, 52)
        self.el_frame.setMaximumHeight(52)
        self.el_frame.setToolTip("Temps écoulé sur la Cue actuellement en cours de lecture au plateau")
        self.el_frame.setStyleSheet("""
            QFrame {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
        """)
        el_layout = QVBoxLayout(self.el_frame)
        el_layout.setContentsMargins(8, 3, 8, 3)
        el_layout.setSpacing(0)
        self.lbl_el_title = AutoFitLabel("TEMPS PASSÉ", self.el_frame, max_px=9, min_px=7, bold=True)
        self.lbl_el_title.setStyleSheet("color: #94A3B8; border: none; background: transparent;")
        self.lbl_elapsed_code = AutoFitLabel("00:00:00.00", self.el_frame, max_px=18, min_px=11, bold=True, mono=True)
        self.lbl_elapsed_code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_elapsed_code.setStyleSheet("color: #90CDF4; border: none; background: transparent;")
        el_layout.addWidget(self.lbl_el_title, 1)
        el_layout.addWidget(self.lbl_elapsed_code, 3)
        hbox.addWidget(self.el_frame, 1)

        # Afficheur 2 : TEMPS RESTANT (COMPTE À REBOURS MÉDIA)
        self.tc_frame = QFrame(top_frame)
        self.tc_frame.setMinimumSize(118, 52)
        self.tc_frame.setMaximumHeight(52)
        self.tc_frame.setToolTip("Temps restant (compte à rebours) avant la fin de la Cue en cours")
        self.tc_frame.setStyleSheet("""
            QFrame {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
        """)
        tc_layout = QVBoxLayout(self.tc_frame)
        tc_layout.setContentsMargins(8, 3, 8, 3)
        tc_layout.setSpacing(0)
        self.lbl_tc_title = AutoFitLabel("TEMPS RESTANT", self.tc_frame, max_px=9, min_px=7, bold=True)
        self.lbl_tc_title.setStyleSheet("color: #94A3B8; border: none; background: transparent;")
        self.lbl_timecode = AutoFitLabel("00:02:45.00", self.tc_frame, max_px=18, min_px=11, bold=True, mono=True)
        self.lbl_timecode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_timecode.setStyleSheet("color: #A7F3D0; border: none; background: transparent;")
        tc_layout.addWidget(self.lbl_tc_title, 1)
        tc_layout.addWidget(self.lbl_timecode, 3)
        hbox.addWidget(self.tc_frame, 1)

        # Afficheur 3 : Horloge Régie (Optionnelle via Paramètres)
        self.clock_frame = QFrame(top_frame)
        self.clock_frame.setMinimumSize(92, 52)
        self.clock_frame.setMaximumHeight(52)
        self.clock_frame.setToolTip("Horloge temps réel de régie — Cliquez pour ouvrir le Planificateur horaire")
        self.clock_frame.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clock_frame.mousePressEvent = lambda _ev: self.open_scheduler_dialog()
        self.clock_frame.setStyleSheet("""
            QFrame {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
        """)
        clock_layout = QVBoxLayout(self.clock_frame)
        clock_layout.setContentsMargins(8, 3, 8, 3)
        clock_layout.setSpacing(0)
        self.lbl_clock_title = AutoFitLabel("HORLOGE", self.clock_frame, max_px=9, min_px=7, bold=True)
        self.lbl_clock_title.setStyleSheet("color: #94A3B8; border: none; background: transparent;")
        self.lbl_wall_clock = AutoFitLabel(datetime.now().strftime("%H:%M:%S"), self.clock_frame, max_px=17, min_px=10, bold=True, mono=True)
        self.lbl_wall_clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_wall_clock.setStyleSheet("color: #F1F5F9; border: none; background: transparent;")
        clock_layout.addWidget(self.lbl_clock_title, 1)
        clock_layout.addWidget(self.lbl_wall_clock, 3)
        hbox.addWidget(self.clock_frame)

        self._wall_clock_timer = QTimer(self)
        self._wall_clock_timer.setInterval(500)
        self._wall_clock_timer.timeout.connect(self._on_wall_clock_tick)
        self._wall_clock_timer.start()

        # Zone centrale : Bandeau EN LECTURE + PROCHAINE CUE + Bascules icônes [Cue List | Dashboard] & [Édition | Show]
        center_col = QVBoxLayout()
        center_col.setContentsMargins(4, 0, 4, 0)
        center_col.setSpacing(4)

        status_banners_row = QHBoxLayout()
        status_banners_row.setSpacing(6)

        self.btn_playing_banner = AutoFitButton(
            "⏹ PLATEAU : Aucune Cue en lecture",
            top_frame,
            max_px=10,
            min_px=8,
            bold=True,
            pad_w=8,
            pad_h=2,
        )
        self.btn_playing_banner.setFixedHeight(22)
        self.btn_playing_banner.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_playing_banner.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_playing_banner.setToolTip(
            "Cue actuellement en cours de lecture au plateau.\nCliquez ici pour cibler immédiatement la Cue active."
        )
        self.btn_playing_banner.clicked.connect(self._jump_to_playing_cue)
        self._on_playing_cue_banner_updated("idle", "⏹ PLATEAU : Aucune Cue en lecture")

        self.lbl_next_cue = AutoFitLabel("✎ SÉLECTION : Cue 1", top_frame, max_px=10, min_px=8, bold=True)
        self.lbl_next_cue.setFixedHeight(22)
        self.lbl_next_cue.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_next_cue.setToolTip("Prochaine Cue sélectionnée prête à être déclenchée au prochain GO (Barre Espace)")
        self.lbl_next_cue.setStyleSheet("""
            background-color: #1B1D23;
            color: #90CDF4;
            border: 1px solid rgba(144, 205, 244, 0.30);
            border-radius: 7px;
            padding: 1px 8px;
        """)

        status_banners_row.addWidget(self.btn_playing_banner, 3)
        status_banners_row.addWidget(self.lbl_next_cue, 2)
        center_col.addLayout(status_banners_row)

        # Ligne des bascules segmentées compactes en line icons : [Cue List | Dashboard] + [Édition | Show]
        switches_row = QHBoxLayout()
        switches_row.setContentsMargins(0, 0, 0, 0)
        switches_row.setSpacing(8)

        # Contrôle segmenté Vues : Cue List / Dashboard
        seg_frame = QFrame(top_frame)
        seg_frame.setFixedHeight(28)
        seg_frame.setStyleSheet("""
            QFrame {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 9px;
            }
        """)
        view_btns_layout = QHBoxLayout(seg_frame)
        view_btns_layout.setContentsMargins(3, 2, 3, 2)
        view_btns_layout.setSpacing(3)

        self.btn_view_cuelist = QPushButton("", seg_frame)
        self.btn_view_cuelist.setIcon(get_line_icon("view_list", "#EBF8FF", 15, stroke=1.9))
        self.btn_view_cuelist.setIconSize(QSize(15, 15))
        self.btn_view_dashboard = QPushButton("", seg_frame)
        self.btn_view_dashboard.setIcon(get_line_icon("view_grid", "#EBF8FF", 15, stroke=1.9))
        self.btn_view_dashboard.setIconSize(QSize(15, 15))

        seg_btn_qss = """
            QPushButton {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 7px;
                padding: 1px 8px;
            }
            QPushButton:checked {
                background-color: #2A4365;
                border: 1px solid #90CDF4;
            }
            QPushButton:hover:!checked {
                background-color: #2B2F3A;
                border-color: rgba(255, 255, 255, 0.14);
            }
        """
        for btn in (self.btn_view_cuelist, self.btn_view_dashboard):
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedSize(44, 22)
            btn.setStyleSheet(seg_btn_qss)
            view_btns_layout.addWidget(btn)

        self.btn_view_cuelist.setChecked(True)
        self.btn_view_cuelist.setToolTip("Vue Cue List — Conduite séquentielle ligne par ligne (Raccourci : Ctrl+1)")
        self.btn_view_dashboard.setToolTip("Vue Dashboard — Matrice colonnes × layers style Millumin (Raccourci : Ctrl+2)")
        self.btn_view_cuelist.clicked.connect(lambda: self.switch_central_view("cuelist"))
        self.btn_view_dashboard.clicked.connect(lambda: self.switch_central_view("dashboard"))
        switches_row.addWidget(seg_frame)

        # Contrôle segmenté Mode de travail : [Édition | Show]
        mode_frame = QFrame(top_frame)
        mode_frame.setFixedHeight(28)
        mode_frame.setStyleSheet("""
            QFrame {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 9px;
            }
        """)
        mode_btns_layout = QHBoxLayout(mode_frame)
        mode_btns_layout.setContentsMargins(3, 2, 3, 2)
        mode_btns_layout.setSpacing(3)

        self.btn_mode_edit = QPushButton("", mode_frame)
        self.btn_mode_edit.setIcon(get_line_icon("mode_edit", "#EBF8FF", 15, stroke=1.9))
        self.btn_mode_edit.setIconSize(QSize(15, 15))
        self.btn_mode_show = QPushButton("", mode_frame)
        self.btn_mode_show.setIcon(get_line_icon("mode_show", "#F0FFF4", 15, stroke=1.9))
        self.btn_mode_show.setIconSize(QSize(15, 15))
        self._workspace_mode = "edit"

        for btn in (self.btn_mode_edit, self.btn_mode_show):
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedSize(44, 22)
        self.btn_mode_edit.setStyleSheet(seg_btn_qss)
        self.btn_mode_show.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 7px;
                padding: 1px 8px;
            }
            QPushButton:checked {
                background-color: #22543D;
                border: 1px solid #68D391;
            }
            QPushButton:hover:!checked {
                background-color: #2B2F3A;
                border-color: rgba(104, 211, 145, 0.35);
            }
        """)
        self.btn_mode_edit.setChecked(True)
        self.btn_mode_edit.setToolTip("Mode Édition — Afficher le Média Bin, l'Inspecteur, le Preview et les outils d'ajout de Cues")
        self.btn_mode_show.setToolTip("Mode Show (Live) — Masquer les panneaux d'édition pour une conduite plein cadre sans distraction")
        self.btn_mode_edit.clicked.connect(lambda: self.set_workspace_mode("edit"))
        self.btn_mode_show.clicked.connect(lambda: self.set_workspace_mode("show"))
        mode_btns_layout.addWidget(self.btn_mode_edit)
        mode_btns_layout.addWidget(self.btn_mode_show)
        switches_row.addWidget(mode_frame)

        # Bouton dédié "Show Lock" (verrouillage sécurité spectacle — Ctrl+L)
        self.btn_show_lock = QPushButton("🔓 Lock", top_frame)
        self.btn_show_lock.setCheckable(True)
        self.btn_show_lock.setChecked(False)
        self.btn_show_lock.setFixedHeight(28)
        self.btn_show_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_show_lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_show_lock.setToolTip(
            "Show Lock (Ctrl+L) — Bloque le glisser-déposer, la suppression (Suppr) et l'édition\n"
            "(Cue List, Dashboard, Cart, Inspecteur en lecture seule, Mapping & Masques).\n"
            "GO/Espace, Pause, Stop/PANIC, les faders Live Layers et le déclenchement des pads Cart restent 100 % actifs."
        )
        self.btn_show_lock.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
                padding: 2px 9px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover:!checked {
                background-color: #363C4D;
                color: #F8FAFC;
                border-color: rgba(251, 211, 141, 0.50);
            }
            QPushButton:checked {
                background-color: #632B30;
                color: #FFF5F5;
                border: 1px solid #FEB2B2;
            }
        """)
        self.btn_show_lock.toggled.connect(self.set_show_lock)
        switches_row.addWidget(self.btn_show_lock)

        # Bouton "Keypad" (clavier virtuel pupitre lumière escamotable / détachable — Ctrl+K)
        self.btn_top_keypad = QPushButton("⌨ Keypad", top_frame)
        self.btn_top_keypad.setCheckable(True)
        self.btn_top_keypad.setChecked(False)
        self.btn_top_keypad.setFixedHeight(28)
        self.btn_top_keypad.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_top_keypad.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_top_keypad.setToolTip(
            "Keypad pupitre lumière (Ctrl+K) — Clavier virtuel détachable (GoTo, Cue, Thru, Time, Fade, Delay, Copy, Move, Label, Delete)"
        )
        self.btn_top_keypad.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(144, 205, 244, 0.25);
                border-radius: 8px;
                padding: 2px 9px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover:!checked {
                background-color: #2A4365;
                color: #FFFFFF;
                border-color: #90CDF4;
            }
            QPushButton:checked {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid #90CDF4;
            }
        """)
        self.btn_top_keypad.clicked.connect(self.toggle_lighting_keypad)
        switches_row.addWidget(self.btn_top_keypad)

        # Bouton "⚡ Macros" (Éditeur de Macros non bloquant — Ctrl+M)
        self.btn_top_macros = QPushButton("⚡ Macros", top_frame)
        self.btn_top_macros.setFixedHeight(28)
        self.btn_top_macros.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_top_macros.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_top_macros.setToolTip(
            "Éditeur de Macros (Ctrl+M) — Séquences multi-étapes (commandes, layers, mire, freeze, OSC/Art-Net/MIDI) & mode Learn"
        )
        self.btn_top_macros.setStyleSheet("""
            QPushButton {
                background-color: #2B253A;
                color: #FAF5FF;
                border: 1px solid rgba(214, 188, 250, 0.35);
                border-radius: 8px;
                padding: 2px 9px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #3C3254;
                color: #FFFFFF;
                border-color: #D6BCFA;
            }
        """)
        self.btn_top_macros.clicked.connect(self.open_macro_editor_dialog)
        switches_row.addWidget(self.btn_top_macros)

        switches_row.addStretch()
        center_col.addLayout(switches_row)
        hbox.addLayout(center_col, 2)

        # Zone droite épurée : Badges réseau compacts + Outils icônes + Recherche
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(4)

        badges_row = QHBoxLayout()
        badges_row.setSpacing(6)
        badges_row.addStretch()

        self.btn_osc_badge = QPushButton("OSC : 53000 OK", top_frame)
        self.btn_osc_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_osc_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_osc_badge.setToolTip("Serveur OSC actif — Cliquez pour configurer le port d'écoute UDP")
        self.btn_osc_badge.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #A7F3D0;
                border: 1px solid rgba(104, 211, 145, 0.45);
                border-radius: 7px;
                padding: 1px 8px;
                font-weight: 600;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #2A684B;
                color: #F0FFF4;
            }
        """)
        self.btn_osc_badge.clicked.connect(self._prompt_osc_port)

        self.lbl_artnet_badge = QLabel("Art-Net : Univ 0 ●", top_frame)
        self.lbl_artnet_badge.setToolTip("Sortie Art-Net DMX active (Port UDP 6454)")
        self.lbl_artnet_badge.setStyleSheet("""
            background-color: #3D2E29;
            color: #FED7AA;
            border: 1px solid rgba(253, 186, 116, 0.40);
            border-radius: 7px;
            padding: 1px 8px;
            font-weight: 600;
            font-size: 10px;
        """)

        badges_row.addWidget(self.btn_osc_badge)
        badges_row.addWidget(self.lbl_artnet_badge)
        right_col.addLayout(badges_row)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(6)
        tools_row.addStretch()

        self.btn_blackout = QPushButton("", top_frame)
        self.btn_blackout.setCheckable(True)
        self.btn_blackout.setIconSize(QSize(16, 16))
        self.btn_blackout.setFixedSize(32, 28)
        self.btn_blackout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_blackout.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._set_blackout_button_style(False)
        self.btn_blackout.clicked.connect(self.engine.force_blackout_screen)

        self.btn_midi = QPushButton("", top_frame)
        self.btn_midi.setIcon(get_line_icon("midi", "#D6BCFA", 16, stroke=1.8))
        self.btn_midi.setIconSize(QSize(16, 16))
        self.btn_midi.setFixedSize(30, 28)
        self.btn_midi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_midi.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_midi.setToolTip("Studio MIDI (MIDI Learn) — Associer un contrôleur MIDI aux actions de régie")
        self.btn_midi.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(214, 188, 250, 0.25);
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #3C3254;
                border-color: #D6BCFA;
            }
        """)
        self.btn_midi.clicked.connect(self.open_midi_dialog)

        self.btn_cfg = QPushButton("", top_frame)
        self.btn_cfg.setIcon(get_line_icon("settings", "#E2E8F0", 16, stroke=1.8))
        self.btn_cfg.setIconSize(QSize(16, 16))
        self.btn_cfg.setFixedSize(30, 28)
        self.btn_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cfg.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_cfg.setToolTip("Paramètres de l'application (Audio, Vidéo, Timecode, Thème, Raccourcis)")
        self.btn_cfg.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #2A4365;
                border-color: #90CDF4;
            }
        """)
        self.btn_cfg.clicked.connect(self.open_settings_dialog)

        self.search_edit = QLineEdit(top_frame)
        self.search_edit.setPlaceholderText("Filtrer...")
        self.search_edit.setToolTip("Filtrer rapidement les Cues par numéro, nom, fichier ou note de régie")
        self.search_edit.setFixedWidth(96)
        self.search_edit.setFixedHeight(28)
        self.search_edit.textChanged.connect(self._filter_cue_table)

        self.btn_theme_toggle = QPushButton("☀", top_frame)
        self.btn_theme_toggle.setFixedSize(30, 28)
        self.btn_theme_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_theme_toggle.setToolTip("Basculer entre le thème Sombre et le thème Clair")
        self.btn_theme_toggle.clicked.connect(self.toggle_light_dark_theme)
        self.btn_theme_toggle.hide()

        tools_row.addWidget(self.btn_blackout)
        tools_row.addWidget(self.btn_midi)
        tools_row.addWidget(self.btn_cfg)
        tools_row.addWidget(self.search_edit)
        right_col.addLayout(tools_row)

        hbox.addLayout(right_col)
        if parent_layout is not None:
            parent_layout.addWidget(top_frame)
        else:
            self.top_transport_toolbar = QToolBar("Barre de Transport Régie", self)
            self.top_transport_toolbar.setMovable(False)
            self.top_transport_toolbar.setFloatable(False)
            self.top_transport_toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
            self.top_transport_toolbar.setStyleSheet("QToolBar { border: none; padding: 0px; spacing: 0px; background: #23262F; }")
            self.top_transport_toolbar.addWidget(top_frame)
            self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.top_transport_toolbar)

    def _on_main_history_changed(self, can_undo: bool, can_redo: bool):
        locked = bool(getattr(self, "_show_lock_active", False))
        u_lbl = self.model.undo_Action_label() if can_undo else ""
        r_lbl = self.model.redo_action_label() if can_redo else ""
        if hasattr(self, "act_menu_undo") and self.act_menu_undo is not None:
            self.act_menu_undo.setEnabled(bool(can_undo) and not locked)
            self.act_menu_undo.setText(f"↩ Annuler : {u_lbl}\tCtrl+Z" if u_lbl else "↩ Annuler\tCtrl+Z")
        if hasattr(self, "act_menu_redo") and self.act_menu_redo is not None:
            self.act_menu_redo.setEnabled(bool(can_redo) and not locked)
            self.act_menu_redo.setText(
                f"↪ Rétablir : {r_lbl}\tCtrl+Y / Ctrl+Maj+Z" if r_lbl else "↪ Rétablir\tCtrl+Y / Ctrl+Maj+Z"
            )

    def _set_go_button_style(self, locked: bool):
        if locked:
            self.lbl_go_main.max_px = 13
            self.lbl_go_main.setStyleSheet("color: #CBD5E1; background: transparent; border: none;")
            self.lbl_go_main.setText("GO")
            self.lbl_go_sub.max_px = 9
            self.lbl_go_sub.setStyleSheet("color: #94A3B8; background: transparent; border: none;")
            self.lbl_go_sub.setText("Saisie...")
            self.btn_go.setToolTip("Champ texte actif : cliquez sur GO pour reprendre la main et déclencher la Cue sélectionnée")
            self.btn_go.setStyleSheet("""
                QPushButton {
                    background-color: #2B2F3A;
                    border: 1px solid rgba(255, 255, 255, 0.14);
                    border-radius: 8px;
                }
            """)
        else:
            self.lbl_go_main.max_px = 21
            self.lbl_go_main.setStyleSheet("color: #F0FFF4; background: transparent; border: none;")
            self.lbl_go_main.setText("GO")
            self.lbl_go_sub.max_px = 9
            self.lbl_go_sub.setStyleSheet("color: #C6F6D5; background: transparent; border: none;")
            self.lbl_go_sub.setText("Espace")
            self.btn_go.setToolTip("GO — Déclencher la Cue sélectionnée et avancer vers la suivante\nRaccourci : Barre Espace")
            self.btn_go.setStyleSheet("""
                QPushButton {
                    background-color: #22543D;
                    border: 1px solid #68D391;
                    border-radius: 8px;
                }
                QPushButton:hover {
                    background-color: #2A684B;
                    border-color: #9AE6B4;
                }
                QPushButton:pressed {
                    background-color: #1A402E;
                }
            """)

    def _set_pause_button_style(self, paused: bool):
        if paused:
            self.btn_pause.setText("")
            self.btn_pause.setIcon(get_line_icon("play", "#FFFBEB", 20, stroke=2.0))
            self.btn_pause.setToolTip("EN PAUSE — Cliquer pour reprendre la lecture\nRaccourci : Touche P")
            self.btn_pause.setStyleSheet("""
                QPushButton {
                    background-color: #7A5424;
                    border: 1px solid #FDE68A;
                    border-radius: 8px;
                }
                QPushButton:hover {
                    background-color: #8F632C;
                }
            """)
        else:
            self.btn_pause.setText("")
            self.btn_pause.setIcon(get_line_icon("pause", "#FFFBEB", 20, stroke=2.0))
            self.btn_pause.setToolTip("Pause / Reprendre la lecture en cours\nRaccourci : Touche P")
            self.btn_pause.setStyleSheet("""
                QPushButton {
                    background-color: #5F4322;
                    border: 1px solid #FBD38D;
                    border-radius: 8px;
                }
                QPushButton:hover {
                    background-color: #72512A;
                    border-color: #FEEBC8;
                }
                QPushButton:pressed {
                    background-color: #4A3319;
                }
            """)

    def _set_blackout_button_style(self, active: bool):
        if hasattr(self, "btn_blackout") and self.btn_blackout is not None:
            self.btn_blackout.blockSignals(True)
            self.btn_blackout.setChecked(active)
            self.btn_blackout.blockSignals(False)
            if active:
                self.btn_blackout.setText("")
                self.btn_blackout.setIcon(get_line_icon("blackout", "#FFF5F5", 16, stroke=2.0))
                self.btn_blackout.setToolTip(
                    "NOIR VIDÉO ACTIF (Mode Toggle)\nCliquez à nouveau pour retirer le Noir forcé et rétablir l'image vidéo."
                )
                self.btn_blackout.setStyleSheet("""
                    QPushButton {
                        background-color: #632B30;
                        border: 1px solid #FEB2B2;
                        border-radius: 8px;
                    }
                    QPushButton:hover {
                        background-color: #7A353B;
                        border-color: #FED7D7;
                    }
                """)
            else:
                self.btn_blackout.setText("")
                self.btn_blackout.setIcon(get_line_icon("blackout", "#CBD5E1", 16, stroke=1.8))
                self.btn_blackout.setToolTip(
                    "Noir Vidéo / Blackout (Mode Toggle)\nCliquez pour forcer un écran Noir sur la sortie Vidéo/Image, recliquez pour le retirer."
                )
                self.btn_blackout.setStyleSheet("""
                    QPushButton {
                        background-color: #2B2F3A;
                        border: 1px solid rgba(255, 255, 255, 0.10);
                        border-radius: 8px;
                    }
                    QPushButton:hover {
                        background-color: #353B48;
                        border-color: rgba(254, 178, 178, 0.50);
                    }
                """)
        if hasattr(self, "preview_panel") and self.preview_panel is not None:
            self.preview_panel.refresh_preview()
        if hasattr(self, "running_stage_panel") and self.running_stage_panel is not None:
            self.running_stage_panel.refresh()
        if hasattr(self, "act_menu_blackout") and self.act_menu_blackout is not None:
            self.act_menu_blackout.blockSignals(True)
            self.act_menu_blackout.setChecked(active)
            self.act_menu_blackout.setText(
                "🟥 Retirer le Noir Régie (Blackout Actif)"
                if active
                else "⬛ Activer le Noir Régie (Blackout Vidéo — Mode Toggle)"
            )
            self.act_menu_blackout.blockSignals(False)

    def _on_text_focus_lock_changed(self, locked: bool):
        """Désactive le raccourci Barre Espace du GO si un QLineEdit a le focus clavier,
        tout en laissant le clic souris sur GO capable de reprendre la main."""
        self._set_go_button_style(locked)

    def _notify_dashboard_layout_changed(self):
        """Force le recalcul immédiat du défilement horizontal du Dashboard après repli/dépli d'un panneau latéral."""
        dash = getattr(self, "dashboard_widget", None)
        if dash is not None and hasattr(dash, "sync_horizontal_scrollbar"):
            QTimer.singleShot(0, dash.sync_horizontal_scrollbar)

    def _capture_dock_widths(self):
        """Mémorise les largeurs actuelles des panneaux latéraux déployés avant repli ou sauvegarde."""
        widths = getattr(self, "_saved_dock_widths", None)
        if not isinstance(widths, dict):
            widths = {}
            self._saved_dock_widths = widths
        if (
            hasattr(self, "media_bin_widget")
            and self.media_bin_widget is not None
            and not getattr(self, "_media_bin_on_secondary", False)
            and not self.media_bin_widget.isHidden()
        ):
            bw = int(self.media_bin_widget.width() or 0)
            if bw >= 180:
                widths["media_bin"] = min(420, bw)
        right_widths = []
        for k, attr in (("preview", "dock_preview"), ("inspector", "dock_inspector"), ("layers", "dock_layers")):
            dock = getattr(self, attr, None)
            if (
                dock is not None
                and not dock.isHidden()
                and not dock.isFloating()
                and not self.is_panel_on_secondary(k)
            ):
                dw = int(dock.width() or 0)
                if dw >= 240:
                    widths[k] = min(900, dw)
                    right_widths.append(widths[k])
        if right_widths:
            widths["right_column"] = max(right_widths)
        return widths

    def _persist_drawer_states_to_settings(self, save_now: bool = True):
        """Synchronise l'état des tiroirs latéraux (repliés/dépliés + largeurs) dans AppSettings / settings.json."""
        cfg = self.model.settings
        widths = self._capture_dock_widths()
        cfg.saved_dock_widths = dict(widths)
        if hasattr(self, "media_bin_widget") and self.media_bin_widget is not None and not getattr(self, "_media_bin_on_secondary", False):
            cfg.media_bin_collapsed = bool(self.media_bin_widget.isHidden())
        collapsed_keys = set(getattr(self, "_collapsed_right_docks", set()))
        for k, attr in (
            ("preview", "dock_preview"),
            ("inspector", "dock_inspector"),
            ("layers", "dock_layers"),
            ("console", "dock_console"),
            ("media_bin", "dock_media_bin"),
        ):
            dock = getattr(self, attr, None)
            if dock is not None and getattr(dock, "_is_inline_collapsed", False):
                collapsed_keys.add(k)
        cfg.collapsed_docks = sorted(collapsed_keys)
        cfg.right_panel_collapsed = bool(
            not self._is_right_panel_visible()
            and bool(getattr(self, "_collapsed_right_docks", set()))
        )
        if save_now and not getattr(self, "_restoring_layout", False):
            try:
                self.model.save_settings()
            except Exception:
                pass

    def set_media_bin_visible(self, visible: bool, persist: bool = True):
        """Replie ou déploie le panneau latéral gauche MÉDIA BIN en tiroir minimaliste (bandeau vertical '▸ BIN' si replié)."""
        vis = bool(visible)
        if getattr(self, "_media_bin_on_secondary", False):
            return
        if not vis:
            self._capture_dock_widths()
        if hasattr(self, "media_bin_widget") and self.media_bin_widget is not None:
            if vis:
                saved_w = max(180, min(420, int(self._saved_dock_widths.get("media_bin", 235) or 235)))
                self.media_bin_widget.setFixedWidth(saved_w)
            self.media_bin_widget.setVisible(vis)
        if hasattr(self, "btn_bin_collapse_handle") and self.btn_bin_collapse_handle is not None:
            if vis:
                self.btn_bin_collapse_handle.set_drawer_state(
                    label="BIN",
                    chevron="◂",
                    chevron_only=True,
                    tooltip="Replier le panneau MÉDIA BIN",
                )
            else:
                self.btn_bin_collapse_handle.set_drawer_state(
                    label="BIN",
                    chevron="▸",
                    chevron_only=False,
                    tooltip="Cliquer pour redéployer le panneau MÉDIA BIN",
                )
        self._persist_drawer_states_to_settings(save_now=persist)
        self._notify_dashboard_layout_changed()

    def _is_right_panel_visible(self) -> bool:
        """Retourne True si au moins un module ancré de la colonne de droite (Preview, Inspecteur ou Layers) est visible sur l'Écran 1."""
        for k, attr in (("preview", "dock_preview"), ("inspector", "dock_inspector"), ("layers", "dock_layers")):
            dock = getattr(self, attr, None)
            if dock is not None and not dock.isHidden() and not dock.isFloating() and not self.is_panel_on_secondary(k):
                return True
        return False

    def _sync_right_collapse_handle(self):
        """Synchronise le rail vertical de tiroir à droite (languette globale ▸/◂ + bandeaux verticaux des docks repliés)."""
        btn = getattr(self, "btn_right_collapse_handle", None)
        rail = getattr(self, "right_drawer_rail_widget", None)
        rail_layout = getattr(self, "_right_drawer_rail_layout", None)
        if btn is None or rail is None or rail_layout is None:
            return

        vis = self._is_right_panel_visible()
        collapsed_set = getattr(self, "_collapsed_right_docks", set())
        drawer_btns = getattr(self, "_right_drawer_buttons", {})

        active_pills = []
        for k in ("preview", "inspector", "layers"):
            pill = drawer_btns.get(k)
            if pill is None:
                continue
            show_pill = (k in collapsed_set) and (not self.is_panel_on_secondary(k))
            pill.setVisible(show_pill)
            if show_pill:
                active_pills.append(pill)

        spacer = getattr(self, "_right_drawer_spacer_item", None)
        if active_pills:
            # Mode tiroir avec bandeaux verticaux individuels (26 px de large) + bouton global en haut
            btn.set_drawer_state(
                label="",
                chevron="▸" if vis else "◂",
                chevron_only=True,
                tooltip=(
                    "Replier toute la colonne de droite"
                    if vis
                    else "Tout redéployer (colonne de droite)"
                ),
            )
            btn.setFixedWidth(26)
            btn.setFixedHeight(28)
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            rail_layout.setStretch(0, 0)
            if spacer is not None:
                spacer.changeSize(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
            rail.setFixedWidth(26)
        elif vis:
            # Tous les panneaux droits actifs sont déployés : fine languette ▸ de 15 px
            btn.set_drawer_state(
                label="PANNEAUX",
                chevron="▸",
                chevron_only=True,
                tooltip="Replier la colonne de droite (Sortie Vidéo, Inspecteur & Live Layers)",
            )
            btn.setMinimumHeight(28)
            btn.setMaximumHeight(16777215)
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            rail_layout.setStretch(0, 1)
            if spacer is not None:
                spacer.changeSize(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum)
            rail.setFixedWidth(15)
        else:
            # Colonne droite entièrement masquée (sans tiroir individuel) : bandeau vertical cliquable "◂ PANNEAUX"
            btn.set_drawer_state(
                label="PANNEAUX",
                chevron="◂",
                chevron_only=False,
                tooltip="Déployer la colonne de droite (Sortie Vidéo, Inspecteur & Live Layers)",
            )
            btn.setMinimumHeight(96)
            btn.setMaximumHeight(16777215)
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            rail_layout.setStretch(0, 1)
            if spacer is not None:
                spacer.changeSize(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum)
            rail.setFixedWidth(26)
        rail_layout.invalidate()

    def _on_dock_collapse_requested(self, dock: StageDockPanel):
        """Gère le clic sur le bouton chevron (▸ / ▾) de la barre de titre d'un panneau dockable."""
        if dock is None:
            return
        pk = getattr(dock, "panel_key", "")
        # Panneaux de la colonne de droite ancrés sur l'Écran 1 -> repli en tiroir vertical sur le bord droit
        if (
            pk in ("preview", "inspector", "layers")
            and not dock.isFloating()
            and not self.is_panel_on_secondary(pk)
            and self.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
        ):
            self.set_dock_collapsed(pk, True, persist=True)
            return
        # Panneaux flottants, bas (Console Log) ou Écran 2 -> repli inline vers leur barre de titre compacte
        dock.set_inline_collapsed(not getattr(dock, "_is_inline_collapsed", False))
        self._persist_drawer_states_to_settings(save_now=True)
        self._notify_dashboard_layout_changed()

    def set_dock_collapsed(self, panel_key: str, collapsed: bool, persist: bool = True):
        """Replie ou redéploie individuellement un dock de la colonne droite (preview, inspector, layers) en tiroir vertical."""
        dmap = self._get_dock_map()
        if panel_key not in dmap:
            return
        dock, attr_name = dmap[panel_key]
        cfg = self.model.settings
        want_collapse = bool(collapsed)

        if want_collapse:
            self._capture_dock_widths()
            if dock.isFloating() or self.is_panel_on_secondary(panel_key):
                dock.set_inline_collapsed(True)
            else:
                self._collapsed_right_docks.add(panel_key)
                dock.set_inline_collapsed(False)
                dock.hide()
        else:
            self._collapsed_right_docks.discard(panel_key)
            dock.set_inline_collapsed(False)
            if not self.is_panel_on_secondary(panel_key):
                dock.setFloating(False)
                if self.dockWidgetArea(dock) == Qt.DockWidgetArea.NoDockWidgetArea:
                    self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            dock.show()
            dock.raise_()
            setattr(cfg, attr_name, True)
            if not dock.isFloating() and not self.is_panel_on_secondary(panel_key):
                saved_w = max(
                    350,
                    min(
                        900,
                        int(
                            self._saved_dock_widths.get(
                                panel_key,
                                self._saved_dock_widths.get("right_column", 370),
                            )
                            or 370
                        ),
                    ),
                )
                try:
                    self.resizeDocks([dock], [saved_w], Qt.Orientation.Horizontal)
                except Exception:
                    pass
                if panel_key == "preview":
                    self._sync_right_top_dock_min_size()

        self._sync_module_buttons()
        self._persist_drawer_states_to_settings(save_now=persist)
        self._notify_dashboard_layout_changed()

    def set_right_panel_visible(self, visible: bool, persist: bool = True):
        """Replie ou déploie l'ensemble de la colonne de droite (Sortie Vidéo, Inspecteur & Live Layers) en 1 clic."""
        vis = bool(visible)
        cfg = self.model.settings
        right_map = [
            ("preview", self.dock_preview, "show_preview_panel"),
            ("inspector", self.dock_inspector, "show_inspector"),
            ("layers", self.dock_layers, "show_layer_stack_panel"),
        ]
        if not vis:
            self._capture_dock_widths()
            saved = {
                k: ((not d.isHidden()) or (k in self._collapsed_right_docks))
                for k, d, _ in right_map
                if not self.is_panel_on_secondary(k)
            }
            if any(saved.values()):
                self._saved_right_docks = {
                    k: bool(saved.get(k, False)) for k in ("preview", "inspector", "layers")
                }
            for k, dock, _ in right_map:
                if not dock.isFloating() and not self.is_panel_on_secondary(k):
                    if not dock.isHidden() or k in self._collapsed_right_docks:
                        self._collapsed_right_docks.add(k)
                    dock.hide()
        else:
            to_restore = set(self._collapsed_right_docks)
            if not to_restore:
                saved = getattr(self, "_saved_right_docks", None) or {"preview": True, "inspector": True, "layers": True}
                to_restore = {k for k, v in saved.items() if v}
                if not to_restore:
                    to_restore = {"preview", "inspector", "layers"}

            restored_docks = []
            for k, dock, attr_name in right_map:
                if self.is_panel_on_secondary(k):
                    continue
                if k in to_restore:
                    self._collapsed_right_docks.discard(k)
                    dock.set_inline_collapsed(False)
                    dock.setFloating(False)
                    if self.dockWidgetArea(dock) == Qt.DockWidgetArea.NoDockWidgetArea:
                        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
                    dock.show()
                    setattr(cfg, attr_name, True)
                    restored_docks.append(dock)

            if restored_docks:
                saved_col_w = max(350, min(900, int(self._saved_dock_widths.get("right_column", 370) or 370)))
                try:
                    self.resizeDocks(restored_docks, [saved_col_w] * len(restored_docks), Qt.Orientation.Horizontal)
                except Exception:
                    pass
                if self.dock_preview in restored_docks:
                    self._sync_right_top_dock_min_size()
                if self.dock_inspector in restored_docks:
                    self.dock_inspector.raise_()
                elif self.dock_layers in restored_docks:
                    self.dock_layers.raise_()

        self._sync_module_buttons()
        self._persist_drawer_states_to_settings(save_now=persist)
        self._notify_dashboard_layout_changed()

    def toggle_right_panel(self):
        self.set_right_panel_visible(not self._is_right_panel_visible())

    def _on_media_bin_assign_to_selection(self, fpath: str):
        """Assigne un média du Média Bin (par double-clic ou bouton) à la cellule sélectionnée (Dashboard) ou à la Cue sélectionnée (Cue List)."""
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : affectation média bloquée.")
            return
        if not fpath or not os.path.isfile(fpath):
            return
        if getattr(self, "_current_view_mode", "cuelist") == "dashboard":
            self.dashboard_widget._assign_media_to_current_cell(fpath)
        else:
            cue = self.model.current_cue()
            if cue is None:
                mtype = Cue.detect_media_type(fpath)
                cue = self.model.add_cue(mtype if mtype in ("Audio", "Vidéo", "Image") else "Vidéo")
            self._assign_media_file_to_cue(cue, fpath)

    def _on_files_dropped_on_cue_table(self, target_row: int, files: list):
        """Gère le glisser-déposer direct d'un ou plusieurs fichiers depuis le Média Bin (ou l'Explorateur) sur la Cue List :
        - Sur une ligne existante : affecte le média à cette Cue (et met à jour son type Audio/Vidéo/Image selon l'extension)
        - Dans l'espace vide sous la liste : crée une nouvelle Cue Audio, Vidéo ou Image selon l'extension."""
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : dépôt de fichier bloqué.")
            return
        if not files:
            return
        for idx, fpath in enumerate(files):
            if not fpath or not os.path.isfile(fpath):
                continue
            if idx == 0 and 0 <= target_row < len(self.model.cues):
                cue = self.model.cues[target_row]
                self.model.push_undo_state(f"Affectation média sur Cue {cue.num}")
                self._assign_media_file_to_cue(cue, fpath)
                self.model.select_cue(target_row)
            else:
                mtype = Cue.detect_media_type(fpath)
                ctype = mtype if mtype in ("Audio", "Vidéo", "Image") else "Audio"
                cue = self.model.add_cue(ctype)
                self._assign_media_file_to_cue(cue, fpath)

    def _refresh_quick_toolbar_visibility(self):
        if hasattr(self, "quick_toolbar") and self.quick_toolbar is not None:
            is_show = (getattr(self, "_workspace_mode", "edit") == "show")
            is_dash = (getattr(self, "_current_view_mode", "cuelist") == "dashboard")
            show_qt = bool(self.model.settings.show_quick_toolbar) and (not is_dash) and (not is_show)
            self.quick_toolbar.setVisible(show_qt)

    def set_workspace_mode(self, mode: str):
        """Bascule instantanément entre le mode Édition (✏) et le mode Show Live (🎬)
        sans interrompre la lecture ni perturber les vues Cue List / Dashboard."""
        if mode not in ("edit", "show"):
            mode = "edit"
        self._workspace_mode = mode
        if hasattr(self, "btn_mode_edit"):
            self.btn_mode_edit.blockSignals(True)
            self.btn_mode_edit.setChecked(mode == "edit")
            self.btn_mode_edit.blockSignals(False)
        if hasattr(self, "btn_mode_show"):
            self.btn_mode_show.blockSignals(True)
            self.btn_mode_show.setChecked(mode == "show")
            self.btn_mode_show.blockSignals(False)

        if mode == "show":
            self.set_media_bin_visible(False)
            self.apply_workspace_preset("restitution")
        else:
            self.set_media_bin_visible(True)
            self.apply_workspace_preset("creation")
        if hasattr(self, "cart_widget") and self.cart_widget is not None:
            self.cart_widget.set_show_mode(mode == "show")
        if hasattr(self, "show_cue_note_banner") and self.show_cue_note_banner is not None:
            self.show_cue_note_banner.setVisible(mode == "show")
            if mode == "show":
                self.show_cue_note_banner.refresh(force=True)
        self._refresh_quick_toolbar_visibility()

    def toggle_detach_cart(self):
        """Détache le Cartouchier dans une fenêtre flottante indépendante, ou le ré-ancre dans l'onglet [En cours | Cart]."""
        if self._cart_floating_window is not None:
            self._redock_cart()
            return
        self._detach_cart_to_window(screen_index=None)

    def send_cart_to_second_screen(self):
        """Détache le Cartouchier et le place automatiquement sur le 2ᵉ écran (si disponible)."""
        screens = QApplication.screens()
        sec_idx = self.model.settings.secondary_workspace_screen_index
        if not (0 <= sec_idx < len(screens)):
            sec_idx = 1 if len(screens) > 1 else 0
        if self._cart_floating_window is None:
            self._detach_cart_to_window(screen_index=sec_idx)
        else:
            geo = screens[sec_idx].availableGeometry()
            w = min(680, max(420, int(geo.width() * 0.45)))
            h = min(560, max(360, int(geo.height() * 0.55)))
            self._cart_floating_window.setGeometry(geo.x() + (geo.width() - w) // 2, geo.y() + (geo.height() - h) // 2, w, h)
            self._cart_floating_window.raise_()
            self._cart_floating_window.activateWindow()

    def _detach_cart_to_window(self, screen_index: Optional[int] = None):
        if self._cart_floating_window is not None:
            self._cart_floating_window.raise_()
            return
        cart_tab_idx = self.right_top_tabs.indexOf(self.cart_widget)
        if cart_tab_idx >= 0:
            self.right_top_tabs.removeTab(cart_tab_idx)

        win = QDialog(self)
        win.setWindowTitle(f"🎛 Cartouchier — {QSTACK_APP_NAME}")
        win.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowCloseButtonHint)
        win.setStyleSheet("QDialog { background-color: #1B1D23; color: #F1F5F9; }")
        lay = QVBoxLayout(win)
        lay.setContentsMargins(8, 8, 8, 8)
        self.cart_widget.setParent(win)
        lay.addWidget(self.cart_widget)
        self.cart_widget.show()
        self.cart_widget.set_detached_state(True)

        def _on_float_close(ev):
            self._redock_cart()
            ev.accept()

        win.closeEvent = _on_float_close
        self._cart_floating_window = win
        if hasattr(self, "btn_corner_detach_cart"):
            self.btn_corner_detach_cart.setText("")
            self.btn_corner_detach_cart.setIcon(get_line_icon("dock", "#A7F3D0", 15, stroke=1.8))
            self.btn_corner_detach_cart.setToolTip("Raccrocher le module")

        screens = QApplication.screens()
        if screen_index is not None and 0 <= screen_index < len(screens):
            geo = screens[screen_index].availableGeometry()
            w = min(680, max(440, int(geo.width() * 0.45)))
            h = min(560, max(380, int(geo.height() * 0.55)))
            win.setGeometry(geo.x() + (geo.width() - w) // 2, geo.y() + (geo.height() - h) // 2, w, h)
        else:
            win.resize(460, 400)
        win.show()
        win.raise_()

    def _redock_cart(self):
        win = self._cart_floating_window
        self._cart_floating_window = None
        if self.cart_widget is not None:
            self.cart_widget.setParent(self.right_top_tabs)
            if self.right_top_tabs.indexOf(self.cart_widget) < 0:
                self.right_top_tabs.addTab(self.cart_widget, "Cart")
                self.right_top_tabs.setTabToolTip(1, "Cartouchier ('Cart') — Pads d'actions instantanées en parallèle de la conduite")
            self.cart_widget.set_detached_state(False)
            self.right_top_tabs.setCurrentWidget(self.cart_widget)
        if hasattr(self, "btn_corner_detach_cart"):
            self.btn_corner_detach_cart.setText("")
            self.btn_corner_detach_cart.setIcon(get_line_icon("detach", "#CBD5E1", 15, stroke=1.8))
            self.btn_corner_detach_cart.setToolTip("Détacher dans une fenêtre flottante")
        if win is not None:
            win.closeEvent = lambda ev: ev.accept()
            win.close()
            win.deleteLater()

    def switch_central_view(self, mode: str):
        """Bascule l'affichage central entre les 2 vues principales propres (Cue List / Dashboard)
        sans jamais interrompre la lecture. Masque automatiquement la barre inférieure d'ajout de Cues en vue Dashboard."""
        if mode not in ("cuelist", "dashboard"):
            mode = "cuelist"
        self._current_view_mode = mode
        self.btn_view_cuelist.setChecked(mode == "cuelist")
        self.btn_view_dashboard.setChecked(mode == "dashboard")

        if mode == "cuelist":
            self.cue_table.show()
            self.dashboard_widget.hide()
        else:
            self.cue_table.hide()
            self.dashboard_widget.show()
            self.dashboard_widget.refresh_matrix()

        self._refresh_quick_toolbar_visibility()

    # --------------------------------------------------------------------------
    # 2. VUE 1 : CUE LIST (STYLE QLAB) & BARRE D'OUTILS RAPIDE
    # --------------------------------------------------------------------------
    _CUE_LIST_COLUMNS = [
        (0, "",                        12,  True),   # Repère vertical chapitre (toujours verrouillé)
        (1, "Cue",                     64,  True),
        (2, "Nom",                    210,  True),
        (3, "Type",                   105,  True),
        (4, "Cible / Fichier",        260,  False),
        (5, "Pré-attente",            135,  False),
        (6, "Durée (Passé | Restant)", 145, True),
        (7, "Action",                 135,  True),
        (8, "Statut",                  95,  True),
        (9, "Post-attente",           105,  False),
        (10, "Note de régie",         190,  False),
    ]

    def _build_cue_list_view(self, parent_splitter: QSplitter):
        self._updating_cue_table = False
        self._restoring_cue_columns = False
        self.cue_table = ReorderableCueTable(0, len(self._CUE_LIST_COLUMNS), parent_splitter)
        self.cue_table.setHorizontalHeaderLabels([lbl for _, lbl, _, _ in self._CUE_LIST_COLUMNS])
        self.cue_table.verticalHeader().setVisible(False)
        self.cue_table.verticalHeader().setDefaultSectionSize(38)
        self.cue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.cue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.cue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cue_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.cue_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.cue_table.setToolTip(
            "Double-clic sur le Nom ou F2 : renommer • Glisser un en-tête : réordonner les colonnes • Bouton « … » ou clic droit en-tête : personnaliser les colonnes"
        )
        self.cue_table.sig_row_moved.connect(self.model.move_cue)
        self.cue_table.sig_external_files_dropped.connect(self._on_files_dropped_on_cue_table)
        self.cue_table.sig_delete_requested.connect(self._delete_selected_cue)
        self.cue_table.sig_rename_requested.connect(self._start_inline_rename_cue)
        self.cue_table.customContextMenuRequested.connect(self._on_cue_table_context_menu)
        self.cue_table.itemChanged.connect(self._on_cue_table_item_changed)

        header = self.cue_table.horizontalHeader()
        header.setMinimumSectionSize(12)
        header.setSectionsMovable(True)
        header.setHighlightSections(False)
        header.setStretchLastSection(False)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._open_cue_columns_menu_at_header)
        header.sectionMoved.connect(self._on_cue_header_section_moved)
        header.sectionResized.connect(self._on_cue_header_section_resized)

        # Colonne 0 (repère chapitre) verrouillée en largeur fixe & position 0 ; colonnes 1..10 personnalisables
        self._cue_col_saved_widths: Dict[int, int] = {
            col_idx: def_w for col_idx, _lbl, def_w, _def_vis in self._CUE_LIST_COLUMNS[1:]
        }
        self._active_cue_stretch_col: int = 2
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.cue_table.setColumnWidth(0, 12)
        for col_idx, _lbl, def_w, def_vis in self._CUE_LIST_COLUMNS[1:]:
            header.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.Interactive)
            if def_vis:
                self.cue_table.setColumnHidden(col_idx, False)
                self.cue_table.setColumnWidth(col_idx, def_w)
            else:
                self.cue_table.setColumnHidden(col_idx, True)

        # Bouton discret "…" ancré en haut à droite de l'en-tête de la Cue List pour afficher/masquer/réinitialiser les colonnes
        self.btn_cue_columns_menu = QPushButton("…", self.cue_table)
        self.btn_cue_columns_menu.setFixedSize(26, 24)
        self.btn_cue_columns_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cue_columns_menu.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_cue_columns_menu.setToolTip("Afficher / masquer ou réinitialiser les colonnes de la Cue List")
        self.btn_cue_columns_menu.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 6px;
                font-size: 13px;
                font-weight: 800;
                padding: 0px 0px 3px 0px;
            }
            QPushButton:hover {
                background-color: #2A4365;
                color: #FFFFFF;
                border-color: #90CDF4;
            }
        """)
        self.btn_cue_columns_menu.clicked.connect(self._open_cue_columns_menu_from_button)
        self.cue_table.installEventFilter(self)

        self.cue_delegate = CueTableDelegate(self.model, self.cue_table)
        self.cue_table.setItemDelegate(self.cue_delegate)

        self.cue_table.cellClicked.connect(self._on_table_cell_clicked)
        self.cue_table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        parent_splitter.addWidget(self.cue_table)
        self._restore_cue_list_columns_state()
        QTimer.singleShot(0, self._reposition_cue_columns_button)

    def _reposition_cue_columns_button(self):
        if not hasattr(self, "btn_cue_columns_menu") or self.btn_cue_columns_menu is None:
            return
        hdr = self.cue_table.horizontalHeader()
        hh = max(26, hdr.height() if hdr is not None else 28)
        bw = self.btn_cue_columns_menu.width()
        bh = self.btn_cue_columns_menu.height()
        x = max(16, self.cue_table.width() - bw - 12)
        y = max(2, (hh - bh) // 2 + 1)
        self.btn_cue_columns_menu.move(x, y)
        self.btn_cue_columns_menu.raise_()

    def _on_cue_header_section_moved(self, logical_idx: int, old_vis: int, new_vis: int):
        if getattr(self, "_restoring_cue_columns", False):
            return
        hdr = self.cue_table.horizontalHeader()
        # Verrouiller la colonne 0 (repère de chapitre) en position visuelle 0 en permanence
        if hdr.visualIndex(0) != 0:
            self._restoring_cue_columns = True
            try:
                hdr.moveSection(hdr.visualIndex(0), 0)
            finally:
                self._restoring_cue_columns = False
        self._update_chapter_row_spans()
        self._save_cue_list_columns_state()
        self.cue_table.viewport().update()

    def _on_cue_header_section_resized(self, logical_idx: int, _old_sz: int, new_sz: int):
        if getattr(self, "_restoring_cue_columns", False):
            return
        if logical_idx == 0:
            if new_sz != 12:
                self._restoring_cue_columns = True
                try:
                    self.cue_table.setColumnWidth(0, 12)
                finally:
                    self._restoring_cue_columns = False
            return
        # Ne jamais enregistrer ni réappliquer une largeur sur une colonne masquée ou sur la colonne Stretch
        if self.cue_table.isColumnHidden(logical_idx):
            return
        if logical_idx == getattr(self, "_active_cue_stretch_col", 2):
            return
        if new_sz >= 30:
            self._cue_col_saved_widths[logical_idx] = int(new_sz)
            self._sync_cue_stretch_mode()
            self._save_cue_list_columns_state()

    def _get_visible_cue_data_columns(self) -> List[int]:
        """Retourne les indices logiques des colonnes de données (1..N-1) actuellement visibles dans l'ordre visuel."""
        hdr = self.cue_table.horizontalHeader()
        return [
            hdr.logicalIndex(v)
            for v in range(hdr.count())
            if hdr.logicalIndex(v) > 0 and not self.cue_table.isColumnHidden(hdr.logicalIndex(v))
        ]

    def _get_chapter_span_anchor(self) -> Tuple[int, int]:
        """Retourne (first_logical_col, span_count) couvrant exactement les colonnes de données visibles."""
        vis = self._get_visible_cue_data_columns()
        if not vis:
            return 2, 1
        first_log = min(vis)
        last_log = max(vis)
        return first_log, max(1, last_log - first_log + 1)

    def _update_chapter_row_spans(self):
        """Met à jour dynamiquement les setSpan() des lignes de chapitres en fonction des colonnes visibles."""
        if not hasattr(self, "cue_table") or self.cue_table is None:
            return
        n_rows = self.cue_table.rowCount()
        n_cols = self.cue_table.columnCount()
        if n_rows <= 0 or n_cols <= 1:
            return
        anchor_col, span_count = self._get_chapter_span_anchor()
        prev_upd = getattr(self, "_updating_cue_table", False)
        self._updating_cue_table = True
        try:
            for r in range(n_rows):
                # Nettoyer tout span précédent sur cette ligne
                for c in range(1, n_cols):
                    if self.cue_table.columnSpan(r, c) > 1 or self.cue_table.rowSpan(r, c) > 1:
                        self.cue_table.setSpan(r, c, 1, 1)
                if 0 <= r < len(self.model.cues) and self.model.cues[r].is_chapter():
                    if span_count > 1:
                        self.cue_table.setSpan(r, anchor_col, 1, span_count)
                    # Assurer que la cellule d'ancrage du chapitre porte son nom et est éditable (F2 / double-clic)
                    it_anc = self.cue_table.item(r, anchor_col)
                    if it_anc is None:
                        it_anc = QTableWidgetItem()
                        self.cue_table.setItem(r, anchor_col, it_anc)
                    it_anc.setText(self.model.cues[r].name)
                    it_anc.setFlags(it_anc.flags() | Qt.ItemFlag.ItemIsEditable)
        finally:
            self._updating_cue_table = prev_upd

    def _sync_cue_stretch_mode(self):
        """Bascule la colonne élastique ('Nom' ou repli) en Stretch dès que la largeur disponible suffit,
        afin d'absorber 100 % de l'espace libéré sans jamais écraser 'Nom' sous 150 px."""
        if not hasattr(self, "cue_table") or self.cue_table is None:
            return
        hdr = self.cue_table.horizontalHeader()
        n = hdr.count()
        stretch_col = getattr(self, "_active_cue_stretch_col", 2)
        if not (1 <= stretch_col < n) or self.cue_table.isColumnHidden(stretch_col):
            return
        vp_w = self.cue_table.viewport().width()
        if vp_w <= 60:
            return
        other_w = 12  # col 0 fixe
        for c in range(1, n):
            if c != stretch_col and not self.cue_table.isColumnHidden(c):
                other_w += max(30, int(self.cue_table.columnWidth(c)))
        min_stretch_w = 150
        self._restoring_cue_columns = True
        try:
            if (other_w + min_stretch_w) <= vp_w:
                if hdr.sectionResizeMode(stretch_col) != QHeaderView.ResizeMode.Stretch:
                    hdr.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
            else:
                if hdr.sectionResizeMode(stretch_col) != QHeaderView.ResizeMode.Interactive:
                    hdr.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Interactive)
                def_w = next((w for idx, _, w, _ in self._CUE_LIST_COLUMNS if idx == stretch_col), 210)
                w_keep = max(180, int(self._cue_col_saved_widths.get(stretch_col, def_w)))
                if self.cue_table.columnWidth(stretch_col) < 160:
                    self.cue_table.setColumnWidth(stretch_col, w_keep)
        finally:
            self._restoring_cue_columns = False

    def _refresh_cue_list_column_layout(self):
        """Recalcule proprement les modes de redimensionnement (colonne 'Nom' en Stretch ou repli sur une colonne visible),
        garantit qu'aucune colonne masquée ne conserve de largeur > 0, et met à jour les spans de chapitres."""
        hdr = self.cue_table.horizontalHeader()
        n = hdr.count()
        self._restoring_cue_columns = True
        try:
            # 1. Colonne 0 (repère de chapitre) toujours visible et fixe à 12 px
            self.cue_table.setColumnHidden(0, False)
            hdr.setSectionHidden(0, False)
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            self.cue_table.setColumnWidth(0, 12)

            # 2. Garantir au moins une colonne de données visible
            vis_cols = self._get_visible_cue_data_columns()
            if not vis_cols:
                self.cue_table.setColumnHidden(2, False)
                hdr.setSectionHidden(2, False)
                vis_cols = [2]

            # 3. Choisir la colonne élastique (Stretch) qui absorbera immédiatement l'espace libéré
            if 2 in vis_cols:
                stretch_col = 2
            elif 4 in vis_cols:
                stretch_col = 4
            else:
                stretch_col = vis_cols[-1]
            self._active_cue_stretch_col = stretch_col

            # 4. Appliquer strictement le masquage réel sur QTableWidget + QHeaderView et les modes des colonnes visibles
            for c in range(1, n):
                is_hidden = self.cue_table.isColumnHidden(c)
                if is_hidden:
                    hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
                    self.cue_table.setColumnHidden(c, True)
                    hdr.setSectionHidden(c, True)
                elif c == stretch_col:
                    self.cue_table.setColumnHidden(c, False)
                    hdr.setSectionHidden(c, False)
                    hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
                else:
                    self.cue_table.setColumnHidden(c, False)
                    hdr.setSectionHidden(c, False)
                    hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
                    if self.cue_table.columnWidth(c) < 30:
                        def_w = next((w for idx, _, w, _ in self._CUE_LIST_COLUMNS if idx == c), 110)
                        w_restore = max(36, int(self._cue_col_saved_widths.get(c, def_w)))
                        self.cue_table.setColumnWidth(c, w_restore)
        finally:
            self._restoring_cue_columns = False

        self._sync_cue_stretch_mode()
        self._update_chapter_row_spans()
        hdr.updateGeometries()
        self.cue_table.updateGeometries()
        self.cue_table.viewport().update()
        self._reposition_cue_columns_button()

    def _save_cue_list_columns_state(self):
        """Enregistre la configuration complète des colonnes (visibilité, ordre visuel, largeurs)
        directement dans le ProjectModel afin qu'elle soit sauvegardée dans le fichier projet (.qst)."""
        if getattr(self, "_restoring_cue_columns", False):
            return
        hdr = self.cue_table.horizontalHeader()
        n = hdr.count()
        order = [hdr.logicalIndex(v) for v in range(n)]
        hidden = [c for c in range(1, n) if self.cue_table.isColumnHidden(c)]
        hidden_set = set(hidden)
        visible = [c for c in order if c > 0 and c not in hidden_set]
        stretch_col = getattr(self, "_active_cue_stretch_col", 2)
        widths: Dict[str, int] = {}
        for c in range(1, n):
            if not self.cue_table.isColumnHidden(c) and c != stretch_col:
                w_cur = int(self.cue_table.columnWidth(c))
                if w_cur >= 30:
                    self._cue_col_saved_widths[c] = w_cur
                    widths[str(c)] = w_cur
        self.model.set_cue_list_columns(
            {
                "order": order,
                "visible": visible,
                "hidden": hidden,
                "widths": widths,
            },
            mark_dirty=True,
        )

    def _restore_cue_list_columns_state(self):
        """Restaure la configuration de colonnes enregistrée dans le projet courant (.qst),
        ou la configuration par défaut à 6 colonnes essentielles pour un nouveau projet / ancien .qst."""
        col_cfg = self.model.normalize_cue_list_columns(getattr(self.model, "cue_list_columns", None))
        hdr = self.cue_table.horizontalHeader()
        n = hdr.count()
        self._restoring_cue_columns = True
        try:
            # 1. Réinitialiser les largeurs mémorisées aux valeurs par défaut puis appliquer celles du projet
            self._cue_col_saved_widths = {
                col_idx: def_w for col_idx, _lbl, def_w, _def_vis in self._CUE_LIST_COLUMNS[1:]
            }
            for c_str, w_val in (col_cfg.get("widths") or {}).items():
                try:
                    c = int(c_str)
                    if 1 <= c < n and int(w_val) >= 30:
                        self._cue_col_saved_widths[c] = int(w_val)
                except (TypeError, ValueError):
                    pass

            # 2. Visibilité réelle (col 0 toujours visible, colonnes facultatives réellement masquées)
            self.cue_table.setColumnHidden(0, False)
            hdr.setSectionHidden(0, False)
            hidden_set = {c for c in (col_cfg.get("hidden") or []) if 1 <= c < n}
            if len(hidden_set) >= n - 1:
                hidden_set.discard(2)
            for c in range(1, n):
                is_hid = c in hidden_set
                self.cue_table.setColumnHidden(c, is_hid)
                hdr.setSectionHidden(c, is_hid)

            # 3. Ordre visuel personnalisé (col 0 toujours verrouillée en position visuelle 0)
            saved_order = col_cfg.get("order") or []
            desired = [0] + [c for c in saved_order if 1 <= c < n]
            for c in range(1, n):
                if c not in desired:
                    desired.append(c)
            for target_vis, log_col in enumerate(desired):
                cur_vis = hdr.visualIndex(log_col)
                if cur_vis >= 0 and cur_vis != target_vis:
                    hdr.moveSection(cur_vis, target_vis)

            # 4. Largeurs sauvegardées UNIQUEMENT sur les colonnes actuellement visibles
            self.cue_table.setColumnWidth(0, 12)
            for c in range(1, n):
                if not self.cue_table.isColumnHidden(c):
                    def_w = next((w for idx, _, w, _ in self._CUE_LIST_COLUMNS if idx == c), 110)
                    w_val = max(36, int(self._cue_col_saved_widths.get(c, def_w)))
                    self.cue_table.setColumnWidth(c, w_val)
        finally:
            self._restoring_cue_columns = False
        self._refresh_cue_list_column_layout()

    def _toggle_cue_column_visible(self, col_idx: int, visible: bool):
        if col_idx <= 0 or col_idx >= self.cue_table.columnCount():
            return
        if not visible:
            visible_others = [
                c for c in range(1, self.cue_table.columnCount())
                if c != col_idx and not self.cue_table.isColumnHidden(c)
            ]
            if not visible_others:
                return
            # Mémoriser la largeur courante avant masquage (si non Stretch)
            if col_idx != getattr(self, "_active_cue_stretch_col", 2):
                cur_w = int(self.cue_table.columnWidth(col_idx))
                if cur_w >= 30:
                    self._cue_col_saved_widths[col_idx] = cur_w

        hdr = self.cue_table.horizontalHeader()
        self._restoring_cue_columns = True
        try:
            self.cue_table.setColumnHidden(col_idx, not visible)
            hdr.setSectionHidden(col_idx, not visible)
            if visible:
                def_w = next((w for idx, _, w, _ in self._CUE_LIST_COLUMNS if idx == col_idx), 120)
                w_restore = max(36, int(self._cue_col_saved_widths.get(col_idx, def_w)))
                self.cue_table.setColumnWidth(col_idx, w_restore)
        finally:
            self._restoring_cue_columns = False

        self._refresh_cue_list_column_layout()
        self._save_cue_list_columns_state()

    def _reset_cue_list_columns_default(self):
        self.model.set_cue_list_columns(self.model.default_cue_list_columns(), mark_dirty=True)
        self._restore_cue_list_columns_state()
        self.model.log("☰ Colonnes de la Cue List réinitialisées par défaut (6 colonnes essentielles).")

    def _build_cue_columns_menu(self) -> QMenu:
        menu = QMenu(self)
        hdr_title = menu.addAction("Colonnes de la Cue List (glisser l'en-tête pour réordonner)")
        hdr_title.setEnabled(False)
        menu.addSeparator()
        for col_idx, lbl, _w, _def_vis in self._CUE_LIST_COLUMNS[1:]:
            act = menu.addAction(lbl)
            act.setCheckable(True)
            act.setChecked(not self.cue_table.isColumnHidden(col_idx))
            act.toggled.connect(lambda checked, c=col_idx: self._toggle_cue_column_visible(c, checked))
        menu.addSeparator()
        act_reset = menu.addAction("↺ Réinitialiser les colonnes par défaut")
        act_reset.triggered.connect(self._reset_cue_list_columns_default)
        return menu

    def _open_cue_columns_menu_from_button(self):
        menu = self._build_cue_columns_menu()
        menu.exec(self.btn_cue_columns_menu.mapToGlobal(self.btn_cue_columns_menu.rect().bottomLeft()))

    def _open_cue_columns_menu_at_header(self, pos):
        menu = self._build_cue_columns_menu()
        menu.exec(self.cue_table.horizontalHeader().mapToGlobal(pos))

    def _build_quick_toolbar(self, parent_layout: QVBoxLayout):
        toolbar = QFrame(self)
        self.quick_toolbar = toolbar
        toolbar.setObjectName("QuickToolbarFrame")
        toolbar.setFixedHeight(38)
        hbox = QHBoxLayout(toolbar)
        hbox.setContentsMargins(10, 4, 10, 4)
        hbox.setSpacing(6)

        self.btn_load_media = QPushButton("", toolbar)
        self.btn_load_media.setIcon(get_line_icon("plus", "#EBF8FF", 19, stroke=2.8))
        self.btn_load_media.setIconSize(QSize(19, 19))
        self.btn_load_media.setFixedSize(38, 28)
        self.btn_load_media.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_media.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_load_media.setToolTip("Ajouter / Charger un fichier média (Audio, Vidéo ou Image) sur la Cue sélectionnée ou en nouvelle Cue")
        self.btn_load_media.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                border: 1px solid #90CDF4;
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #33537D;
                border-color: #BEE3F8;
            }
        """)
        self.btn_load_media.clicked.connect(self._browse_media_file)
        hbox.addWidget(self.btn_load_media)

        cue_icon_specs = [
            ("Audio", "audio", "#213433", "#A7F3D0", "rgba(110, 231, 183, 0.45)", "#6EE7B7", "Ajouter une Cue Audio (son, musique, ambiance)"),
            ("Vidéo", "video", "#23352D", "#BBF7D0", "rgba(134, 239, 172, 0.45)", "#86EFAC", "Ajouter une Cue Vidéo (lecture OpenGL sur Layer)"),
            ("Image", "image", "#233142", "#BAE6FD", "rgba(144, 205, 244, 0.45)", "#90CDF4", "Ajouter une Cue Image fixe (PNG, JPG, WebP)"),
            ("Fade",  "fade",  "#383123", "#FDE68A", "rgba(251, 211, 141, 0.45)", "#FBD38D", "Ajouter une Cue Fade (fondu audio/vidéo progressif sur une Cue cible)"),
            ("OSC",      "osc",     "#3B2C27", "#FED7AA", "rgba(253, 186, 116, 0.45)", "#FDBA74", "Ajouter une Cue OSC / Art-Net DMX (pilotage console lumière / son)"),
            ("Wait",     "wait",    "#2F2940", "#DDD6FE", "rgba(196, 181, 253, 0.45)", "#C4B5FD", "Ajouter une Cue Wait (temporisation / attente automatique)"),
            ("Macro",    "macro",   "#322543", "#FAF5FF", "rgba(214, 188, 250, 0.55)", "#D6BCFA", "Ajouter une Cue Macro (exécute une Macro multi-étapes au GO)"),
            ("Chapitre", "chapter", "#2A4365", "#BAE6FD", "rgba(144, 205, 244, 0.50)", "#90CDF4", "Ajouter un séparateur de Chapitre (Acte / Scène — ignoré automatiquement par GO)"),
        ]
        self._quick_cue_btns: Dict[str, QPushButton] = {}
        for cue_type, ico_name, bg_hex, stroke_hex, border_rgba, hover_border, tip_txt in cue_icon_specs:
            btn = QPushButton("", toolbar)
            btn.setIcon(get_line_icon(ico_name, stroke_hex, 16, stroke=1.9))
            btn.setIconSize(QSize(16, 16))
            btn.setProperty("class", "QuickCueBtn")
            btn.setFixedSize(36, 28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setToolTip(tip_txt)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {bg_hex};
                    border: 1px solid {border_rgba};
                    border-radius: 8px;
                }}
                QPushButton:hover {{
                    border-color: {hover_border};
                    background-color: #2B2F3A;
                }}
            """)
            btn.clicked.connect(lambda checked=False, t=cue_type: self._add_cue_and_optional_browse(t))
            hbox.addWidget(btn)
            self._quick_cue_btns[cue_type] = btn
            if cue_type == "Image":
                self.btn_add_black_cue = QPushButton("", toolbar)
                self.btn_add_black_cue.setIcon(get_line_icon("bg_black", "#CBD5E1", 16, stroke=1.9))
                self.btn_add_black_cue.setIconSize(QSize(16, 16))
                self.btn_add_black_cue.setProperty("class", "QuickCueBtn")
                self.btn_add_black_cue.setFixedSize(36, 28)
                self.btn_add_black_cue.setCursor(Qt.CursorShape.PointingHandCursor)
                self.btn_add_black_cue.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.btn_add_black_cue.setToolTip("Ajouter une Cue Fond / Noir (#000000) avec fondu d'entrée doux")
                self.btn_add_black_cue.setStyleSheet("""
                    QPushButton {
                        background-color: #1A1D24;
                        border: 1px solid rgba(203, 213, 225, 0.42);
                        border-radius: 8px;
                    }
                    QPushButton:hover {
                        border-color: #E2E8F0;
                        background-color: #2B2F3A;
                    }
                """)
                self.btn_add_black_cue.clicked.connect(self._add_black_backdrop_cue)
                hbox.addWidget(self.btn_add_black_cue)

        hbox.addStretch()

        parent_layout.addWidget(toolbar)

        # Barre modulable : Mémoires d'Interface (Phases de Travail) + Réouverture en 1 clic des Modules fermés par ✕
        ws_bar = QFrame(self)
        self.workspace_bar = ws_bar
        ws_bar.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
            QLabel { border: none; background: transparent; }
        """)
        ws_bar.setFixedHeight(36)
        ws_hbox = QHBoxLayout(ws_bar)
        ws_hbox.setContentsMargins(10, 4, 10, 4)
        ws_hbox.setSpacing(6)

        lbl_phase = QLabel("📐 Mémoire d'Interface :", ws_bar)
        lbl_phase.setStyleSheet("color: #90CDF4; font-weight: bold; font-size: 11px;")
        ws_hbox.addWidget(lbl_phase)

        self.cb_quick_preset = QComboBox(ws_bar)
        self.cb_quick_preset.setMinimumWidth(185)
        self.cb_quick_preset.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cb_quick_preset.setToolTip("Basculer la disposition des fenêtres selon la phase de travail (Création, Répétitions, Restitution, 2 Écrans...)")
        for p_key, p_lbl in [
            ("creation",    "🛠 Phase : Création (Complet)"),
            ("repetition",  "🎭 Phase : Répétitions (Édition)"),
            ("restitution", "🎬 Phase : Restitution (Show Live)"),
            ("mapping",     "📐 Phase : Calage Mapping (16:9)"),
            ("dual_screen", "🖥🖥 Mode Régie 2 Écrans"),
            ("custom_1",    "⭐ Mémoire Perso 1"),
            ("custom_2",    "⭐ Mémoire Perso 2"),
        ]:
            self.cb_quick_preset.addItem(p_lbl, p_key)
        self.cb_quick_preset.activated.connect(self._on_quick_preset_selected)
        ws_hbox.addWidget(self.cb_quick_preset)

        btn_save_mem = QPushButton("💾 Mémoriser", ws_bar)
        btn_save_mem.setFixedHeight(26)
        btn_save_mem.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_mem.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_save_mem.setToolTip("Sauvegarder la position et la taille actuelles de tous vos modules dans Mémoire Perso 1 ou 2")
        btn_save_mem.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 8px;
                padding: 2px 10px;
                font-size: 10px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #33537D; color: #FFFFFF; }
        """)
        btn_save_mem.clicked.connect(self._prompt_save_custom_memory)
        ws_hbox.addWidget(btn_save_mem)

        ws_hbox.addStretch()

        lbl_mods = QLabel("Modules :", ws_bar)
        lbl_mods.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 10px;")
        ws_hbox.addWidget(lbl_mods)

        self._module_toggle_btns = {}
        for m_key, m_lbl in [
            ("preview",   "🎬 Preview"),
            ("layers",    "📚 Layers"),
            ("inspector", "🎛 Inspecteur"),
            ("console",   "📋 Console"),
        ]:
            b_mod = QPushButton(m_lbl, ws_bar)
            b_mod.setCheckable(True)
            b_mod.setChecked(True)
            b_mod.setFixedHeight(24)
            b_mod.setCursor(Qt.CursorShape.PointingHandCursor)
            b_mod.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b_mod.setToolTip(f"Afficher ou masquer le module {m_lbl} (même après l'avoir fermé avec sa croix ✕)")
            b_mod.setStyleSheet("""
                QPushButton {
                    background-color: #2B2F3A;
                    color: #94A3B8;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 7px;
                    padding: 2px 8px;
                    font-size: 10px;
                    font-weight: 600;
                }
                QPushButton:checked {
                    background-color: #22543D;
                    color: #F0FFF4;
                    border-color: rgba(104, 211, 145, 0.55);
                }
                QPushButton:hover {
                    border-color: rgba(144, 205, 244, 0.55);
                }
            """)
            b_mod.clicked.connect(lambda checked=False, k=m_key: self.toggle_module_visibility(k))
            ws_hbox.addWidget(b_mod)
            self._module_toggle_btns[m_key] = b_mod

        btn_redock_bar = QPushButton("⚓ Ré-ancrer", ws_bar)
        btn_redock_bar.setFixedHeight(24)
        btn_redock_bar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_redock_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_redock_bar.setToolTip("Ré-intégrer tous les modules détachés dans la fenêtre principale et rétablir une taille compacte")
        btn_redock_bar.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 7px;
                padding: 2px 8px;
                font-size: 10px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #33537D;
                color: #FFFFFF;
            }
        """)
        btn_redock_bar.clicked.connect(self.redock_all_modules)
        ws_hbox.addWidget(btn_redock_bar)

        ws_bar.hide()  # Masqué par défaut pour éviter l'empilement de barres (accessible depuis le menu 🎨 Affichage)
        parent_layout.addWidget(ws_bar)

    # --------------------------------------------------------------------------
    # 3. PANNEAU INSPECTEUR CONTEXTUEL VERTICAL (COLONNE DROITE >= 320 PX)
    # --------------------------------------------------------------------------
    def _build_inspector_panel(self, parent_splitter: Optional[QSplitter] = None):
        inspector_container = QFrame(self)
        self.inspector_container = inspector_container
        inspector_container.setObjectName("InspectorCard")
        inspector_container.setMinimumSize(320, 240)
        vbox = QVBoxLayout(inspector_container)
        vbox.setContentsMargins(10, 8, 10, 10)
        vbox.setSpacing(8)

        # En-tête de sélection active en haut de l'Inspecteur
        header_bar = QFrame(inspector_container)
        header_bar.setFixedHeight(32)
        header_bar.setStyleSheet("""
            QFrame {
                background-color: #1B1D23;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
            }
        """)
        header_row = QHBoxLayout(header_bar)
        header_row.setContentsMargins(10, 3, 10, 3)
        header_row.setSpacing(6)
        self.lbl_insp_selected = QLabel("Cue 1 : Ambiance Salle", header_bar)
        self.lbl_insp_selected.setStyleSheet("color: #90CDF4; font-weight: 700; font-size: 11px; background: transparent; border: none;")
        header_row.addWidget(self.lbl_insp_selected, 1)
        vbox.addWidget(header_bar, 0)

        # Carte contextuelle dédiée lorsqu'un Layer est explicitement sélectionné dans le Dashboard
        self.layer_inspector_card = QFrame(inspector_container)
        self.layer_inspector_card.setObjectName("LayerInspectorCard")
        self.layer_inspector_card.setStyleSheet("""
            QFrame#LayerInspectorCard {
                background-color: #1D2534;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 9px;
            }
            QFrame#LayerInspectorCard QLabel { background: transparent; border: none; font-size: 11px; }
        """)
        lic_v = QVBoxLayout(self.layer_inspector_card)
        lic_v.setContentsMargins(9, 7, 9, 8)
        lic_v.setSpacing(6)

        lic_hdr = QHBoxLayout()
        lic_hdr.setSpacing(6)
        self.btn_lic_color = QPushButton("", self.layer_inspector_card)
        self.btn_lic_color.setFixedSize(16, 16)
        self.btn_lic_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lic_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_lic_color.setToolTip("Choisir la couleur dédiée de ce Layer (reflétée sur les Surfaces/Maps)")
        self.btn_lic_color.clicked.connect(self._pick_selected_layer_color_from_inspector)
        lic_hdr.addWidget(self.btn_lic_color)

        self.lbl_lic_title = QLabel("Édition du Layer", self.layer_inspector_card)
        self.lbl_lic_title.setStyleSheet("color: #EBF8FF; font-weight: 700; font-size: 11px;")
        lic_hdr.addWidget(self.lbl_lic_title, 1)

        btn_lic_close = QPushButton("✕ Cue", self.layer_inspector_card)
        btn_lic_close.setFixedHeight(22)
        btn_lic_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_lic_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_lic_close.setToolTip("Revenir à l'édition de la Cue / Colonne")
        btn_lic_close.setStyleSheet(
            "QPushButton { background-color: #2B2F3A; color: #CBD5E1; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 5px; padding: 0px 7px; font-size: 10px; font-weight: 600; }"
            "QPushButton:hover { background-color: #363C4D; color: #FFFFFF; }"
        )
        btn_lic_close.clicked.connect(self._exit_layer_inspector_mode)
        lic_hdr.addWidget(btn_lic_close)
        lic_v.addLayout(lic_hdr)

        lic_grid = QGridLayout()
        lic_grid.setHorizontalSpacing(6)
        lic_grid.setVerticalSpacing(5)
        lic_grid.setColumnStretch(1, 1)

        lic_grid.addWidget(QLabel("Nom :"), 0, 0)
        self.ed_lic_name = QLineEdit(self.layer_inspector_card)
        self.ed_lic_name.editingFinished.connect(self._on_layer_inspector_name_committed)
        lic_grid.addWidget(self.ed_lic_name, 0, 1)

        lic_grid.addWidget(QLabel("Surface :"), 1, 0)
        self.cb_lic_surface = QComboBox(self.layer_inspector_card)
        self.cb_lic_surface.currentTextChanged.connect(self._on_layer_inspector_edited)
        lic_grid.addWidget(self.cb_lic_surface, 1, 1)

        lic_grid.addWidget(QLabel("Blend :"), 2, 0)
        self.cb_lic_blend = QComboBox(self.layer_inspector_card)
        self.cb_lic_blend.addItems(["Normal", "Add", "Multiply", "Screen"])
        self.cb_lic_blend.currentTextChanged.connect(self._on_layer_inspector_edited)
        lic_grid.addWidget(self.cb_lic_blend, 2, 1)

        lic_grid.addWidget(QLabel("Opacité :"), 3, 0)
        lic_op_row = QHBoxLayout()
        lic_op_row.setSpacing(6)
        self.sl_lic_opacity = QSlider(Qt.Orientation.Horizontal, self.layer_inspector_card)
        self.sl_lic_opacity.setRange(0, 100)
        self.sl_lic_opacity.valueChanged.connect(self._on_layer_inspector_edited)
        self.lbl_lic_op = QLabel("100%", self.layer_inspector_card)
        self.lbl_lic_op.setFixedWidth(36)
        self.lbl_lic_op.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lic_op_row.addWidget(self.sl_lic_opacity, 1)
        lic_op_row.addWidget(self.lbl_lic_op)
        lic_grid.addLayout(lic_op_row, 3, 1)

        lic_chk_row = QHBoxLayout()
        lic_chk_row.setSpacing(10)
        self.chk_lic_visible = QCheckBox("Visible (👁)", self.layer_inspector_card)
        self.chk_lic_visible.toggled.connect(self._on_layer_inspector_edited)
        self.chk_lic_locked = QCheckBox("Verrouillé (🔒)", self.layer_inspector_card)
        self.chk_lic_locked.toggled.connect(self._on_layer_inspector_edited)
        lic_chk_row.addWidget(self.chk_lic_visible)
        lic_chk_row.addWidget(self.chk_lic_locked)
        lic_chk_row.addStretch()
        lic_grid.addLayout(lic_chk_row, 4, 0, 1, 2)

        lic_v.addLayout(lic_grid)
        self.layer_inspector_card.hide()
        vbox.addWidget(self.layer_inspector_card, 0)

        # Onglets compacts en line icons centrées (24x24 px) de l'Inspecteur vertical (+ infobulle détaillée par onglet)
        self.inspector_tabs = FlexibleTabWidget(inspector_container, centered_icon_tabs=True)
        self.inspector_tabs.setObjectName("InspectorTabs")
        self.inspector_tabs.setDocumentMode(True)
        self.inspector_tabs.setUsesScrollButtons(False)
        self.inspector_tabs.setIconSize(QSize(24, 24))
        self.inspector_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.inspector_tabs.setStyleSheet("""
            QTabWidget#InspectorTabs {
                background-color: #23262F;
                border: none;
            }
            QTabWidget#InspectorTabs::pane {
                background-color: #23262F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
                top: -1px;
            }
            QTabWidget#InspectorTabs::tab-bar {
                background-color: #23262F;
                border: none;
            }
            QTabWidget#InspectorTabs QTabBar {
                background-color: #23262F;
                border: none;
            }
            QTabWidget#InspectorTabs QTabBar::tab {
                background-color: #2B2F3A;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-bottom: none;
                padding: 0px;
                margin: 0px 2px;
                min-width: 50px;
                min-height: 36px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTabWidget#InspectorTabs QTabBar::tab:selected {
                background-color: #2A4365;
                color: #EBF8FF;
                border-color: rgba(144, 205, 244, 0.50);
                padding: 0px;
                margin: 0px 2px;
            }
            QTabWidget#InspectorTabs QTabBar::tab:hover:!selected {
                background-color: #353A47;
                color: #F1F5F9;
            }
        """)

        self._build_tab_general()
        self._build_tab_audio_fade()
        self._build_tab_video_layer()
        self._build_tab_network_osc()

        tab_specs = [
            ("general", "#E2E8F0", "Général — Identité, rendu visuel, fondus et temporisation"),
            ("audio",   "#A7F3D0", "Audio — Forme d'onde, trim, courbe S-Curve et sortie WASAPI"),
            ("video",   "#BBF7D0", "Vidéo — Source, calque, surface cible, mode de fusion, opacité et accès Mapping / Masques FX"),
            ("osc",     "#FED7AA", "OSC / DMX — Commandes réseau OSC (UDP) et Art-Net DMX (6454)"),
        ]
        for idx, (ico_name, ico_col, tip) in enumerate(tab_specs):
            self.inspector_tabs.setTabText(idx, "")
            self.inspector_tabs.setTabIcon(idx, get_line_icon(ico_name, ico_col, 24, stroke=1.85))
            self.inspector_tabs.setTabToolTip(idx, tip)

        vbox.addWidget(self.inspector_tabs, 1)
        if parent_splitter is not None:
            parent_splitter.addWidget(inspector_container)

    @staticmethod
    def _make_inspector_section_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("InspectorSectionHeader")
        lbl.setMinimumHeight(24)
        return lbl

    def _build_tab_general(self):
        """Onglet 1 : Général — Inspecteur 100 % contextuel, chaque contrôle sur sa propre ligne (>= 28 px) sans aucun chevauchement."""
        tab = QWidget()
        self._tab_general_widget = tab
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 12)
        vbox.setSpacing(10)

        # --- SECTION 1 : IDENTITÉ & MÉDIA ---
        vbox.addWidget(self._make_inspector_section_label("1. IDENTITÉ & FICHIER MÉDIA"))
        g1 = QGridLayout()
        g1.setHorizontalSpacing(10)
        g1.setVerticalSpacing(8)

        g1.addWidget(QLabel("Nom :"), 0, 0)
        self.ed_cue_name = QLineEdit()
        self.ed_cue_name.setMinimumHeight(28)
        self.ed_cue_name.setToolTip("Nom affiché de la Cue dans la Cue List et le Dashboard")
        self.ed_cue_name.textEdited.connect(self._on_general_edited)
        g1.addWidget(self.ed_cue_name, 0, 1)

        self.lbl_general_file = QLabel("Fichier :")
        g1.addWidget(self.lbl_general_file, 1, 0)
        file_row = QHBoxLayout()
        file_row.setSpacing(6)
        self.ed_general_file = QLineEdit()
        self.ed_general_file.setMinimumHeight(28)
        self.ed_general_file.setToolTip("Chemin du fichier média (Audio, Vidéo ou Image) associé à cette Cue")
        self.ed_general_file.textEdited.connect(self._on_general_edited)
        self.btn_browse_gen = QPushButton("")
        self.btn_browse_gen.setIcon(get_line_icon("folder", "#90CDF4", 15, stroke=1.9))
        self.btn_browse_gen.setIconSize(QSize(15, 15))
        self.btn_browse_gen.setFixedSize(32, 28)
        self.btn_browse_gen.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_browse_gen.setToolTip("Parcourir le disque pour choisir un fichier média")
        self.btn_browse_gen.clicked.connect(self._browse_media_file)
        file_row.addWidget(self.ed_general_file, 1)
        file_row.addWidget(self.btn_browse_gen)
        g1.addLayout(file_row, 1, 1)

        self.lbl_target_cue = QLabel("Cible Fade :")
        g1.addWidget(self.lbl_target_cue, 2, 0)
        self.cb_target_cue = QComboBox()
        self.cb_target_cue.setMinimumHeight(28)
        self.cb_target_cue.setToolTip("Cue cible sur laquelle appliquer le fondu")
        self.cb_target_cue.currentIndexChanged.connect(self._on_general_edited)
        g1.addWidget(self.cb_target_cue, 2, 1)

        self.lbl_target_macro = QLabel("Macro cible :")
        g1.addWidget(self.lbl_target_macro, 3, 0)
        macro_row = QHBoxLayout()
        macro_row.setSpacing(6)
        self.cb_target_macro = QComboBox()
        self.cb_target_macro.setMinimumHeight(28)
        self.cb_target_macro.setToolTip("Macro à exécuter lorsque cette Cue est déclenchée par GO")
        self.cb_target_macro.currentIndexChanged.connect(self._on_general_edited)
        self.btn_open_macro_from_insp = QPushButton("⚡ Éditer")
        self.btn_open_macro_from_insp.setFixedHeight(28)
        self.btn_open_macro_from_insp.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_open_macro_from_insp.setToolTip("Ouvrir l'Éditeur de Macros pour créer ou modifier les étapes")
        self.btn_open_macro_from_insp.clicked.connect(self.open_macro_editor_dialog)
        macro_row.addWidget(self.cb_target_macro, 1)
        macro_row.addWidget(self.btn_open_macro_from_insp)
        g1.addLayout(macro_row, 3, 1)
        self.lbl_target_macro.hide()
        self.cb_target_macro.hide()
        self.btn_open_macro_from_insp.hide()

        g1.addWidget(QLabel("Type / Fin :"), 4, 0)
        type_act_row = QHBoxLayout()
        type_act_row.setSpacing(6)
        self.cb_cue_type = QComboBox()
        self.cb_cue_type.setMinimumHeight(28)
        self.cb_cue_type.setToolTip("Type de la Cue (Audio, Vidéo, Image, Fade, OSC, Wait, Macro ou Chapitre)")
        self.cb_cue_type.addItems(["Audio", "Vidéo", "Image", "Fade", "OSC", "Wait", "Macro", "Chapitre"])
        self.cb_cue_type.currentTextChanged.connect(self._on_general_edited)
        self.cb_next_action = QComboBox()
        self.cb_next_action.setMinimumHeight(28)
        self.cb_next_action.setToolTip("Enchaînement : Stop, Auto-Continue (en même temps), Follow (à la fin) ou Continue")
        self.cb_next_action.addItems(["Stop", "Auto-Continue", "Follow", "Continue"])
        self.cb_next_action.currentTextChanged.connect(self._on_general_edited)
        type_act_row.addWidget(self.cb_cue_type, 1)
        type_act_row.addWidget(self.cb_next_action, 1)
        g1.addLayout(type_act_row, 4, 1)
        g1.setColumnStretch(1, 1)
        vbox.addLayout(g1)

        # --- SECTION 1B (CONTEXTUELLE CHAPITRE) : COULEUR DU BANDEAU SÉPARATEUR ---
        self.gen_chapter_group = QWidget(tab)
        self.gen_chapter_group.setObjectName("InspectorGroup")
        ch_vbox = QVBoxLayout(self.gen_chapter_group)
        ch_vbox.setContentsMargins(0, 2, 0, 2)
        ch_vbox.setSpacing(6)
        ch_vbox.addWidget(self._make_inspector_section_label("COULEUR DU CHAPITRE (SÉPARATEUR NON JOUABLE)"))
        ch_row = QHBoxLayout()
        ch_row.setSpacing(5)
        self._chapter_color_presets = [
            ("#2A4365", "Bleu Régie"),
            ("#1E4E4A", "Sarcelle"),
            ("#22543D", "Vert Scène"),
            ("#6B421B", "Ambre"),
            ("#553C9A", "Violet"),
            ("#742A2A", "Bordeaux"),
        ]
        for hex_col, tip_lbl in self._chapter_color_presets:
            b_col = QPushButton("", self.gen_chapter_group)
            b_col.setFixedSize(24, 24)
            b_col.setCursor(Qt.CursorShape.PointingHandCursor)
            b_col.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b_col.setToolTip(f"Appliquer la couleur {tip_lbl} ({hex_col})")
            b_col.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; border: 1px solid rgba(255,255,255,0.35); border-radius: 5px; }}"
                f"QPushButton:hover {{ border: 2px solid #FFFFFF; }}"
            )
            b_col.clicked.connect(lambda checked=False, c=hex_col: self._set_current_chapter_color(c))
            ch_row.addWidget(b_col)
        self.btn_chapter_custom_color = QPushButton("Personnaliser...", self.gen_chapter_group)
        self.btn_chapter_custom_color.setFixedHeight(26)
        self.btn_chapter_custom_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_chapter_custom_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_chapter_custom_color.clicked.connect(self._pick_custom_chapter_color)
        ch_row.addWidget(self.btn_chapter_custom_color, 1)
        ch_vbox.addLayout(ch_row)
        self.gen_chapter_group.hide()
        vbox.addWidget(self.gen_chapter_group)

        # --- SECTION 2A (CONTEXTUELLE VIDÉO / IMAGE) : CHAQUE CONTRÔLE SUR SA PROPRE LIGNE (>= 28 PX, ZÉRO CHEVAUCHEMENT) ---
        self.gen_visual_group = QWidget(tab)
        self.gen_visual_group.setObjectName("InspectorGroup")
        self.gen_visual_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        vis_vbox = QVBoxLayout(self.gen_visual_group)
        vis_vbox.setContentsMargins(0, 2, 0, 2)
        vis_vbox.setSpacing(8)
        vis_vbox.addWidget(self._make_inspector_section_label("2. RENDU VISUEL : SURFACE, OPACITÉ & CALQUE"))

        vis_grid = QGridLayout()
        vis_grid.setContentsMargins(0, 2, 0, 2)
        vis_grid.setHorizontalSpacing(10)
        vis_grid.setVerticalSpacing(8)

        lbl_v_layer = QLabel("Layer / Calque :")
        lbl_v_layer.setMinimumHeight(28)
        vis_grid.addWidget(lbl_v_layer, 0, 0)
        self.cb_gen_layer = QComboBox()
        self.cb_gen_layer.setMinimumHeight(28)
        self.cb_gen_layer.setToolTip("Calque (Layer) vidéo OpenGL sur lequel cette Cue est rendue")
        self.cb_gen_layer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cb_gen_layer.currentTextChanged.connect(self._on_gen_visual_edited)
        vis_grid.addWidget(self.cb_gen_layer, 0, 1)

        lbl_v_surf = QLabel("Surface cible :")
        lbl_v_surf.setMinimumHeight(28)
        vis_grid.addWidget(lbl_v_surf, 1, 0)
        self.cb_gen_surface = QComboBox()
        self.cb_gen_surface.setMinimumHeight(28)
        self.cb_gen_surface.setToolTip("Surface de projection 4 coins (Mapping) associée à ce Layer")
        self.cb_gen_surface.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cb_gen_surface.currentTextChanged.connect(self._on_gen_surface_edited)
        vis_grid.addWidget(self.cb_gen_surface, 1, 1)

        lbl_v_blend = QLabel("Blend Mode :")
        lbl_v_blend.setMinimumHeight(28)
        vis_grid.addWidget(lbl_v_blend, 2, 0)
        self.cb_gen_blend = QComboBox()
        self.cb_gen_blend.setMinimumHeight(28)
        self.cb_gen_blend.setToolTip("Mode de fusion OpenGL du calque (Normal, Add, Multiply, Screen)")
        self.cb_gen_blend.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cb_gen_blend.addItems([
            "Normal",
            "Add (Superposition)",
            "Multiply",
            "Screen",
        ])
        self.cb_gen_blend.currentTextChanged.connect(self._on_gen_visual_edited)
        vis_grid.addWidget(self.cb_gen_blend, 2, 1)

        lbl_v_op = QLabel("Opacité :")
        lbl_v_op.setMinimumHeight(28)
        vis_grid.addWidget(lbl_v_op, 3, 0)
        gen_op_widget = QWidget(self.gen_visual_group)
        gen_op_widget.setObjectName("InspectorGroup")
        gen_op_widget.setMinimumHeight(28)
        gen_op_row = QHBoxLayout(gen_op_widget)
        gen_op_row.setContentsMargins(0, 0, 0, 0)
        gen_op_row.setSpacing(8)
        self.sl_gen_opacity = QSlider(Qt.Orientation.Horizontal, gen_op_widget)
        self.sl_gen_opacity.setMinimumHeight(24)
        self.sl_gen_opacity.setRange(0, 100)
        self.sl_gen_opacity.setValue(100)
        self.sl_gen_opacity.setToolTip("Opacité visuelle de la Cue (0 % = transparent, 100 % = opaque)")
        self.sl_gen_opacity.valueChanged.connect(self._on_gen_visual_edited)
        self.lbl_gen_opacity_val = QLabel("100%", gen_op_widget)
        self.lbl_gen_opacity_val.setFixedWidth(44)
        self.lbl_gen_opacity_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_gen_opacity_val.setStyleSheet("color: #90CDF4; font-weight: bold;")
        gen_op_row.addWidget(self.sl_gen_opacity, 1)
        gen_op_row.addWidget(self.lbl_gen_opacity_val)
        vis_grid.addWidget(gen_op_widget, 3, 1)

        self.lbl_gen_loop = QLabel("Lecture :")
        self.lbl_gen_loop.setMinimumHeight(28)
        vis_grid.addWidget(self.lbl_gen_loop, 4, 0)
        self.chk_gen_loop = QCheckBox("Boucle continue (Loop)")
        self.chk_gen_loop.setMinimumHeight(28)
        self.chk_gen_loop.setToolTip("Reboucler automatiquement la vidéo à la fin de sa durée")
        self.chk_gen_loop.setChecked(True)
        self.chk_gen_loop.toggled.connect(self._on_gen_visual_edited)
        vis_grid.addWidget(self.chk_gen_loop, 4, 1)

        for row_idx in range(5):
            vis_grid.setRowMinimumHeight(row_idx, 30)
        vis_grid.setColumnStretch(1, 1)
        vis_vbox.addLayout(vis_grid)
        vbox.addWidget(self.gen_visual_group)

        # --- SECTION 2B : FONDUS & GAIN AUDIO (Gain affiché uniquement pour Audio / Fade) ---
        self.lbl_sec_fades = self._make_inspector_section_label("2. NIVEAU AUDIO & FONDUS")
        vbox.addWidget(self.lbl_sec_fades)

        self.gen_audio_gain_widget = QWidget(tab)
        self.gen_audio_gain_widget.setObjectName("InspectorGroup")
        self.gen_audio_gain_widget.setMinimumHeight(30)
        gain_row = QHBoxLayout(self.gen_audio_gain_widget)
        gain_row.setContentsMargins(0, 0, 0, 0)
        gain_row.setSpacing(8)
        gain_row.addWidget(QLabel("Gain (dB) :"))
        self.sl_gen_volume = QSlider(Qt.Orientation.Horizontal)
        self.sl_gen_volume.setRange(-600, 60)
        self.sl_gen_volume.setValue(-30)
        self.sl_gen_volume.setToolTip("Niveau de gain audio de la Cue en décibels (-60.0 dB à +6.0 dB)")
        self.sl_gen_volume.setStyleSheet("QSlider::sub-page:horizontal { background: #68D391; border-radius: 3px; }")
        self.sl_gen_volume.valueChanged.connect(self._on_gen_volume_slider)
        self.lbl_gen_vol_val = QLabel("-3.0 dB")
        self.lbl_gen_vol_val.setFixedWidth(52)
        self.lbl_gen_vol_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_gen_vol_val.setStyleSheet("color: #A7F3D0; font-weight: bold;")
        gain_row.addWidget(self.sl_gen_volume, 1)
        gain_row.addWidget(self.lbl_gen_vol_val)
        vbox.addWidget(self.gen_audio_gain_widget)

        # Trim individuel en dB (-24.0 à +12.0 dB) applicable par clip sur Audio et Vidéo
        self.gen_trim_db_widget = QWidget(tab)
        self.gen_trim_db_widget.setObjectName("InspectorGroup")
        self.gen_trim_db_widget.setMinimumHeight(30)
        trim_db_row = QHBoxLayout(self.gen_trim_db_widget)
        trim_db_row.setContentsMargins(0, 0, 0, 0)
        trim_db_row.setSpacing(8)
        trim_db_row.addWidget(QLabel("Trim (dB) :"))
        self.sl_gen_trim_db = QSlider(Qt.Orientation.Horizontal)
        self.sl_gen_trim_db.setRange(-240, 120)
        self.sl_gen_trim_db.setValue(0)
        self.sl_gen_trim_db.setToolTip("Trim / Gain individuel de ce clip (-24.0 à +12.0 dB) pour équilibrer les sources")
        self.sl_gen_trim_db.setStyleSheet("QSlider::sub-page:horizontal { background: #FBD38D; border-radius: 3px; }")
        self.sl_gen_trim_db.valueChanged.connect(self._on_gen_trim_slider)
        self.sp_gen_trim_db = QDoubleSpinBox()
        self.sp_gen_trim_db.setRange(-24.0, 12.0)
        self.sp_gen_trim_db.setDecimals(1)
        self.sp_gen_trim_db.setSingleStep(0.5)
        self.sp_gen_trim_db.setSuffix(" dB")
        self.sp_gen_trim_db.setFixedWidth(84)
        self.sp_gen_trim_db.setToolTip("Offset de gain individuel (Trim dB) appliqué à ce clip")
        self.sp_gen_trim_db.valueChanged.connect(self._on_gen_trim_spin)
        trim_db_row.addWidget(self.sl_gen_trim_db, 1)
        trim_db_row.addWidget(self.sp_gen_trim_db)
        vbox.addWidget(self.gen_trim_db_widget)

        # --- SECTION 2C (CONTEXTUELLE CUE FADE) : FONDU AUDIO (dB) &/OU OPACITÉ VIDÉO (%) ---
        self.gen_fade_group = QWidget(tab)
        self.gen_fade_group.setObjectName("InspectorGroup")
        self.gen_fade_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        fade_vbox = QVBoxLayout(self.gen_fade_group)
        fade_vbox.setContentsMargins(0, 2, 0, 2)
        fade_vbox.setSpacing(6)

        fade_aud_row = QHBoxLayout()
        fade_aud_row.setSpacing(6)
        self.chk_fade_audio = QCheckBox("Fondu Audio :")
        self.chk_fade_audio.setChecked(True)
        self.chk_fade_audio.setToolTip("Appliquer un fondu de volume audio vers le niveau cible (en dB)")
        self.chk_fade_audio.toggled.connect(self._on_general_edited)
        self.sp_fade_target_db = QDoubleSpinBox()
        self.sp_fade_target_db.setMinimumHeight(28)
        self.sp_fade_target_db.setRange(-60.0, 6.0)
        self.sp_fade_target_db.setSuffix(" dB")
        self.sp_fade_target_db.setSingleStep(1.0)
        self.sp_fade_target_db.setToolTip("Niveau cible en décibels à atteindre en fin de Cue Fade")
        self.sp_fade_target_db.valueChanged.connect(self._on_general_edited)
        fade_aud_row.addWidget(self.chk_fade_audio)
        fade_aud_row.addWidget(self.sp_fade_target_db, 1)
        fade_vbox.addLayout(fade_aud_row)

        fade_vid_row = QHBoxLayout()
        fade_vid_row.setSpacing(6)
        self.chk_fade_video = QCheckBox("Fondu Vidéo :")
        self.chk_fade_video.setChecked(False)
        self.chk_fade_video.setToolTip("Appliquer un fondu d'opacité vidéo vers le pourcentage cible (0 % = noir)")
        self.chk_fade_video.toggled.connect(self._on_general_edited)
        self.sl_fade_target_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_fade_target_opacity.setRange(0, 100)
        self.sl_fade_target_opacity.setValue(0)
        self.sl_fade_target_opacity.setToolTip("Opacité vidéo cible en fin de fondu (0 % = transparent / noir, 100 % = opaque)")
        self.sl_fade_target_opacity.valueChanged.connect(self._on_general_edited)
        self.lbl_fade_opacity_val = QLabel("0%")
        self.lbl_fade_opacity_val.setFixedWidth(38)
        self.lbl_fade_opacity_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_fade_opacity_val.setStyleSheet("color: #90CDF4; font-weight: bold;")
        fade_vid_row.addWidget(self.chk_fade_video)
        fade_vid_row.addWidget(self.sl_fade_target_opacity, 1)
        fade_vid_row.addWidget(self.lbl_fade_opacity_val)
        fade_vbox.addLayout(fade_vid_row)

        self.chk_fade_stop_target = QCheckBox("Arrêter le média cible en fin de fondu")
        self.chk_fade_stop_target.setToolTip("Stoppe automatiquement la lecture de la cible une fois la durée du fondu écoulée")
        self.chk_fade_stop_target.toggled.connect(self._on_general_edited)
        fade_vbox.addWidget(self.chk_fade_stop_target)

        self.gen_fade_group.hide()
        vbox.addWidget(self.gen_fade_group)

        # Lignes empilées Fade-In / Fade-Out / Courbe (aucune troncature)
        g2 = QGridLayout()
        g2.setHorizontalSpacing(10)
        g2.setVerticalSpacing(8)

        self.lbl_gen_fade_in = QLabel("Fade-In :")
        self.lbl_gen_fade_in.setStyleSheet("color: #90CDF4; font-weight: 600;")
        g2.addWidget(self.lbl_gen_fade_in, 0, 0)
        self.sp_gen_fade_in = QDoubleSpinBox()
        self.sp_gen_fade_in.setMinimumHeight(28)
        self.sp_gen_fade_in.setRange(0.0, 120.0)
        self.sp_gen_fade_in.setDecimals(1)
        self.sp_gen_fade_in.setSuffix(" s")
        self.sp_gen_fade_in.setSingleStep(0.5)
        self.sp_gen_fade_in.setToolTip("Durée du fondu d'entrée (Fade-In) en secondes")
        self.sp_gen_fade_in.valueChanged.connect(self._on_fade_in_spin_edited)
        g2.addWidget(self.sp_gen_fade_in, 0, 1)

        self.lbl_gen_fade_out = QLabel("Fade-Out :")
        self.lbl_gen_fade_out.setStyleSheet("color: #FBD38D; font-weight: 600;")
        g2.addWidget(self.lbl_gen_fade_out, 1, 0)
        self.sp_gen_fade_out = QDoubleSpinBox()
        self.sp_gen_fade_out.setMinimumHeight(28)
        self.sp_gen_fade_out.setRange(0.0, 120.0)
        self.sp_gen_fade_out.setDecimals(1)
        self.sp_gen_fade_out.setSuffix(" s")
        self.sp_gen_fade_out.setSingleStep(0.5)
        self.sp_gen_fade_out.setToolTip("Durée du fondu de sortie (Fade-Out) en secondes")
        self.sp_gen_fade_out.valueChanged.connect(self._on_fade_out_spin_edited)
        g2.addWidget(self.sp_gen_fade_out, 1, 1)

        g2.addWidget(QLabel("Courbe :"), 2, 0)
        self.cb_gen_curve = QComboBox()
        self.cb_gen_curve.setMinimumHeight(28)
        self.cb_gen_curve.setToolTip("Courbe d'interpolation du fondu (S-Curve progressive ou Linéaire)")
        self.cb_gen_curve.addItems(["S-Curve", "Linear"])
        self.cb_gen_curve.currentTextChanged.connect(self._on_general_edited)
        g2.addWidget(self.cb_gen_curve, 2, 1)
        g2.setColumnStretch(1, 1)
        vbox.addLayout(g2)

        # --- SECTION 3 : TEMPORISATION (PRÉ-WAIT, DURÉE, POST-WAIT EMPILÉS PROPREMENT) ---
        vbox.addWidget(self._make_inspector_section_label("3. TEMPORISATION"))
        g3 = QGridLayout()
        g3.setHorizontalSpacing(10)
        g3.setVerticalSpacing(8)

        g3.addWidget(QLabel("Durée Cue :"), 0, 0)
        dur_row = QHBoxLayout()
        dur_row.setContentsMargins(0, 0, 0, 0)
        dur_row.setSpacing(5)
        self.sp_duration = QDoubleSpinBox()
        self.sp_duration.setMinimumHeight(28)
        self.sp_duration.setRange(0.0, 36000.0)
        self.sp_duration.setDecimals(2)
        self.sp_duration.setSuffix(" s")
        self.sp_duration.setSpecialValueText("∞")
        self.sp_duration.setToolTip(
            "Durée totale de la Cue en secondes.\n"
            "0 = ∞ (durée continue / sans limite fixe) — saisissez une valeur numérique positive pour fixer une durée précise."
        )
        self.sp_duration.valueChanged.connect(self._on_general_edited)
        dur_row.addWidget(self.sp_duration, 1)

        self.btn_duration_inf = QPushButton("∞")
        self.btn_duration_inf.setFixedSize(28, 28)
        self.btn_duration_inf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_duration_inf.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_duration_inf.setToolTip("Basculer la durée sur Infini (∞ / continue)")
        self.btn_duration_inf.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #7DD3FC;
                border: 1px solid rgba(125, 211, 252, 0.35);
                border-radius: 6px;
                font-size: 15px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #2A4365;
                border-color: #90CDF4;
                color: #FFFFFF;
            }
        """)
        self.btn_duration_inf.clicked.connect(self._on_set_duration_infinite)
        dur_row.addWidget(self.btn_duration_inf)
        g3.addLayout(dur_row, 0, 1)

        g3.addWidget(QLabel("Pré-wait :"), 1, 0)
        self.sp_pre_wait = QDoubleSpinBox()
        self.sp_pre_wait.setMinimumHeight(28)
        self.sp_pre_wait.setRange(0.0, 3600.0)
        self.sp_pre_wait.setDecimals(2)
        self.sp_pre_wait.setSuffix(" s")
        self.sp_pre_wait.setToolTip("Délai d'attente avant le démarrage effectif de la Cue après le GO")
        self.sp_pre_wait.valueChanged.connect(self._on_general_edited)
        g3.addWidget(self.sp_pre_wait, 1, 1)

        g3.addWidget(QLabel("Post-wait :"), 2, 0)
        self.sp_post_wait = QDoubleSpinBox()
        self.sp_post_wait.setMinimumHeight(28)
        self.sp_post_wait.setRange(0.0, 3600.0)
        self.sp_post_wait.setDecimals(2)
        self.sp_post_wait.setSuffix(" s")
        self.sp_post_wait.setToolTip("Délai d'attente avant le déclenchement automatique de la Cue suivante")
        self.sp_post_wait.valueChanged.connect(self._on_general_edited)
        g3.addWidget(self.sp_post_wait, 2, 1)
        g3.setColumnStretch(1, 1)
        vbox.addLayout(g3)

        # --- SECTION 4 (CONTEXTUELLE AUDIO / VIDÉO UNIQUEMENT) : DÉCOUPE CROP IN / OUT EMPILÉE ---
        self.gen_crop_group = QWidget(tab)
        self.gen_crop_group.setObjectName("InspectorGroup")
        self.gen_crop_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        crop_vbox = QVBoxLayout(self.gen_crop_group)
        crop_vbox.setContentsMargins(0, 2, 0, 2)
        crop_vbox.setSpacing(8)
        self.lbl_crop_title = self._make_inspector_section_label("4. DÉCOUPE MÉDIA (CROP IN / OUT)")
        crop_vbox.addWidget(self.lbl_crop_title)

        crop_grid = QGridLayout()
        crop_grid.setHorizontalSpacing(10)
        crop_grid.setVerticalSpacing(8)

        crop_grid.addWidget(QLabel("Crop Début (In) :"), 0, 0)
        self.sp_gen_crop_start = QDoubleSpinBox()
        self.sp_gen_crop_start.setMinimumHeight(28)
        self.sp_gen_crop_start.setRange(0.0, 36000.0)
        self.sp_gen_crop_start.setDecimals(1)
        self.sp_gen_crop_start.setSuffix(" s")
        self.sp_gen_crop_start.setToolTip("Couper le début du média (Audio / Vidéo)")
        self.sp_gen_crop_start.valueChanged.connect(self._on_gen_crop_edited)
        crop_grid.addWidget(self.sp_gen_crop_start, 0, 1)

        crop_grid.addWidget(QLabel("Crop Fin (Out) :"), 1, 0)
        crop_out_row = QHBoxLayout()
        crop_out_row.setSpacing(6)
        self.sp_gen_crop_end = QDoubleSpinBox()
        self.sp_gen_crop_end.setMinimumHeight(28)
        self.sp_gen_crop_end.setRange(0.0, 36000.0)
        self.sp_gen_crop_end.setDecimals(1)
        self.sp_gen_crop_end.setSuffix(" s")
        self.sp_gen_crop_end.setToolTip("Couper la fin du média (Audio / Vidéo)")
        self.sp_gen_crop_end.valueChanged.connect(self._on_gen_crop_edited)

        self.btn_reset_crop = QPushButton("")
        self.btn_reset_crop.setIcon(get_line_icon("reset", "#E2E8F0", 15, stroke=1.9))
        self.btn_reset_crop.setIconSize(QSize(15, 15))
        self.btn_reset_crop.setFixedSize(30, 28)
        self.btn_reset_crop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_reset_crop.setToolTip("Réinitialiser sur la durée totale d'origine du média")
        self.btn_reset_crop.clicked.connect(self._reset_media_crop)
        crop_out_row.addWidget(self.sp_gen_crop_end, 1)
        crop_out_row.addWidget(self.btn_reset_crop)
        crop_grid.addLayout(crop_out_row, 1, 1)
        crop_grid.setColumnStretch(1, 1)
        crop_vbox.addLayout(crop_grid)
        vbox.addWidget(self.gen_crop_group)

        # --- SECTION 5 : NOTE DE RÉGIE (VISIBLE DANS L'INSPECTEUR, LA CUE LIST ET EN GRAND EN MODE SHOW) ---
        vbox.addWidget(self._make_inspector_section_label("📝 NOTE DE RÉGIE"))
        self.ed_cue_notes = QPlainTextEdit(tab)
        self.ed_cue_notes.setFixedHeight(70)
        self.ed_cue_notes.setPlaceholderText("Note de régie (top jeu, entrée comédien, repère lumière/son...)")
        self.ed_cue_notes.setToolTip(
            "Note de régie libre enregistrée dans le projet .qst (Entrée : nouvelle ligne • Ctrl+Entrée ou clic hors champ pour valider).\n"
            "Affichée en aperçu dans la Cue List et en très gros caractères dans le bandeau dédié en mode Show."
        )
        self.ed_cue_notes.setStyleSheet("""
            QPlainTextEdit {
                background-color: #1B1D23;
                color: #FDE68A;
                border: 1px solid rgba(251, 211, 141, 0.30);
                border-radius: 8px;
                padding: 5px 7px;
                font-size: 11px;
            }
            QPlainTextEdit:focus {
                border-color: #FBD38D;
                background-color: #1F222B;
            }
        """)
        self.ed_cue_notes.textChanged.connect(self._on_cue_notes_edited)
        vbox.addWidget(self.ed_cue_notes)

        vbox.addStretch()
        self.inspector_tabs.add_form_scroll_tab(tab, "⚙", min_w=285, min_h=260)

    def _build_tab_audio_fade(self):
        """Onglet 2 : Audio & Fade — Disposition verticale aérée sans troncature des champs."""
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(8, 8, 8, 8)
        vbox.setSpacing(8)

        # Section 1 : Trim / Waveform interactif
        vbox.addWidget(self._make_inspector_section_label("1. FORME D'ONDE & DÉCOUPE AUDIO"))
        self.waveform_widget = WaveformTrimWidget(tab)
        self.waveform_widget.setMinimumHeight(64)
        self.waveform_widget.trim_changed.connect(self._on_waveform_trim_dragged)
        vbox.addWidget(self.waveform_widget)

        trim_grid = QGridLayout()
        trim_grid.setHorizontalSpacing(8)
        trim_grid.setVerticalSpacing(6)
        trim_grid.addWidget(QLabel("Trim Début (In) :"), 0, 0)
        self.sp_trim_start = QDoubleSpinBox()
        self.sp_trim_start.setRange(0.0, 36000.0)
        self.sp_trim_start.setDecimals(1)
        self.sp_trim_start.setSuffix(" s")
        self.sp_trim_start.valueChanged.connect(self._on_audio_tab_edited)
        trim_grid.addWidget(self.sp_trim_start, 0, 1)

        trim_grid.addWidget(QLabel("Trim Fin (Out) :"), 1, 0)
        trim_out_row = QHBoxLayout()
        trim_out_row.setSpacing(6)
        self.sp_trim_end = QDoubleSpinBox()
        self.sp_trim_end.setRange(0.0, 36000.0)
        self.sp_trim_end.setDecimals(1)
        self.sp_trim_end.setSuffix(" s")
        self.sp_trim_end.valueChanged.connect(self._on_audio_tab_edited)
        btn_pick_audio = QPushButton("")
        btn_pick_audio.setIcon(get_line_icon("folder", "#A7F3D0", 15, stroke=1.9))
        btn_pick_audio.setIconSize(QSize(15, 15))
        btn_pick_audio.setFixedSize(32, 28)
        btn_pick_audio.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_pick_audio.setToolTip("Choisir un fichier Audio...")
        btn_pick_audio.clicked.connect(self._browse_media_file)
        trim_out_row.addWidget(self.sp_trim_end, 1)
        trim_out_row.addWidget(btn_pick_audio)
        trim_grid.addLayout(trim_out_row, 1, 1)
        trim_grid.setColumnStretch(1, 1)
        vbox.addLayout(trim_grid)

        # Section 2 : Courbe S-Curve & Fondus empilés
        vbox.addWidget(self._make_inspector_section_label("2. COURBE DE FONDU (S-CURVE)"))
        self.scurve_widget = SCurveWidget(tab)
        self.scurve_widget.setMinimumHeight(58)
        vbox.addWidget(self.scurve_widget)

        fade_grid = QGridLayout()
        fade_grid.setHorizontalSpacing(8)
        fade_grid.setVerticalSpacing(6)
        self.lbl_audio_fade_in = QLabel("Fade-In :")
        self.lbl_audio_fade_in.setStyleSheet("color: #60a5fa; font-weight: 600;")
        fade_grid.addWidget(self.lbl_audio_fade_in, 0, 0)
        self.sp_fade_in = QDoubleSpinBox()
        self.sp_fade_in.setRange(0.0, 120.0)
        self.sp_fade_in.setDecimals(1)
        self.sp_fade_in.setSuffix(" s")
        self.sp_fade_in.setSingleStep(0.5)
        self.sp_fade_in.valueChanged.connect(self._on_fade_in_spin_edited)
        fade_grid.addWidget(self.sp_fade_in, 0, 1)

        self.lbl_audio_fade_out = QLabel("Fade-Out :")
        self.lbl_audio_fade_out.setStyleSheet("color: #f59e0b; font-weight: 600;")
        fade_grid.addWidget(self.lbl_audio_fade_out, 1, 0)
        self.sp_fade_out = QDoubleSpinBox()
        self.sp_fade_out.setRange(0.0, 120.0)
        self.sp_fade_out.setDecimals(1)
        self.sp_fade_out.setSuffix(" s")
        self.sp_fade_out.setSingleStep(0.5)
        self.sp_fade_out.valueChanged.connect(self._on_fade_out_spin_edited)
        fade_grid.addWidget(self.sp_fade_out, 1, 1)
        fade_grid.setColumnStretch(1, 1)
        vbox.addLayout(fade_grid)

        self.lbl_linked_fade_info = QLabel("Cue 1 : Fade-In indépendant | Fade-Out lié")
        self.lbl_linked_fade_info.setWordWrap(True)
        self.lbl_linked_fade_info.setStyleSheet("color: #93c5fd; font-size: 10px;")
        vbox.addWidget(self.lbl_linked_fade_info)

        # Section 3 : Carte Son (WASAPI) + Volume Master (dB)
        vbox.addWidget(self._make_inspector_section_label("3. SORTIE AUDIO (WASAPI)"))
        self.cb_audio_device = QComboBox()
        self.cb_audio_device.addItems(self.engine.get_available_audio_devices())
        self.cb_audio_device.currentTextChanged.connect(self._on_audio_tab_edited)
        vbox.addWidget(self.cb_audio_device)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(8)
        vol_row.addWidget(QLabel("Master :"))
        self.sl_audio_volume = QSlider(Qt.Orientation.Horizontal)
        self.sl_audio_volume.setRange(-600, 60)
        self.sl_audio_volume.setValue(-60)
        self.sl_audio_volume.valueChanged.connect(self._on_audio_volume_slider)
        self.lbl_audio_vol_db = QLabel("-6.0 dB")
        self.lbl_audio_vol_db.setFixedWidth(54)
        self.lbl_audio_vol_db.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_audio_vol_db.setStyleSheet("font-weight: bold; color: #f3f4f6;")
        vol_row.addWidget(self.sl_audio_volume, 1)
        vol_row.addWidget(self.lbl_audio_vol_db)
        vbox.addLayout(vol_row)

        trim_a_row = QHBoxLayout()
        trim_a_row.setSpacing(8)
        trim_a_row.addWidget(QLabel("Trim clip (dB) :"))
        self.sp_audio_trim_db = QDoubleSpinBox()
        self.sp_audio_trim_db.setRange(-24.0, 12.0)
        self.sp_audio_trim_db.setDecimals(1)
        self.sp_audio_trim_db.setSingleStep(0.5)
        self.sp_audio_trim_db.setSuffix(" dB")
        self.sp_audio_trim_db.setToolTip("Gain individuel (Trim dB) appliqué sur ce clip en plus du Master")
        self.sp_audio_trim_db.valueChanged.connect(self._on_audio_trim_spin)
        trim_a_row.addWidget(self.sp_audio_trim_db, 1)
        vbox.addLayout(trim_a_row)

        self.chk_audio_loop = QCheckBox("Boucle continue (Loop)")
        self.chk_audio_loop.setMinimumHeight(24)
        self.chk_audio_loop.setToolTip("Relancer automatiquement la piste audio en boucle continue en fin de lecture")
        self.chk_audio_loop.setChecked(False)
        self.chk_audio_loop.toggled.connect(self._on_audio_tab_edited)
        vbox.addWidget(self.chk_audio_loop)
        vbox.addStretch()

        self.inspector_tabs.add_form_scroll_tab(tab, "🔊", min_w=285, min_h=260)

    def _build_tab_video_layer(self):
        """Onglet 3 : Vidéo — Disposition verticale aérée (zéro chevauchement) avec Surface cible, Blend Mode, Opacité et accès Mapping / Masques FX."""
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 12)
        vbox.setSpacing(10)

        vbox.addWidget(self._make_inspector_section_label("1. SOURCE, CALQUE & SURFACE CIBLE"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        lbl_src = QLabel("Source :")
        lbl_src.setMinimumHeight(28)
        grid.addWidget(lbl_src, 0, 0)
        src_row = QHBoxLayout()
        src_row.setSpacing(6)
        self.ed_video_file = QLineEdit()
        self.ed_video_file.setMinimumHeight(28)
        self.ed_video_file.setToolTip("Chemin du fichier Vidéo ou Image associé à cette Cue")
        self.ed_video_file.textEdited.connect(self._on_video_tab_edited)
        btn_orange_browse = QPushButton("")
        btn_orange_browse.setIcon(get_line_icon("folder", "#FFFBEB", 15, stroke=1.9))
        btn_orange_browse.setIconSize(QSize(15, 15))
        btn_orange_browse.setFixedSize(32, 28)
        btn_orange_browse.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_orange_browse.setToolTip("Parcourir le disque pour choisir un fichier Vidéo ou Image")
        btn_orange_browse.setStyleSheet("""
            QPushButton {
                background-color: #5F4322;
                border-radius: 8px;
                border: 1px solid rgba(251, 211, 141, 0.55);
            }
            QPushButton:hover { background-color: #72512A; border-color: #FBD38D; }
        """)
        btn_orange_browse.clicked.connect(self._browse_media_file)
        src_row.addWidget(self.ed_video_file, 1)
        src_row.addWidget(btn_orange_browse)
        grid.addLayout(src_row, 0, 1)

        lbl_lyr = QLabel("Layer :")
        lbl_lyr.setMinimumHeight(28)
        grid.addWidget(lbl_lyr, 1, 0)
        lyr_row_w = QWidget(tab)
        lyr_row_w.setObjectName("InspectorGroup")
        lyr_row_w.setMinimumHeight(28)
        lyr_row = QHBoxLayout(lyr_row_w)
        lyr_row.setContentsMargins(0, 0, 0, 0)
        lyr_row.setSpacing(4)
        self.cb_video_layer = QComboBox(lyr_row_w)
        self.cb_video_layer.setMinimumHeight(28)
        self.cb_video_layer.setToolTip("Calque vidéo OpenGL sur lequel cette Cue est affichée (ordre : Haut = 1er plan / Dessus)")
        self.cb_video_layer.addItems([
            "Layer 1: Cyclo Fond",
            "Layer 2: Particules",
            "Layer 3: Titrage",
        ])
        self.cb_video_layer.currentTextChanged.connect(self._on_video_tab_edited)
        lyr_row.addWidget(self.cb_video_layer, 1)

        self.btn_video_layer_color = QPushButton("", lyr_row_w)
        self.btn_video_layer_color.setFixedSize(22, 22)
        self.btn_video_layer_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_video_layer_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_video_layer_color.setToolTip("Couleur dédiée du Layer sélectionné (reflétée sur les Surfaces/Maps)")
        self.btn_video_layer_color.clicked.connect(self._pick_current_video_layer_color)
        lyr_row.addWidget(self.btn_video_layer_color)

        self.btn_video_layer_up = QPushButton("↑", lyr_row_w)
        self.btn_video_layer_up.setFixedSize(26, 26)
        self.btn_video_layer_up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_video_layer_up.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_video_layer_up.setToolTip("Monter ce Layer vers le 1er plan (Dessus)")
        self.btn_video_layer_up.setStyleSheet("""
            QPushButton { background-color: #2B2F3A; color: #90CDF4; border: 1px solid rgba(144,205,244,0.35); border-radius: 6px; font-weight: 700; }
            QPushButton:hover { background-color: #2A4365; border-color: #90CDF4; }
            QPushButton:disabled { color: #475569; background-color: #20232B; border-color: rgba(255,255,255,0.06); }
        """)
        self.btn_video_layer_up.clicked.connect(lambda: self._move_current_cue_layer(-1))
        lyr_row.addWidget(self.btn_video_layer_up)

        self.btn_video_layer_down = QPushButton("↓", lyr_row_w)
        self.btn_video_layer_down.setFixedSize(26, 26)
        self.btn_video_layer_down.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_video_layer_down.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_video_layer_down.setToolTip("Descendre ce Layer vers le fond (Dessous)")
        self.btn_video_layer_down.setStyleSheet(self.btn_video_layer_up.styleSheet())
        self.btn_video_layer_down.clicked.connect(lambda: self._move_current_cue_layer(1))
        lyr_row.addWidget(self.btn_video_layer_down)
        grid.addWidget(lyr_row_w, 1, 1)

        lbl_surf = QLabel("Surface cible :")
        lbl_surf.setMinimumHeight(28)
        grid.addWidget(lbl_surf, 2, 0)
        self.cb_video_surface = QComboBox()
        self.cb_video_surface.setMinimumHeight(28)
        self.cb_video_surface.setToolTip("Surface de projection 4 coins (Mapping) associée au Layer de cette Cue")
        self.cb_video_surface.currentTextChanged.connect(self._on_video_surface_edited)
        grid.addWidget(self.cb_video_surface, 2, 1)

        lbl_blend = QLabel("Blend Mode :")
        lbl_blend.setMinimumHeight(28)
        grid.addWidget(lbl_blend, 3, 0)
        self.cb_blend_mode = QComboBox()
        self.cb_blend_mode.setMinimumHeight(28)
        self.cb_blend_mode.setToolTip("Mode de fusion OpenGL du calque (Normal, Add, Multiply, Screen)")
        self.cb_blend_mode.addItems([
            "Add (Superposition)",
            "Normal",
            "Multiply",
            "Screen",
        ])
        self.cb_blend_mode.currentTextChanged.connect(self._on_video_tab_edited)
        grid.addWidget(self.cb_blend_mode, 3, 1)

        lbl_op = QLabel("Opacité :")
        lbl_op.setMinimumHeight(28)
        grid.addWidget(lbl_op, 4, 0)
        op_widget = QWidget(tab)
        op_widget.setObjectName("InspectorGroup")
        op_widget.setMinimumHeight(28)
        op_row = QHBoxLayout(op_widget)
        op_row.setContentsMargins(0, 0, 0, 0)
        op_row.setSpacing(8)
        self.sl_video_opacity = QSlider(Qt.Orientation.Horizontal, op_widget)
        self.sl_video_opacity.setMinimumHeight(24)
        self.sl_video_opacity.setRange(0, 100)
        self.sl_video_opacity.setValue(100)
        self.sl_video_opacity.setToolTip("Opacité visuelle de la Cue (0 % = transparent, 100 % = opaque)")
        self.sl_video_opacity.valueChanged.connect(self._on_video_tab_edited)
        self.lbl_video_opacity = QLabel("100%", op_widget)
        self.lbl_video_opacity.setFixedWidth(44)
        self.lbl_video_opacity.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_video_opacity.setStyleSheet("color: #90CDF4; font-weight: bold;")
        op_row.addWidget(self.sl_video_opacity, 1)
        op_row.addWidget(self.lbl_video_opacity)
        grid.addWidget(op_widget, 4, 1)

        for r_i in range(5):
            grid.setRowMinimumHeight(r_i, 30)
        grid.setColumnStretch(1, 1)
        vbox.addLayout(grid)

        # Repère d'ordre d'empilement (Z-order) + avertissement discret si masqué sous un calque opaque
        self.lbl_video_zorder = QLabel("", tab)
        self.lbl_video_zorder.setWordWrap(True)
        self.lbl_video_zorder.setStyleSheet(
            "color: #94A3B8; font-size: 10px; font-weight: 600; padding: 2px 4px;"
        )
        vbox.addWidget(self.lbl_video_zorder)

        self.lbl_video_occlusion = QLabel("", tab)
        self.lbl_video_occlusion.setWordWrap(True)
        self.lbl_video_occlusion.setStyleSheet(
            "color: #FDE68A; background-color: rgba(245, 158, 11, 28); "
            "border: 1px solid rgba(251, 211, 141, 0.45); border-radius: 7px; "
            "padding: 5px 8px; font-size: 10px; font-weight: 600;"
        )
        self.lbl_video_occlusion.hide()
        vbox.addWidget(self.lbl_video_occlusion)

        vbox.addWidget(self._make_inspector_section_label("2. OPTIONS & ÉDITEURS VIDÉO"))
        self.chk_video_loop = QCheckBox("Boucle continue (Loop)")
        self.chk_video_loop.setMinimumHeight(26)
        self.chk_video_loop.setChecked(True)
        self.chk_video_loop.toggled.connect(self._on_video_tab_edited)
        vbox.addWidget(self.chk_video_loop)

        self.chk_hold_frame = QCheckBox("Figer sur la dernière image (Hold Last Frame)")
        self.chk_hold_frame.setMinimumHeight(26)
        self.chk_hold_frame.setChecked(True)
        self.chk_hold_frame.toggled.connect(self._on_video_tab_edited)
        vbox.addWidget(self.chk_hold_frame)

        # Deux boutons compacts pour ouvrir directement Mapping 4 coins & Masques FX
        editors_row = QHBoxLayout()
        editors_row.setSpacing(8)

        self.btn_video_open_mapping = QPushButton(" Mapping", tab)
        self.btn_video_open_mapping.setIcon(get_line_icon("mapping", "#A7F3D0", 15, stroke=1.9))
        self.btn_video_open_mapping.setIconSize(QSize(15, 15))
        self.btn_video_open_mapping.setFixedHeight(30)
        self.btn_video_open_mapping.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_video_open_mapping.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_video_open_mapping.setToolTip("Ouvrir la fenêtre Éditeur de Mapping 4 coins (OpenGL)")
        self.btn_video_open_mapping.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid rgba(104, 211, 145, 0.55);
                border-radius: 8px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #2A684B; border-color: #68D391; }
        """)
        self.btn_video_open_mapping.clicked.connect(self.open_mapping_dialog)
        editors_row.addWidget(self.btn_video_open_mapping, 1)

        self.btn_video_open_masks = QPushButton(" Masques FX", tab)
        self.btn_video_open_masks.setIcon(get_line_icon("mask", "#FBD38D", 15, stroke=1.9))
        self.btn_video_open_masks.setIconSize(QSize(15, 15))
        self.btn_video_open_masks.setFixedHeight(30)
        self.btn_video_open_masks.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_video_open_masks.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_video_open_masks.setToolTip("Ouvrir la fenêtre Éditeur de Masques Vectoriels & Effets Localisés (FX)")
        self.btn_video_open_masks.setStyleSheet("""
            QPushButton {
                background-color: #3B3224;
                color: #FFFBEB;
                border: 1px solid rgba(251, 211, 141, 0.50);
                border-radius: 8px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #5F4322; border-color: #FBD38D; }
        """)
        self.btn_video_open_masks.clicked.connect(self.open_mask_dialog)
        editors_row.addWidget(self.btn_video_open_masks, 1)

        vbox.addLayout(editors_row)

        # Section 3 : Réglages locaux par Média (Taille/Échelle, Position, Rotation, Opacité locale, Luminosité, Contraste, Saturation)
        vbox.addWidget(self._make_inspector_section_label("3. RÉGLAGES LOCAUX DU MÉDIA"))
        self.media_overrides_card = QFrame(tab)
        self.media_overrides_card.setObjectName("MediaOverridesCard")
        self.media_overrides_card.setStyleSheet("""
            QFrame#MediaOverridesCard {
                background-color: #1D212B;
                border: 1px solid rgba(56, 189, 248, 0.30);
                border-radius: 9px;
            }
            QFrame#MediaOverridesCard QLabel { background: transparent; border: none; font-size: 10px; color: #CBD5E1; }
        """)
        ov_v = QVBoxLayout(self.media_overrides_card)
        ov_v.setContentsMargins(8, 7, 8, 8)
        ov_v.setSpacing(6)

        ov_top = QHBoxLayout()
        ov_top.setSpacing(6)
        self.lbl_media_ov_target = QLabel("Média actif — réglages locaux indépendants du Layer", self.media_overrides_card)
        self.lbl_media_ov_target.setStyleSheet("color: #7DD3FC; font-weight: 700; font-size: 10px;")
        ov_top.addWidget(self.lbl_media_ov_target, 1)

        self.btn_reset_media_overrides = QPushButton("↺ Réinitialiser le média", self.media_overrides_card)
        self.btn_reset_media_overrides.setFixedHeight(22)
        self.btn_reset_media_overrides.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_media_overrides.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_reset_media_overrides.setToolTip("Remettre à zéro l'échelle, position, rotation, opacité et colorimétrie locales de ce média")
        self.btn_reset_media_overrides.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #FDE68A;
                border: 1px solid rgba(251, 211, 141, 0.40);
                border-radius: 6px;
                padding: 1px 8px;
                font-size: 10px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #4A3B22; color: #FFFFFF; border-color: #FBD38D; }
        """)
        self.btn_reset_media_overrides.clicked.connect(self._reset_current_media_overrides)
        ov_top.addWidget(self.btn_reset_media_overrides)
        ov_v.addLayout(ov_top)

        ov_grid = QGridLayout()
        ov_grid.setHorizontalSpacing(6)
        ov_grid.setVerticalSpacing(5)
        ov_grid.setColumnStretch(1, 1)

        # Échelle X / Y + Lier
        ov_grid.addWidget(QLabel("Échelle X/Y :"), 0, 0)
        sc_row = QHBoxLayout()
        sc_row.setSpacing(4)
        self.sp_media_scale_x = QDoubleSpinBox(self.media_overrides_card)
        self.sp_media_scale_x.setRange(10.0, 400.0)
        self.sp_media_scale_x.setDecimals(1)
        self.sp_media_scale_x.setSingleStep(5.0)
        self.sp_media_scale_x.setSuffix("%")
        self.sp_media_scale_x.setValue(100.0)
        self.sp_media_scale_x.valueChanged.connect(lambda v: self._on_media_scale_changed("x", v))
        self.sp_media_scale_y = QDoubleSpinBox(self.media_overrides_card)
        self.sp_media_scale_y.setRange(10.0, 400.0)
        self.sp_media_scale_y.setDecimals(1)
        self.sp_media_scale_y.setSingleStep(5.0)
        self.sp_media_scale_y.setSuffix("%")
        self.sp_media_scale_y.setValue(100.0)
        self.sp_media_scale_y.valueChanged.connect(lambda v: self._on_media_scale_changed("y", v))
        self.chk_media_scale_lock = QCheckBox("🔗", self.media_overrides_card)
        self.chk_media_scale_lock.setChecked(True)
        self.chk_media_scale_lock.setToolTip("Lier proportionnellement Échelle X et Échelle Y")
        sc_row.addWidget(self.sp_media_scale_x, 1)
        sc_row.addWidget(self.sp_media_scale_y, 1)
        sc_row.addWidget(self.chk_media_scale_lock)
        ov_grid.addLayout(sc_row, 0, 1)

        # Position X / Y (%)
        ov_grid.addWidget(QLabel("Position X/Y :"), 1, 0)
        pos_row = QHBoxLayout()
        pos_row.setSpacing(4)
        self.sp_media_pos_x = QDoubleSpinBox(self.media_overrides_card)
        self.sp_media_pos_x.setRange(-100.0, 100.0)
        self.sp_media_pos_x.setDecimals(1)
        self.sp_media_pos_x.setSingleStep(2.0)
        self.sp_media_pos_x.setPrefix("X ")
        self.sp_media_pos_x.setSuffix("%")
        self.sp_media_pos_x.valueChanged.connect(self._on_media_overrides_edited)
        self.sp_media_pos_y = QDoubleSpinBox(self.media_overrides_card)
        self.sp_media_pos_y.setRange(-100.0, 100.0)
        self.sp_media_pos_y.setDecimals(1)
        self.sp_media_pos_y.setSingleStep(2.0)
        self.sp_media_pos_y.setPrefix("Y ")
        self.sp_media_pos_y.setSuffix("%")
        self.sp_media_pos_y.valueChanged.connect(self._on_media_overrides_edited)
        pos_row.addWidget(self.sp_media_pos_x, 1)
        pos_row.addWidget(self.sp_media_pos_y, 1)
        ov_grid.addLayout(pos_row, 1, 1)

        # Rotation (°)
        ov_grid.addWidget(QLabel("Rotation :"), 2, 0)
        rot_row = QHBoxLayout()
        rot_row.setSpacing(4)
        self.sl_media_rot = QSlider(Qt.Orientation.Horizontal, self.media_overrides_card)
        self.sl_media_rot.setRange(-180, 180)
        self.sl_media_rot.setValue(0)
        self.sp_media_rot = QDoubleSpinBox(self.media_overrides_card)
        self.sp_media_rot.setRange(-180.0, 180.0)
        self.sp_media_rot.setDecimals(1)
        self.sp_media_rot.setSuffix("°")
        self.sp_media_rot.setFixedWidth(72)
        self.sl_media_rot.valueChanged.connect(lambda v: self.sp_media_rot.setValue(float(v)))
        self.sp_media_rot.valueChanged.connect(self._on_media_rot_spin_changed)
        rot_row.addWidget(self.sl_media_rot, 1)
        rot_row.addWidget(self.sp_media_rot)
        ov_grid.addLayout(rot_row, 2, 1)

        # Opacité locale média (%)
        ov_grid.addWidget(QLabel("Opacité média :"), 3, 0)
        mop_row = QHBoxLayout()
        mop_row.setSpacing(4)
        self.sl_media_opacity = QSlider(Qt.Orientation.Horizontal, self.media_overrides_card)
        self.sl_media_opacity.setRange(0, 100)
        self.sl_media_opacity.setValue(100)
        self.sl_media_opacity.valueChanged.connect(self._on_media_overrides_edited)
        self.lbl_media_opacity = QLabel("100%", self.media_overrides_card)
        self.lbl_media_opacity.setFixedWidth(38)
        self.lbl_media_opacity.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        mop_row.addWidget(self.sl_media_opacity, 1)
        mop_row.addWidget(self.lbl_media_opacity)
        ov_grid.addLayout(mop_row, 3, 1)

        # Luminosité (-100..+100)
        ov_grid.addWidget(QLabel("Luminosité :"), 4, 0)
        br_row = QHBoxLayout()
        br_row.setSpacing(4)
        self.sl_media_bright = QSlider(Qt.Orientation.Horizontal, self.media_overrides_card)
        self.sl_media_bright.setRange(-100, 100)
        self.sl_media_bright.setValue(0)
        self.sl_media_bright.valueChanged.connect(self._on_media_overrides_edited)
        self.lbl_media_bright = QLabel("0%", self.media_overrides_card)
        self.lbl_media_bright.setFixedWidth(38)
        self.lbl_media_bright.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        br_row.addWidget(self.sl_media_bright, 1)
        br_row.addWidget(self.lbl_media_bright)
        ov_grid.addLayout(br_row, 4, 1)

        # Contraste (0..200%)
        ov_grid.addWidget(QLabel("Contraste :"), 5, 0)
        ct_row = QHBoxLayout()
        ct_row.setSpacing(4)
        self.sl_media_contrast = QSlider(Qt.Orientation.Horizontal, self.media_overrides_card)
        self.sl_media_contrast.setRange(0, 200)
        self.sl_media_contrast.setValue(100)
        self.sl_media_contrast.valueChanged.connect(self._on_media_overrides_edited)
        self.lbl_media_contrast = QLabel("100%", self.media_overrides_card)
        self.lbl_media_contrast.setFixedWidth(38)
        self.lbl_media_contrast.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ct_row.addWidget(self.sl_media_contrast, 1)
        ct_row.addWidget(self.lbl_media_contrast)
        ov_grid.addLayout(ct_row, 5, 1)

        # Saturation (0..200%)
        ov_grid.addWidget(QLabel("Saturation :"), 6, 0)
        st_row = QHBoxLayout()
        st_row.setSpacing(4)
        self.sl_media_sat = QSlider(Qt.Orientation.Horizontal, self.media_overrides_card)
        self.sl_media_sat.setRange(0, 200)
        self.sl_media_sat.setValue(100)
        self.sl_media_sat.valueChanged.connect(self._on_media_overrides_edited)
        self.lbl_media_sat = QLabel("100%", self.media_overrides_card)
        self.lbl_media_sat.setFixedWidth(38)
        self.lbl_media_sat.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        st_row.addWidget(self.sl_media_sat, 1)
        st_row.addWidget(self.lbl_media_sat)
        ov_grid.addLayout(st_row, 6, 1)

        ov_v.addLayout(ov_grid)
        vbox.addWidget(self.media_overrides_card)
        vbox.addStretch()
        self.inspector_tabs.add_form_scroll_tab(tab, "", min_w=275, min_h=240)

    def _build_tab_network_osc(self):
        """Onglet 4 : Envois Réseau & Contrôle modulaires à la demande (OSC UDP, Art-Net DMX, MIDI Out empilables)."""
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(8, 6, 8, 8)
        vbox.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        lbl_sec = self._make_inspector_section_label("ENVOIS RÉSEAU & CONTRÔLE")
        hdr.addWidget(lbl_sec, 1)

        self.lbl_net_sends_count = QLabel("0", tab)
        self.lbl_net_sends_count.setStyleSheet(
            "background-color: #2B2F3A; color: #90CDF4; border: 1px solid rgba(144,205,244,0.35); "
            "border-radius: 9px; padding: 1px 7px; font-size: 10px; font-weight: 700;"
        )
        hdr.addWidget(self.lbl_net_sends_count)

        self.btn_add_network_send = QPushButton("＋ Ajouter un envoi", tab)
        self.btn_add_network_send.setFixedHeight(26)
        self.btn_add_network_send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_network_send.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_add_network_send.setToolTip(
            "Ajouter une commande OSC (UDP), Art-Net DMX ou MIDI Out sur cette Cue (cumulables librement)"
        )
        self.btn_add_network_send.setStyleSheet("""
            QPushButton {
                background-color: #2A4365;
                color: #EBF8FF;
                border: 1px solid #90CDF4;
                border-radius: 7px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #33537D; color: #FFFFFF; }
        """)
        self.btn_add_network_send.clicked.connect(self._open_add_network_send_menu)
        hdr.addWidget(self.btn_add_network_send)
        vbox.addLayout(hdr)

        self.lbl_net_sends_empty = QLabel(
            "Aucun envoi configuré sur cette Cue.\n"
            "Cliquez sur « ＋ Ajouter un envoi » pour empiler autant d'envois OSC, Art-Net DMX ou MIDI que souhaité.",
            tab,
        )
        self.lbl_net_sends_empty.setWordWrap(True)
        self.lbl_net_sends_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_net_sends_empty.setStyleSheet(
            "color: #94A3B8; background-color: #1B1D23; border: 1px dashed rgba(255,255,255,0.12); "
            "border-radius: 9px; padding: 16px 12px; font-size: 11px;"
        )
        vbox.addWidget(self.lbl_net_sends_empty)

        self.network_sends_host = QWidget(tab)
        self.network_sends_host.setObjectName("InspectorGroup")
        self.network_sends_layout = QVBoxLayout(self.network_sends_host)
        self.network_sends_layout.setContentsMargins(0, 0, 0, 0)
        self.network_sends_layout.setSpacing(6)
        vbox.addWidget(self.network_sends_host)

        vbox.addStretch()
        self._network_send_cards: List[NetworkSendCard] = []
        self._last_network_cards_sig = None
        self.inspector_tabs.add_form_scroll_tab(tab, "📡", min_w=275, min_h=220)

    def _open_add_network_send_menu(self):
        cue = self.model.current_cue()
        if cue is None or cue.is_chapter():
            return
        menu = QMenu(self)
        act_osc = menu.addAction("📡 OSC (UDP) — Commande réseau")
        act_osc.triggered.connect(lambda: self._add_network_send_to_current_cue("OSC"))
        act_art = menu.addAction("💡 Art-Net DMX (UDP 6454) — Canal lumière")
        act_art.triggered.connect(lambda: self._add_network_send_to_current_cue("Art-Net"))
        act_mid = menu.addAction("🎹 MIDI Out — Note / CC / Program Change")
        act_mid.triggered.connect(lambda: self._add_network_send_to_current_cue("MIDI"))
        menu.exec(self.btn_add_network_send.mapToGlobal(self.btn_add_network_send.rect().bottomLeft()))

    def _add_network_send_to_current_cue(self, protocol: str):
        cue = self.model.current_cue()
        if cue is None or cue.is_chapter():
            return
        self.model.push_undo_state(f"Ajout envoi {protocol} (Cue {cue.num})")
        if not isinstance(cue.network_sends, list):
            cue.network_sends = []
        if not cue.network_sends:
            # Préserver d'éventuels anciens champs legacy avant d'ajouter le nouveau bloc
            cue.network_sends = cue.get_effective_network_sends()
        if protocol == "OSC":
            new_send = Cue.make_network_send(
                "OSC",
                ip=cue.osc_ip or "127.0.0.1",
                port=cue.osc_port or 53000,
                address=f"/qstack/cue/{cue.num}/go",
                value="1",
            )
        elif protocol == "Art-Net":
            new_send = Cue.make_network_send(
                "Art-Net",
                ip=cue.osc_ip or "127.0.0.1",
                universe=cue.artnet_universe,
                channel=cue.artnet_channel or 1,
                value=cue.artnet_value,
                fade_enabled=(cue.cue_type == "Fade"),
            )
        else:
            new_send = Cue.make_network_send(
                "MIDI",
                device=cue.midi_out_device,
                msg_type="Note",
                channel=1,
                number=60,
                value=127,
            )
        cue.network_sends.append(new_send)
        cue.sync_legacy_network_fields_from_sends()
        self._last_network_cards_sig = None
        self.model.notify_cue_updated(cue)

    def _rebuild_network_sends_cards(self, cue: Optional[Cue], force: bool = False):
        if not hasattr(self, "network_sends_layout"):
            return
        if cue is None or cue.is_chapter():
            sends: List[Dict[str, Any]] = []
            cid = ""
        else:
            if not isinstance(cue.network_sends, list):
                cue.network_sends = []
            if not cue.network_sends and cue.has_outbound_triggers():
                cue.network_sends = cue.get_effective_network_sends()
            sends = cue.network_sends
            cid = cue.id

        sig = (cid, tuple((str(s.get("id", "")), str(s.get("protocol", ""))) for s in sends))
        self.lbl_net_sends_count.setText(str(len(sends)))
        self.btn_add_network_send.setEnabled(cue is not None and not cue.is_chapter())
        self.lbl_net_sends_empty.setVisible(len(sends) == 0)

        if not force and sig == self._last_network_cards_sig:
            return
        self._last_network_cards_sig = sig

        while self.network_sends_layout.count():
            item = self.network_sends_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._network_send_cards.clear()

        for send_cfg in sends:
            card = NetworkSendCard(send_cfg, self.network_sends_host)
            card.sig_changed.connect(self._on_network_send_card_changed)
            card.sig_test_requested.connect(self._test_single_network_send)
            card.sig_duplicate_requested.connect(self._duplicate_network_send)
            card.sig_delete_requested.connect(self._delete_network_send)
            self.network_sends_layout.addWidget(card)
            self._network_send_cards.append(card)
        if getattr(self, "_show_lock_active", False):
            self._apply_inspector_show_lock(True)

    def _on_network_send_card_changed(self, updated_cfg: Dict[str, Any]):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if cue is None or not isinstance(cue.network_sends, list):
            return
        sid = str(updated_cfg.get("id") or "")
        for i, s in enumerate(cue.network_sends):
            if str(s.get("id") or "") == sid:
                cue.network_sends[i] = dict(updated_cfg)
                break
        cue.sync_legacy_network_fields_from_sends()
        self.lbl_artnet_badge.setText(f"Art-Net : Univ {cue.artnet_universe} ●")
        self.model.notify_cue_updated(cue)

    def _duplicate_network_send(self, send_id: str):
        cue = self.model.current_cue()
        if cue is None or not isinstance(cue.network_sends, list):
            return
        for idx, s in enumerate(cue.network_sends):
            if str(s.get("id") or "") == send_id:
                self.model.push_undo_state(f"Duplication envoi {s.get('protocol', 'OSC')} (Cue {cue.num})")
                clone = dict(s)
                clone.pop("id", None)
                dup = Cue.make_network_send(clone.get("protocol", "OSC"), **clone)
                cue.network_sends.insert(idx + 1, dup)
                cue.sync_legacy_network_fields_from_sends()
                self._last_network_cards_sig = None
                self.model.notify_cue_updated(cue)
                return

    def _delete_network_send(self, send_id: str):
        cue = self.model.current_cue()
        if cue is None or not isinstance(cue.network_sends, list):
            return
        before = len(cue.network_sends)
        kept = [s for s in cue.network_sends if str(s.get("id") or "") != send_id]
        if len(kept) != before:
            self.model.push_undo_state(f"Suppression envoi réseau (Cue {cue.num})")
            cue.network_sends = kept
            cue.sync_legacy_network_fields_from_sends()
            self._last_network_cards_sig = None
            self.model.notify_cue_updated(cue)

    def _test_single_network_send(self, send_cfg: Dict[str, Any]):
        cue = self.model.current_cue()
        ok = self.engine.execute_network_send(send_cfg, fallback_cue=cue)
        proto = str(send_cfg.get("protocol", "OSC"))
        if proto == "OSC":
            self._learn_record_step({
                "type": "osc",
                "ip": send_cfg.get("ip", "127.0.0.1"),
                "port": int(send_cfg.get("port", 53000) or 53000),
                "address": send_cfg.get("address", "/qstack/go"),
                "value": str(send_cfg.get("value", "") or "1"),
            })
        elif proto == "Art-Net":
            self._learn_record_step({
                "type": "artnet",
                "ip": send_cfg.get("ip", "127.0.0.1"),
                "universe": int(send_cfg.get("universe", 0) or 0),
                "channel": int(send_cfg.get("channel", 1) or 1),
                "value": int(send_cfg.get("value", 255) if send_cfg.get("value") is not None else 255),
            })
        elif proto == "MIDI":
            self._learn_record_step({
                "type": "midi",
                "device": str(send_cfg.get("device", "") or ""),
                "msg_type": str(send_cfg.get("msg_type", "Note") or "Note"),
                "channel": int(send_cfg.get("channel", 1) or 1),
                "number": int(send_cfg.get("number", 60) if send_cfg.get("number") is not None else 60),
                "value": int(send_cfg.get("value", 127) if send_cfg.get("value") is not None else 127),
            })
            if not ok:
                self.model.log("⚠ MIDI OUT : aucun port de sortie MIDI disponible sur ce PC (installez un contrôleur ou loopMIDI).")

    def _build_console_log_panel(self, parent_splitter: Optional[QSplitter] = None):
        log_frame = QFrame(self)
        self.log_frame = log_frame
        log_frame.setObjectName("InspectorCard")
        vbox = QVBoxLayout(log_frame)
        vbox.setContentsMargins(6, 4, 6, 6)
        vbox.setSpacing(4)

        header = QHBoxLayout()
        lbl_title = QLabel("Console log", log_frame)
        lbl_title.setStyleSheet("color: #d1d5db; font-weight: bold; font-size: 12px;")
        btn_clear = QPushButton("Effacer", log_frame)
        btn_clear.setFixedHeight(20)
        btn_clear.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_clear.setStyleSheet("font-size: 10px; padding: 1px 6px; background: #2d323b; border: 1px solid #3f4652; border-radius: 3px;")
        btn_clear.clicked.connect(lambda: self.console_log.clear())
        header.addWidget(lbl_title)
        header.addStretch()
        header.addWidget(btn_clear)
        vbox.addLayout(header)

        self.console_log = QPlainTextEdit(log_frame)
        self.console_log.setReadOnly(True)
        self.console_log.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.console_log.setStyleSheet("""
            QPlainTextEdit {
                background-color: #1B1D23;
                color: #F1F5F9;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 6px;
            }
        """)
        vbox.addWidget(self.console_log)
        if parent_splitter is not None:
            parent_splitter.addWidget(log_frame)

    def _init_demo_console_log(self):
        """Affiche un message de démarrage factuel et propre dans la Console Log."""
        self.console_log.clear()
        self._append_log(
            f"{QSTACK_APP_NAME} v{QSTACK_VERSION} prêt — OSC/Companion UDP :{self.model.osc_listen_port} • Art-Net UDP :6454 • F1 : Manuel"
        )

    # --------------------------------------------------------------------------
    # CONNEXIONS ET SYNCHRONISATION MODÈLE <-> INTERFACE
    # --------------------------------------------------------------------------
    def _connect_signals(self):
        self.model.project_loaded.connect(self._on_project_loaded)
        self.model.cues_reordered.connect(self._on_project_loaded)
        self.model.cue_added.connect(lambda _: self._rebuild_cue_table())
        self.model.cue_removed.connect(lambda _: self._rebuild_cue_table())
        self.model.cue_updated.connect(self._on_cue_updated)
        self.model.cue_runtime_updated.connect(self._on_cue_runtime_updated)
        self.model.selection_changed.connect(self._on_selection_changed)
        self.model.layers_changed.connect(self._refresh_inspector_layers_combo)
        self.model.surfaces_changed.connect(self._refresh_inspector_layers_combo)
        self.model.layers_changed.connect(self._on_learn_layers_changed)
        self.model.surfaces_changed.connect(self._on_learn_surfaces_changed)
        self.model.macros_changed.connect(self._on_macros_library_changed)
        self.model.layers_changed.connect(lambda: self._refresh_video_zorder_and_occlusion(self.model.current_cue()))
        self.model.surfaces_changed.connect(lambda: self._refresh_video_zorder_and_occlusion(self.model.current_cue()))
        self.model.layers_changed.connect(self._on_feedback_layers_changed)
        self.model.cue_updated.connect(self._on_feedback_cue_or_selection_changed)
        self.model.selection_changed.connect(self._on_feedback_cue_or_selection_changed)
        self.model.cue_runtime_updated.connect(self._on_feedback_cue_runtime)
        self.model.settings_changed.connect(self.apply_app_settings)
        self.model.scheduler_changed.connect(self._refresh_clock_scheduler_badge)
        self.model.dirty_changed.connect(lambda _d: self._update_window_title())
        self.model.log_message.connect(self._append_log)

        self.engine.sig_timecode_updated.connect(self.lbl_timecode.setText)
        self.engine.sig_elapsed_timer_updated.connect(self._on_elapsed_timer_updated)
        self.engine.sig_main_timer_updated.connect(self._on_main_timer_updated)
        self.engine.sig_pause_state_changed.connect(self._set_pause_button_style)
        self.engine.sig_pause_state_changed.connect(lambda _p: self._emit_feedback_transport())
        self.engine.sig_blackout_changed.connect(self._set_blackout_button_style)
        self.engine.sig_blackout_changed.connect(lambda _b: self._emit_feedback_transport())
        self.engine.sig_blackout_changed.connect(self._on_learn_blackout_changed)
        self.engine.sig_video_freeze_changed.connect(self._on_learn_freeze_changed)
        self.engine.sig_open_history_requested.connect(self.open_action_history_dialog)
        self.engine.sig_run_macro_requested.connect(self._on_engine_run_macro_requested)
        self.engine.sig_playing_cue_changed.connect(self._on_playing_cue_banner_updated)
        self.engine.sig_panic_state.connect(self._on_engine_panic_state)
        self.engine.sig_next_cue_changed.connect(self._on_next_cue_label_updated)

        self.network.sig_status_changed.connect(self._on_osc_status_changed)
        self.network.sig_log.connect(self._append_log)
        self.network.sig_select_prev.connect(self._select_previous_cue_no_trigger)
        self.network.sig_select_next.connect(self._select_next_cue_no_trigger)
        self.network.sig_command_line.connect(lambda cmd: self.execute_command_line(cmd, source="OSC"))
        self.network.sig_run_macro.connect(lambda num: self.run_macro_by_number(num, source="OSC"))

        self.midi.sig_midi_message.connect(self._on_midi_command_received)
        self.midi.sig_midi_status.connect(lambda ok, msg: self._append_log(msg))
        if hasattr(self, "dashboard_widget") and self.dashboard_widget is not None:
            self.dashboard_widget.sig_dashboard_selection_changed.connect(self._on_dashboard_selection_changed)

    def _refresh_show_note_banner(self, force: bool = False):
        """Rafraîchit instantanément le bandeau Mode Show (Cue active + Note de régie en gros caractères)."""
        banner = getattr(self, "show_cue_note_banner", None)
        if banner is not None:
            banner.refresh(force=force)

    def _on_next_cue_label_updated(self, txt: str):
        self.lbl_next_cue.setText(f"✎ SÉLECTION : {txt}")
        self._refresh_show_note_banner()
        self._emit_feedback_transport()

    def _on_playing_cue_banner_updated(self, state: str, text: str):
        """Met à jour le bandeau pastel arrondi en haut indiquant la Cue en cours de lecture au plateau."""
        self.btn_playing_banner.setText(text)
        self._refresh_show_note_banner()
        prev_fb_state = getattr(self, "_last_fb_playing_state", "idle")
        self._last_fb_playing_state = state
        if state != prev_fb_state or bool(getattr(self.model.settings, "osc_feedback_enabled", False) or getattr(self.model.settings, "midi_feedback_enabled", False)):
            self._emit_feedback_transport(state_override=state)
            if state != prev_fb_state and state not in ("playing", "prewait"):
                self._emit_feedback_time_remaining(force=True)
        if state == "playing":
            self.btn_playing_banner.setStyleSheet("""
                QPushButton {
                    background-color: #22543D;
                    color: #F0FFF4;
                    border: 1px solid #68D391;
                    border-radius: 7px;
                    padding: 2px 10px;
                }
                QPushButton:hover {
                    background-color: #2A684B;
                }
            """)
        elif state == "paused":
            self.btn_playing_banner.setStyleSheet("""
                QPushButton {
                    background-color: #5F4322;
                    color: #FFFBEB;
                    border: 1px solid #FBD38D;
                    border-radius: 7px;
                    padding: 2px 10px;
                }
                QPushButton:hover {
                    background-color: #72512A;
                }
            """)
        elif state == "prewait":
            self.btn_playing_banner.setStyleSheet("""
                QPushButton {
                    background-color: #4D381B;
                    color: #FEF3C7;
                    border: 1px solid #FBD38D;
                    border-radius: 7px;
                    padding: 2px 10px;
                }
            """)
        else:
            self.btn_playing_banner.setStyleSheet("""
                QPushButton {
                    background-color: #1B1D23;
                    color: #94A3B8;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 7px;
                    padding: 2px 10px;
                }
                QPushButton:hover {
                    background-color: #2B2F3A;
                    color: #F1F5F9;
                }
            """)

    def _jump_to_playing_cue(self):
        """Permet en 1 clic sur le bandeau 'EN LECTURE' de ramener la sélection sur la Cue qui joue au plateau."""
        active_cue = self.engine.get_primary_active_cue()
        if active_cue is not None:
            idx = self.model.get_index_of_cue(active_cue)
            if 0 <= idx < len(self.model.cues):
                self.model.select_cue(idx)
                self.cue_table.scrollToItem(self.cue_table.item(idx, 0))
        self.cue_table.setFocus()

    # --------------------------------------------------------------------------
    # RETOUR D'ÉTAT (FEEDBACK) OSC & MIDI ÉVÉNEMENTIEL (ZÉRO POLLING)
    # --------------------------------------------------------------------------
    def _emit_feedback_transport(self, state_override: Optional[str] = None):
        cfg = self.model.settings
        if not (bool(getattr(cfg, "osc_feedback_enabled", False)) or bool(getattr(cfg, "midi_feedback_enabled", False))):
            return
        active_cue = self.engine.get_primary_active_cue()
        if state_override is not None:
            st = state_override
        elif active_cue is not None:
            if getattr(self.engine, "_is_paused", False) or active_cue.status == "Paused":
                st = "paused"
            elif active_cue.status == "Pre-Wait":
                st = "prewait"
            else:
                st = "playing"
        else:
            st = "idle"
        is_paused = (st == "paused") or bool(getattr(self.engine, "_is_paused", False))
        is_playing = (st in ("playing", "prewait")) and (not is_paused)
        active_label = f"{active_cue.num} - {active_cue.name}" if active_cue is not None else ""

        next_cue = None
        if self.model.cues:
            nxt_idx = self.model.find_next_playable_index(self.model.selected_index, inclusive=True)
            if 0 <= nxt_idx < len(self.model.cues):
                next_cue = self.model.cues[nxt_idx]
        next_label = f"{next_cue.num} - {next_cue.name}" if next_cue is not None else ""

        self.feedback.sync_transport_state(
            cfg,
            playing=is_playing,
            paused=is_paused,
            locked=bool(getattr(self, "_show_lock_active", False)),
            blackout=bool(getattr(self.engine, "_force_blackout", False)),
            active_label=active_label,
            next_label=next_label,
        )

    def _emit_feedback_time_remaining(self, force: bool = False):
        cfg = self.model.settings
        if not bool(getattr(cfg, "osc_feedback_enabled", False)):
            return
        active_cue = self.engine.get_primary_active_cue()
        is_paused = bool(getattr(self.engine, "_is_paused", False))
        if active_cue is None:
            self.feedback.emit_osc_time_remaining(cfg, 0.0, is_playing=False, force=force)
            return
        is_playing = (not is_paused) and (active_cue.status in ("Active", "Pre-Wait"))
        if active_cue.status == "Pre-Wait":
            rem = max(0.0, float(active_cue.pre_wait) - float(active_cue.pre_wait_elapsed))
        else:
            eff_dur = float(self.engine._get_effective_duration(active_cue))
            if active_cue.cue_type == "Image" or eff_dur <= 0.0:
                rem = -1.0
            else:
                rem = max(0.0, eff_dur - float(active_cue.elapsed_time))
        self.feedback.emit_osc_time_remaining(cfg, rem, is_playing=is_playing, force=force)

    def _on_feedback_cue_runtime(self, _index: int):
        if bool(getattr(self.model.settings, "osc_feedback_enabled", False)):
            self._emit_feedback_time_remaining(force=False)

    def _on_feedback_layers_changed(self):
        cfg = self.model.settings
        if not bool(getattr(cfg, "midi_feedback_enabled", False)):
            return
        self.feedback.sync_faders_and_layers(cfg, layers=self.model.layers, active_cue=self.model.current_cue())

    def _on_feedback_cue_or_selection_changed(self, _index: int = -1):
        cfg = self.model.settings
        if not (bool(getattr(cfg, "osc_feedback_enabled", False)) or bool(getattr(cfg, "midi_feedback_enabled", False))):
            return
        self._emit_feedback_transport()
        if bool(getattr(cfg, "midi_feedback_enabled", False)):
            self.feedback.sync_faders_and_layers(cfg, layers=self.model.layers, active_cue=self.model.current_cue())

    def open_settings_dialog(self):
        dlg = SettingsDialog(self.model, self.engine, self.network, self)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self.cue_table.setFocus()

    def open_midi_dialog(self):
        dlg = MidiMappingDialog(self.model, self.midi, self)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self.cue_table.setFocus()

    def open_mapping_dialog(self):
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : déverrouillez (Ctrl+L) pour ouvrir l'Éditeur de Mapping.")
            return
        dlg = MappingEditorDialog(self.model, self.engine, self)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self.cue_table.setFocus()

    def open_mask_dialog(self):
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : déverrouillez (Ctrl+L) pour ouvrir l'Éditeur de Masques.")
            return
        dlg = MaskEditorDialog(self.model, self.engine, self)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self.cue_table.setFocus()

    def _refresh_inspector_layers_combo(self):
        self._load_cue_into_inspector(self.model.current_cue())

    def _select_previous_cue_no_trigger(self):
        """Flèche Haut : remonte de Cue en Cue dans la liste SANS les lancer."""
        if not self.model.cues:
            return
        new_idx = max(0, self.model.selected_index - 1)
        self.model.select_cue(new_idx)
        self.engine._emit_next_cue_label()
        self.engine._update_main_display_timer()

    def _select_next_cue_no_trigger(self):
        """Flèche Bas : descend de Cue en Cue dans la liste SANS les lancer."""
        if not self.model.cues:
            return
        new_idx = min(len(self.model.cues) - 1, self.model.selected_index + 1)
        self.model.select_cue(new_idx)
        self.engine._emit_next_cue_label()
        self.engine._update_main_display_timer()

    def _on_midi_command_received(self, msg_type: str, channel: int, number: int, value: int):
        """Exécute en temps réel les commandes du logiciel mappées en MIDI (Boutons, Cart Pads & Faders CC)."""
        if msg_type == "Note" and value > 0 and hasattr(self, "cart_widget") and self.cart_widget is not None:
            self.cart_widget.trigger_by_midi_note(number)
        mappings = self.model.settings.midi_mappings
        if not isinstance(mappings, dict):
            return

        for action_key, m in mappings.items():
            if not isinstance(m, dict) or not m.get("enabled", False):
                continue
            if m.get("msg_type", "Note") != msg_type:
                continue
            m_ch = int(m.get("channel", 0))
            if m_ch != 0 and m_ch != channel:
                continue
            if int(m.get("number", -1)) != number:
                continue

            # Faders continus (CC 0..127)
            if action_key == "fader_volume":
                cue = self.model.current_cue()
                if cue:
                    db = round(-60.0 + (value / 127.0) * 66.0, 1)
                    cue.volume_db = db
                    cue.current_volume_db = cue.effective_volume_db()
                    self.model.notify_cue_updated(cue)
                continue
            elif action_key == "fader_fade_out":
                idx = self.model.selected_index
                if 0 <= idx < len(self.model.cues):
                    fout = round((value / 127.0) * 30.0, 1)
                    self.model.set_cue_fade_out(idx, fout)
                continue
            elif action_key == "fader_opacity":
                cue = self.model.current_cue()
                if cue:
                    cue.opacity = int(round((value / 127.0) * 100.0))
                    self.model.notify_cue_updated(cue)
                continue

            # Actions de déclenchement (Note On, Program Change, ou CC > 63)
            if msg_type == "CC" and value < 64:
                continue

            if action_key == "go":
                self.engine.trigger_go()
            elif action_key == "goback":
                self.engine.trigger_goback()
            elif action_key == "pause":
                self.engine.trigger_pause_toggle()
            elif action_key == "panic":
                self.engine.trigger_panic()
            elif action_key == "select_next":
                self._select_next_cue_no_trigger()
            elif action_key == "select_prev":
                self._select_previous_cue_no_trigger()
            elif action_key == "trigger_selected":
                self.engine.trigger_selected_cue()
            elif action_key == "blackout":
                self.engine.force_blackout_screen()

    # --------------------------------------------------------------------------
    # GESTION DES MODULES DOCKABLES, MULTI-ÉCRANS & MÉMOIRES D'INTERFACE (PHASES)
    # --------------------------------------------------------------------------
    def _get_dock_map(self):
        return {
            "preview":   (self.dock_preview, "show_preview_panel"),
            "layers":    (self.dock_layers, "show_layer_stack_panel"),
            "inspector": (self.dock_inspector, "show_inspector"),
            "console":   (self.dock_console, "show_console_log"),
        }

    def _on_dock_closed_by_user(self, panel_key: str):
        """Appelé lorsqu'un module est fermé directement via sa petite croix (✕)."""
        dmap = self._get_dock_map()
        if panel_key in dmap:
            dock, attr_name = dmap[panel_key]
            self._collapsed_right_docks.discard(panel_key)
            dock.set_inline_collapsed(False)
            setattr(self.model.settings, attr_name, False)
            self._sync_module_buttons()
            self._persist_drawer_states_to_settings(save_now=True)
            self._notify_dashboard_layout_changed()

    def toggle_module_visibility(self, panel_key: str):
        """Affiche, masque ou ré-ancre en 1 clic n'importe quel module (Preview, Layers, Inspecteur, Console)."""
        dmap = self._get_dock_map()
        if panel_key not in dmap:
            return
        dock, attr_name = dmap[panel_key]
        # Si le module est replié en tiroir latéral, le déployer immédiatement
        if panel_key in getattr(self, "_collapsed_right_docks", set()):
            self.set_dock_collapsed(panel_key, False, persist=True)
            return
        # Si le module est détaché (flottant) et visible, un clic sur son bouton dans la barre du bas le ré-ancre immédiatement !
        if dock.isVisible() and dock.isFloating():
            self.redock_single_module(dock)
            return
        new_vis = not dock.isVisible()
        dock.set_inline_collapsed(False)
        dock.setVisible(new_vis)
        if new_vis:
            dock.raise_()
        setattr(self.model.settings, attr_name, new_vis)
        self._sync_module_buttons()
        self._persist_drawer_states_to_settings(save_now=True)
        self._notify_dashboard_layout_changed()

    def _sync_module_buttons(self):
        dmap = self._get_dock_map()
        for k, (dock, _) in dmap.items():
            is_vis = not dock.isHidden()
            btn = self._module_toggle_btns.get(k)
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(is_vis)
                btn.blockSignals(False)
            act = getattr(self, "_menu_module_actions", {}).get(k)
            if act is not None:
                act.blockSignals(True)
                act.setChecked(is_vis)
                act.blockSignals(False)
        self._sync_right_collapse_handle()

    def ensure_secondary_workspace_window(self) -> SecondaryWorkspaceWindow:
        """Crée (si nécessaire) la véritable fenêtre secondaire ancrable de l'Écran 2."""
        if self.secondary_workspace_window is None:
            self.secondary_workspace_window = SecondaryWorkspaceWindow(self)
        return self.secondary_workspace_window

    def open_secondary_workspace_window(self):
        """Ouvre (ou remet au premier plan) l'espace secondaire ancrable maximisé sur l'Écran 2."""
        sec = self.ensure_secondary_workspace_window()
        sec.show_maximized_on_target_screen()
        self.model.settings.dual_screen_workspace = True
        self.save_workspace_dock_layout()
        self.model.log("🖥 Espace secondaire ancrable ouvert sur l'Écran 2.")

    def is_panel_on_secondary(self, panel_key: str) -> bool:
        if panel_key == "media_bin":
            return bool(getattr(self, "_media_bin_on_secondary", False))
        return self._dock_host_map.get(panel_key, "main") == "secondary"

    def is_secondary_workspace_open(self) -> bool:
        sec = getattr(self, "secondary_workspace_window", None)
        return bool(sec is not None and sec.isVisible())

    def is_preview_on_secondary(self, output_index: int) -> bool:
        return max(0, int(output_index)) in self._preview_output_docks

    @staticmethod
    def _compute_secondary_drop_area(sec: QMainWindow, global_pos) -> Qt.DockWidgetArea:
        rel_x = global_pos.x() - sec.frameGeometry().x()
        rel_y = global_pos.y() - sec.frameGeometry().y()
        w = max(1, sec.width())
        h = max(1, sec.height())
        if rel_y > h * 0.72:
            return Qt.DockWidgetArea.BottomDockWidgetArea
        if rel_y < h * 0.22:
            return Qt.DockWidgetArea.TopDockWidgetArea
        if rel_x < w * 0.45:
            return Qt.DockWidgetArea.LeftDockWidgetArea
        return Qt.DockWidgetArea.RightDockWidgetArea

    @staticmethod
    def _find_docked_widget_at_global_pos(
        host_win: QMainWindow,
        global_pos,
        exclude_dock: Optional[QDockWidget] = None,
    ) -> Optional[QDockWidget]:
        """Retourne le QDockWidget ancré (non flottant, visible) situé sous `global_pos` dans `host_win`."""
        if host_win is None or global_pos is None:
            return None
        for d in host_win.findChildren(QDockWidget):
            if d is exclude_dock or d.parent() is not host_win or d.isHidden() or d.isFloating():
                continue
            try:
                rect = QRect(d.mapToGlobal(QPoint(0, 0)), d.size())
                if rect.contains(global_pos):
                    return d
            except Exception:
                continue
        return None

    def _apply_nested_dock_drop(
        self,
        host_win: QMainWindow,
        dock: QDockWidget,
        global_pos,
        fallback_area: Optional[Qt.DockWidgetArea] = None,
    ):
        """Ancre `dock` dans `host_win` en respectant l'imbrication verticale / horizontale (AllowNestedDocks) :
        - Si déposé sur la moitié inférieure d'un dock cible (ex. Live Layers) -> splitDockWidget Vertical
          (dock cible en haut, `dock` juste en dessous dans la même colonne).
        - Si déposé sur le quart supérieur -> splitDockWidget Vertical au-dessus.
        - Si déposé sur les bords gauche/droit -> splitDockWidget Horizontal.
        - Si déposé au centre -> empilement en onglets (tabifyDockWidget)."""
        dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        dock.setFloating(False)
        target_dock = self._find_docked_widget_at_global_pos(host_win, global_pos, exclude_dock=dock)
        if target_dock is not None:
            local_pt = target_dock.mapFromGlobal(global_pos)
            tw = max(1, target_dock.width())
            th = max(1, target_dock.height())
            rx = local_pt.x() / float(tw)
            ry = local_pt.y() / float(th)
            target_area = host_win.dockWidgetArea(target_dock)
            if target_area == Qt.DockWidgetArea.NoDockWidgetArea:
                target_area = Qt.DockWidgetArea.RightDockWidgetArea

            # Assurer que `dock` appartient bien à `host_win` avant split/tabify
            if dock.parent() is not host_win or host_win.dockWidgetArea(dock) == Qt.DockWidgetArea.NoDockWidgetArea:
                host_win.addDockWidget(target_area, dock)

            if ry >= 0.50 and (0.14 <= rx <= 0.86 or ry >= 0.68):
                # Moitié inférieure du dock cible (ex. Preview Sortie 1 sous Live Layers dans la colonne de droite)
                host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Vertical)
                half_h = max(180, th // 2)
                host_win.resizeDocks([target_dock, dock], [half_h, half_h], Qt.Orientation.Vertical)
            elif ry <= 0.24 and 0.14 <= rx <= 0.86:
                # Quart supérieur du dock cible (placer dock dans la même cellule puis target_dock dessous)
                host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Vertical)
                host_win.splitDockWidget(dock, target_dock, Qt.Orientation.Vertical)
                half_h = max(180, th // 2)
                host_win.resizeDocks([dock, target_dock], [half_h, half_h], Qt.Orientation.Vertical)
            elif rx >= 0.78:
                # Bord droit du dock cible -> division horizontale à droite
                host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Horizontal)
                half_w = max(240, tw // 2)
                host_win.resizeDocks([target_dock, dock], [half_w, half_w], Qt.Orientation.Horizontal)
            elif rx <= 0.22:
                # Bord gauche du dock cible -> division horizontale à gauche dans la même cellule
                host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Horizontal)
                host_win.splitDockWidget(dock, target_dock, Qt.Orientation.Horizontal)
                half_w = max(240, tw // 2)
                host_win.resizeDocks([dock, target_dock], [half_w, half_w], Qt.Orientation.Horizontal)
            else:
                # Centre du dock cible -> empilement en onglets
                host_win.tabifyDockWidget(target_dock, dock)
                dock.raise_()
        else:
            area = fallback_area or self._compute_secondary_drop_area(host_win, global_pos)
            host_win.addDockWidget(area, dock)
        dock.setVisible(True)
        dock.raise_()

    def _split_or_tabify_dock_relative(
        self,
        host_win: QMainWindow,
        dock: QDockWidget,
        target_dock: QDockWidget,
        relation: str,
    ):
        """Place `dock` relativement à `target_dock` dans `host_win` :
        relation in ('below', 'above', 'right', 'left', 'tab')."""
        if host_win is None or dock is None or target_dock is None or dock is target_dock:
            return
        dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        dock.setFloating(False)
        target_area = host_win.dockWidgetArea(target_dock)
        if target_area == Qt.DockWidgetArea.NoDockWidgetArea:
            target_area = Qt.DockWidgetArea.RightDockWidgetArea
        if dock.parent() is not host_win or host_win.dockWidgetArea(dock) == Qt.DockWidgetArea.NoDockWidgetArea:
            host_win.addDockWidget(target_area, dock)

        tw = max(260, target_dock.width())
        th = max(260, target_dock.height())
        if relation == "below":
            host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Vertical)
            host_win.resizeDocks([target_dock, dock], [th // 2, th // 2], Qt.Orientation.Vertical)
        elif relation == "above":
            host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Vertical)
            host_win.splitDockWidget(dock, target_dock, Qt.Orientation.Vertical)
            host_win.resizeDocks([dock, target_dock], [th // 2, th // 2], Qt.Orientation.Vertical)
        elif relation == "right":
            host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Horizontal)
            host_win.resizeDocks([target_dock, dock], [tw // 2, tw // 2], Qt.Orientation.Horizontal)
        elif relation == "left":
            host_win.splitDockWidget(target_dock, dock, Qt.Orientation.Horizontal)
            host_win.splitDockWidget(dock, target_dock, Qt.Orientation.Horizontal)
            host_win.resizeDocks([dock, target_dock], [tw // 2, tw // 2], Qt.Orientation.Horizontal)
        elif relation == "tab":
            host_win.tabifyDockWidget(target_dock, dock)
        dock.setVisible(True)
        dock.raise_()
        if isinstance(host_win, SecondaryWorkspaceWindow):
            host_win.update_placeholder_state()
        if isinstance(dock, StageDockPanel) and dock.panel_key.startswith("ext_preview_"):
            try:
                oidx = int(dock.panel_key.split("_")[-1])
                QTimer.singleShot(35, lambda i=oidx: self._ensure_preview_dock_gl_healthy(i))
            except ValueError:
                pass
        self.save_workspace_dock_layout()

    def _on_dock_titlebar_context_menu(self, dock: StageDockPanel, global_pos):
        """Menu contextuel clic droit sur la barre de titre d'un dock : division verticale / horizontale ou onglet."""
        if dock is None:
            return
        host_win = dock.parent() if isinstance(dock.parent(), QMainWindow) else self
        peers = [
            d for d in host_win.findChildren(QDockWidget)
            if d is not dock and d.parent() is host_win and not d.isHidden() and not d.isFloating()
        ]
        menu = QMenu(dock)
        if peers:
            m_below = menu.addMenu("⬇ Placer en dessous de...")
            m_above = menu.addMenu("⬆ Placer au-dessus de...")
            m_right = menu.addMenu("➡ Placer à droite de...")
            m_tab = menu.addMenu("📑 Empiler en onglet avec...")
            for peer in peers:
                lbl = peer.windowTitle() or peer.objectName()
                a_b = m_below.addAction(lbl)
                a_b.triggered.connect(
                    lambda _c=False, hw=host_win, dk=dock, p=peer: self._split_or_tabify_dock_relative(hw, dk, p, "below")
                )
                a_a = m_above.addAction(lbl)
                a_a.triggered.connect(
                    lambda _c=False, hw=host_win, dk=dock, p=peer: self._split_or_tabify_dock_relative(hw, dk, p, "above")
                )
                a_r = m_right.addAction(lbl)
                a_r.triggered.connect(
                    lambda _c=False, hw=host_win, dk=dock, p=peer: self._split_or_tabify_dock_relative(hw, dk, p, "right")
                )
                a_t = m_tab.addAction(lbl)
                a_t.triggered.connect(
                    lambda _c=False, hw=host_win, dk=dock, p=peer: self._split_or_tabify_dock_relative(hw, dk, p, "tab")
                )
            menu.addSeparator()

        if dock.panel_key.startswith("ext_preview_"):
            try:
                oidx = int(dock.panel_key.split("_")[-1])
            except ValueError:
                oidx = 0
            act_s1 = menu.addAction("🖥1 Ramener sur l'Écran 1")
            act_s1.triggered.connect(lambda _c=False, i=oidx: self.move_preview_to_screen1(i))
        else:
            on_sec = self.is_panel_on_secondary(dock.panel_key)
            act_mv = menu.addAction(
                "🖥1 Réintégrer sur l'Écran 1" if on_sec else "🖥2 Envoyer sur l'Écran 2"
            )
            act_mv.triggered.connect(
                lambda _c=False, k=dock.panel_key, to_s=("main" if on_sec else "secondary"): self.move_panel_to_host(k, to_s)
            )
        menu.exec(global_pos)

    def _schedule_save_workspace_layout(self, *_args):
        """Planifie une sauvegarde différée (320 ms) de la disposition des docks & splits dans settings.json."""
        if getattr(self, "_is_closing", False) or getattr(self, "_restoring_layout", False):
            return
        timer = getattr(self, "_layout_save_timer", None)
        if timer is not None:
            timer.start()

    def _on_debounced_layout_save(self):
        if getattr(self, "_is_closing", False) or getattr(self, "_restoring_layout", False):
            return
        self.save_workspace_dock_layout()

    def _on_preview_open_requested(self, output_index: int, target: str):
        oidx = max(0, int(output_index))
        if target == "secondary":
            self.open_preview_on_secondary(oidx)
        else:
            if oidx in self._preview_output_docks:
                self.move_preview_to_screen1(oidx)
            else:
                self.preview_panel.open_floating_preview(oidx, force_screen1=True)

    def _on_preview_dock_to_secondary_requested(self, output_index: int, global_pos):
        oidx = max(0, int(output_index))
        if global_pos is None:
            # Clic explicite sur « 🖥2 Ancrer sur Écran 2 » dans ExternalPreviewWindow
            self.open_preview_on_secondary(oidx)
            return
        # Fin de glisser d'une ExternalPreviewWindow : ancrer (y compris split sous Live Layers) si déposée dans Écran 2 ouvert
        sec = getattr(self, "secondary_workspace_window", None)
        if sec is not None and sec.isVisible() and sec.frameGeometry().contains(global_pos):
            self.open_preview_on_secondary(oidx, drop_global_pos=global_pos)

    def _on_preview_close_docked_requested(self, output_index: int):
        if int(output_index) < 0:
            for oidx in list(self._preview_output_docks.keys()):
                self.close_preview_dock(oidx, save_layout=False)
            self.save_workspace_dock_layout()
        else:
            self.close_preview_dock(int(output_index))

    def _ensure_preview_dock_gl_healthy(self, output_index: int):
        host = self._preview_output_hosts.get(max(0, int(output_index)))
        if host is not None:
            host.ensure_gl_healthy()

    def _redock_preview_on_secondary(self, output_index: int):
        oidx = max(0, int(output_index))
        dock = self._preview_output_docks.get(oidx)
        sec = getattr(self, "secondary_workspace_window", None)
        if dock is None or sec is None:
            return
        dock.setFloating(False)
        dock.setVisible(True)
        dock.raise_()
        sec.update_placeholder_state()
        QTimer.singleShot(35, lambda i=oidx: self._ensure_preview_dock_gl_healthy(i))
        self.save_workspace_dock_layout()

    def _on_preview_dock_floating_drag_finished(self, output_index: int, global_pos):
        oidx = max(0, int(output_index))
        dock = self._preview_output_docks.get(oidx)
        if dock is None or not dock.isFloating():
            return
        sec = getattr(self, "secondary_workspace_window", None)
        if self.isVisible() and self.frameGeometry().contains(global_pos):
            self.move_preview_to_screen1(oidx)
        elif sec is not None and sec.isVisible() and sec.frameGeometry().contains(global_pos):
            self._apply_nested_dock_drop(sec, dock, global_pos)
            sec.update_placeholder_state()
            QTimer.singleShot(35, lambda i=oidx: self._ensure_preview_dock_gl_healthy(i))
            self.save_workspace_dock_layout()

    def open_preview_on_secondary(
        self,
        output_index: int = 0,
        area: Optional[Qt.DockWidgetArea] = None,
        save_layout: bool = True,
        drop_global_pos=None,
    ):
        """Ouvre ou déplace la vue de Preview `output_index` et l'ancre comme panneau dockable dans l'Écran 2."""
        oidx = max(0, int(output_index))
        sec = self.ensure_secondary_workspace_window()
        if not sec.isVisible():
            sec.show_maximized_on_target_screen()

        # Si une fenêtre flottante existe sur Écran 1, libérer proprement son contexte OpenGL avant d'ancrer sur Écran 2
        self.preview_panel.close_floating_preview_for_transfer(oidx)

        existing_dock = self._preview_output_docks.get(oidx)
        if existing_dock is not None:
            existing_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
            if drop_global_pos is not None:
                self._apply_nested_dock_drop(sec, existing_dock, drop_global_pos, fallback_area=area)
            elif area is not None:
                existing_dock.setFloating(False)
                sec.addDockWidget(area, existing_dock)
            elif existing_dock.isFloating():
                existing_dock.setFloating(False)
            existing_dock.setVisible(True)
            existing_dock.raise_()
            sec.update_placeholder_state()
            QTimer.singleShot(30, lambda i=oidx: self._ensure_preview_dock_gl_healthy(i))
            if save_layout:
                self.save_workspace_dock_layout()
            return

        screens = QApplication.screens()
        scr_idx = self.model.settings.get_screen_for_output(oidx, len(screens) if screens else None)
        title = f"📺 Preview Sortie {oidx + 1} (Écran {scr_idx + 1})"

        host = PreviewViewportHost(
            model=self.model,
            engine=self.engine,
            parent=sec,
            test_grid=bool(getattr(self.preview_panel, "_grid_test_active", False)),
            output_index=oidx,
        )
        dock = StageDockPanel(f"ext_preview_{oidx}", title, host, sec)
        dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        dock.setMinimumSize(240, 160)
        dock.set_host_target("secondary")
        dock.sig_closed_by_user.connect(lambda _k, idx=oidx: self.close_preview_dock(idx))
        dock.sig_send_to_screen2.connect(lambda _d, idx=oidx: self.move_preview_to_screen1(idx))
        dock.sig_redock_requested.connect(lambda _d, idx=oidx: self._redock_preview_on_secondary(idx))
        dock.sig_collapse_requested.connect(self._on_dock_collapse_requested)
        dock.sig_floating_drag_finished.connect(
            lambda _d, gpos, idx=oidx: self._on_preview_dock_floating_drag_finished(idx, gpos)
        )
        dock.sig_titlebar_context_menu.connect(self._on_dock_titlebar_context_menu)
        dock.topLevelChanged.connect(
            lambda _flt, idx=oidx: (
                QTimer.singleShot(45, lambda i=idx: self._ensure_preview_dock_gl_healthy(i)),
                self._schedule_save_workspace_layout(),
            )
        )
        dock.dockLocationChanged.connect(
            lambda _a, idx=oidx: (
                QTimer.singleShot(25, lambda i=idx: self._ensure_preview_dock_gl_healthy(i)),
                self._schedule_save_workspace_layout(),
            )
        )
        dock.visibilityChanged.connect(
            lambda vis, idx=oidx: QTimer.singleShot(25, lambda i=idx: self._ensure_preview_dock_gl_healthy(i)) if vis else None
        )

        # Positionnement intelligent :
        # 1) Si déposé à une position globale précise -> imbrication directe (ex. sous Live Layers)
        # 2) Sinon côte à côte avec les autres Previews déjà ancrées, ou sous Live Layers si Live Layers est dans la colonne droite
        prev_dock = None
        for k_prev in sorted(self._preview_output_docks.keys()):
            cand = self._preview_output_docks.get(k_prev)
            if cand is not None and not cand.isHidden() and not cand.isFloating():
                prev_dock = cand

        self._preview_output_docks[oidx] = dock
        self._preview_output_hosts[oidx] = host

        if drop_global_pos is not None:
            self._apply_nested_dock_drop(sec, dock, drop_global_pos, fallback_area=area)
        else:
            target_area = area or Qt.DockWidgetArea.TopDockWidgetArea
            sec.addDockWidget(target_area, dock)
            if area is None and prev_dock is not None:
                try:
                    sec.splitDockWidget(prev_dock, dock, Qt.Orientation.Horizontal)
                except Exception:
                    pass
        dock.setVisible(True)
        dock.raise_()
        _repolish_widget_tree(dock)
        self.preview_panel.register_docked_preview_host(oidx, host)
        sec.update_placeholder_state()
        self.model.settings.dual_screen_workspace = True
        QTimer.singleShot(35, lambda i=oidx: self._ensure_preview_dock_gl_healthy(i))
        if save_layout:
            self.save_workspace_dock_layout()
        self.model.log(f"📺 {title} ancrée dans l'Espace de travail Écran 2.")

    def open_all_previews_on_secondary(self):
        """Ouvre et ancre toutes les vues de Preview configurées (Sortie 1, 2, 3...) dans l'Écran 2."""
        n_out = self.model.settings.get_output_count()
        for oidx in range(n_out):
            self.open_preview_on_secondary(oidx, save_layout=False)
        self.save_workspace_dock_layout()

    def move_preview_to_screen1(self, output_index: int = 0, save_layout: bool = True):
        """Transfère proprement une Preview ancrée sur Écran 2 vers une fenêtre flottante sur Écran 1
        en reconstruisant un contexte OpenGL neuf (zéro fuite mémoire, zéro écran noir/blanc figé)."""
        oidx = max(0, int(output_index))
        self.close_preview_dock(oidx, update_button=False, save_layout=False)
        self.preview_panel.open_floating_preview(oidx, force_screen1=True)
        if save_layout:
            self.save_workspace_dock_layout()
        self.model.log(f"📺 Preview Sortie {oidx + 1} ramenée sur l'Écran 1.")

    def move_all_previews_to_screen1(self):
        for oidx in sorted(self._preview_output_docks.keys()):
            self.move_preview_to_screen1(oidx, save_layout=False)
        self.save_workspace_dock_layout()

    def close_preview_dock(self, output_index: int, update_button: bool = True, save_layout: bool = True):
        """Ferme et libère proprement une vue Preview ancrée sur Écran 2 (nettoyage OpenGL complet)."""
        oidx = max(0, int(output_index))
        dock = self._preview_output_docks.pop(oidx, None)
        host = self._preview_output_hosts.pop(oidx, None)
        if host is not None:
            try:
                host.cleanup()
            except Exception:
                pass
        sec = getattr(self, "secondary_workspace_window", None)
        if dock is not None:
            if sec is not None:
                try:
                    sec.removeDockWidget(dock)
                except Exception:
                    pass
            try:
                dock.hide()
                dock.deleteLater()
            except Exception:
                pass
        if update_button or oidx not in getattr(self.preview_panel, "_ext_preview_windows", {}):
            self.preview_panel.register_docked_preview_host(oidx, None)
        if sec is not None:
            sec.update_placeholder_state()
        if save_layout:
            self.save_workspace_dock_layout()

    def _on_secondary_workspace_closed(self):
        """Lorsque l'utilisateur ferme la fenêtre Écran 2, rapatrie proprement tous ses panneaux
        et ses vues de Preview actives sur l'Écran 1 sans perte de contexte OpenGL."""
        for oidx in sorted(self._preview_output_docks.keys()):
            self.move_preview_to_screen1(oidx, save_layout=False)
        for key in ("preview", "inspector", "layers", "console", "media_bin"):
            if self.is_panel_on_secondary(key):
                self.move_panel_to_host(key, "main", save_layout=False)
        self.model.settings.dual_screen_workspace = False
        self.save_workspace_dock_layout()
        self.ensure_comfortable_startup_docks()
        self.model.log("🖥 Fenêtre Écran 2 fermée : panneaux et previews réintégrés sur l'Écran 1.")

    def _toggle_dock_screen_host(self, dock: StageDockPanel):
        """Bascule un panneau dockable entre la fenêtre principale (Écran 1) et l'espace dockable (Écran 2)."""
        if dock is None:
            return
        cur_host = self._dock_host_map.get(dock.panel_key, "main")
        target = "main" if cur_host == "secondary" else "secondary"
        self.move_panel_to_host(dock.panel_key, target)

    def _on_dock_floating_drag_finished(self, dock: StageDockPanel, global_pos):
        """Si l'utilisateur dépose un panneau flottant dans Écran 2 ou Écran 1 (y compris sur un dock cible
        pour division verticale/horizontale), l'ancre automatiquement avec AllowNestedDocks."""
        if dock is None or not dock.isFloating():
            return
        sec = getattr(self, "secondary_workspace_window", None)
        cur_host = self._dock_host_map.get(dock.panel_key, "main")
        if sec is not None and sec.isVisible() and sec.frameGeometry().contains(global_pos):
            if cur_host == "main":
                self.move_panel_to_host(dock.panel_key, "secondary", drop_global_pos=global_pos)
            else:
                self._apply_nested_dock_drop(sec, dock, global_pos)
                sec.update_placeholder_state()
                self.save_workspace_dock_layout()
        elif self.isVisible() and self.frameGeometry().contains(global_pos):
            if cur_host == "secondary":
                self.move_panel_to_host(dock.panel_key, "main", drop_global_pos=global_pos)
            else:
                target = self._find_docked_widget_at_global_pos(self, global_pos, exclude_dock=dock)
                if target is not None:
                    self._apply_nested_dock_drop(self, dock, global_pos)
                    self.save_workspace_dock_layout()

    def move_panel_to_host(
        self,
        panel_key: str,
        target_host: str,
        area: Optional[Qt.DockWidgetArea] = None,
        save_layout: bool = True,
        drop_global_pos=None,
    ):
        """Transfère et ancre proprement n'importe quel panneau (Inspecteur, Live Layers, Sortie Vidéo,
        Console Log ou Média Bin) dans la fenêtre Écran 1 ('main') ou l'espace dockable Écran 2 ('secondary')."""
        target = "secondary" if target_host == "secondary" else "main"

        # Cas spécial : Média Bin (sur Écran 1 il est dans body_row avec sa languette ◂/▸ ; sur Écran 2 dans un StageDockPanel)
        if panel_key == "media_bin":
            if target == "secondary":
                sec = self.ensure_secondary_workspace_window()
                if not sec.isVisible():
                    sec.show_maximized_on_target_screen()
                if not self._media_bin_on_secondary:
                    self._body_row.removeWidget(self.media_bin_widget)
                    self.btn_bin_collapse_handle.hide()
                    self.media_bin_widget.setMinimumWidth(215)
                    self.media_bin_widget.setMaximumWidth(16777215)
                    if hasattr(self.media_bin_widget, "btn_bin_screen2"):
                        self.media_bin_widget.btn_bin_screen2.hide()
                    if hasattr(self.media_bin_widget, "btn_bin_collapse"):
                        self.media_bin_widget.btn_bin_collapse.hide()
                    if self.dock_media_bin is None:
                        self.dock_media_bin = StageDockPanel("media_bin", "🗂 Média Bin (Chutier)", self.media_bin_widget, sec)
                        self.dock_media_bin.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
                        self.dock_media_bin.sig_closed_by_user.connect(lambda _k: self.move_panel_to_host("media_bin", "main"))
                        self.dock_media_bin.sig_redock_requested.connect(self.redock_single_module)
                        self.dock_media_bin.sig_send_to_screen2.connect(self._toggle_dock_screen_host)
                        self.dock_media_bin.sig_collapse_requested.connect(self._on_dock_collapse_requested)
                        self.dock_media_bin.sig_floating_drag_finished.connect(self._on_dock_floating_drag_finished)
                        self.dock_media_bin.sig_titlebar_context_menu.connect(self._on_dock_titlebar_context_menu)
                        self.dock_media_bin.topLevelChanged.connect(self._schedule_save_workspace_layout)
                        self.dock_media_bin.dockLocationChanged.connect(self._schedule_save_workspace_layout)
                    else:
                        self.dock_media_bin.widget().layout().insertWidget(0, self.media_bin_widget, 1)
                    self.media_bin_widget.show()
                    self._media_bin_on_secondary = True
                self.dock_media_bin.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
                self.dock_media_bin.set_host_target("secondary")
                self._dock_host_map["media_bin"] = "secondary"
                if drop_global_pos is not None:
                    self._apply_nested_dock_drop(sec, self.dock_media_bin, drop_global_pos, fallback_area=area)
                else:
                    self.dock_media_bin.setFloating(False)
                    sec.addDockWidget(area or Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_media_bin)
                self.dock_media_bin.show()
                self.dock_media_bin.raise_()
                _repolish_widget_tree(self.dock_media_bin)
                sec.update_placeholder_state()
                self.model.settings.dual_screen_workspace = True
            else:
                if self._media_bin_on_secondary and self.dock_media_bin is not None:
                    sec = self.secondary_workspace_window
                    if sec is not None:
                        try:
                            sec.removeDockWidget(self.dock_media_bin)
                        except Exception:
                            pass
                    self.dock_media_bin.set_inline_collapsed(False)
                    self.dock_media_bin.hide()
                    self.media_bin_widget.setParent(self._central_widget)
                    _bin_w = max(180, min(420, int(self._saved_dock_widths.get("media_bin", 235) or 235)))
                    self.media_bin_widget.setFixedWidth(_bin_w)
                    if hasattr(self.media_bin_widget, "btn_bin_screen2"):
                        self.media_bin_widget.btn_bin_screen2.show()
                    if hasattr(self.media_bin_widget, "btn_bin_collapse"):
                        self.media_bin_widget.btn_bin_collapse.show()
                    self._body_row.insertWidget(0, self.media_bin_widget)
                    self._media_bin_on_secondary = False
                    self.btn_bin_collapse_handle.show()
                    self.set_media_bin_visible(True, persist=False)
                    if sec is not None:
                        sec.update_placeholder_state()
                self._dock_host_map["media_bin"] = "main"
            if save_layout:
                self.save_workspace_dock_layout()
            self._sync_module_buttons()
            return

        dmap = self._get_dock_map()
        if panel_key not in dmap:
            return
        dock, attr_name = dmap[panel_key]
        self._collapsed_right_docks.discard(panel_key)
        dock.set_inline_collapsed(False)

        if target == "secondary":
            sec = self.ensure_secondary_workspace_window()
            if not sec.isVisible():
                sec.show_maximized_on_target_screen()
            try:
                self.removeDockWidget(dock)
            except Exception:
                pass
            dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
            dock.set_host_target("secondary")
            self._dock_host_map[panel_key] = "secondary"
            default_area = area or (
                Qt.DockWidgetArea.BottomDockWidgetArea
                if panel_key == "console"
                else (Qt.DockWidgetArea.LeftDockWidgetArea if panel_key == "preview" else Qt.DockWidgetArea.RightDockWidgetArea)
            )
            if drop_global_pos is not None:
                self._apply_nested_dock_drop(sec, dock, drop_global_pos, fallback_area=default_area)
            else:
                dock.setFloating(False)
                sec.addDockWidget(default_area, dock)
            dock.setVisible(True)
            dock.raise_()
            _repolish_widget_tree(dock)
            sec.update_placeholder_state()
            setattr(self.model.settings, attr_name, True)
            self.model.settings.dual_screen_workspace = True
        else:
            sec = getattr(self, "secondary_workspace_window", None)
            if sec is not None and dock.parent() is sec:
                try:
                    sec.removeDockWidget(dock)
                except Exception:
                    pass
            dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
            dock.set_host_target("main")
            self._dock_host_map[panel_key] = "main"
            dock.setFloating(False)
            dock.setVisible(True)
            if drop_global_pos is not None:
                fallback = area or (
                    Qt.DockWidgetArea.BottomDockWidgetArea
                    if dock is self.dock_console
                    else Qt.DockWidgetArea.RightDockWidgetArea
                )
                self._apply_nested_dock_drop(self, dock, drop_global_pos, fallback_area=fallback)
            elif dock is self.dock_console:
                self.addDockWidget(area or Qt.DockWidgetArea.BottomDockWidgetArea, dock)
                self.resizeDocks([dock], [160], Qt.Orientation.Vertical)
            else:
                self.addDockWidget(area or Qt.DockWidgetArea.RightDockWidgetArea, dock)
                if (
                    self._dock_host_map.get("preview", "main") == "main"
                    and self._dock_host_map.get("inspector", "main") == "main"
                    and not self.dock_preview.isFloating()
                    and not self.dock_inspector.isFloating()
                    and not self.dock_preview.isHidden()
                    and not self.dock_inspector.isHidden()
                ):
                    self.splitDockWidget(self.dock_preview, self.dock_inspector, Qt.Orientation.Vertical)
                if (
                    self._dock_host_map.get("inspector", "main") == "main"
                    and self._dock_host_map.get("layers", "main") == "main"
                    and not self.dock_inspector.isFloating()
                    and not self.dock_layers.isFloating()
                    and not self.dock_inspector.isHidden()
                    and not self.dock_layers.isHidden()
                ):
                    self.tabifyDockWidget(self.dock_inspector, self.dock_layers)
                    dock.raise_()
                self.ensure_comfortable_startup_docks()
            setattr(self.model.settings, attr_name, True)
            _repolish_widget_tree(dock)
            if sec is not None:
                sec.update_placeholder_state()

        if save_layout:
            self.save_workspace_dock_layout()
        self._sync_module_buttons()

    def save_workspace_dock_layout(self):
        """Enregistre la disposition des docks Écran 1 & Écran 2 (y compris les previews ancrées) dans settings.json."""
        cfg = self.model.settings
        docks_assign: Dict[str, str] = {}
        for k in ("preview", "inspector", "layers", "console", "media_bin"):
            docks_assign[k] = "secondary" if self.is_panel_on_secondary(k) else "main"
        for oidx in sorted(self._preview_output_docks.keys()):
            docks_assign[f"ext_preview_{oidx}"] = "secondary"
        cfg.secondary_workspace_docks = docks_assign
        sec = getattr(self, "secondary_workspace_window", None)
        cfg.dual_screen_workspace = bool(sec is not None and sec.isVisible())
        try:
            cfg.main_dock_state_b64 = bytes(self.saveState().toBase64()).decode("ascii")
        except Exception:
            pass
        if sec is not None and sec.isVisible():
            try:
                cfg.secondary_dock_state_b64 = bytes(sec.saveState().toBase64()).decode("ascii")
            except Exception:
                pass
        else:
            cfg.secondary_dock_state_b64 = ""
        # Mémoriser également l'état replié/déplié et les largeurs des panneaux latéraux
        self._persist_drawer_states_to_settings(save_now=False)
        try:
            self.model.save_settings()
        except Exception:
            pass

    def restore_workspace_dock_layout(self):
        """Restaure au démarrage la fenêtre secondaire ancrable sur Écran 2 et la disposition des docks depuis settings.json."""
        cfg = self.model.settings
        sec_map = cfg.secondary_workspace_docks if isinstance(cfg.secondary_workspace_docks, dict) else {}
        sec_panels = [k for k, host in sec_map.items() if host == "secondary"]
        want_sec = bool(cfg.dual_screen_workspace) or bool(sec_panels)
        self._saved_dock_widths = dict(getattr(cfg, "saved_dock_widths", {}) or {})

        self._restoring_layout = True
        try:
            if want_sec:
                sec = self.ensure_secondary_workspace_window()
                sec.show_maximized_on_target_screen()
                n_out = cfg.get_output_count()
                for k in sec_panels:
                    if k.startswith("ext_preview_"):
                        try:
                            oidx = int(k.split("_")[-1])
                        except ValueError:
                            continue
                        if 0 <= oidx < n_out:
                            self.open_preview_on_secondary(oidx, save_layout=False)
                    else:
                        self.move_panel_to_host(k, "secondary", save_layout=False)
                if cfg.secondary_dock_state_b64:
                    try:
                        raw = QByteArray.fromBase64(cfg.secondary_dock_state_b64.encode("ascii"))
                        if not raw.isEmpty():
                            sec.restoreState(raw)
                    except Exception:
                        pass
                sec.update_placeholder_state()
                for oidx in list(self._preview_output_hosts.keys()):
                    QTimer.singleShot(60, lambda i=oidx: self._ensure_preview_dock_gl_healthy(i))

            if cfg.main_dock_state_b64:
                try:
                    raw_m = QByteArray.fromBase64(cfg.main_dock_state_b64.encode("ascii"))
                    if not raw_m.isEmpty():
                        self.restoreState(raw_m)
                except Exception:
                    pass

            # Restaurer l'état replié/déplié des tiroirs latéraux (gauche BIN & colonne de droite)
            if not getattr(self, "_media_bin_on_secondary", False):
                self.set_media_bin_visible(not bool(getattr(cfg, "media_bin_collapsed", False)), persist=False)

            saved_collapsed = set(getattr(cfg, "collapsed_docks", []) or [])
            self._collapsed_right_docks = set()
            if bool(getattr(cfg, "right_panel_collapsed", False)) and not any(
                k in saved_collapsed for k in ("preview", "inspector", "layers")
            ):
                self.set_right_panel_visible(False, persist=False)
            else:
                dmap = self._get_dock_map()
                for k in ("preview", "inspector", "layers"):
                    if k in saved_collapsed and k in dmap:
                        dock, _ = dmap[k]
                        if self.is_panel_on_secondary(k) or dock.isFloating():
                            dock.set_inline_collapsed(True)
                        else:
                            self._collapsed_right_docks.add(k)
                            dock.hide()
                if "console" in saved_collapsed and not self.dock_console.isHidden():
                    self.dock_console.set_inline_collapsed(True)
                if "media_bin" in saved_collapsed and getattr(self, "dock_media_bin", None) is not None and self._media_bin_on_secondary:
                    self.dock_media_bin.set_inline_collapsed(True)
        finally:
            self._restoring_layout = False
        self._sync_module_buttons()
        self._notify_dashboard_layout_changed()

    def send_dock_to_second_screen(self, dock: QDockWidget):
        """Envoie et ancre un module directement dans l'espace dockable de l'Écran 2."""
        if isinstance(dock, StageDockPanel):
            self.move_panel_to_host(dock.panel_key, "secondary")
            return
        dock.setVisible(True)
        dock.setFloating(True)
        dock.show()
        dock.raise_()
        self._sync_module_buttons()

    def redock_single_module(self, dock: StageDockPanel):
        """Ré-intègre proprement un module détaché dans sa fenêtre hôte (Écran 1 ou Écran 2)."""
        if dock is None:
            return
        host = self._dock_host_map.get(dock.panel_key, "main")
        self.move_panel_to_host(dock.panel_key, host)

    def redock_all_modules(self):
        """Ré-ancre tous les modules (Écran 2 et flottants, y compris Média Bin, Cartouchier et Previews) sur l'Écran 1."""
        for oidx in sorted(self._preview_output_docks.keys()):
            self.move_preview_to_screen1(oidx, save_layout=False)
        for key in ("preview", "inspector", "layers", "console", "media_bin"):
            if self.is_panel_on_secondary(key):
                self.move_panel_to_host(key, "main", save_layout=False)
        for dock in (self.dock_preview, self.dock_inspector, self.dock_layers, self.dock_console):
            if dock.isFloating():
                self.move_panel_to_host(dock.panel_key, "main", save_layout=False)
        if getattr(self, "_cart_floating_window", None) is not None:
            self._redock_cart()
        sec = getattr(self, "secondary_workspace_window", None)
        if sec is not None and sec.isVisible():
            sec.hide()
        self.model.settings.dual_screen_workspace = False
        self.save_workspace_dock_layout()
        self.ensure_comfortable_startup_docks()

    @staticmethod
    def _screen_index_for_widget(widget: Optional[QWidget]) -> int:
        if widget is None:
            return 0
        screens = QApplication.screens()
        if not screens:
            return 0
        try:
            scr = widget.screen()
            if scr in screens:
                return screens.index(scr)
        except Exception:
            pass
        center = widget.geometry().center()
        for idx, scr in enumerate(screens):
            if scr.geometry().contains(center):
                return idx
        return 0

    @staticmethod
    def _apply_floating_window_geometry(widget: QWidget, geom, screen_index: Optional[int] = None):
        """Restaure précisément la géométrie d'une fenêtre flottante (y compris sur écran secondaire),
        avec repli sécurisé sur un écran connecté si le moniteur d'origine a été débranché."""
        if widget is None or not isinstance(geom, list) or len(geom) != 4:
            return
        x, y, w, h = int(geom[0]), int(geom[1]), max(220, int(geom[2])), max(140, int(geom[3]))
        target_rect = QRect(x, y, w, h)
        screens = QApplication.screens()
        matched_scr = None
        if screens:
            for scr in screens:
                if scr.availableGeometry().intersects(target_rect):
                    matched_scr = scr
                    break
            if matched_scr is None:
                if isinstance(screen_index, int) and 0 <= screen_index < len(screens):
                    matched_scr = screens[screen_index]
                else:
                    matched_scr = QApplication.primaryScreen() or screens[0]
                ag = matched_scr.availableGeometry()
                w = min(w, max(240, ag.width() - 40))
                h = min(h, max(160, ag.height() - 40))
                x = max(ag.x() + 10, min(x, ag.x() + ag.width() - w - 10))
                y = max(ag.y() + 10, min(y, ag.y() + ag.height() - h - 10))
            try:
                widget.winId()
                wh = widget.windowHandle()
                if wh is not None and matched_scr is not None:
                    wh.setScreen(matched_scr)
            except Exception:
                pass
        widget.setGeometry(x, y, w, h)

    def _refresh_workspace_menu_labels(self):
        mems = self.model.settings.custom_workspace_memories or {}
        for idx, key in ((1, "custom_1"), (2, "custom_2")):
            act = getattr(self, "_menu_custom_ws_actions", {}).get(key)
            if act is not None:
                has_data = isinstance(mems.get(key), dict) and bool(mems.get(key))
                tag = " (Enregistré)" if has_data else " (Vide)"
                act.setText(f"⭐ Rappeler Espace de travail {idx}{tag}")

    def _sync_right_top_dock_min_size(self):
        """Calcule et impose la hauteur/largeur minimale stricte du dock 'Sortie Vidéo | En cours & Cart'
        pour qu'aucun contrôle (mini-lecteur, boutons de fin de lecture, ni ligne Cue en cours) ne soit compressé ou rogné."""
        if not hasattr(self, "dock_preview") or self.dock_preview is None:
            return
        prev_min_h = max(
            82,
            int(self.preview_panel.minimumHeight()),
            int(self.preview_panel.sizeHint().height()),
        )
        tb = self.right_top_tabs.tabBar()
        tab_bar_h = max(28, int(tb.sizeHint().height()) + 4) if tb is not None else 28
        running_min_h = max(
            180,
            int(self.running_stage_panel.minimumHeight()),
            int(self.running_stage_panel.minimumSizeHint().height()),
        )
        tabs_min_h = tab_bar_h + running_min_h
        host_min_h = prev_min_h + 6 + tabs_min_h
        dock_min_h = 32 + host_min_h  # 30 px barre de titre StageDockPanel + 2 px marges/bordures

        self.right_top_tabs.setMinimumWidth(332)
        self.right_top_tabs.setMinimumHeight(tabs_min_h)
        self.right_top_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)

        if hasattr(self, "_right_top_host") and self._right_top_host is not None:
            self._right_top_host.setMinimumSize(336, host_min_h)
            self._right_top_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)

        self.dock_preview.setMinimumWidth(350)
        self.dock_preview.setMinimumHeight(dock_min_h)
        self.dock_preview.updateGeometry()

    def ensure_comfortable_startup_docks(self):
        """Applique les dimensions équilibrées de la colonne droite 3 zones (Sortie Vidéo + [En cours | Cart] en haut, Inspecteur 4 onglets en bas)."""
        self._sync_right_top_dock_min_size()
        right_docks = [
            d for d in (self.dock_preview, self.dock_inspector, self.dock_layers)
            if not d.isHidden() and not d.isFloating() and not self.is_panel_on_secondary(d.panel_key)
        ]
        if right_docks:
            self.resizeDocks(right_docks, [370] * len(right_docks), Qt.Orientation.Horizontal)
        if (
            not self.dock_preview.isHidden()
            and not self.dock_preview.isFloating()
            and not self.is_panel_on_secondary("preview")
            and not self.dock_inspector.isHidden()
            and not self.dock_inspector.isFloating()
            and not self.is_panel_on_secondary("inspector")
        ):
            top_h = max(340, self.dock_preview.minimumHeight())
            self.resizeDocks([self.dock_preview, self.dock_inspector], [top_h, 440], Qt.Orientation.Vertical)
        if not self.dock_console.isHidden() and not self.dock_console.isFloating() and not self.is_panel_on_secondary("console"):
            self.resizeDocks([self.dock_console], [150], Qt.Orientation.Vertical)
        self._sync_module_buttons()

    def _on_quick_preset_selected(self, idx: int):
        preset_key = str(self.cb_quick_preset.currentData() or "repetition")
        self.apply_workspace_preset(preset_key)

    def apply_workspace_preset(self, preset_key: str):
        """Applique une Mémoire d'Interface adaptée à la phase de travail dans l'architecture 3 zones."""
        cfg = self.model.settings
        cfg.active_workspace_preset = preset_key

        is_show_preset = (preset_key == "restitution")
        self._workspace_mode = "show" if is_show_preset else "edit"
        if hasattr(self, "btn_mode_edit"):
            self.btn_mode_edit.blockSignals(True)
            self.btn_mode_edit.setChecked(not is_show_preset)
            self.btn_mode_edit.blockSignals(False)
        if hasattr(self, "btn_mode_show"):
            self.btn_mode_show.blockSignals(True)
            self.btn_mode_show.setChecked(is_show_preset)
            self.btn_mode_show.blockSignals(False)
        if hasattr(self, "cart_widget") and self.cart_widget is not None:
            self.cart_widget.set_show_mode(is_show_preset)
        if hasattr(self, "show_cue_note_banner") and self.show_cue_note_banner is not None:
            self.show_cue_note_banner.setVisible(is_show_preset)
            if is_show_preset:
                self.show_cue_note_banner.refresh(force=True)
        self._refresh_quick_toolbar_visibility()

        for i in range(self.cb_quick_preset.count()):
            if self.cb_quick_preset.itemData(i) == preset_key:
                self.cb_quick_preset.blockSignals(True)
                self.cb_quick_preset.setCurrentIndex(i)
                self.cb_quick_preset.blockSignals(False)
                break

        if preset_key in ("custom_1", "custom_2"):
            mem = cfg.custom_workspace_memories.get(preset_key)
            if isinstance(mem, dict) and mem:
                # 1. Restaurer le mode Édition / Show et la vue centrale (Cue List / Dashboard)
                saved_ws_mode = str(mem.get("workspace_mode", "") or "")
                if saved_ws_mode in ("edit", "show"):
                    self._workspace_mode = saved_ws_mode
                    is_show_custom = (saved_ws_mode == "show")
                    if hasattr(self, "btn_mode_edit"):
                        self.btn_mode_edit.blockSignals(True)
                        self.btn_mode_edit.setChecked(not is_show_custom)
                        self.btn_mode_edit.blockSignals(False)
                    if hasattr(self, "btn_mode_show"):
                        self.btn_mode_show.blockSignals(True)
                        self.btn_mode_show.setChecked(is_show_custom)
                        self.btn_mode_show.blockSignals(False)
                    if hasattr(self, "cart_widget") and self.cart_widget is not None:
                        self.cart_widget.set_show_mode(is_show_custom)
                    if hasattr(self, "show_cue_note_banner") and self.show_cue_note_banner is not None:
                        self.show_cue_note_banner.setVisible(is_show_custom)
                        if is_show_custom:
                            self.show_cue_note_banner.refresh(force=True)

                saved_view = str(mem.get("central_view_mode", "") or "")
                if saved_view in ("cuelist", "dashboard") and saved_view != getattr(self, "_current_view_mode", "cuelist"):
                    self.switch_central_view(saved_view)
                else:
                    self._refresh_quick_toolbar_visibility()

                # 2. Restaurer l'état des panneaux latéraux repliables (languettes ◂ / ▸)
                if "media_bin_visible" in mem:
                    self.set_media_bin_visible(bool(mem["media_bin_visible"]), persist=False)
                if "dashboard_tracks_visible" in mem and hasattr(self, "dashboard_widget"):
                    self.dashboard_widget.set_tracks_panel_visible(bool(mem["dashboard_tracks_visible"]))
                if isinstance(mem.get("saved_right_docks"), dict):
                    self._saved_right_docks = {
                        k: bool(v) for k, v in mem["saved_right_docks"].items()
                    }
                self._collapsed_right_docks = set(mem.get("collapsed_right_docks", []) or [])

                # 3. Restaurer chaque module détachable (ancré vs flottant + géométrie sur écran secondaire)
                dmap = self._get_dock_map()
                anchored_right = []
                any_floating_dock = False
                for k, (dock, attr_name) in dmap.items():
                    info = mem.get(k, {})
                    if not isinstance(info, dict):
                        continue
                    vis = bool(info.get("visible", True))
                    flt = bool(info.get("floating", False))
                    setattr(cfg, attr_name, vis)
                    if flt:
                        dock.setFloating(True)
                        dock.setVisible(vis)
                        if vis:
                            any_floating_dock = True
                            dock.show()
                            self._apply_floating_window_geometry(
                                dock,
                                info.get("geometry"),
                                info.get("screen_index"),
                            )
                            dock.raise_()
                    else:
                        dock.setFloating(False)
                        if dock is self.dock_console:
                            self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
                        else:
                            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
                            if vis:
                                anchored_right.append(dock)
                        dock.setVisible(vis)

                # Recomposer proprement les docks ancrés de la colonne de droite (split + onglets)
                if self.dock_preview in anchored_right and self.dock_inspector in anchored_right:
                    self.splitDockWidget(self.dock_preview, self.dock_inspector, Qt.Orientation.Vertical)
                if self.dock_inspector in anchored_right and self.dock_layers in anchored_right:
                    self.tabifyDockWidget(self.dock_inspector, self.dock_layers)
                    self.dock_inspector.raise_()
                elif self.dock_preview in anchored_right and self.dock_layers in anchored_right:
                    self.splitDockWidget(self.dock_preview, self.dock_layers, Qt.Orientation.Vertical)

                # 4. Restaurer l'état détaché / ancré et la position du Cartouchier flottant
                if "cart_detached" in mem:
                    want_cart_float = bool(mem.get("cart_detached", False))
                    if want_cart_float:
                        if self._cart_floating_window is None:
                            self._detach_cart_to_window(screen_index=mem.get("cart_screen_index"))
                        if self._cart_floating_window is not None:
                            self._apply_floating_window_geometry(
                                self._cart_floating_window,
                                mem.get("cart_geometry"),
                                mem.get("cart_screen_index"),
                            )
                            self._cart_floating_window.show()
                            self._cart_floating_window.raise_()
                    elif self._cart_floating_window is not None:
                        self._redock_cart()

                cfg.dual_screen_workspace = any_floating_dock or (self._cart_floating_window is not None)
                self._sync_module_buttons()
                self.model.log(f"📐 Espace de travail rappelé : {preset_key}")
                return
            else:
                self.model.log(f"ℹ Aucun espace de travail enregistré dans {preset_key} (utilisez '💾 Enregistrer').")
                preset_key = "creation"

        if preset_key in ("creation", "repetition", "restitution", "mapping", "dual_screen"):
            self._collapsed_right_docks.clear()
            for _d in (self.dock_preview, self.dock_inspector, self.dock_layers, self.dock_console):
                _d.set_inline_collapsed(False)

        if preset_key == "creation":
            # Phase 1 : Architecture 3 Zones Millumin (Conduite pleine hauteur + Colonne droite : Preview en haut, Inspecteur & Layers en dessous)
            self.set_media_bin_visible(True)
            if getattr(self, "_cart_floating_window", None) is not None:
                self._redock_cart()
            for dock in (self.dock_preview, self.dock_inspector, self.dock_layers):
                dock.setFloating(False)
                dock.setVisible(True)
            self.dock_console.hide()
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_preview)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_inspector)
            self.splitDockWidget(self.dock_preview, self.dock_inspector, Qt.Orientation.Vertical)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_layers)
            self.tabifyDockWidget(self.dock_inspector, self.dock_layers)
            self.dock_inspector.raise_()
            cfg.show_preview_panel = True
            cfg.show_layer_stack_panel = True
            cfg.show_inspector = True
            cfg.show_console_log = False
            cfg.dual_screen_workspace = False
            self.ensure_comfortable_startup_docks()
            self.model.log("📐 Mémoire d'interface : Architecture 3 Zones (Preview + Inspecteur à droite)")

        elif preset_key == "repetition":
            # Phase 2 (Sobre) : Conduite pleine hauteur + uniquement l'Inspecteur vertical à droite
            self.dock_preview.hide()
            self.dock_layers.hide()
            self.dock_console.hide()
            self.dock_inspector.setFloating(False)
            self.dock_inspector.setVisible(True)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_inspector)
            cfg.show_preview_panel = False
            cfg.show_layer_stack_panel = False
            cfg.show_inspector = True
            cfg.show_console_log = False
            cfg.dual_screen_workspace = False
            self.resizeDocks([self.dock_inspector], [370], Qt.Orientation.Horizontal)
            self._sync_module_buttons()
            self.model.log("📐 Mémoire d'interface : Mode Sobre / Répétitions (Conduite + Inspecteur à droite)")

        elif preset_key == "restitution":
            # Phase 3 : Restitution / Show Live (Conduite épurée + accès direct à [En cours | Cart] à droite)
            self.set_media_bin_visible(False)
            self.dock_preview.setFloating(False)
            self.dock_preview.setVisible(True)
            self.dock_layers.hide()
            self.dock_inspector.hide()
            self.dock_console.hide()
            cfg.show_preview_panel = True
            cfg.show_layer_stack_panel = False
            cfg.show_inspector = False
            cfg.show_console_log = False
            cfg.dual_screen_workspace = False
            self.resizeDocks([self.dock_preview], [370], Qt.Orientation.Horizontal)
            self._sync_module_buttons()
            self.model.log("📐 Mémoire d'interface : Phase Restitution / Spectacle Live (Conduite + En cours / Cart)")

        elif preset_key == "mapping":
            # Phase 4 : Calage Vidéo & Mapping 4 Coins
            self.dock_layers.hide()
            self.dock_console.hide()
            self.dock_preview.setFloating(False)
            self.dock_preview.setVisible(True)
            self.dock_inspector.setFloating(False)
            self.dock_inspector.setVisible(True)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_preview)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_inspector)
            self.splitDockWidget(self.dock_preview, self.dock_inspector, Qt.Orientation.Vertical)
            cfg.show_preview_panel = True
            cfg.show_layer_stack_panel = False
            cfg.show_inspector = True
            cfg.show_console_log = False
            self.inspector_tabs.setCurrentIndex(2)  # Onglet Vidéo (Surface, Blend, Opacité + accès Mapping / Masques)
            self.resizeDocks([self.dock_preview, self.dock_inspector], [380, 380], Qt.Orientation.Horizontal)
            self.model.log("📐 Mémoire d'interface : Phase Calage Vidéo & Mapping 4 Coins")

        elif preset_key == "dual_screen":
            # Mode Régie 2 Écrans : Cue List & Inspecteur sur Écran 1 | Véritable fenêtre dockable Écran 2 avec Sortie Vidéo/Cart, Live Layers & Console
            cfg.dual_screen_workspace = True
            self.move_panel_to_host("inspector", "main", save_layout=False)
            self.dock_inspector.setVisible(True)
            cfg.show_inspector = True

            sec = self.ensure_secondary_workspace_window()
            sec.show_maximized_on_target_screen()
            self.move_panel_to_host("preview", "secondary", area=Qt.DockWidgetArea.LeftDockWidgetArea, save_layout=False)
            self.move_panel_to_host("layers", "secondary", area=Qt.DockWidgetArea.RightDockWidgetArea, save_layout=False)
            self.move_panel_to_host("console", "secondary", area=Qt.DockWidgetArea.BottomDockWidgetArea, save_layout=False)
            sec.splitDockWidget(self.dock_preview, self.dock_layers, Qt.Orientation.Horizontal)
            sec.resizeDocks([self.dock_preview, self.dock_layers], [560, 440], Qt.Orientation.Horizontal)
            sec.resizeDocks([self.dock_console], [220], Qt.Orientation.Vertical)
            sec.update_placeholder_state()

            cfg.show_preview_panel = True
            cfg.show_layer_stack_panel = True
            cfg.show_console_log = True
            self.save_workspace_dock_layout()
            self.model.log("🖥🖥 Mode Régie 2 Écrans activé : espace ancrable ouvert maximisé sur l'Écran 2 (Sortie Vidéo/Cart, Live Layers, Console).")

        self._sync_module_buttons()

    def _prompt_save_custom_memory(self):
        choice, ok = QInputDialog.getItem(
            self,
            "💾 Mémoriser la Disposition d'Interface",
            "Dans quel emplacement souhaitez-vous sauvegarder la position, la taille\n"
            "et l'état (ancré / flottant sur 2ᵉ écran / masqué) de tous vos modules ?",
            ["⭐ Mémoire Personnalisée 1", "⭐ Mémoire Personnalisée 2"],
            0,
            False,
        )
        if ok and choice:
            slot = "custom_1" if "1" in choice else "custom_2"
            self.save_custom_workspace_memory(slot)

    def save_custom_workspace_memory(self, slot_key: str):
        """Enregistre l'état complet de l'espace de travail :
        - Tous les modules détachables (visibilité, ancré/flottant, géométrie exacte et écran secondaire)
        - Les panneaux latéraux repliables (languettes ◂ / ▸ : Média Bin, colonne droite, pistes Dashboard)
        - L'état détaché/ancré et la position du Cartouchier flottant
        - La vue centrale active (Cue List / Dashboard) et le mode (Édition / Show)."""
        dmap = self._get_dock_map()
        snap = {}
        for k, (dock, _) in dmap.items():
            g = dock.geometry()
            snap[k] = {
                "visible": not dock.isHidden(),
                "floating": dock.isFloating(),
                "geometry": [g.x(), g.y(), g.width(), g.height()],
                "screen_index": self._screen_index_for_widget(dock) if dock.isFloating() else 0,
            }

        snap["media_bin_visible"] = (
            not self.media_bin_widget.isHidden()
            if hasattr(self, "media_bin_widget") and self.media_bin_widget is not None
            else True
        )
        snap["right_panel_visible"] = self._is_right_panel_visible()
        snap["saved_right_docks"] = dict(
            getattr(self, "_saved_right_docks", {"preview": True, "inspector": True, "layers": True})
        )
        snap["collapsed_right_docks"] = sorted(getattr(self, "_collapsed_right_docks", set()))
        snap["dashboard_tracks_visible"] = (
            not self.dashboard_widget.frozen_tracks_table.isHidden()
            if hasattr(self, "dashboard_widget") and self.dashboard_widget is not None
            else True
        )
        snap["central_view_mode"] = getattr(self, "_current_view_mode", "cuelist")
        snap["workspace_mode"] = getattr(self, "_workspace_mode", "edit")

        cart_win = getattr(self, "_cart_floating_window", None)
        snap["cart_detached"] = cart_win is not None
        if cart_win is not None:
            cg = cart_win.geometry()
            snap["cart_geometry"] = [cg.x(), cg.y(), cg.width(), cg.height()]
            snap["cart_screen_index"] = self._screen_index_for_widget(cart_win)

        self.model.settings.custom_workspace_memories[slot_key] = snap
        self.model.settings.active_workspace_preset = slot_key
        self.model.save_settings()
        for i in range(self.cb_quick_preset.count()):
            if self.cb_quick_preset.itemData(i) == slot_key:
                self.cb_quick_preset.blockSignals(True)
                self.cb_quick_preset.setCurrentIndex(i)
                self.cb_quick_preset.blockSignals(False)
                break
        self._refresh_workspace_menu_labels()
        self.model.log(f"💾 Espace de travail enregistré dans '{slot_key}' (panneaux latéraux + fenêtres flottantes inclus).")

    def _set_video_output_count_from_menu(self, count: int):
        screens = QApplication.screens()
        self.model.settings.set_output_count(int(count), available_screens=max(1, len(screens)))
        self.model.save_settings()
        self.engine.sync_configured_outputs()
        self.model.log(f"🖥 Configuration multi-sorties : {self.model.settings.get_output_count()} sortie(s) vidéo active(s)")

    def _populate_video_count_menu(self):
        self.menu_video_count.clear()
        cur = self.model.settings.get_output_count()
        for n in range(1, 7):
            lbl = f"{n} sortie vidéo" if n == 1 else f"{n} sorties vidéo"
            act = QAction(lbl, self)
            act.setCheckable(True)
            act.setChecked(cur == n)
            act.triggered.connect(lambda _chk=False, cnt=n: self._set_video_output_count_from_menu(cnt))
            self.menu_video_count.addAction(act)

    def _populate_video_outputs_menu(self):
        self.menu_video_outputs.clear()
        count = self.model.settings.get_output_count()
        screens = QApplication.screens()
        for i in range(count):
            scr_idx = self.model.settings.get_screen_for_output(i, len(screens) if screens else None)
            win = self.engine.get_stage_output(i)
            is_vis = bool(win is not None and win.isVisible())
            act = QAction(f"Sortie {i + 1} (Écran {scr_idx + 1})", self)
            act.setCheckable(True)
            act.setChecked(is_vis)
            act.triggered.connect(lambda checked=False, idx=i: self.preview_panel._toggle_output_window(checked, output_index=idx))
            self.menu_video_outputs.addAction(act)
        if count > 1:
            self.menu_video_outputs.addSeparator()
            act_all_on = QAction("🖥 Ouvrir toutes les sorties vidéo", self)
            act_all_on.triggered.connect(lambda: [self.engine.present_stage_output(i) for i in range(count)])
            self.menu_video_outputs.addAction(act_all_on)
            act_all_off = QAction("Masquer toutes les sorties vidéo", self)
            act_all_off.triggered.connect(lambda: [self.engine.hide_stage_output(i) for i in range(count)])
            self.menu_video_outputs.addAction(act_all_off)

    def _populate_video_previews_menu(self):
        self.menu_video_previews.clear()
        count = self.model.settings.get_output_count()
        for i in range(count):
            is_open = i in self.preview_panel._ext_preview_windows
            act = QAction(f"Preview Sortie {i + 1}", self)
            act.setCheckable(True)
            act.setChecked(is_open)
            act.triggered.connect(lambda checked=False, idx=i: self.preview_panel.toggle_external_preview(checked, output_index=idx))
            self.menu_video_previews.addAction(act)
        if count > 1:
            self.menu_video_previews.addSeparator()
            act_close_all = QAction("Fermer toutes les fenêtres Preview", self)
            act_close_all.triggered.connect(lambda: self.preview_panel.close_external_preview(None))
            self.menu_video_previews.addAction(act_close_all)

    def _populate_video_routing_menu(self):
        self.menu_video_routing.clear()
        count = self.model.settings.get_output_count()
        for s_idx, surf in enumerate(self.model.surfaces):
            cur_oidx = int(getattr(surf, "output_index", 0))
            tag = "Toutes" if cur_oidx < 0 else f"Sortie {cur_oidx + 1}"
            sub = self.menu_video_routing.addMenu(f"{surf.name}  [{tag}]")
            max_o = max(count, cur_oidx + 1 if cur_oidx >= 0 else 1)
            for oidx in range(max_o):
                scr_idx = self.model.settings.get_screen_for_output(oidx)
                act_o = QAction(f"Sortie {oidx + 1} (Écran {scr_idx + 1})", self)
                act_o.setCheckable(True)
                act_o.setChecked(cur_oidx == oidx)
                act_o.triggered.connect(lambda _chk=False, r=s_idx, oi=oidx: self.model.set_surface_output_index(r, oi))
                sub.addAction(act_o)
            sub.addSeparator()
            act_all = QAction("Toutes les sorties (Miroir)", self)
            act_all.setCheckable(True)
            act_all.setChecked(cur_oidx < 0)
            act_all.triggered.connect(lambda _chk=False, r=s_idx: self.model.set_surface_output_index(r, -1))
            sub.addAction(act_all)

    def _set_quick_video_mode(self, mode: str):
        self.model.settings.video_display_mode = mode
        self.model.save_settings()
        count = self.model.settings.get_output_count()
        for i in range(count):
            self.engine.present_stage_output(i)

    def set_ui_theme_directly(self, theme_name: str):
        """Change directement le thème visuel (Sombre / OLED / Lumineux / Bleu Nuit) et sauvegarde."""
        self.model.settings.ui_theme = theme_name
        self.model.save_settings()
        self.apply_app_settings()
        self.model.log(f"🌓 Thème visuel appliqué : {theme_name}")

    def toggle_light_dark_theme(self):
        """Bascule en 1 clic entre le Thème Sombre (Régie) et le Thème Lumineux (Jour / Salle Éclairée)."""
        cur = self.model.settings.ui_theme or ""
        if "Lumineux" in cur or "Clair" in cur:
            new_theme = getattr(self, "_last_dark_theme", "Sombre Classique WinStage")
        else:
            self._last_dark_theme = cur if cur else "Sombre Classique WinStage"
            new_theme = "Lumineux Clair (Jour / Plein Soleil)"
        self.set_ui_theme_directly(new_theme)

    def _apply_ui_theme_palette(self, theme_name: str):
        """Applique la feuille de style complète (Thème Sombre Régie / OLED vs Thème Lumineux Clair Jour)."""
        is_light = ("Lumineux" in (theme_name or "") or "Clair" in (theme_name or ""))

        if hasattr(self, "btn_theme_toggle"):
            if is_light:
                self.btn_theme_toggle.setText("🌙")
                self.btn_theme_toggle.setToolTip("🌙 Revenir au Thème Sombre (Régie / Théâtre)")
                self.btn_theme_toggle.setStyleSheet("""
                    QPushButton {
                        background-color: #e2e8f0;
                        color: #1e293b;
                        border: 1px solid #94a3b8;
                        border-radius: 4px;
                        font-size: 13px;
                    }
                    QPushButton:hover { background-color: #cbd5e1; }
                """)
            else:
                self.btn_theme_toggle.setText("☀")
                self.btn_theme_toggle.setToolTip("☀ Basculer en Thème Lumineux Clair (Jour / Salle Éclairée)")
                self.btn_theme_toggle.setStyleSheet("""
                    QPushButton {
                        background-color: #1f242d;
                        color: #fde047;
                        border: 1px solid #4b5563;
                        border-radius: 4px;
                        font-size: 13px;
                    }
                    QPushButton:hover { background-color: #374151; border-color: #facc15; }
                """)

        if is_light:
            light_qss = """
                QMainWindow, QDialog, QDockWidget, QWidget {
                    background-color: #f1f5f9;
                    color: #0f172a;
                    font-family: 'Segoe UI', Arial, sans-serif;
                }
                QLabel {
                    background: transparent;
                    border: none;
                    color: #0f172a;
                }
                QFrame#TopBarFrame {
                    background-color: #e2e8f0;
                    border-bottom: 2px solid #cbd5e1;
                }
                QFrame#QuickToolbarFrame {
                    background-color: #e2e8f0;
                    border-top: 1px solid #cbd5e1;
                    border-bottom: 1px solid #94a3b8;
                }
                QFrame#InspectorCard {
                    background-color: #ffffff;
                    border: 1px solid #cbd5e1;
                    border-radius: 5px;
                }
                QFrame#InspectorCard QWidget#InspectorGroup {
                    background: transparent;
                    border: none;
                }
                QFrame#InspectorCard QLabel {
                    background: transparent;
                    border: none;
                }
                QFrame#InspectorCard QLabel#InspectorSectionHeader {
                    background-color: #e2e8f0;
                    color: #1d4ed8;
                    border: 1px solid #cbd5e1;
                    border-radius: 6px;
                    padding: 4px 8px;
                    font-weight: 700;
                    font-size: 10px;
                    letter-spacing: 0.5px;
                }
                QTableWidget {
                    background-color: #ffffff;
                    alternate-background-color: #f8fafc;
                    gridline-color: #cbd5e1;
                    border: 1px solid #94a3b8;
                    color: #0f172a;
                    selection-background-color: transparent;
                }
                QHeaderView::section {
                    background-color: #e2e8f0;
                    color: #0f172a;
                    font-weight: 700;
                    font-size: 12px;
                    padding: 6px 8px;
                    border: none;
                    border-right: 1px solid #cbd5e1;
                    border-bottom: 1px solid #94a3b8;
                }
                QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                    background-color: #ffffff;
                    color: #0f172a;
                    border: 1px solid #94a3b8;
                    border-radius: 4px;
                    padding: 4px 8px;
                    min-height: 22px;
                }
                QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                    border: 1px solid #2563eb;
                    background-color: #f8fafc;
                }
                QTabWidget::pane {
                    border: 1px solid #cbd5e1;
                    background-color: #ffffff;
                    top: -1px;
                }
                QTabBar::tab {
                    background-color: #e2e8f0;
                    color: #334155;
                    padding: 6px 16px;
                    border: 1px solid #cbd5e1;
                    border-bottom: none;
                    border-top-left-radius: 4px;
                    border-top-right-radius: 4px;
                    margin-right: 2px;
                    font-weight: 600;
                }
                QTabBar::tab:selected {
                    background-color: #2563eb;
                    color: #ffffff;
                    border-color: #1d4ed8;
                }
                QTabBar::tab:hover:!selected {
                    background-color: #cbd5e1;
                    color: #0f172a;
                }
                QPushButton.QuickCueBtn {
                    background-color: #ffffff;
                    color: #1e293b;
                    border: 1px solid #94a3b8;
                    border-radius: 4px;
                    padding: 4px 12px;
                    font-weight: 600;
                }
                QPushButton.QuickCueBtn:hover {
                    background-color: #dbeafe;
                    border-color: #2563eb;
                }
                QPushButton.DeleteCueBtn {
                    background-color: #fee2e2;
                    color: #b91c1c;
                    border: 1px solid #f87171;
                    border-radius: 4px;
                    padding: 4px 14px;
                    font-weight: 600;
                }
                QPushButton.DeleteCueBtn:hover {
                    background-color: #dc2626;
                    color: #ffffff;
                }
                QCheckBox {
                    spacing: 8px;
                    color: #1e293b;
                    font-weight: 600;
                }
            """
            app = QApplication.instance()
            if app is not None:
                app.setPalette(_build_light_palette())
                app.setStyleSheet(light_qss)
            self.setStyleSheet("")
            self.menuBar().setStyleSheet("""
                QMenuBar {
                    background-color: #e2e8f0;
                    color: #0f172a;
                    border-bottom: 1px solid #cbd5e1;
                    padding: 2px 6px;
                }
                QMenuBar::item {
                    padding: 4px 12px;
                    background: transparent;
                    border-radius: 3px;
                }
                QMenuBar::item:selected {
                    background-color: #2563eb;
                    color: #ffffff;
                }
                QMenu {
                    background-color: #ffffff;
                    color: #0f172a;
                    border: 1px solid #94a3b8;
                    padding: 4px;
                }
                QMenu::item { padding: 6px 24px; }
                QMenu::item:selected {
                    background-color: #2563eb;
                    color: #ffffff;
                }
            """)
            if hasattr(self, "top_transport_toolbar"):
                self.top_transport_toolbar.setStyleSheet("QToolBar { border: none; padding: 0px; spacing: 0px; background: #e2e8f0; }")
            if hasattr(self, "workspace_bar"):
                self.workspace_bar.setStyleSheet("""
                    QFrame {
                        background-color: #e2e8f0;
                        border: 1px solid #cbd5e1;
                        border-radius: 4px;
                    }
                    QLabel { border: none; background: transparent; color: #1e293b; }
                """)
            if getattr(self, "secondary_workspace_window", None) is not None:
                _repolish_widget_tree(self.secondary_workspace_window)
            return

        # Thèmes Sombres (Style macOS Dark Pastel global sur QApplication : Écran 1, Écran 2 et tous docks)
        theme_colors = {
            "Sombre Classique WinStage": ("#1B1D23", "#23262F", "#1B1D23"),
            "Noir Absolu OLED (Théâtre)": ("#0E1014", "#151820", "#0E1014"),
            "Bleu Nuit Broadcast": ("#161B26", "#1F2636", "#141923"),
            "Contraste Élevé Régie": ("#14161B", "#1E2129", "#121419"),
        }
        bg_main, bg_bar, bg_tbl = theme_colors.get(theme_name, theme_colors["Sombre Classique WinStage"])
        self._apply_dark_theme(bg_main=bg_main, bg_panel=bg_bar)
        self.cue_table.setStyleSheet(
            f"QTableWidget {{ background-color: {bg_tbl}; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 10px; }}"
        )
        if hasattr(self, "top_transport_toolbar"):
            self.top_transport_toolbar.setStyleSheet(f"QToolBar {{ border: none; padding: 0px; spacing: 0px; background: {bg_bar}; }}")
        if hasattr(self, "workspace_bar"):
            self.workspace_bar.setStyleSheet("""
                QFrame {
                    background-color: #23262F;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 10px;
                }
                QLabel { border: none; background: transparent; }
            """)

    def apply_app_settings(self):
        """Applique en temps réel toutes les options de personnalisation (visibilité, timecode, thème, tailles)."""
        cfg = self.model.settings
        self.btn_goback.setVisible(cfg.show_goback_btn)
        self.btn_pause.setVisible(cfg.show_pause_btn)
        self.el_frame.setVisible(cfg.show_elapsed_display)
        self.tc_frame.setVisible(cfg.show_remaining_display)
        self.clock_frame.setVisible(cfg.show_wall_clock)
        self.btn_osc_badge.setVisible(cfg.show_network_badges)
        self.lbl_artnet_badge.setVisible(cfg.show_network_badges)
        self.search_edit.setVisible(cfg.show_search_bar)
        self._refresh_quick_toolbar_visibility()
        collapsed = getattr(self, "_collapsed_right_docks", set())
        self.dock_preview.setVisible(bool(cfg.show_preview_panel) and ("preview" not in collapsed or self.is_panel_on_secondary("preview")))
        self.dock_layers.setVisible(bool(cfg.show_layer_stack_panel) and ("layers" not in collapsed or self.is_panel_on_secondary("layers")))
        self.dock_inspector.setVisible(bool(cfg.show_inspector) and ("inspector" not in collapsed or self.is_panel_on_secondary("inspector")))
        if cfg.show_inspector and ("inspector" not in collapsed or self.is_panel_on_secondary("inspector")):
            self.dock_inspector.raise_()
        self.dock_console.setVisible(cfg.show_console_log)
        if hasattr(self, "tech_status_bar") and self.tech_status_bar is not None:
            show_sb = bool(getattr(cfg, "show_tech_status_bar", False))
            self.tech_status_bar.setVisible(show_sb)
            if hasattr(self, "act_toggle_tech_statusbar") and self.act_toggle_tech_statusbar is not None:
                self.act_toggle_tech_statusbar.blockSignals(True)
                self.act_toggle_tech_statusbar.setChecked(show_sb)
                self.act_toggle_tech_statusbar.blockSignals(False)
            if show_sb:
                self._refresh_tech_status_bar()
        if hasattr(self, "act_auto_check_updates") and self.act_auto_check_updates is not None:
            self.act_auto_check_updates.blockSignals(True)
            self.act_auto_check_updates.setChecked(bool(getattr(cfg, "auto_check_updates", True)))
            self.act_auto_check_updates.blockSignals(False)
        self._sync_module_buttons()

        for i in range(self.cb_quick_preset.count()):
            if self.cb_quick_preset.itemData(i) == cfg.active_workspace_preset:
                self.cb_quick_preset.blockSignals(True)
                self.cb_quick_preset.setCurrentIndex(i)
                self.cb_quick_preset.blockSignals(False)
                break

        self.cue_table.verticalHeader().setDefaultSectionSize(cfg.table_row_height)
        for r in range(self.cue_table.rowCount()):
            is_ch_r = (0 <= r < len(self.model.cues) and self.model.cues[r].is_chapter())
            self.cue_table.setRowHeight(r, 26 if is_ch_r else cfg.table_row_height)

        # Appliquer le thème visuel complet (Sombre / OLED / Lumineux Clair / Bleu Nuit)
        self._apply_ui_theme_palette(cfg.ui_theme)

        # Rafraîchir les timecodes affichés dans la table et les afficheurs
        self._rebuild_cue_table()
        self.dashboard_widget.refresh_matrix()
        self.engine._update_main_display_timer()

        # Synchroniser le retour d'état OSC / MIDI si sa configuration vient de changer
        if hasattr(self, "feedback") and self.feedback.check_settings_changed(cfg):
            self._emit_feedback_transport()
            self._emit_feedback_time_remaining(force=True)
            self._on_feedback_layers_changed()

    def _on_elapsed_timer_updated(self, title: str, time_val: str, color_hex: str):
        self.lbl_el_title.setText(title)
        self.lbl_elapsed_code.setStyleSheet(f"color: {color_hex}; border: none; background: transparent;")
        self.lbl_elapsed_code.setText(time_val)

    def _on_main_timer_updated(self, title: str, time_val: str, color_hex: str):
        self.lbl_tc_title.setText(title)
        self.lbl_timecode.setStyleSheet(f"color: {color_hex}; border: none; background: transparent;")
        self.lbl_timecode.setText(time_val)

    def _update_window_title(self):
        dirty_mark = " *" if self.model.is_dirty() else ""
        lock_mark = "  [🔒 SHOW LOCK]" if getattr(self, "_show_lock_active", False) else ""
        self.setWindowTitle(f"{QSTACK_APP_NAME} v{QSTACK_VERSION} - [{self.model.project_name}]{dirty_mark}{lock_mark}")

    def _on_project_loaded(self):
        if int(self.model.osc_listen_port) != int(self.network.listen_port):
            self.network.start_osc_server(int(self.model.osc_listen_port))
        if getattr(self, "_help_manual_window", None) is not None and hasattr(self._help_manual_window, "refresh_active_osc_port"):
            self._help_manual_window.refresh_active_osc_port()
        self._update_window_title()
        self._restore_cue_list_columns_state()
        self._rebuild_cue_table()
        self._load_cue_into_inspector(self.model.current_cue())
        self._refresh_show_note_banner(force=True)
        self._refresh_clock_scheduler_badge()
        if hasattr(self, "feedback"):
            self.feedback.reset_cache()
            self._emit_feedback_transport()
            self._emit_feedback_time_remaining(force=True)
            self._on_feedback_layers_changed()

    def _rebuild_cue_table(self):
        self.cue_table.setRowCount(len(self.model.cues))
        for row, cue in enumerate(self.model.cues):
            self._populate_table_row(row, cue)
        self._update_chapter_row_spans()
        self._refresh_fade_target_combo()
        if 0 <= self.model.selected_index < len(self.model.cues):
            self.cue_table.selectRow(self.model.selected_index)
        self.cue_table.viewport().update()
        self._refresh_show_note_banner()

    def _populate_table_row(self, row: int, cue: Cue):
        self._updating_cue_table = True
        try:
            is_ch = cue.is_chapter()
            self.cue_table.setRowHeight(row, 26 if is_ch else self.model.settings.table_row_height)
            ch_parent, ch_ord = self.model.get_parent_chapter_for_index(row)
            ch_tip = f"§ Chapitre {ch_ord} — {ch_parent.name}" if ch_parent is not None else "Hors chapitre"

            note_clean = (getattr(cue, "notes", "") or "").strip()
            note_first = note_clean.splitlines()[0].strip() if note_clean else ""
            if is_ch:
                values = ["", "§", cue.name, "Chapitre", "", "", "", "", "", "", note_first]
            else:
                target_txt = cue.display_target()
                if cue.cue_type == "Macro":
                    m_obj = self.model.resolve_macro(
                        macro_num=int(getattr(cue, "macro_num", 0) or 0),
                        macro_id=str(getattr(cue, "macro_id", "") or ""),
                    )
                    if m_obj is not None:
                        target_txt = f"⚡ Macro #{m_obj.num} — {m_obj.name}"
                post_txt = Cue.format_time_short(cue.post_wait) if float(getattr(cue, "post_wait", 0.0) or 0.0) > 0.0 else "—"
                values = [
                    "",
                    str(cue.num),
                    cue.name,
                    cue.display_type(),
                    target_txt,
                    Cue.format_time_short(cue.pre_wait),
                    cue.display_duration(),
                    cue.display_next_action(),
                    cue.status,
                    post_txt,
                    note_first,
                ]
            row_tip = f"📝 Note de régie :\n{note_clean}" if note_clean else ""
            for col, text in enumerate(values):
                item = self.cue_table.item(row, col)
                if item is None:
                    item = QTableWidgetItem()
                    self.cue_table.setItem(row, col, item)
                if col == 2:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setText(text)
                if col == 0:
                    item.setToolTip(ch_tip)
                elif is_ch:
                    item.setToolTip(f"{ch_tip}\n{row_tip}".strip() if row_tip else ch_tip)
                else:
                    item.setToolTip(row_tip)
        finally:
            self._updating_cue_table = False

    def _on_cue_updated(self, index: int):
        if 0 <= index < self.cue_table.rowCount():
            cue = self.model.cues[index]
            self._populate_table_row(index, cue)
            self._update_chapter_row_spans()
            # Si un Chapitre change (nom ou couleur), rafraîchir les repères verticaux de ses Cues enfants
            if cue.is_chapter():
                for r in range(index + 1, self.cue_table.rowCount()):
                    if r < len(self.model.cues) and self.model.cues[r].is_chapter():
                        break
                    it0 = self.cue_table.item(r, 0)
                    if it0 is not None:
                        ch_p, ch_o = self.model.get_parent_chapter_for_index(r)
                        it0.setToolTip(f"§ Chapitre {ch_o} — {ch_p.name}" if ch_p is not None else "Hors chapitre")
            self.cue_table.viewport().update()
        if index == self.model.selected_index:
            self._load_cue_into_inspector(self.model.current_cue())
        self._refresh_show_note_banner()

    def _on_cue_runtime_updated(self, index: int):
        if 0 <= index < self.cue_table.rowCount():
            self._updating_cue_table = True
            try:
                cue = self.model.cues[index]
                if not cue.is_chapter():
                    dur_item = self.cue_table.item(index, 6)
                    if dur_item:
                        dur_item.setText(cue.display_duration())
                    status_item = self.cue_table.item(index, 8)
                    if status_item:
                        status_item.setText(cue.status)
            finally:
                self._updating_cue_table = False
            self.cue_table.viewport().update()
        self._refresh_show_note_banner()

    def _on_selection_changed(self, index: int):
        if 0 <= index < self.cue_table.rowCount():
            self.cue_table.selectRow(index)
        self.cue_table.viewport().update()
        cue = self.model.current_cue()
        self._load_cue_into_inspector(cue)
        self._refresh_show_note_banner()

    def _on_table_cell_clicked(self, row: int, col: int):
        self._inspector_selection_kind = "column"
        self._inspector_selected_layer_id = ""
        self._inspector_media_ctx = None
        if hasattr(self, "layer_inspector_card"):
            self.layer_inspector_card.hide()
        self.model.select_cue(row)

    def _on_table_cell_double_clicked(self, row: int, col: int):
        if not (0 <= row < len(self.model.cues)):
            return
        cue = self.model.cues[row]
        is_show_mode = (getattr(self, "_workspace_mode", "edit") == "show")
        if cue.is_chapter():
            self.model.select_cue(row)
            if not getattr(self, "_show_lock_active", False) and not is_show_mode:
                self._start_inline_rename_cue(row)
            return
        if col == 2 and not getattr(self, "_show_lock_active", False) and not is_show_mode:
            self.model.select_cue(row)
            self._start_inline_rename_cue(row)
            return
        self.engine.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)

    def _start_inline_rename_cue(self, row: Optional[int] = None):
        if getattr(self, "_show_lock_active", False):
            return
        if row is None or not isinstance(row, int):
            row = self.cue_table.currentRow()
            if row < 0:
                row = self.model.selected_index
        if not (0 <= row < self.cue_table.rowCount()):
            return
        self.model.select_cue(row)
        is_ch = (0 <= row < len(self.model.cues) and self.model.cues[row].is_chapter())
        if is_ch:
            edit_col, _ = self._get_chapter_span_anchor()
        else:
            edit_col = 2
            if self.cue_table.isColumnHidden(2):
                # Si la colonne Nom est masquée, demander le nouveau nom via une boîte compacte
                cue = self.model.cues[row]
                new_name, ok = QInputDialog.getText(self, f"Renommer Cue {cue.num}", "Nouveau nom :", text=cue.name)
                if ok and (new_name or "").strip():
                    self.model.rename_cue(row, new_name.strip())
                return
        item = self.cue_table.item(row, edit_col)
        if item is not None:
            self.cue_table.setCurrentCell(row, edit_col)
            self.cue_table.editItem(item)

    def _on_cue_table_item_changed(self, item: QTableWidgetItem):
        if getattr(self, "_updating_cue_table", False) or item is None:
            return
        row = item.row()
        if not (0 <= row < len(self.model.cues)):
            return
        is_ch = self.model.cues[row].is_chapter()
        anchor_col, _ = self._get_chapter_span_anchor()
        if item.column() != 2 and not (is_ch and item.column() == anchor_col):
            return
        new_name = (item.text() or "").strip()
        old_name = self.model.cues[row].name
        if not new_name or new_name == old_name:
            self._updating_cue_table = True
            item.setText(old_name)
            self._updating_cue_table = False
            return
        self.model.rename_cue(row, new_name)

    def _edit_cue_note_dialog(self, row: int):
        if getattr(self, "_show_lock_active", False) or not (0 <= row < len(self.model.cues)):
            return
        cue = self.model.cues[row]
        new_note, ok = QInputDialog.getMultiLineText(
            self,
            f"Note de régie — Cue {cue.num}",
            f"Note de régie pour « {cue.name} » :",
            getattr(cue, "notes", "") or "",
        )
        if ok:
            self.model.push_undo_state(f"Note de régie Cue {cue.num}")
            cue.notes = new_note.strip()
            self.model.notify_cue_updated(cue)

    def _on_cue_table_context_menu(self, pos):
        row = self.cue_table.rowAt(pos.y())
        if not (0 <= row < len(self.model.cues)):
            return
        self.model.select_cue(row)
        cue = self.model.cues[row]
        locked = bool(getattr(self, "_show_lock_active", False))
        menu = QMenu(self)

        if cue.is_playable():
            act_play = menu.addAction(f"▶ Lancer la Cue {cue.num}")
            act_play.triggered.connect(
                lambda: self.engine.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)
            )
        elif not locked:
            act_ch_col = menu.addAction("🎨 Couleur du chapitre...")
            act_ch_col.triggered.connect(self._pick_custom_chapter_color)

        if not locked:
            act_ren = menu.addAction("Renommer\tF2")
            act_ren.triggered.connect(lambda: self._start_inline_rename_cue(row))

            act_note = menu.addAction("📝 Modifier la note de régie...")
            act_note.triggered.connect(lambda: self._edit_cue_note_dialog(row))

            act_add_ch = menu.addAction("§ Insérer un Chapitre après")
            act_add_ch.triggered.connect(lambda: self.model.add_cue("Chapitre"))

            act_add_mac = menu.addAction("⚡ Insérer une Cue Macro après")
            act_add_mac.triggered.connect(lambda: self.model.add_cue("Macro"))

            menu.addSeparator()
            act_up = menu.addAction("↑ Monter la Cue")
            act_up.setEnabled(row > 0)
            act_up.triggered.connect(lambda: self.model.move_cue(row, row - 1))

            act_dn = menu.addAction("↓ Descendre la Cue")
            act_dn.setEnabled(row < len(self.model.cues) - 1)
            act_dn.triggered.connect(lambda: self.model.move_cue(row, row + 1))

            menu.addSeparator()
            act_del = menu.addAction("Supprimer la Cue\tSuppr")
            act_del.triggered.connect(self._delete_selected_cue)
        else:
            act_lock_info = menu.addAction("🔒 Show Lock actif (Ctrl+L pour déverrouiller)")
            act_lock_info.setEnabled(False)

        menu.exec(self.cue_table.viewport().mapToGlobal(pos))

    # --------------------------------------------------------------------------
    # ÉDITION DANS L'INSPECTEUR <-> CUE SÉLECTIONNÉE
    # --------------------------------------------------------------------------
    def _refresh_fade_target_combo(self):
        self._updating_inspector = True
        self.cb_target_cue.clear()
        for c in self.model.cues:
            if c.is_playable():
                self.cb_target_cue.addItem(f"Cue {c.num} ({c.name})", c.num)
        self._updating_inspector = False

    def _load_cue_into_inspector(self, cue: Optional[Cue]):
        self._updating_inspector = True
        if cue is None:
            self.lbl_insp_selected.setText("Aucune Cue sélectionnée")
            self.ed_cue_name.clear()
            self.ed_general_file.clear()
            self.ed_video_file.clear()
            self.waveform_widget.load_file("", 0.0, 0.0)
            self._rebuild_network_sends_cards(None, force=True)
            self._updating_inspector = False
            return

        missing_warn = "  ⚠ [Fichier introuvable]" if cue.has_missing_media() else ""
        media_ctx = self._inspector_media_ctx if self._inspector_selection_kind == "media" else None
        if self._inspector_selection_kind == "layer" and self._inspector_selected_layer_id:
            sel_lyr = next((l for l in self.model.layers if l.id == self._inspector_selected_layer_id), None)
            if sel_lyr is not None:
                self._load_layer_into_inspector_card(sel_lyr)
                self.lbl_insp_selected.setText(f"📚 Layer : {sel_lyr.name}")
            else:
                self._inspector_selection_kind = "column"
                self._inspector_selected_layer_id = ""
                if hasattr(self, "layer_inspector_card"):
                    self.layer_inspector_card.hide()
        elif media_ctx is not None:
            if hasattr(self, "layer_inspector_card"):
                self.layer_inspector_card.hide()
            m_name = str(media_ctx.get("media_name") or cue.name)
            m_lyr = str(media_ctx.get("layer_name") or cue.layer_name)
            self.lbl_insp_selected.setText(f"🎬 Média : {m_name} sur {m_lyr}{missing_warn}")
        else:
            if hasattr(self, "layer_inspector_card"):
                self.layer_inspector_card.hide()
            if cue.is_chapter():
                self.lbl_insp_selected.setText(f"§ Chapitre : {cue.name}")
            else:
                self.lbl_insp_selected.setText(f"Cue {cue.num} : {cue.name} [{cue.display_type()}]{missing_warn}")
        self.lbl_insp_selected.setStyleSheet(
            "color: #FBD38D; font-weight: 700; font-size: 11px; background: transparent; border: none;"
            if missing_warn
            else "color: #90CDF4; font-weight: 700; font-size: 11px; background: transparent; border: none;"
        )

        # Affichage 100 % contextuel de l'onglet Général selon le type de Cue
        is_chapter = cue.is_chapter()
        is_visual_cue = cue.cue_type in ("Vidéo", "Image")
        is_audio_cue = (cue.cue_type == "Audio")
        is_fade_cue = (cue.cue_type == "Fade")
        is_macro_cue = (cue.cue_type == "Macro")
        can_crop = cue.cue_type in ("Audio", "Vidéo")
        has_file = cue.cue_type in ("Audio", "Vidéo", "Image")
        has_audio_trim = cue.cue_type in ("Audio", "Vidéo")

        self.lbl_general_file.setVisible(has_file)
        self.ed_general_file.setVisible(has_file)
        self.btn_browse_gen.setVisible(has_file)
        self.lbl_target_cue.setVisible(is_fade_cue)
        self.cb_target_cue.setVisible(is_fade_cue)
        if hasattr(self, "cb_target_macro"):
            self.lbl_target_macro.setVisible(is_macro_cue)
            self.cb_target_macro.setVisible(is_macro_cue)
            self.btn_open_macro_from_insp.setVisible(is_macro_cue)
            self._populate_inspector_macro_combo(cue)
        self.cb_next_action.setVisible(not is_chapter)
        if hasattr(self, "gen_chapter_group"):
            self.gen_chapter_group.setVisible(is_chapter)
        if hasattr(self, "gen_fade_group"):
            self.gen_fade_group.setVisible(is_fade_cue)

        # Sur Image / Vidéo : afficher directement en haut les contrôles visuels (Layer, Surface, Blend, Opacité, Boucle) plutôt que le Gain audio
        self.gen_visual_group.setVisible(is_visual_cue)
        self.lbl_gen_loop.setVisible(cue.cue_type == "Vidéo")
        self.chk_gen_loop.setVisible(cue.cue_type == "Vidéo")
        self.gen_audio_gain_widget.setVisible(is_audio_cue)
        if hasattr(self, "gen_trim_db_widget"):
            self.gen_trim_db_widget.setVisible(has_audio_trim)
        self.lbl_sec_fades.setVisible(not is_chapter)
        self.lbl_gen_fade_in.setVisible(not is_chapter)
        self.sp_gen_fade_in.setVisible(not is_chapter)
        self.lbl_gen_fade_out.setVisible(not is_chapter)
        self.sp_gen_fade_out.setVisible(not is_chapter)
        self.cb_gen_curve.setVisible(not is_chapter)
        self.sp_duration.setEnabled(not is_chapter)
        supports_inf = cue.cue_type in ("Image", "Vidéo", "Audio")
        self.sp_duration.setSpecialValueText("∞" if supports_inf else "")
        if hasattr(self, "btn_duration_inf"):
            self.btn_duration_inf.setVisible(supports_inf)
            self.btn_duration_inf.setEnabled(not is_chapter)
        self.sp_pre_wait.setEnabled(not is_chapter)
        self.sp_post_wait.setEnabled(not is_chapter)
        self.lbl_sec_fades.setText(
            "2. PARAMÈTRES DU FONDU (AUDIO / VIDÉO)"
            if is_fade_cue
            else ("3. TRIM & TRANSITIONS (FADE-IN / FADE-OUT)" if is_visual_cue else "2. NIVEAU AUDIO, TRIM & FONDUS")
        )

        # Masquer complètement le bloc Crop sur les Images, Waits, Fades, OSC et Chapitres
        self.gen_crop_group.setVisible(can_crop)

        # Recalculer proprement la géométrie de l'onglet Général pour éviter tout chevauchement dans le QScrollArea
        self.gen_visual_group.updateGeometry()
        if hasattr(self, "_tab_general_widget") and self._tab_general_widget is not None:
            self._tab_general_widget.adjustSize()
            self._tab_general_widget.updateGeometry()

        self.ed_cue_name.setText(cue.name)
        self.ed_general_file.setText(cue.file_path)
        self.cb_cue_type.setCurrentText(cue.cue_type if cue.cue_type != "OSC/Art-Net" else "OSC")
        self.cb_next_action.setCurrentText(cue.next_action)
        self.sp_pre_wait.setValue(cue.pre_wait)
        self.sp_duration.setValue(cue.duration)
        self.sp_post_wait.setValue(cue.post_wait)
        self.sl_gen_volume.setValue(int(round(cue.volume_db * 10)))
        self.lbl_gen_vol_val.setText(f"{cue.volume_db:+.1f} dB" if cue.volume_db > 0 else f"{cue.volume_db:.1f} dB")
        trim_db = round(max(-24.0, min(12.0, float(getattr(cue, "trim_db", 0.0) or 0.0))), 1)
        if hasattr(self, "sl_gen_trim_db"):
            self.sl_gen_trim_db.setValue(int(round(trim_db * 10)))
            self.sp_gen_trim_db.setValue(trim_db)
        if hasattr(self, "sp_audio_trim_db"):
            self.sp_audio_trim_db.setValue(trim_db)
        self.sp_fade_target_db.setValue(cue.target_volume_db)
        if hasattr(self, "chk_fade_audio"):
            f_aud = bool(getattr(cue, "fade_audio_enabled", True))
            f_vid = bool(getattr(cue, "fade_video_enabled", False))
            t_op = max(0, min(100, int(getattr(cue, "target_opacity", 0))))
            self.chk_fade_audio.setChecked(f_aud)
            self.sp_fade_target_db.setEnabled(f_aud)
            self.chk_fade_video.setChecked(f_vid)
            self.sl_fade_target_opacity.setEnabled(f_vid)
            self.sl_fade_target_opacity.setValue(t_op)
            self.lbl_fade_opacity_val.setText(f"{t_op}%")
            self.chk_fade_stop_target.setChecked(bool(getattr(cue, "fade_stop_target", False)))
        if hasattr(self, "ed_cue_notes"):
            note_txt = str(getattr(cue, "notes", "") or "")
            if self.ed_cue_notes.toPlainText() != note_txt:
                self.ed_cue_notes.setPlainText(note_txt)
        self.cb_gen_curve.setCurrentText(cue.fade_curve)

        # Synchroniser dynamiquement la liste des Layers et Surfaces (dans Général et dans Vidéo)
        for cb_lyr in (self.cb_video_layer, self.cb_gen_layer):
            cb_lyr.blockSignals(True)
            cb_lyr.clear()
            for lyr in self.model.layers:
                cb_lyr.addItem(lyr.name)
            if cue.layer_name and cb_lyr.findText(cue.layer_name) < 0:
                cb_lyr.addItem(cue.layer_name)
            cb_lyr.setCurrentText(cue.layer_name)
            cb_lyr.blockSignals(False)

        # Surface cible associée au Layer de la Cue (synchronisée dans Général et dans Vidéo)
        active_surf_name = ""
        for lyr in self.model.layers:
            if MediaEngine._layer_matches(cue.layer_name, lyr.name):
                active_surf_name = lyr.surface_name
                break
        for cb_surf in (self.cb_gen_surface, self.cb_video_surface):
            cb_surf.blockSignals(True)
            cb_surf.clear()
            for surf in self.model.surfaces:
                cb_surf.addItem(surf.name)
            if active_surf_name:
                if cb_surf.findText(active_surf_name) < 0:
                    cb_surf.addItem(active_surf_name)
                cb_surf.setCurrentText(active_surf_name)
            cb_surf.blockSignals(False)

        self.sl_gen_opacity.setValue(cue.opacity)
        self.lbl_gen_opacity_val.setText(f"{cue.opacity}%")
        self.cb_gen_blend.setCurrentText(cue.blend_mode)
        self.chk_gen_loop.setChecked(cue.loop)

        # Sélection de la cible du Fade
        for i in range(self.cb_target_cue.count()):
            if self.cb_target_cue.itemData(i) == str(cue.target_cue_num):
                self.cb_target_cue.setCurrentIndex(i)
                break

        # Onglet Audio & Fade + Module Crop Début / Fin
        self.waveform_widget.load_file(cue.file_path, cue.trim_start, cue.trim_end)
        eff_end = cue.trim_end if cue.trim_end > 0 else (cue.media_duration if cue.media_duration > 0 else cue.duration)
        self.sp_gen_crop_start.setValue(cue.trim_start if can_crop else 0.0)
        self.sp_gen_crop_end.setValue(eff_end if can_crop else 0.0)
        self.sp_trim_start.setValue(self.waveform_widget.trim_start)
        self.sp_trim_end.setValue(self.waveform_widget.trim_end)

        # Affichage clair des fondus indépendants par clip (Fade-In / Fade-Out strictement respectés)
        self.lbl_gen_fade_in.setText("Fade-In :")
        self.lbl_gen_fade_in.setStyleSheet("color: #60a5fa; font-weight: 600;")
        self.lbl_audio_fade_in.setText("Fade-In :")
        self.lbl_audio_fade_in.setStyleSheet("color: #60a5fa; font-weight: 600;")
        self.lbl_gen_fade_out.setText("Fade-Out :")
        self.lbl_audio_fade_out.setText("Fade-Out :")
        self.lbl_linked_fade_info.setText(
            f"Fondus natifs indépendants — Entrée : {cue.fade_in_duration:.1f} s • Sortie : {cue.fade_out_duration:.1f} s"
        )

        self.sp_gen_fade_in.setValue(cue.fade_in_duration)
        self.sp_gen_fade_out.setValue(cue.fade_out_duration)
        self.sp_fade_in.setValue(cue.fade_in_duration)
        self.sp_fade_out.setValue(cue.fade_out_duration)
        self.scurve_widget.set_curve_type(cue.fade_curve)
        self.cb_audio_device.setCurrentText(cue.audio_device)
        self.sl_audio_volume.setValue(int(round(cue.volume_db * 10)))
        self.lbl_audio_vol_db.setText(f"{cue.volume_db:.1f} dB")
        if hasattr(self, "chk_audio_loop"):
            self.chk_audio_loop.setChecked(bool(cue.loop))

        # Onglet Vidéo & Layer + Couleur Layer + Réglages locaux du Média
        self.ed_video_file.setText(cue.file_path)
        self.cb_video_layer.setCurrentText(cue.layer_name)
        self.cb_blend_mode.setCurrentText(cue.blend_mode)
        self.sl_video_opacity.setValue(cue.opacity)
        self.lbl_video_opacity.setText(f"{cue.opacity}%")
        self.chk_video_loop.setChecked(cue.loop)
        self.chk_hold_frame.setChecked(cue.hold_last_frame)
        self._refresh_video_zorder_and_occlusion(cue)
        self._sync_video_layer_color_swatch(cue.layer_name)
        self._load_media_overrides_into_inspector(cue)

        # Onglet Réseau modulable (liste dynamique d'envois OSC / Art-Net DMX / MIDI Out)
        self._rebuild_network_sends_cards(cue)

        self._updating_inspector = False
        if getattr(self, "_show_lock_active", False):
            self._apply_inspector_show_lock(True)

    def _on_gen_visual_edited(self, *args):
        """Synchronise les contrôles visuels rapides de l'onglet Général (Layer, Opacité, Blend Mode, Boucle) avec la Cue."""
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        old_layer = cue.layer_name
        new_layer = self.cb_gen_layer.currentText()
        cue.layer_name = new_layer
        cue.opacity = self.sl_gen_opacity.value()
        self.lbl_gen_opacity_val.setText(f"{cue.opacity}%")
        cue.blend_mode = self.cb_gen_blend.currentText()
        cue.loop = self.chk_gen_loop.isChecked()
        if cue.loop and cue.next_action == "Follow":
            cue.next_action = "Stop"
        if cue.cue_type in ("Vidéo", "Image") and cue.file_path:
            if old_layer and new_layer and not Cue._layers_match(old_layer, new_layer):
                old_cell = cue.get_cell_for_layer(old_layer)
                if old_cell and os.path.normcase(os.path.normpath(str(old_cell.get("file_path", "")))) == os.path.normcase(os.path.normpath(cue.file_path)):
                    for k in list((cue.layer_cells or {}).keys()):
                        if Cue._layers_match(k, old_layer):
                            cue.layer_cells.pop(k, None)
            cue.set_cell_for_layer(
                cue.layer_name,
                file_path=cue.file_path,
                media_type=cue.cue_type,
                opacity=cue.opacity,
                loop=cue.loop,
                hold_last_frame=cue.hold_last_frame,
                blend_mode=cue.blend_mode,
            )
        self.model.notify_cue_updated(cue)

    def _on_gen_surface_edited(self, surf_name: str):
        """Route directement le Layer de la Cue sélectionnée vers la Surface 4 coins choisie."""
        if self._updating_inspector or not surf_name:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        for lyr in self.model.layers:
            if MediaEngine._layer_matches(cue.layer_name, lyr.name):
                lyr.surface_name = surf_name
                self.model.notify_layers_changed()
                break

    def _on_video_surface_edited(self, surf_name: str):
        """Synchronise la Surface cible sélectionnée depuis l'onglet Vidéo avec le Layer de la Cue."""
        self._on_gen_surface_edited(surf_name)
        self._refresh_video_zorder_and_occlusion(self.model.current_cue())

    # --------------------------------------------------------------------------
    # SÉLECTION EXPLICITE DASHBOARD (COLONNE / LAYER / MÉDIA) & RÉGLAGES MÉDIA LOCAUX
    # --------------------------------------------------------------------------
    def _on_dashboard_selection_changed(self, kind: str, info: dict):
        """Met à jour l'Inspecteur de manière explicite selon la cible cliquée dans le Dashboard :
        - 'layer'  : ouvre la carte d'édition du Layer (nom, couleur, surface, opacité, blend, visibilité, cadenas)
        - 'media'  : affiche 'Média : <nom> sur <Layer>' et charge ses réglages locaux GPU dans l'onglet Vidéo
        - 'column' : affiche la Cue / Colonne sélectionnée."""
        self._inspector_selection_kind = kind
        if kind == "layer":
            lid = str(info.get("layer_id") or "")
            self._inspector_selected_layer_id = lid
            self._inspector_media_ctx = None
            lyr = next((l for l in self.model.layers if l.id == lid), None)
            if lyr is not None:
                self._updating_inspector = True
                try:
                    self._load_layer_into_inspector_card(lyr)
                    self.lbl_insp_selected.setText(f"📚 Layer : {lyr.name}")
                    self.lbl_insp_selected.setStyleSheet(
                        f"color: {self.model.get_layer_color(lyr.name)}; font-weight: 700; font-size: 11px; background: transparent; border: none;"
                    )
                finally:
                    self._updating_inspector = False
            return

        if kind == "media":
            self._inspector_selected_layer_id = ""
            self._inspector_media_ctx = dict(info)
            if hasattr(self, "layer_inspector_card"):
                self.layer_inspector_card.hide()
            cue_idx = int(info.get("cue_index", -1))
            target_cue = self.model.cues[cue_idx] if 0 <= cue_idx < len(self.model.cues) else self.model.current_cue()
            self._load_cue_into_inspector(target_cue)
            if hasattr(self, "inspector_tabs") and self.inspector_tabs.count() >= 3:
                self.inspector_tabs.setCurrentIndex(2)  # Basculer directement sur l'onglet Vidéo & Réglages locaux du Média
            return

        self._inspector_selected_layer_id = ""
        self._inspector_media_ctx = None
        if hasattr(self, "layer_inspector_card"):
            self.layer_inspector_card.hide()
        self._load_cue_into_inspector(self.model.current_cue())

    def _exit_layer_inspector_mode(self):
        self._inspector_selection_kind = "column"
        self._inspector_selected_layer_id = ""
        if hasattr(self, "layer_inspector_card"):
            self.layer_inspector_card.hide()
        if hasattr(self, "dashboard_widget") and self.dashboard_widget is not None:
            self.dashboard_widget._set_explicit_selection("column", info={"cue_index": self.model.selected_index})
        self._load_cue_into_inspector(self.model.current_cue())

    def _load_layer_into_inspector_card(self, lyr: VideoLayer):
        if not hasattr(self, "layer_inspector_card"):
            return
        lcol = self.model.get_layer_color(lyr.name)
        self.layer_inspector_card.setStyleSheet(f"""
            QFrame#LayerInspectorCard {{
                background-color: #1D2534;
                border: 1px solid {lcol};
                border-left: 4px solid {lcol};
                border-radius: 9px;
            }}
            QFrame#LayerInspectorCard QLabel {{ background: transparent; border: none; font-size: 11px; }}
        """)
        self.btn_lic_color.setStyleSheet(
            f"QPushButton {{ background-color: {lcol}; border: 1px solid rgba(255,255,255,0.65); border-radius: 8px; padding: 0px; }}"
            f"QPushButton:hover {{ border: 2px solid #ffffff; }}"
        )
        self.lbl_lic_title.setText(f"Layer : {lyr.name}")
        self.ed_lic_name.blockSignals(True)
        self.ed_lic_name.setText(lyr.name)
        self.ed_lic_name.setEnabled(not lyr.locked)
        self.ed_lic_name.blockSignals(False)

        self.cb_lic_surface.blockSignals(True)
        self.cb_lic_surface.clear()
        for s in self.model.surfaces:
            self.cb_lic_surface.addItem(s.name)
        self.cb_lic_surface.setCurrentText(lyr.surface_name)
        self.cb_lic_surface.setEnabled(not lyr.locked)
        self.cb_lic_surface.blockSignals(False)

        self.cb_lic_blend.blockSignals(True)
        cur_bm = "Add" if "Add" in (lyr.blend_mode or "") else (lyr.blend_mode or "Normal")
        self.cb_lic_blend.setCurrentText(cur_bm if cur_bm in ("Normal", "Add", "Multiply", "Screen") else "Normal")
        self.cb_lic_blend.setEnabled(not lyr.locked)
        self.cb_lic_blend.blockSignals(False)

        self.sl_lic_opacity.blockSignals(True)
        self.sl_lic_opacity.setValue(int(lyr.opacity))
        self.sl_lic_opacity.setEnabled(not lyr.locked)
        self.sl_lic_opacity.blockSignals(False)
        self.lbl_lic_op.setText(f"{int(lyr.opacity)}%")

        self.chk_lic_visible.blockSignals(True)
        self.chk_lic_visible.setChecked(bool(lyr.visible))
        self.chk_lic_visible.blockSignals(False)

        self.chk_lic_locked.blockSignals(True)
        self.chk_lic_locked.setChecked(bool(lyr.locked))
        self.chk_lic_locked.blockSignals(False)
        self.btn_lic_color.setEnabled(not lyr.locked)
        self.layer_inspector_card.show()

    def _on_layer_inspector_name_committed(self):
        if self._updating_inspector or not self._inspector_selected_layer_id:
            return
        new_n = self.ed_lic_name.text().strip()
        if new_n:
            self.model.rename_layer(self._inspector_selected_layer_id, new_n)

    def _on_layer_inspector_edited(self, *_args):
        if self._updating_inspector or not self._inspector_selected_layer_id:
            return
        lyr = next((l for l in self.model.layers if l.id == self._inspector_selected_layer_id), None)
        if lyr is None:
            return
        lyr.visible = self.chk_lic_visible.isChecked()
        lyr.locked = self.chk_lic_locked.isChecked()
        if not lyr.locked:
            lyr.surface_name = self.cb_lic_surface.currentText()
            lyr.blend_mode = self.cb_lic_blend.currentText()
            lyr.opacity = self.sl_lic_opacity.value()
        self.lbl_lic_op.setText(f"{int(lyr.opacity)}%")
        self.model.notify_layers_changed()
        self.model.notify_surfaces_changed()

    def _pick_selected_layer_color_from_inspector(self):
        lyr = next((l for l in self.model.layers if l.id == self._inspector_selected_layer_id), None)
        if lyr is None or lyr.locked:
            return
        picked = QColorDialog.getColor(QColor(self.model.get_layer_color(lyr.name)), self, f"Couleur du Layer — {lyr.name}")
        if picked.isValid():
            self.model.set_layer_color(lyr.id, picked.name())

    def _sync_video_layer_color_swatch(self, layer_name: str):
        if not hasattr(self, "btn_video_layer_color"):
            return
        lcol = self.model.get_layer_color(layer_name)
        self.btn_video_layer_color.setStyleSheet(
            f"QPushButton {{ background-color: {lcol}; border: 1px solid rgba(255,255,255,0.55); border-radius: 6px; padding: 0px; }}"
            f"QPushButton:hover {{ border: 2px solid #ffffff; }}"
        )

    def _pick_current_video_layer_color(self):
        lyr_name = self.cb_video_layer.currentText() if hasattr(self, "cb_video_layer") else ""
        lyr = self.model.get_layer_by_name(lyr_name)
        if lyr is None or lyr.locked:
            return
        picked = QColorDialog.getColor(QColor(self.model.get_layer_color(lyr.name)), self, f"Couleur du Layer — {lyr.name}")
        if picked.isValid():
            self.model.set_layer_color(lyr.id, picked.name())
            self._sync_video_layer_color_swatch(lyr.name)

    def _resolve_active_media_override_target(self, fallback_cue: Optional[Cue] = None) -> Tuple[Optional[Cue], str, str]:
        """Retourne (cue, layer_name, media_display_name) pour les réglages locaux du média."""
        ctx = self._inspector_media_ctx if self._inspector_selection_kind == "media" else None
        if isinstance(ctx, dict) and ctx.get("layer_name"):
            cid = str(ctx.get("cue_id") or "")
            c_obj = self.model.get_cue_by_id(cid) if cid else None
            if c_obj is None:
                cidx = int(ctx.get("cue_index", -1))
                c_obj = self.model.cues[cidx] if 0 <= cidx < len(self.model.cues) else fallback_cue
            if c_obj is not None:
                lyr_n = str(ctx.get("layer_name") or c_obj.layer_name)
                m_n = str(ctx.get("media_name") or c_obj.name)
                return c_obj, lyr_n, m_n
        cue = fallback_cue or self.model.current_cue()
        if cue is None or cue.is_chapter():
            return None, "", ""
        if cue.cue_type in ("Vidéo", "Image") and cue.file_path:
            m_n = os.path.splitext(os.path.basename(cue.file_path))[0] or cue.name
            return cue, cue.layer_name, m_n
        if isinstance(cue.layer_cells, dict):
            for lk, cell in cue.layer_cells.items():
                if isinstance(cell, dict) and cell.get("file_path"):
                    m_n = str(cell.get("name") or os.path.splitext(os.path.basename(str(cell["file_path"])))[0] or cue.name)
                    return cue, lk, m_n
        return None, "", ""

    def _load_media_overrides_into_inspector(self, cue: Optional[Cue]):
        if not hasattr(self, "media_overrides_card"):
            return
        t_cue, t_lyr, t_name = self._resolve_active_media_override_target(cue)
        has_target = (t_cue is not None and bool(t_lyr))
        self.media_overrides_card.setEnabled(has_target)
        if not has_target:
            self.lbl_media_ov_target.setText("Sélectionnez un média (Vidéo / Image) pour ses réglages locaux")
            ov = dict(DEFAULT_MEDIA_OVERRIDES)
        else:
            ov = t_cue.get_cell_media_overrides(t_lyr)
            mod_tag = "  ✦ Modifié" if has_custom_media_overrides(ov) else ""
            short_l = t_lyr.split(":")[0].strip() if ":" in t_lyr else t_lyr
            self.lbl_media_ov_target.setText(f"🎬 {t_name} ({short_l}){mod_tag}")

        widgets = (
            self.sp_media_scale_x, self.sp_media_scale_y,
            self.sp_media_pos_x, self.sp_media_pos_y,
            self.sl_media_rot, self.sp_media_rot,
            self.sl_media_opacity, self.sl_media_bright,
            self.sl_media_contrast, self.sl_media_sat,
        )
        for w in widgets:
            w.blockSignals(True)
        try:
            self.sp_media_scale_x.setValue(float(ov["scale_x"]))
            self.sp_media_scale_y.setValue(float(ov["scale_y"]))
            self.sp_media_pos_x.setValue(float(ov["pos_x"]))
            self.sp_media_pos_y.setValue(float(ov["pos_y"]))
            self.sp_media_rot.setValue(float(ov["rotation"]))
            self.sl_media_rot.setValue(int(round(float(ov["rotation"]))))
            op_i = int(round(float(ov["media_opacity"])))
            br_i = int(round(float(ov["brightness"]) * 100.0))
            ct_i = int(round(float(ov["contrast"]) * 100.0))
            st_i = int(round(float(ov["saturation"]) * 100.0))
            self.sl_media_opacity.setValue(op_i)
            self.lbl_media_opacity.setText(f"{op_i}%")
            self.sl_media_bright.setValue(br_i)
            self.lbl_media_bright.setText(f"{br_i:+d}%" if br_i != 0 else "0%")
            self.sl_media_contrast.setValue(ct_i)
            self.lbl_media_contrast.setText(f"{ct_i}%")
            self.sl_media_sat.setValue(st_i)
            self.lbl_media_sat.setText(f"{st_i}%")
        finally:
            for w in widgets:
                w.blockSignals(False)

    def _on_media_scale_changed(self, axis: str, val: float):
        if self._updating_inspector:
            return
        if self.chk_media_scale_lock.isChecked():
            other = self.sp_media_scale_y if axis == "x" else self.sp_media_scale_x
            other.blockSignals(True)
            other.setValue(val)
            other.blockSignals(False)
        self._on_media_overrides_edited()

    def _on_media_rot_spin_changed(self, val: float):
        if self._updating_inspector:
            return
        self.sl_media_rot.blockSignals(True)
        self.sl_media_rot.setValue(int(round(val)))
        self.sl_media_rot.blockSignals(False)
        self._on_media_overrides_edited()

    def _on_media_overrides_edited(self, *_args):
        if self._updating_inspector:
            return
        t_cue, t_lyr, t_name = self._resolve_active_media_override_target()
        if t_cue is None or not t_lyr:
            return
        op_i = self.sl_media_opacity.value()
        br_i = self.sl_media_bright.value()
        ct_i = self.sl_media_contrast.value()
        st_i = self.sl_media_sat.value()
        self.lbl_media_opacity.setText(f"{op_i}%")
        self.lbl_media_bright.setText(f"{br_i:+d}%" if br_i != 0 else "0%")
        self.lbl_media_contrast.setText(f"{ct_i}%")
        self.lbl_media_sat.setText(f"{st_i}%")

        ov = {
            "scale_x": float(self.sp_media_scale_x.value()),
            "scale_y": float(self.sp_media_scale_y.value()),
            "pos_x": float(self.sp_media_pos_x.value()),
            "pos_y": float(self.sp_media_pos_y.value()),
            "rotation": float(self.sp_media_rot.value()),
            "media_opacity": float(op_i),
            "brightness": round(br_i / 100.0, 3),
            "contrast": round(ct_i / 100.0, 3),
            "saturation": round(st_i / 100.0, 3),
        }
        t_cue.set_cell_media_overrides(t_lyr, ov)
        mod_tag = "  ✦ Modifié" if has_custom_media_overrides(ov) else ""
        short_l = t_lyr.split(":")[0].strip() if ":" in t_lyr else t_lyr
        self.lbl_media_ov_target.setText(f"🎬 {t_name} ({short_l}){mod_tag}")
        self.model.notify_cue_updated(t_cue)

    def _reset_current_media_overrides(self):
        t_cue, t_lyr, t_name = self._resolve_active_media_override_target()
        if t_cue is None or not t_lyr:
            return
        self.model.push_undo_state(f"Réinitialisation réglages média '{t_name}'")
        t_cue.reset_cell_media_overrides(t_lyr)
        self._load_media_overrides_into_inspector(t_cue)
        self.model.notify_cue_updated(t_cue)
        self.model.log(f"↺ Réglages locaux réinitialisés pour le média « {t_name} » ({t_lyr}).")

    def _move_current_cue_layer(self, delta: int):
        """Monte (delta < 0) ou descend (delta > 0) le Layer de la Cue sélectionnée dans la pile Z-order."""
        cue = self.model.current_cue()
        if not cue:
            return
        lyr = self.model.get_layer_by_name(cue.layer_name)
        if lyr is not None:
            self.model.move_layer_by_id(lyr.id, delta)
            self._refresh_video_zorder_and_occlusion(cue)

    def _refresh_video_zorder_and_occlusion(self, cue: Optional[Cue]):
        """Affiche clairement le rang Z-order (1er plan / Dessus <-> Fond / Dessous) et un avertissement
        discret si la map/surface risque d'être masquée sous un calque opaque plein écran supérieur."""
        if not hasattr(self, "lbl_video_zorder"):
            return
        if cue is None:
            self.lbl_video_zorder.setText("")
            self.lbl_video_occlusion.hide()
            if hasattr(self, "btn_video_layer_up"):
                self.btn_video_layer_up.setEnabled(False)
                self.btn_video_layer_down.setEnabled(False)
            return

        idx = self.model.get_layer_index(cue.layer_name)
        n = len(self.model.layers)
        lyr = self.model.layers[idx] if 0 <= idx < n else None
        if lyr is not None:
            if idx == 0:
                pos_txt = f"Plan 1/{n} • 1er plan (Dessus)"
            elif idx == n - 1:
                pos_txt = f"Plan {n}/{n} • Fond (Dessous)"
            else:
                pos_txt = f"Plan {idx + 1}/{n} (Intermédiaire)"
            self.lbl_video_zorder.setText(f"Empilement : {pos_txt}  →  {lyr.surface_name}")
            self.btn_video_layer_up.setEnabled(not lyr.locked and idx > 0)
            self.btn_video_layer_down.setEnabled(not lyr.locked and idx < n - 1)
            warn = self.model.get_layer_occlusion_warning(lyr.name, engine=self.engine)
            if warn:
                self.lbl_video_occlusion.setText(f"⚠ {warn}")
                self.lbl_video_occlusion.show()
            else:
                self.lbl_video_occlusion.hide()
        else:
            self.lbl_video_zorder.setText("")
            self.lbl_video_occlusion.hide()
            self.btn_video_layer_up.setEnabled(False)
            self.btn_video_layer_down.setEnabled(False)

    def _on_set_duration_infinite(self):
        """Bascule la durée de la Cue courante sur ∞ (0.00) ou focalise la saisie numérique si déjà sur ∞."""
        cue = self.model.current_cue()
        if cue is None or cue.is_chapter():
            return
        if self.sp_duration.value() > 0.0:
            self.sp_duration.setValue(0.0)
        else:
            self.sp_duration.setFocus()
            self.sp_duration.selectAll()

    def _on_general_edited(self, *args):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        old_was_chapter = cue.is_chapter()
        cue.name = self.ed_cue_name.text()
        new_fp = self.ed_general_file.text().strip()
        cue.file_path = new_fp
        cue.cue_type = self.cb_cue_type.currentText()
        new_is_chapter = cue.is_chapter()
        if old_was_chapter != new_is_chapter:
            self.model._renumber_cues()
            self._rebuild_cue_table()
        if new_fp and cue.cue_type in ("Vidéo", "Image"):
            if Cue.detect_media_type(new_fp) == "Image":
                cue.cue_type = "Image"
            if not any(Cue._layers_match(cue.layer_name, lyr.name) for lyr in self.model.layers):
                target_lyr = self.model.get_default_visual_layer(cue.layer_name)
                if target_lyr is not None:
                    cue.layer_name = target_lyr.name
            existing_cell = cue.get_cell_for_layer(cue.layer_name)
            existing_fp = str(existing_cell.get("file_path", "")).strip() if existing_cell else ""
            existing_mt = str(existing_cell.get("media_type", "")).strip() if existing_cell else ""
            if existing_fp != new_fp or existing_mt != cue.cue_type:
                cue.set_cell_for_layer(
                    cue.layer_name,
                    file_path=new_fp,
                    media_type=cue.cue_type,
                    opacity=cue.opacity,
                    loop=cue.loop,
                    hold_last_frame=cue.hold_last_frame,
                    blend_mode=cue.blend_mode or "Normal",
                )
        cue.next_action = self.cb_next_action.currentText()
        if cue.next_action == "Follow":
            cue.loop = False
            cue.hold_last_frame = False
            if isinstance(cue.layer_cells, dict):
                for cell in cue.layer_cells.values():
                    if isinstance(cell, dict):
                        cell["loop"] = False
                        cell["hold_last_frame"] = False
        cue.pre_wait = self.sp_pre_wait.value()
        cue.duration = self.sp_duration.value()
        cue.post_wait = self.sp_post_wait.value()
        cue.target_volume_db = self.sp_fade_target_db.value()
        if hasattr(self, "chk_fade_audio"):
            cue.fade_audio_enabled = self.chk_fade_audio.isChecked()
            self.sp_fade_target_db.setEnabled(cue.fade_audio_enabled)
            cue.fade_video_enabled = self.chk_fade_video.isChecked()
            self.sl_fade_target_opacity.setEnabled(cue.fade_video_enabled)
            cue.target_opacity = int(self.sl_fade_target_opacity.value())
            self.lbl_fade_opacity_val.setText(f"{cue.target_opacity}%")
            cue.fade_stop_target = self.chk_fade_stop_target.isChecked()
        cue.fade_curve = self.cb_gen_curve.currentText()
        target_num = self.cb_target_cue.currentData()
        if target_num:
            cue.target_cue_num = str(target_num)
            t_cue = self.model.get_cue_by_num(cue.target_cue_num)
            if t_cue:
                cue.target_cue_id = t_cue.id
        if cue.cue_type == "Macro" and hasattr(self, "cb_target_macro"):
            m_data = self.cb_target_macro.currentData()
            if isinstance(m_data, tuple):
                cue.macro_num = int(m_data[0] or 0)
                cue.macro_id = str(m_data[1] or "")
                m_obj = self.model.resolve_macro(macro_num=cue.macro_num, macro_id=cue.macro_id)
                if m_obj is not None:
                    cue.macro_num = int(m_obj.num)
                    cue.macro_id = str(m_obj.id)
        self.scurve_widget.set_curve_type(cue.fade_curve)
        self.model.notify_cue_updated(cue)

    def _on_cue_notes_edited(self):
        if self._updating_inspector or getattr(self, "_show_lock_active", False):
            return
        cue = self.model.current_cue()
        if not cue:
            return
        txt = self.ed_cue_notes.toPlainText()
        if cue.notes != txt:
            cue.notes = txt
            self.model.notify_cue_updated(cue)

    def _on_gen_volume_slider(self, val: int):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        db = val / 10.0
        cue.volume_db = db
        cue.current_volume_db = cue.effective_volume_db()
        self.lbl_gen_vol_val.setText(f"{db:.1f} dB")
        self._updating_inspector = True
        self.sl_audio_volume.setValue(val)
        self.lbl_audio_vol_db.setText(f"{db:.1f} dB")
        self._updating_inspector = False
        self.model.notify_cue_updated(cue)

    def _on_audio_volume_slider(self, val: int):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        db = val / 10.0
        cue.volume_db = db
        cue.current_volume_db = cue.effective_volume_db()
        self.lbl_audio_vol_db.setText(f"{db:.1f} dB")
        self._updating_inspector = True
        self.sl_gen_volume.setValue(val)
        self.lbl_gen_vol_val.setText(f"{db:.1f} dB")
        self._updating_inspector = False
        self.model.notify_cue_updated(cue)

    def _apply_clip_trim_db(self, trim_db: float):
        """Met à jour le Trim individuel (dB) de la Cue sélectionnée et synchronise tous les contrôles."""
        cue = self.model.current_cue()
        if not cue:
            return
        clamped = round(max(-24.0, min(12.0, float(trim_db))), 1)
        cue.trim_db = clamped
        cue.current_volume_db = cue.effective_volume_db()
        self._updating_inspector = True
        if hasattr(self, "sl_gen_trim_db"):
            self.sl_gen_trim_db.setValue(int(round(clamped * 10)))
        if hasattr(self, "sp_gen_trim_db"):
            self.sp_gen_trim_db.setValue(clamped)
        if hasattr(self, "sp_audio_trim_db"):
            self.sp_audio_trim_db.setValue(clamped)
        self._updating_inspector = False
        self.model.notify_cue_updated(cue)

    def _on_gen_trim_slider(self, val: int):
        if self._updating_inspector:
            return
        self._apply_clip_trim_db(val / 10.0)

    def _on_gen_trim_spin(self, val: float):
        if self._updating_inspector:
            return
        self._apply_clip_trim_db(val)

    def _on_audio_trim_spin(self, val: float):
        if self._updating_inspector:
            return
        self._apply_clip_trim_db(val)

    def _set_current_chapter_color(self, hex_color: str):
        if getattr(self, "_show_lock_active", False):
            return
        cue = self.model.current_cue()
        if not cue or not cue.is_chapter():
            return
        c = QColor(hex_color)
        if not c.isValid():
            return
        self.model.push_undo_state("Couleur Chapitre")
        cue.chapter_color = c.name()
        self.model.notify_cue_updated(cue)

    def _pick_custom_chapter_color(self):
        if getattr(self, "_show_lock_active", False):
            return
        cue = self.model.current_cue()
        if not cue or not cue.is_chapter():
            return
        init = QColor(str(getattr(cue, "chapter_color", "#2A4365") or "#2A4365"))
        chosen = QColorDialog.getColor(init, self, f"Couleur du chapitre — {cue.name}")
        if chosen.isValid():
            self._set_current_chapter_color(chosen.name())

    def _on_gen_crop_edited(self, *args):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue or cue.cue_type not in ("Audio", "Vidéo"):
            return
        start_s = self.sp_gen_crop_start.value()
        end_s = self.sp_gen_crop_end.value()
        if cue.media_duration > 0 and end_s > cue.media_duration:
            end_s = cue.media_duration
        if end_s <= start_s:
            end_s = start_s + 0.2
        cue.trim_start = round(start_s, 2)
        cue.trim_end = round(end_s, 2)
        cue.duration = max(0.1, round(cue.trim_end - cue.trim_start, 2))
        self._updating_inspector = True
        self.sp_duration.setValue(cue.duration)
        self.sp_trim_start.setValue(cue.trim_start)
        self.sp_trim_end.setValue(cue.trim_end)
        self.waveform_widget.trim_start = cue.trim_start
        self.waveform_widget.trim_end = cue.trim_end
        self.waveform_widget.update()
        self._updating_inspector = False
        self.model.notify_cue_updated(cue)

    def _reset_media_crop(self):
        cue = self.model.current_cue()
        if not cue or cue.cue_type not in ("Audio", "Vidéo"):
            return
        full_dur = cue.media_duration if cue.media_duration > 0 else self.waveform_widget.total_duration
        if full_dur <= 0:
            full_dur = max(1.0, cue.duration)
        cue.trim_start = 0.0
        cue.trim_end = round(full_dur, 2)
        cue.duration = cue.trim_end
        self.model.notify_cue_updated(cue)
        self.model.log(f"Crop réinitialisé sur la durée totale ({cue.duration:.2f}s) pour Cue {cue.num}")

    def _on_waveform_trim_dragged(self, start_s: float, end_s: float):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        cue.trim_start = start_s
        cue.trim_end = end_s
        if cue.cue_type in ("Audio", "Vidéo") and end_s > start_s:
            cue.duration = max(0.1, round(end_s - start_s, 2))
        self._updating_inspector = True
        self.sp_duration.setValue(cue.duration)
        self.sp_gen_crop_start.setValue(start_s)
        self.sp_gen_crop_end.setValue(end_s)
        self.sp_trim_start.setValue(start_s)
        self.sp_trim_end.setValue(end_s)
        self._updating_inspector = False
        self.model.notify_cue_updated(cue)

    def _on_fade_in_spin_edited(self, val: float):
        """Modifie le Fade-In de la Cue sélectionnée (et met automatiquement à jour le Fade-Out de la Cue précédente si >= Cue 2)."""
        if self._updating_inspector:
            return
        idx = self.model.selected_index
        if 0 <= idx < len(self.model.cues):
            self.model.set_cue_fade_in(idx, val)

    def _on_fade_out_spin_edited(self, val: float):
        """Modifie le Fade-Out indépendant de la Cue sélectionnée (et met automatiquement à jour le Fade-In affiché sur la Cue suivante)."""
        if self._updating_inspector:
            return
        idx = self.model.selected_index
        if 0 <= idx < len(self.model.cues):
            self.model.set_cue_fade_out(idx, val)

    def _on_audio_tab_edited(self, *args):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        cue.trim_start = self.sp_trim_start.value()
        cue.trim_end = self.sp_trim_end.value()
        if cue.cue_type in ("Audio", "Vidéo") and cue.trim_end > cue.trim_start:
            cue.duration = max(0.1, round(cue.trim_end - cue.trim_start, 2))
        cue.audio_device = self.cb_audio_device.currentText()
        if hasattr(self, "chk_audio_loop"):
            cue.loop = self.chk_audio_loop.isChecked()
            if cue.loop and cue.next_action == "Follow":
                cue.next_action = "Stop"
        self._updating_inspector = True
        self.sp_duration.setValue(cue.duration)
        self.sp_gen_crop_start.setValue(cue.trim_start)
        self.sp_gen_crop_end.setValue(cue.trim_end)
        self._updating_inspector = False
        self.waveform_widget.trim_start = cue.trim_start
        self.waveform_widget.trim_end = cue.trim_end
        self.waveform_widget.update()
        self.model.notify_cue_updated(cue)

    def _on_video_tab_edited(self, *args):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        old_layer = cue.layer_name
        new_fp = self.ed_video_file.text().strip()
        new_layer = self.cb_video_layer.currentText()
        cue.file_path = new_fp
        cue.layer_name = new_layer
        cue.blend_mode = self.cb_blend_mode.currentText()
        cue.opacity = self.sl_video_opacity.value()
        self.lbl_video_opacity.setText(f"{cue.opacity}%")
        cue.loop = self.chk_video_loop.isChecked()
        cue.hold_last_frame = self.chk_hold_frame.isChecked()
        if cue.loop and cue.next_action == "Follow":
            cue.next_action = "Stop"
        if new_fp and Cue.detect_media_type(new_fp) == "Image" and cue.cue_type == "Vidéo":
            cue.cue_type = "Image"
        if cue.cue_type in ("Vidéo", "Image") and cue.file_path:
            if old_layer and new_layer and not Cue._layers_match(old_layer, new_layer):
                old_cell = cue.get_cell_for_layer(old_layer)
                if old_cell and os.path.normcase(os.path.normpath(str(old_cell.get("file_path", "")))) == os.path.normcase(os.path.normpath(cue.file_path)):
                    for k in list((cue.layer_cells or {}).keys()):
                        if Cue._layers_match(k, old_layer):
                            cue.layer_cells.pop(k, None)
            cue.set_cell_for_layer(
                cue.layer_name,
                file_path=cue.file_path,
                media_type=cue.cue_type,
                opacity=cue.opacity,
                loop=cue.loop,
                hold_last_frame=cue.hold_last_frame,
                blend_mode=cue.blend_mode,
            )
        self.model.notify_cue_updated(cue)

    def _refresh_midi_out_devices_combo(self):
        if not hasattr(self, "cb_midi_out_device"):
            return
        prev = self.cb_midi_out_device.currentText()
        self.cb_midi_out_device.blockSignals(True)
        self.cb_midi_out_device.clear()
        self.cb_midi_out_device.addItem("(Par défaut)")
        for _idx, name in MidiOutputEngine.list_output_devices():
            if self.cb_midi_out_device.findText(name) < 0:
                self.cb_midi_out_device.addItem(name)
        if prev and self.cb_midi_out_device.findText(prev) >= 0:
            self.cb_midi_out_device.setCurrentText(prev)
        self.cb_midi_out_device.blockSignals(False)

    def _on_network_tab_edited(self, *args):
        if self._updating_inspector:
            return
        cue = self.model.current_cue()
        if not cue:
            return
        cue.osc_ip = self.ed_osc_ip.text()
        cue.osc_port = self.sp_osc_port.value()
        cue.osc_address = self.ed_osc_address.text()
        cue.artnet_universe = self.sp_artnet_univ.value()
        cue.artnet_channel = self.sp_artnet_chan.value()
        cue.artnet_value = self.sp_artnet_val.value()
        if hasattr(self, "chk_artnet_fade"):
            cue.artnet_fade_enabled = self.chk_artnet_fade.isChecked()
        if hasattr(self, "chk_send_osc_on_trigger") and cue.cue_type not in ("OSC", "OSC/Art-Net"):
            cue.send_osc_on_trigger = self.chk_send_osc_on_trigger.isChecked()
        if hasattr(self, "chk_send_artnet_on_trigger") and cue.cue_type not in ("OSC", "OSC/Art-Net"):
            cue.send_artnet_on_trigger = self.chk_send_artnet_on_trigger.isChecked()
        if hasattr(self, "chk_send_midi_on_trigger"):
            cue.send_midi_on_trigger = self.chk_send_midi_on_trigger.isChecked()
            dev_txt = self.cb_midi_out_device.currentText().strip()
            cue.midi_out_device = "" if dev_txt == "(Par défaut)" else dev_txt
            cue.midi_out_type = self.cb_midi_out_type.currentText()
            cue.midi_out_channel = self.sp_midi_out_chan.value()
            cue.midi_out_number = self.sp_midi_out_num.value()
            cue.midi_out_value = self.sp_midi_out_val.value()
            self.sp_midi_out_val.setEnabled(cue.midi_out_type != "PC")
        self.lbl_artnet_badge.setText(f"Art-Net : Univ {cue.artnet_universe} ●")
        self.model.notify_cue_updated(cue)

    # --------------------------------------------------------------------------
    # ACTIONS UTILISATEUR (FICHIERS, DRAG & DROP, OSC, SUPPRESSION, RECHERCHE)
    # --------------------------------------------------------------------------
    def _add_cue_and_optional_browse(self, cue_type: str):
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : ajout de Cue bloqué.")
            return
        new_cue = self.model.add_cue(cue_type)
        if cue_type in ("Audio", "Vidéo", "Image"):
            self._browse_media_file()

    def _add_black_backdrop_cue(self):
        """Insère rapidement une Cue Image pointant vers un fond noir #000000 avec un fondu d'entrée doux."""
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : ajout de Cue Fond / Noir bloqué.")
            return
        try:
            black_path = ensure_black_background_file(self.model)
        except Exception as exc:
            QMessageBox.critical(self, "Erreur Fond Noir", f"Impossible de générer le fond noir :\n{exc}")
            return

        new_cue = self.model.add_cue("Image")
        default_fade = round(max(0.0, float(getattr(self.model.settings, "default_cue_fade_duration", 0.0))), 2)
        fade_sec = default_fade if default_fade > 0.0 else 1.5

        new_cue.name = "Noir / Fond"
        new_cue.file_path = black_path
        new_cue.duration = 0.0
        new_cue.blend_mode = "Normal"
        new_cue.opacity = 100
        new_cue.fade_in_duration = fade_sec
        new_cue.fade_out_duration = fade_sec
        new_cue.set_cell_for_layer(
            new_cue.layer_name,
            file_path=black_path,
            media_type="Image",
            name="Noir / Fond",
            opacity=100,
            loop=False,
            hold_last_frame=True,
            blend_mode="Normal",
        )
        idx = self.model.get_index_of_cue(new_cue)
        if idx >= 0:
            self.model.set_cue_fade_in(idx, fade_sec)
        self.engine.preload_cue(new_cue)
        self.model.notify_cue_updated(new_cue)
        self.model.log(f"⬛ Cue Fond / Noir ajoutée : Cue {new_cue.num} (Fade-In {fade_sec:.1f} s)")
        self.cue_table.setFocus()

    def _assign_media_file_to_cue(self, cue: Cue, fpath: str):
        fpath = os.path.normpath(os.path.abspath(fpath))
        self._last_browse_dir = os.path.dirname(fpath)
        ext = os.path.splitext(fpath)[1].lower()
        video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".wmv"}
        audio_exts = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".wma"}
        image_exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".tif", ".tiff"}

        if ext in video_exts:
            cue.cue_type = "Vidéo"
        elif ext in audio_exts:
            cue.cue_type = "Audio"
        elif ext in image_exts:
            cue.cue_type = "Image"
            cue.duration = 0.0  # Chrono montant illimité dès le GO

        cue.file_path = fpath
        cue.trim_start = 0.0
        cue.trim_end = 0.0
        base_title = os.path.splitext(os.path.basename(fpath))[0]
        if cue.name.startswith("Nouvelle Cue") or cue.name in ("Ambiance Salle", "Ouverture Cyclo"):
            cue.name = base_title
        if cue.cue_type in ("Vidéo", "Image"):
            # Garantir automatiquement un Layer & une Surface valides et visibles par défaut
            target_lyr = self.model.get_default_visual_layer(cue.layer_name)
            if target_lyr is not None:
                cue.layer_name = target_lyr.name
            if int(cue.opacity or 0) <= 0:
                cue.opacity = 100
            if cue.cue_type == "Image":
                if not cue.blend_mode or cue.blend_mode == "Add (Superposition)":
                    cue.blend_mode = "Normal"
                cue.loop = False
                cue.hold_last_frame = True
            cue.set_cell_for_layer(
                cue.layer_name,
                file_path=fpath,
                media_type=cue.cue_type,
                opacity=cue.opacity,
                loop=cue.loop,
                hold_last_frame=cue.hold_last_frame,
                blend_mode=cue.blend_mode or "Normal",
            )
        self.model.add_to_media_bin(fpath)

        self.engine.preload_cue(cue)
        self.model.notify_cue_updated(cue)
        self.model.log(f"Média chargé sur Cue {cue.num} [{cue.cue_type}] ({cue.layer_name if cue.cue_type in ('Vidéo', 'Image') else 'Audio'}) : {os.path.basename(fpath)}")

    def _browse_media_file(self):
        cue = self.model.current_cue()
        if not cue or cue.is_chapter():
            cue = self.model.add_cue("Audio")
        was_missing = cue.has_missing_media()
        file_filter = (
            "Tous les Médias Spectacle (*.wav *.mp3 *.ogg *.flac *.m4a *.aac *.mp4 *.mov *.avi *.mkv *.webm *.jpg *.jpeg *.png *.bmp *.webp *.gif);;"
            "Fichiers Audio (*.wav *.mp3 *.ogg *.flac *.m4a *.aac);;"
            "Fichiers Vidéo (*.mp4 *.mov *.avi *.mkv *.webm);;"
            "Fichiers Image (*.jpg *.jpeg *.png *.bmp *.webp *.gif);;"
            "Tous les fichiers (*.*)"
        )
        start_dir = self._last_browse_dir if os.path.exists(self._last_browse_dir) else self.base_dir
        fpath, _ = QFileDialog.getOpenFileName(self, "Sélectionner un fichier Audio, Vidéo ou Image", start_dir, file_filter)
        if fpath:
            self._assign_media_file_to_cue(cue, fpath)
            # Re-link par lot automatique si l'utilisateur vient de relocaliser un média manquant (Offline)
            if was_missing and os.path.isfile(fpath):
                chosen_dir = os.path.dirname(os.path.abspath(fpath))
                extra_relinked = self.model.auto_relink_offline_in_folder(chosen_dir, push_undo=False)
                if extra_relinked > 0:
                    QMessageBox.information(
                        self,
                        "Re-link par lot effectué",
                        f"Le média '{os.path.basename(fpath)}' a été reconnecté.\n\n"
                        f"🔗 {extra_relinked} autre(s) média(s) manquant(s) du projet ont également été retrouvés "
                        f"et reconnectés automatiquement dans le même dossier !",
                    )
        self.cue_table.setFocus()

    def dragEnterEvent(self, event):
        if getattr(self, "_show_lock_active", False):
            event.ignore()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        if getattr(self, "_show_lock_active", False):
            event.ignore()
            return
        urls = event.mimeData().urls()
        for idx, url in enumerate(urls):
            fpath = url.toLocalFile()
            if fpath and os.path.isfile(fpath):
                if idx == 0 and self.model.current_cue() is not None:
                    cue = self.model.current_cue()
                else:
                    ext = os.path.splitext(fpath)[1].lower()
                    if ext in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
                        ctype = "Vidéo"
                    elif ext in {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif"}:
                        ctype = "Image"
                    else:
                        ctype = "Audio"
                    cue = self.model.add_cue(ctype)
                self._assign_media_file_to_cue(cue, fpath)
        event.acceptProposedAction()

    def _delete_selected_cue(self):
        if getattr(self, "_show_lock_active", False):
            self.model.log("🔒 Show Lock actif : suppression de Cue bloquée.")
            return
        if 0 <= self.model.selected_index < len(self.model.cues):
            self.model.remove_cue(self.model.selected_index)

    def _filter_cue_table(self, query: str):
        q = query.strip().lower()
        for row, cue in enumerate(self.model.cues):
            match = (
                not q
                or q in cue.name.lower()
                or q in str(cue.num).lower()
                or q in cue.display_type().lower()
                or q in cue.display_target().lower()
                or q in (getattr(cue, "notes", "") or "").lower()
            )
            self.cue_table.setRowHidden(row, not match)

    def _test_send_osc(self):
        cue = self.model.current_cue()
        if cue is not None:
            for s in cue.get_effective_network_sends():
                if s.get("protocol") == "OSC":
                    self._test_single_network_send(s)
                    return
            self._test_single_network_send(Cue.make_network_send("OSC", ip=cue.osc_ip, port=cue.osc_port, address=cue.osc_address))

    def _test_send_artnet_dmx(self):
        cue = self.model.current_cue()
        if cue is not None:
            for s in cue.get_effective_network_sends():
                if s.get("protocol") == "Art-Net":
                    self._test_single_network_send(s)
                    return
            self._test_single_network_send(Cue.make_network_send(
                "Art-Net", ip=cue.osc_ip, universe=cue.artnet_universe, channel=cue.artnet_channel, value=cue.artnet_value
            ))

    def _test_send_midi(self):
        cue = self.model.current_cue()
        if cue is not None:
            for s in cue.get_effective_network_sends():
                if s.get("protocol") == "MIDI":
                    self._test_single_network_send(s)
                    return
            self._test_single_network_send(Cue.make_network_send(
                "MIDI", device=cue.midi_out_device, msg_type=cue.midi_out_type,
                channel=cue.midi_out_channel, number=cue.midi_out_number, value=cue.midi_out_value
            ))

    # --------------------------------------------------------------------------
    # GO TO CUE (CTRL+G & SAISIE NUMÉRIQUE DIRECTE), PLANIFICATEUR & EXPORT CONDUCTEUR
    # --------------------------------------------------------------------------
    def _jump_to_cue_index(self, idx: int, trigger_go: bool = False):
        """Positionne immédiatement la sélection et le curseur Standby sur la Cue jouable `idx`,
        pré-charge ses médias en arrière-plan, et déclenche GO si `trigger_go=True`."""
        if not (0 <= idx < len(self.model.cues)):
            return
        cue = self.model.cues[idx]
        if not cue.is_playable():
            nxt = self.model.find_next_playable_index(idx, inclusive=False)
            if nxt < 0:
                return
            idx = nxt
            cue = self.model.cues[idx]
        self.model.select_cue(idx)
        it = self.cue_table.item(idx, 0)
        if it is not None:
            self.cue_table.scrollToItem(it, QAbstractItemView.ScrollHint.PositionAtCenter)
        self.engine.preload_cue(cue)
        self.engine._emit_next_cue_label()
        self.model.log(f"🎯 Go To Cue -> Cue {cue.num} ({cue.name}) prête en Standby")
        if trigger_go:
            self.engine.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)

    def open_goto_cue_dialog(self):
        """Ouvre le dialogue Go To Cue (Ctrl+G) — fonctionne aussi en mode Show Lock."""
        self._cancel_quick_goto()
        dlg = GoToCueDialog(self.model, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and 0 <= dlg.selected_cue_index < len(self.model.cues):
            self._jump_to_cue_index(dlg.selected_cue_index, trigger_go=dlg.trigger_immediately)
        self.cue_table.setFocus()

    # --------------------------------------------------------------------------
    # LIGNE DE COMMANDE (COMMAND LINE), KEYPAD PUPITRE LUMIÈRE & OSC /qstack/cmd
    # --------------------------------------------------------------------------
    def _ensure_lighting_keypad(self) -> LightingKeypadDialog:
        if self._keypad_dialog is None:
            kp = LightingKeypadDialog(self)
            kp.setWindowIcon(self.app_icon)
            kp.sig_key_token.connect(
                lambda tok, is_num, fa: self.command_line_bar.insert_token(tok, is_digit_or_dot=is_num, focus_after=fa)
            )
            kp.sig_backspace.connect(self.command_line_bar.backspace)
            kp.sig_clear.connect(self.command_line_bar.clear_line)
            kp.sig_enter.connect(self.command_line_bar.submit)
            kp.sig_go_pressed.connect(self._on_keypad_go_pressed)
            kp.sig_visibility_changed.connect(self._on_keypad_visibility_changed)
            kp.set_show_lock_state(bool(getattr(self, "_show_lock_active", False)))
            kp.sync_command_text(self.command_line_bar.current_text())
            self._keypad_dialog = kp
        return self._keypad_dialog

    def toggle_lighting_keypad(self):
        """Affiche ou masque le clavier virtuel style pupitre lumière (Ctrl+K / bouton Keypad)."""
        kp = self._ensure_lighting_keypad()
        if kp.isVisible():
            kp.hide()
        else:
            kp.set_show_lock_state(bool(getattr(self, "_show_lock_active", False)))
            kp.sync_command_text(self.command_line_bar.current_text())
            kp.show()
            kp.raise_()

    def _on_keypad_visibility_changed(self, visible: bool):
        if hasattr(self, "btn_top_keypad") and self.btn_top_keypad is not None:
            self.btn_top_keypad.blockSignals(True)
            self.btn_top_keypad.setChecked(bool(visible))
            self.btn_top_keypad.blockSignals(False)
        if hasattr(self, "command_line_bar") and self.command_line_bar is not None:
            self.command_line_bar.set_keypad_checked(bool(visible))

    def _on_command_line_text_sync(self, text: str):
        if getattr(self, "_keypad_dialog", None) is not None:
            self._keypad_dialog.sync_command_text(text)

    def _on_keypad_go_pressed(self):
        """Sur le Keypad : si une commande est en cours (ex. 'GoTo Cue 10'), ajoute 'Go' et exécute ;
        sinon déclenche immédiatement le GO global."""
        cur = self.command_line_bar.current_text().strip()
        if cur:
            if not cur.lower().endswith(" go"):
                cur = f"{cur} go"
            self.execute_command_line(cur, source="Keypad")
        else:
            self.engine.trigger_go()

    def execute_command_line(self, raw_cmd: str, source: str = ""):
        """Passe une commande texte (saisie clavier, Keypad ou OSC /qstack/cmd) dans le parseur de syntaxe lumière,
        applique Show Lock et met à jour le retour visuel vert/rouge dans la barre de commande et le Keypad."""
        def _rebuild_all():
            self._rebuild_cue_table()
            if hasattr(self, "dashboard_widget") and self.dashboard_widget is not None:
                self.dashboard_widget.refresh_matrix()
            self._load_cue_into_inspector(self.model.current_cue())

        prev_suppress = getattr(self, "_suppress_learn_side_effects", False)
        self._suppress_learn_side_effects = True
        try:
            res = execute_parsed_command(
                raw_cmd,
                self.model,
                show_lock_active=bool(getattr(self, "_show_lock_active", False)),
                on_go_global=self.engine.trigger_go,
                on_jump_to_cue=self._jump_to_cue_index,
                on_rebuild_views=_rebuild_all,
                on_run_macro=lambda m_num: self.run_macro_by_number(m_num, source=source or "CMD"),
                on_pause=self.engine.trigger_pause_toggle,
                on_stop=self.engine.trigger_stop_all,
                on_panic=self.engine.trigger_panic,
                on_blackout=self.engine.force_blackout_screen,
            )
        finally:
            self._suppress_learn_side_effects = prev_suppress
        if res.status == "empty":
            return
        if res.ok and source != "Macro":
            self._learn_record_step({"type": "command", "command": raw_cmd.strip()})
        if hasattr(self, "command_line_bar") and self.command_line_bar is not None:
            self.command_line_bar.show_result(res, echo_cmd=raw_cmd, source=source)
        if getattr(self, "_keypad_dialog", None) is not None:
            self._keypad_dialog.show_result(res)
        if not res.ok:
            prefix = "OSC /qstack/cmd" if source == "OSC" else "CMD"
            self.model.log(f"⚠ {prefix} ({raw_cmd}) : {res.message}")
        if res.ok and not source:
            self.cue_table.setFocus()
        return res

    # --------------------------------------------------------------------------
    # SYSTÈME DE MACROS (CONSOLE LUMIÈRE EOS / GRANDMA2) & MODE LEARN
    # --------------------------------------------------------------------------
    def _populate_inspector_macro_combo(self, cue: Optional[Cue]):
        if not hasattr(self, "cb_target_macro"):
            return
        self.cb_target_macro.blockSignals(True)
        self.cb_target_macro.clear()
        if not self.model.macros:
            self.cb_target_macro.addItem("(Aucune Macro — cliquez sur ⚡ Éditer)", (0, ""))
        else:
            self.cb_target_macro.addItem("(Sélectionner une Macro…)", (0, ""))
            sel_idx = 0
            c_id = str(getattr(cue, "macro_id", "") or "") if cue else ""
            c_num = int(getattr(cue, "macro_num", 0) or 0) if cue else 0
            for idx, m in enumerate(self.model.macros, start=1):
                self.cb_target_macro.addItem(f"Macro #{m.num} — {m.name} ({len(m.steps)} étape(s))", (int(m.num), m.id))
                if (c_id and m.id == c_id) or (not c_id and c_num > 0 and int(m.num) == c_num):
                    sel_idx = idx
            self.cb_target_macro.setCurrentIndex(sel_idx)
        self.cb_target_macro.blockSignals(False)

    def _on_macros_library_changed(self):
        """Rafraîchit les lignes de type Macro dans la Cue List et le sélecteur dans l'Inspecteur."""
        for row, cue in enumerate(self.model.cues):
            if cue.cue_type == "Macro" and row < self.cue_table.rowCount():
                self._populate_table_row(row, cue)
        cur = self.model.current_cue()
        if cur is not None and cur.cue_type == "Macro":
            self._populate_inspector_macro_combo(cur)
        self._refresh_show_note_banner()

    def open_macro_editor_dialog(self):
        """Ouvre (ou remet au premier plan) l'Éditeur de Macros non bloquant (Ctrl+M)."""
        if self._macro_editor_dialog is None:
            dlg = MacroEditorDialog(
                self.model,
                list_midi_out_devices=lambda: [name for _idx, name in MidiOutputEngine.list_output_devices()],
                parent=self,
            )
            dlg.setWindowIcon(self.app_icon)
            dlg.sig_run_macro.connect(lambda m_num, m_id: self.macro_runner.run_macro(macro_num=m_num, macro_id=m_id, source="Éditeur"))
            dlg.sig_stop_macros.connect(self.macro_runner.stop_all)
            dlg.sig_learning_changed.connect(self._on_macro_learning_changed)
            self._macro_editor_dialog = dlg
        self._macro_editor_dialog.show()
        self._macro_editor_dialog.raise_()
        self._macro_editor_dialog.activateWindow()

    def run_macro_by_number(self, macro_num: int, source: str = "UI") -> Tuple[bool, str]:
        return self.macro_runner.run_macro(macro_num=int(macro_num), macro_id="", source=source)

    def _on_engine_run_macro_requested(self, macro_num: int, macro_id: str, source: str):
        self.macro_runner.run_macro(macro_num=macro_num, macro_id=macro_id, source=source)

    def _on_engine_panic_state(self, state: str):
        if state in ("FADE_OUT", "HARD_CUT"):
            self.macro_runner.stop_all()
        self._refresh_show_note_banner(force=True)

    # --- Exécuteurs atomiques appelés par MacroRunner ---
    def _macro_exec_command(self, cmd_str: str) -> Tuple[bool, str]:
        res = self.execute_command_line(cmd_str, source="Macro")
        if res is None:
            return False, "Commande vide"
        return bool(res.ok), str(res.message)

    def _macro_exec_layer_visible(self, layer_name: str, state: str) -> str:
        lyr = self.model.get_layer_by_name(layer_name)
        if lyr is None and self.model.layers:
            lyr = self.model.layers[0]
        if lyr is None:
            return f"Layer '{layer_name}' introuvable."
        if state == "on":
            lyr.visible = True
        elif state == "off":
            lyr.visible = False
        else:
            lyr.visible = not bool(lyr.visible)
        self.model.notify_layers_changed()
        return f"{lyr.name} → {'Visible (ON)' if lyr.visible else 'Masqué (OFF)'}"

    def _macro_exec_layer_opacity(self, layer_name: str, opacity: int) -> str:
        lyr = self.model.get_layer_by_name(layer_name)
        if lyr is None and self.model.layers:
            lyr = self.model.layers[0]
        if lyr is None:
            return f"Layer '{layer_name}' introuvable."
        lyr.opacity = max(0, min(100, int(opacity)))
        self.model.notify_layers_changed()
        return f"{lyr.name} → Opacité {lyr.opacity}%"

    def _macro_exec_mire(self, state: str) -> str:
        if not self.model.surfaces:
            return "Aucune surface de projection."
        currently_on = any(bool(s.show_grid or s.show_calibration) for s in self.model.surfaces)
        target_on = True if state == "on" else (False if state == "off" else (not currently_on))
        for s in self.model.surfaces:
            s.show_grid = target_on
            s.show_calibration = target_on
        self.model.notify_surfaces_changed()
        return f"Mire de cadrage/calibration → {'ACTIVÉE' if target_on else 'COUPÉE'}"

    def _macro_exec_freeze(self, state: str) -> str:
        if state == "on":
            self.engine.set_video_freeze(True)
        elif state == "off":
            self.engine.set_video_freeze(False)
        else:
            self.engine.toggle_video_freeze()
        return f"Freeze vidéo → {'ACTIF' if self.engine.is_video_frozen() else 'INACTIF'}"

    def _macro_exec_blackout(self, state: str) -> str:
        if state == "on":
            self.engine.set_blackout_screen(True)
        elif state == "off":
            self.engine.set_blackout_screen(False)
        else:
            self.engine.force_blackout_screen()
        return f"Blackout → {'ACTIF' if self.engine.is_blackout_active() else 'INACTIF'}"

    def _macro_exec_show_lock(self, state: str) -> str:
        cur = bool(getattr(self, "_show_lock_active", False))
        target = True if state == "on" else (False if state == "off" else (not cur))
        self.set_show_lock(target)
        return f"Show Lock → {'VERROUILLÉ' if target else 'DÉVERROUILLÉ'}"

    def _macro_exec_osc(self, ip: str, port: int, address: str, value: str) -> str:
        parsed_val: Any = 1
        if value != "":
            try:
                parsed_val = float(value) if "." in value else int(value)
            except ValueError:
                parsed_val = value
        ok = self.network.send_osc_message(ip, port, address, parsed_val)
        return f"OSC {address} → {ip}:{port}" if ok else f"Erreur OSC → {ip}:{port}"

    def _macro_exec_artnet(self, ip: str, universe: int, channel: int, value: int) -> str:
        ok = self.network.send_artnet_dmx(ip, universe, channel, value)
        return f"Art-Net U{universe} Ch{channel}={value} → {ip}" if ok else f"Erreur Art-Net → {ip}"

    def _macro_exec_midi(self, device: str, msg_type: str, channel: int, number: int, value: int) -> str:
        ok = self.network.send_midi_message(device, msg_type, channel, number, value)
        return f"MIDI {msg_type} #{number} Ch{channel} Val {value}" if ok else "MIDI Out indisponible"

    # --- Mode Enregistrer (Learn) : capture automatique des actions live ---
    def _on_escape_fullscreen_guard(self) -> bool:
        """Quitte le plein écran si une sortie vidéo recouvre l'écran de la fenêtre principale (ou en mono-écran),
        et rend immédiatement le focus à MainWindow. Ne touche jamais les sorties sur écran externe dédié."""
        if self.engine is not None and self.engine.exit_fullscreen_on_main_screen():
            try:
                self.raise_()
                self.activateWindow()
            except Exception:
                pass
            return True
        return False

    def _trigger_go_with_learn(self):
        self._learn_record_step({"type": "command", "command": "go"})
        prev = getattr(self, "_suppress_learn_side_effects", False)
        self._suppress_learn_side_effects = True
        try:
            self.engine.trigger_go()
        finally:
            self._suppress_learn_side_effects = prev

    def _trigger_pause_with_learn(self):
        self._learn_record_step({"type": "command", "command": "pause"})
        prev = getattr(self, "_suppress_learn_side_effects", False)
        self._suppress_learn_side_effects = True
        try:
            self.engine.trigger_pause_toggle()
        finally:
            self._suppress_learn_side_effects = prev

    def _trigger_panic_with_learn(self):
        self._learn_record_step({"type": "command", "command": "panic"})
        prev = getattr(self, "_suppress_learn_side_effects", False)
        self._suppress_learn_side_effects = True
        try:
            self.engine.trigger_panic()
        finally:
            self._suppress_learn_side_effects = prev

    def _is_macro_learning(self) -> bool:
        dlg = getattr(self, "_macro_editor_dialog", None)
        return bool(
            dlg is not None
            and dlg.is_learning()
            and not self.macro_runner.is_executing()
        )

    def _learn_record_step(self, step: Dict[str, Any]):
        if self._is_macro_learning():
            self._macro_editor_dialog.record_action_step(step)

    def _on_macro_learning_changed(self, active: bool, macro_num: int):
        if active:
            self._learn_layers_snapshot = {
                l.id: (bool(l.visible), int(l.opacity)) for l in self.model.layers
            }
            self._learn_surfaces_mire = any(bool(s.show_grid or s.show_calibration) for s in self.model.surfaces)
            if hasattr(self, "btn_top_macros"):
                self.btn_top_macros.setText(f"● REC M#{macro_num}")
                self.btn_top_macros.setStyleSheet("""
                    QPushButton {
                        background-color: #7F1D1D;
                        color: #FFF5F5;
                        border: 1px solid #FEB2B2;
                        border-radius: 8px;
                        padding: 2px 9px;
                        font-size: 10px;
                        font-weight: 700;
                    }
                    QPushButton:hover { background-color: #991B1B; }
                """)
        else:
            if hasattr(self, "btn_top_macros"):
                self.btn_top_macros.setText("⚡ Macros")
                self.btn_top_macros.setStyleSheet("""
                    QPushButton {
                        background-color: #2B253A;
                        color: #FAF5FF;
                        border: 1px solid rgba(214, 188, 250, 0.35);
                        border-radius: 8px;
                        padding: 2px 9px;
                        font-size: 10px;
                        font-weight: 700;
                    }
                    QPushButton:hover {
                        background-color: #3C3254;
                        color: #FFFFFF;
                        border-color: #D6BCFA;
                    }
                """)

    def _on_learn_layers_changed(self):
        if not self._is_macro_learning() or getattr(self, "_suppress_learn_side_effects", False):
            return
        for lyr in self.model.layers:
            prev = self._learn_layers_snapshot.get(lyr.id)
            cur = (bool(lyr.visible), int(lyr.opacity))
            if prev is not None:
                if prev[0] != cur[0]:
                    self._learn_record_step({
                        "type": "layer_visible",
                        "layer_name": lyr.name,
                        "state": "on" if cur[0] else "off",
                    })
                if prev[1] != cur[1]:
                    self._learn_record_step({
                        "type": "layer_opacity",
                        "layer_name": lyr.name,
                        "opacity": cur[1],
                    })
            self._learn_layers_snapshot[lyr.id] = cur

    def _on_learn_surfaces_changed(self):
        if not self._is_macro_learning() or getattr(self, "_suppress_learn_side_effects", False):
            return
        cur_mire = any(bool(s.show_grid or s.show_calibration) for s in self.model.surfaces)
        if cur_mire != self._learn_surfaces_mire:
            self._learn_surfaces_mire = cur_mire
            self._learn_record_step({"type": "mire", "state": "on" if cur_mire else "off"})

    def _on_learn_blackout_changed(self, active: bool):
        if self._is_macro_learning() and not getattr(self, "_suppress_learn_side_effects", False):
            self._learn_record_step({"type": "blackout", "state": "on" if active else "off"})

    def _on_learn_freeze_changed(self, active: bool):
        if self._is_macro_learning() and not getattr(self, "_suppress_learn_side_effects", False):
            self._learn_record_step({"type": "freeze", "state": "on" if active else "off"})

    def _on_quick_goto_digit(self, digit: str):
        if len(self._quick_goto_buffer) >= 5:
            return
        self._quick_goto_buffer += str(digit)
        self.key_filter.quick_goto_buffer_active = True
        self._quick_goto_timer.start()
        idx = self.model.find_cue_index_by_num(self._quick_goto_buffer)
        if 0 <= idx < len(self.model.cues):
            c = self.model.cues[idx]
            self.lbl_next_cue.setText(f"🎯 GO TO : {self._quick_goto_buffer} ({c.name}) ↵")
        else:
            self.lbl_next_cue.setText(f"🎯 GO TO : {self._quick_goto_buffer} (introuvable) ↵")
        self.lbl_next_cue.setStyleSheet("""
            background-color: #1E3A5F;
            color: #FDE68A;
            border: 1px solid #FBD38D;
            border-radius: 7px;
            padding: 1px 8px;
        """)

    def _on_quick_goto_backspace(self):
        if not self._quick_goto_buffer:
            self._cancel_quick_goto()
            return
        self._quick_goto_buffer = self._quick_goto_buffer[:-1]
        if not self._quick_goto_buffer:
            self._cancel_quick_goto()
            return
        self._quick_goto_timer.start()
        idx = self.model.find_cue_index_by_num(self._quick_goto_buffer)
        if 0 <= idx < len(self.model.cues):
            self.lbl_next_cue.setText(f"🎯 GO TO : {self._quick_goto_buffer} ({self.model.cues[idx].name}) ↵")
        else:
            self.lbl_next_cue.setText(f"🎯 GO TO : {self._quick_goto_buffer} ↵")

    def _commit_quick_goto(self):
        buf = self._quick_goto_buffer.strip()
        self._cancel_quick_goto()
        if not buf:
            return
        idx = self.model.find_cue_index_by_num(buf)
        if 0 <= idx < len(self.model.cues):
            self._jump_to_cue_index(idx, trigger_go=False)
        else:
            self.model.log(f"🎯 Go To Cue : aucune Cue jouable n° « {buf} ».")

    def _cancel_quick_goto(self):
        self._quick_goto_buffer = ""
        if hasattr(self, "key_filter"):
            self.key_filter.quick_goto_buffer_active = False
        self._quick_goto_timer.stop()
        if hasattr(self, "lbl_next_cue"):
            self.lbl_next_cue.setStyleSheet("""
                background-color: #1B1D23;
                color: #90CDF4;
                border: 1px solid rgba(144, 205, 244, 0.30);
                border-radius: 7px;
                padding: 1px 8px;
            """)
            self.engine._emit_next_cue_label()

    def _refresh_clock_scheduler_badge(self):
        """Indique discrètement sur le bloc Horloge si le Planificateur horaire est armé."""
        if not hasattr(self, "lbl_clock_title"):
            return
        active_cnt = sum(1 for ev in self.model.scheduled_events if ev.get("enabled", True))
        if self.model.scheduler_enabled and active_cnt > 0:
            self.lbl_clock_title.setText(f"⏰ PLANIF ({active_cnt})")
            self.lbl_clock_title.setStyleSheet("color: #4ADE80; border: none; background: transparent;")
            self.clock_frame.setStyleSheet("""
                QFrame {
                    background-color: #162B20;
                    border: 1px solid #4ADE80;
                    border-radius: 10px;
                }
            """)
        else:
            self.lbl_clock_title.setText("HORLOGE")
            self.lbl_clock_title.setStyleSheet("color: #94A3B8; border: none; background: transparent;")
            self.clock_frame.setStyleSheet("""
                QFrame {
                    background-color: #1B1D23;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 10px;
                }
            """)

    def _on_wall_clock_tick(self):
        """Met à jour l'horloge de régie et déclenche les événements du Planificateur horaire à l'heure exacte HH:MM:SS."""
        now_dt = datetime.now()
        hms = now_dt.strftime("%H:%M:%S")
        today = now_dt.strftime("%Y-%m-%d")
        if hasattr(self, "lbl_wall_clock"):
            self.lbl_wall_clock.setText(hms)

        if not self.model.scheduler_enabled or not self.model.scheduled_events:
            return
        for ev in list(self.model.scheduled_events):
            if not ev.get("enabled", True):
                continue
            ev_id = str(ev.get("id", ""))
            target_hms = str(ev.get("time_hms", "")).strip()
            if not target_hms or target_hms != hms:
                continue
            fire_key = f"{today} {hms}"
            if self._scheduler_fired_log.get(ev_id) == fire_key:
                continue
            self._scheduler_fired_log[ev_id] = fire_key
            cue = self.model.get_cue_by_id(str(ev.get("cue_id", ""))) or self.model.get_cue_by_num(str(ev.get("cue_num", "")))
            if cue is not None and cue.is_playable():
                self.model.log(f"⏰ Planificateur [{hms}] -> Déclenchement automatique Cue {cue.num} ({cue.name})")
                self.engine.start_cue(cue, advance_cursor=self.model.settings.auto_advance_on_go)
            else:
                self.model.log(f"⚠ Planificateur [{hms}] : Cue cible introuvable ({ev.get('cue_num', '?')})")

    def open_scheduler_dialog(self):
        """Ouvre le gestionnaire du Planificateur horaire (déclenchement auto d'une Cue à HH:MM:SS)."""
        dlg = SchedulerDialog(self.model, fired_log=self._scheduler_fired_log, parent=self)
        dlg.exec()
        self._refresh_clock_scheduler_badge()
        self.cue_table.setFocus()

    def action_export_cue_sheet(self):
        """Exporte le Conducteur régie imprimable (HTML prêt pour Ctrl+P ou CSV Excel UTF-8)."""
        proj_stem = os.path.splitext(self.model.project_name or "Conducteur_QStack")[0]
        base_dir = (
            os.path.dirname(os.path.abspath(self.model.project_path))
            if self.model.project_path
            else self.model.get_projects_save_dir(ensure_exists=True)
        )
        default_out = os.path.join(base_dir, f"{proj_stem}_Conducteur.html")
        fpath, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Exporter le conducteur régie (HTML imprimable / CSV Excel)",
            default_out,
            "Conducteur HTML imprimable (*.html);;Tableau CSV Excel (*.csv)",
        )
        if not fpath:
            return
        low = fpath.lower()
        is_csv = low.endswith(".csv") or ("*.csv" in (selected_filter or "") and not low.endswith(".html"))
        if is_csv and not low.endswith(".csv"):
            fpath += ".csv"
        elif not is_csv and not low.endswith(".html"):
            fpath += ".html"
        try:
            if is_csv:
                n_cues, n_ch = export_cue_sheet_csv(self.model, fpath)
                fmt_lbl = "CSV (Excel UTF-8)"
            else:
                n_cues, n_ch = export_cue_sheet_html(self.model, fpath)
                fmt_lbl = "HTML imprimable"
            self.model.log(f"📄 Conducteur régie exporté ({fmt_lbl}) : {os.path.basename(fpath)} ({n_cues} Cues, {n_ch} Chapitres)")
            box = QMessageBox(self)
            box.setWindowTitle("Conducteur régie exporté")
            box.setIcon(QMessageBox.Icon.Information)
            box.setText(
                f"Conducteur régie exporté avec succès ({fmt_lbl}).\n\n"
                f"Fichier : {fpath}\n"
                f"Contenu : {n_cues} Cue(s) jouable(s), {n_ch} Chapitre(s)."
            )
            btn_open = box.addButton("Ouvrir le conducteur", QMessageBox.ButtonRole.ActionRole)
            box.addButton("Fermer", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if box.clickedButton() is btn_open:
                try:
                    os.startfile(fpath)
                except Exception:
                    pass
        except Exception as exc:
            QMessageBox.critical(self, "Erreur d'export Conducteur", f"Impossible d'exporter le conducteur régie :\n{exc}")
        self.cue_table.setFocus()

    def _prompt_osc_port(self):
        port, ok = QInputDialog.getInt(
            self,
            "Configuration Serveur OSC (Companion / Consoles)",
            "Port UDP d'écoute OSC (/go, /pause, /stop, /panic, /goback, /previous, /next, /blackout,\n"
            "/cue/{num}/start, /column/{index}/trig, /layer/{name}/opacity, /cart/{num}/trig, /cart/stop,\n"
            "/qstack/cmd, /qstack/macro/{num}) :",
            self.model.osc_listen_port,
            1024,
            65535,
            1,
        )
        if ok:
            changed = (port != self.model.osc_listen_port)
            self.model.osc_listen_port = port
            if changed:
                self.model.mark_dirty()
            self.network.start_osc_server(port)
            if getattr(self, "_help_manual_window", None) is not None and hasattr(self._help_manual_window, "refresh_active_osc_port"):
                self._help_manual_window.refresh_active_osc_port()

    def _on_osc_status_changed(self, ok: bool, port: int, msg: str):
        if ok:
            self.btn_osc_badge.setText(f"OSC : {port} OK")
            self.btn_osc_badge.setStyleSheet("""
                QPushButton {
                    background-color: #1b5e20;
                    color: #86efac;
                    border: 1px solid #2e7d32;
                    border-radius: 4px;
                    padding: 3px 8px;
                    font-weight: bold;
                    font-size: 11px;
                }
            """)
        else:
            self.btn_osc_badge.setText(f"OSC : {port} ERR")
            self.btn_osc_badge.setStyleSheet("""
                QPushButton {
                    background-color: #7f1d1d;
                    color: #fca5a5;
                    border: 1px solid #dc2626;
                    border-radius: 4px;
                    padding: 3px 8px;
                    font-weight: bold;
                    font-size: 11px;
                }
            """)

    def confirm_unsaved_changes(self, action_desc: str = "quitter QStack", from_close: bool = False) -> bool:
        """Vérifie si le projet comporte des modifications non enregistrées.
        Si oui, propose 'Sauvegarder', 'Ne pas sauvegarder' ou 'Annuler' AVANT tout arrêt moteur.
        Retourne True si l'action peut se poursuivre, False si l'utilisateur annule ou si la sauvegarde échoue."""
        if not self.model.is_dirty():
            return True

        proj_label = self.model.project_name or "Sans titre.qst"
        box = QMessageBox(self)
        box.setWindowTitle("Modifications non enregistrées")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"Le projet « {proj_label} » contient des modifications non enregistrées.")
        box.setInformativeText(f"Souhaitez-vous sauvegarder vos modifications avant de {action_desc} ?")

        btn_save = box.addButton("Sauvegarder", QMessageBox.ButtonRole.AcceptRole)
        btn_discard = box.addButton("Ne pas sauvegarder", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_save)
        box.setEscapeButton(btn_cancel)
        box.exec()

        clicked = box.clickedButton()
        if clicked is btn_save:
            return bool(self.action_quick_save_project(use_non_native=from_close))
        if clicked is btn_discard:
            return True
        return False

    def open_startup_dialog(self):
        """Ouvre l'écran d'accueil QStack (Nouveau Projet .qst, Projets Récents, Parcourir)."""
        if not self.confirm_unsaved_changes("changer de projet"):
            return
        dlg = StartupDialog(self.model, self.engine, self.app_icon, self)
        dlg.exec()
        self._update_window_title()
        self.cue_table.setFocus()

    def _populate_recent_menu(self):
        self.menu_recent.clear()
        recents = self.model.get_valid_recent_projects(10)
        if not recents:
            act_empty = QAction("Aucun projet récent", self)
            act_empty.setEnabled(False)
            self.menu_recent.addAction(act_empty)
            return
        for entry in recents:
            name = entry.get("name", "")
            path = entry.get("path", "")
            dt = entry.get("last_opened", "")
            act = QAction(f"📄 {name}  ({dt}) — {path}", self)
            act.triggered.connect(lambda checked=False, p=path: self._load_recent_from_menu(p))
            self.menu_recent.addAction(act)

    def _load_recent_from_menu(self, file_path: str):
        if file_path and os.path.isfile(file_path):
            if not self.confirm_unsaved_changes("ouvrir un autre projet"):
                return
            self.engine.trigger_panic()
            self.model.load_from_file(file_path)
            self._update_window_title()

    def action_new_project(self):
        """Ouvre la boîte de dialogue de création d'un Nouveau Projet QStack (.qst),
        vérifie les modifications non enregistrées, coupe toute lecture et initialise un fichier .qst propre."""
        if not self.confirm_unsaved_changes("créer un nouveau projet"):
            return
        dlg = NewProjectDialog(self.model, self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result_path:
            return
        fpath = dlg.result_path
        self.engine.trigger_panic()
        self.model.create_new_project(fpath)
        self._update_window_title()
        self.cue_table.setFocus()

    def action_quick_save_project(self, _checked: bool = False, *, use_non_native: bool = False) -> bool:
        """Sauvegarde instantanément le projet en cours dans son fichier .qst / .json actuel (Ctrl+S).
        Retourne True si la sauvegarde a réussi, False si annulée ou en échec."""
        if self.model.project_path:
            try:
                self.model.save_to_file(self.model.project_path)
                self._update_window_title()
                return True
            except Exception as e:
                QMessageBox.critical(self, "Erreur d'enregistrement", f"Impossible d'enregistrer le projet :\n{e}")
                return False
        return self.action_save_project(use_non_native=use_non_native)

    def action_save_project(self, _checked: bool = False, *, use_non_native: bool = False) -> bool:
        """Enregistre le projet sous un nouveau chemin .qst / .json.
        Lorsque `use_non_native=True` (ex. depuis closeEvent), utilise un QFileDialog Qt non natif
        pour éviter tout blocage COM/Shell Windows avec OpenGL et QtMultimedia."""
        default_dir = self.model.get_projects_save_dir(ensure_exists=True)
        default_path = self.model.project_path or os.path.join(default_dir, f"{self.model.project_name or 'Spectacle_01.qst'}")
        if default_path and default_path.lower().endswith(".json"):
            default_path = os.path.splitext(default_path)[0] + ".qst"

        if use_non_native:
            dlg = QFileDialog(
                self,
                f"Sauvegarder le projet {QSTACK_APP_NAME} (.qst)",
                default_path,
                QSTACK_PROJECT_FILTER,
            )
            dlg.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            dlg.setFileMode(QFileDialog.FileMode.AnyFile)
            dlg.setDefaultSuffix("qst")
            dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return False
            selected = dlg.selectedFiles()
            fpath = selected[0] if selected else ""
        else:
            fpath, _ = QFileDialog.getSaveFileName(
                self,
                f"Sauvegarder le projet {QSTACK_APP_NAME} (.qst)",
                default_path,
                QSTACK_PROJECT_FILTER,
            )

        if not fpath:
            return False
        low = fpath.lower()
        if not (low.endswith(".qst") or low.endswith(".json")):
            fpath += ".qst"
        try:
            self.model.save_to_file(fpath)
            self._update_window_title()
            return True
        except Exception as e:
            QMessageBox.critical(self, "Erreur d'enregistrement", f"Impossible d'enregistrer le projet :\n{e}")
            return False

    def action_export_project_bundle(self):
        """Exporte le projet (.qst) et tous ses médias dans un dossier autonome portable sans couper la lecture."""
        dlg = ExportProjectBundleDialog(self.model, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.export_result:
            res = dlg.export_result
            size_txt = ExportProjectBundleDialog._fmt_bytes(res.get("copied_bytes", 0))
            lines = [
                "Export autonome terminé avec succès.",
                "",
                f"Fichier projet : {res['qst_path']}",
                f"Médias copiés : {res['copied_count']} fichier(s) ({size_txt}) dans Medias/",
            ]
            renamed = res.get("renamed") or []
            if renamed:
                lines.append(f"Doublons renommés automatiquement : {len(renamed)}")
            missing = res.get("missing") or []
            if missing:
                preview_m = "\n".join(f"  • {m['name']} ({m['path']})" for m in missing[:6])
                extra_m = f"\n  (+{len(missing) - 6} autre(s))" if len(missing) > 6 else ""
                lines.append("")
                lines.append(f"⚠ Fichiers introuvables (Offline) non copiés ({len(missing)}) :\n{preview_m}{extra_m}")
            errors = res.get("copy_errors") or []
            if errors:
                preview_e = "\n".join(f"  • {e['name']} : {e['error']}" for e in errors[:4])
                lines.append("")
                lines.append(f"⚠ Erreurs de copie ({len(errors)}) :\n{preview_e}")

            box = QMessageBox(self)
            box.setWindowTitle("Export autonome terminé")
            box.setIcon(QMessageBox.Icon.Warning if (missing or errors) else QMessageBox.Icon.Information)
            box.setText("\n".join(lines))
            btn_open = box.addButton("Ouvrir le dossier exporté", QMessageBox.ButtonRole.ActionRole)
            box.addButton("Fermer", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if box.clickedButton() == btn_open and os.path.isdir(res["bundle_dir"]):
                try:
                    os.startfile(res["bundle_dir"])
                except Exception:
                    pass
        self.cue_table.setFocus()

    def action_load_project(self):
        if not self.confirm_unsaved_changes("ouvrir un autre projet"):
            return
        start_dir = self.model.get_projects_save_dir(ensure_exists=False)
        if not os.path.isdir(start_dir):
            start_dir = self.base_dir
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            f"Ouvrir un projet {QSTACK_APP_NAME} (.qst ou .json)",
            start_dir,
            QSTACK_PROJECT_FILTER,
        )
        if fpath and os.path.isfile(fpath):
            self.engine.trigger_panic()
            self.model.load_from_file(fpath)
            self._update_window_title()

    def _on_autosave_tick(self):
        """Déclenché toutes les 5 minutes : crée une sauvegarde automatique horodatée uniquement si le projet est modifié."""
        if self._is_closing or self._confirming_close:
            return
        if not bool(getattr(self.model.settings, "autosave_enabled", True)):
            return
        try:
            self.model.create_autosave(force=False)
        except Exception as exc:
            self.model.log(f"⚠ Échec de la sauvegarde automatique : {exc}")

    def open_restore_autosave_dialog(self):
        """Ouvre le dialogue de restauration d'une des 20 sauvegardes automatiques récentes."""
        dlg = RestoreAutosaveDialog(self.model, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_path:
            if not self.confirm_unsaved_changes("restaurer cette sauvegarde automatique"):
                return
            try:
                self.engine.trigger_panic()
                self.model.restore_from_autosave(dlg.selected_path)
                self._update_window_title()
            except Exception as exc:
                QMessageBox.critical(self, "Erreur de restauration", f"Impossible de restaurer la sauvegarde :\n{exc}")
        self.cue_table.setFocus()

    def open_action_history_dialog(self):
        """Ouvre la fenêtre d'historique des actions récentes (Menu Édition / Action Cart)."""
        dlg = ActionHistoryDialog(self.model, self)
        dlg.exec()
        self._update_window_title()
        self.cue_table.setFocus()

    def open_help_manual(self, chapter=None):
        """Ouvre (ou remet au premier plan) la fenêtre non bloquante du Manuel utilisateur QStack (F1)."""
        if self._help_manual_window is None:
            self._help_manual_window = HelpManualDialog(self, version=QSTACK_VERSION)
            self._help_manual_window.setWindowIcon(self.app_icon)
        if chapter is not None:
            self._help_manual_window.open_chapter(chapter)
        self._help_manual_window.show()
        self._help_manual_window.raise_()
        self._help_manual_window.activateWindow()

    def open_about_dialog(self):
        """Affiche la boîte de dialogue « À propos de QStack »."""
        dlg = AboutQStackDialog(
            version=QSTACK_VERSION,
            on_open_manual=lambda: self.open_help_manual(0),
            parent=self,
        )
        dlg.setWindowIcon(self.app_icon)
        dlg.exec()

    def _append_log(self, msg: str):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.console_log.appendPlainText(f"[{timestamp}] {msg}")

    def _stop_all_app_timers(self):
        """Arrête proprement tous les QTimer actifs (autosave, horloge, barre technique, mini-lecteur, vumètres, rendu OpenGL, moteur)."""
        for timer_attr in ("_autosave_timer", "_wall_clock_timer", "_tech_status_timer", "_layout_save_timer"):
            tmr = getattr(self, timer_attr, None)
            if tmr is not None:
                try:
                    tmr.stop()
                except Exception:
                    pass
        for panel_attr in ("running_stage_panel", "layer_stack_panel", "media_bin_widget"):
            pnl = getattr(self, panel_attr, None)
            if pnl is not None and hasattr(pnl, "stop_timers"):
                try:
                    pnl.stop_timers()
                except Exception:
                    pass
        if hasattr(self, "macro_runner") and self.macro_runner is not None:
            try:
                self.macro_runner.stop_all()
            except Exception:
                pass
        if hasattr(self, "engine") and self.engine is not None:
            try:
                self.engine.stop_timer()
            except Exception:
                pass
        try:
            stop_all_gl_render_timers()
        except Exception:
            pass

    def _close_secondary_windows(self):
        """Ferme proprement toutes les fenêtres secondaires (Previews ancrées/flottantes, sortie OpenGL, dialogues, docks flottants)."""
        for oidx in list(self._preview_output_docks.keys()):
            try:
                self.close_preview_dock(oidx, update_button=False, save_layout=False)
            except Exception:
                pass
        if hasattr(self, "preview_panel") and self.preview_panel is not None:
            try:
                self.preview_panel.close_external_preview()
            except Exception:
                pass
        if hasattr(self, "engine") and self.engine is not None:
            try:
                self.engine.close_stage_output()
            except Exception:
                pass
        if getattr(self, "_help_manual_window", None) is not None:
            try:
                self._help_manual_window.close()
                self._help_manual_window.deleteLater()
            except Exception:
                pass
            self._help_manual_window = None
        if getattr(self, "_keypad_dialog", None) is not None:
            try:
                self._keypad_dialog.close()
                self._keypad_dialog.deleteLater()
            except Exception:
                pass
            self._keypad_dialog = None
        if getattr(self, "_macro_editor_dialog", None) is not None:
            try:
                self._macro_editor_dialog.stop_learning()
                self._macro_editor_dialog.close()
                self._macro_editor_dialog.deleteLater()
            except Exception:
                pass
            self._macro_editor_dialog = None
        if getattr(self, "_cart_floating_window", None) is not None:
            try:
                self._cart_floating_window.closeEvent = lambda ev: ev.accept()
                self._cart_floating_window.close()
                self._cart_floating_window.deleteLater()
            except Exception:
                pass
            self._cart_floating_window = None
        if getattr(self, "secondary_workspace_window", None) is not None:
            try:
                self.secondary_workspace_window.close()
                self.secondary_workspace_window.deleteLater()
            except Exception:
                pass
            self.secondary_workspace_window = None
        for dock_attr in ("dock_preview", "dock_inspector", "dock_layers", "dock_console", "dock_media_bin"):
            dock = getattr(self, dock_attr, None)
            if dock is not None and dock.isFloating():
                try:
                    dock.close()
                except Exception:
                    pass
        for dlg in list(self.findChildren(QDialog)):
            try:
                if dlg.isVisible():
                    dlg.close()
            except Exception:
                pass

    def eventFilter(self, obj, event):
        if obj is getattr(self, "cue_table", None) and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._sync_cue_stretch_mode()
            self._reposition_cue_columns_button()
        return super().eventFilter(obj, event)

    # --------------------------------------------------------------------------
    # VÉRIFICATION & MISE À JOUR SEMI-AUTOMATIQUE (GITHUB RELEASES — SÉCURITÉ RÉGIE)
    # --------------------------------------------------------------------------
    def _on_auto_check_updates_toggled(self, checked: bool):
        self.model.settings.auto_check_updates = bool(checked)
        try:
            self.model.save_settings()
        except Exception:
            pass

    def _is_live_show_busy(self) -> bool:
        """Retourne True si un spectacle est protégé ou en cours (Show Lock actif ou au moins une Cue active/en pause/pre-wait)."""
        if getattr(self, "_show_lock_active", False):
            return True
        if any(getattr(c, "status", "Standby") in ("Active", "Pre-Wait", "Paused") for c in self.model.cues):
            return True
        eng = getattr(self, "engine", None)
        if eng is not None:
            if getattr(eng, "active_slots", None):
                return True
            if getattr(eng, "active_cart_slots", None):
                return True
            if getattr(eng, "_cart_players", None):
                return True
        return False

    def check_for_updates(self, manual: bool = False):
        """Interroge GitHub Releases en arrière-plan (timeout 3 s) sans bloquer le démarrage ni un spectacle."""
        if self._is_closing:
            return
        if not manual and not bool(getattr(self.model.settings, "auto_check_updates", True)):
            return
        if self._is_live_show_busy():
            if manual:
                self.model.log(
                    "🔒 Vérification des mises à jour reportée : lecture en cours ou mode Show Lock actif."
                )
            return
        if self._update_check_thread is not None and self._update_check_thread.isRunning():
            return

        self._update_check_manual = bool(manual)
        if manual:
            self.model.log("🔄 Recherche de mises à jour QStack sur GitHub Releases...")
        worker = UpdateCheckThread(
            current_version=QSTACK_VERSION,
            manual=bool(manual),
            parent=self,
        )
        worker.sig_update_available.connect(self._on_update_available)
        worker.sig_up_to_date.connect(self._on_update_up_to_date)
        worker.sig_check_failed.connect(self._on_update_check_failed)
        worker.finished.connect(self._on_update_thread_finished)
        self._update_check_thread = worker
        worker.start()

    def _on_update_thread_finished(self):
        worker = self._update_check_thread
        self._update_check_thread = None
        if worker is not None:
            worker.deleteLater()

    def _on_update_available(self, info: Dict[str, Any]):
        if self._is_closing:
            return
        is_manual = bool(info.get("manual", self._update_check_manual))
        # Garde-fou strict régie : ne jamais afficher de pop-up pendant une lecture ou sous Show Lock
        if self._is_live_show_busy():
            return
        tag = str(info.get("tag_name") or "").strip()
        ignored = str(getattr(self.model.settings, "ignored_update_version", "") or "").strip()
        if not is_manual and tag and ignored and tag.lower() == ignored.lower():
            return

        dlg = UpdateAvailableDialog(info, parent=self)
        dlg.exec()

        if dlg.user_choice == UpdateAvailableDialog.RESULT_IGNORE:
            self.model.settings.ignored_update_version = tag
            try:
                self.model.save_settings()
            except Exception:
                pass
            self.model.log(f"ℹ Version {tag} ignorée pour les notifications automatiques.")
            return

        if dlg.user_choice != UpdateAvailableDialog.RESULT_UPDATE:
            return

        # Re-vérifier qu'aucun spectacle n'a démarré entre-temps
        if self._is_live_show_busy():
            self.model.log("🔒 Mise à jour annulée : une lecture est active ou Show Lock est enclenché.")
            return

        installer_url = str(info.get("installer_url") or "").strip()
        installer_name = str(info.get("installer_name") or f"QStack-Setup-{tag}.exe").strip()
        installer_size = int(info.get("installer_size") or 0)
        html_url = str(info.get("html_url") or "").strip()

        # Sur Windows avec installateur .exe attaché : téléchargement avec barre de progression,
        # vérification non vide, lancement de l'installateur et fermeture propre de QStack.
        if sys.platform == "win32" and installer_url:
            dl_dlg = UpdateDownloadDialog(
                url=installer_url,
                filename=installer_name,
                expected_size=installer_size,
                current_version=QSTACK_VERSION,
                parent=self,
            )
            if dl_dlg.exec() != QDialog.DialogCode.Accepted:
                if dl_dlg.error_message and "annulé" not in dl_dlg.error_message.lower():
                    QMessageBox.warning(
                        self,
                        "Téléchargement impossible",
                        f"{dl_dlg.error_message}\n\nVous pouvez télécharger la mise à jour manuellement depuis GitHub.",
                    )
                return

            local_exe = dl_dlg.downloaded_path
            if not local_exe or not os.path.isfile(local_exe) or os.path.getsize(local_exe) <= 0:
                QMessageBox.warning(
                    self,
                    "Fichier invalide",
                    "L'installateur téléchargé est vide ou introuvable. Veuillez réessayer.",
                )
                return

            # Confirmer la sauvegarde d'un projet modifié AVANT de lancer l'installateur
            if self.model.is_dirty():
                self._confirming_close = True
                try:
                    can_close = self.confirm_unsaved_changes("installer la mise à jour QStack", from_close=True)
                finally:
                    self._confirming_close = False
                if not can_close:
                    return

            if not launch_windows_installer(local_exe):
                QMessageBox.warning(
                    self,
                    "Lancement impossible",
                    "Impossible de démarrer l'installateur téléchargé. La page GitHub de la Release va s'ouvrir.",
                )
                open_release_in_browser(html_url)
                return

            self.model.mark_clean()
            self.close()
            app = QApplication.instance()
            if app is not None:
                QTimer.singleShot(50, app.quit)
            return

        # Sur macOS / Linux (ou si aucun .exe n'est attaché) : ouvrir la Release dans le navigateur
        open_release_in_browser(html_url)

    def _on_update_up_to_date(self, latest_tag: str):
        if self._is_closing or not self._update_check_manual or self._is_live_show_busy():
            return
        QMessageBox.information(
            self,
            "QStack est à jour",
            f"Vous utilisez déjà la dernière version disponible de QStack (v{QSTACK_VERSION}).",
        )

    def _on_update_check_failed(self, err: str):
        # En mode automatique (démarrage), échec 100 % silencieux hors ligne / réseau isolé
        if self._is_closing or not self._update_check_manual or self._is_live_show_busy():
            return
        QMessageBox.information(
            self,
            "Vérification des mises à jour",
            "Impossible de contacter GitHub Releases (poste hors ligne ou réseau local isolé).\n\n"
            f"Détail : {err}",
        )

    def closeEvent(self, event):
        # 1. Garde anti-réentrance stricte
        if self._is_closing:
            event.accept()
            return
        if self._confirming_close:
            event.ignore()
            return

        # 2. Confirmation & sauvegarde éventuelle AVANT tout arrêt de moteur, timer ou fenêtre enfant
        if self.model.is_dirty():
            self._confirming_close = True
            try:
                can_close = self.confirm_unsaved_changes("quitter QStack", from_close=True)
            finally:
                self._confirming_close = False
            if not can_close:
                event.ignore()
                return

        # 3. Décision de fermeture confirmée : sauvegarder la disposition des docks puis arrêt ordonné
        try:
            self.save_workspace_dock_layout()
        except Exception:
            pass
        self._is_closing = True
        self._stop_all_app_timers()
        if getattr(self, "_update_check_thread", None) is not None:
            try:
                self._update_check_thread.cancel()
                if self._update_check_thread.isRunning():
                    self._update_check_thread.wait(400)
            except Exception:
                pass

        try:
            app = QApplication.instance()
            if app is not None and hasattr(self, "key_filter"):
                app.removeEventFilter(self.key_filter)
        except Exception:
            pass

        self._close_secondary_windows()

        try:
            self.engine.shutdown()
        except Exception:
            pass
        try:
            self.midi.close_device()
        except Exception:
            pass
        try:
            self.network.shutdown()
        except Exception:
            pass

        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(QSTACK_APP_NAME)
    app.setOrganizationName(QSTACK_APP_NAME)
    app.setPalette(_build_dark_pastel_palette())

    # 1. Vérifier si un chemin de fichier projet (.qst ou .json) est passé en argument (sys.argv[1])
    cli_project_path: Optional[str] = None
    if len(sys.argv) > 1:
        arg1 = sys.argv[1].strip().strip('"')
        if arg1 and os.path.isfile(arg1) and (arg1.lower().endswith(".qst") or arg1.lower().endswith(".json")):
            cli_project_path = os.path.abspath(arg1)

    window = WinStageMainWindow(startup_file=cli_project_path)
    app.setWindowIcon(window.app_icon)

    # 2. Afficher l'écran d'accueil StartupDialog si aucun fichier n'a été passé en argument
    #    et que l'option show_startup_dialog est activée dans settings.json
    if cli_project_path is None and window.model.settings.show_startup_dialog:
        startup_dlg = StartupDialog(window.model, window.engine, window.app_icon, None)
        startup_dlg.exec()
        window._update_window_title()

    # 3. Ouverture systématiquement maximisée sur l'Écran 1 (et Écran 2 si espace secondaire actif)
    window.showMaximized()
    QTimer.singleShot(25, window.ensure_comfortable_startup_docks)
    QTimer.singleShot(45, window.restore_workspace_dock_layout)
    QTimer.singleShot(1500, lambda: window.check_for_updates(manual=False))
    window.raise_()
    window.activateWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
