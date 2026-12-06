# -*- coding: utf-8 -*-
"""
WinStage Studio - Moteur Vidéo OpenGL (GPU 60 FPS), Homographie Projective 3x3,
Masques Vectoriels (Découpe, Additif, Effets Localisés FX) & Fenêtre de Sortie
- Rendu matériel via QOpenGLWidget + Shaders GLSL (sans OpenCV CPU)
- Déformation 4 coins (Corner Pin / Keystone) par matrice d'homographie projective 3x3 en GLSL
  garantissant une perspective exacte sans aucune cassure diagonale
- Gestion de la pile de Layers (de bas en haut) avec Opacité Maître et Blend Modes OpenGL :
  Normal, Add (Superposition), Multiply, Screen
- Masques Vectoriels (Triangle 3 pts, Rectangle 4 pts, Polygone N-pts, Cercle/Ellipse)
  avec Shade/Feather progressif et 3 modes : Soustractif (Découpe), Additif (Couleur),
  et Effets Localisés (FX : Flou, Luminosité, Contraste, Saturation, Chrominance/Teinte)
- Fenêtre de Sortie Vidéo (Output) sans bordure, fond strictement noir par défaut,
  envoyable en plein écran sur un second écran ou vidéoprojecteur.
"""

from collections import deque
from typing import Dict, List, Optional, Tuple
import ctypes
import math
import os
import sys
import time
import weakref
import numpy as np

from PyQt6.QtCore import Qt, QPointF, QRectF, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QImageIOHandler,
    QImageReader,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QBrush,
    QPolygonF,
)
from PyQt6.QtWidgets import QApplication, QMenu, QWidget, QVBoxLayout
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
from OpenGL import GL

from models import (
    MASK_UV_MAX,
    MASK_UV_MIN,
    ProjectModel,
    ProjectionSurface,
    VectorMask,
    clamp_mask_uv,
)
from mask_renderer import GLOBAL_MASK_CACHE, hex_to_rgb_floats
from line_icons import draw_qstack_logo_png


# ==============================================================================
# CALCUL D'HOMOGRAPHIE PROJECTIVE 3x3 (PUR NUMPY - ZÉRO OPENCV)
# ==============================================================================
def compute_homography_3x3(
    src_pts: List[Tuple[float, float]],
    dst_pts: List[Tuple[float, float]],
) -> np.ndarray:
    """Calcule la matrice d'homographie projective 3x3 H telle que dst ~ H * src
    par résolution directe du système DLT à 8 degrés de liberté (sans OpenCV)."""
    A = np.zeros((8, 8), dtype=np.float64)
    b = np.zeros((8,), dtype=np.float64)

    for i in range(4):
        x, y = src_pts[i]
        u, v = dst_pts[i]
        A[2 * i] = [x, y, 1.0, 0.0, 0.0, 0.0, -x * u, -y * u]
        b[2 * i] = u
        A[2 * i + 1] = [0.0, 0.0, 0.0, x, y, 1.0, -x * v, -y * v]
        b[2 * i + 1] = v

    try:
        h = np.linalg.solve(A, b)
        H = np.array(
            [
                [h[0], h[1], h[2]],
                [h[3], h[4], h[5]],
                [h[6], h[7], 1.0],
            ],
            dtype=np.float64,
        )
    except np.linalg.LinAlgError:
        H = np.eye(3, dtype=np.float64)
    return H


def compute_surface_homographies(surface: ProjectionSurface) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Retourne :
    - H_norm : homographie 3x3 de l'espace UV [0..1]^2 vers l'espace écran normalisé [0..1]^2
    - H_inv_norm : homographie inverse 3x3 (écran normalisé [0..1]^2 -> UV texture [0..1]^2) pour le Shader GLSL
    - H_display : matrice 3x3 mise à l'échelle pour l'affichage des coefficients dans l'éditeur de mapping.
    """
    rw = max(1.0, float(surface.ref_width))
    rh = max(1.0, float(surface.ref_height))

    uv_corners = [
        (0.0, 0.0),  # Haut-Gauche (TL)
        (1.0, 0.0),  # Haut-Droite (TR)
        (0.0, 1.0),  # Bas-Gauche (BL)
        (1.0, 1.0),  # Bas-Droite (BR)
    ]
    dst_norm = [
        (surface.tl_x / rw, surface.tl_y / rh),
        (surface.tr_x / rw, surface.tr_y / rh),
        (surface.bl_x / rw, surface.bl_y / rh),
        (surface.br_x / rw, surface.br_y / rh),
    ]

    H_norm = compute_homography_3x3(uv_corners, dst_norm)
    try:
        H_inv_norm = np.linalg.inv(H_norm)
        if abs(H_inv_norm[2, 2]) > 1e-9:
            H_inv_norm = H_inv_norm / H_inv_norm[2, 2]
    except np.linalg.LinAlgError:
        H_inv_norm = np.eye(3, dtype=np.float64)

    # Matrice d'affichage représentative (échelle pixel normalisée style Millumin)
    src_px = [(0.0, 0.0), (rw, 0.0), (0.0, rh), (rw, rh)]
    dst_px = [
        (float(surface.tl_x), float(surface.tl_y)),
        (float(surface.tr_x), float(surface.tr_y)),
        (float(surface.bl_x), float(surface.bl_y)),
        (float(surface.br_x), float(surface.br_y)),
    ]
    H_px = compute_homography_3x3(src_px, dst_px)
    return H_norm, H_inv_norm, H_px


# ==============================================================================
# SHADERS GLSL (PERSPECTIVE 4 COINS + MASQUES VECTORIELS & EFFETS LOCALISÉS FX)
# ==============================================================================
VERTEX_SHADER_GLSL = """
#version 120
attribute vec2 a_pos;
varying vec2 v_screen_uv;

