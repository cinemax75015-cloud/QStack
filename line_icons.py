# -*- coding: utf-8 -*-
"""
QStack — Bibliothèque d'icônes vectorielles minimalistes ("Line Icons")
Tracés nets dessinés via QPainter sur une grille logique 24x24 avec antialiasing,
extrémités arrondies (RoundCap / RoundJoin), épaisseur régulière (~1.8 px) et rendu HiDPI.
"""

import os
import sys
from collections import deque
from typing import Dict, Optional, Tuple

import numpy as np
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


_ICON_CACHE: Dict[Tuple[str, str, int, float], QIcon] = {}
_PIXMAP_CACHE: Dict[Tuple[str, str, int, float], QPixmap] = {}
_NUMBERED_ICON_CACHE: Dict[Tuple[str, int, str, int, float, str], QIcon] = {}
_NUMBERED_PIXMAP_CACHE: Dict[Tuple[str, int, str, int, float, str], QPixmap] = {}
_QSTACK_LOGO_IMAGE_CACHE: Optional[QImage] = None
_QSTACK_LOGO_SCALED_CACHE: Dict[Tuple[int, int], QImage] = {}
_QSTACK_LOGO_LOADED: bool = False


def draw_line_icon(
    painter: QPainter,
    name: str,
    rect: QRectF,
    color: str = "#F1F5F9",
    stroke: float = 1.8,
):
    """Dessine une icône vectorielle au trait (grille 24x24) centrée dans `rect`."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    side = min(rect.width(), rect.height())
    if side <= 0:
        painter.restore()
        return
    scale = side / 24.0
    ox = rect.left() + (rect.width() - side) * 0.5
    oy = rect.top() + (rect.height() - side) * 0.5
    painter.translate(ox, oy)
    painter.scale(scale, scale)

    col = QColor(color)
    pen = QPen(col, float(stroke))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "plus":
        # Signe "+" bien visible et centré
        painter.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 19.5))
        painter.drawLine(QPointF(4.5, 12.0), QPointF(19.5, 12.0))

    elif name == "prev":
        # Go Back : barre verticale + flèche gauche
        painter.drawLine(QPointF(6.5, 6.0), QPointF(6.5, 18.0))
        poly = QPolygonF([QPointF(18.0, 6.5), QPointF(10.0, 12.0), QPointF(18.0, 17.5)])
        painter.drawPolygon(poly)

    elif name == "pause":
        painter.drawLine(QPointF(9.0, 6.0), QPointF(9.0, 18.0))
        painter.drawLine(QPointF(15.0, 6.0), QPointF(15.0, 18.0))

    elif name == "play":
        poly = QPolygonF([QPointF(7.5, 5.5), QPointF(18.5, 12.0), QPointF(7.5, 18.5)])
        painter.drawPolygon(poly)

    elif name == "stop":
        painter.drawRoundedRect(QRectF(6.0, 6.0, 12.0, 12.0), 2.2, 2.2)

    elif name == "view_list":
        # Cue List : 3 lignes avec puces
        for y in (7.0, 12.0, 17.0):
            painter.drawPoint(QPointF(5.0, y))
            painter.drawLine(QPointF(8.5, y), QPointF(19.5, y))

    elif name == "view_grid":
        # Dashboard : 4 cases arrondies
        painter.drawRoundedRect(QRectF(4.5, 4.5, 6.2, 6.2), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(13.3, 4.5, 6.2, 6.2), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(4.5, 13.3, 6.2, 6.2), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(13.3, 13.3, 6.2, 6.2), 1.5, 1.5)

    elif name == "mode_edit":
        # Crayon minimaliste
        path = QPainterPath()
        path.moveTo(15.8, 4.6)
        path.lineTo(19.4, 8.2)
        path.lineTo(9.2, 18.4)
        path.lineTo(4.8, 19.2)
        path.lineTo(5.6, 14.8)
        path.closeSubpath()
        painter.drawPath(path)

    elif name == "mode_show":
        # Écran scène + triangle lecture
        painter.drawRoundedRect(QRectF(3.5, 4.5, 17.0, 15.0), 2.5, 2.5)
        poly = QPolygonF([QPointF(10.0, 8.8), QPointF(15.6, 12.0), QPointF(10.0, 15.2)])
        painter.drawPolygon(poly)

    elif name == "undo":
        path = QPainterPath()
        path.moveTo(7.0, 9.0)
        path.lineTo(14.0, 9.0)
        path.arcTo(QRectF(9.5, 9.0, 9.5, 9.0), 90, -180)
        path.lineTo(9.0, 18.0)
        painter.drawPath(path)
        painter.drawLine(QPointF(7.0, 9.0), QPointF(10.2, 5.8))
        painter.drawLine(QPointF(7.0, 9.0), QPointF(10.2, 12.2))

    elif name == "redo":
        path = QPainterPath()
        path.moveTo(17.0, 9.0)
        path.lineTo(10.0, 9.0)
        path.arcTo(QRectF(5.0, 9.0, 9.5, 9.0), 90, 180)
        path.lineTo(15.0, 18.0)
        painter.drawPath(path)
        painter.drawLine(QPointF(17.0, 9.0), QPointF(13.8, 5.8))
        painter.drawLine(QPointF(17.0, 9.0), QPointF(13.8, 12.2))

    elif name == "blackout":
        # Écran barré (Noir vidéo)
        painter.drawRoundedRect(QRectF(4.0, 5.5, 16.0, 12.0), 2.2, 2.2)
        painter.drawLine(QPointF(9.0, 20.0), QPointF(15.0, 20.0))
        painter.drawLine(QPointF(4.5, 18.5), QPointF(19.5, 4.5))

    elif name == "midi":
        # Connecteur MIDI 5 broches minimaliste
        painter.drawEllipse(QRectF(4.0, 4.0, 16.0, 16.0))
        for pt in (QPointF(8.0, 11.5), QPointF(9.8, 8.8), QPointF(12.0, 8.0), QPointF(14.2, 8.8), QPointF(16.0, 11.5)):
            painter.drawPoint(pt)

    elif name == "settings":
        # Engrenage minimaliste (cercle + 6 dents)
        painter.drawEllipse(QRectF(8.8, 8.8, 6.4, 6.4))
        import math
        for deg in range(0, 360, 60):
            rad = math.radians(deg)
            p1 = QPointF(12.0 + 6.4 * math.cos(rad), 12.0 + 6.4 * math.sin(rad))
            p2 = QPointF(12.0 + 8.8 * math.cos(rad), 12.0 + 8.8 * math.sin(rad))
            painter.drawLine(p1, p2)

    elif name == "general":
        # 3 faders horizontaux (onglet Général)
        for y, kx in ((7.0, 9.0), (12.0, 15.0), (17.0, 11.0)):
            painter.drawLine(QPointF(4.5, y), QPointF(kx - 2.0, y))
            painter.drawLine(QPointF(kx + 2.0, y), QPointF(19.5, y))
            painter.drawEllipse(QPointF(kx, y), 1.8, 1.8)

    elif name == "all":
        # 4 points (filtre Tous)
        for x in (8.0, 16.0):
            for y in (8.0, 16.0):
                painter.drawEllipse(QPointF(x, y), 2.1, 2.1)

    elif name == "audio":
        # Haut-parleur + 2 ondes
        poly = QPolygonF([
            QPointF(4.5, 9.5), QPointF(8.0, 9.5), QPointF(12.2, 6.0),
            QPointF(12.2, 18.0), QPointF(8.0, 14.5), QPointF(4.5, 14.5),
        ])
        painter.drawPolygon(poly)
        painter.drawArc(QRectF(12.0, 8.2, 5.2, 7.6), -50 * 16, 100 * 16)
        painter.drawArc(QRectF(13.2, 5.8, 7.2, 12.4), -52 * 16, 104 * 16)

    elif name == "video":
        # Caméra minimaliste
        painter.drawRoundedRect(QRectF(3.8, 7.0, 11.4, 10.0), 2.0, 2.0)
        poly = QPolygonF([QPointF(15.2, 10.2), QPointF(20.2, 7.5), QPointF(20.2, 16.5), QPointF(15.2, 13.8)])
        painter.drawPolygon(poly)

    elif name == "image":
        # Cadre image + montagne + soleil
        painter.drawRoundedRect(QRectF(4.0, 5.0, 16.0, 14.0), 2.2, 2.2)
        painter.drawEllipse(QPointF(8.5, 9.2), 1.2, 1.2)
        path = QPainterPath()
        path.moveTo(5.0, 17.5)
        path.lineTo(10.0, 12.5)
        path.lineTo(13.0, 15.2)
        path.lineTo(16.2, 11.5)
        path.lineTo(19.2, 17.5)
        painter.drawPath(path)

    elif name == "fade":
        # Courbe S-Curve de fondu
        path = QPainterPath()
        path.moveTo(4.5, 18.0)
        path.cubicTo(11.0, 18.0, 13.0, 6.0, 19.5, 6.0)
        painter.drawPath(path)
        painter.drawLine(QPointF(4.5, 18.0), QPointF(19.5, 18.0))

    elif name == "osc":
        # Onde réseau symétrique
        painter.drawEllipse(QPointF(12.0, 12.0), 1.4, 1.4)
        painter.drawArc(QRectF(7.8, 7.8, 8.4, 8.4), -45 * 16, 90 * 16)
        painter.drawArc(QRectF(7.8, 7.8, 8.4, 8.4), 135 * 16, 90 * 16)
        painter.drawArc(QRectF(4.4, 4.4, 15.2, 15.2), -48 * 16, 96 * 16)
        painter.drawArc(QRectF(4.4, 4.4, 15.2, 15.2), 132 * 16, 96 * 16)

    elif name == "dmx":
        # Projecteur / ampoule DMX
        painter.drawEllipse(QPointF(12.0, 10.5), 4.2, 4.2)
        painter.drawLine(QPointF(10.0, 17.2), QPointF(14.0, 17.2))
        painter.drawLine(QPointF(10.6, 19.6), QPointF(13.4, 19.6))
        painter.drawLine(QPointF(12.0, 3.5), QPointF(12.0, 4.5))
        painter.drawLine(QPointF(5.5, 10.5), QPointF(6.5, 10.5))
        painter.drawLine(QPointF(17.5, 10.5), QPointF(18.5, 10.5))

    elif name == "wait":
        # Sablier minimaliste
        painter.drawLine(QPointF(6.5, 4.5), QPointF(17.5, 4.5))
        painter.drawLine(QPointF(6.5, 19.5), QPointF(17.5, 19.5))
        path = QPainterPath()
        path.moveTo(7.5, 4.5)
        path.lineTo(16.5, 4.5)
        path.lineTo(12.0, 12.0)
        path.lineTo(16.5, 19.5)
        path.lineTo(7.5, 19.5)
        path.lineTo(12.0, 12.0)
        path.closeSubpath()
        painter.drawPath(path)

    elif name == "mapping":
        # Trapèze perspective 4 coins
        pts = [QPointF(6.2, 5.5), QPointF(18.8, 7.2), QPointF(17.2, 18.5), QPointF(4.8, 16.8)]
        painter.drawPolygon(QPolygonF(pts))
        for pt in pts:
            painter.drawEllipse(pt, 1.3, 1.3)

    elif name == "mask":
        # Masque : carré + cercle de découpe
        painter.drawRoundedRect(QRectF(4.5, 5.0, 15.0, 14.0), 2.2, 2.2)
        painter.drawEllipse(QPointF(12.0, 12.0), 3.6, 3.6)

    elif name == "trash":
        # Corbeille épurée
        painter.drawLine(QPointF(5.0, 7.0), QPointF(19.0, 7.0))
        painter.drawLine(QPointF(9.5, 4.8), QPointF(14.5, 4.8))
        path = QPainterPath()
        path.moveTo(6.8, 7.0)
        path.lineTo(7.8, 18.8)
        path.lineTo(16.2, 18.8)
        path.lineTo(17.2, 7.0)
        painter.drawPath(path)
        painter.drawLine(QPointF(10.2, 10.5), QPointF(10.5, 15.8))
        painter.drawLine(QPointF(13.8, 10.5), QPointF(13.5, 15.8))

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(4.0, 7.2)
        path.lineTo(9.5, 7.2)
        path.lineTo(11.3, 9.2)
        path.lineTo(20.0, 9.2)
        path.lineTo(20.0, 18.0)
        path.lineTo(4.0, 18.0)
        path.closeSubpath()
        painter.drawPath(path)

    elif name == "folder_plus":
        path = QPainterPath()
        path.moveTo(3.8, 6.8)
        path.lineTo(9.2, 6.8)
        path.lineTo(11.0, 8.8)
        path.lineTo(20.2, 8.8)
        path.lineTo(20.2, 18.2)
        path.lineTo(3.8, 18.2)
        path.closeSubpath()
        painter.drawPath(path)
        # Signe '+' plus épais au centre du dossier
        pen_p = QPen(col, float(stroke) * 1.25)
        pen_p.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen_p)
        painter.drawLine(QPointF(12.0, 10.6), QPointF(12.0, 16.4))
        painter.drawLine(QPointF(9.1, 13.5), QPointF(14.9, 13.5))

    elif name == "assign":
        painter.drawLine(QPointF(5.0, 12.0), QPointF(18.5, 12.0))
        painter.drawLine(QPointF(13.8, 7.2), QPointF(18.8, 12.0))
        painter.drawLine(QPointF(13.8, 16.8), QPointF(18.8, 12.0))

    elif name == "continue":
        # Flèche de continuité (⇢)
        painter.drawLine(QPointF(4.5, 12.0), QPointF(7.0, 12.0))
        painter.drawLine(QPointF(9.5, 12.0), QPointF(18.5, 12.0))
        painter.drawLine(QPointF(14.0, 7.5), QPointF(18.8, 12.0))
        painter.drawLine(QPointF(14.0, 16.5), QPointF(18.8, 12.0))

    elif name == "crossfade":
        # Deux courbes croisées (X-fade)
        painter.drawLine(QPointF(5.0, 17.5), QPointF(19.0, 6.5))
        painter.drawLine(QPointF(5.0, 6.5), QPointF(19.0, 17.5))

    elif name == "layers_plus":
        # Empilement de layers + petit "+"
        pts = [QPointF(11.0, 5.0), QPointF(19.0, 8.8), QPointF(11.0, 12.6), QPointF(3.0, 8.8)]
        painter.drawPolygon(QPolygonF(pts))
        painter.drawLine(QPointF(4.0, 13.2), QPointF(11.0, 16.6))
        painter.drawLine(QPointF(11.0, 16.6), QPointF(13.5, 15.4))
        pen_p = QPen(col, float(stroke) * 1.15)
        pen_p.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen_p)
        painter.drawLine(QPointF(17.5, 14.0), QPointF(17.5, 20.0))
        painter.drawLine(QPointF(14.5, 17.0), QPointF(20.5, 17.0))

    elif name == "screen":
        painter.drawRoundedRect(QRectF(4.0, 5.0, 16.0, 11.2), 2.0, 2.0)
        painter.drawLine(QPointF(12.0, 16.2), QPointF(12.0, 19.5))
        painter.drawLine(QPointF(8.2, 19.5), QPointF(15.8, 19.5))

    elif name == "screen2":
        painter.drawRoundedRect(QRectF(3.5, 6.5, 12.5, 9.5), 1.8, 1.8)
        painter.drawLine(QPointF(14.0, 10.0), QPointF(20.0, 4.5))
        painter.drawLine(QPointF(16.0, 4.5), QPointF(20.0, 4.5))
        painter.drawLine(QPointF(20.0, 4.5), QPointF(20.0, 8.5))

    elif name == "grid_test":
        painter.drawRoundedRect(QRectF(4.5, 4.5, 15.0, 15.0), 1.8, 1.8)
        painter.drawLine(QPointF(9.5, 4.5), QPointF(9.5, 19.5))
        painter.drawLine(QPointF(14.5, 4.5), QPointF(14.5, 19.5))
        painter.drawLine(QPointF(4.5, 9.5), QPointF(19.5, 9.5))
        painter.drawLine(QPointF(4.5, 14.5), QPointF(19.5, 14.5))

    elif name == "detach":
        # Pop-out : petite fenêtre ouverte en haut à droite + flèche diagonale sortante ↗
        frame = QPainterPath()
        frame.moveTo(11.8, 6.2)
        frame.lineTo(6.5, 6.2)
        frame.quadTo(4.5, 6.2, 4.5, 8.2)
        frame.lineTo(4.5, 17.5)
        frame.quadTo(4.5, 19.5, 6.5, 19.5)
        frame.lineTo(15.8, 19.5)
        frame.quadTo(17.8, 19.5, 17.8, 17.5)
        frame.lineTo(17.8, 12.2)
        painter.drawPath(frame)
        painter.drawLine(QPointF(11.2, 12.8), QPointF(19.4, 4.6))
        painter.drawLine(QPointF(14.4, 4.6), QPointF(19.4, 4.6))
        painter.drawLine(QPointF(19.4, 4.6), QPointF(19.4, 9.6))

    elif name == "dock":
        # Dock / Raccrocher : petite fenêtre + flèche diagonale rentrante ↙
        frame = QPainterPath()
        frame.moveTo(11.8, 6.2)
        frame.lineTo(6.5, 6.2)
        frame.quadTo(4.5, 6.2, 4.5, 8.2)
        frame.lineTo(4.5, 17.5)
        frame.quadTo(4.5, 19.5, 6.5, 19.5)
        frame.lineTo(15.8, 19.5)
        frame.quadTo(17.8, 19.5, 17.8, 17.5)
        frame.lineTo(17.8, 12.2)
        painter.drawPath(frame)
        painter.drawLine(QPointF(19.4, 4.6), QPointF(11.0, 13.0))
        painter.drawLine(QPointF(11.0, 8.0), QPointF(11.0, 13.0))
        painter.drawLine(QPointF(11.0, 13.0), QPointF(16.0, 13.0))

    elif name == "close":
        # Croix nette (×) centrée sur grille 24x24
        painter.drawLine(QPointF(6.6, 6.6), QPointF(17.4, 17.4))
        painter.drawLine(QPointF(17.4, 6.6), QPointF(6.6, 17.4))

    elif name == "aspect_rect":
        # Rectangle droit propre au ratio 16:9 + petits repères d'angles intérieurs (Ratio d'origine)
        painter.drawRoundedRect(QRectF(3.4, 5.8, 17.2, 12.4), 1.6, 1.6)
        # Repère coin haut-gauche
        painter.drawLine(QPointF(6.4, 10.6), QPointF(6.4, 8.5))
        painter.drawLine(QPointF(6.4, 8.5), QPointF(8.8, 8.5))
        # Repère coin bas-droite
        painter.drawLine(QPointF(17.6, 13.4), QPointF(17.6, 15.5))
        painter.drawLine(QPointF(17.6, 15.5), QPointF(15.2, 15.5))

    elif name == "reset":
        painter.drawArc(QRectF(5.5, 5.5, 13.0, 13.0), 50 * 16, 275 * 16)
        painter.drawLine(QPointF(7.2, 6.2), QPointF(7.2, 10.2))
        painter.drawLine(QPointF(7.2, 10.2), QPointF(11.2, 10.2))

    elif name == "warning":
        poly = QPolygonF([QPointF(12.0, 4.8), QPointF(19.6, 18.6), QPointF(4.4, 18.6)])
        painter.drawPolygon(poly)
        painter.drawLine(QPointF(12.0, 10.0), QPointF(12.0, 13.8))
        painter.drawPoint(QPointF(12.0, 16.2))

    elif name == "macro":
        # Éclair vectoriel net (Macro console lumière)
        bolt = QPolygonF([
            QPointF(13.5, 3.8),
            QPointF(6.8, 13.0),
            QPointF(11.6, 13.0),
            QPointF(10.5, 20.2),
            QPointF(17.2, 11.0),
            QPointF(12.4, 11.0),
        ])
        painter.drawPolygon(bolt)

    elif name == "cart":
        # Grille 3x2 minimaliste
        for r in (6.5, 13.5):
            for c in (4.5, 10.2, 15.9):
                painter.drawRoundedRect(QRectF(c, r, 3.8, 3.8), 1.0, 1.0)

    elif name == "eye":
        # Œil minimaliste (Preview vidéo externe)
        path = QPainterPath()
        path.moveTo(3.5, 12.0)
        path.quadTo(12.0, 4.8, 20.5, 12.0)
        path.quadTo(12.0, 19.2, 3.5, 12.0)
        painter.drawPath(path)
        painter.drawEllipse(QPointF(12.0, 12.0), 2.7, 2.7)

    elif name == "bg_gen":
        # Générateur de fonds / dégradés : cadre arrondi + trame diagonale de dégradé
        painter.drawRoundedRect(QRectF(4.2, 4.2, 15.6, 15.6), 2.8, 2.8)
        painter.drawLine(QPointF(5.6, 14.2), QPointF(14.2, 5.6))
        painter.drawLine(QPointF(7.6, 18.2), QPointF(18.2, 7.6))
        painter.drawLine(QPointF(13.2, 18.4), QPointF(18.4, 13.2))

    elif name == "bg_black":
        # Cue Fond / Noir : carré arrondi plein (remplissage net avec cadre extérieur)
        painter.drawRoundedRect(QRectF(4.5, 4.5, 15.0, 15.0), 2.8, 2.8)
        fill_col = QColor(col)
        fill_col.setAlpha(185)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_col)
        painter.drawRoundedRect(QRectF(7.6, 7.6, 8.8, 8.8), 1.4, 1.4)

    elif name == "loop":
        # Boucle continue (2 flèches de répétition)
        path_top = QPainterPath()
        path_top.moveTo(5.0, 11.0)
        path_top.lineTo(5.0, 8.5)
        path_top.quadTo(5.0, 6.0, 7.8, 6.0)
        path_top.lineTo(18.5, 6.0)
        painter.drawPath(path_top)
        painter.drawLine(QPointF(15.8, 3.6), QPointF(18.5, 6.0))
        painter.drawLine(QPointF(15.8, 8.4), QPointF(18.5, 6.0))

        path_bot = QPainterPath()
        path_bot.moveTo(19.0, 13.0)
        path_bot.lineTo(19.0, 15.5)
        path_bot.quadTo(19.0, 18.0, 16.2, 18.0)
        path_bot.lineTo(5.5, 18.0)
        painter.drawPath(path_bot)
        painter.drawLine(QPointF(8.2, 15.6), QPointF(5.5, 18.0))
        painter.drawLine(QPointF(8.2, 20.4), QPointF(5.5, 18.0))

    elif name == "next_cue":
        # Cue suivante : flèche droite + barre verticale
        poly = QPolygonF([QPointF(5.5, 6.5), QPointF(14.0, 12.0), QPointF(5.5, 17.5)])
        painter.drawPolygon(poly)
        painter.drawLine(QPointF(17.5, 6.0), QPointF(17.5, 18.0))

    elif name == "freeze":
        # Freeze / maintien dernière image : cadre + deux barres de maintien centrées
        painter.drawRoundedRect(QRectF(4.0, 5.0, 16.0, 14.0), 2.5, 2.5)
        painter.drawLine(QPointF(10.0, 9.0), QPointF(10.0, 15.0))
        painter.drawLine(QPointF(14.0, 9.0), QPointF(14.0, 15.0))

    elif name == "export":
        # Export / Copie vers dossier : bac inférieur + flèche sortante vers le haut
        tray = QPainterPath()
        tray.moveTo(4.5, 14.2)
        tray.lineTo(4.5, 17.6)
        tray.quadTo(4.5, 19.5, 6.4, 19.5)
        tray.lineTo(17.6, 19.5)
        tray.quadTo(19.5, 19.5, 19.5, 17.6)
        tray.lineTo(19.5, 14.2)
        painter.drawPath(tray)
        painter.drawLine(QPointF(12.0, 14.5), QPointF(12.0, 4.8))
        painter.drawLine(QPointF(8.2, 8.6), QPointF(12.0, 4.8))
        painter.drawLine(QPointF(15.8, 8.6), QPointF(12.0, 4.8))

    elif name == "download":
        # Enregistrer / Télécharger un fichier : bac inférieur + flèche entrante vers le bas
        tray = QPainterPath()
        tray.moveTo(4.5, 14.5)
        tray.lineTo(4.5, 17.6)
        tray.quadTo(4.5, 19.5, 6.4, 19.5)
        tray.lineTo(17.6, 19.5)
        tray.quadTo(19.5, 19.5, 19.5, 17.6)
        tray.lineTo(19.5, 14.5)
        painter.drawPath(tray)
        painter.drawLine(QPointF(12.0, 4.6), QPointF(12.0, 14.2))
        painter.drawLine(QPointF(8.2, 10.6), QPointF(12.0, 14.2))
        painter.drawLine(QPointF(15.8, 10.6), QPointF(12.0, 14.2))

    elif name == "copy":
        # Copier dans le presse-papiers : deux feuillets superposés arrondis
        painter.drawRoundedRect(QRectF(8.6, 8.4, 10.8, 11.2), 2.0, 2.0)
        back = QPainterPath()
        back.moveTo(15.4, 8.4)
        back.lineTo(15.4, 6.4)
        back.quadTo(15.4, 4.4, 13.4, 4.4)
        back.lineTo(6.6, 4.4)
        back.quadTo(4.6, 4.4, 4.6, 6.4)
        back.lineTo(4.6, 13.6)
        back.quadTo(4.6, 15.6, 6.6, 15.6)
        back.lineTo(8.6, 15.6)
        painter.drawPath(back)

    elif name == "chapter":
        # Séparateur de Chapitre : ruban / marque-page vectoriel + trait horizontal
        bm = QPainterPath()
        bm.moveTo(6.0, 4.8)
        bm.lineTo(18.0, 4.8)
        bm.lineTo(18.0, 19.6)
        bm.lineTo(12.0, 15.2)
        bm.lineTo(6.0, 19.6)
        bm.closeSubpath()
        painter.drawPath(bm)
        painter.drawLine(QPointF(9.0, 9.2), QPointF(15.0, 9.2))

    elif name == "clock":
        # Horloge / Planificateur horaire
        painter.drawEllipse(QRectF(4.2, 4.2, 15.6, 15.6))
        painter.drawLine(QPointF(12.0, 12.0), QPointF(12.0, 7.6))
        painter.drawLine(QPointF(12.0, 12.0), QPointF(15.4, 13.8))

    painter.restore()


def get_line_pixmap(
    name: str,
    color: str = "#F1F5F9",
    size: int = 18,
    stroke: float = 1.8,
) -> QPixmap:
    """Retourne un QPixmap HiDPI (2x) mis en cache pour l'icône vectorielle demandée."""
    key = (name, color.lower(), int(size), round(float(stroke), 2))
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    dpr = 2
    px = QPixmap(int(size) * dpr, int(size) * dpr)
    px.setDevicePixelRatio(float(dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    draw_line_icon(p, name, QRectF(0.0, 0.0, float(size), float(size)), color=color, stroke=stroke)
    p.end()
    _PIXMAP_CACHE[key] = px
    return px


def get_line_icon(
    name: str,
    color: str = "#F1F5F9",
    size: int = 18,
    stroke: float = 1.8,
) -> QIcon:
    """Retourne un QIcon HiDPI net pour un bouton ou un onglet PyQt6."""
    key = (name, color.lower(), int(size), round(float(stroke), 2))
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    icon = QIcon(get_line_pixmap(name, color=color, size=size, stroke=stroke))
    _ICON_CACHE[key] = icon
    return icon


def draw_numbered_output_icon(
    painter: QPainter,
    kind: str,
    number: int,
    rect: QRectF,
    color: str = "#F1F5F9",
    stroke: float = 1.75,
    badge_bg: str = "#0F172A",
):
    """Dessine une icône vectorielle HiDPI numérotée ('screen' / 'output' ou 'preview') sur grille 24x24."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    side = min(rect.width(), rect.height())
    if side <= 0:
        painter.restore()
        return
    scale = side / 24.0
    ox = rect.left() + (rect.width() - side) * 0.5
    oy = rect.top() + (rect.height() - side) * 0.5
    painter.translate(ox, oy)
    painter.scale(scale, scale)

    col = QColor(color)
    pen = QPen(col, float(stroke))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    num_txt = str(max(1, int(number)))
    k = (kind or "screen").strip().lower()

    if k in ("screen", "output", "monitor"):
        # Cadre d'écran vectoriel épuré + pied + numéro centré net
        screen_rect = QRectF(2.2, 2.4, 19.6, 14.0)
        painter.drawRoundedRect(screen_rect, 2.2, 2.2)
        painter.drawLine(QPointF(12.0, 16.4), QPointF(12.0, 20.2))
        painter.drawLine(QPointF(7.6, 20.4), QPointF(16.4, 20.4))

        font = QFont("Segoe UI", 8)
        font.setPixelSize(10 if len(num_txt) == 1 else 8)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(col)
        painter.drawText(screen_rect, Qt.AlignmentFlag.AlignCenter, num_txt)
    else:
        # Icône Preview (œil vectoriel en haut-gauche + pastille numérotée nette en bas-droite)
        eye = QPainterPath()
        eye.moveTo(2.0, 10.2)
        eye.quadTo(10.0, 3.0, 18.0, 10.2)
        eye.quadTo(10.0, 17.4, 2.0, 10.2)
        painter.drawPath(eye)
        painter.drawEllipse(QPointF(10.0, 10.2), 2.5, 2.5)

        badge_rect = QRectF(12.2, 11.4, 10.6, 10.6)
        painter.setBrush(QBrush(QColor(badge_bg)))
        badge_pen = QPen(col, max(1.2, float(stroke) * 0.85))
        painter.setPen(badge_pen)
        painter.drawEllipse(badge_rect)

        font = QFont("Segoe UI", 7)
        font.setPixelSize(8 if len(num_txt) == 1 else 7)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(col)
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, num_txt)

    painter.restore()


def get_numbered_output_pixmap(
    kind: str,
    number: int,
    color: str = "#F1F5F9",
    size: int = 18,
    stroke: float = 1.75,
    badge_bg: str = "#0F172A",
) -> QPixmap:
    """Retourne un QPixmap HiDPI (2x) mis en cache pour une icône Sortie ou Preview numérotée."""
    key = ((kind or "screen").lower(), int(number), color.lower(), int(size), round(float(stroke), 2), badge_bg.lower())
    cached = _NUMBERED_PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    dpr = 2
    px = QPixmap(int(size) * dpr, int(size) * dpr)
    px.setDevicePixelRatio(float(dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    draw_numbered_output_icon(
        p,
        kind,
        int(number),
        QRectF(0.0, 0.0, float(size), float(size)),
        color=color,
        stroke=stroke,
        badge_bg=badge_bg,
    )
    p.end()
    _NUMBERED_PIXMAP_CACHE[key] = px
    return px


def get_numbered_output_icon(
    kind: str,
    number: int,
    color: str = "#F1F5F9",
    size: int = 18,
    stroke: float = 1.75,
    badge_bg: str = "#0F172A",
) -> QIcon:
    """Retourne un QIcon HiDPI net pour un bouton Sortie Vidéo ou Preview numéroté (1, 2, 3...)."""
    key = ((kind or "screen").lower(), int(number), color.lower(), int(size), round(float(stroke), 2), badge_bg.lower())
    cached = _NUMBERED_ICON_CACHE.get(key)
    if cached is not None:
        return cached
    icon = QIcon(
        get_numbered_output_pixmap(
            kind,
            int(number),
            color=color,
            size=size,
            stroke=stroke,
            badge_bg=badge_bg,
        )
    )
    _NUMBERED_ICON_CACHE[key] = icon
    return icon


def _clean_and_crop_logo_qimage(src_img: QImage) -> QImage:
    """Rend transparent un éventuel fond blanc extérieur (en préservant le blanc intérieur du logo)
    puis recadre au plus juste autour des pixels visibles du logo."""
    if src_img.isNull():
        return src_img
    rgba = src_img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    if w <= 2 or h <= 2:
        return rgba

    # Vérifier si les 4 coins sont blancs opaques (fond uni à détourer proprement)
    corners = [
        rgba.pixelColor(0, 0),
        rgba.pixelColor(w - 1, 0),
        rgba.pixelColor(0, h - 1),
        rgba.pixelColor(w - 1, h - 1),
    ]
    has_opaque_white_bg = any(
        c.alpha() >= 240 and c.red() >= 240 and c.green() >= 240 and c.blue() >= 240
        for c in corners
    )
    # Si le PNG possède déjà un fond transparent propre, conserver ses pixels et son alpha d'origine intacts
    if not has_opaque_white_bg:
        return src_img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    if max(w, h) > 512:
        rgba = rgba.scaled(
            512,
            512,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ).convertToFormat(QImage.Format.Format_RGBA8888)
        w, h = rgba.width(), rgba.height()

    bpl = rgba.bytesPerLine()
    byte_count = bpl * h
    ptr = rgba.constBits()
    try:
        ptr.setsize(byte_count)
    except Exception:
        pass
    raw = bytes(ptr[:byte_count]) if hasattr(ptr, "__getitem__") else ptr.asstring(byte_count)
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, bpl // 4, 4))[:, :w, :].copy()

    if has_opaque_white_bg:
        # Flood-fill depuis les 4 bords extérieurs uniquement (préserve le disque blanc interne du logo)
        is_bg_cand = (
            (arr[..., 3] >= 235)
            & (arr[..., 0] >= 238)
            & (arr[..., 1] >= 238)
            & (arr[..., 2] >= 238)
        )
        visited = np.zeros((h, w), dtype=np.bool_)
        q = deque()
        for x in range(w):
            if is_bg_cand[0, x]:
                visited[0, x] = True
                q.append((0, x))
            if is_bg_cand[h - 1, x] and not visited[h - 1, x]:
                visited[h - 1, x] = True
                q.append((h - 1, x))
        for y in range(1, h - 1):
            if is_bg_cand[y, 0] and not visited[y, 0]:
                visited[y, 0] = True
                q.append((y, 0))
            if is_bg_cand[y, w - 1] and not visited[y, w - 1]:
                visited[y, w - 1] = True
                q.append((y, w - 1))

        while q:
            cy, cx = q.popleft()
            if cy > 0 and not visited[cy - 1, cx] and is_bg_cand[cy - 1, cx]:
                visited[cy - 1, cx] = True
                q.append((cy - 1, cx))
            if cy + 1 < h and not visited[cy + 1, cx] and is_bg_cand[cy + 1, cx]:
                visited[cy + 1, cx] = True
                q.append((cy + 1, cx))
            if cx > 0 and not visited[cy, cx - 1] and is_bg_cand[cy, cx - 1]:
                visited[cy, cx - 1] = True
                q.append((cy, cx - 1))
            if cx + 1 < w and not visited[cy, cx + 1] and is_bg_cand[cy, cx + 1]:
                visited[cy, cx + 1] = True
                q.append((cy, cx + 1))

        arr[visited, 3] = 0

    # Recadrage automatique au plus juste autour des pixels non transparents
    ys, xs = np.where(arr[..., 3] > 12)
    if ys.size > 0 and xs.size > 0:
        pad = max(2, int(round(min(w, h) * 0.02)))
        y0 = max(0, int(ys.min()) - pad)
        y1 = min(h - 1, int(ys.max()) + pad)
        x0 = max(0, int(xs.min()) - pad)
        x1 = min(w - 1, int(xs.max()) + pad)
        arr = arr[y0 : y1 + 1, x0 : x1 + 1, :]

    arr_c = np.ascontiguousarray(arr, dtype=np.uint8)
    out = QImage(
        arr_c.tobytes(),
        arr_c.shape[1],
        arr_c.shape[0],
        arr_c.shape[1] * 4,
        QImage.Format.Format_RGBA8888,
    )
    return out.copy()


def get_qstack_logo_image() -> Optional[QImage]:
    """Charge (et met en cache) le logo QStack PNG haute netteté de façon portable
    (PyInstaller _MEIPASS, dossier de l'exécutable/_internal ou dossier source / assets/)."""
    global _QSTACK_LOGO_IMAGE_CACHE, _QSTACK_LOGO_LOADED
    if _QSTACK_LOGO_LOADED:
        return _QSTACK_LOGO_IMAGE_CACHE
    _QSTACK_LOGO_LOADED = True

    search_roots = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            search_roots.append(meipass)
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        search_roots.append(exe_dir)
        search_roots.append(os.path.join(exe_dir, "_internal"))
    search_roots.append(os.path.dirname(os.path.abspath(__file__)))

    candidates = []
    for root in search_roots:
        candidates.append(os.path.join(root, "qstack_logo.png"))
        candidates.append(os.path.join(root, "assets", "qstack_logo.png"))

    for cand in candidates:
        if cand and os.path.isfile(cand):
            img = QImage(cand)
            if not img.isNull():
                _QSTACK_LOGO_IMAGE_CACHE = _clean_and_crop_logo_qimage(img)
                return _QSTACK_LOGO_IMAGE_CACHE
    return None


def draw_qstack_logo_png(painter: QPainter, rect: QRectF) -> bool:
    """Dessine le logo QStack PNG haute qualité centré dans `rect` en préservant le ratio.
    Utilise un rééchantillonnage SmoothTransformation (area-filter) aux tailles réduites pour une netteté optimale.
    Retourne True si le PNG a été dessiné, False sinon (permet un repli vectoriel propre)."""
    img = get_qstack_logo_image()
    if img is None or img.isNull() or rect.width() <= 0 or rect.height() <= 0:
        return False
    iw = float(img.width())
    ih = float(img.height())
    if iw <= 0 or ih <= 0:
        return False
    scale = min(rect.width() / iw, rect.height() / ih)
    dw = iw * scale
    dh = ih * scale
    dst = QRectF(
        rect.left() + (rect.width() - dw) * 0.5,
        rect.top() + (rect.height() - dh) * 0.5,
        dw,
        dh,
    )

    # Pré-redimensionner avec SmoothTransformation (qualité supérieure au bilinéaire lors d'une forte réduction)
    dpr = 1.0
    try:
        dev = painter.device()
        if dev is not None and hasattr(dev, "devicePixelRatioF"):
            dpr = max(1.0, float(dev.devicePixelRatioF()))
    except Exception:
        dpr = 1.0
    tw = max(1, int(round(dw * dpr)))
    th = max(1, int(round(dh * dpr)))
    draw_img = img
    if tw < img.width() * 0.85 or th < img.height() * 0.85:
        cache_key = (tw, th)
        cached = _QSTACK_LOGO_SCALED_CACHE.get(cache_key)
        if cached is None:
            cached = img.scaled(
                tw,
                th,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            if len(_QSTACK_LOGO_SCALED_CACHE) > 24:
                _QSTACK_LOGO_SCALED_CACHE.clear()
            _QSTACK_LOGO_SCALED_CACHE[cache_key] = cached
        draw_img = cached

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawImage(dst, draw_img)
    painter.restore()
    return True