void main() {
    // a_pos est dans [-1.0 .. 1.0] ; v_screen_uv dans [0.0 .. 1.0] avec (0,0) en haut à gauche
    v_screen_uv = vec2((a_pos.x + 1.0) * 0.5, (1.0 - a_pos.y) * 0.5);
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

FRAGMENT_SHADER_GLSL = """
#version 120
varying vec2 v_screen_uv;

uniform mat3 u_inv_homography;
uniform sampler2D u_texture;
uniform sampler2D u_mask_tex;
uniform sampler2D u_cutout_tex;
uniform float u_opacity;
uniform int u_render_mode;   // 0 = Vidéo/Image, 1 = Mire cadrage, 2 = Mire calibration, 3 = Masque Découpe/Couleur, 4 = Masque Effet Localisé (FX)
uniform int u_has_texture;
uniform int u_has_cutout;
uniform float u_cutout_opacity;
uniform vec3 u_mask_color;
uniform vec4 u_fx_params1;   // x = blur [0..1], y = brightness [-1..1], z = contrast [0..2.5], w = saturation [0..2.5]
uniform float u_fx_hue_rad;  // rotation de teinte en radians
uniform vec4 u_media_xform;  // x = pos_x [-1..1], y = pos_y [-1..1], z = scale_x [0.1..4], w = scale_y [0.1..4]
uniform float u_media_rot_rad;
uniform float u_media_aspect;
uniform vec3 u_media_bcs;    // x = brightness [-1..1], y = contrast [0..2], z = saturation [0..2]
uniform vec4 u_soft_edge;    // x = left, y = right, z = top, w = bottom [0.0 .. 0.5]
uniform float u_soft_edge_gamma; // courbe / gamma Soft-Edge [0.5 .. 4.0]

float soft_edge_ramp(float dist, float width, float gamma_exp) {
    if (width <= 0.0005) {
        return 1.0;
    }
    float t = clamp(dist / width, 0.0, 1.0);
    if (t <= 0.0001) {
        return 0.0;
    }
    if (t >= 0.9999) {
        return 1.0;
    }
    float g = clamp(gamma_exp, 0.5, 4.0);
    if (t < 0.5) {
        return 0.5 * pow(max(0.0001, 2.0 * t), g);
    }
    return 1.0 - 0.5 * pow(max(0.0001, 2.0 * (1.0 - t)), g);
}

float compute_soft_edge_factor(vec2 uv) {
    float fl = soft_edge_ramp(uv.x, u_soft_edge.x, u_soft_edge_gamma);
    float fr = soft_edge_ramp(1.0 - uv.x, u_soft_edge.y, u_soft_edge_gamma);
    float ft = soft_edge_ramp(uv.y, u_soft_edge.z, u_soft_edge_gamma);
    float fb = soft_edge_ramp(1.0 - uv.y, u_soft_edge.w, u_soft_edge_gamma);
    return fl * fr * ft * fb;
}

vec2 transform_media_uv(vec2 uv) {
    vec2 p = uv - vec2(0.5, 0.5) - u_media_xform.xy;
    if (abs(u_media_rot_rad) > 0.0005) {
        float asp = max(0.25, u_media_aspect);
        p.x *= asp;
        float c = cos(-u_media_rot_rad);
        float s = sin(-u_media_rot_rad);
        p = vec2(p.x * c - p.y * s, p.x * s + p.y * c);
        p.x /= asp;
    }
    vec2 sc = max(vec2(0.05, 0.05), u_media_xform.zw);
    p = p / sc;
    return p + vec2(0.5, 0.5);
}

vec3 apply_media_bcs(vec3 rgb) {
    rgb = rgb + vec3(u_media_bcs.x);
    rgb = (rgb - 0.5) * u_media_bcs.y + 0.5;
    float luma = dot(rgb, vec3(0.299, 0.587, 0.114));
    rgb = mix(vec3(luma), rgb, u_media_bcs.z);
    return clamp(rgb, 0.0, 1.0);
}

vec3 apply_hue_shift(vec3 col, float hue_rad) {
    if (abs(hue_rad) < 0.001) return col;
    vec3 k = vec3(0.577350269, 0.577350269, 0.577350269);
    float cos_a = cos(hue_rad);
    float sin_a = sin(hue_rad);
    return col * cos_a + cross(k, col) * sin_a + k * dot(k, col) * (1.0 - cos_a);
}

vec3 apply_fx_color(vec3 rgb) {
    // 1. Luminosité (Brightness)
    rgb = rgb + vec3(u_fx_params1.y);
    // 2. Contraste
    rgb = (rgb - 0.5) * u_fx_params1.z + 0.5;
    // 3. Saturation
    float luma = dot(rgb, vec3(0.299, 0.587, 0.114));
    rgb = mix(vec3(luma), rgb, u_fx_params1.w);
    // 4. Chrominance / Teinte (Hue Shift)
    rgb = apply_hue_shift(rgb, u_fx_hue_rad);
    return clamp(rgb, 0.0, 1.0);
}

vec4 sample_blurred_texture(vec2 uv, float blur_amt) {
    if (blur_amt <= 0.005) {
        return texture2D(u_texture, uv);
    }
    vec2 r1 = vec2(blur_amt * 0.014, blur_amt * 0.025);
    vec2 r2 = r1 * 2.0;
    vec4 acc = texture2D(u_texture, uv) * 0.20;
    acc += texture2D(u_texture, clamp(uv + vec2( r1.x,  0.0), 0.0, 1.0)) * 0.11;
    acc += texture2D(u_texture, clamp(uv + vec2(-r1.x,  0.0), 0.0, 1.0)) * 0.11;
    acc += texture2D(u_texture, clamp(uv + vec2( 0.0,  r1.y), 0.0, 1.0)) * 0.11;
    acc += texture2D(u_texture, clamp(uv + vec2( 0.0, -r1.y), 0.0, 1.0)) * 0.11;
    acc += texture2D(u_texture, clamp(uv + vec2( r1.x,  r1.y), 0.0, 1.0)) * 0.06;
    acc += texture2D(u_texture, clamp(uv + vec2(-r1.x,  r1.y), 0.0, 1.0)) * 0.06;
    acc += texture2D(u_texture, clamp(uv + vec2( r1.x, -r1.y), 0.0, 1.0)) * 0.06;
    acc += texture2D(u_texture, clamp(uv + vec2(-r1.x, -r1.y), 0.0, 1.0)) * 0.06;
    acc += texture2D(u_texture, clamp(uv + vec2( r2.x,  0.0), 0.0, 1.0)) * 0.03;
    acc += texture2D(u_texture, clamp(uv + vec2(-r2.x,  0.0), 0.0, 1.0)) * 0.03;
    acc += texture2D(u_texture, clamp(uv + vec2( 0.0,  r2.y), 0.0, 1.0)) * 0.03;
    acc += texture2D(u_texture, clamp(uv + vec2( 0.0, -r2.y), 0.0, 1.0)) * 0.03;
    return acc;
}

vec3 compute_test_grid_color(vec2 uv, int full_calib) {
    // Mire de calage 100 % GPU (fragment shader) : grille carrée, cercles concentriques,
    // diagonales, cadres de sécurité et repères de bords/coins haute précision (zéro texture CPU)
    float asp = max(0.25, u_media_aspect);
    vec2 centered = (uv - vec2(0.5, 0.5)) * vec2(asp, 1.0);
    float dist = length(centered);

    // Fond ardoise profond contrasté avec léger vignettage pour la lisibilité en projection
    vec3 col = vec3(0.055, 0.072, 0.105) * (1.0 - 0.18 * clamp(dist, 0.0, 1.0));

    // Grille carrée compensée par le ratio (ex. 16x9 en 16:9, 12x9 en 4:3) + sous-grille fine 2x
    float cells_y = 9.0;
    float cells_x = max(4.0, floor(cells_y * asp + 0.5));
    vec2 sub_uv = uv * vec2(cells_x * 2.0, cells_y * 2.0);
    vec2 f_sub = abs(fract(sub_uv - 0.5) - 0.5);
    float line_sub = min(f_sub.x, f_sub.y);
    if (line_sub < 0.028) {
        col = mix(col, vec3(0.14, 0.25, 0.36), 0.55);
    }

    vec2 grid_uv = uv * vec2(cells_x, cells_y);
    vec2 f_grid = abs(fract(grid_uv - 0.5) - 0.5);
    float line_grid = min(f_grid.x, f_grid.y);
    if (line_grid < 0.026) {
        col = mix(col, vec3(0.24, 0.76, 0.94), 0.80);
    }

    // Cadres Action Safe (90 %) & Title Safe (80 %)
    float d_safe90 = min(min(abs(uv.x - 0.05), abs(uv.x - 0.95)), min(abs(uv.y - 0.05), abs(uv.y - 0.95)));
    if (d_safe90 < 0.0018 && uv.x >= 0.048 && uv.x <= 0.952 && uv.y >= 0.048 && uv.y <= 0.952) {
        col = mix(col, vec3(0.95, 0.78, 0.32), 0.72);
    }
    float d_safe80 = min(min(abs(uv.x - 0.10), abs(uv.x - 0.90)), min(abs(uv.y - 0.10), abs(uv.y - 0.90)));
    if (d_safe80 < 0.0015 && uv.x >= 0.098 && uv.x <= 0.902 && uv.y >= 0.098 && uv.y <= 0.902) {
        col = mix(col, vec3(0.56, 0.78, 0.98), 0.55);
    }

    // Diagonales exactes coin-à-coin + axes centraux (croix de visée)
    float diag1 = abs(uv.x - uv.y);
    float diag2 = abs((1.0 - uv.x) - uv.y);
    float axis_x = abs(uv.x - 0.5);
    float axis_y = abs(uv.y - 0.5);
    if (diag1 < 0.0022 || diag2 < 0.0022) {
        col = vec3(0.28, 0.92, 0.64);
    }
    if (axis_x < 0.0020 || axis_y < 0.0020) {
        col = vec3(0.96, 0.98, 1.0);
    }

    // Rayons angulaires tous les 15° en mode calibration complète
    if (full_calib == 1) {
        float angle = atan(centered.y, centered.x);
        float ray = abs(fract(angle / 0.261799 - 0.5) - 0.5);
        if (ray < 0.016 && dist > 0.06 && dist < 0.48) {
            col = mix(col, vec3(0.32, 0.85, 0.78), 0.45);
        }
    }

    // Cercles concentriques géométriquement exacts (r = 0.12, 0.24, 0.36, 0.48)
    float c_ring = min(
        min(abs(dist - 0.12), abs(dist - 0.24)),
        min(abs(dist - 0.36), abs(dist - 0.48))
    );
    if (c_ring < 0.0032) {
        col = vec3(0.92, 0.98, 0.96);
    }
    // Cible centrale (viseur)
    if (dist < 0.022) {
        col = vec3(0.20, 0.96, 0.48);
    } else if (abs(dist - 0.045) < 0.003) {
        col = vec3(0.98, 0.82, 0.28);
    }

    // Repères de zone Soft-Edge (lignes ambrées fines indiquant la limite interne de chaque fondu)
    if (u_soft_edge.x > 0.001 && abs(uv.x - u_soft_edge.x) < 0.0020) {
        col = vec3(0.98, 0.68, 0.20);
    }
    if (u_soft_edge.y > 0.001 && abs((1.0 - uv.x) - u_soft_edge.y) < 0.0020) {
        col = vec3(0.98, 0.68, 0.20);
    }
    if (u_soft_edge.z > 0.001 && abs(uv.y - u_soft_edge.z) < 0.0020) {
        col = vec3(0.98, 0.68, 0.20);
    }
    if (u_soft_edge.w > 0.001 && abs((1.0 - uv.y) - u_soft_edge.w) < 0.0020) {
        col = vec3(0.98, 0.68, 0.20);
    }

    // Repères de bords et équerres de coins haute visibilité (TL=Cyan, TR=Ambre, BL=Rose, BR=Vert)
    float border_x = min(uv.x, 1.0 - uv.x);
    float border_y = min(uv.y, 1.0 - uv.y);
    float border = min(border_x, border_y);
    if (border < 0.0038) {
        col = vec3(0.20, 0.95, 0.48);
    }
    // Équerres d'angle (L-brackets) dans les 4 coins pour alignement projecteur au pixel
    bool in_corner_box = (border_x < 0.060 && border_y < 0.095);
    bool on_bracket = (border_x < 0.0085 && border_y < 0.095) || (border_y < 0.0135 && border_x < 0.060);
    if (in_corner_box && on_bracket) {
        if (uv.x < 0.5 && uv.y < 0.5) {
            col = vec3(0.30, 0.90, 1.00);  // Haut-Gauche : Cyan
        } else if (uv.x >= 0.5 && uv.y < 0.5) {
            col = vec3(1.00, 0.78, 0.24);  // Haut-Droite : Ambre
        } else if (uv.x < 0.5 && uv.y >= 0.5) {
            col = vec3(0.96, 0.44, 0.74);  // Bas-Gauche : Magenta
        } else {
            col = vec3(0.28, 0.98, 0.50);  // Bas-Droite : Vert
        }
    }
    return col;
}

void main() {
    // Projection inverse exacte par matrice d'homographie 3x3 (zéro cassure diagonale)
    vec3 proj = u_inv_homography * vec3(v_screen_uv, 1.0);
    if (abs(proj.z) < 1e-6) {
        discard;
    }
    vec2 uv = proj.xy / proj.z;

    // Découpage net hors du quadrilatère déformé 4 coins
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
        discard;
    }

    // Facteur de fondu Soft-Edge GPU (4 bords indépendants + courbe/gamma)
    float se_factor = compute_soft_edge_factor(uv);

    // Mode 0 : Rendu standard d'un Layer Vidéo ou Image (avec réglages locaux, découpe & Soft-Edge)
    if (u_render_mode == 0) {
        if (u_has_texture == 1) {
            vec2 m_uv = transform_media_uv(uv);
            if (m_uv.x < 0.0 || m_uv.x > 1.0 || m_uv.y < 0.0 || m_uv.y > 1.0) {
                discard;
            }
            vec4 texColor = texture2D(u_texture, m_uv);
            texColor.rgb = apply_media_bcs(texColor.rgb);
            float cut_factor = 1.0;
            if (u_has_cutout == 1) {
                float cut_a = clamp(texture2D(u_cutout_tex, uv).a * u_cutout_opacity, 0.0, 1.0);
                cut_factor = 1.0 - cut_a;
            }
            float out_a = texColor.a * u_opacity * cut_factor * se_factor;
            if (out_a <= 0.001) {
                discard;
            }
            gl_FragColor = vec4(texColor.rgb, out_a);
        } else {
            discard;
        }
        return;
    }

    // Mode 3 : Masque Vectoriel Soustractif (Découpe noire) ou Additif (Cache coloré avec Shade/Feather)
    if (u_render_mode == 3) {
        float m_alpha = texture2D(u_mask_tex, uv).a * u_opacity * se_factor;
        if (u_has_cutout == 1) {
            float cut_a = clamp(texture2D(u_cutout_tex, uv).a * u_cutout_opacity, 0.0, 1.0);
            m_alpha *= (1.0 - cut_a);
        }
        if (m_alpha <= 0.001) {
            discard;
        }
        gl_FragColor = vec4(u_mask_color, m_alpha);
        return;
    }

    // Mode 4 : Masque Vectoriel d'Effet Localisé (FX : Flou, Luminosité, Contraste, Saturation, Teinte)
    if (u_render_mode == 4) {
        float m_alpha = texture2D(u_mask_tex, uv).a * u_opacity * se_factor;
        if (u_has_cutout == 1) {
            float cut_a = clamp(texture2D(u_cutout_tex, uv).a * u_cutout_opacity, 0.0, 1.0);
            m_alpha *= (1.0 - cut_a);
        }
        if (m_alpha <= 0.002) {
            discard;
        }
        if (u_has_texture == 1) {
            vec2 m_uv = transform_media_uv(uv);
            if (m_uv.x < 0.0 || m_uv.x > 1.0 || m_uv.y < 0.0 || m_uv.y > 1.0) {
                discard;
            }
            vec4 bCol = sample_blurred_texture(m_uv, u_fx_params1.x);
            vec3 fxRgb = apply_fx_color(apply_media_bcs(bCol.rgb));
            gl_FragColor = vec4(fxRgb, bCol.a * m_alpha);
        } else {
            // Aperçu de l'effet localisé sur la mire GPU lorsqu'aucune vidéo n'est en lecture
            vec3 baseCol = compute_test_grid_color(uv, 1);
            if (u_fx_params1.x > 0.01) {
                vec3 c1 = compute_test_grid_color(clamp(uv + vec2(0.012 * u_fx_params1.x, 0.0), 0.0, 1.0), 1);
                vec3 c2 = compute_test_grid_color(clamp(uv - vec2(0.012 * u_fx_params1.x, 0.0), 0.0, 1.0), 1);
                vec3 c3 = compute_test_grid_color(clamp(uv + vec2(0.0, 0.020 * u_fx_params1.x), 0.0, 1.0), 1);
                vec3 c4 = compute_test_grid_color(clamp(uv - vec2(0.0, 0.020 * u_fx_params1.x), 0.0, 1.0), 1);
                baseCol = (baseCol * 0.36) + (c1 + c2 + c3 + c4) * 0.16;
            }
            vec3 fxRgb = apply_fx_color(baseCol);
            gl_FragColor = vec4(fxRgb, m_alpha);
        }
        return;
    }

    // Modes 1 & 2 : Mire complète QStack (Logo QStack + Colorimétrie + Luminosité + Grille) avec Soft-Edge GPU
    if (u_has_texture == 1) {
        vec4 mireCol = texture2D(u_texture, uv);
        vec3 rgb = mireCol.rgb;
        if ((u_soft_edge.x > 0.001 && abs(uv.x - u_soft_edge.x) < 0.0018)
            || (u_soft_edge.y > 0.001 && abs((1.0 - uv.x) - u_soft_edge.y) < 0.0018)
            || (u_soft_edge.z > 0.001 && abs(uv.y - u_soft_edge.z) < 0.0018)
            || (u_soft_edge.w > 0.001 && abs((1.0 - uv.y) - u_soft_edge.w) < 0.0018)) {
            rgb = vec3(0.98, 0.68, 0.20);
        }
        float out_a = mireCol.a * u_opacity * se_factor;
        if (out_a <= 0.001) {
            discard;
        }
        gl_FragColor = vec4(rgb, out_a);
        return;
    }
    vec3 col = compute_test_grid_color(uv, (u_render_mode == 2) ? 1 : 0);
    float fallback_a = 0.94 * u_opacity * se_factor;
    if (fallback_a <= 0.001) {
        discard;
    }
    gl_FragColor = vec4(col, fallback_a);
}
"""


# ==============================================================================
# GÉNÉRATEUR DE MIRE DE CALIBRATION HD 1920×1080 QSTACK (GRILLE, BARRES COULEUR,
# RAMPE DE LUMINOSITÉ & LOGOTYPE QSTACK VECTORIEL AU CENTRE)
# ==============================================================================
_CALIBRATION_TEST_IMAGE_CACHE: Optional[QImage] = None


def _mire_iso_diamond(cx: float, cy: float, rx: float, ry: float, round_t: float = 0.17) -> QPainterPath:
    pts = [
        QPointF(cx, cy - ry),
        QPointF(cx + rx, cy),
        QPointF(cx, cy + ry),
        QPointF(cx - rx, cy),
    ]
    path = QPainterPath()
    for i in range(4):
        prev_pt = pts[(i - 1) % 4]
        cur_pt = pts[i]
        next_pt = pts[(i + 1) % 4]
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


def _mire_draw_iso_slab(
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
    top_path = _mire_iso_diamond(cx, cy, rx, ry, round_t)
    bot_path = _mire_iso_diamond(cx, cy + thickness, rx, ry, round_t)
    span_x = rx * (1.0 - round_t * 0.45)
    wall_path = QPainterPath()
    wall_path.addRect(QRectF(cx - span_x, cy, span_x * 2.0, thickness))
    side_path = bot_path.united(wall_path)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(side_color))
    painter.drawPath(side_path)
    painter.setBrush(QBrush(top_color))
    painter.drawPath(top_path)


def _draw_qstack_logo_on_mire(painter: QPainter, rect: QRectF):
    """Dessine le logotype vectoriel isométrique QStack (4 calques + cavité + triangle menthe)."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = min(rect.width(), rect.height())
    cx = rect.center().x()
    cy_mid = rect.center().y() - s * 0.02
    rx = s * 0.415
    ry = s * 0.252

    # 1. Couche inférieure + queue du Q
    cy_0 = cy_mid + s * 0.175
    _mire_draw_iso_slab(painter, cx, cy_0, rx, ry, s * 0.115, QColor("#787d83"), QColor("#6d7278"))
    q_start = QPointF(cx + rx * 0.36, cy_0 + ry * 0.36)
    q_end = QPointF(cx + rx * 0.77, cy_0 + ry * 0.78)
    tail_w = max(2.0, s * 0.145)
    painter.setPen(QPen(QColor("#64696f"), tail_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(q_start.x(), q_start.y() + s * 0.022), QPointF(q_end.x(), q_end.y() + s * 0.022))
    painter.setPen(QPen(QColor("#73787e"), tail_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(q_start, q_end)

    # 2. Couche 2
    _mire_draw_iso_slab(painter, cx, cy_mid + s * 0.058, rx, ry, s * 0.072, QColor("#b2b7bd"), QColor("#a1a6ac"))
    # 3. Couche 3
    _mire_draw_iso_slab(painter, cx, cy_mid - s * 0.042, rx, ry, s * 0.072, QColor("#9ea3a9"), QColor("#8e9399"))
    # 4. Couche supérieure argent
    cy_3 = cy_mid - s * 0.150
    _mire_draw_iso_slab(painter, cx, cy_3, rx, ry, s * 0.082, QColor("#dce0e4"), QColor("#c6cbd1"))

    # 5. Cavité circulaire blanche encastrée
    c_rx = rx * 0.455
    c_ry = rx * 0.405
    socket_path = QPainterPath()
    socket_path.addEllipse(QRectF(cx - c_rx, cy_3 - c_ry, c_rx * 2.0, c_ry * 2.0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor("#adb2b8")))
    painter.drawPath(socket_path)

    painter.save()
    painter.setClipPath(socket_path)
    painter.setBrush(QBrush(QColor("#ffffff")))
    painter.drawEllipse(QRectF(cx - c_rx * 0.98, cy_3 - c_ry * 0.84, c_rx * 1.96, c_ry * 1.96))
    painter.restore()

    # 6. Triangle vert/menthe pointant vers le bas
    tri_cy = cy_3 + s * 0.012
    tri_w = s * 0.088
    t_pts = [
        QPointF(cx - tri_w, tri_cy - s * 0.040),
        QPointF(cx + tri_w, tri_cy - s * 0.040),
        QPointF(cx, tri_cy + s * 0.068),
    ]
    tri_path = QPainterPath()
    rt = 0.20
    for i in range(3):
        p_prev = t_pts[(i - 1) % 3]
        p_cur = t_pts[i]
        p_next = t_pts[(i + 1) % 3]
        p_in = QPointF(p_cur.x() + (p_prev.x() - p_cur.x()) * rt, p_cur.y() + (p_prev.y() - p_cur.y()) * rt)
        p_out = QPointF(p_cur.x() + (p_next.x() - p_cur.x()) * rt, p_cur.y() + (p_next.y() - p_cur.y()) * rt)
        if i == 0:
            tri_path.moveTo(p_in)
        else:
            tri_path.lineTo(p_in)
        tri_path.quadTo(p_cur, p_out)
    tri_path.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor("#10b981")))
    painter.drawPath(tri_path)
    painter.restore()


def _get_qstack_calibration_base_image() -> QImage:
    """Génère (et met en cache une seule fois) la mire de calibration de base 1920×1080 QStack :
    - Fond noir pur, grille carrée précise (80×80 px), diagonales de cadrage et bordure blanche nette
    - Cercle central à contour blanc contenant :
      * Haut : 8 barres colorimétriques SMPTE/EBU (Blanc, Jaune, Cyan, Vert, Magenta, Rouge, Bleu, Noir)
      * Centre : Bande sombre avec logotype vectoriel QStack + typographie QStack
      * Bas : 8 paliers de luminosité / niveaux de gris du Noir pur (0 %) au Blanc pur (100 %)."""
    global _CALIBRATION_TEST_IMAGE_CACHE
    if _CALIBRATION_TEST_IMAGE_CACHE is not None and not _CALIBRATION_TEST_IMAGE_CACHE.isNull():
        return _CALIBRATION_TEST_IMAGE_CACHE

    w, h = 1920, 1080
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor("#000000"))

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    cx = w * 0.5
    cy = h * 0.5

    # 1. Grille géométrique à mailles parfaitement carrées (80×80 px, centrée sur le centre optique)
    step = 80.0
    pen_grid = QPen(QColor(255, 255, 255, 72), 1.5)
    p.setPen(pen_grid)
    x = cx
    while x <= w:
        p.drawLine(QPointF(x, 0.0), QPointF(x, float(h)))
        if x != cx:
            p.drawLine(QPointF(2.0 * cx - x, 0.0), QPointF(2.0 * cx - x, float(h)))
        x += step
    y = cy
    while y <= h:
        p.drawLine(QPointF(0.0, y), QPointF(float(w), y))
        if y != cy:
            p.drawLine(QPointF(0.0, 2.0 * cy - y), QPointF(float(w), 2.0 * cy - y))
        y += step

    # 2. Diagonales pleines reliant les 4 coins (derrière le cercle central)
    p.setPen(QPen(QColor(255, 255, 255, 105), 1.5))
    p.drawLine(QPointF(0.0, 0.0), QPointF(float(w), float(h)))
    p.drawLine(QPointF(float(w), 0.0), QPointF(0.0, float(h)))

    # 3. Axes centraux gradués (horizontaux et verticaux, repères de centrage)
    p.setPen(QPen(QColor(255, 255, 255, 145), 1.8))
    p.drawLine(QPointF(cx, 0.0), QPointF(cx, float(h)))
    p.drawLine(QPointF(0.0, cy), QPointF(float(w), cy))
    tick_pen = QPen(QColor(255, 255, 255, 165), 1.6)
    p.setPen(tick_pen)
    radius = 296.0
    for dx in range(40, int(cx), 40):
        if dx <= int(radius) + 8:
            continue
        t_len = 12.0 if (dx % 80 == 0) else 6.0
        p.drawLine(QPointF(cx + dx, cy - t_len), QPointF(cx + dx, cy + t_len))
        p.drawLine(QPointF(cx - dx, cy - t_len), QPointF(cx - dx, cy + t_len))
    for dy in range(40, int(cy), 40):
        if dy <= int(radius) + 8:
            continue
        t_len = 12.0 if (dy % 80 == 0) else 6.0
        p.drawLine(QPointF(cx - t_len, cy + dy), QPointF(cx + t_len, cy + dy))
        p.drawLine(QPointF(cx - t_len, cy - dy), QPointF(cx + t_len, cy - dy))

    # 4. Zones de sécurité de cadrage (Action Safe 90% & Title Safe 80%)
    safe90_rect = QRectF(w * 0.05, h * 0.05, w * 0.90, h * 0.90)
    safe80_rect = QRectF(w * 0.10, h * 0.10, w * 0.80, h * 0.80)

    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(125, 211, 252, 175), 2.0, Qt.PenStyle.DashLine))
    p.drawRect(safe90_rect)

    p.setPen(QPen(QColor(251, 191, 36, 170), 2.0, Qt.PenStyle.DashLine))
    p.drawRect(safe80_rect)

    font_safe = QFont("Consolas")
    font_safe.setStyleHint(QFont.StyleHint.Monospace)
    font_safe.setPixelSize(14)
    font_safe.setWeight(QFont.Weight.Bold)
    p.setFont(font_safe)

    for tag_txt, tag_rect, tag_border, tag_fg in (
        ("SAFE 90%", QRectF(1622.0, 58.0, 100.0, 24.0), QColor(125, 211, 252, 165), QColor("#BAE6FD")),
        ("SAFE 80%", QRectF(1622.0, 112.0, 100.0, 24.0), QColor(251, 191, 36, 160), QColor("#FDE68A")),
    ):
        p.setPen(QPen(tag_border, 1.3))
        p.setBrush(QBrush(QColor(11, 13, 17, 224)))
        p.drawRoundedRect(tag_rect, 5.0, 5.0)
        p.setPen(tag_fg)
        p.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, tag_txt)

    # 5. Bordure extérieure blanche nette + repères d'angles haute précision (HG, HD, BG, BD)
    p.setPen(QPen(QColor("#F8FAFC"), 3.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(1.5, 1.5, w - 3.0, h - 3.0))

    arm = 56.0
    m_in = 8.0
    p.setPen(QPen(QColor("#4ADE80"), 4.2))
    # Haut-Gauche
    p.drawLine(QPointF(m_in, m_in), QPointF(m_in + arm, m_in))
    p.drawLine(QPointF(m_in, m_in), QPointF(m_in, m_in + arm))
    # Haut-Droite
    p.drawLine(QPointF(w - m_in, m_in), QPointF(w - m_in - arm, m_in))
    p.drawLine(QPointF(w - m_in, m_in), QPointF(w - m_in, m_in + arm))
    # Bas-Gauche
    p.drawLine(QPointF(m_in, h - m_in), QPointF(m_in + arm, h - m_in))
    p.drawLine(QPointF(m_in, h - m_in), QPointF(m_in, h - m_in - arm))
    # Bas-Droite
    p.drawLine(QPointF(w - m_in, h - m_in), QPointF(w - m_in - arm, h - m_in))
    p.drawLine(QPointF(w - m_in, h - m_in), QPointF(w - m_in, h - m_in - arm))

    # Petites cibles de visée dans les 4 angles
    p.setPen(QPen(QColor(74, 222, 128, 210), 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for tx, ty in ((32.0, 32.0), (w - 32.0, 32.0), (32.0, h - 32.0), (w - 32.0, h - 32.0)):
        p.drawEllipse(QPointF(tx, ty), 11.0, 11.0)
        p.drawLine(QPointF(tx - 16.0, ty), QPointF(tx + 16.0, ty))
        p.drawLine(QPointF(tx, ty - 16.0), QPointF(tx, ty + 16.0))

    # Badges d'angles HG / HD / BG / BD placés dans la marge extérieure (sans chevauchement avec SAFE 90% ni diagonales)
    font_corner = QFont("Consolas")
    font_corner.setStyleHint(QFont.StyleHint.Monospace)
    font_corner.setPixelSize(18)
    font_corner.setWeight(QFont.Weight.Bold)
    p.setFont(font_corner)
    for c_lbl, c_rect in (
        ("HG", QRectF(104.0, 12.0, 62.0, 32.0)),
        ("HD", QRectF(w - 166.0, 12.0, 62.0, 32.0)),
        ("BG", QRectF(104.0, h - 44.0, 62.0, 32.0)),
        ("BD", QRectF(w - 166.0, h - 44.0, 62.0, 32.0)),
    ):
        p.setPen(QPen(QColor("#4ADE80"), 1.6))
        p.setBrush(QBrush(QColor(11, 13, 17, 232)))
        p.drawRoundedRect(c_rect, 6.0, 6.0)
        p.setPen(QColor("#DCFCE7"))
        p.drawText(c_rect, Qt.AlignmentFlag.AlignCenter, c_lbl)

    # 6. Cercle central de calibration (colorimétrie + logo QStack + rampe de luminosité)
    circle_rect = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)
    circle_path = QPainterPath()
    circle_path.addEllipse(circle_rect)

    p.save()
    p.setClipPath(circle_path)

    # Fond sombre à l'intérieur du cercle
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor("#0B0D11")))
    p.drawRect(circle_rect)

    band_half_h = 84.0
    top_y_end = cy - band_half_h
    bot_y_start = cy + band_half_h
    left_x = cx - radius
    bar_w = (radius * 2.0) / 8.0

    # 4a. Zone supérieure : 8 barres colorimétriques standard EBU/SMPTE
    color_bars = [
        "#FFFFFF",  # Blanc 100 %
        "#FFFF00",  # Jaune
        "#00FFFF",  # Cyan
        "#00FF00",  # Vert
        "#FF00FF",  # Magenta
        "#FF0000",  # Rouge
        "#0000FF",  # Bleu
        "#000000",  # Noir 0 %
    ]
    for i, hex_c in enumerate(color_bars):
        bx = left_x + i * bar_w
        p.setBrush(QBrush(QColor(hex_c)))
        p.drawRect(QRectF(bx, cy - radius, bar_w + 0.6, top_y_end - (cy - radius)))

    # 4b. Zone inférieure : 8 paliers de luminosité / niveaux de gris (Noir pur -> Blanc pur)
    luma_steps = [0, 36, 73, 109, 146, 182, 219, 255]
    for i, lv in enumerate(luma_steps):
        bx = left_x + i * bar_w
        p.setBrush(QBrush(QColor(lv, lv, lv)))
        p.drawRect(QRectF(bx, bot_y_start, bar_w + 0.6, (cy + radius) - bot_y_start))

    # 4c. Bande centrale sombre avec cartouche discret + Logo vectoriel QStack + Typographie "QStack"
    p.setBrush(QBrush(QColor("#0B0D11")))
    p.drawRect(QRectF(left_x, top_y_end, radius * 2.0, band_half_h * 2.0))

    # Lignes fines de séparation horizontales entre barres couleur / bandeau central / rampe gris
    p.setPen(QPen(QColor(255, 255, 255, 65), 1.4))
    p.drawLine(QPointF(left_x, top_y_end), QPointF(cx + radius, top_y_end))
    p.drawLine(QPointF(left_x, bot_y_start), QPointF(cx + radius, bot_y_start))

    # Cartouche sombre arrondi discret au centre
    pill_w = radius * 1.72
    pill_h = band_half_h * 1.66
    pill_rect = QRectF(cx - pill_w * 0.5, cy - pill_h * 0.5, pill_w, pill_h)
    p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
    p.setBrush(QBrush(QColor("#15181F")))
    p.drawRoundedRect(pill_rect, 18.0, 18.0)

    # Calcul du centrage exact [Icône QStack + "QStack"]
    font = QFont("Segoe UI")
    font.setPixelSize(78)
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    fm = QFontMetrics(font)
    title_txt = "QStack"
    txt_w = fm.horizontalAdvance(title_txt)
    icon_sz = 112.0
    gap = 20.0
    total_w = icon_sz + gap + txt_w
    start_x = cx - total_w * 0.5

    logo_rect = QRectF(start_x, cy - icon_sz * 0.5, icon_sz, icon_sz)
    if not draw_qstack_logo_png(p, logo_rect):
        _draw_qstack_logo_on_mire(p, logo_rect)

    p.setPen(QColor("#A3AAB5"))
    p.drawText(
        QRectF(start_x + icon_sz + gap, cy - band_half_h, txt_w + 16.0, band_half_h * 2.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        title_txt,
    )

    p.restore()

    # 7. Contour blanc net du cercle central + repères cardinaux (dessinés hors clip)
    p.setPen(QPen(QColor("#FFFFFF"), 3.2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(circle_rect)

    p.setPen(QPen(QColor("#4ADE80"), 3.0))
    p.drawLine(QPointF(cx, cy - radius - 14.0), QPointF(cx, cy - radius))
    p.drawLine(QPointF(cx, cy + radius), QPointF(cx, cy + radius + 14.0))
    p.drawLine(QPointF(cx - radius - 14.0, cy), QPointF(cx - radius, cy))
    p.drawLine(QPointF(cx + radius, cy), QPointF(cx + radius + 14.0, cy))

    p.end()
    _CALIBRATION_TEST_IMAGE_CACHE = img
    return img


def get_qstack_calibration_test_image(
    resolution_text: str = "",
    surface_name: str = "",
    framing_text: str = "",
) -> QImage:
    """Retourne la mire unifiée complète 1920×1080 QStack (cadrage + calibration) :
    - Cartouche supérieur discret (ratio & résolution de référence de la surface) entre SAFE 80% et le cercle central
    - Cartouche inférieur à fort contraste (nom de surface & résolution de sortie active) sous le cercle central
    sans aucun chevauchement avec le cercle, les zones de sécurité ou les repères d'angles."""
    base = _get_qstack_calibration_base_image()
    res_clean = (resolution_text or "").strip()
    surf_clean = (surface_name or "").strip()
    frame_clean = (framing_text or "").strip()
    if not res_clean and not surf_clean and not frame_clean:
        return base

    img = base.copy()
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    cx = img.width() * 0.5

    # Cartouche supérieur (Ratio & format de référence) : y = 136..184 (entre SAFE 80% y=108 et cercle y=244)
    if frame_clean:
        font_frame = QFont("Consolas")
        font_frame.setStyleHint(QFont.StyleHint.Monospace)
        font_frame.setPixelSize(24)
        font_frame.setWeight(QFont.Weight.Bold)
        fm_frame = QFontMetrics(font_frame)
        fw = fm_frame.horizontalAdvance(frame_clean)
        fbox_w = min(float(img.width()) - 620.0, max(300.0, float(fw) + 56.0))
        fbox_rect = QRectF(cx - fbox_w * 0.5, 136.0, fbox_w, 48.0)
        p.setPen(QPen(QColor(144, 205, 244, 185), 1.8))
        p.setBrush(QBrush(QColor(11, 13, 17, 228)))
        p.drawRoundedRect(fbox_rect, 11.0, 11.0)
        p.setFont(font_frame)
        p.setPen(QColor("#E0F2FE"))
        p.drawText(fbox_rect, Qt.AlignmentFlag.AlignCenter, frame_clean)

    # Cartouche inférieur (Surface + Résolution active) : y = 858..954 (entre cercle y=836 et SAFE 80% y=972)
    if res_clean or surf_clean:
        font_main = QFont("Consolas")
        font_main.setStyleHint(QFont.StyleHint.Monospace)
        font_main.setPixelSize(38)
        font_main.setWeight(QFont.Weight.Bold)
        fm_main = QFontMetrics(font_main)

        font_sub = QFont("Segoe UI")
        font_sub.setPixelSize(22)
        font_sub.setWeight(QFont.Weight.DemiBold)
        fm_sub = QFontMetrics(font_sub)

        main_w = fm_main.horizontalAdvance(res_clean) if res_clean else 0
        sub_w = fm_sub.horizontalAdvance(surf_clean) if surf_clean else 0
        pad_x = 34.0
        box_w = min(float(img.width()) - 440.0, max(380.0, float(max(main_w, sub_w)) + pad_x * 2.0))
        box_h = 96.0 if (res_clean and surf_clean) else 64.0
        box_top = 858.0 if (res_clean and surf_clean) else 874.0
        box_rect = QRectF(cx - box_w * 0.5, box_top, box_w, box_h)

        p.setPen(QPen(QColor(255, 255, 255, 175), 2.0))
        p.setBrush(QBrush(QColor(11, 13, 17, 230)))
        p.drawRoundedRect(box_rect, 13.0, 13.0)

        if res_clean and surf_clean:
            p.setFont(font_sub)
            p.setPen(QColor("#90CDF4"))
            p.drawText(
                QRectF(box_rect.left() + 14.0, box_rect.top() + 8.0, box_rect.width() - 28.0, 28.0),
                Qt.AlignmentFlag.AlignCenter,
                surf_clean,
            )
            p.setFont(font_main)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(
                QRectF(box_rect.left() + 14.0, box_rect.top() + 38.0, box_rect.width() - 28.0, 50.0),
                Qt.AlignmentFlag.AlignCenter,
                res_clean,
            )
        else:
            p.setFont(font_main)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(
                box_rect.adjusted(14.0, 4.0, -14.0, -4.0),
                Qt.AlignmentFlag.AlignCenter,
                res_clean or surf_clean,
            )

    p.end()
    return img


# ==============================================================================
# WIDGET OPENGL DE RENDU MULTI-LAYERS, SURFACES 4 COINS & MASQUES VECTORIELS
# ==============================================================================
_ACTIVE_GL_CANVASES: "weakref.WeakSet[OpenGLStageCanvas]" = weakref.WeakSet()


def refresh_all_gl_canvases():
    """Demande un rafraîchissement non-récursif de tous les canevas OpenGL actifs (sans modifier le dirty flag)."""
    for canvas in list(_ACTIVE_GL_CANVASES):
        try:
            if canvas.isVisible():
                canvas.update()
        except Exception:
            pass


def stop_all_gl_render_timers():
    """Arrête immédiatement tous les QTimer de rendu des canevas OpenGL actifs (utilisé lors de la fermeture)."""
    for canvas in list(_ACTIVE_GL_CANVASES):
        try:
            timer = getattr(canvas, "_render_timer", None)
            if timer is not None:
                timer.stop()
        except Exception:
            pass


def get_stage_render_fps() -> Tuple[float, str]:
    """Retourne (fps_mesure, etat_sortie) du rendu OpenGL vidéo (priorité à la fenêtre Output)."""
    now = time.perf_counter()
    output_canvas = None
    any_visible = None
    for canvas in list(_ACTIVE_GL_CANVASES):
        try:
            if not canvas.isVisible():
                continue
            if not canvas.editor_mode and not canvas.mask_editor_mode and not canvas.is_preview:
                output_canvas = canvas
                break
            if any_visible is None:
                any_visible = canvas
        except Exception:
            pass

    target = output_canvas or any_visible
    if target is None:
        return 0.0, "fermee"
    fps = target.get_current_fps(now)
    if output_canvas is not None:
        return fps, ("output" if fps > 0.5 else "veille")
    return fps, ("preview" if fps > 0.5 else "veille")


class OpenGLStageCanvas(QOpenGLWidget):
    """Canevas OpenGL temps réel pour :
    - La Fenêtre de Sortie Vidéo (Output) plein écran / sans bordure
    - Le Moniteur 'Preview : Canvas vidéo en temps réel' en haut à droite
    - L'Éditeur interactif de Mapping 4 coins (avec poignées vertes manipulables à la souris)
    - L'Éditeur interactif de Masques Vectoriels & Effets Localisés (poignées de sommets orange)."""

    corner_dragged = pyqtSignal()          # émis pendant le déplacement d'une poignée verte 4 coins
    active_handle_changed = pyqtSignal(str)  # "tl", "tr", "bl", "br", "center" ou "" (survol / glisser)
    mask_points_changed = pyqtSignal()     # émis pendant l'ajout/suppression/déplacement/transformation d'un masque
    freehand_state_changed = pyqtSignal(bool)  # émis lors de l'activation/fin/annulation du mode Tracé libre

    def __init__(
        self,
        model: ProjectModel,
        engine=None,
        parent=None,
        is_preview: bool = False,
        editor_mode: bool = False,
        mask_editor_mode: bool = False,
        output_index: Optional[int] = None,
    ):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.is_preview = is_preview
        self.editor_mode = editor_mode
        self.mask_editor_mode = mask_editor_mode
        self.output_index: Optional[int] = int(output_index) if output_index is not None else None

        # Options d'affichage de mire ou d'édition
        self.global_test_grid: bool = False
        self.selected_surface_index: int = 0
        self.trapezoid_mode: bool = False
        self.snap_enabled: bool = True
        self._active_snap_guides: List[Tuple[str, float]] = []
        self._fps_timestamps: deque = deque(maxlen=90)
        self._dragging_corner: Optional[str] = None  # "tl", "tr", "bl", "br"
        self._dragging_edge: Optional[str] = None    # "top", "bottom", "left", "right"
        self._dragging_trapezoid: bool = False
        self._dragging_rotation: bool = False
        self._dragging_scale: bool = False
        self._dragging_whole_surface: bool = False
        self._space_pan_active: bool = False
        self._pan_mouse_button: Optional[Qt.MouseButton] = None
        self._surface_drag_start_pos: Optional[QPointF] = None
        self._surface_drag_init_corners: Optional[Tuple[int, int, int, int, int, int, int, int]] = None
        self._drag_center_widget: Optional[QPointF] = None
        self._drag_center_ref: Optional[Tuple[float, float]] = None
        self._drag_start_angle: float = 0.0
        self._drag_start_radius: float = 1.0
        self._live_transform_badge: str = ""
        self._hovered_handle: str = ""        # "tl", "tr", "bl", "br", "center", ou ""
        self._focused_handle: str = ""        # coin/centre actuellement focalisé dans la barre de coordonnées
        self._last_emitted_handle: str = ""

        # État d'édition interactive des Masques Vectoriels
        self.selected_mask_index: int = 0
        self.selected_vertex_index: int = 0
        self._dragging_mask_vertex: int = -1
        self._dragging_whole_mask: bool = False
        self._dragging_mask_rotation: bool = False
        self._dragging_mask_scale: bool = False
        self._drag_last_uv: Optional[Tuple[float, float]] = None
        self._mask_drag_init_points: Optional[List[List[float]]] = None
        self._mask_drag_center_uv: Optional[Tuple[float, float]] = None
        self._mask_drag_center_widget: Optional[QPointF] = None
        self._mask_drag_start_angle: float = 0.0
        self._mask_drag_start_radius: float = 1.0
        self._mask_drag_start_uv: Optional[Tuple[float, float]] = None
        self._freehand_active: bool = False
        self._freehand_mode: str = "subtractive"
        self._freehand_points: List[List[float]] = []
        self._freehand_hover_uv: Optional[Tuple[float, float]] = None
        self._freehand_hover_close: bool = False

        # Ressources OpenGL (initialisées dans initializeGL)
        self._shader: Optional[QOpenGLShaderProgram] = None
        self._textures: Dict[str, int] = {}       # cue_id -> gl_texture_id
        self._tex_cache_keys: Dict[str, int] = {} # cue_id -> QImage.cacheKey()
        self._mask_textures: Dict[str, int] = {}  # mask_id -> gl_texture_id
        self._mask_tex_sigs: Dict[str, Tuple] = {}  # mask_id -> revision_signature
        self._cutout_textures: Dict[str, int] = {}  # layer_id -> gl_texture_id (découpes combinées par layer)
        self._cutout_tex_sigs: Dict[str, Tuple] = {}  # layer_id -> signature combinée
        self._test_card_textures: Dict[str, int] = {}  # surface_id -> gl_texture_id (réutilisé sans fuite)
        self._test_card_sigs: Dict[str, Tuple[str, str, str]] = {}  # surface_id -> (resolution_text, surface_name, framing_text)
        self._gl_cleanup_connected: bool = False
        self._needs_texture_purge: bool = False
        self._max_texture_size: int = 4096
        self._logged_tex_errors: set = set()
        self._quad_vertices = np.array(
            [-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0],
            dtype=np.float32,
        )

        self.setMinimumSize(140, 80)
        if self.editor_mode or self.mask_editor_mode:
            self.setMouseTracking(True)
            self.setCursor(Qt.CursorShape.CrossCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # Rafraîchissement instantané sur modification du modèle ou de la résolution d'écran (0% CPU au repos)
        self.model.surfaces_changed.connect(self._on_masks_or_project_changed)
        self.model.layers_changed.connect(self._on_masks_or_project_changed)
        self.model.settings_changed.connect(self.update)
        self.model.masks_changed.connect(self._on_masks_or_project_changed)
        self.model.cue_removed.connect(self._on_cue_removed_gl)
        self.model.project_loaded.connect(self._on_masks_or_project_changed)
        self._connect_screen_signals()
        _ACTIVE_GL_CANVASES.add(self)

        # Timer de rendu (ne déclenche paintGL que si le widget est visible ET qu'un média visuel joue)
        self._render_timer = QTimer(self)
        self._render_timer.setInterval(33)  # ~30 FPS fluide sans saturer la boucle d'événements souris Qt
        self._render_timer.timeout.connect(self._on_render_tick)
        self._render_timer.start()

    def _on_render_tick(self):
        if not self.isVisible():
            return
        if self.engine is not None and (
            getattr(self.engine, "_active_cues", None)
            or getattr(self.engine, "_active_layer_slots", None)
            or getattr(self.engine, "_fading_out_layer_slots", None)
            or getattr(self.engine, "_cart_active_pads", None)
        ):
            self.update()

    def _connect_screen_signals(self):
        """Surveille les changements d'écrans et de résolutions système pour mettre à jour la mire automatiquement."""
        app = QApplication.instance()
        if app is None:
            return
        try:
            app.screenAdded.connect(self._on_screen_added)
            app.screenRemoved.connect(self._on_screen_metrics_changed)
            for scr in app.screens():
                self._watch_screen(scr)
        except Exception:
            pass

    def _watch_screen(self, scr):
        if scr is None:
            return
        try:
            scr.geometryChanged.connect(self._on_screen_metrics_changed)
            scr.physicalDotsPerInchChanged.connect(self._on_screen_metrics_changed)
        except Exception:
            pass

    def _on_screen_added(self, scr):
        self._watch_screen(scr)
        self.update()

    def _on_screen_metrics_changed(self, *_args):
        self.update()

    def set_engine(self, engine):
        self.engine = engine

    def set_output_index(self, output_index: Optional[int]):
        """Associe ce canevas à une sortie vidéo spécifique (0 = Sortie 1, ..., None = toutes)."""
        val = int(output_index) if output_index is not None else None
        if val != self.output_index:
            self.output_index = val
            self.update()

    def _surface_matches_output(self, surface: Optional[ProjectionSurface]) -> bool:
        """Retourne True si `surface` doit être rendue sur ce canevas selon son routage de sortie."""
        if surface is None:
            return False
        if self.output_index is None:
            return True
        return surface.applies_to_output(self.output_index)

    def set_selected_surface_index(self, idx: int):
        if 0 <= idx < len(self.model.surfaces):
            self.selected_surface_index = idx
            self.update()

    def set_focused_handle(self, handle_key: str):
        """Met en valeur sur le canevas le sommet ('tl', 'tr', 'bl', 'br') ou le centre ('center')
        actuellement édité au clavier dans la barre inférieure de coordonnées."""
        key = handle_key if handle_key in ("tl", "tr", "bl", "br", "center") else ""
        if key != self._focused_handle:
            self._focused_handle = key
            self.update()

    def _emit_active_handle_if_changed(self):
        if self._dragging_corner in ("tl", "tr", "bl", "br"):
            cur = str(self._dragging_corner)
        elif self._dragging_whole_surface:
            cur = "center"
        else:
            cur = self._hovered_handle
        if cur != self._last_emitted_handle:
            self._last_emitted_handle = cur
            self.active_handle_changed.emit(cur)

    def set_selected_mask_index(self, idx: int):
        self.selected_mask_index = idx
        self.selected_vertex_index = 0
        self.update()

    def current_editor_surface(self) -> Optional[ProjectionSurface]:
        if self.mask_editor_mode:
            m = self.current_editor_mask()
            if m is not None and m.target_surface and m.target_surface != "Toutes les Surfaces":
                s = self.model.get_surface_by_name(m.target_surface)
                if s is not None:
                    return s
        if 0 <= self.selected_surface_index < len(self.model.surfaces):
            return self.model.surfaces[self.selected_surface_index]
        return self.model.surfaces[0] if self.model.surfaces else None

    def current_editor_mask(self) -> Optional[VectorMask]:
        if 0 <= self.selected_mask_index < len(self.model.masks):
            return self.model.masks[self.selected_mask_index]
        return self.model.masks[0] if self.model.masks else None

    def _active_masks_for_surface(
        self,
        surface: ProjectionSurface,
        mode_filter: Optional[str] = None,
        layer_name: Optional[str] = None,
        scope: str = "any",
    ) -> List[VectorMask]:
        """Filtre les masques actifs pour une Surface donnée, avec filtrage optionnel par mode,
        par Layer cible et par portée ('any', 'global', 'layer')."""
        out: List[VectorMask] = []
        for m in self.model.masks:
            if not m.enabled or m.opacity <= 0.001:
                continue
            if m.target_surface and m.target_surface != "Toutes les Surfaces" and m.target_surface != surface.name:
                continue
            if mode_filter is not None and m.mask_mode != mode_filter:
                continue
            is_glob = m.is_global_layers()
            if scope == "global":
                if not is_glob:
                    continue
            elif scope == "layer":
                if is_glob or not layer_name or not m.applies_to_layer(layer_name):
                    continue
            elif layer_name is not None:
                if not m.applies_to_layer(layer_name):
                    continue
            out.append(m)
        return out

    def _on_masks_or_project_changed(self):
        self._needs_texture_purge = True
        self.update()

    def _on_cue_removed_gl(self, _idx: int = -1):
        self._on_masks_or_project_changed()

    # --------------------------------------------------------------------------
    # CYCLE DE VIE OPENGL (SHADERS, TEXTURES & BLEND MODES)
    # --------------------------------------------------------------------------
    def _init_gl_shader(self) -> bool:
        """Compile et lie un programme shader GLSL neuf sur le contexte OpenGL courant."""
        old_shader = getattr(self, "_shader", None)
        if old_shader is not None:
            try:
                old_shader.release()
                old_shader.removeAllShaders()
                old_shader.deleteLater()
            except Exception:
                pass
            self._shader = None
        prog = QOpenGLShaderProgram(self)
        ok_v = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, VERTEX_SHADER_GLSL)
        ok_f = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENT_SHADER_GLSL)
        ok_l = prog.link() if (ok_v and ok_f) else False
        self._shader = prog if ok_l else None
        return bool(ok_l)

    def showEvent(self, event):
        super().showEvent(event)
        try:
            if hasattr(self, "_render_timer") and self._render_timer is not None and not self._render_timer.isActive():
                self._render_timer.start()
        except Exception:
            pass
        QTimer.singleShot(0, self.update)

    def initializeGL(self):
        # Un nouveau contexte OpenGL (ex. bascule plein écran / fenêtré, ancrage ou transfert Écran 1 <-> Écran 2)
        # invalide tous les anciens IDs de textures : réinitialiser les caches pour forcer le re-upload GPU.
        self._textures.clear()
        self._tex_cache_keys.clear()
        self._mask_textures.clear()
        self._mask_tex_sigs.clear()
        self._cutout_textures.clear()
        self._cutout_tex_sigs.clear()
        self._test_card_textures.clear()
        self._test_card_sigs.clear()
        self._logged_tex_errors.clear()

        GL.glClearColor(0.0, 0.0, 0.0, 1.0)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        try:
            max_sz = int(GL.glGetIntegerv(GL.GL_MAX_TEXTURE_SIZE))
            if max_sz >= 1024:
                self._max_texture_size = min(16384, max_sz)
        except Exception:
            self._max_texture_size = 4096

        ctx = self.context()
        if ctx is not None:
            try:
                ctx.aboutToBeDestroyed.disconnect(self.cleanup_gl)
            except Exception:
                pass
            try:
                ctx.aboutToBeDestroyed.connect(self.cleanup_gl, Qt.ConnectionType.DirectConnection)
                self._gl_cleanup_connected = True
            except Exception:
                self._gl_cleanup_connected = False

        self._init_gl_shader()
        if hasattr(self, "_render_timer") and self._render_timer is not None and not self._render_timer.isActive():
            self._render_timer.start()
        QTimer.singleShot(0, self.update)

    def cleanup_gl(self):
        """Libère toutes les textures OpenGL allouées et les shaders avant destruction du contexte GPU."""
        try:
            if hasattr(self, "_render_timer") and self._render_timer is not None:
                self._render_timer.stop()
        except Exception:
            pass
        ctx = self.context()
        made_current = False
        if ctx is not None and ctx.isValid():
            try:
                self.makeCurrent()
                made_current = True
            except Exception:
                made_current = False

        if made_current:
            tex_ids = [
                int(t)
                for t in (
                    list(self._textures.values())
                    + list(self._mask_textures.values())
                    + list(self._cutout_textures.values())
                    + list(self._test_card_textures.values())
                )
                if t
            ]
            if tex_ids:
                try:
                    GL.glDeleteTextures(tex_ids)
                except Exception:
                    pass
            if self._shader is not None:
                try:
                    self._shader.release()
                    self._shader.removeAllShaders()
                except Exception:
                    pass
            try:
                self.doneCurrent()
            except Exception:
                pass

        if self._shader is not None:
            try:
                self._shader.deleteLater()
            except Exception:
                pass
            self._shader = None

        if ctx is not None:
            try:
                ctx.aboutToBeDestroyed.disconnect(self.cleanup_gl)
            except Exception:
                pass

        self._textures.clear()
        self._tex_cache_keys.clear()
        self._mask_textures.clear()
        self._mask_tex_sigs.clear()
        self._cutout_textures.clear()
        self._cutout_tex_sigs.clear()
        self._test_card_textures.clear()
        self._test_card_sigs.clear()
        self._gl_cleanup_connected = False

    def prepare_for_destroy(self):
        """Arrête proprement timers, signaux et ressources GPU avant destruction ou remplacement du canevas."""
        self.cleanup_gl()
        try:
            _ACTIVE_GL_CANVASES.discard(self)
        except Exception:
            pass
        for sig, slot in (
            (self.model.surfaces_changed, self._on_masks_or_project_changed),
            (self.model.layers_changed, self._on_masks_or_project_changed),
            (self.model.settings_changed, self.update),
            (self.model.masks_changed, self._on_masks_or_project_changed),
            (self.model.cue_removed, self._on_cue_removed_gl),
            (self.model.project_loaded, self._on_masks_or_project_changed),
        ):
            try:
                sig.disconnect(slot)
            except Exception:
                pass
        app = QApplication.instance()
        if app is not None:
            try:
                app.screenAdded.disconnect(self._on_screen_added)
            except Exception:
                pass
            try:
                app.screenRemoved.disconnect(self._on_screen_metrics_changed)
            except Exception:
                pass
            for scr in app.screens():
                try:
                    scr.geometryChanged.disconnect(self._on_screen_metrics_changed)
                except Exception:
                    pass
                try:
                    scr.physicalDotsPerInchChanged.disconnect(self._on_screen_metrics_changed)
                except Exception:
                    pass

    def _purge_orphan_textures(self):
        """Supprime en VRAM (GL.glDeleteTextures) les textures médias, masques et mires qui ne sont plus référencées."""
        self._needs_texture_purge = False
        orphan_ids: List[int] = []

        # 1. Masques supprimés
        valid_mask_ids = {m.id for m in self.model.masks}
        for mid in list(self._mask_textures.keys()):
            if mid not in valid_mask_ids:
                tid = self._mask_textures.pop(mid, 0)
                self._mask_tex_sigs.pop(mid, None)
                if tid:
                    orphan_ids.append(int(tid))

        # 1b. Textures de découpe combinée par Layer supprimé
        valid_layer_ids = {l.id for l in self.model.layers}
        for lid in list(self._cutout_textures.keys()):
            if lid not in valid_layer_ids:
                tid = self._cutout_textures.pop(lid, 0)
                self._cutout_tex_sigs.pop(lid, None)
                if tid:
                    orphan_ids.append(int(tid))

        # 2. Textures de mire de surfaces supprimées
        valid_surface_ids = {s.id for s in self.model.surfaces}
        valid_surface_ids.add("__default__")
        for sid in list(self._test_card_textures.keys()):
            if sid not in valid_surface_ids:
                tid = self._test_card_textures.pop(sid, 0)
                self._test_card_sigs.pop(sid, None)
                if tid:
                    orphan_ids.append(int(tid))

        # 2. Médias / Cues / Cart pads orphelins
        valid_tex_keys = set()
        for c in self.model.cues:
            valid_tex_keys.add(c.id)
            for lyr in self.model.layers:
                valid_tex_keys.add(f"{c.id}::{lyr.name}")
        if self.engine is not None:
            for pad_idx in getattr(self.engine, "_cart_active_pads", {}).keys():
                valid_tex_keys.add(f"__cart_pad_{pad_idx}__")
            for sl in list(getattr(self.engine, "_active_layer_slots", {}).values()) + list(
                getattr(self.engine, "_fading_out_layer_slots", {}).values()
            ):
                if getattr(sl, "cue", None) is not None:
                    valid_tex_keys.add(sl.cue.id)

        for k in list(self._textures.keys()):
            if k not in valid_tex_keys:
                tid = self._textures.pop(k, 0)
                self._tex_cache_keys.pop(k, None)
                if tid:
                    orphan_ids.append(int(tid))

        if orphan_ids:
            try:
                GL.glDeleteTextures(orphan_ids)
            except Exception:
                pass

    def resizeGL(self, w: int, h: int):
        GL.glViewport(0, 0, max(1, w), max(1, h))

    def _apply_gl_blend_mode(self, blend_mode: str):
        """Configure le mode de fusion matériel OpenGL du Layer."""
        GL.glEnable(GL.GL_BLEND)
        mode = (blend_mode or "Normal").strip()
        if mode.startswith("Add"):
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
        elif mode == "Multiply":
            GL.glBlendFunc(GL.GL_DST_COLOR, GL.GL_ONE_MINUS_SRC_ALPHA)
        elif mode == "Screen":
            GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE_MINUS_SRC_COLOR)
        else:
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

    def _log_texture_error_once(self, err_key: tuple, message: str):
        if err_key in self._logged_tex_errors:
            return
        self._logged_tex_errors.add(err_key)
        if len(self._logged_tex_errors) > 128:
            self._logged_tex_errors.clear()
        try:
            self.model.log(f"⚠ {message}")
        except Exception:
            pass

    def _upload_qimage_to_texture(self, key: str, img: QImage, label: str = "") -> int:
        """Convertit une QImage (frame vidéo QVideoSink ou image PNG/JPG) en texture OpenGL 2D RGBA8888
        de façon robuste (normalisation stride, limite GPU GL_MAX_TEXTURE_SIZE, vérification glGetError
        et log explicite en cas d'échec)."""
        if img is None or img.isNull() or img.width() <= 0 or img.height() <= 0:
            self._log_texture_error_once(
                (key, "null"),
                f"Texture OpenGL impossible pour « {label or key} » : image vide ou non décodée.",
            )
            return 0
        ckey = int(img.cacheKey())
        tex_id = self._textures.get(key, 0)
        if tex_id:
            try:
                if not GL.glIsTexture(tex_id):
                    tex_id = 0
                    self._textures.pop(key, None)
                    self._tex_cache_keys.pop(key, None)
            except Exception:
                pass
        if tex_id and self._tex_cache_keys.get(key) == ckey:
            return tex_id

        try:
            src_img = img
            max_sz = max(1024, int(getattr(self, "_max_texture_size", 4096) or 4096))
            if src_img.width() > max_sz or src_img.height() > max_sz:
                orig_w, orig_h = src_img.width(), src_img.height()
                src_img = src_img.scaled(
                    max_sz,
                    max_sz,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._log_texture_error_once(
                    (key, "downscale", orig_w, orig_h),
                    f"Image « {label or key} » ({orig_w}×{orig_h}) redimensionnée à "
                    f"{src_img.width()}×{src_img.height()} pour respecter la limite GPU ({max_sz} px).",
                )

            if src_img.format() != QImage.Format.Format_RGBA8888:
                rgba_img = src_img.convertToFormat(QImage.Format.Format_RGBA8888)
            else:
                rgba_img = src_img

            if rgba_img.isNull() or rgba_img.width() <= 0 or rgba_img.height() <= 0:
                self._log_texture_error_once(
                    (key, ckey, "rgba"),
                    f"Échec de conversion RGBA8888 pour « {label or key} ».",
                )
                return 0

            w = rgba_img.width()
            h = rgba_img.height()
            bpl = rgba_img.bytesPerLine()
            byte_count = bpl * h
            bits = rgba_img.constBits()
            try:
                bits.setsize(byte_count)
            except Exception:
                pass
            if hasattr(bits, "asstring"):
                raw_bytes = bits.asstring(byte_count)
            elif hasattr(bits, "__getitem__"):
                raw_bytes = bytes(bits[:byte_count])
            else:
                raw_bytes = bytes(memoryview(bits))[:byte_count]
            if len(raw_bytes) < byte_count:
                self._log_texture_error_once(
                    (key, ckey, "len"),
                    f"Tampon image incomplet pour « {label or key} » ({len(raw_bytes)}/{byte_count} octets).",
                )
                return 0
            if bpl != w * 4:
                arr = np.frombuffer(raw_bytes, dtype=np.uint8).reshape((h, bpl))
                raw_bytes = np.ascontiguousarray(arr[:, : w * 4]).tobytes()

            if not tex_id:
                tex_id = int(GL.glGenTextures(1))
                self._textures[key] = tex_id

            # Réinitialiser l'état d'unpack (pouvant avoir été modifié par QPainter/Qt) avant de drainer glGetError()
            try:
                if hasattr(GL, "GL_PIXEL_UNPACK_BUFFER"):
                    GL.glBindBuffer(GL.GL_PIXEL_UNPACK_BUFFER, 0)
            except Exception:
                pass

            GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
            GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
            for pname in ("GL_UNPACK_ROW_LENGTH", "GL_UNPACK_SKIP_PIXELS", "GL_UNPACK_SKIP_ROWS"):
                if hasattr(GL, pname):
                    try:
                        GL.glPixelStorei(getattr(GL, pname), 0)
                    except Exception:
                        pass

            # Drainer toute erreur GL antérieure (y compris un éventuel GL_INVALID_ENUM sur ANGLE/ES2)
            # juste avant glTexImage2D afin de ne tester que le succès réel de l'upload de cette texture.
            try:
                for _ in range(8):
                    if GL.glGetError() == GL.GL_NO_ERROR:
                        break
            except Exception:
                pass

            GL.glTexImage2D(
                GL.GL_TEXTURE_2D,
                0,
                GL.GL_RGBA,
                w,
                h,
                0,
                GL.GL_RGBA,
                GL.GL_UNSIGNED_BYTE,
                raw_bytes,
            )
            gl_err = GL.glGetError()
            if gl_err != GL.GL_NO_ERROR:
                self._tex_cache_keys.pop(key, None)
                self._log_texture_error_once(
                    (key, ckey, int(gl_err)),
                    f"Erreur OpenGL (0x{int(gl_err):X}) lors de la création de la texture « {label or key} » ({w}×{h}).",
                )
                return 0

            self._tex_cache_keys[key] = ckey
            return tex_id
        except Exception as exc:
            self._log_texture_error_once(
                (key, ckey, "exc"),
                f"Échec d'envoi de la texture OpenGL « {label or key} » : {exc}",
            )
            return 0

    def _upload_mask_to_texture(self, mask: VectorMask) -> int:
        """Récupère le champ SDF + Shade/Feather depuis GLOBAL_MASK_CACHE et l'envoie en texture GPU."""
        sig = mask.revision_signature()
        tex_id = self._mask_textures.get(mask.id, 0)
        if tex_id and self._mask_tex_sigs.get(mask.id) == sig:
            return tex_id

        rgba_bytes, w, h, _ = GLOBAL_MASK_CACHE.get_mask_rgba_bytes(mask)
        if not tex_id:
            tex_id = int(GL.glGenTextures(1))
            self._mask_textures[mask.id] = tex_id

        GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            0,
            GL.GL_RGBA,
            w,
            h,
            0,
            GL.GL_RGBA,
            GL.GL_UNSIGNED_BYTE,
            rgba_bytes,
        )
        self._mask_tex_sigs[mask.id] = sig
        return tex_id

    def _get_layer_cutout_texture(self, layer_key: str, masks: List[VectorMask]) -> Tuple[int, float]:
        """Retourne (tex_id, opacity) pour les masques soustractifs ciblant un Layer spécifique :
        - 0 masque  -> (0, 0.0)
        - 1 masque  -> réutilise directement la texture GPU du masque
        - N masques -> combine proprement les alphas de découpe : 1 - prod(1 - alpha_i * op_i)."""
        if not masks:
            return 0, 0.0
        if len(masks) == 1:
            m = masks[0]
            return self._upload_mask_to_texture(m), float(max(0.0, min(1.0, m.opacity)))

        sig = tuple((m.id, m.revision_signature(), round(float(m.opacity), 3)) for m in masks)
        tex_id = self._cutout_textures.get(layer_key, 0)
        if tex_id and self._cutout_tex_sigs.get(layer_key) == sig:
            return tex_id, 1.0

        w = GLOBAL_MASK_CACHE.GRID_W
        h = GLOBAL_MASK_CACHE.GRID_H
        remaining = np.ones((h, w), dtype=np.float32)
        for m in masks:
            raw, mw, mh, _ = GLOBAL_MASK_CACHE.get_mask_rgba_bytes(m)
            if mw == w and mh == h:
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
                a_i = (arr[..., 3].astype(np.float32) / 255.0) * float(max(0.0, min(1.0, m.opacity)))
                remaining *= (1.0 - np.clip(a_i, 0.0, 1.0))

        combined_cut = np.clip((1.0 - remaining) * 255.0, 0.0, 255.0).astype(np.uint8)
        rgba = np.zeros((h, w, 4), dtype=np.uint8)
        rgba[..., 0] = 255
        rgba[..., 1] = 255
        rgba[..., 2] = 255
        rgba[..., 3] = combined_cut
        raw_bytes = rgba.tobytes()

        if not tex_id:
            tex_id = int(GL.glGenTextures(1))
            self._cutout_textures[layer_key] = tex_id

        GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            0,
            GL.GL_RGBA,
            w,
            h,
            0,
            GL.GL_RGBA,
            GL.GL_UNSIGNED_BYTE,
            raw_bytes,
        )
        self._cutout_tex_sigs[layer_key] = sig
        return tex_id, 1.0

    def _resolve_output_resolution_info(self, surface: Optional[ProjectionSurface]) -> Tuple[int, int, str, str]:
        """Récupère dynamiquement (largeur, hauteur, libellé_écran, nom_surface) de la sortie vidéo effective :
        - En mode fenêtré lorsque la fenêtre Output est visible : dimensions réelles du viewport OpenGL de sortie
        - En mode plein écran ou lorsque l'Output est fermé : résolution physique réelle du QScreen cible."""
        screens = QApplication.screens()
        cfg = self.model.settings
        eff_out_idx = self.output_index
        if eff_out_idx is None:
            if surface is not None and int(getattr(surface, "output_index", 0)) >= 0:
                eff_out_idx = int(surface.output_index)
            else:
                eff_out_idx = 0
        scr_idx = cfg.get_screen_for_output(eff_out_idx, len(screens) if screens else None)

        out_win = None
        out_canvas = None
        if not self.is_preview and not self.editor_mode and not self.mask_editor_mode:
            out_canvas = self
            out_win = self.window()
        elif self.engine is not None:
            cand = None
            getter = getattr(self.engine, "get_stage_output", None)
            if callable(getter):
                cand = getter(eff_out_idx)
            if cand is None and eff_out_idx == 0:
                cand = getattr(self.engine, "_stage_output", None)
            if cand is not None and cand.isVisible():
                out_win = cand
                out_canvas = getattr(cand, "gl_canvas", None)

        target_scr = None
        resolved_idx = scr_idx
        if out_win is not None:
            try:
                w_scr = out_win.screen()
                if w_scr is not None:
                    target_scr = w_scr
                    if w_scr in screens:
                        resolved_idx = screens.index(w_scr)
            except Exception:
                pass
        if target_scr is None:
            if 0 <= scr_idx < len(screens):
                target_scr = screens[scr_idx]
                resolved_idx = scr_idx
            elif screens:
                target_scr = QApplication.primaryScreen() or screens[0]
                resolved_idx = screens.index(target_scr) if target_scr in screens else 0

        screen_label = f"Écran {resolved_idx + 1}" if target_scr is not None else "Sortie"

        out_w = 0
        out_h = 0
        is_windowed_live = (
            out_win is not None
            and out_canvas is not None
            and out_win.isVisible()
            and not out_win.isFullScreen()
            and getattr(cfg, "video_display_mode", "windowed") != "fullscreen"
        )
        if is_windowed_live:
            try:
                dpr = max(1.0, float(out_canvas.devicePixelRatioF()))
                out_w = max(1, int(round(out_canvas.width() * dpr)))
                out_h = max(1, int(round(out_canvas.height() * dpr)))
            except Exception:
                out_w, out_h = 0, 0

        if (out_w <= 0 or out_h <= 0) and target_scr is not None:
            try:
                g = target_scr.geometry()
                dpr = max(1.0, float(target_scr.devicePixelRatio()))
                out_w = max(1, int(round(g.width() * dpr)))
                out_h = max(1, int(round(g.height() * dpr)))
            except Exception:
                out_w, out_h = 0, 0

        if out_w <= 0 or out_h <= 0:
            out_w = int(surface.ref_width) if surface is not None else 1920
            out_h = int(surface.ref_height) if surface is not None else 1080

        surf_label = str(surface.name).strip() if (surface is not None and surface.name) else ""
        return out_w, out_h, screen_label, surf_label

    def _ensure_test_card_texture(self, surface: Optional[ProjectionSurface] = None) -> int:
        """Génère ou met à jour la texture de mire unifiée QStack (cadrage, ratio & résolution active)
        en réutilisant le même identifiant OpenGL par Surface afin d'éviter toute fuite de texture GPU."""
        out_w, out_h, screen_lbl, surf_lbl = self._resolve_output_resolution_info(surface)
        ref_w = int(surface.ref_width) if surface is not None else out_w
        ref_h = int(surface.ref_height) if surface is not None else out_h
        ratio_lbl = self._aspect_label(ref_w, ref_h)
        if (ref_w, ref_h) == (out_w, out_h):
            framing_txt = f"RATIO {ratio_lbl}"
        else:
            framing_txt = f"RATIO {ratio_lbl}  •  {ref_w}×{ref_h}"
        res_txt = f"{screen_lbl} — {out_w} × {out_h}" if screen_lbl else f"Sortie : {out_w} × {out_h}"
        sig = (res_txt, surf_lbl, framing_txt)
        key = surface.id if surface is not None else "__default__"

        tex_id = self._test_card_textures.get(key, 0)
        if tex_id and self._test_card_sigs.get(key) == sig:
            return tex_id

        img = get_qstack_calibration_test_image(
            resolution_text=res_txt,
            surface_name=surf_lbl,
            framing_text=framing_txt,
        )
        if img.isNull():
            return 0
        w = img.width()
        h = img.height()
        bits = img.constBits()
        byte_count = img.sizeInBytes()
        if hasattr(bits, "setsize"):
            bits.setsize(byte_count)
        raw_bytes = bytes(bits[:byte_count]) if hasattr(bits, "__getitem__") else bits.asstring(byte_count)

        if not tex_id:
            tex_id = int(GL.glGenTextures(1))
            self._test_card_textures[key] = tex_id

        GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            0,
            GL.GL_RGBA,
            w,
            h,
            0,
            GL.GL_RGBA,
            GL.GL_UNSIGNED_BYTE,
            raw_bytes,
        )
        self._test_card_sigs[key] = sig
        return tex_id

    @staticmethod
    def _surface_soft_edge_tuple(surface: Optional[ProjectionSurface]) -> Tuple[float, float, float, float, float]:
        if surface is None:
            return (0.0, 0.0, 0.0, 0.0, 2.0)
        return (
            max(0.0, min(0.5, float(getattr(surface, "soft_edge_left", 0.0) or 0.0))),
            max(0.0, min(0.5, float(getattr(surface, "soft_edge_right", 0.0) or 0.0))),
            max(0.0, min(0.5, float(getattr(surface, "soft_edge_top", 0.0) or 0.0))),
            max(0.0, min(0.5, float(getattr(surface, "soft_edge_bottom", 0.0) or 0.0))),
            max(0.5, min(4.0, float(getattr(surface, "soft_edge_gamma", 2.0) or 2.0))),
        )

    def _draw_warped_quad(
        self,
        H_inv_norm: np.ndarray,
        tex_id: int,
        opacity: float,
        render_mode: int,
        mask_tex_id: int = 0,
        mask_color: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        fx_params: Optional[Dict[str, float]] = None,
        cutout_tex_id: int = 0,
        cutout_opacity: float = 1.0,
        media_overrides: Optional[Dict[str, float]] = None,
        surface_aspect: float = 16.0 / 9.0,
        soft_edge: Optional[Tuple[float, float, float, float, float]] = None,
    ):
        """Exécute le Shader GLSL avec la matrice d'homographie inverse 3x3 de la Surface."""
        if self._shader is None or not self._shader.isLinked():
            return

        self._shader.bind()
        prog_id = self._shader.programId()

        # Envoi de la matrice 3x3 en colonne-majeure à OpenGL
        loc_mat = GL.glGetUniformLocation(prog_id, b"u_inv_homography")
        mat_col_major = np.ascontiguousarray(H_inv_norm.T, dtype=np.float32)
        GL.glUniformMatrix3fv(loc_mat, 1, GL.GL_FALSE, mat_col_major)

        loc_op = GL.glGetUniformLocation(prog_id, b"u_opacity")
        GL.glUniform1f(loc_op, float(max(0.0, min(1.0, opacity))))

        loc_mode = GL.glGetUniformLocation(prog_id, b"u_render_mode")
        GL.glUniform1i(loc_mode, int(render_mode))

        # Réglages locaux du média (échelle, position, rotation, luminosité/contraste/saturation)
        ov = media_overrides if isinstance(media_overrides, dict) else {}
        pos_x = max(-1.0, min(1.0, float(ov.get("pos_x", 0.0)) / 100.0))
        pos_y = max(-1.0, min(1.0, float(ov.get("pos_y", 0.0)) / 100.0))
        sc_x = max(0.05, min(4.0, float(ov.get("scale_x", 100.0)) / 100.0))
        sc_y = max(0.05, min(4.0, float(ov.get("scale_y", 100.0)) / 100.0))
        rot_rad = math.radians(float(ov.get("rotation", 0.0)))
        m_bright = max(-1.0, min(1.0, float(ov.get("brightness", 0.0))))
        m_cont = max(0.0, min(2.0, float(ov.get("contrast", 1.0))))
        m_sat = max(0.0, min(2.0, float(ov.get("saturation", 1.0))))
        loc_mx = GL.glGetUniformLocation(prog_id, b"u_media_xform")
        if loc_mx >= 0:
            GL.glUniform4f(loc_mx, pos_x, pos_y, sc_x, sc_y)
        loc_mrot = GL.glGetUniformLocation(prog_id, b"u_media_rot_rad")
        if loc_mrot >= 0:
            GL.glUniform1f(loc_mrot, rot_rad)
        loc_masp = GL.glGetUniformLocation(prog_id, b"u_media_aspect")
        if loc_masp >= 0:
            GL.glUniform1f(loc_masp, float(max(0.25, surface_aspect)))
        loc_mbcs = GL.glGetUniformLocation(prog_id, b"u_media_bcs")
        if loc_mbcs >= 0:
            GL.glUniform3f(loc_mbcs, m_bright, m_cont, m_sat)

        # Paramètres Soft-Edge GPU par surface (largeurs gauche/droite/haut/bas + courbe/gamma)
        se_l, se_r, se_t, se_b, se_g = soft_edge if soft_edge is not None else (0.0, 0.0, 0.0, 0.0, 2.0)
        loc_se = GL.glGetUniformLocation(prog_id, b"u_soft_edge")
        if loc_se >= 0:
            GL.glUniform4f(loc_se, float(se_l), float(se_r), float(se_t), float(se_b))
        loc_seg = GL.glGetUniformLocation(prog_id, b"u_soft_edge_gamma")
        if loc_seg >= 0:
            GL.glUniform1f(loc_seg, float(se_g))

        loc_has_tex = GL.glGetUniformLocation(prog_id, b"u_has_texture")
        if tex_id > 0 and render_mode in (0, 1, 2, 4):
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
            loc_tex = GL.glGetUniformLocation(prog_id, b"u_texture")
            GL.glUniform1i(loc_tex, 0)
            GL.glUniform1i(loc_has_tex, 1)
        else:
            GL.glUniform1i(loc_has_tex, 0)

        if mask_tex_id > 0 and render_mode in (3, 4):
            GL.glActiveTexture(GL.GL_TEXTURE1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, mask_tex_id)
            loc_mtex = GL.glGetUniformLocation(prog_id, b"u_mask_tex")
            GL.glUniform1i(loc_mtex, 1)

        loc_has_cut = GL.glGetUniformLocation(prog_id, b"u_has_cutout")
        if cutout_tex_id > 0 and cutout_opacity > 0.001 and render_mode in (0, 3, 4):
            GL.glActiveTexture(GL.GL_TEXTURE2)
            GL.glBindTexture(GL.GL_TEXTURE_2D, cutout_tex_id)
            loc_ctex = GL.glGetUniformLocation(prog_id, b"u_cutout_tex")
            GL.glUniform1i(loc_ctex, 2)
            loc_cop = GL.glGetUniformLocation(prog_id, b"u_cutout_opacity")
            GL.glUniform1f(loc_cop, float(max(0.0, min(1.0, cutout_opacity))))
            GL.glUniform1i(loc_has_cut, 1)
        else:
            GL.glUniform1i(loc_has_cut, 0)

        if render_mode == 3:
            loc_mcol = GL.glGetUniformLocation(prog_id, b"u_mask_color")
            GL.glUniform3f(loc_mcol, float(mask_color[0]), float(mask_color[1]), float(mask_color[2]))

        if render_mode == 4:
            fx = fx_params or {}
            blur = float(fx.get("blur", 0.0))
            bright = float(fx.get("brightness", 0.0))
            contrast = float(fx.get("contrast", 1.0))
            sat = float(fx.get("saturation", 1.0))
            hue_rad = math.radians(float(fx.get("hue_shift", 0.0)))

            loc_fx1 = GL.glGetUniformLocation(prog_id, b"u_fx_params1")
            GL.glUniform4f(loc_fx1, blur, bright, contrast, sat)
            loc_hue = GL.glGetUniformLocation(prog_id, b"u_fx_hue_rad")
            GL.glUniform1f(loc_hue, hue_rad)

        pos_loc = self._shader.attributeLocation("a_pos")
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        GL.glEnableVertexAttribArray(pos_loc)
        GL.glVertexAttribPointer(pos_loc, 2, GL.GL_FLOAT, GL.GL_FALSE, 0, self._quad_vertices)
        GL.glDrawArrays(GL.GL_TRIANGLE_STRIP, 0, 4)
        GL.glDisableVertexAttribArray(pos_loc)

        if cutout_tex_id > 0:
            GL.glActiveTexture(GL.GL_TEXTURE2)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        if mask_tex_id > 0:
            GL.glActiveTexture(GL.GL_TEXTURE1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glActiveTexture(GL.GL_TEXTURE0)
        if tex_id > 0:
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        self._shader.release()

    def _reference_dimensions(self) -> Tuple[int, int]:
        """Retourne la résolution de référence (largeur, hauteur) de la Surface active (ex: 1920x1080 -> 16:9)."""
        if self.output_index is not None and not self.editor_mode and not self.mask_editor_mode:
            matched = [s for s in self.model.surfaces if s.applies_to_output(self.output_index)]
            if matched:
                return max(1, int(matched[0].ref_width)), max(1, int(matched[0].ref_height))
        surf = self.current_editor_surface()
        if surf is not None:
            return max(1, int(surf.ref_width)), max(1, int(surf.ref_height))
        return 1920, 1080

    @staticmethod
    def _aspect_label(w: int, h: int) -> str:
        from math import gcd
        g = gcd(max(1, w), max(1, h))
        aw, ah = w // g, h // g
        if (aw, ah) == (8, 5):
            return "16:10"
        return f"{aw}:{ah}"

    def get_current_fps(self, now: Optional[float] = None) -> float:
        """Retourne le nombre réel d'images/seconde rendues sur ce canevas OpenGL sur la dernière seconde."""
        t_now = time.perf_counter() if now is None else float(now)
        while self._fps_timestamps and (t_now - self._fps_timestamps[0]) > 1.25:
            self._fps_timestamps.popleft()
        n = len(self._fps_timestamps)
        if n < 2:
            return 0.0
        span = max(0.05, self._fps_timestamps[-1] - self._fps_timestamps[0])
        if (t_now - self._fps_timestamps[-1]) > 0.9:
            return 0.0
        return min(120.0, (n - 1) / span)

    def set_snap_enabled(self, enabled: bool):
        """Active ou désactive l'aimantation (snap) et les guides d'alignement dans les éditeurs Mapping & Masques."""
        self.snap_enabled = bool(enabled)
        if not self.snap_enabled and self._active_snap_guides:
            self._active_snap_guides.clear()
            self.update()

    def _paint_snap_guides(self, painter: QPainter, inner: QRectF):
        """Dessine de fins repères d'alignement (guides d'aimantation) pendant un glisser."""
        if not self._active_snap_guides:
            return
        painter.save()
        top_y = 0.0 if self.mask_editor_mode else inner.top()
        bot_y = float(self.height()) if self.mask_editor_mode else inner.bottom()
        left_x = 0.0 if self.mask_editor_mode else inner.left()
        right_x = float(self.width()) if self.mask_editor_mode else inner.right()
        for axis, norm_val in self._active_snap_guides:
            is_center = abs(norm_val - 0.5) < 0.002
            col = QColor(244, 114, 182, 225) if is_center else QColor(56, 189, 248, 220)
            painter.setPen(QPen(col, 1.2, Qt.PenStyle.DashLine))
            if axis == "v":
                x = inner.left() + norm_val * inner.width()
                painter.drawLine(QPointF(x, top_y), QPointF(x, bot_y))
            elif axis == "h":
                y = inner.top() + norm_val * inner.height()
                painter.drawLine(QPointF(left_x, y), QPointF(right_x, y))
        painter.restore()

    def _surface_snap_targets(self, exclude_surf: ProjectionSurface) -> Tuple[List[float], List[float]]:
        """Retourne les listes (xs_norm, ys_norm) d'aimantation : bords, centre et autres Surfaces."""
        xs: List[float] = [0.0, 0.5, 1.0]
        ys: List[float] = [0.0, 0.5, 1.0]
        for s in self.model.surfaces:
            if s is exclude_surf or s.id == exclude_surf.id:
                continue
            rw = max(1.0, float(s.ref_width))
            rh = max(1.0, float(s.ref_height))
            s_xs = (s.tl_x / rw, s.tr_x / rw, s.bl_x / rw, s.br_x / rw)
            s_ys = (s.tl_y / rh, s.tr_y / rh, s.bl_y / rh, s.br_y / rh)
            xs.extend([min(s_xs), 0.5 * (min(s_xs) + max(s_xs)), max(s_xs)])
            ys.extend([min(s_ys), 0.5 * (min(s_ys) + max(s_ys)), max(s_ys)])
        return xs, ys

    def _mask_snap_targets(self, exclude_mask: VectorMask) -> Tuple[List[float], List[float]]:
        """Retourne les listes (us, vs) d'aimantation : bords, centre et autres Masques."""
        us: List[float] = [0.0, 0.5, 1.0]
        vs: List[float] = [0.0, 0.5, 1.0]
        for m in self.model.masks:
            if m is exclude_mask or m.id == exclude_mask.id or not m.points:
                continue
            if m.shape_type == "circle" and len(m.points) >= 3:
                cx, cy = float(m.points[0][0]), float(m.points[0][1])
                rx = math.hypot(float(m.points[1][0]) - cx, float(m.points[1][1]) - cy)
                ry = math.hypot(float(m.points[2][0]) - cx, float(m.points[2][1]) - cy)
                us.extend([cx - rx, cx, cx + rx])
                vs.extend([cy - ry, cy, cy + ry])
            else:
                m_us = [float(p[0]) for p in m.points]
                m_vs = [float(p[1]) for p in m.points]
                us.extend([min(m_us), 0.5 * (min(m_us) + max(m_us)), max(m_us)])
                vs.extend([min(m_vs), 0.5 * (min(m_vs) + max(m_vs)), max(m_vs)])
        return us, vs

    def _snap_1d_candidates(
        self, candidates: List[float], targets: List[float], tol_norm: float
    ) -> Tuple[float, Optional[float]]:
        best_delta = 0.0
        best_abs = tol_norm
        matched: Optional[float] = None
        for c in candidates:
            for t in targets:
                d = t - c
                ad = abs(d)
                if ad <= best_abs:
                    best_abs = ad
                    best_delta = d
                    matched = t
        return best_delta, matched

    def paintGL(self):
        t_now = time.perf_counter()
        self._fps_timestamps.append(t_now)
        while len(self._fps_timestamps) > 2 and (t_now - self._fps_timestamps[0]) > 1.25:
            self._fps_timestamps.popleft()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.beginNativePainting()

        try:
            ctx = self.context()
            if ctx is None or not ctx.isValid():
                return
            if self._shader is None or not self._shader.isLinked():
                self._init_gl_shader()
            if self._needs_texture_purge or len(self._textures) > 24:
                self._purge_orphan_textures()
            dpr = self.devicePixelRatioF()
            full_w = max(1, int(round(self.width() * dpr)))
            full_h = max(1, int(round(self.height() * dpr)))
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
            GL.glViewport(0, 0, full_w, full_h)

            # Fond extérieur (bandes letterbox / pillarbox autour du cadre 16:9 proportionnel)
            if self.editor_mode or self.mask_editor_mode or self.is_preview:
                GL.glClearColor(0.06, 0.07, 0.09, 1.0)
            else:
                GL.glClearColor(0.0, 0.0, 0.0, 1.0)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)

            # Calcul du viewport strictement proportionnel à la résolution de la Surface (ex: 1920x1080 = 16:9)
            inner = self._canvas_inner_rect()
            vp_x = int(round(inner.left() * dpr))
            vp_y = int(round((self.height() - inner.bottom()) * dpr))
            vp_w = max(1, int(round(inner.width() * dpr)))
            vp_h = max(1, int(round(inner.height() * dpr)))

            GL.glViewport(vp_x, vp_y, vp_w, vp_h)
            GL.glEnable(GL.GL_SCISSOR_TEST)
            GL.glScissor(vp_x, vp_y, vp_w, vp_h)
            GL.glClearColor(0.0, 0.0, 0.0, 1.0)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            GL.glDisable(GL.GL_SCISSOR_TEST)

            is_blackout = False
            if self.engine is not None and getattr(self.engine, "_force_blackout", False):
                is_blackout = True

            any_visual_drawn = False

            # 1. RENDU DE LA PILE DE LAYERS (DE BAS EN HAUT : Layer 1 -> Layer 2 -> Layer 3)
            if not is_blackout and self.engine is not None:
                for layer in reversed(self.model.layers):
                    if not layer.visible or layer.opacity <= 0:
                        if self.output_index is None or self.output_index == 0:
                            layer.activity_level = 0.0
                            layer.active_cue_name = ""
                        continue

                    surface = self.model.get_surface_by_name(layer.surface_name)
                    if surface is None:
                        continue
                    if not self.editor_mode and not self.mask_editor_mode and not self._surface_matches_output(surface):
                        continue

                    _, H_inv_norm, _ = compute_surface_homographies(surface)
                    surf_op = surface.canvas_opacity / 100.0
                    layer_op = layer.opacity / 100.0

                    layer_slots = self.engine.get_visual_slots_for_layer(layer.name)
                    max_act = 0.0
                    active_title = ""
                    layer_sub_masks = self._active_masks_for_surface(
                        surface, mode_filter="subtractive", layer_name=layer.name, scope="layer"
                    )
                    cut_tex_id, cut_op = self._get_layer_cutout_texture(layer.id, layer_sub_masks)
                    fx_masks = self._active_masks_for_surface(
                        surface, mode_filter="fx", layer_name=layer.name, scope="any"
                    )
                    layer_add_masks = self._active_masks_for_surface(
                        surface, mode_filter="additive", layer_name=layer.name, scope="layer"
                    )

                    for slot in layer_slots:
                        cue_op = max(0.0, min(1.0, slot.current_visual_opacity))
                        m_ov = getattr(slot, "media_overrides", None)
                        local_m_op = 1.0
                        if isinstance(m_ov, dict) and "media_opacity" in m_ov:
                            try:
                                local_m_op = max(0.0, min(1.0, float(m_ov.get("media_opacity", 100.0)) / 100.0))
                            except (TypeError, ValueError):
                                local_m_op = 1.0
                        eff_opacity = cue_op * local_m_op * layer_op * surf_op
                        if eff_opacity <= 0.002:
                            continue

                        img_to_draw: Optional[QImage] = None
                        if slot.cue.cue_type == "Vidéo" and slot.current_video_image is not None:
                            img_to_draw = slot.current_video_image
                        elif slot.cue.cue_type == "Image":
                            s_img = getattr(slot, "static_image", None)
                            if s_img is not None and not s_img.isNull():
                                img_to_draw = s_img
                            elif slot.static_pixmap is not None and not slot.static_pixmap.isNull():
                                img_to_draw = slot.static_pixmap.toImage()
                            else:
                                err_detail = getattr(slot, "image_load_error", "") or (
                                    f"image non chargée ({slot.cue.file_path or slot.cue.name})"
                                )
                                self._log_texture_error_once(
                                    (slot.cue.id, "slot_null", slot.cue.file_path),
                                    f"Sortie OpenGL : impossible d'afficher « {slot.cue.name} » — {err_detail}",
                                )

                        if img_to_draw is not None and not img_to_draw.isNull():
                            tex_id = self._upload_qimage_to_texture(slot.cue.id, img_to_draw, label=slot.cue.name)
                            if tex_id > 0:
                                blend = layer.blend_mode if layer.blend_mode else slot.cue.blend_mode
                                surf_asp = float(max(1, surface.ref_width)) / float(max(1, surface.ref_height))
                                surf_se = self._surface_soft_edge_tuple(surface)
                                self._apply_gl_blend_mode(blend)
                                self._draw_warped_quad(
                                    H_inv_norm,
                                    tex_id,
                                    eff_opacity,
                                    render_mode=0,
                                    cutout_tex_id=cut_tex_id,
                                    cutout_opacity=cut_op,
                                    media_overrides=m_ov,
                                    surface_aspect=surf_asp,
                                    soft_edge=surf_se,
                                )
                                any_visual_drawn = True

                                # Application en temps réel des Masques d'Effets Localisés (FX globaux + spécifiques à ce layer)
                                for fx_m in fx_masks:
                                    m_tex = self._upload_mask_to_texture(fx_m)
                                    if m_tex > 0:
                                        self._apply_gl_blend_mode("Normal")
                                        self._draw_warped_quad(
                                            H_inv_norm,
                                            tex_id,
                                            eff_opacity * fx_m.opacity,
                                            render_mode=4,
                                            mask_tex_id=m_tex,
                                            fx_params=fx_m.fx_params,
                                            cutout_tex_id=cut_tex_id,
                                            cutout_opacity=cut_op,
                                            media_overrides=m_ov,
                                            surface_aspect=surf_asp,
                                            soft_edge=surf_se,
                                        )

                                max_act = max(max_act, eff_opacity)
                                active_title = slot.cue.name

                    # Masques additifs ciblant uniquement ce Layer (appliqués à sa profondeur Z sans altérer les autres layers)
                    if layer_add_masks:
                        surf_se = self._surface_soft_edge_tuple(surface)
                        for add_m in layer_add_masks:
                            m_tex = self._upload_mask_to_texture(add_m)
                            if m_tex <= 0:
                                continue
                            self._apply_gl_blend_mode("Normal")
                            self._draw_warped_quad(
                                H_inv_norm,
                                0,
                                add_m.opacity * layer_op * surf_op,
                                render_mode=3,
                                mask_tex_id=m_tex,
                                mask_color=hex_to_rgb_floats(add_m.color),
                                cutout_tex_id=cut_tex_id,
                                cutout_opacity=cut_op,
                                soft_edge=surf_se,
                            )

                    layer.activity_level = max_act
                    layer.active_cue_name = active_title

            # 2. RENDU DE LA MIRE UNIFIÉE COMPLÈTE QSTACK (LOGO + COLORIMÉTRIE + LUMINOSITÉ + GRILLE + SOFT-EDGE GPU)
            if self.editor_mode:
                surf = self.current_editor_surface()
                if surf is not None and (self.global_test_grid or surf.show_mire):
                    _, H_inv_norm, _ = compute_surface_homographies(surf)
                    surf_op = max(0.25, surf.canvas_opacity / 100.0)
                    surf_asp = float(max(1, surf.ref_width)) / float(max(1, surf.ref_height))
                    surf_se = self._surface_soft_edge_tuple(surf)
                    mire_tex = self._ensure_test_card_texture(surf)
                    self._apply_gl_blend_mode("Add" if any_visual_drawn else "Normal")
                    self._draw_warped_quad(
                        H_inv_norm,
                        mire_tex,
                        surf_op,
                        render_mode=2,
                        surface_aspect=surf_asp,
                        soft_edge=surf_se,
                    )

                    if not any_visual_drawn:
                        for fx_m in self._active_masks_for_surface(surf, mode_filter="fx", scope="global"):
                            m_tex = self._upload_mask_to_texture(fx_m)
                            if m_tex > 0:
                                self._apply_gl_blend_mode("Normal")
                                self._draw_warped_quad(
                                    H_inv_norm,
                                    mire_tex,
                                    surf_op * fx_m.opacity,
                                    render_mode=4,
                                    mask_tex_id=m_tex,
                                    fx_params=fx_m.fx_params,
                                    surface_aspect=surf_asp,
                                    soft_edge=surf_se,
                                )
            elif self.mask_editor_mode and not any_visual_drawn:
                surf = self.current_editor_surface()
                if surf is not None:
                    _, H_inv_norm, _ = compute_surface_homographies(surf)
                    surf_op = max(0.25, surf.canvas_opacity / 100.0)
                    surf_asp = float(max(1, surf.ref_width)) / float(max(1, surf.ref_height))
                    surf_se = self._surface_soft_edge_tuple(surf)
                    mire_tex = self._ensure_test_card_texture(surf)
                    self._apply_gl_blend_mode("Normal")
                    self._draw_warped_quad(
                        H_inv_norm,
                        mire_tex,
                        surf_op,
                        render_mode=2,
                        surface_aspect=surf_asp,
                        soft_edge=surf_se,
                    )

                    for fx_m in self._active_masks_for_surface(surf, mode_filter="fx", scope="any"):
                        m_tex = self._upload_mask_to_texture(fx_m)
                        if m_tex > 0:
                            self._apply_gl_blend_mode("Normal")
                            self._draw_warped_quad(
                                H_inv_norm,
                                mire_tex,
                                surf_op * fx_m.opacity,
                                render_mode=4,
                                mask_tex_id=m_tex,
                                fx_params=fx_m.fx_params,
                                surface_aspect=surf_asp,
                                soft_edge=surf_se,
                            )
            elif not is_blackout:
                for surf in self.model.surfaces:
                    if not self._surface_matches_output(surf):
                        continue
                    if self.global_test_grid or surf.show_mire:
                        _, H_inv_norm, _ = compute_surface_homographies(surf)
                        surf_asp = float(max(1, surf.ref_width)) / float(max(1, surf.ref_height))
                        surf_se = self._surface_soft_edge_tuple(surf)
                        mire_tex = self._ensure_test_card_texture(surf)
                        self._apply_gl_blend_mode("Normal")
                        self._draw_warped_quad(
                            H_inv_norm,
                            mire_tex,
                            surf.canvas_opacity / 100.0,
                            render_mode=2,
                            surface_aspect=surf_asp,
                            soft_edge=surf_se,
                        )
                        if not any_visual_drawn:
                            for fx_m in self._active_masks_for_surface(surf, mode_filter="fx", scope="global"):
                                m_tex = self._upload_mask_to_texture(fx_m)
                                if m_tex > 0:
                                    self._draw_warped_quad(
                                        H_inv_norm,
                                        mire_tex,
                                        (surf.canvas_opacity / 100.0) * fx_m.opacity,
                                        render_mode=4,
                                        mask_tex_id=m_tex,
                                        fx_params=fx_m.fx_params,
                                        surface_aspect=surf_asp,
                                        soft_edge=surf_se,
                                    )

            # 3. RENDU DES MASQUES VECTORIELS SOUSTRACTIFS & ADDITIFS GLOBAUX (SURCOUCHE SUR TOUS LES LAYERS)
            #    (Dans l'éditeur de masques sans média actif, on prévisualise aussi les masques ciblés sur la mire.)
            if not is_blackout and self.model.masks:
                surfaces_to_mask = (
                    [self.current_editor_surface()]
                    if (self.editor_mode or self.mask_editor_mode) and self.current_editor_surface() is not None
                    else [s for s in self.model.surfaces if self._surface_matches_output(s)]
                )
                overlay_scope = "any" if (self.mask_editor_mode and not any_visual_drawn) else "global"
                for surf in surfaces_to_mask:
                    if surf is None:
                        continue
                    _, H_inv_norm, _ = compute_surface_homographies(surf)
                    surf_op = surf.canvas_opacity / 100.0
                    surf_se = self._surface_soft_edge_tuple(surf)
                    for m in self._active_masks_for_surface(surf, scope=overlay_scope):
                        if m.mask_mode not in ("subtractive", "additive"):
                            continue
                        m_tex = self._upload_mask_to_texture(m)
                        if m_tex <= 0:
                            continue
                        self._apply_gl_blend_mode("Normal")
                        rgb = (0.0, 0.0, 0.0) if m.mask_mode == "subtractive" else hex_to_rgb_floats(m.color)
                        self._draw_warped_quad(
                            H_inv_norm,
                            0,
                            m.opacity * surf_op,
                            render_mode=3,
                            mask_tex_id=m_tex,
                            mask_color=rgb,
                            soft_edge=surf_se,
                        )

            # Restaurer un état OpenGL strictement propre avant que QPainter ne dessine le texte et les poignées 2D
            GL.glUseProgram(0)
            GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 4)
            GL.glActiveTexture(GL.GL_TEXTURE2)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glActiveTexture(GL.GL_TEXTURE1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
            GL.glDisable(GL.GL_SCISSOR_TEST)
            GL.glDisable(GL.GL_DEPTH_TEST)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glViewport(0, 0, full_w, full_h)
        finally:
            painter.endNativePainting()

        # 4. SUPERPOSITION 2D (POIGNÉES 4 COINS, SOMMETS DE MASQUES OU INFOS PREVIEW)
        if self.editor_mode or self.mask_editor_mode or self.is_preview:
            self._paint_overlay_2d(painter)
        painter.end()

    # --------------------------------------------------------------------------
    # OVERLAY 2D & CONVERSIONS GÉOMÉTRIQUES (PROPORTIONNEL 16:9)
    # --------------------------------------------------------------------------
    def _canvas_inner_rect(self) -> QRectF:
        """Retourne le rectangle strictement proportionnel à la résolution de la Surface de projection
        (ex: 1920x1080 -> ratio 16:9 centré avec letterbox/pillarbox)."""
        ref_w, ref_h = self._reference_dimensions()
        target_aspect = float(ref_w) / max(1.0, float(ref_h))

        if not self.editor_mode and not self.mask_editor_mode and not self.is_preview and not self.model.settings.keep_aspect_ratio:
            return QRectF(0.0, 0.0, float(self.width()), float(self.height()))

        if self.mask_editor_mode:
            # Marge extérieure confortable autour de la surface de projection pour placer/déplacer librement
            # les sommets, points et poignées de masques en dehors des bornes [0.0, 1.0].
            pad_x = max(36.0, min(96.0, float(self.width()) * 0.12))
            pad_y = max(32.0, min(78.0, float(self.height()) * 0.13))
            avail_w = max(80.0, float(self.width()) - 2.0 * pad_x)
            avail_h = max(60.0, float(self.height()) - 2.0 * pad_y)
        else:
            pad = 14.0 if self.editor_mode else (3.0 if self.is_preview else 0.0)
            avail_w = max(40.0, float(self.width()) - 2.0 * pad)
            avail_h = max(30.0, float(self.height()) - 2.0 * pad)

        if (avail_w / avail_h) > target_aspect:
            rh = avail_h
            rw = rh * target_aspect
        else:
            rw = avail_w
            rh = rw / target_aspect

        rx = (float(self.width()) - rw) * 0.5
        ry = (float(self.height()) - rh) * 0.5
        return QRectF(rx, ry, rw, rh)

    def _ref_to_widget_pt(self, px: float, py: float, surf: ProjectionSurface) -> QPointF:
        rect = self._canvas_inner_rect()
        nx = px / max(1.0, float(surf.ref_width))
        ny = py / max(1.0, float(surf.ref_height))
        return QPointF(rect.left() + nx * rect.width(), rect.top() + ny * rect.height())

    def _widget_to_ref_pt(self, wx: float, wy: float, surf: ProjectionSurface) -> Tuple[int, int]:
        rect = self._canvas_inner_rect()
        nx = (wx - rect.left()) / max(1.0, rect.width())
        ny = (wy - rect.top()) / max(1.0, rect.height())
        nx = max(0.0, min(1.0, nx))
        ny = max(0.0, min(1.0, ny))
        return int(round(nx * surf.ref_width)), int(round(ny * surf.ref_height))

    def _uv_to_widget_pt(self, u: float, v: float, surf: Optional[ProjectionSurface]) -> QPointF:
        """Convertit une coordonnée normalisée UV [0..1]^2 de masque en point écran QPointF."""
        rect = self._canvas_inner_rect()
        if surf is not None:
            H_norm, _, _ = compute_surface_homographies(surf)
            p = H_norm @ np.array([float(u), float(v), 1.0], dtype=np.float64)
            denom = p[2] if abs(p[2]) > 1e-8 else 1.0
            sx, sy = float(p[0] / denom), float(p[1] / denom)
        else:
            sx, sy = float(u), float(v)
        return QPointF(rect.left() + sx * rect.width(), rect.top() + sy * rect.height())

    def _widget_to_uv_pt(self, wx: float, wy: float, surf: Optional[ProjectionSurface]) -> Tuple[float, float]:
        """Convertit une position souris widget (wx, wy) en coordonnée normalisée UV étendue [-0.75..+1.75],
        autorisant le placement libre des sommets et poignées de masques hors surface de projection."""
        rect = self._canvas_inner_rect()
        sx = (wx - rect.left()) / max(1.0, rect.width())
        sy = (wy - rect.top()) / max(1.0, rect.height())
        if surf is not None:
            _, H_inv_norm, _ = compute_surface_homographies(surf)
            p = H_inv_norm @ np.array([sx, sy, 1.0], dtype=np.float64)
            denom = p[2] if abs(p[2]) > 1e-8 else 1.0
            u, v = float(p[0] / denom), float(p[1] / denom)
        else:
            u, v = sx, sy
        u = clamp_mask_uv(u)
        v = clamp_mask_uv(v)
        return u, v

    @staticmethod
    def _draw_vector_rotation_handle(painter: QPainter, center: QPointF, radius: float, is_active: bool):
        """Dessine la poignée circulaire de rotation en pur vectoriel QPainter (arc + pointe de flèche nets, sans glyphe texte)."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = float(center.x()), float(center.y())
        halo_r = radius + (5.5 if is_active else 3.2)

        # Halo extérieur violet doux
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(168, 85, 247, 130 if is_active else 68)))
        painter.drawEllipse(center, halo_r, halo_r)

        # Pastille circulaire principale
        painter.setPen(QPen(QColor("#ffffff"), 1.45))
        painter.setBrush(QBrush(QColor("#c084fc" if is_active else "#9333ea")))
        painter.drawEllipse(center, radius, radius)

        # Flèche circulaire vectorielle (arc ~260° dans le sens horaire + pointe triangulaire nette)
        arc_r = max(2.8, radius * 0.54)
        arc_rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2.0, arc_r * 2.0)
        arc_path = QPainterPath()
        # Départ à 145° (haut-gauche) -> balayage horaire (-255°) jusqu'à -110° (bas-gauche / droite supérieure)
        # En coordonnées Qt (0° = Est, sens positif = anti-horaire) : départ 55°, balayage +260° (anti-horaire)
        # ou sens horaire : départ 125°, balayage -260° -> fin à -135° (soit 225°). Utilisons départ 220°, balayage -255° -> fin à -35° (325°, côté droit).
        start_deg = 225.0
        sweep_deg = -255.0
        arc_path.arcMoveTo(arc_rect, start_deg)
        arc_path.arcTo(arc_rect, start_deg, sweep_deg)

        arc_pen = QPen(QColor("#ffffff"), 1.55)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        arc_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(arc_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(arc_path)

        # Pointe de flèche vectorielle orientée tangente à l'extrémité de l'arc (angle_end = start_deg + sweep_deg)
        end_deg = start_deg + sweep_deg  # -30° (sens trigonométrique Qt, y inversé)
        end_rad = math.radians(end_deg)
        tip = QPointF(cx + arc_r * math.cos(end_rad), cy - arc_r * math.sin(end_rad))
        # Tangente dans le sens horaire (sweep < 0) : d/d(-theta) = (sin(theta), cos(theta)) en coordonnées écran (x droite, y bas)
        tx = math.sin(end_rad)
        ty = math.cos(end_rad)
        nx = -ty
        ny = tx
        head_len = max(2.5, radius * 0.42)
        head_w = max(1.8, radius * 0.30)
        tip_fwd = QPointF(tip.x() + tx * (head_len * 0.45), tip.y() + ty * (head_len * 0.45))
        base = QPointF(tip_fwd.x() - tx * head_len, tip_fwd.y() - ty * head_len)
        arrow_poly = QPolygonF([
            tip_fwd,
            QPointF(base.x() + nx * head_w, base.y() + ny * head_w),
            QPointF(base.x() - nx * head_w, base.y() - ny * head_w),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawPolygon(arrow_poly)
        painter.restore()

    def _paint_overlay_2d(self, painter: QPainter):
        inner = self._canvas_inner_rect()
        ref_w, ref_h = self._reference_dimensions()
        ratio_txt = self._aspect_label(ref_w, ref_h)

        if self.is_preview and not self.editor_mode and not self.mask_editor_mode:
            # Cadre proportionnel 16:9 du moniteur Preview
            painter.setPen(QPen(QColor("#334155"), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(inner)

            # Dessiner en filaire discret les contours des Surfaces dans la couleur du Layer routé dessus
            hud_layer_colors: List[str] = []
            surface_dot_anchors: List[Tuple[QPointF, List[str]]] = []
            for idx, surf in enumerate(self.model.surfaces):
                if not self._surface_matches_output(surf):
                    continue
                pts = [
                    self._ref_to_widget_pt(surf.tl_x, surf.tl_y, surf),
                    self._ref_to_widget_pt(surf.tr_x, surf.tr_y, surf),
                    self._ref_to_widget_pt(surf.br_x, surf.br_y, surf),
                    self._ref_to_widget_pt(surf.bl_x, surf.bl_y, surf),
                ]
                routed_lyrs = self.model.get_layers_for_surface(surf.name)
                if routed_lyrs:
                    # Priorité au Layer actif en lecture sur cette surface, sinon premier Layer routé
                    lead_lyr = next((l for l in routed_lyrs if getattr(l, "activity_level", 0.0) > 0.01), routed_lyrs[0])
                    col_surf = QColor(self.model.get_layer_color(lead_lyr.name))
                    col_surf.setAlpha(185 if getattr(lead_lyr, "activity_level", 0.0) > 0.01 else 125)
                    s_cols: List[str] = []
                    for r_lyr in routed_lyrs[:4]:
                        lc_hex = self.model.get_layer_color(r_lyr.name)
                        s_cols.append(lc_hex)
                        if lc_hex not in hud_layer_colors:
                            hud_layer_colors.append(lc_hex)
                    surface_dot_anchors.append((pts[0], s_cols))
                else:
                    col_surf = QColor(74, 222, 128, 115) if idx == 0 else QColor(56, 189, 248, 95)
                pen = QPen(col_surf, 1.3 if routed_lyrs else 1.0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                for i in range(4):
                    painter.drawLine(pts[i], pts[(i + 1) % 4])

            # Cartouche HUD unique et net en haut à gauche (pastilles Layers intégrées + résolution/ratio + masques)
            # Évite toute superposition entre pastilles de surface, texte HUD et rendu HiDPI OpenGL2.
            mask_count = sum(1 for m in self.model.masks if m.enabled)
            is_multi_out = bool(
                self.output_index is not None
                and (self.output_index > 0 or self.model.settings.get_output_count() > 1)
            )
            out_prefix = f"S{self.output_index + 1} • " if is_multi_out else ""
            if mask_count:
                mask_suffix = f" • {mask_count}M" if inner.width() < 260 else (
                    f" • {mask_count} masque" if mask_count == 1 else f" • {mask_count} masques"
                )
            else:
                mask_suffix = ""
            badge_txt = f"{out_prefix}{ref_w}×{ref_h} ({ratio_txt}){mask_suffix}"

            font_b = QFont("Segoe UI")
            font_b.setPixelSize(11)
            font_b.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font_b)
            fm_b = QFontMetricsF(font_b, painter.device())

            shown_dots = hud_layer_colors[:4] if inner.width() >= 180 else []
            dots_block_w = (len(shown_dots) * 9.0 + 5.0) if shown_dots else 0.0
            pad_x = 9.0
            max_badge_w = max(72.0, inner.width() - 16.0)
            avail_txt_w = max(36.0, max_badge_w - pad_x * 2.0 - dots_block_w)
            elided_txt = fm_b.elidedText(badge_txt, Qt.TextElideMode.ElideRight, avail_txt_w)
            txt_w = fm_b.horizontalAdvance(elided_txt)
            badge_w = min(max_badge_w, max(84.0, pad_x * 2.0 + dots_block_w + txt_w + 2.0))
            badge_h = max(22.0, math.ceil(fm_b.height()) + 8.0)
            badge_r = QRectF(inner.left() + 8.0, inner.top() + 8.0, badge_w, badge_h)

            # Dessiner les pastilles individuelles uniquement sur les surfaces décalées hors du cartouche HUD
            hud_guard = badge_r.adjusted(-6.0, -6.0, 6.0, 6.0)
            if inner.width() >= 180:
                for anchor_pt, s_cols in surface_dot_anchors:
                    if hud_guard.contains(anchor_pt):
                        continue
                    dot_x = anchor_pt.x() + 6.0
                    dot_y = anchor_pt.y() + 6.0
                    for lc_hex in s_cols:
                        painter.setPen(QPen(QColor(15, 23, 42, 220), 1.0))
                        painter.setBrush(QBrush(QColor(lc_hex)))
                        painter.drawEllipse(QPointF(dot_x, dot_y), 3.2, 3.2)
                        dot_x += 8.5

            # Fond sombre semi-transparent arrondi + bordure subtile
            painter.setPen(QPen(QColor(148, 163, 184, 85), 1.0))
            painter.setBrush(QBrush(QColor(15, 23, 42, 224)))
            painter.drawRoundedRect(badge_r, 5.0, 5.0)

            cur_x = badge_r.left() + pad_x
            if shown_dots:
                cy_dot = badge_r.center().y()
                for lc_hex in shown_dots:
                    painter.setPen(QPen(QColor(15, 23, 42, 220), 1.0))
                    painter.setBrush(QBrush(QColor(lc_hex)))
                    painter.drawEllipse(QPointF(cur_x + 3.2, cy_dot), 3.2, 3.2)
                    cur_x += 9.0
                cur_x += 5.0

            txt_rect = QRectF(cur_x, badge_r.top(), max(20.0, badge_r.right() - cur_x - pad_x + 2.0), badge_r.height())
            painter.setPen(QColor("#E2E8F0"))
            painter.drawText(txt_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_txt)
            return

        # Mode Éditeur de Masques Vectoriels & Effets Localisés
        if self.mask_editor_mode:
            self._paint_mask_editor_overlay(painter, inner, ref_w, ref_h, ratio_txt)
            return

        # Mode Éditeur de Mapping 4 Coins (strictement proportionnel au ratio de la Surface, ex: 16:9)
        surf = self.current_editor_surface()
        if surf is None:
            return

        p_tl = self._ref_to_widget_pt(surf.tl_x, surf.tl_y, surf)
        p_tr = self._ref_to_widget_pt(surf.tr_x, surf.tr_y, surf)
        p_bl = self._ref_to_widget_pt(surf.bl_x, surf.bl_y, surf)
        p_br = self._ref_to_widget_pt(surf.br_x, surf.br_y, surf)

        painter.setPen(QPen(QColor(148, 163, 184, 130), 1.2, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(inner)

        routed_ed_lyrs = self.model.get_layers_for_surface(surf.name)
        if routed_ed_lyrs:
            lead_ed = next((l for l in routed_ed_lyrs if getattr(l, "activity_level", 0.0) > 0.01), routed_ed_lyrs[0])
            surf_outline_col = QColor(self.model.get_layer_color(lead_ed.name))
        else:
            surf_outline_col = QColor("#22c55e")
        painter.setPen(QPen(surf_outline_col, 2.2))
        painter.drawLine(p_tl, p_tr)
        painter.drawLine(p_tr, p_br)
        painter.drawLine(p_br, p_bl)
        painter.drawLine(p_bl, p_tl)

        # Bandeau/badges discrets des Layers routés sur cette Surface (coin haut-droit du cadre)
        if routed_ed_lyrs:
            font_lp = QFont("Segoe UI", 8, QFont.Weight.Bold)
            painter.setFont(font_lp)
            fm_lp = QFontMetrics(font_lp)
            px_right = inner.right() - 8.0
            py_top = inner.top() + 8.0
            for r_lyr in reversed(routed_ed_lyrs[:4]):
                lc_hex = self.model.get_layer_color(r_lyr.name)
                lc = QColor(lc_hex)
                short_n = r_lyr.name.split(":")[0].strip() if ":" in r_lyr.name else r_lyr.name
                is_live_l = getattr(r_lyr, "activity_level", 0.0) > 0.01
                pill_txt = f"{short_n}{' ●' if is_live_l else ''}"
                pw = float(fm_lp.horizontalAdvance(pill_txt) + 24)
                pr = QRectF(px_right - pw, py_top, pw, 20.0)
                if pr.left() < inner.left() + 120.0:
                    break
                painter.setPen(QPen(lc, 1.2))
                painter.setBrush(QBrush(QColor(15, 23, 42, 215)))
                painter.drawRoundedRect(pr, 4.0, 4.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(lc))
                painter.drawEllipse(QPointF(pr.left() + 9.0, pr.center().y()), 4.0, 4.0)
                painter.setPen(QColor("#f1f5f9"))
                painter.drawText(QRectF(pr.left() + 17.0, pr.top(), pr.width() - 20.0, pr.height()),
                                 Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, pill_txt)
                px_right -= (pw + 6.0)

        # Évaluation de l'échelle affichée de la surface sur le canevas (LOD des poignées pour petites surfaces)
        _disp_w, _disp_h, min_dim, is_small = self._surface_widget_metrics(p_tl, p_tr, p_bl, p_br)

        # Poignée centrale ✥ placée au centre projectif exact UV=(0.5, 0.5) (intersection des diagonales et de la mire)
        p_center = self._uv_to_widget_pt(0.5, 0.5, surf)
        is_moving_all = self._dragging_whole_surface
        is_center_hi = is_moving_all or (self._hovered_handle == "center") or (self._focused_handle == "center")
        is_center_focused = (self._focused_handle == "center")

        center_halo_r = (14.0 if is_center_hi else 9.0) if is_small else (17.0 if is_center_hi else 12.0)
        center_dot_r = (7.2 if is_center_hi else 6.0) if is_small else (9.2 if is_center_hi else 8.0)
        cross_half = 3.5 if is_small else 4.5

        painter.setPen(QPen(QColor("#7dd3fc"), 2.0) if is_center_focused else Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(56, 189, 248, 135 if is_center_hi else 65)))
        painter.drawEllipse(p_center, center_halo_r, center_halo_r)

        painter.setPen(QPen(QColor("#ffffff"), 1.8 if is_center_hi else 1.5))
        painter.setBrush(QBrush(QColor("#38bdf8" if is_center_hi else "#0369a1")))
        painter.drawEllipse(p_center, center_dot_r, center_dot_r)

        # Croix directionnelle au centre
        painter.setPen(QPen(QColor("#ffffff"), 1.5 if is_center_hi else 1.4))
        painter.drawLine(QPointF(p_center.x() - cross_half, p_center.y()), QPointF(p_center.x() + cross_half, p_center.y()))
        painter.drawLine(QPointF(p_center.x(), p_center.y() - cross_half), QPointF(p_center.x(), p_center.y() + cross_half))

        # Poignées de milieu de segment (masquées automatiquement sur les petites surfaces < 70 px pour garder l'intérieur cliquable)
        edges = self._edge_midpoints_widget(p_tl, p_tr, p_bl, p_br)
        if not is_small or self._dragging_edge is not None:
            trap_visual = bool(self.trapezoid_mode or self._dragging_trapezoid)
            for e_key, e_pt in edges.items():
                is_e_active = (self._dragging_edge == e_key)
                halo_col = QColor(245, 158, 11, 115 if is_e_active else 55) if trap_visual else QColor(56, 189, 248, 110 if is_e_active else 50)
                fill_col = QColor("#fbbf24" if is_e_active else "#f59e0b") if trap_visual else QColor("#7dd3fc" if is_e_active else "#38bdf8")
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(halo_col))
                painter.drawEllipse(e_pt, 10.5 if is_e_active else 8.0, 10.5 if is_e_active else 8.0)

                d_sz = 5.2 if is_e_active else 4.4
                diamond = QPolygonF([
                    QPointF(e_pt.x(), e_pt.y() - d_sz),
                    QPointF(e_pt.x() + d_sz, e_pt.y()),
                    QPointF(e_pt.x(), e_pt.y() + d_sz),
                    QPointF(e_pt.x() - d_sz, e_pt.y()),
                ])
                painter.setPen(QPen(QColor("#ffffff"), 1.3))
                painter.setBrush(QBrush(fill_col))
                painter.drawPolygon(diamond)

        # Poignée de rotation globale déportée au-dessus du bord supérieur (tige plus haute sur petite surface)
        p_rot = self._rotation_handle_widget_pt(p_tl, p_tr, p_bl, p_br)
        p_top_mid = edges["top"]
        p_bot_mid = edges["bottom"]
        d_top = math.hypot(p_rot.x() - p_top_mid.x(), p_rot.y() - p_top_mid.y())
        d_bot = math.hypot(p_rot.x() - p_bot_mid.x(), p_rot.y() - p_bot_mid.y())
        p_stem_anchor = p_bot_mid if (is_small and d_bot < d_top) else p_top_mid
        painter.setPen(QPen(QColor(168, 85, 247, 175), 1.4, Qt.PenStyle.DashLine))
        painter.drawLine(p_stem_anchor, p_rot)

        is_rot_active = self._dragging_rotation
        self._draw_vector_rotation_handle(painter, p_rot, 7.2, is_rot_active)

        corners = [
            ("tl", "HG", p_tl),
            ("tr", "HD", p_tr),
            ("bl", "BG", p_bl),
            ("br", "BD", p_br),
        ]
        corner_half = 4.2 if is_small else 5.5
        corner_halo_base = 7.0 if is_small else 9.0
        corner_halo_act = 9.5 if is_small else 12.0

        for key, short_lbl, pt in corners:
            is_focused = (self._focused_handle == key)
            is_hovered = (self._hovered_handle == key)
            is_dragged = (self._dragging_corner == key)
            is_emphasized = is_focused or is_hovered or is_dragged
            is_active = is_emphasized or is_moving_all or self._dragging_scale or self._dragging_rotation

            if is_focused:
                # Anneau lumineux ambre-doré haute visibilité lorsque le champ X/Y de ce coin a le focus clavier
                r_focus = (13.0 if is_small else 16.5)
                painter.setPen(QPen(QColor("#FBD38D"), 2.2))
                painter.setBrush(QBrush(QColor(251, 211, 141, 85)))
                painter.drawEllipse(pt, r_focus, r_focus)
            else:
                painter.setPen(QPen(QColor("#86efac"), 1.5) if (is_hovered or is_dragged) else Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(34, 197, 94, 125 if is_emphasized else (95 if is_active else 55))))
                r_halo = (corner_halo_act + 2.0) if is_emphasized else (corner_halo_act if is_active else corner_halo_base)
                painter.drawEllipse(pt, r_halo, r_halo)

            c_half = (corner_half + 1.4) if is_emphasized else corner_half
            handle_rect = QRectF(pt.x() - c_half, pt.y() - c_half, c_half * 2.0, c_half * 2.0)
            painter.setPen(QPen(QColor("#ffffff"), 1.8 if is_emphasized else (1.4 if is_small else 1.5)))
            fill_col = QColor("#F59E0B") if is_focused else (QColor("#4ade80") if is_active else QColor("#22c55e"))
            painter.setBrush(QBrush(fill_col))
            painter.drawRect(handle_rect)

            if is_emphasized:
                dx_lbl = -30.0 if key in ("tr", "br") else 10.0
                dy_lbl = -24.0 if key in ("bl", "br") else 8.0
                lx = max(6.0, min(self.width() - 34.0, pt.x() + dx_lbl))
                ly = max(6.0, min(self.height() - 22.0, pt.y() + dy_lbl))
                tag_r = QRectF(lx, ly, 26.0, 16.0)
                painter.setPen(QPen(QColor("#FBD38D" if is_focused else "#68D391"), 1.1))
                painter.setBrush(QBrush(QColor(15, 23, 42, 230)))
                painter.drawRoundedRect(tag_r, 4.0, 4.0)
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
                painter.setPen(QColor("#FEF3C7" if is_focused else "#DCFCE7"))
                painter.drawText(tag_r, Qt.AlignmentFlag.AlignCenter, short_lbl)

        # Badge de retour temps réel pendant une transformation géométrique (Zoom / Rotation / Trapèze / Axe)
        self._paint_snap_guides(painter, inner)
        if self._live_transform_badge:
            tb_w = max(124.0, float(len(self._live_transform_badge) * 7 + 18))
            tb_r = QRectF(
                max(8.0, min(self.width() - tb_w - 8.0, p_center.x() - tb_w * 0.5)),
                max(24.0, min(self.height() - 28.0, p_center.y() + 20.0)),
                tb_w,
                22.0,
            )
            painter.setPen(QPen(QColor("#90CDF4"), 1.0))
            painter.setBrush(QBrush(QColor(15, 23, 42, 235)))
            painter.drawRoundedRect(tb_r, 5.0, 5.0)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(tb_r, Qt.AlignmentFlag.AlignCenter, self._live_transform_badge)

    def _paint_mask_editor_overlay(self, painter: QPainter, inner: QRectF, ref_w: int, ref_h: int, ratio_txt: str):
        """Dessine le repère discret du contour de la surface de projection, les contours vectoriels
        (avec arrondi Bézier), les poignées globales (déplacement, rotation, échelle), les sommets
        interactifs (y compris hors surface) et l'aperçu du tracé libre."""
        surf = self.current_editor_surface()

        # Repère discret du cadre de sortie / surface de projection (0..1) avec zone extérieure libre
        painter.save()
        painter.setPen(QPen(QColor(144, 205, 244, 150), 1.3, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(inner)

        # Coins repères discrets aux 4 angles du cadre de projection
        tick = 8.0
        painter.setPen(QPen(QColor(144, 205, 244, 215), 1.6))
        for cx, cy, dx, dy in (
            (inner.left(), inner.top(), 1.0, 1.0),
            (inner.right(), inner.top(), -1.0, 1.0),
            (inner.left(), inner.bottom(), 1.0, -1.0),
            (inner.right(), inner.bottom(), -1.0, -1.0),
        ):
            painter.drawLine(QPointF(cx, cy), QPointF(cx + dx * tick, cy))
            painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * tick))

        # Si la surface active est déformée (mapping 4 coins), afficher aussi son contour exact en vert discret
        if surf is not None:
            is_warped = (
                surf.tl_x != 0 or surf.tl_y != 0
                or surf.tr_x != surf.ref_width or surf.tr_y != 0
                or surf.bl_x != 0 or surf.bl_y != surf.ref_height
                or surf.br_x != surf.ref_width or surf.br_y != surf.ref_height
            )
            if is_warped:
                s_pts = [
                    self._ref_to_widget_pt(surf.tl_x, surf.tl_y, surf),
                    self._ref_to_widget_pt(surf.tr_x, surf.tr_y, surf),
                    self._ref_to_widget_pt(surf.br_x, surf.br_y, surf),
                    self._ref_to_widget_pt(surf.bl_x, surf.bl_y, surf),
                ]
                painter.setPen(QPen(QColor(104, 211, 145, 165), 1.3, Qt.PenStyle.DashDotLine))
                painter.drawPolygon(QPolygonF(s_pts))

        # Micro-légende discrète placée dans la marge supérieure hors-surface (jamais sur l'image)
        if inner.top() >= 20.0:
            lbl_surf = f"Contour surface {ref_w}×{ref_h} ({ratio_txt})  •  Zone hors-surface libre"
            f_tag = QFont("Segoe UI")
            f_tag.setPixelSize(10)
            f_tag.setWeight(QFont.Weight.DemiBold)
            painter.setFont(f_tag)
            painter.setPen(QColor(148, 163, 184, 195))
            painter.drawText(
                QRectF(inner.left(), max(2.0, inner.top() - 18.0), inner.width(), 15.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                lbl_surf,
            )
        painter.restore()

        # Mode Tracé libre en cours : dessiner les masques existants en arrière-plan discret puis le tracé actif
        if self._freehand_active:
            for m in self.model.masks:
                self._draw_single_mask_wireframe(painter, m, surf, is_selected=False)
            self._paint_freehand_trace_overlay(painter, inner, surf)
            return

        if not self.model.masks:
            # Bandeau discret ancré en bas du canevas (ne recouvre jamais le logo central ni la mire)
            notice_txt = "Aucun masque — cliquez sur une forme ou « Tracé libre » à gauche"
            n_w = min(inner.width() - 16.0, 390.0)
            n_rect = QRectF(inner.center().x() - n_w * 0.5, inner.bottom() - 30.0, n_w, 22.0)
            painter.setPen(QPen(QColor(148, 163, 184, 95), 1.0))
            painter.setBrush(QBrush(QColor(15, 23, 42, 225)))
            painter.drawRoundedRect(n_rect, 6.0, 6.0)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            painter.setPen(QColor("#cbd5e1"))
            painter.drawText(n_rect, Qt.AlignmentFlag.AlignCenter, notice_txt)
            return

        active_mask = self.current_editor_mask()

        # Dessiner d'abord les autres masques en filaire discret, puis le masque sélectionné au premier plan
        for idx, m in enumerate(self.model.masks):
            is_sel = (idx == self.selected_mask_index)
            if not is_sel:
                self._draw_single_mask_wireframe(painter, m, surf, is_selected=False)

        if active_mask is not None:
            self._draw_single_mask_wireframe(painter, active_mask, surf, is_selected=True)

        self._paint_snap_guides(painter, inner)

        # Badge discret de retour temps réel pendant une transformation (placé en bas pour ne jamais masquer la forme)
        if self._live_transform_badge:
            tb_w = max(136.0, float(len(self._live_transform_badge) * 7 + 20))
            tb_r = QRectF(
                max(8.0, min(self.width() - tb_w - 8.0, inner.center().x() - tb_w * 0.5)),
                max(8.0, inner.bottom() - 30.0),
                tb_w,
                22.0,
            )
            painter.setPen(QPen(QColor("#90CDF4"), 1.0))
            painter.setBrush(QBrush(QColor(15, 23, 42, 235)))
            painter.drawRoundedRect(tb_r, 5.0, 5.0)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(tb_r, Qt.AlignmentFlag.AlignCenter, self._live_transform_badge)

    def _paint_freehand_trace_overlay(
        self, painter: QPainter, inner: QRectF, surf: Optional[ProjectionSurface]
    ):
        """Dessine l'aperçu temps réel d'un polygone en cours de tracé point par point."""
        pts_w = [self._uv_to_widget_pt(p[0], p[1], surf) for p in self._freehand_points]
        hover_w = (
            self._uv_to_widget_pt(self._freehand_hover_uv[0], self._freehand_hover_uv[1], surf)
            if self._freehand_hover_uv is not None
            else None
        )

        # Remplissage translucide d'aperçu dès 3 points
        if len(pts_w) >= 3:
            preview_pts = list(pts_w)
            if hover_w is not None and not self._freehand_hover_close:
                preview_pts.append(hover_w)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(245, 158, 11, 38)))
            painter.drawPolygon(QPolygonF(preview_pts))

        # Segments déjà posés
        if len(pts_w) >= 2:
            painter.setPen(QPen(QColor("#f59e0b"), 2.2))
            for i in range(len(pts_w) - 1):
                painter.drawLine(pts_w[i], pts_w[i + 1])

        # Segment élastique vers le curseur (ou aimanté vers le 1er sommet pour fermer)
        if pts_w and hover_w is not None:
            target_pt = pts_w[0] if (self._freehand_hover_close and len(pts_w) >= 3) else hover_w
            pen_col = QColor("#4ade80") if (self._freehand_hover_close and len(pts_w) >= 3) else QColor("#38bdf8")
            painter.setPen(QPen(pen_col, 1.8, Qt.PenStyle.DashLine))
            painter.drawLine(pts_w[-1], target_pt)

        # Sommets posés + anneau vert de fermeture sur le 1er sommet dès 3 points
        for idx, pt in enumerate(pts_w):
            is_first_close = (idx == 0 and len(pts_w) >= 3)
            if is_first_close:
                halo_r = 15.0 if self._freehand_hover_close else 11.5
                painter.setPen(QPen(QColor("#4ade80"), 2.0 if self._freehand_hover_close else 1.5))
                painter.setBrush(QBrush(QColor(74, 222, 128, 110 if self._freehand_hover_close else 50)))
                painter.drawEllipse(pt, halo_r, halo_r)
                painter.setPen(QPen(QColor("#ffffff"), 1.6))
                painter.setBrush(QBrush(QColor("#22c55e")))
                painter.drawEllipse(pt, 5.5, 5.5)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(245, 158, 11, 65)))
                painter.drawEllipse(pt, 8.0, 8.0)
                painter.setPen(QPen(QColor("#ffffff"), 1.4))
                painter.setBrush(QBrush(QColor("#fbbf24" if idx == len(pts_w) - 1 else "#d97706")))
                painter.drawEllipse(pt, 4.8, 4.8)

        # Bandeau de guidage discret en bas du canevas
        n_pts = len(pts_w)
        if n_pts == 0:
            msg = "Tracé libre : cliquez pour poser le 1er sommet • Échap : annuler"
        elif n_pts < 3:
            msg = f"Tracé libre : {n_pts} pt{'s' if n_pts > 1 else ''} • Cliquez pour continuer (min. 3 pts) • Clic droit / Retour : retirer • Échap : annuler"
        elif self._freehand_hover_close:
            msg = f"Tracé libre : {n_pts} pts • Cliquez pour FERMER et créer le masque"
        else:
            msg = f"Tracé libre : {n_pts} pts • Cliquez sur le 1er point (vert) ou Entrée pour fermer • Échap : annuler"
        b_w = min(inner.width() - 16.0, max(280.0, float(len(msg) * 6.2 + 24.0)))
        b_r = QRectF(inner.center().x() - b_w * 0.5, inner.bottom() - 30.0, b_w, 22.0)
        border_c = QColor("#4ade80") if self._freehand_hover_close else QColor("#f59e0b")
        painter.setPen(QPen(border_c, 1.1))
        painter.setBrush(QBrush(QColor(15, 23, 42, 235)))
        painter.drawRoundedRect(b_r, 6.0, 6.0)
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#f8fafc"))
        painter.drawText(b_r, Qt.AlignmentFlag.AlignCenter, msg)

    def _mask_aspect_ratio(self) -> float:
        ref_w, ref_h = self._reference_dimensions()
        return float(ref_w) / max(1.0, float(ref_h))

    @staticmethod
    def _mask_barycenter_uv(mask: VectorMask) -> Tuple[float, float]:
        if not mask.points:
            return 0.5, 0.5
        if mask.shape_type == "circle":
            return float(mask.points[0][0]), float(mask.points[0][1])
        n = float(len(mask.points))
        return (
            sum(float(p[0]) for p in mask.points) / n,
            sum(float(p[1]) for p in mask.points) / n,
        )

    def _mask_widget_bounds(
        self, mask: VectorMask, surf: Optional[ProjectionSurface]
    ) -> Tuple[QRectF, QPointF, List[QPointF]]:
        pts_w = [self._uv_to_widget_pt(p[0], p[1], surf) for p in mask.points]
        if not pts_w:
            r = self._canvas_inner_rect()
            return QRectF(r.center().x() - 20, r.center().y() - 20, 40, 40), r.center(), []
        if mask.shape_type == "circle" and len(pts_w) >= 3:
            c_pt = pts_w[0]
            ux, uy = pts_w[1].x() - c_pt.x(), pts_w[1].y() - c_pt.y()
            vx, vy = pts_w[2].x() - c_pt.x(), pts_w[2].y() - c_pt.y()
            rx_px = max(6.0, math.hypot(ux, uy))
            ry_px = max(6.0, math.hypot(vx, vy))
            theta = math.atan2(uy, ux) if math.hypot(ux, uy) > 1e-4 else 0.0
            hx = max(6.0, math.hypot(rx_px * math.cos(theta), ry_px * math.sin(theta)))
            hy = max(6.0, math.hypot(rx_px * math.sin(theta), ry_px * math.cos(theta)))
            return QRectF(c_pt.x() - hx, c_pt.y() - hy, hx * 2.0, hy * 2.0), c_pt, pts_w
        xs = [p.x() for p in pts_w]
        ys = [p.y() for p in pts_w]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        bbox = QRectF(min_x, min_y, max(4.0, max_x - min_x), max(4.0, max_y - min_y))
        cu, cv = self._mask_barycenter_uv(mask)
        center_w = self._uv_to_widget_pt(cu, cv, surf)
        return bbox, center_w, pts_w

    def _mask_transform_handles_widget(self, bbox: QRectF, center_w: QPointF) -> Dict[str, object]:
        pad_box = 14.0
        left = max(8.0, bbox.left() - pad_box)
        top = max(8.0, bbox.top() - pad_box)
        right = min(float(self.width()) - 8.0, bbox.right() + pad_box)
        bottom = min(float(self.height()) - 8.0, bbox.bottom() + pad_box)
        tbox = QRectF(left, top, max(12.0, right - left), max(12.0, bottom - top))
        scale_handles = {
            "tl": tbox.topLeft(),
            "tr": tbox.topRight(),
            "br": tbox.bottomRight(),
            "bl": tbox.bottomLeft(),
        }
        is_small = (bbox.width() < 70.0) or (bbox.height() < 70.0)
        stem_len = 28.0 if is_small else 24.0
        p_top = QPointF(tbox.center().x(), tbox.top())
        if p_top.y() - stem_len >= 14.0:
            p_stem = p_top
            p_rot = QPointF(p_top.x(), p_top.y() - stem_len)
        else:
            p_bot = QPointF(tbox.center().x(), tbox.bottom())
            p_stem = p_bot
            p_rot = QPointF(p_bot.x(), min(float(self.height()) - 14.0, p_bot.y() + stem_len))
        return {
            "tbox": tbox,
            "scale": scale_handles,
            "rot": p_rot,
            "stem": p_stem,
            "center": center_w,
            "is_small": is_small,
        }

    def _point_inside_mask_widget(
        self,
        pos: QPointF,
        mask: VectorMask,
        surf: Optional[ProjectionSurface],
        pts_w: List[QPointF],
    ) -> bool:
        if not pts_w:
            return False
        if mask.shape_type == "circle" and len(pts_w) >= 3:
            c_pt = pts_w[0]
            ux, uy = pts_w[1].x() - c_pt.x(), pts_w[1].y() - c_pt.y()
            vx, vy = pts_w[2].x() - c_pt.x(), pts_w[2].y() - c_pt.y()
            rx = max(6.0, math.hypot(ux, uy))
            ry = max(6.0, math.hypot(vx, vy))
            ex, ey = (ux / rx, uy / rx) if math.hypot(ux, uy) > 1e-4 else (1.0, 0.0)
            fx, fy = -ey, ex
            dx, dy = pos.x() - c_pt.x(), pos.y() - c_pt.y()
            lx = (dx * ex + dy * ey) / rx
            ly = (dx * fx + dy * fy) / ry
            return (lx * lx + ly * ly) <= 1.0
        return QPolygonF(pts_w).containsPoint(pos, Qt.FillRule.OddEvenFill)

    def _draw_single_mask_wireframe(
        self,
        painter: QPainter,
        mask: VectorMask,
        surf: Optional[ProjectionSurface],
        is_selected: bool,
    ):
        bbox, center_w, pts_w = self._mask_widget_bounds(mask, surf)
        if not pts_w:
            return

        stroke_col = QColor("#f59e0b") if is_selected else QColor(148, 163, 184, 120)
        if mask.mask_mode == "fx" and is_selected:
            stroke_col = QColor("#38bdf8")
        elif mask.mask_mode == "additive" and is_selected:
            stroke_col = QColor("#a855f7")

        if mask.shape_type == "circle" and len(pts_w) >= 3:
            c_pt = pts_w[0]
            ux, uy = pts_w[1].x() - c_pt.x(), pts_w[1].y() - c_pt.y()
            vx, vy = pts_w[2].x() - c_pt.x(), pts_w[2].y() - c_pt.y()
            rx_px = max(6.0, math.hypot(ux, uy))
            ry_px = max(6.0, math.hypot(vx, vy))
            angle_deg = math.degrees(math.atan2(uy, ux)) if math.hypot(ux, uy) > 1e-4 else 0.0

            painter.save()
            painter.translate(c_pt)
            painter.rotate(angle_deg)
            if is_selected and mask.feather > 0.002:
                inner = self._canvas_inner_rect()
                f_px = mask.feather * 0.5 * (inner.width() + inner.height())
                painter.setPen(
                    QPen(QColor(stroke_col.red(), stroke_col.green(), stroke_col.blue(), 115), 1.2, Qt.PenStyle.DashLine)
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(0.0, 0.0), rx_px + f_px * 0.65, ry_px + f_px * 0.65)
            painter.setPen(QPen(stroke_col, 2.0 if is_selected else 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(0.0, 0.0), rx_px, ry_px)
            painter.restore()

            if is_selected:
                painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0, Qt.PenStyle.DotLine))
                painter.drawLine(c_pt, pts_w[1])
                painter.drawLine(c_pt, pts_w[2])
        else:
            cr = max(0.0, min(1.0, float(getattr(mask, "corner_radius", 0.0) or 0.0)))
            if cr > 0.001 and len(pts_w) >= 3:
                # Polygone de contrôle en pointillés discrets lorsque l'arrondi Bézier est actif
                if is_selected:
                    painter.setPen(QPen(QColor(148, 163, 184, 95), 1.0, Qt.PenStyle.DotLine))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPolygon(QPolygonF(pts_w))
                # Contour arrondi Bézier quadratique exact
                corners_uv = mask.bezier_corner_segments(aspect=self._mask_aspect_ratio())
                if corners_uv:
                    path = QPainterPath()
                    a0 = self._uv_to_widget_pt(corners_uv[0][0][0], corners_uv[0][0][1], surf)
                    path.moveTo(a0)
                    for a_uv, p_uv, b_uv in corners_uv:
                        aw = self._uv_to_widget_pt(a_uv[0], a_uv[1], surf)
                        pw = self._uv_to_widget_pt(p_uv[0], p_uv[1], surf)
                        bw = self._uv_to_widget_pt(b_uv[0], b_uv[1], surf)
                        path.lineTo(aw)
                        path.quadTo(pw, bw)
                    path.closeSubpath()
                    painter.setPen(QPen(stroke_col, 2.2 if is_selected else 1.1))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPath(path)
                else:
                    painter.setPen(QPen(stroke_col, 2.2 if is_selected else 1.1))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPolygon(QPolygonF(pts_w))
            else:
                painter.setPen(QPen(stroke_col, 2.2 if is_selected else 1.1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolygon(QPolygonF(pts_w))

        if not is_selected:
            return

        # Poignées globales de transformation (cadre d'échelle vert, centre bleu ✥, rotation violette ↻)
        if not mask.locked:
            handles = self._mask_transform_handles_widget(bbox, center_w)
            tbox: QRectF = handles["tbox"]
            scale_handles: Dict[str, QPointF] = handles["scale"]
            p_rot: QPointF = handles["rot"]
            p_stem: QPointF = handles["stem"]
            is_small: bool = bool(handles["is_small"])

            # Cadre de transformation discret
            painter.setPen(QPen(QColor(56, 189, 248, 85), 1.0, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(tbox)

            # 4 poignées carrées vertes d'échelle proportionnelle
            sq_half = 3.8 if is_small else 4.6
            for s_pt in scale_handles.values():
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(34, 197, 94, 95 if self._dragging_mask_scale else 50)))
                painter.drawEllipse(s_pt, 8.5 if self._dragging_mask_scale else 6.8, 8.5 if self._dragging_mask_scale else 6.8)
                painter.setPen(QPen(QColor("#ffffff"), 1.3))
                painter.setBrush(QBrush(QColor("#4ade80" if self._dragging_mask_scale else "#22c55e")))
                painter.drawRect(QRectF(s_pt.x() - sq_half, s_pt.y() - sq_half, sq_half * 2.0, sq_half * 2.0))

            # Tige + poignée circulaire violette de rotation globale (vectorielle HiDPI)
            painter.setPen(QPen(QColor(168, 85, 247, 175), 1.4, Qt.PenStyle.DashLine))
            painter.drawLine(p_stem, p_rot)
            self._draw_vector_rotation_handle(painter, p_rot, 7.0, self._dragging_mask_rotation)

            # Poignée centrale ✥ (pour les polygones ; sur Cercle, le point 0 sert déjà de centre)
            if mask.shape_type != "circle":
                is_mv = self._dragging_whole_mask
                c_halo = (11.0 if is_mv else 8.5) if is_small else (13.5 if is_mv else 10.5)
                c_dot = 5.5 if is_small else 7.0
                c_cross = 3.2 if is_small else 4.0
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(56, 189, 248, 120 if is_mv else 65)))
                painter.drawEllipse(center_w, c_halo, c_halo)
                painter.setPen(QPen(QColor("#ffffff"), 1.4))
                painter.setBrush(QBrush(QColor("#0284c7" if is_mv else "#0369a1")))
                painter.drawEllipse(center_w, c_dot, c_dot)
                painter.setPen(QPen(QColor("#ffffff"), 1.3))
                painter.drawLine(QPointF(center_w.x() - c_cross, center_w.y()), QPointF(center_w.x() + c_cross, center_w.y()))
                painter.drawLine(QPointF(center_w.x(), center_w.y() - c_cross), QPointF(center_w.x(), center_w.y() + c_cross))

        # Dessin propre des poignées de sommets individuels (sans aucune pastille texte superposée)
        for v_idx, pt in enumerate(pts_w):
            is_v_sel = (v_idx == self.selected_vertex_index) or (v_idx == self._dragging_mask_vertex)
            is_circle_center = (mask.shape_type == "circle" and v_idx == 0)
            if is_circle_center:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(56, 189, 248, 115 if is_v_sel else 65)))
                painter.drawEllipse(pt, 12.0 if is_v_sel else 9.5, 12.0 if is_v_sel else 9.5)
                painter.setPen(QPen(QColor("#ffffff"), 1.5))
                painter.setBrush(QBrush(QColor("#0284c7" if is_v_sel else "#0369a1")))
                painter.drawEllipse(pt, 6.5, 6.5)
                painter.setPen(QPen(QColor("#ffffff"), 1.3))
                painter.drawLine(QPointF(pt.x() - 3.8, pt.y()), QPointF(pt.x() + 3.8, pt.y()))
                painter.drawLine(QPointF(pt.x(), pt.y() - 3.8), QPointF(pt.x(), pt.y() + 3.8))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(245, 158, 11, 105 if is_v_sel else 55)))
                painter.drawEllipse(pt, 10.0 if is_v_sel else 7.5, 10.0 if is_v_sel else 7.5)
                painter.setPen(QPen(QColor("#ffffff"), 1.4))
                painter.setBrush(QBrush(QColor("#fbbf24" if is_v_sel else "#d97706")))
                painter.drawEllipse(pt, 5.0, 5.0)

    # --------------------------------------------------------------------------
    # TRANSFORMATIONS GLOBALES & TRACÉ LIBRE DES MASQUES VECTORIELS
    # --------------------------------------------------------------------------
    def is_freehand_active(self) -> bool:
        return bool(self._freehand_active)

    def start_freehand_trace(self, mask_mode: str = "subtractive"):
        """Démarre le mode Tracé libre (pose de sommets point par point sur le canevas)."""
        self._freehand_active = True
        self._freehand_mode = mask_mode or "subtractive"
        self._freehand_points = []
        self._freehand_hover_uv = None
        self._freehand_hover_close = False
        self._dragging_mask_vertex = -1
        self._dragging_whole_mask = False
        self._dragging_mask_rotation = False
        self._dragging_mask_scale = False
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocus()
        self.freehand_state_changed.emit(True)
        self.update()

    def cancel_freehand_trace(self):
        """Annule le tracé libre en cours sans créer de masque."""
        if not self._freehand_active:
            return
        self._freehand_active = False
        self._freehand_points = []
        self._freehand_hover_uv = None
        self._freehand_hover_close = False
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.freehand_state_changed.emit(False)
        self.update()

    def undo_last_freehand_point(self):
        """Retire le dernier sommet posé pendant le tracé libre (ou annule si aucun point)."""
        if not self._freehand_active:
            return
        if self._freehand_points:
            self._freehand_points.pop()
            self._freehand_hover_close = False
            self.update()
        else:
            self.cancel_freehand_trace()

    def finish_freehand_trace(self) -> bool:
        """Boucle et crée le masque polygonal issu du tracé libre (minimum 3 sommets)."""
        if not self._freehand_active or len(self._freehand_points) < 3:
            return False
        pts = [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in self._freehand_points]
        mode = self._freehand_mode or "subtractive"
        idx = len(self.model.masks) + 1
        self._freehand_active = False
        self._freehand_points = []
        self._freehand_hover_uv = None
        self._freehand_hover_close = False
        self.model.add_mask(
            shape_type="polygon",
            mask_mode=mode,
            name=f"Masque {idx} (Tracé libre)",
            points=pts,
        )
        self.selected_mask_index = max(0, len(self.model.masks) - 1)
        self.selected_vertex_index = 0
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.freehand_state_changed.emit(False)
        self.mask_points_changed.emit()
        self.update()
        refresh_all_gl_canvases()
        return True

    def translate_mask_delta_px(self, dx_px: float, dy_px: float, record_undo: bool = False):
        """Déplace l'ensemble du masque sélectionné de (dx_px, dy_px) en pixels de référence (sans déformer la forme)."""
        mask = self.current_editor_mask()
        if mask is None or mask.locked or not mask.points or (dx_px == 0 and dy_px == 0):
            return
        ref_w, ref_h = self._reference_dimensions()
        du = float(dx_px) / max(1.0, float(ref_w))
        dv = float(dy_px) / max(1.0, float(ref_h))
        min_u = min(float(p[0]) for p in mask.points)
        max_u = max(float(p[0]) for p in mask.points)
        min_v = min(float(p[1]) for p in mask.points)
        max_v = max(float(p[1]) for p in mask.points)
        du = max(MASK_UV_MIN - min_u, min(MASK_UV_MAX - max_u, du))
        dv = max(MASK_UV_MIN - min_v, min(MASK_UV_MAX - max_v, dv))
        if abs(du) < 1e-6 and abs(dv) < 1e-6:
            return
        if record_undo:
            self.model.push_undo_state(f"Déplacement Masque '{mask.name}'")
        for p in mask.points:
            p[0] = clamp_mask_uv(float(p[0]) + du)
            p[1] = clamp_mask_uv(float(p[1]) + dv)
        self.update()
        self.mask_points_changed.emit()
        self.model.notify_masks_changed()
        refresh_all_gl_canvases()

    def get_mask_scale_percent(self, mask: Optional[VectorMask] = None) -> float:
        m = mask if mask is not None else self.current_editor_mask()
        if m is None or not m.points:
            return 100.0
        sx = self._mask_aspect_ratio()
        if m.shape_type == "circle" and len(m.points) >= 3:
            cx, cy = float(m.points[0][0]), float(m.points[0][1])
            rx = math.hypot((float(m.points[1][0]) - cx) * sx, float(m.points[1][1]) - cy) / sx
            ry = math.hypot((float(m.points[2][0]) - cx) * sx, float(m.points[2][1]) - cy)
            avg_r = 0.5 * (rx + ry)
            return max(5.0, min(400.0, (avg_r / 0.24) * 100.0))
        xs = [float(p[0]) for p in m.points]
        ys = [float(p[1]) for p in m.points]
        span = 0.5 * ((max(xs) - min(xs)) + (max(ys) - min(ys)))
        return max(5.0, min(400.0, (span / 0.50) * 100.0))

    def apply_mask_scale_factor(self, factor: float, record_undo: bool = True):
        """Redimensionne proportionnellement tous les sommets du masque autour de son barycentre."""
        mask = self.current_editor_mask()
        if mask is None or mask.locked or not mask.points:
            return
        factor = max(0.05, min(5.0, float(factor)))
        if abs(factor - 1.0) < 1e-4:
            return
        cu, cv = self._mask_barycenter_uv(mask)
        new_pts = []
        for p in mask.points:
            nu = clamp_mask_uv(cu + (float(p[0]) - cu) * factor)
            nv = clamp_mask_uv(cv + (float(p[1]) - cv) * factor)
            new_pts.append([nu, nv])
        xs = [p[0] for p in new_pts]
        ys = [p[1] for p in new_pts]
        if (max(xs) - min(xs)) < 0.015 and (max(ys) - min(ys)) < 0.015 and factor < 1.0:
            return
        if record_undo:
            self.model.push_undo_state(f"Échelle Masque '{mask.name}'")
        mask.points = new_pts
        self.update()
        self.mask_points_changed.emit()
        self.model.notify_masks_changed()
        refresh_all_gl_canvases()

    def apply_mask_target_scale_percent(self, target_pct: float):
        cur = self.get_mask_scale_percent()
        if cur <= 0.1:
            return
        self.apply_mask_scale_factor(float(target_pct) / cur, record_undo=True)

    def get_mask_angle_deg(self, mask: Optional[VectorMask] = None) -> float:
        m = mask if mask is not None else self.current_editor_mask()
        if m is None or len(m.points) < 2:
            return 0.0
        sx = self._mask_aspect_ratio()
        dx = (float(m.points[1][0]) - float(m.points[0][0])) * sx
        dy = float(m.points[1][1]) - float(m.points[0][1])
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return 0.0
        ang = math.degrees(math.atan2(dy, dx))
        while ang > 180.0:
            ang -= 360.0
        while ang < -180.0:
            ang += 360.0
        return ang

    def apply_mask_rotation_delta_deg(self, delta_deg: float, record_undo: bool = True):
        """Fait pivoter l'ensemble des sommets du masque autour de son barycentre en espace visuel corrigé."""
        mask = self.current_editor_mask()
        if mask is None or mask.locked or not mask.points or abs(delta_deg) < 1e-4:
            return
        cu, cv = self._mask_barycenter_uv(mask)
        sx = self._mask_aspect_ratio()
        rad = math.radians(float(delta_deg))
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        if record_undo:
            self.model.push_undo_state(f"Rotation Masque '{mask.name}'")
        new_pts = []
        for p in mask.points:
            xa = (float(p[0]) - cu) * sx
            ya = float(p[1]) - cv
            nxa = xa * cos_a - ya * sin_a
            nya = xa * sin_a + ya * cos_a
            nu = clamp_mask_uv(cu + nxa / sx)
            nv = clamp_mask_uv(cv + nya)
            new_pts.append([nu, nv])
        mask.points = new_pts
        self.update()
        self.mask_points_changed.emit()
        self.model.notify_masks_changed()
        refresh_all_gl_canvases()

    def apply_mask_target_angle_deg(self, target_deg: float):
        cur = self.get_mask_angle_deg()
        delta = float(target_deg) - cur
        while delta > 180.0:
            delta -= 360.0
        while delta < -180.0:
            delta += 360.0
        self.apply_mask_rotation_delta_deg(delta, record_undo=True)

    def center_mask(self):
        """Recentre le masque sélectionné au milieu du canevas (0.5, 0.5) sans altérer sa forme ni son échelle."""
        mask = self.current_editor_mask()
        if mask is None or mask.locked or not mask.points:
            return
        cu, cv = self._mask_barycenter_uv(mask)
        du = 0.5 - cu
        dv = 0.5 - cv
        if abs(du) < 1e-4 and abs(dv) < 1e-4:
            return
        self.model.push_undo_state(f"Centrage Masque '{mask.name}'")
        for p in mask.points:
            p[0] = clamp_mask_uv(float(p[0]) + du)
            p[1] = clamp_mask_uv(float(p[1]) + dv)
        self.update()
        self.mask_points_changed.emit()
        self.model.notify_masks_changed()
        refresh_all_gl_canvases()

    # --------------------------------------------------------------------------
    # TRANSFORMATIONS GÉOMÉTRIQUES RAPIDES (ÉCHELLE, ROTATION, CÔTÉS, TRAPÈZE)
    # --------------------------------------------------------------------------
    @staticmethod
    def _surface_barycenter_ref(surf: ProjectionSurface) -> Tuple[float, float]:
        cx = (float(surf.tl_x) + float(surf.tr_x) + float(surf.bl_x) + float(surf.br_x)) * 0.25
        cy = (float(surf.tl_y) + float(surf.tr_y) + float(surf.bl_y) + float(surf.br_y)) * 0.25
        return cx, cy

    @staticmethod
    def _edge_midpoints_widget(p_tl: QPointF, p_tr: QPointF, p_bl: QPointF, p_br: QPointF) -> Dict[str, QPointF]:
        return {
            "top": QPointF((p_tl.x() + p_tr.x()) * 0.5, (p_tl.y() + p_tr.y()) * 0.5),
            "bottom": QPointF((p_bl.x() + p_br.x()) * 0.5, (p_bl.y() + p_br.y()) * 0.5),
            "left": QPointF((p_tl.x() + p_bl.x()) * 0.5, (p_tl.y() + p_bl.y()) * 0.5),
            "right": QPointF((p_tr.x() + p_br.x()) * 0.5, (p_tr.y() + p_br.y()) * 0.5),
        }

    @staticmethod
    def _surface_widget_metrics(
        p_tl: QPointF, p_tr: QPointF, p_bl: QPointF, p_br: QPointF
    ) -> Tuple[float, float, float, bool]:
        """Calcule les dimensions affichées (largeur, hauteur, min_dim, is_small) de la surface sur le canevas."""
        xs = (p_tl.x(), p_tr.x(), p_bl.x(), p_br.x())
        ys = (p_tl.y(), p_tr.y(), p_bl.y(), p_br.y())
        disp_w = max(xs) - min(xs)
        disp_h = max(ys) - min(ys)
        avg_w = 0.5 * (
            math.hypot(p_tr.x() - p_tl.x(), p_tr.y() - p_tl.y())
            + math.hypot(p_br.x() - p_bl.x(), p_br.y() - p_bl.y())
        )
        avg_h = 0.5 * (
            math.hypot(p_bl.x() - p_tl.x(), p_bl.y() - p_tl.y())
            + math.hypot(p_br.x() - p_tr.x(), p_br.y() - p_tr.y())
        )
        min_dim = min(disp_w, disp_h, avg_w, avg_h)
        is_small = (disp_w < 70.0) or (disp_h < 70.0) or (min_dim < 70.0)
        return disp_w, disp_h, min_dim, is_small

    @staticmethod
    def _corner_capture_radius(min_dim: float, is_small: bool) -> float:
        """Rayon de capture des coins adapté à l'échelle : réduit sur petites surfaces pour libérer la zone centrale."""
        if not is_small:
            return 20.0
        return max(7.0, min(11.5, min_dim * 0.24))

    def _rotation_handle_widget_pt(self, p_tl: QPointF, p_tr: QPointF, p_bl: QPointF, p_br: QPointF) -> QPointF:
        mid_top = QPointF((p_tl.x() + p_tr.x()) * 0.5, (p_tl.y() + p_tr.y()) * 0.5)
        bary = QPointF(
            (p_tl.x() + p_tr.x() + p_bl.x() + p_br.x()) * 0.25,
            (p_tl.y() + p_tr.y() + p_bl.y() + p_br.y()) * 0.25,
        )
        _disp_w, _disp_h, _min_dim, is_small = self._surface_widget_metrics(p_tl, p_tr, p_bl, p_br)
        ex = p_tr.x() - p_tl.x()
        ey = p_tr.y() - p_tl.y()
        elen = math.hypot(ex, ey)
        if elen < 1e-3:
            nx, ny = 0.0, -1.0
        else:
            nx, ny = ey / elen, -ex / elen
            # S'assurer que la normale pointe vers l'extérieur par rapport au barycentre
            if (mid_top.x() - bary.x()) * nx + (mid_top.y() - bary.y()) * ny < 0.0:
                nx, ny = -nx, -ny
        # Déporter davantage la tige sur les petites surfaces pour éviter tout chevauchement avec les coins supérieurs
        stem = 42.0 if is_small else 32.0
        rx = mid_top.x() + nx * stem
        ry = mid_top.y() + ny * stem
        # Si le bord supérieur touche le bord de la fenêtre :
        # - Sur surface normale : placer la poignée juste à l'intérieur
        # - Sur petite surface : basculer sous le bord opposé pour ne pas recouvrir les coins
        if rx < 16.0 or rx > self.width() - 16.0 or ry < 18.0 or ry > self.height() - 16.0:
            if is_small:
                mid_bot = QPointF((p_bl.x() + p_br.x()) * 0.5, (p_bl.y() + p_br.y()) * 0.5)
                rx = mid_bot.x() - nx * stem
                ry = mid_bot.y() - ny * stem
            else:
                rx = mid_top.x() - nx * 28.0
                ry = mid_top.y() - ny * 28.0
        rx = max(14.0, min(self.width() - 14.0, rx))
        ry = max(16.0, min(self.height() - 14.0, ry))
        return QPointF(rx, ry)

    @staticmethod
    def get_surface_scale_percent(surf: ProjectionSurface) -> float:
        rw = max(1.0, float(surf.ref_width))
        rh = max(1.0, float(surf.ref_height))
        avg_w = 0.5 * (
            math.hypot(surf.tr_x - surf.tl_x, surf.tr_y - surf.tl_y)
            + math.hypot(surf.br_x - surf.bl_x, surf.br_y - surf.bl_y)
        )
        avg_h = 0.5 * (
            math.hypot(surf.bl_x - surf.tl_x, surf.bl_y - surf.tl_y)
            + math.hypot(surf.br_x - surf.tr_x, surf.br_y - surf.tr_y)
        )
        return round(0.5 * (avg_w / rw + avg_h / rh) * 100.0, 1)

    @staticmethod
    def get_surface_angle_deg(surf: ProjectionSurface) -> float:
        ang = math.degrees(math.atan2(float(surf.tr_y - surf.tl_y), float(surf.tr_x - surf.tl_x)))
        return round(ang, 1)

    def set_trapezoid_mode(self, enabled: bool):
        self.trapezoid_mode = bool(enabled)
        self.update()

    def apply_scale_factor(self, factor: float, record_undo: bool = True):
        """Redimensionne proportionnellement les 4 coins de la Surface courante autour de son barycentre."""
        surf = self.current_editor_surface()
        if surf is None or factor <= 0.0:
            return
        cur_pct = max(1.0, self.get_surface_scale_percent(surf))
        new_pct = cur_pct * float(factor)
        if new_pct < 4.0:
            factor = 4.0 / cur_pct
        elif new_pct > 400.0:
            factor = 400.0 / cur_pct
        if record_undo:
            self.model.push_undo_state(f"Échelle Surface '{surf.name}'")
        cx, cy = self._surface_barycenter_ref(surf)
        surf.tl_x = int(round(cx + (surf.tl_x - cx) * factor))
        surf.tl_y = int(round(cy + (surf.tl_y - cy) * factor))
        surf.tr_x = int(round(cx + (surf.tr_x - cx) * factor))
        surf.tr_y = int(round(cy + (surf.tr_y - cy) * factor))
        surf.bl_x = int(round(cx + (surf.bl_x - cx) * factor))
        surf.bl_y = int(round(cy + (surf.bl_y - cy) * factor))
        surf.br_x = int(round(cx + (surf.br_x - cx) * factor))
        surf.br_y = int(round(cy + (surf.br_y - cy) * factor))
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def apply_target_scale_percent(self, target_pct: float):
        surf = self.current_editor_surface()
        if surf is None:
            return
        cur_pct = max(1.0, self.get_surface_scale_percent(surf))
        clamped = max(4.0, min(400.0, float(target_pct)))
        if abs(clamped - cur_pct) < 0.05:
            return
        self.apply_scale_factor(clamped / cur_pct, record_undo=True)

    def apply_rotation_delta_deg(self, delta_deg: float, record_undo: bool = True):
        """Fait pivoter les 4 coins de la Surface courante ensemble autour de son barycentre."""
        surf = self.current_editor_surface()
        if surf is None or abs(delta_deg) < 1e-4:
            return
        if record_undo:
            self.model.push_undo_state(f"Rotation Surface '{surf.name}'")
        cx, cy = self._surface_barycenter_ref(surf)
        rad = math.radians(float(delta_deg))
        cos_a, sin_a = math.cos(rad), math.sin(rad)

        def _rot(px: int, py: int) -> Tuple[int, int]:
            dx = float(px) - cx
            dy = float(py) - cy
            return int(round(cx + dx * cos_a - dy * sin_a)), int(round(cy + dx * sin_a + dy * cos_a))

        surf.tl_x, surf.tl_y = _rot(surf.tl_x, surf.tl_y)
        surf.tr_x, surf.tr_y = _rot(surf.tr_x, surf.tr_y)
        surf.bl_x, surf.bl_y = _rot(surf.bl_x, surf.bl_y)
        surf.br_x, surf.br_y = _rot(surf.br_x, surf.br_y)
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def apply_target_angle_deg(self, target_deg: float):
        surf = self.current_editor_surface()
        if surf is None:
            return
        cur_deg = self.get_surface_angle_deg(surf)
        delta = float(target_deg) - cur_deg
        if abs(delta) < 0.05:
            return
        self.apply_rotation_delta_deg(delta, record_undo=True)

    def translate_surface_delta(self, dx: int, dy: int, record_undo: bool = False):
        """Translate simultanément les 4 coins de la Surface courante d'un décalage exact (dx, dy) en pixels,
        en conservant strictement sa taille, sa rotation et sa perspective."""
        surf = self.current_editor_surface()
        if surf is None or (dx == 0 and dy == 0):
            return
        if record_undo:
            self.model.push_undo_state(f"Déplacement Surface '{surf.name}'")
        surf.tl_x += int(dx)
        surf.tl_y += int(dy)
        surf.tr_x += int(dx)
        surf.tr_y += int(dy)
        surf.bl_x += int(dx)
        surf.bl_y += int(dy)
        surf.br_x += int(dx)
        surf.br_y += int(dy)
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def set_space_pan_active(self, active: bool):
        """Active ou désactive le mode 'Main' (Espace + glisser) pour déplacer la surface ou le masque depuis n'importe où sur le canevas."""
        active = bool(active)
        if active == self._space_pan_active:
            return
        self._space_pan_active = active
        if self.editor_mode or self.mask_editor_mode:
            if self._dragging_whole_surface or self._dragging_whole_mask:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            elif self._space_pan_active and not self._freehand_active:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
                if self.editor_mode and not self.mask_editor_mode:
                    self._hovered_handle = "center"
                    self._emit_active_handle_if_changed()
            else:
                self.setCursor(Qt.CursorShape.CrossCursor)
                if self.editor_mode and not self.mask_editor_mode and self._hovered_handle == "center":
                    self._hovered_handle = ""
                    self._emit_active_handle_if_changed()
            self.update()

    def center_surface(self):
        """Recentre la Surface courante au milieu du canevas sans modifier sa taille, sa rotation ni sa perspective."""
        surf = self.current_editor_surface()
        if surf is None:
            return
        cx, cy = self._surface_barycenter_ref(surf)
        dx = int(round(surf.ref_width * 0.5 - cx))
        dy = int(round(surf.ref_height * 0.5 - cy))
        if dx == 0 and dy == 0:
            return
        self.model.push_undo_state(f"Centrage Surface '{surf.name}'")
        surf.tl_x += dx
        surf.tl_y += dy
        surf.tr_x += dx
        surf.tr_y += dy
        surf.bl_x += dx
        surf.bl_y += dy
        surf.br_x += dx
        surf.br_y += dy
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def _resolve_surface_original_aspect_ratio(self, surf: ProjectionSurface) -> Tuple[float, str]:
        """Détermine le ratio d'origine (largeur / hauteur) cible pour une surface :
        1) Ratio natif du média actif ou maintenu sur un Layer routé vers cette surface (Vidéo/Image),
        2) À défaut, ratio natif de l'image configurée sur la Cue courante (ou une Cue) routée vers cette surface,
        3) À défaut, ratio natif du canevas de sortie (surf.ref_width / surf.ref_height, ex. 16:9)."""
        routed_layers = [lyr for lyr in self.model.layers if lyr.surface_name == surf.name]

        def _ratio_from_slot(slot) -> Optional[Tuple[float, str]]:
            if slot is None or getattr(slot, "cue", None) is None:
                return None
            ctype = getattr(slot.cue, "cue_type", "")
            if ctype == "Vidéo":
                img = getattr(slot, "current_video_image", None)
                if img is not None and not img.isNull() and img.width() > 0 and img.height() > 0:
                    return float(img.width()) / float(img.height()), f"vidéo {img.width()}×{img.height()}"
            elif ctype == "Image":
                img = getattr(slot, "static_image", None)
                if img is not None and not img.isNull() and img.width() > 0 and img.height() > 0:
                    return float(img.width()) / float(img.height()), f"image {img.width()}×{img.height()}"
                pm = getattr(slot, "static_pixmap", None)
                if pm is not None and not pm.isNull() and pm.width() > 0 and pm.height() > 0:
                    return float(pm.width()) / float(pm.height()), f"image {pm.width()}×{pm.height()}"
            return None

        def _ratio_from_image_file(fpath: str) -> Optional[Tuple[float, str]]:
            if not fpath or not os.path.isfile(fpath):
                return None
            try:
                reader = QImageReader(fpath)
                reader.setDecideFormatFromContent(True)
                reader.setAutoTransform(True)
                sz = reader.size()
                if sz.isValid() and sz.width() > 0 and sz.height() > 0:
                    w, h = int(sz.width()), int(sz.height())
                    try:
                        tr = reader.transformation()
                        if tr & QImageIOHandler.Transformation.TransformationRotate90:
                            w, h = h, w
                    except Exception:
                        pass
                    return float(w) / float(h), f"image {w}×{h}"
            except Exception:
                pass
            return None

        # 1. Slots visuels actifs / en cours / maintenus sur les Layers routés vers cette surface
        if self.engine is not None and routed_layers:
            for lyr in routed_layers:
                try:
                    slots = self.engine.get_visual_slots_for_layer(lyr.name)
                except Exception:
                    slots = []
                for sl in reversed(slots):
                    res = _ratio_from_slot(sl)
                    if res is not None:
                        return res

        # 2. Média image configuré dans la Cue courante (ou une autre Cue) sur l'un des Layers routés
        if routed_layers:
            cur_cue = self.model.current_cue()
            ordered_cues = ([cur_cue] if cur_cue is not None else []) + [
                c for c in self.model.cues if c is not cur_cue
            ]
            for cue in ordered_cues:
                for lyr in routed_layers:
                    cell = cue.get_cell_for_layer(lyr.name)
                    if cell and cell.get("file_path"):
                        fpath = str(cell.get("file_path") or "")
                        mtype = str(cell.get("media_type") or cue.detect_media_type(fpath))
                        if mtype == "Image":
                            res = _ratio_from_image_file(fpath)
                            if res is not None:
                                return res

        # 3. Repli : ratio natif du canevas de sortie de la surface (ex. 1920x1080 -> 16:9)
        rw = max(1, int(surf.ref_width))
        rh = max(1, int(surf.ref_height))
        return float(rw) / float(rh), f"canevas {rw}×{rh}"

    def restore_original_aspect_ratio(self):
        """Restaure la Surface courante en rectangle droit parfait au ratio d'origine
        tout en conservant son barycentre (position X/Y) et sa largeur moyenne (échelle actuelle)."""
        surf = self.current_editor_surface()
        if surf is None:
            return

        cx, cy = self._surface_barycenter_ref(surf)
        w_top = math.hypot(surf.tr_x - surf.tl_x, surf.tr_y - surf.tl_y)
        w_bot = math.hypot(surf.br_x - surf.bl_x, surf.br_y - surf.bl_y)
        avg_w = 0.5 * (w_top + w_bot)

        target_ratio, ratio_src = self._resolve_surface_original_aspect_ratio(surf)
        target_ratio = max(0.05, min(20.0, float(target_ratio)))

        target_w = max(20.0, avg_w)
        target_h = max(20.0, target_w / target_ratio)

        half_w = target_w * 0.5
        half_h = target_h * 0.5
        left = int(round(cx - half_w))
        right = int(round(cx + half_w))
        top = int(round(cy - half_h))
        bottom = int(round(cy + half_h))

        if (
            surf.tl_x == left and surf.tl_y == top
            and surf.tr_x == right and surf.tr_y == top
            and surf.bl_x == left and surf.bl_y == bottom
            and surf.br_x == right and surf.br_y == bottom
        ):
            return

        self.model.push_undo_state(f"Ratio d'origine Surface '{surf.name}'")
        surf.tl_x, surf.tl_y = left, top
        surf.tr_x, surf.tr_y = right, top
        surf.bl_x, surf.bl_y = left, bottom
        surf.br_x, surf.br_y = right, bottom
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()
        refresh_all_gl_canvases()
        self.model.log(
            f"Ratio d'origine restauré sur '{surf.name}' ({right - left}×{bottom - top} px, source : {ratio_src})"
        )

    # --------------------------------------------------------------------------
    # INTERACTIONS CLAVIER & SOURIS (MAPPING 4 COINS & SOMMETS DE MASQUES VECTORIELS)
    # --------------------------------------------------------------------------
    def keyPressEvent(self, event):
        key = event.key()
        if self.mask_editor_mode:
            if self._freehand_active:
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    self.finish_freehand_trace()
                    event.accept()
                    return
                if key == Qt.Key.Key_Escape:
                    self.cancel_freehand_trace()
                    event.accept()
                    return
                if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
                    self.undo_last_freehand_point()
                    event.accept()
                    return
            else:
                if key == Qt.Key.Key_Space:
                    if not event.isAutoRepeat():
                        self.set_space_pan_active(True)
                    event.accept()
                    return
                if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
                    step = 10 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1
                    dx = -step if key == Qt.Key.Key_Left else (step if key == Qt.Key.Key_Right else 0)
                    dy = -step if key == Qt.Key.Key_Up else (step if key == Qt.Key.Key_Down else 0)
                    self.translate_mask_delta_px(dx, dy, record_undo=False)
                    event.accept()
                    return

        if self.editor_mode and not self.mask_editor_mode:
            if key == Qt.Key.Key_Space:
                if not event.isAutoRepeat():
                    self.set_space_pan_active(True)
                event.accept()
                return
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
                step = 10 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1
                dx = -step if key == Qt.Key.Key_Left else (step if key == Qt.Key.Key_Right else 0)
                dy = -step if key == Qt.Key.Key_Up else (step if key == Qt.Key.Key_Down else 0)
                self.translate_surface_delta(dx, dy, record_undo=False)
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if self.editor_mode or self.mask_editor_mode:
            if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
                self.set_space_pan_active(False)
                event.accept()
                return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        if self._space_pan_active and not (self._dragging_whole_surface or self._dragging_whole_mask):
            self.set_space_pan_active(False)
        super().focusOutEvent(event)

    def _capture_init_corners(self, surf: ProjectionSurface, pos: QPointF):
        self._surface_drag_start_pos = QPointF(pos)
        self._surface_drag_init_corners = (
            int(surf.tl_x), int(surf.tl_y),
            int(surf.tr_x), int(surf.tr_y),
            int(surf.bl_x), int(surf.bl_y),
            int(surf.br_x), int(surf.br_y),
        )
        cx, cy = self._surface_barycenter_ref(surf)
        self._drag_center_ref = (cx, cy)
        self._drag_center_widget = self._ref_to_widget_pt(cx, cy, surf)

    def wheelEvent(self, event):
        if self.mask_editor_mode and not self._freehand_active:
            delta_y = event.angleDelta().y()
            if delta_y != 0:
                mods = event.modifiers()
                step = 1.015 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.05
                factor = step if delta_y > 0 else (1.0 / step)
                self.apply_mask_scale_factor(factor, record_undo=False)
                event.accept()
                return
        if self.editor_mode and not self.mask_editor_mode:
            delta_y = event.angleDelta().y()
            if delta_y != 0:
                mods = event.modifiers()
                step = 1.015 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.05
                factor = step if delta_y > 0 else (1.0 / step)
                self.apply_scale_factor(factor, record_undo=False)
                event.accept()
                return
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        if self.mask_editor_mode:
            self._handle_mask_mouse_press(event)
            return

        if not self.editor_mode or event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            super().mousePressEvent(event)
            return

        self.setFocus()
        surf = self.current_editor_surface()
        if surf is None:
            return

        pos = event.position()
        mods = event.modifiers()

        # 0. Mode "Main" (Espace + glisser OU clic molette + glisser) :
        #    déplace toute la surface depuis n'importe où sur le canevas en court-circuitant toutes les poignées
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pan_active
        ):
            self.model.push_undo_state(f"Déplacement Surface '{surf.name}'")
            self._dragging_whole_surface = True
            self._pan_mouse_button = event.button()
            self._dragging_corner = None
            self._dragging_edge = None
            self._dragging_rotation = False
            self._dragging_scale = False
            self._hovered_handle = "center"
            self._capture_init_corners(surf, pos)
            self._emit_active_handle_if_changed()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
            event.accept()
            return

        pts = {
            "tl": self._ref_to_widget_pt(surf.tl_x, surf.tl_y, surf),
            "tr": self._ref_to_widget_pt(surf.tr_x, surf.tr_y, surf),
            "bl": self._ref_to_widget_pt(surf.bl_x, surf.bl_y, surf),
            "br": self._ref_to_widget_pt(surf.br_x, surf.br_y, surf),
        }
        _disp_w, _disp_h, min_dim, is_small = self._surface_widget_metrics(pts["tl"], pts["tr"], pts["bl"], pts["br"])
        corner_radius = self._corner_capture_radius(min_dim, is_small)
        p_center = self._uv_to_widget_pt(0.5, 0.5, surf)
        center_dist = math.hypot(pos.x() - p_center.x(), pos.y() - p_center.y())

        # 1. Poignée de rotation globale (cercle violet au-dessus du bord supérieur)
        p_rot = self._rotation_handle_widget_pt(pts["tl"], pts["tr"], pts["bl"], pts["br"])
        if math.hypot(pos.x() - p_rot.x(), pos.y() - p_rot.y()) < 18.0:
            self.model.push_undo_state(f"Rotation Surface '{surf.name}'")
            self._capture_init_corners(surf, pos)
            self._dragging_rotation = True
            self._hovered_handle = ""
            self._emit_active_handle_if_changed()
            self._drag_start_angle = math.atan2(
                pos.y() - self._drag_center_widget.y(),
                pos.x() - self._drag_center_widget.x(),
            )
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
            return

        # 2. Détection des 4 poignées de coins individuels (TL, TR, BL, BR)
        #    (rayon réduit sur petites surfaces ; Alt + coin = mise à l'échelle proportionnelle)
        best_key = None
        best_dist = corner_radius
        for k, pt in pts.items():
            d = math.hypot(pos.x() - pt.x(), pos.y() - pt.y())
            if d < best_dist:
                best_dist = d
                best_key = k

        # Sur petite surface (< 70 px), si le clic est plus proche du centre que du coin le plus proche,
        # donner priorité au déplacement global de la surface.
        if is_small and best_key is not None and center_dist < best_dist and not (mods & Qt.KeyboardModifier.AltModifier):
            best_key = None

        if best_key is not None:
            if mods & Qt.KeyboardModifier.AltModifier:
                self.model.push_undo_state(f"Échelle Surface '{surf.name}'")
                self._capture_init_corners(surf, pos)
                self._dragging_scale = True
                self._hovered_handle = ""
                self._emit_active_handle_if_changed()
                self._drag_start_radius = max(
                    8.0,
                    math.hypot(pos.x() - self._drag_center_widget.x(), pos.y() - self._drag_center_widget.y()),
                )
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                self.update()
                return
            self.model.push_undo_state(f"Coin {best_key.upper()} '{surf.name}'")
            self._dragging_corner = best_key
            self._dragging_whole_surface = False
            self._hovered_handle = best_key
            self._emit_active_handle_if_changed()
            self._update_corner_from_mouse(pos)
            return

        # 3. Poignées de milieu des 4 côtés (désactivées sur petites surfaces < 70 px pour faciliter le déplacement)
        if not is_small:
            edges = self._edge_midpoints_widget(pts["tl"], pts["tr"], pts["bl"], pts["br"])
            best_edge = None
            best_edist = 18.0
            for ek, ept in edges.items():
                d = math.hypot(pos.x() - ept.x(), pos.y() - ept.y())
                if d < best_edist:
                    best_edist = d
                    best_edge = ek

            if best_edge is not None:
                use_trap = bool(
                    self.trapezoid_mode
                    or (mods & Qt.KeyboardModifier.AltModifier)
                    or (mods & Qt.KeyboardModifier.ShiftModifier)
                )
                self.model.push_undo_state(f"{'Trapèze' if use_trap else 'Étirement'} '{surf.name}'")
                self._capture_init_corners(surf, pos)
                self._dragging_edge = best_edge
                self._dragging_trapezoid = use_trap
                self._hovered_handle = ""
                self._emit_active_handle_if_changed()
                self.setCursor(Qt.CursorShape.SizeVerCursor if best_edge in ("top", "bottom") else Qt.CursorShape.SizeHorCursor)
                self.update()
                return

        # 4. Poignée centrale ✥ OU intérieur du quadrilatère : déplacer les 4 coins d'un seul bloc
        quad_poly = QPolygonF([pts["tl"], pts["tr"], pts["br"], pts["bl"]])
        center_hit_r = 16.0 if is_small else 26.0
        if center_dist < center_hit_r or quad_poly.containsPoint(pos, Qt.FillRule.OddEvenFill):
            self.model.push_undo_state(f"Déplacement Surface '{surf.name}'")
            self._dragging_whole_surface = True
            self._pan_mouse_button = event.button()
            self._dragging_corner = None
            self._hovered_handle = "center"
            self._capture_init_corners(surf, pos)
            self._emit_active_handle_if_changed()
            self.setCursor(Qt.CursorShape.SizeAllCursor)
            self.update()

    def mouseMoveEvent(self, event):
        if self.mask_editor_mode:
            self._handle_mask_mouse_move(event)
            return

        if self.editor_mode:
            pos = event.position()
            if self._dragging_rotation:
                self._update_rotation_from_mouse(pos, event.modifiers())
                return
            if self._dragging_scale:
                self._update_scale_from_mouse(pos)
                return
            if self._dragging_edge is not None:
                self._update_edge_from_mouse(pos, event.modifiers())
                return
            if self._dragging_corner is not None:
                self._update_corner_from_mouse(pos)
                return
            if self._dragging_whole_surface:
                self._update_whole_surface_from_mouse(pos)
                return

            if self._space_pan_active:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
                if self._hovered_handle != "center":
                    self._hovered_handle = "center"
                    self._emit_active_handle_if_changed()
                    self.update()
                return

            # Mise à jour dynamique du curseur et de la surbrillance de poignée au survol
            surf = self.current_editor_surface()
            new_hovered = ""
            if surf is not None:
                p_tl = self._ref_to_widget_pt(surf.tl_x, surf.tl_y, surf)
                p_tr = self._ref_to_widget_pt(surf.tr_x, surf.tr_y, surf)
                p_br = self._ref_to_widget_pt(surf.br_x, surf.br_y, surf)
                p_bl = self._ref_to_widget_pt(surf.bl_x, surf.bl_y, surf)
                pts = {"tl": p_tl, "tr": p_tr, "bl": p_bl, "br": p_br}
                _disp_w, _disp_h, min_dim, is_small = self._surface_widget_metrics(p_tl, p_tr, p_bl, p_br)
                corner_radius = self._corner_capture_radius(min_dim, is_small)
                p_center = self._uv_to_widget_pt(0.5, 0.5, surf)
                center_dist = math.hypot(pos.x() - p_center.x(), pos.y() - p_center.y())
                p_rot = self._rotation_handle_widget_pt(p_tl, p_tr, p_bl, p_br)
                edges = self._edge_midpoints_widget(p_tl, p_tr, p_bl, p_br)

                best_key = None
                best_dist = corner_radius
                for k, pt in pts.items():
                    d = math.hypot(pos.x() - pt.x(), pos.y() - pt.y())
                    if d < best_dist:
                        best_dist = d
                        best_key = k
                if is_small and best_key is not None and center_dist < best_dist:
                    best_key = None

                if math.hypot(pos.x() - p_rot.x(), pos.y() - p_rot.y()) < 18.0:
                    self.setCursor(Qt.CursorShape.OpenHandCursor)
                elif best_key is not None:
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                    new_hovered = best_key
                elif (not is_small) and any(math.hypot(pos.x() - ept.x(), pos.y() - ept.y()) < 18.0 for ept in edges.values()):
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                elif center_dist < (16.0 if is_small else 26.0) or QPolygonF([p_tl, p_tr, p_br, p_bl]).containsPoint(pos, Qt.FillRule.OddEvenFill):
                    self.setCursor(Qt.CursorShape.SizeAllCursor)
                    new_hovered = "center"
                else:
                    self.setCursor(Qt.CursorShape.CrossCursor)

            if new_hovered != self._hovered_handle:
                self._hovered_handle = new_hovered
                self._emit_active_handle_if_changed()
                self.update()
            return

        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self.editor_mode and not self.mask_editor_mode:
            if self._dragging_corner is None and not self._dragging_whole_surface and self._hovered_handle:
                self._hovered_handle = ""
                self._emit_active_handle_if_changed()
                self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.mask_editor_mode:
            self._dragging_mask_vertex = -1
            self._dragging_whole_mask = False
            self._dragging_mask_rotation = False
            self._dragging_mask_scale = False
            self._pan_mouse_button = None
            self._drag_last_uv = None
            self._mask_drag_init_points = None
            self._mask_drag_center_uv = None
            self._mask_drag_center_widget = None
            self._mask_drag_start_uv = None
            self._live_transform_badge = ""
            self._active_snap_guides.clear()
            if not self._freehand_active:
                self.setCursor(Qt.CursorShape.OpenHandCursor if self._space_pan_active else Qt.CursorShape.CrossCursor)
            self.update()
            super().mouseReleaseEvent(event)
            return

        if self.editor_mode and event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._dragging_corner = None
            self._dragging_edge = None
            self._dragging_trapezoid = False
            self._dragging_rotation = False
            self._dragging_scale = False
            self._dragging_whole_surface = False
            self._pan_mouse_button = None
            self._surface_drag_start_pos = None
            self._surface_drag_init_corners = None
            self._drag_center_widget = None
            self._drag_center_ref = None
            self._live_transform_badge = ""
            self._active_snap_guides.clear()
            if not self.rect().contains(event.position().toPoint()):
                self._hovered_handle = ""
            self._emit_active_handle_if_changed()
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._space_pan_active else Qt.CursorShape.CrossCursor)
            self.update()
        super().mouseReleaseEvent(event)

    def _insert_mask_vertex_on_segment(self, mask: VectorMask, edge_idx: int, u: float, v: float):
        """Insère un nouveau sommet sur le segment edge_idx avec enregistrement dans l'historique Ctrl+Z."""
        self.model.push_undo_state(f"Ajout sommet '{mask.name}'")
        mask.points.insert(edge_idx + 1, [round(float(u), 4), round(float(v), 4)])
        if mask.shape_type in ("triangle", "rectangle"):
            mask.shape_type = "polygon"
        self.selected_vertex_index = edge_idx + 1
        self.update()
        self.mask_points_changed.emit()
        self.model.notify_masks_changed()
        refresh_all_gl_canvases()

    def _delete_mask_vertex(self, mask: VectorMask, v_idx: int):
        """Supprime le sommet v_idx (si le minimum de 3 sommets reste respecté) avec enregistrement Ctrl+Z."""
        if mask.shape_type == "circle" or len(mask.points) <= 3:
            return
        if not (0 <= v_idx < len(mask.points)):
            return
        self.model.push_undo_state(f"Suppression sommet '{mask.name}'")
        if mask.remove_point(v_idx):
            self.selected_vertex_index = max(0, min(len(mask.points) - 1, v_idx - 1))
            self.update()
            self.mask_points_changed.emit()
            self.model.notify_masks_changed()
            refresh_all_gl_canvases()

    def mouseDoubleClickEvent(self, event):
        if self.mask_editor_mode and event.button() == Qt.MouseButton.LeftButton:
            if self._freehand_active:
                if len(self._freehand_points) >= 3:
                    self.finish_freehand_trace()
                event.accept()
                return
            mask = self.current_editor_mask()
            surf = self.current_editor_surface()
            if mask is not None and not mask.locked and mask.shape_type != "circle" and len(mask.points) >= 3:
                pos = event.position()
                pts_w = [self._uv_to_widget_pt(p[0], p[1], surf) for p in mask.points]
                best_edge = -1
                best_dist = 24.0
                n = len(pts_w)
                for i in range(n):
                    d = self._point_to_segment_dist(pos, pts_w[i], pts_w[(i + 1) % n])
                    if d < best_dist:
                        best_dist = d
                        best_edge = i
                if best_edge >= 0:
                    u, v = self._widget_to_uv_pt(pos.x(), pos.y(), surf)
                    self._insert_mask_vertex_on_segment(mask, best_edge, u, v)
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    @staticmethod
    def _point_to_segment_dist(p: QPointF, a: QPointF, b: QPointF) -> float:
        abx = b.x() - a.x()
        aby = b.y() - a.y()
        apx = p.x() - a.x()
        apy = p.y() - a.y()
        ab2 = abx * abx + aby * aby
        if ab2 < 1e-6:
            return math.hypot(apx, apy)
        t = max(0.0, min(1.0, (apx * abx + apy * aby) / ab2))
        proj_x = a.x() + t * abx
        proj_y = a.y() + t * aby
        return math.hypot(p.x() - proj_x, p.y() - proj_y)

    def _capture_mask_drag_init(self, mask: VectorMask, surf: Optional[ProjectionSurface], pos: QPointF):
        self._mask_drag_init_points = [[float(p[0]), float(p[1])] for p in mask.points]
        cu, cv = self._mask_barycenter_uv(mask)
        self._mask_drag_center_uv = (cu, cv)
        self._mask_drag_center_widget = self._uv_to_widget_pt(cu, cv, surf)
        self._mask_drag_start_uv = self._widget_to_uv_pt(pos.x(), pos.y(), surf)

    def _handle_mask_mouse_press(self, event):
        self.setFocus()
        surf = self.current_editor_surface()
        pos = event.position()
        btn = event.button()
        mods = event.modifiers()

        # 0. Mode Tracé libre (pose point par point)
        if self._freehand_active:
            if btn == Qt.MouseButton.RightButton:
                self.undo_last_freehand_point()
                event.accept()
                return
            if btn == Qt.MouseButton.LeftButton:
                if len(self._freehand_points) >= 3:
                    p0_w = self._uv_to_widget_pt(self._freehand_points[0][0], self._freehand_points[0][1], surf)
                    if math.hypot(pos.x() - p0_w.x(), pos.y() - p0_w.y()) <= 16.0:
                        self.finish_freehand_trace()
                        event.accept()
                        return
                u, v = self._widget_to_uv_pt(pos.x(), pos.y(), surf)
                if self._freehand_points:
                    prev_w = self._uv_to_widget_pt(self._freehand_points[-1][0], self._freehand_points[-1][1], surf)
                    if math.hypot(pos.x() - prev_w.x(), pos.y() - prev_w.y()) < 4.0:
                        event.accept()
                        return
                self._freehand_points.append([u, v])
                self._freehand_hover_uv = (u, v)
                self._freehand_hover_close = False
                self.update()
                event.accept()
            return

        mask = self.current_editor_mask()
        if mask is None or mask.locked:
            return

        bbox, center_w, pts_w = self._mask_widget_bounds(mask, surf)
        handles = self._mask_transform_handles_widget(bbox, center_w)
        is_small = bool(handles["is_small"])
        p_rot: QPointF = handles["rot"]
        scale_handles: Dict[str, QPointF] = handles["scale"]

        # Mode "Main" (Espace + glisser OU clic molette + glisser) : déplace l'ensemble du masque depuis n'importe où
        if btn == Qt.MouseButton.MiddleButton or (btn == Qt.MouseButton.LeftButton and self._space_pan_active):
            self.model.push_undo_state(f"Déplacement Masque '{mask.name}'")
            self._dragging_whole_mask = True
            self._pan_mouse_button = btn
            self._capture_mask_drag_init(mask, surf, pos)
            self._drag_last_uv = self._mask_drag_start_uv
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
            event.accept()
            return

        # Recherche du sommet le plus proche
        vertex_radius = 12.0 if is_small else 16.0
        best_idx = -1
        best_dist = vertex_radius
        for idx, pt in enumerate(pts_w):
            d = math.hypot(pos.x() - pt.x(), pos.y() - pt.y())
            if d < best_dist:
                best_dist = d
                best_idx = idx

        # Clic droit : menu contextuel sur un sommet ("Supprimer le point") ou sur un segment ("Ajouter un point ici")
        if btn == Qt.MouseButton.RightButton:
            if best_idx >= 0:
                self.selected_vertex_index = best_idx
                self.update()
                menu = QMenu(self)
                can_del = (mask.shape_type != "circle") and (len(mask.points) > 3)
                lbl_del = "Supprimer le point" if can_del else "Supprimer le point (min. 3 points)"
                act_del = menu.addAction(lbl_del)
                act_del.setEnabled(can_del)
                chosen = menu.exec(event.globalPosition().toPoint())
                if chosen is act_del and can_del:
                    self._delete_mask_vertex(mask, best_idx)
                event.accept()
                return
            if mask.shape_type != "circle" and len(pts_w) >= 3:
                best_edge = -1
                best_ed = 16.0
                n = len(pts_w)
                for i in range(n):
                    d = self._point_to_segment_dist(pos, pts_w[i], pts_w[(i + 1) % n])
                    if d < best_ed:
                        best_ed = d
                        best_edge = i
                if best_edge >= 0:
                    menu = QMenu(self)
                    act_add = menu.addAction("Ajouter un point ici")
                    chosen = menu.exec(event.globalPosition().toPoint())
                    if chosen is act_add:
                        u, v = self._widget_to_uv_pt(pos.x(), pos.y(), surf)
                        self._insert_mask_vertex_on_segment(mask, best_edge, u, v)
                    event.accept()
            return

        if btn != Qt.MouseButton.LeftButton:
            return

        # 1. Poignée de rotation globale (cercle violet ↻)
        if math.hypot(pos.x() - p_rot.x(), pos.y() - p_rot.y()) < 16.0:
            self.model.push_undo_state(f"Rotation Masque '{mask.name}'")
            self._capture_mask_drag_init(mask, surf, pos)
            self._dragging_mask_rotation = True
            self._mask_drag_start_angle = math.atan2(
                pos.y() - self._mask_drag_center_widget.y(),
                pos.x() - self._mask_drag_center_widget.x(),
            )
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
            event.accept()
            return

        # 2. Sommet individuel (orange ; Alt + sommet = mise à l'échelle proportionnelle)
        center_dist = math.hypot(pos.x() - center_w.x(), pos.y() - center_w.y())
        if is_small and best_idx >= 0 and mask.shape_type != "circle" and center_dist < best_dist and not (mods & Qt.KeyboardModifier.AltModifier):
            best_idx = -1

        if best_idx >= 0:
            if mods & Qt.KeyboardModifier.AltModifier:
                self.model.push_undo_state(f"Échelle Masque '{mask.name}'")
                self._capture_mask_drag_init(mask, surf, pos)
                self._dragging_mask_scale = True
                self._mask_drag_start_radius = max(
                    8.0,
                    math.hypot(pos.x() - self._mask_drag_center_widget.x(), pos.y() - self._mask_drag_center_widget.y()),
                )
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                self.update()
                event.accept()
                return
            self.model.push_undo_state(f"Sommet #{best_idx + 1} '{mask.name}'")
            self.selected_vertex_index = best_idx
            self._dragging_mask_vertex = best_idx
            self._capture_mask_drag_init(mask, surf, pos)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
            event.accept()
            return

        # 3. 4 poignées carrées vertes d'échelle proportionnelle (coins du cadre de transformation)
        for s_pt in scale_handles.values():
            if math.hypot(pos.x() - s_pt.x(), pos.y() - s_pt.y()) < 14.0:
                self.model.push_undo_state(f"Échelle Masque '{mask.name}'")
                self._capture_mask_drag_init(mask, surf, pos)
                self._dragging_mask_scale = True
                self._mask_drag_start_radius = max(
                    8.0,
                    math.hypot(pos.x() - self._mask_drag_center_widget.x(), pos.y() - self._mask_drag_center_widget.y()),
                )
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                self.update()
                event.accept()
                return

        # 4. Poignée centrale ✥ OU intérieur du masque : déplacer l'ensemble du masque
        center_hit_r = 14.0 if is_small else 22.0
        if center_dist < center_hit_r or self._point_inside_mask_widget(pos, mask, surf, pts_w):
            self.model.push_undo_state(f"Déplacement Masque '{mask.name}'")
            self._dragging_whole_mask = True
            self._pan_mouse_button = btn
            self._capture_mask_drag_init(mask, surf, pos)
            self._drag_last_uv = self._mask_drag_start_uv
            self.setCursor(Qt.CursorShape.SizeAllCursor)
            self.update()
            event.accept()

    def _handle_mask_mouse_move(self, event):
        surf = self.current_editor_surface()
        pos = event.position()
        u, v = self._widget_to_uv_pt(pos.x(), pos.y(), surf)

        # 0. Aperçu temps réel du Tracé libre
        if self._freehand_active:
            self._freehand_hover_uv = (u, v)
            close_hit = False
            if len(self._freehand_points) >= 3:
                p0_w = self._uv_to_widget_pt(self._freehand_points[0][0], self._freehand_points[0][1], surf)
                close_hit = math.hypot(pos.x() - p0_w.x(), pos.y() - p0_w.y()) <= 16.0
            self._freehand_hover_close = close_hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if close_hit else Qt.CursorShape.CrossCursor)
            self.update()
            return

        mask = self.current_editor_mask()
        if mask is None or mask.locked:
            return

        # 1. Rotation globale interactive autour du barycentre (Maj = pas de 5°)
        if self._dragging_mask_rotation and self._mask_drag_init_points is not None and self._mask_drag_center_uv is not None and self._mask_drag_center_widget is not None:
            cur_ang = math.atan2(
                pos.y() - self._mask_drag_center_widget.y(),
                pos.x() - self._mask_drag_center_widget.x(),
            )
            delta_deg = math.degrees(cur_ang - self._mask_drag_start_angle)
            snap = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if snap:
                delta_deg = round(delta_deg / 5.0) * 5.0
            rad = math.radians(delta_deg)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            cu, cv = self._mask_drag_center_uv
            sx = self._mask_aspect_ratio()
            new_pts = []
            for p0 in self._mask_drag_init_points:
                xa = (p0[0] - cu) * sx
                ya = p0[1] - cv
                nxa = xa * cos_a - ya * sin_a
                nya = xa * sin_a + ya * cos_a
                nu = clamp_mask_uv(cu + nxa / sx)
                nv = clamp_mask_uv(cv + nya)
                new_pts.append([nu, nv])
            mask.points = new_pts
            self._live_transform_badge = f"Rotation : {delta_deg:+.1f}°" + (" (pas 5°)" if snap else "")
            self.update()
            self.mask_points_changed.emit()
            self.model.notify_masks_changed()
            refresh_all_gl_canvases()
            return

        # 2. Mise à l'échelle proportionnelle autour du barycentre
        if self._dragging_mask_scale and self._mask_drag_init_points is not None and self._mask_drag_center_uv is not None and self._mask_drag_center_widget is not None:
            cur_r = math.hypot(
                pos.x() - self._mask_drag_center_widget.x(),
                pos.y() - self._mask_drag_center_widget.y(),
            )
            factor = max(0.08, min(4.0, cur_r / max(8.0, self._mask_drag_start_radius)))
            cu, cv = self._mask_drag_center_uv
            mask.points = [
                [
                    clamp_mask_uv(cu + (p0[0] - cu) * factor),
                    clamp_mask_uv(cv + (p0[1] - cv) * factor),
                ]
                for p0 in self._mask_drag_init_points
            ]
            self._live_transform_badge = f"Échelle : {self.get_mask_scale_percent(mask):.0f} %"
            self.update()
            self.mask_points_changed.emit()
            self.model.notify_masks_changed()
            refresh_all_gl_canvases()
            return

        # 3. Déplacement d'un sommet individuel (autorisé hors surface sur la plage étendue)
        if self._dragging_mask_vertex >= 0 and self._dragging_mask_vertex < len(mask.points):
            idx = self._dragging_mask_vertex
            if mask.shape_type == "circle" and len(mask.points) >= 3 and self._mask_drag_init_points is not None:
                init_c = self._mask_drag_init_points[0]
                if idx == 0 and self._mask_drag_start_uv is not None:
                    du = u - self._mask_drag_start_uv[0]
                    dv = v - self._mask_drag_start_uv[1]
                    min_u = min(p0[0] for p0 in self._mask_drag_init_points)
                    max_u = max(p0[0] for p0 in self._mask_drag_init_points)
                    min_v = min(p0[1] for p0 in self._mask_drag_init_points)
                    max_v = max(p0[1] for p0 in self._mask_drag_init_points)
                    du = max(MASK_UV_MIN - min_u, min(MASK_UV_MAX - max_u, du))
                    dv = max(MASK_UV_MIN - min_v, min(MASK_UV_MAX - max_v, dv))
                    mask.points = [
                        [clamp_mask_uv(p0[0] + du), clamp_mask_uv(p0[1] + dv)]
                        for p0 in self._mask_drag_init_points
                    ]
                elif idx in (1, 2):
                    cx, cy = init_c[0], init_c[1]
                    sx = self._mask_aspect_ratio()
                    u_ax = (self._mask_drag_init_points[1][0] - cx) * sx
                    u_ay = self._mask_drag_init_points[1][1] - cy
                    l1 = math.hypot(u_ax, u_ay)
                    ex, ey = (u_ax / l1, u_ay / l1) if l1 > 1e-6 else (1.0, 0.0)
                    fx, fy = -ey, ex
                    dx_a = (u - cx) * sx
                    dy_a = v - cy
                    if idx == 1:
                        proj = max(0.015 * sx, abs(dx_a * ex + dy_a * ey))
                        sign = -1.0 if (dx_a * ex + dy_a * ey) < 0.0 else 1.0
                        mask.points[1] = [
                            clamp_mask_uv(cx + (sign * proj * ex) / sx),
                            clamp_mask_uv(cy + sign * proj * ey),
                        ]
                    else:
                        proj = max(0.015, abs(dx_a * fx + dy_a * fy))
                        sign = -1.0 if (dx_a * fx + dy_a * fy) < 0.0 else 1.0
                        mask.points[2] = [
                            clamp_mask_uv(cx + (sign * proj * fx) / sx),
                            clamp_mask_uv(cy + sign * proj * fy),
                        ]
            else:
                su, sv = u, v
                self._active_snap_guides.clear()
                if self.snap_enabled and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                    inner = self._canvas_inner_rect()
                    tol_u = 10.0 / max(40.0, inner.width())
                    tol_v = 10.0 / max(30.0, inner.height())
                    us_t, vs_t = self._mask_snap_targets(mask)
                    du_s, mu = self._snap_1d_candidates([su], us_t, tol_u)
                    dv_s, mv = self._snap_1d_candidates([sv], vs_t, tol_v)
                    if mu is not None:
                        su = clamp_mask_uv(su + du_s)
                        self._active_snap_guides.append(("v", mu))
                    if mv is not None:
                        sv = clamp_mask_uv(sv + dv_s)
                        self._active_snap_guides.append(("h", mv))
                mask.points[idx] = [su, sv]

            self.update()
            self.mask_points_changed.emit()
            self.model.notify_masks_changed()
            refresh_all_gl_canvases()
            return

        # 4. Déplacement global de l'ensemble du masque (rigide, autorisé hors surface + aimantation vers bords/centre/autres masques)
        if self._dragging_whole_mask and self._mask_drag_init_points is not None and self._mask_drag_start_uv is not None:
            du = u - self._mask_drag_start_uv[0]
            dv = v - self._mask_drag_start_uv[1]
            min_u = min(p0[0] for p0 in self._mask_drag_init_points)
            max_u = max(p0[0] for p0 in self._mask_drag_init_points)
            min_v = min(p0[1] for p0 in self._mask_drag_init_points)
            max_v = max(p0[1] for p0 in self._mask_drag_init_points)
            du = max(MASK_UV_MIN - min_u, min(MASK_UV_MAX - max_u, du))
            dv = max(MASK_UV_MIN - min_v, min(MASK_UV_MAX - max_v, dv))

            self._active_snap_guides.clear()
            if self.snap_enabled and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                inner = self._canvas_inner_rect()
                tol_u = 10.0 / max(40.0, inner.width())
                tol_v = 10.0 / max(30.0, inner.height())
                us_t, vs_t = self._mask_snap_targets(mask)
                cand_u = [min_u + du, 0.5 * (min_u + max_u) + du, max_u + du]
                cand_v = [min_v + dv, 0.5 * (min_v + max_v) + dv, max_v + dv]
                du_s, mu = self._snap_1d_candidates(cand_u, us_t, tol_u)
                dv_s, mv = self._snap_1d_candidates(cand_v, vs_t, tol_v)
                if mu is not None:
                    du = max(MASK_UV_MIN - min_u, min(MASK_UV_MAX - max_u, du + du_s))
                    self._active_snap_guides.append(("v", mu))
                if mv is not None:
                    dv = max(MASK_UV_MIN - min_v, min(MASK_UV_MAX - max_v, dv + dv_s))
                    self._active_snap_guides.append(("h", mv))

            mask.points = [
                [clamp_mask_uv(p0[0] + du), clamp_mask_uv(p0[1] + dv)]
                for p0 in self._mask_drag_init_points
            ]
            ref_w, ref_h = self._reference_dimensions()
            self._live_transform_badge = f"Déplacement : {int(round(du * ref_w)):+d}, {int(round(dv * ref_h)):+d} px"
            self.update()
            self.mask_points_changed.emit()
            self.model.notify_masks_changed()
            refresh_all_gl_canvases()
            return

        # 5. Mise à jour dynamique du curseur au survol
        if self._space_pan_active:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        bbox, center_w, pts_w = self._mask_widget_bounds(mask, surf)
        handles = self._mask_transform_handles_widget(bbox, center_w)
        p_rot: QPointF = handles["rot"]
        scale_handles: Dict[str, QPointF] = handles["scale"]
        is_small = bool(handles["is_small"])
        v_rad = 12.0 if is_small else 16.0
        if math.hypot(pos.x() - p_rot.x(), pos.y() - p_rot.y()) < 16.0:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif any(math.hypot(pos.x() - pt.x(), pos.y() - pt.y()) < v_rad for pt in pts_w):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif any(math.hypot(pos.x() - spt.x(), pos.y() - spt.y()) < 14.0 for spt in scale_handles.values()):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif math.hypot(pos.x() - center_w.x(), pos.y() - center_w.y()) < (14.0 if is_small else 22.0) or self._point_inside_mask_widget(pos, mask, surf, pts_w):
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def _update_corner_from_mouse(self, pos: QPointF):
        surf = self.current_editor_surface()
        if surf is None or self._dragging_corner is None:
            return
        px, py = self._widget_to_ref_pt(pos.x(), pos.y(), surf)
        self._active_snap_guides.clear()
        if self.snap_enabled and not (QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier):
            rect = self._canvas_inner_rect()
            tol_x = 10.0 / max(40.0, rect.width())
            tol_y = 10.0 / max(30.0, rect.height())
            rw = max(1.0, float(surf.ref_width))
            rh = max(1.0, float(surf.ref_height))
            xs_t, ys_t = self._surface_snap_targets(surf)
            dx_s, mx = self._snap_1d_candidates([px / rw], xs_t, tol_x)
            dy_s, my = self._snap_1d_candidates([py / rh], ys_t, tol_y)
            if mx is not None:
                px = int(round(mx * rw))
                self._active_snap_guides.append(("v", mx))
            if my is not None:
                py = int(round(my * rh))
                self._active_snap_guides.append(("h", my))

        if self._dragging_corner == "tl":
            surf.tl_x, surf.tl_y = px, py
        elif self._dragging_corner == "tr":
            surf.tr_x, surf.tr_y = px, py
        elif self._dragging_corner == "bl":
            surf.bl_x, surf.bl_y = px, py
        elif self._dragging_corner == "br":
            surf.br_x, surf.br_y = px, py

        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def _update_whole_surface_from_mouse(self, pos: QPointF):
        """Déplace simultanément les 4 coins (TL, TR, BL, BR) d'un même vecteur (dx, dy) en pixels
        avec aimantation optionnelle vers les bords, le centre et les autres Surfaces."""
        surf = self.current_editor_surface()
        if surf is None or self._surface_drag_start_pos is None or self._surface_drag_init_corners is None:
            return
        rect = self._canvas_inner_rect()
        dx_ref = int(round(((pos.x() - self._surface_drag_start_pos.x()) / max(1.0, rect.width())) * surf.ref_width))
        dy_ref = int(round(((pos.y() - self._surface_drag_start_pos.y()) / max(1.0, rect.height())) * surf.ref_height))

        tl_x0, tl_y0, tr_x0, tr_y0, bl_x0, bl_y0, br_x0, br_y0 = self._surface_drag_init_corners
        self._active_snap_guides.clear()
        if self.snap_enabled and not (QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier):
            rw = max(1.0, float(surf.ref_width))
            rh = max(1.0, float(surf.ref_height))
            tol_x = 10.0 / max(40.0, rect.width())
            tol_y = 10.0 / max(30.0, rect.height())
            c_xs = [(tl_x0 + dx_ref) / rw, (tr_x0 + dx_ref) / rw, (bl_x0 + dx_ref) / rw, (br_x0 + dx_ref) / rw]
            c_ys = [(tl_y0 + dy_ref) / rh, (tr_y0 + dy_ref) / rh, (bl_y0 + dy_ref) / rh, (br_y0 + dy_ref) / rh]
            cand_x = [min(c_xs), 0.5 * (min(c_xs) + max(c_xs)), max(c_xs)]
            cand_y = [min(c_ys), 0.5 * (min(c_ys) + max(c_ys)), max(c_ys)]
            xs_t, ys_t = self._surface_snap_targets(surf)
            dx_s, mx = self._snap_1d_candidates(cand_x, xs_t, tol_x)
            dy_s, my = self._snap_1d_candidates(cand_y, ys_t, tol_y)
            if mx is not None:
                dx_ref += int(round(dx_s * rw))
                self._active_snap_guides.append(("v", mx))
            if my is not None:
                dy_ref += int(round(dy_s * rh))
                self._active_snap_guides.append(("h", my))

        surf.tl_x, surf.tl_y = tl_x0 + dx_ref, tl_y0 + dy_ref
        surf.tr_x, surf.tr_y = tr_x0 + dx_ref, tr_y0 + dy_ref
        surf.bl_x, surf.bl_y = bl_x0 + dx_ref, bl_y0 + dy_ref
        surf.br_x, surf.br_y = br_x0 + dx_ref, br_y0 + dy_ref

        self._live_transform_badge = f"Déplacement : {dx_ref:+d}, {dy_ref:+d} px"
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def _update_scale_from_mouse(self, pos: QPointF):
        """Mise à l'échelle proportionnelle globale des 4 coins autour du barycentre (Alt + coin)."""
        surf = self.current_editor_surface()
        if surf is None or self._surface_drag_init_corners is None or self._drag_center_widget is None or self._drag_center_ref is None:
            return
        cur_r = math.hypot(pos.x() - self._drag_center_widget.x(), pos.y() - self._drag_center_widget.y())
        factor = max(0.05, min(4.0, cur_r / max(8.0, self._drag_start_radius)))
        cx, cy = self._drag_center_ref
        tl_x0, tl_y0, tr_x0, tr_y0, bl_x0, bl_y0, br_x0, br_y0 = self._surface_drag_init_corners
        surf.tl_x, surf.tl_y = int(round(cx + (tl_x0 - cx) * factor)), int(round(cy + (tl_y0 - cy) * factor))
        surf.tr_x, surf.tr_y = int(round(cx + (tr_x0 - cx) * factor)), int(round(cy + (tr_y0 - cy) * factor))
        surf.bl_x, surf.bl_y = int(round(cx + (bl_x0 - cx) * factor)), int(round(cy + (bl_y0 - cy) * factor))
        surf.br_x, surf.br_y = int(round(cx + (br_x0 - cx) * factor)), int(round(cy + (br_y0 - cy) * factor))
        self._live_transform_badge = f"Échelle : {self.get_surface_scale_percent(surf):.0f} %"
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def _update_rotation_from_mouse(self, pos: QPointF, mods):
        """Fait pivoter les 4 coins ensemble autour du barycentre (Maj = pas de 5°)."""
        surf = self.current_editor_surface()
        if surf is None or self._surface_drag_init_corners is None or self._drag_center_widget is None or self._drag_center_ref is None:
            return
        cur_ang = math.atan2(pos.y() - self._drag_center_widget.y(), pos.x() - self._drag_center_widget.x())
        delta_rad = cur_ang - self._drag_start_angle
        if mods & Qt.KeyboardModifier.ShiftModifier:
            snap_deg = round(math.degrees(delta_rad) / 5.0) * 5.0
            delta_rad = math.radians(snap_deg)
        cos_a, sin_a = math.cos(delta_rad), math.sin(delta_rad)
        cx, cy = self._drag_center_ref
        tl_x0, tl_y0, tr_x0, tr_y0, bl_x0, bl_y0, br_x0, br_y0 = self._surface_drag_init_corners

        def _rot(px: int, py: int) -> Tuple[int, int]:
            dx = float(px) - cx
            dy = float(py) - cy
            return int(round(cx + dx * cos_a - dy * sin_a)), int(round(cy + dx * sin_a + dy * cos_a))

        surf.tl_x, surf.tl_y = _rot(tl_x0, tl_y0)
        surf.tr_x, surf.tr_y = _rot(tr_x0, tr_y0)
        surf.bl_x, surf.bl_y = _rot(bl_x0, bl_y0)
        surf.br_x, surf.br_y = _rot(br_x0, br_y0)
        self._live_transform_badge = f"Rotation : {self.get_surface_angle_deg(surf):+.1f}°"
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()

    def _update_edge_from_mouse(self, pos: QPointF, mods):
        """Glissement d'une poignée de milieu de segment :
        - Mode normal : étirement / compression de ce côté selon sa normale.
        - Mode Trapèze (bouton Trapèze ou Alt/Maj) : écartement / rapprochement symétrique des 2 coins adjacents."""
        surf = self.current_editor_surface()
        if surf is None or self._surface_drag_start_pos is None or self._surface_drag_init_corners is None or self._dragging_edge is None:
            return
        rect = self._canvas_inner_rect()
        dx_ref = ((pos.x() - self._surface_drag_start_pos.x()) / max(1.0, rect.width())) * surf.ref_width
        dy_ref = ((pos.y() - self._surface_drag_start_pos.y()) / max(1.0, rect.height())) * surf.ref_height

        tl_x0, tl_y0, tr_x0, tr_y0, bl_x0, bl_y0, br_x0, br_y0 = self._surface_drag_init_corners
        corners_map = {
            "tl": [float(tl_x0), float(tl_y0)],
            "tr": [float(tr_x0), float(tr_y0)],
            "bl": [float(bl_x0), float(bl_y0)],
            "br": [float(br_x0), float(br_y0)],
        }
        edge_pairs = {
            "top": ("tl", "tr", "Haut"),
            "bottom": ("bl", "br", "Bas"),
            "left": ("tl", "bl", "Gauche"),
            "right": ("tr", "br", "Droite"),
        }
        k_a, k_b, edge_lbl = edge_pairs[self._dragging_edge]
        ax, ay = corners_map[k_a]
        bx, by = corners_map[k_b]
        ex, ey = bx - ax, by - ay
        elen = max(1.0, math.hypot(ex, ey))
        tx, ty = ex / elen, ey / elen
        nx, ny = -ty, tx
        cx, cy = self._drag_center_ref if self._drag_center_ref else self._surface_barycenter_ref(surf)
        mid_x, mid_y = 0.5 * (ax + bx), 0.5 * (ay + by)
        # Orienter la normale vers l'extérieur du quadrilatère
        if (mid_x - cx) * nx + (mid_y - cy) * ny < 0.0:
            nx, ny = -nx, -ny

        use_trap = bool(
            self.trapezoid_mode
            or self._dragging_trapezoid
            or (mods & Qt.KeyboardModifier.AltModifier)
            or (mods & Qt.KeyboardModifier.ShiftModifier)
        )
        self._dragging_trapezoid = use_trap

        proj_n = dx_ref * nx + dy_ref * ny
        proj_t = dx_ref * tx + dy_ref * ty

        if use_trap:
            # Tirer vers l'extérieur (ou vers la droite/bas) élargit symétriquement ; pousser vers l'intérieur resserre en trapèze
            delta = proj_n if abs(proj_n) >= abs(proj_t) else proj_t
            min_half_shrink = -(elen * 0.5 - 12.0)
            delta = max(min_half_shrink, delta)
            corners_map[k_a] = [ax - delta * tx, ay - delta * ty]
            corners_map[k_b] = [bx + delta * tx, by + delta * ty]
            self._live_transform_badge = f"Trapèze {edge_lbl} ({delta:+.0f} px)"
        else:
            corners_map[k_a] = [ax + proj_n * nx, ay + proj_n * ny]
            corners_map[k_b] = [bx + proj_n * nx, by + proj_n * ny]
            self._live_transform_badge = f"Côté {edge_lbl} ({proj_n:+.0f} px)"

        surf.tl_x, surf.tl_y = int(round(corners_map["tl"][0])), int(round(corners_map["tl"][1]))
        surf.tr_x, surf.tr_y = int(round(corners_map["tr"][0])), int(round(corners_map["tr"][1]))
        surf.bl_x, surf.bl_y = int(round(corners_map["bl"][0])), int(round(corners_map["bl"][1]))
        surf.br_x, surf.br_y = int(round(corners_map["br"][0])), int(round(corners_map["br"][1]))
        self.update()
        self.corner_dragged.emit()
        self.model.notify_surfaces_changed()


# ==============================================================================
# FENÊTRE DE SORTIE VIDÉO DÉDIÉE (OUTPUT OPENGL SANS BORDURE / PLEIN ÉCRAN)
# ==============================================================================
class OpenGLOutputWindow(QWidget):
    """Fenêtre de sortie vidéo dédiée basée sur QOpenGLWidget :
    - Déplaçable et redimensionnable librement à la souris en mode Fenêtré ou Sans bordure
    - Envoyable en plein écran strict sans bordure ni coins arrondis (DWM Windows 11 neutralisé)."""

    _PURE_BLACK_QSS = (
        "background-color: #000000; "
        "border: none; "
        "border-radius: 0px; "
        "outline: none; "
        "margin: 0px; "
        "padding: 0px;"
    )

    sig_visibility_changed = pyqtSignal(int, bool)

    def __init__(self, model: ProjectModel, engine=None, parent=None, output_index: int = 0):
        super().__init__(parent)
        self.model = model
        self.engine = engine
        self.output_index: int = max(0, int(output_index))
        self._user_positioned: bool = False
        self._last_screen_index: int = -1
        self._drag_offset = None
        self._shutting_down: bool = False
        self._explicit_fullscreen_allowed: bool = False
        self._mono_screen_fallback_logged: bool = False
        self.setWindowTitle(f"QStack — Sortie {self.output_index + 1} (Output OpenGL)")
        self.resize(self.model.settings.video_window_width, self.model.settings.video_window_height)
        self.setContentsMargins(0, 0, 0, 0)

        # Palette noir pur + remplissage automatique sans aucune bordure ni arrondi QSS
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        pal.setColor(QPalette.ColorRole.Base, QColor("#000000"))
        self.setPalette(pal)
        self.setAutoFillBackground(True)
        self.setStyleSheet(f"QWidget {{ {self._PURE_BLACK_QSS} }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.gl_canvas = OpenGLStageCanvas(
            model=self.model,
            engine=self.engine,
            parent=self,
            is_preview=False,
            editor_mode=False,
            output_index=self.output_index,
        )
        self.gl_canvas.setContentsMargins(0, 0, 0, 0)
        self.gl_canvas.setStyleSheet(self._PURE_BLACK_QSS)
        # Alias de compatibilité directe (.canvas et .gl_canvas)
        self.canvas = self.gl_canvas
        layout.addWidget(self.gl_canvas)

    def _apply_windows_dwm_attributes(self):
        """Supprime sous Windows 11 les coins arrondis et la fine bordure claire DWM sur la sortie vidéo."""
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            if not hwnd:
                return
            dwmapi = ctypes.windll.dwmapi
            # DWMWA_WINDOW_CORNER_PREFERENCE (33) = DWMWCP_DONOTROUND (1)
            corner_pref = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(33),
                ctypes.byref(corner_pref),
                ctypes.sizeof(corner_pref),
            )
            # DWMWA_BORDER_COLOR (34) = DWMWA_COLOR_NONE (0xFFFFFFFE), repli noir pur (0x00000000)
            border_none = ctypes.c_uint(0xFFFFFFFE)
            hr = dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(34),
                ctypes.byref(border_none),
                ctypes.sizeof(border_none),
            )
            if hr != 0:
                border_black = ctypes.c_uint(0x00000000)
                dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(hwnd),
                    ctypes.c_uint(34),
                    ctypes.byref(border_black),
                    ctypes.sizeof(border_black),
                )
        except Exception:
            pass

    def _target_screen_index(self) -> int:
        screens = QGuiApplication.screens()
        return self.model.settings.get_screen_for_output(self.output_index, len(screens) if screens else None)

    def _target_screen(self):
        screens = QGuiApplication.screens()
        sidx = self._target_screen_index()
        if 0 <= sidx < len(screens):
            return screens[sidx]
        return QGuiApplication.primaryScreen()

    @staticmethod
    def _find_main_window():
        """Retourne la fenêtre principale WinStageMainWindow si elle est instanciée."""
        app = QApplication.instance()
        if app is None:
            return None
        for w in app.topLevelWidgets():
            if w is not None and type(w).__name__ == "WinStageMainWindow":
                return w
        return None

    def _resolve_main_window_screen(self):
        """Retourne le QScreen sur lequel se trouve actuellement la fenêtre principale MainWindow."""
        mw = self._find_main_window()
        if mw is not None:
            try:
                scr = mw.screen()
                if scr is not None:
                    return scr
            except Exception:
                pass
            try:
                wh = mw.windowHandle()
                if wh is not None and wh.screen() is not None:
                    return wh.screen()
            except Exception:
                pass
            try:
                center = mw.frameGeometry().center()
                for s in QGuiApplication.screens():
                    if s.geometry().contains(center):
                        return s
            except Exception:
                pass
        return QGuiApplication.primaryScreen()

    @staticmethod
    def _screens_equal(s1, s2) -> bool:
        if s1 is None or s2 is None:
            return True
        if s1 is s2 or s1 == s2:
            return True
        try:
            return (s1.name() == s2.name()) and (s1.geometry() == s2.geometry())
        except Exception:
            return False

    def is_sharing_screen_with_main_window(self, candidate_screen=None) -> bool:
        """Retourne True si un seul écran est connecté ou si l'écran de sortie est identique à celui de MainWindow."""
        screens = QGuiApplication.screens()
        if len(screens) <= 1:
            return True
        target_scr = candidate_screen or self._target_screen()
        mw_scr = self._resolve_main_window_screen()
        return self._screens_equal(target_scr, mw_scr)

    def is_fullscreen_on_main_screen(self) -> bool:
        """Retourne True si cette sortie est affichée en plein écran sur le même moniteur que MainWindow (ou en mono-écran)."""
        if not self.isVisible():
            return False
        cur_scr = None
        try:
            cur_scr = self.screen()
        except Exception:
            cur_scr = None
        if cur_scr is None:
            cur_scr = self._target_screen()
        if not self.is_sharing_screen_with_main_window(cur_scr):
            return False
        if self.isFullScreen():
            return True
        # Vérifier aussi un frameless couvrant intégralement le moniteur
        if cur_scr is not None and bool(self.windowFlags() & Qt.WindowType.FramelessWindowHint):
            sg = cur_scr.geometry()
            fg = self.frameGeometry()
            if fg.width() >= sg.width() - 4 and fg.height() >= sg.height() - 4:
                return True
        return False

    def _effective_display_mode(self, force_fullscreen: bool = False) -> str:
        """Calcule le mode d'affichage effectif de la sortie :
        - En mono-écran ou si la sortie cible le même écran que MainWindow, bascule automatiquement
          en mode 'windowed' sauf si l'utilisateur a explicitement forcé le plein écran."""
        if force_fullscreen or self._explicit_fullscreen_allowed:
            return "fullscreen"
        raw_mode = str(self.model.settings.video_display_mode or "windowed")
        if raw_mode != "fullscreen":
            return raw_mode
        if self.is_sharing_screen_with_main_window():
            if not self._mono_screen_fallback_logged:
                self._mono_screen_fallback_logged = True
                try:
                    self.model.log(
                        f"ℹ Sortie {self.output_index + 1} ouverte en mode Fenêtré (mono-écran ou même écran que la régie) "
                        "pour conserver l'accès au panneau de contrôle."
                    )
                except Exception:
                    pass
            return "windowed"
        self._mono_screen_fallback_logged = False
        return "fullscreen"

    def exit_fullscreen_to_windowed(self):
        """Quitte immédiatement le plein écran et repasse cette sortie en mode fenêtré déplaçable/redimensionnable."""
        self._explicit_fullscreen_allowed = False
        cfg = self.model.settings
        target_screen = self._target_screen()
        stagger = self.output_index * 36
        was_visible = self.isVisible()
        self.setWindowFlags(Qt.WindowType.Window)
        self.setContentsMargins(0, 0, 0, 0)
        w = max(320, int(cfg.video_window_width or 854))
        h = max(240, int(cfg.video_window_height or 480))
        if target_screen is not None:
            ag = target_screen.availableGeometry()
            w = min(w, max(320, ag.width() - 80))
            h = min(h, max(240, ag.height() - 80))
            self.resize(w, h)
            self.move(ag.x() + 60 + stagger, ag.y() + 60 + stagger)
        else:
            self.resize(w, h)
        if was_visible:
            self.showNormal()
        self.gl_canvas.update()
        refresh_all_gl_canvases()
        try:
            self.model.log(
                f"⎋ Sortie {self.output_index + 1} : plein écran quitté (mode Fenêtré actif)."
            )
        except Exception:
            pass

    def set_engine(self, engine):
        self.engine = engine
        self.gl_canvas.set_engine(engine)

    def apply_window_settings(self, force_fullscreen: bool = False):
        cfg = self.model.settings
        target_screen = self._target_screen()
        target_idx = self._target_screen_index()
        eff_mode = self._effective_display_mode(force_fullscreen=force_fullscreen)

        was_visible = self.isVisible()
        screen_changed = (target_idx != self._last_screen_index)
        self._last_screen_index = target_idx
        stagger = self.output_index * 36

        if eff_mode == "fullscreen":
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
            self.setContentsMargins(0, 0, 0, 0)
            if target_screen is not None:
                self.winId()
                wh = self.windowHandle()
                if wh is not None:
                    wh.setScreen(target_screen)
                self.setGeometry(target_screen.geometry())
            if was_visible:
                self.showFullScreen()
                if target_screen is not None:
                    self.setGeometry(target_screen.geometry())
            self._apply_windows_dwm_attributes()
        elif eff_mode == "borderless":
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
            self.setContentsMargins(0, 0, 0, 0)
            self.resize(cfg.video_window_width, cfg.video_window_height)
            if target_screen and (not self._user_positioned or screen_changed):
                geom = target_screen.availableGeometry()
                self.move(geom.x() + 40 + stagger, geom.y() + 40 + stagger)
            if was_visible:
                self.showNormal()
            self._apply_windows_dwm_attributes()
        else:
            # Mode Fenêtré ("windowed") : vraie fenêtre Windows avec barre de titre et bords redimensionnables
            self.setWindowFlags(Qt.WindowType.Window)
            w = max(320, int(cfg.video_window_width or 854))
            h = max(240, int(cfg.video_window_height or 480))
            if target_screen is not None:
                geom = target_screen.availableGeometry()
                w = min(w, max(320, geom.width() - 80))
                h = min(h, max(240, geom.height() - 80))
            self.resize(w, h)
            if target_screen and (not self._user_positioned or screen_changed):
                geom = target_screen.availableGeometry()
                self.move(geom.x() + 60 + stagger, geom.y() + 60 + stagger)
            if was_visible:
                self.showNormal()
        self.gl_canvas.update()
        refresh_all_gl_canvases()

    def showEvent(self, event):
        super().showEvent(event)
        eff_mode = self._effective_display_mode()
        if eff_mode in ("fullscreen", "borderless") or self.isFullScreen():
            self._apply_windows_dwm_attributes()
            if eff_mode == "fullscreen":
                target_screen = self._target_screen()
                if target_screen is not None:
                    self.setGeometry(target_screen.geometry())
        self.sig_visibility_changed.emit(self.output_index, True)

    def hideEvent(self, event):
        super().hideEvent(event)
        if not self._shutting_down:
            self.sig_visibility_changed.emit(self.output_index, False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        refresh_all_gl_canvases()

    def moveEvent(self, event):
        super().moveEvent(event)
        refresh_all_gl_canvases()

    def present_window(self, force_fullscreen: bool = False):
        eff_mode = self._effective_display_mode(force_fullscreen=force_fullscreen)
        if not self.isVisible() or (eff_mode != "fullscreen" and self.isFullScreen()):
            self.apply_window_settings(force_fullscreen=force_fullscreen)
        if eff_mode == "fullscreen":
            target_screen = self._target_screen()
            if target_screen is not None:
                self.winId()
                wh = self.windowHandle()
                if wh is not None:
                    wh.setScreen(target_screen)
                self.setGeometry(target_screen.geometry())
            self.showFullScreen()
            if target_screen is not None:
                self.setGeometry(target_screen.geometry())
            self._apply_windows_dwm_attributes()
        else:
            self.showNormal()
            if eff_mode == "borderless":
                self._apply_windows_dwm_attributes()
        self.raise_()

    def send_to_screen(self, screen_index: int, fullscreen: bool = True):
        """Envoie immédiatement cette fenêtre de sortie sur l'écran ou vidéoprojecteur choisi."""
        self.model.settings.set_screen_for_output(self.output_index, int(screen_index))
        self.model.settings.video_display_mode = "fullscreen" if fullscreen else "windowed"
        self._explicit_fullscreen_allowed = bool(fullscreen)
        self._user_positioned = False
        self.apply_window_settings(force_fullscreen=bool(fullscreen))
        self.present_window(force_fullscreen=bool(fullscreen))

    def show_blackout(self, title_suffix: str = "Noir Régie (Blackout)"):
        prefix = f"Sortie {self.output_index + 1} — " if (self.output_index > 0 or self.model.settings.get_output_count() > 1) else ""
        self.setWindowTitle(f"QStack — {prefix}{title_suffix}")
        self.gl_canvas.update()
        if not self.isVisible():
            self.present_window()

    def sync_visual_slots(self, slots, title_suffix: str = ""):
        if title_suffix:
            prefix = f"Sortie {self.output_index + 1} — " if (self.output_index > 0 or self.model.settings.get_output_count() > 1) else ""
            self.setWindowTitle(f"QStack — {prefix}{title_suffix}")
        self.gl_canvas.update()
        if not self.isVisible():
            self.present_window()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.isFullScreen():
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton) and not self.isFullScreen():
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._user_positioned = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self.is_fullscreen_on_main_screen():
                self.exit_fullscreen_to_windowed()
                mw = self._find_main_window()
                if mw is not None:
                    try:
                        mw.raise_()
                        mw.activateWindow()
                    except Exception:
                        pass
                event.accept()
                return
            # Sur un écran externe dédié, conserver le verrouillage plein écran pour la sécurité en exploitation live
            event.accept()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self._drag_offset = None
        if self.isFullScreen():
            if not self.is_sharing_screen_with_main_window():
                self.model.settings.video_display_mode = "windowed"
            self.exit_fullscreen_to_windowed()
        else:
            self._explicit_fullscreen_allowed = True
            if not self.is_sharing_screen_with_main_window():
                self.model.settings.video_display_mode = "fullscreen"
            self.apply_window_settings(force_fullscreen=True)
            self.present_window(force_fullscreen=True)
            if self.is_sharing_screen_with_main_window():
                try:
                    self.model.log(
                        f"ℹ Sortie {self.output_index + 1} en plein écran sur l'écran principal — "
                        "appuyez sur Échap ou double-cliquez pour quitter le plein écran."
                    )
                except Exception:
                    pass
        super().mouseDoubleClickEvent(event)

    def shutdown(self):
        """Arrête proprement le timer de rendu OpenGL, libère les textures GPU et ferme définitivement la fenêtre."""
        if self._shutting_down:
            return
        self._shutting_down = True
        try:
            if hasattr(self, "gl_canvas") and self.gl_canvas is not None:
                if hasattr(self.gl_canvas, "_render_timer") and self.gl_canvas._render_timer is not None:
                    self.gl_canvas._render_timer.stop()
                self.gl_canvas.cleanup_gl()
        except Exception:
            pass
        try:
            self.hide()
            self.close()
            self.deleteLater()
        except Exception:
            pass

    def closeEvent(self, event):
        if self._shutting_down:
            try:
                if hasattr(self, "gl_canvas") and self.gl_canvas is not None:
                    if hasattr(self.gl_canvas, "_render_timer") and self.gl_canvas._render_timer is not None:
                        self.gl_canvas._render_timer.stop()
            except Exception:
                pass
            event.accept()
            return
        super().closeEvent(event)
