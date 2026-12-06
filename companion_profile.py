# -*- coding: utf-8 -*-
"""
QStack v1.2 — Générateur partagé de profil Bitfocus Companion (.companionconfig)
Module autonome (bibliothèque standard uniquement, sans dépendance PyQt6) utilisé par :
  - le Manuel Utilisateur intégré (help_manual.py, touche F1) ;
  - le script utilitaire Extras/Companion/generate_companion_config.py ;
  - le script de préparation du package de diffusion (build_release_package.py).

Produit un fichier JSON valide au format standard Bitfocus Companion v3+ (version 6)
aligné exactement sur les routes OSC actives de QStack (network_engine.py).
"""

import json
import os
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_OSC_HOST = "127.0.0.1"
DEFAULT_OSC_PORT = 53000
COMPANION_INSTANCE_ID = "qstack_osc"
COMPANION_INSTANCE_LABEL = "QStack"

COMPANION_PROFILE_FILENAME = "QStack_Companion_Profile.companionconfig"
COMPANION_GENERATOR_FILENAME = "generate_companion_config.py"
COMPANION_GUIDE_FILENAME = "GUIDE_COMPANION.md"
COMPANION_OSC_REF_FILENAME = "QSTACK_OSC_REFERENCE.md"
COMPANION_TEMPLATE_JSON_FILENAME = "qstack_companion_mapping_example.json"


def sanitize_osc_port(port: Any) -> int:
    """Normalise un port UDP OSC dans la plage valide 1..65535 (repli : 53000)."""
    try:
        p = int(port)
        if 1 <= p <= 65535:
            return p
    except (TypeError, ValueError):
        pass
    return DEFAULT_OSC_PORT


def sanitize_osc_host(host: Any) -> str:
    """Normalise une adresse IP / nom d'hôte cible (repli : 127.0.0.1)."""
    txt = str(host or "").strip()
    return txt if txt else DEFAULT_OSC_HOST


def hex_to_companion_rgb(hex_color: str) -> int:
    """Convertit une couleur hexadécimale '#RRGGBB' en entier RGB Companion (0xRRGGBB)."""
    cleaned = str(hex_color or "#000000").strip().lstrip("#")
    if len(cleaned) != 6:
        return 0
    return int(cleaned, 16)


def _make_osc_button(
    action_id: str,
    text: str,
    bgcolor_hex: str,
    color_hex: str,
    osc_path: str,
    size: str = "auto",
) -> Dict[str, Any]:
    """Construit un bouton Companion v3+ déclenchant un message OSC sans argument."""
    return {
        "type": "button",
        "style": {
            "text": text,
            "textExpression": False,
            "size": size,
            "alignment": "center:center",
            "pngalignment": "center:center",
            "color": hex_to_companion_rgb(color_hex),
            "bgcolor": hex_to_companion_rgb(bgcolor_hex),
            "show_topbar": "default",
        },
        "options": {
            "relativeDelay": False,
            "rotaryActions": False,
            "stepAutoProgress": True,
        },
        "feedbacks": [],
        "steps": {
            "0": {
                "action_sets": {
                    "down": [
                        {
                            "id": action_id,
                            "instance": COMPANION_INSTANCE_ID,
                            "action": "send_blank",
                            "options": {
                                "path": osc_path,
                            },
                        }
                    ],
                    "up": [],
                },
                "options": {
                    "runWhileHeld": [],
                },
            }
        },
    }


def _make_osc_string_button(
    action_id: str,
    text: str,
    bgcolor_hex: str,
    color_hex: str,
    osc_path: str,
    string_value: str,
    size: str = "auto",
) -> Dict[str, Any]:
    """Construit un bouton Companion v3+ envoyant une chaîne texte OSC (ex. /qstack/cmd)."""
    return {
        "type": "button",
        "style": {
            "text": text,
            "textExpression": False,
            "size": size,
            "alignment": "center:center",
            "pngalignment": "center:center",
            "color": hex_to_companion_rgb(color_hex),
            "bgcolor": hex_to_companion_rgb(bgcolor_hex),
            "show_topbar": "default",
        },
        "options": {
            "relativeDelay": False,
            "rotaryActions": False,
            "stepAutoProgress": True,
        },
        "feedbacks": [],
        "steps": {
            "0": {
                "action_sets": {
                    "down": [
                        {
                            "id": action_id,
                            "instance": COMPANION_INSTANCE_ID,
                            "action": "send_string",
                            "options": {
                                "path": osc_path,
                                "value": string_value,
                            },
                        }
                    ],
                    "up": [],
                },
                "options": {
                    "runWhileHeld": [],
                },
            }
        },
    }


def _make_page_jump_button(
    action_id: str,
    text: str,
    bgcolor_hex: str,
    color_hex: str,
    target_page: int,
) -> Dict[str, Any]:
    """Construit un bouton Companion interne permettant de basculer vers une autre page."""
    return {
        "type": "button",
        "style": {
            "text": text,
            "textExpression": False,
            "size": "auto",
            "alignment": "center:center",
            "pngalignment": "center:center",
            "color": hex_to_companion_rgb(color_hex),
            "bgcolor": hex_to_companion_rgb(bgcolor_hex),
            "show_topbar": "default",
        },
        "options": {
            "relativeDelay": False,
            "rotaryActions": False,
            "stepAutoProgress": True,
        },
        "feedbacks": [],
        "steps": {
            "0": {
                "action_sets": {
                    "down": [
                        {
                            "id": action_id,
                            "instance": "internal",
                            "action": "set_page",
                            "options": {
                                "controller": "self",
                                "page": int(target_page),
                            },
                        }
                    ],
                    "up": [],
                },
                "options": {
                    "runWhileHeld": [],
                },
            }
        },
    }


def build_companion_config(
    host: str = DEFAULT_OSC_HOST,
    port: int = DEFAULT_OSC_PORT,
) -> Dict[str, Any]:
    """Génère le dictionnaire complet d'un profil Bitfocus Companion v3+ (.companionconfig)
    prêt à importer dans Companion (Import / Export -> Import).

    - Instance unique 'generic-osc' nommée 'QStack' vers `host`:`port`.
    - Page 1 ('QStack Transport') : GO (vert), PAUSE (ambre), STOP (ardoise),
      NOIR VIDÉO, PANIC (rouge), CUE PRÉC., CUE SUIV., GO BACK, STOP CART,
      navigation Page 2 (Cart) & Page 3 (Commandes / Macros), et accès rapide Cart #1-#4.
    - Page 2 ('QStack Cart') : 12 pads du Cartouchier (/cart/1/trig .. /cart/12/trig),
      retour Page 1, STOP CART (/cart/stop) et PANIC (/panic).
    - Page 3 ('QStack Commandes & Macros') : commandes de syntaxe /qstack/cmd,
      déclencheurs /qstack/macro/1..4, navigation vers Page 1 & Page 2, GO et PANIC.
    """
    target_host = sanitize_osc_host(host)
    target_port = sanitize_osc_port(port)

    page1_controls: Dict[str, Dict[str, Any]] = {
        "0": {
            "0": _make_osc_button("act_p1_r0_c0_go", "GO", "#22543D", "#FFFFFF", "/go"),
            "1": _make_osc_button("act_p1_r0_c1_pause", "PAUSE", "#92400E", "#FFFFFF", "/pause"),
            "2": _make_osc_button("act_p1_r0_c2_stop", "STOP", "#334155", "#F1F5F9", "/stop"),
            "3": _make_osc_button("act_p1_r0_c3_blackout", "NOIR\\nVIDEO", "#1F2937", "#FEB2B2", "/blackout"),
            "4": _make_osc_button("act_p1_r0_c4_panic", "PANIC", "#991B1B", "#FFFFFF", "/panic"),
        },
        "1": {
            "0": _make_osc_button("act_p1_r1_c0_prev", "CUE\\nPREC.", "#2B3A4E", "#E2E8F0", "/previous"),
            "1": _make_osc_button("act_p1_r1_c1_next", "CUE\\nSUIV.", "#2B3A4E", "#E2E8F0", "/next"),
            "2": _make_osc_button("act_p1_r1_c2_goback", "GO\\nBACK", "#2A4365", "#EBF8FF", "/goback"),
            "3": _make_osc_button("act_p1_r1_c3_cart_stop", "STOP\\nCART", "#7C2D12", "#FED7AA", "/cart/stop"),
            "4": _make_page_jump_button("act_p1_r1_c4_to_cart", "PAGE\\nCART ->", "#1E3A8A", "#DBEAFE", 2),
        },
        "2": {
            "0": _make_osc_button("act_p1_r2_c0_cart1", "CART #1", "#1F3A33", "#A7F3D0", "/cart/1/trig"),
            "1": _make_osc_button("act_p1_r2_c1_cart2", "CART #2", "#1F3A33", "#A7F3D0", "/cart/2/trig"),
            "2": _make_osc_button("act_p1_r2_c2_cart3", "CART #3", "#1E3A5F", "#BAE6FD", "/cart/3/trig"),
            "3": _make_osc_button("act_p1_r2_c3_cart4", "CART #4", "#5F4322", "#FDE68A", "/cart/4/trig"),
            "4": _make_page_jump_button("act_p1_r2_c4_to_cmd", "CMD /\\nMACROS ->", "#3B2D5C", "#DDD6FE", 3),
        },
    }

    # Page 2 : 12 pads du Cartouchier (grille par défaut 3x4 de QStack) + Retour / Stop Cart / PANIC
    pad_palette = [
        ("#1F3A33", "#A7F3D0"),  # Pads 1-3 : menthe ardoise
        ("#1F3A33", "#A7F3D0"),
        ("#1F3A33", "#A7F3D0"),
        ("#1E3A5F", "#BAE6FD"),  # Pads 4-6 : bleu ciel ardoise
        ("#1E3A5F", "#BAE6FD"),
        ("#1E3A5F", "#BAE6FD"),
        ("#5F4322", "#FDE68A"),  # Pads 7-9 : ambre doux
        ("#5F4322", "#FDE68A"),
        ("#5F4322", "#FDE68A"),
        ("#3B2D5C", "#DDD6FE"),  # Pads 10-12 : lavande ardoise
        ("#3B2D5C", "#DDD6FE"),
        ("#3B2D5C", "#DDD6FE"),
    ]

    page2_controls: Dict[str, Dict[str, Any]] = {"0": {}, "1": {}, "2": {}}
    pad_idx = 1
    for r in range(3):
        for c in range(4):
            bg_hex, fg_hex = pad_palette[pad_idx - 1]
            page2_controls[str(r)][str(c)] = _make_osc_button(
                action_id=f"act_p2_r{r}_c{c}_cart{pad_idx}",
                text=f"PAD {pad_idx}",
                bgcolor_hex=bg_hex,
                color_hex=fg_hex,
                osc_path=f"/cart/{pad_idx}/trig",
            )
            pad_idx += 1

    page2_controls["0"]["4"] = _make_page_jump_button(
        "act_p2_r0_c4_to_transport", "<-\\nTRANSP.", "#1E3A8A", "#DBEAFE", 1
    )
    page2_controls["1"]["4"] = _make_osc_button(
        "act_p2_r1_c4_cart_stop", "STOP\\nCART", "#7C2D12", "#FED7AA", "/cart/stop"
    )
    page2_controls["2"]["4"] = _make_osc_button(
        "act_p2_r2_c4_panic", "PANIC", "#991B1B", "#FFFFFF", "/panic"
    )

    # Page 3 : Exemples de commandes de syntaxe pupitre lumière via /qstack/cmd (Send string)
    page3_controls: Dict[str, Dict[str, Any]] = {
        "0": {
            "0": _make_osc_string_button("act_p3_r0_c0_goto1", "GOTO\\nCUE 1", "#1E3A5F", "#E0F2FE", "/qstack/cmd", "goto cue 1"),
            "1": _make_osc_string_button("act_p3_r0_c1_goto1go", "CUE 1\\nGO", "#22543D", "#F0FFF4", "/qstack/cmd", "goto cue 1 go"),
            "2": _make_osc_string_button("act_p3_r0_c2_goto5", "GOTO\\nCUE 5", "#1E3A5F", "#E0F2FE", "/qstack/cmd", "goto cue 5"),
            "3": _make_osc_string_button("act_p3_r0_c3_goto10", "GOTO\\nCUE 10", "#1E3A5F", "#E0F2FE", "/qstack/cmd", "goto cue 10"),
            "4": _make_page_jump_button("act_p3_r0_c4_to_transport", "<-\\nTRANSP.", "#1E3A8A", "#DBEAFE", 1),
        },
        "1": {
            "0": _make_osc_string_button("act_p3_r1_c0_goto10go", "CUE 10\\nGO", "#22543D", "#F0FFF4", "/qstack/cmd", "goto cue 10 go"),
            "1": _make_osc_string_button("act_p3_r1_c1_fade2", "CUES 1-5\\nFADE 2s", "#5F4322", "#FEF3C7", "/qstack/cmd", "cue 1 thru 5 fade 2"),
            "3": _make_page_jump_button("act_p3_r1_c3_to_cart", "<-\\nCART", "#1E3A8A", "#DBEAFE", 2),
            "4": _make_osc_button("act_p3_r1_c4_go", "GO", "#22543D", "#FFFFFF", "/go"),
        },
        "2": {
            "0": _make_osc_button("act_p3_r2_c0_macro1", "MACRO\\n#1", "#3B2D5C", "#DDD6FE", "/qstack/macro/1"),
            "1": _make_osc_button("act_p3_r2_c1_macro2", "MACRO\\n#2", "#3B2D5C", "#DDD6FE", "/qstack/macro/2"),
            "2": _make_osc_button("act_p3_r2_c2_macro3", "MACRO\\n#3", "#3B2D5C", "#DDD6FE", "/qstack/macro/3"),
            "3": _make_osc_button("act_p3_r2_c3_macro4", "MACRO\\n#4", "#3B2D5C", "#DDD6FE", "/qstack/macro/4"),
            "4": _make_osc_button("act_p3_r2_c4_panic", "PANIC", "#991B1B", "#FFFFFF", "/panic"),
        },
    }

    grid_size = {
        "minColumn": 0,
        "maxColumn": 7,
        "minRow": 0,
        "maxRow": 3,
    }

    return {
        "version": 6,
        "type": "full",
        "instances": {
            COMPANION_INSTANCE_ID: {
                "instance_type": "generic-osc",
                "label": COMPANION_INSTANCE_LABEL,
                "config": {
                    "host": target_host,
                    "port": target_port,
                    "listen": False,
                },
                "isFirstInit": False,
                "lastUpgradeIndex": 0,
                "enabled": True,
                "sortOrder": 0,
            }
        },
        "pages": {
            "1": {
                "id": "page_qstack_transport",
                "name": "QStack Transport",
                "controls": page1_controls,
                "gridSize": dict(grid_size),
            },
            "2": {
                "id": "page_qstack_cart",
                "name": "QStack Cart",
                "controls": page2_controls,
                "gridSize": dict(grid_size),
            },
            "3": {
                "id": "page_qstack_cmd",
                "name": "QStack Commandes & Macros",
                "controls": page3_controls,
                "gridSize": dict(grid_size),
            },
        },
        "triggers": {},
        "custom_variables": {},
        "expression_variables": {},
    }


def generate_companion_config_json(
    host: str = DEFAULT_OSC_HOST,
    port: int = DEFAULT_OSC_PORT,
    indent: int = 2,
) -> str:
    """Retourne la chaîne JSON UTF-8 prête à enregistrer ou copier dans le presse-papiers."""
    data = build_companion_config(host=host, port=port)
    return json.dumps(data, indent=indent, ensure_ascii=False) + "\n"


def write_companion_config_file(
    output_path: str,
    host: str = DEFAULT_OSC_HOST,
    port: int = DEFAULT_OSC_PORT,
) -> str:
    """Écrit le fichier `.companionconfig` à l'emplacement demandé et retourne le chemin normalisé."""
    norm_path = os.path.normpath(os.path.abspath(output_path))
    parent_dir = os.path.dirname(norm_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    payload = generate_companion_config_json(host=host, port=port)
    with open(norm_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(payload)
    return norm_path


# ==============================================================================
# CONTENUS DE RÉFÉRENCE EXTRAS/COMPANION/ (RÉGÉNÉRATION AUTOMATIQUE COHÉRENTE)
# ==============================================================================
def build_companion_guide_md(port: int = DEFAULT_OSC_PORT) -> str:
    p = sanitize_osc_port(port)
    return f"""# Guide de connexion — Bitfocus Companion & Stream Deck → QStack

Ce guide explique étape par étape comment piloter **QStack** depuis **Bitfocus Companion** (v3.x / v4.x) et un **Elgato Stream Deck** (ou une tablette / navigateur Web via l'émulateur Companion) en quelques minutes, **100 % hors ligne** sur votre PC ou sur réseau local (LAN).

> **Astuce rapide :** vous pouvez aussi exporter directement `QStack_Companion_Profile.companionconfig` ou copier sa configuration JSON depuis QStack via **Aide → Manuel utilisateur (`F1`) → Chapitre 8 : Bitfocus Companion & Stream Deck**.

---

## Fichiers fournis dans `Extras/Companion/`

- **`QStack_Companion_Profile.companionconfig`** — profil standard Bitfocus Companion v3+ prêt à importer (connexion `Generic: OSC` nommée `QStack`, **3 pages** : Page 1 *QStack Transport*, Page 2 *QStack Cart* et Page 3 *QStack Commandes & Macros*).
- **`generate_companion_config.py`** — script utilitaire pour régénérer le profil `.companionconfig` avec une IP ou un port UDP personnalisé (`python generate_companion_config.py --host 192.168.1.50 --port {p}`).
- **`QSTACK_OSC_REFERENCE.md`** — fiche complète de toutes les adresses OSC entrantes acceptées par QStack.
- **`qstack_companion_mapping_example.json`** — vue synthétique lisible du mappage de boutons.

---

## Étape 1 — Vérifier le port OSC actif dans QStack

1. Lancez **QStack v1.2** et vérifiez le badge vert **`OSC : {p} OK`** en haut à droite.
   - Par défaut, QStack écoute sur **toutes les interfaces réseau** (`0.0.0.0`, boucle locale + LAN) sur le port **UDP `{p}`**.
   - Pour changer le port, cliquez sur le badge vert et saisissez le numéro de port souhaité.
2. Relevez l'adresse IP cible :
   - **Companion et QStack sur le MÊME PC :** conservez **`127.0.0.1`** (pré-configuré dans le profil).
   - **Companion sur un AUTRE PC / Raspberry Pi du réseau régie :** ouvrez `cmd` sur le PC QStack, exécutez `ipconfig` et notez son adresse **IPv4 locale** (ex. `192.168.1.50`).
3. *(Uniquement sur 2 machines en LAN)* : autorisez **UDP {p}** en entrée dans le Pare-feu Windows (profil *Réseau privé*) ou autorisez QStack / `python.exe`.

---

## Étape 2 — Importer le profil `.companionconfig` dans Bitfocus Companion

1. Ouvrez l'interface Web de Bitfocus Companion (`http://127.0.0.1:8000`).
2. Allez dans l'onglet **Import / Export** → cliquez sur **Import**.
3. Sélectionnez le fichier **`QStack_Companion_Profile.companionconfig`** (situé dans `Extras/Companion/` ou enregistré depuis le manuel `F1`).
4. Validez l'importation (**Import full configuration** ou sélection des 3 pages `QStack Transport`, `QStack Cart`, `QStack Commandes & Macros` et de la connexion `QStack`).
5. **Si Companion tourne sur un autre PC que QStack :**
   - Ouvrez l'onglet **Connections**, sélectionnez la connexion **`QStack`** (`generic-osc`).
   - Remplacez **Target IP** (`127.0.0.1`) par l'IP LAN du PC QStack (ex. `192.168.1.50`), vérifiez **Target Port = `{p}`**, puis cliquez sur **Save**.

---

## Étape 3 — Contenu des 3 pages importées

### Page 1 — `QStack Transport` (Stream Deck 5×3)

| Col 1 | Col 2 | Col 3 | Col 4 | Col 5 |
| :--- | :--- | :--- | :--- | :--- |
| **`GO`** *(Vert)*<br>`/go` | **`PAUSE`** *(Ambre)*<br>`/pause` | **`STOP`** *(Ardoise)*<br>`/stop` | **`NOIR VIDÉO`** *(Gris foncé)*<br>`/blackout` | **`PANIC`** *(Rouge)*<br>`/panic` |
| **`CUE PRÉC.`** *(Ardoise)*<br>`/previous` | **`CUE SUIV.`** *(Ardoise)*<br>`/next` | **`GO BACK`** *(Bleu)*<br>`/goback` | **`STOP CART`** *(Ambre foncé)*<br>`/cart/stop` | **`PAGE CART ➔`** *(Indigo)*<br>*(Page 2)* |
| **`CART #1`** *(Menthe)*<br>`/cart/1/trig` | **`CART #2`** *(Menthe)*<br>`/cart/2/trig` | **`CART #3`** *(Bleu ciel)*<br>`/cart/3/trig` | **`CART #4`** *(Ambre)*<br>`/cart/4/trig` | **`CMD / MACROS ➔`** *(Lavande)*<br>*(Page 3)* |

### Page 2 — `QStack Cart` (12 pads Cartouchier + sécurité)

| Col 1 | Col 2 | Col 3 | Col 4 | Col 5 |
| :--- | :--- | :--- | :--- | :--- |
| **`PAD 1`**<br>`/cart/1/trig` | **`PAD 2`**<br>`/cart/2/trig` | **`PAD 3`**<br>`/cart/3/trig` | **`PAD 4`**<br>`/cart/4/trig` | **`⬅ TRANSP.`**<br>*(Page 1)* |
| **`PAD 5`**<br>`/cart/5/trig` | **`PAD 6`**<br>`/cart/6/trig` | **`PAD 7`**<br>`/cart/7/trig` | **`PAD 8`**<br>`/cart/8/trig` | **`STOP CART`**<br>`/cart/stop` |
| **`PAD 9`**<br>`/cart/9/trig` | **`PAD 10`**<br>`/cart/10/trig` | **`PAD 11`**<br>`/cart/11/trig` | **`PAD 12`**<br>`/cart/12/trig` | **`PANIC`**<br>`/panic` |

### Page 3 — `QStack Commandes & Macros` (Syntaxe pupitre lumière)

| Col 1 | Col 2 | Col 3 | Col 4 | Col 5 |
| :--- | :--- | :--- | :--- | :--- |
| **`GOTO CUE 1`**<br>`/qstack/cmd` `"goto cue 1"` | **`CUE 1 GO`**<br>`/qstack/cmd` `"goto cue 1 go"` | **`GOTO CUE 5`**<br>`/qstack/cmd` `"goto cue 5"` | **`GOTO CUE 10`**<br>`/qstack/cmd` `"goto cue 10"` | **`⬅ TRANSP.`**<br>*(Page 1)* |
| **`CUE 10 GO`**<br>`/qstack/cmd` `"goto cue 10 go"` | **`CUES 1-5 FADE 2s`**<br>`/qstack/cmd` `"cue 1 thru 5 fade 2"` | *(Libre)* | **`⬅ CART`**<br>*(Page 2)* | **`GO`**<br>`/go` |
| **`MACRO #1`**<br>`/qstack/macro/1` | **`MACRO #2`**<br>`/qstack/macro/2` | **`MACRO #3`**<br>`/qstack/macro/3` | **`MACRO #4`**<br>`/qstack/macro/4` | **`PANIC`**<br>`/panic` |

- **`/qstack/cmd`** (action Companion **`Send string`**) : exécute n'importe quelle commande de la ligne de commande QStack (ex. `goto cue 10`, `goto cue 10 go`, `macro 1`, `cue 2 thru 5 fade 2`, `cue 3 delay 1.5`, `cue 6 copy 12`, `cue 3 label Intro`).
- **`/qstack/macro/{{num}}`** (alias `/macro/{{num}}`, action Companion **`Send message without arguments`**) : exécute immédiatement la **Macro** numéro `{{num}}` du projet QStack (séquence multi-étapes avec délais `Wait`, commandes, layers, mire, freeze, OSC/Art-Net/MIDI).
- Sous **Show Lock (`Ctrl+L`)**, toutes les commandes de transport, navigation, Cartouchier et Macros (`goto cue 10`, `macro 1`, `/qstack/macro/1`, `go`, `pause`, `stop`, `panic`, `blackout`) restent **100 % autorisées**, tandis que toute commande `/qstack/cmd` de modification ou suppression (`delete`, `time`, `fade`, `delay`, `copy`, `move`, `label`) est bloquée avec un message rouge explicite dans la barre de commande de QStack.

> Consultez [`QSTACK_OSC_REFERENCE.md`](QSTACK_OSC_REFERENCE.md) pour les commandes avancées supplémentaires (`/cue/{{num}}/start`, `/column/{{index}}/trig`, `/layer/{{name}}/opacity`, `/cart/13/trig`..`/cart/24/trig`).

---

## Étape 4 — Procédure de test avant spectacle (Check-list 2 minutes)

1. Dans QStack, activez **Affichage → Barre d'état technique (FPS / Audio / OSC-MIDI)** (ou ouvrez la Console Log via **`F12`**).
2. Appuyez sur **`CUE PRÉC.`** (`/previous`) et **`CUE SUIV.`** (`/next`) sur le Stream Deck :
   - Le curseur de sélection monte et descend dans la Cue List sans lancer de média.
   - La barre d'état technique clignote en vert **`OSC/Companion :{p} ● RX`**.
3. Testez **`GO`**, **`PAUSE`**, **`STOP`**, **`NOIR VIDÉO`** et **`PANIC`** (1 appui = fondu doux 2 s ; 2 appuis rapides = coupure nette).
4. Passez sur la page **`QStack Cart`**, déclenchez **`PAD 1`** puis **`STOP CART`** : le pad démarre et s'arrête sans couper la Cue principale.
5. Enclenchez **Show Lock (`Ctrl+L`)** dans QStack et vérifiez que le Stream Deck continue de piloter instantanément GO, PAUSE, STOP, PANIC et tous les pads Cart.
"""


def build_companion_osc_reference_md(port: int = DEFAULT_OSC_PORT) -> str:
    p = sanitize_osc_port(port)
    return f"""# Référence des Commandes OSC — QStack v1.2

Ce document recense toutes les adresses OSC entrantes reconnues par le serveur OSC intégré de **QStack** (fichier source : `network_engine.py`, raccordé à `media_engine.py` et `main.py`).

---

## 1. Paramètres Réseau par défaut

| Protocole | Sens | Adresse / Interface | Port UDP par défaut | Modifiable ? |
| :--- | :--- | :--- | :--- | :--- |
| **OSC (Entrée QStack)** | Companion / Console → QStack | `0.0.0.0` (toutes interfaces LAN + `127.0.0.1`) | **`{p}`** | Oui (clic sur le badge vert `OSC : {p} OK` en haut à droite, ou dans le projet `.qst`) |
| **OSC (Sortie QStack)** | QStack → Console / Companion | IP cible configurée sur la Cue ou le Pad | `{p}` (configurable) | Oui par Cue / Pad |
| **Art-Net DMX (OpDMX `0x5000`)** | QStack → Node / Console DMX | IP cible ou broadcast LAN | **`6454`** | Univers `0–15`, Canaux `1–512`, Valeur `0–255` |

> **Important :** QStack fonctionne **100 % hors ligne sur réseau local (LAN)** ou en boucle locale (`127.0.0.1`) lorsque Bitfocus Companion est installé sur le même PC que QStack. Toutes les commandes OSC de transport, navigation, Cartouchier et Macros restent **100 % actives en mode Show Lock (`Ctrl+L`)** ; seules les commandes d'édition envoyées via `/qstack/cmd` (`delete`, `time`, `fade`, `delay`, `copy`, `move`, `label`) sont bloquées par Show Lock.

---

## 2. Commandes de Transport (Conduite principale)

| Action régie | Adresse OSC | Alias accepté | Argument(s) | Comportement dans QStack |
| :--- | :--- | :--- | :--- | :--- |
| **GO** | `/go` | — | *(aucun)* | Déclenche la Cue sélectionnée et avance automatiquement le curseur sur la suivante. Si la lecture était en pause, reprend la lecture. |
| **PAUSE / REPRENDRE** | `/pause` | — | *(aucun)* | Bascule Pause / Reprise simultanée sur toutes les lectures audio et vidéo actives. |
| **STOP ALL (Arrêt immédiat)** | `/stop` | — | *(aucun)* | Coupure immédiate (**Hard Cut direct**) de toutes les Cues actives et des pads Cartouchier. |
| **PANIC (Fade / Hard Cut)** | `/panic` | — | *(aucun)* | **1er envoi :** Fade-Out général doux (2 s par défaut) sur toutes les Cues et pads Cart.<br>**2e envoi rapide (< 450 ms ou pendant le fade) :** Hard Cut immédiat + Noir vidéo. |
| **GO BACK (Cue précédente)** | `/goback` | `/cue/previous` | *(aucun)* | Arrête la Cue en cours, recule sur la Cue précédente et la lance immédiatement. |
| **Sélection Cue précédente** | `/previous` | `/select/previous` | *(aucun)* | Déplace le curseur de sélection vers la Cue précédente **sans la déclencher**. |
| **Sélection Cue suivante** | `/next` | `/select/next` | *(aucun)* | Déplace le curseur de sélection vers la Cue suivante **sans la déclencher**. |
| **Noir Vidéo (Blackout)** | `/blackout` | — | *(aucun)* ou `0` / `1` | Sans argument : bascule ON/OFF (Toggle).<br>Avec argument `1` : force le Noir Vidéo ON.<br>Avec argument `0` : retire le Noir Vidéo OFF. |

---

## 3. Déclenchement direct de Cues, Colonnes & Layers

| Action régie | Adresse OSC | Exemple | Argument(s) | Comportement dans QStack |
| :--- | :--- | :--- | :--- | :--- |
| **Lancer une Cue précise** | `/cue/{{num}}/start` | `/cue/4/start` | *(aucun)* | Lance immédiatement la Cue portant le numéro `{{num}}` et avance le curseur Standby sur la Cue suivante. |
| **Déclencher une Colonne Dashboard** | `/column/{{index}}/trig` | `/column/2/trig` | *(aucun)* | Déclenche simultanément toutes les pistes/layers de la colonne `{{index}}` (numérotation à partir de `1` : `1` = Colonne 1). |
| **Opacité Maître d'un Layer** | `/layer/{{name}}/opacity` | `/layer/Layer_1/opacity` | `float` (`0.0` à `1.0` normalisé, ou `> 1` jusqu'à `100` en %) | Pilote en temps réel l'opacité du Layer ciblé (`1.0` = 100 %). Remplacez les espaces par `_` (ou utilisez simplement `/layer/1/opacity`, `/layer/2/opacity`, `/layer/3/opacity`). |
| **Ligne de commande distante** | `/qstack/cmd` | `/qstack/cmd` | `string` (ex. `"goto cue 10"`, `"macro 1"`, `"cue 2 thru 5 fade 2"`) | Exécute la chaîne dans le parseur de syntaxe pupitre lumière QStack (même protection **Show Lock** et retour visuel dans la barre de commande). |
| **Exécuter une Macro** | `/qstack/macro/{{num}}` *(alias `/macro/{{num}}`)* | `/qstack/macro/1` | *(aucun)* | Lance immédiatement la Macro numéro `{{num}}` du projet (séquence d'étapes avec délais `Wait` optionnels). |

---

## 4. Déclenchement du Cartouchier (« Cart »)

Les pads du Cartouchier sont numérotés de **`1` à `24`** (grille par défaut **3×4 = 12 pads**, de gauche à droite, ligne par ligne).

| Action régie | Adresse OSC | Exemple | Argument(s) | Comportement dans QStack |
| :--- | :--- | :--- | :--- | :--- |
| **Déclencher / Arrêter un Pad** | `/cart/{{num}}/trig` | `/cart/1/trig` | *(aucun)* | Lance le Pad `#{{num}}` en parallèle de la conduite (sans couper la Cue active ni déplacer GO). Un 2e envoi sur un pad actif l'arrête proprement. |
| **Arrêter tous les Pads Cart** | `/cart/stop` | `/cart/stop` | *(aucun)* | Arrête immédiatement tous les pads actifs du Cartouchier sans impacter la conduite principale. |

---

## 5. Vérification dans QStack

1. Ouvrez la **Console Log** (`F12`) ou activez la **Barre d'état technique** (*Affichage → Barre d'état technique*).
2. À chaque message OSC reçu par QStack :
   - La Console Log affiche `OSC IN <- /adresse ...`.
   - Dans la barre d'état technique, l'indicateur passe brièvement en vert **`OSC/Companion :{p} ● RX`**.
"""


def build_companion_mapping_example_json(port: int = DEFAULT_OSC_PORT) -> str:
    p = sanitize_osc_port(port)
    tpl = {
        "format": "qstack-companion-mapping-template",
        "version": "1.2",
        "companion_profile": COMPANION_PROFILE_FILENAME,
        "target": {
            "companion_module": "generic-osc",
            "default_ip_local": DEFAULT_OSC_HOST,
            "default_ip_lan_example": "192.168.1.50",
            "default_udp_port": p,
        },
        "notes": [
            f"Importez directement '{COMPANION_PROFILE_FILENAME}' dans Bitfocus Companion v3+ (Import / Export -> Import).",
            f"Port UDP actif par defaut dans QStack : {p}.",
            "Les commandes de transport, navigation, Cartouchier et Macros restent 100 % actives sous Show Lock (Ctrl+L) ; les commandes d'edition /qstack/cmd (fade, time, delay, copy, move, label, delete) sont bloquees sous Show Lock.",
        ],
        "pages": [
            {
                "page": 1,
                "name": "QStack Transport",
                "buttons": [
                    {"row": 0, "col": 0, "label": "GO", "bgcolor": "#22543D", "color": "#FFFFFF", "osc_path": "/go"},
                    {"row": 0, "col": 1, "label": "PAUSE", "bgcolor": "#92400E", "color": "#FFFFFF", "osc_path": "/pause"},
                    {"row": 0, "col": 2, "label": "STOP", "bgcolor": "#334155", "color": "#F1F5F9", "osc_path": "/stop"},
                    {"row": 0, "col": 3, "label": "NOIR VIDEO", "bgcolor": "#1F2937", "color": "#FEB2B2", "osc_path": "/blackout"},
                    {"row": 0, "col": 4, "label": "PANIC", "bgcolor": "#991B1B", "color": "#FFFFFF", "osc_path": "/panic"},
                    {"row": 1, "col": 0, "label": "CUE PREC.", "bgcolor": "#2B3A4E", "color": "#E2E8F0", "osc_path": "/previous"},
                    {"row": 1, "col": 1, "label": "CUE SUIV.", "bgcolor": "#2B3A4E", "color": "#E2E8F0", "osc_path": "/next"},
                    {"row": 1, "col": 2, "label": "GO BACK", "bgcolor": "#2A4365", "color": "#EBF8FF", "osc_path": "/goback"},
                    {"row": 1, "col": 3, "label": "STOP CART", "bgcolor": "#7C2D12", "color": "#FED7AA", "osc_path": "/cart/stop"},
                    {"row": 1, "col": 4, "label": "PAGE CART ->", "bgcolor": "#1E3A8A", "color": "#DBEAFE", "companion_internal": "set_page:2"},
                    {"row": 2, "col": 0, "label": "CART #1", "bgcolor": "#1F3A33", "color": "#A7F3D0", "osc_path": "/cart/1/trig"},
                    {"row": 2, "col": 1, "label": "CART #2", "bgcolor": "#1F3A33", "color": "#A7F3D0", "osc_path": "/cart/2/trig"},
                    {"row": 2, "col": 2, "label": "CART #3", "bgcolor": "#1E3A5F", "color": "#BAE6FD", "osc_path": "/cart/3/trig"},
                    {"row": 2, "col": 3, "label": "CART #4", "bgcolor": "#5F4322", "color": "#FDE68A", "osc_path": "/cart/4/trig"},
                    {"row": 2, "col": 4, "label": "CMD / MACROS ->", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "companion_internal": "set_page:3"},
                ],
            },
            {
                "page": 2,
                "name": "QStack Cart",
                "buttons": [
                    {"row": 0, "col": 0, "label": "PAD 1", "bgcolor": "#1F3A33", "color": "#A7F3D0", "osc_path": "/cart/1/trig"},
                    {"row": 0, "col": 1, "label": "PAD 2", "bgcolor": "#1F3A33", "color": "#A7F3D0", "osc_path": "/cart/2/trig"},
                    {"row": 0, "col": 2, "label": "PAD 3", "bgcolor": "#1F3A33", "color": "#A7F3D0", "osc_path": "/cart/3/trig"},
                    {"row": 0, "col": 3, "label": "PAD 4", "bgcolor": "#1E3A5F", "color": "#BAE6FD", "osc_path": "/cart/4/trig"},
                    {"row": 0, "col": 4, "label": "<- TRANSP.", "bgcolor": "#1E3A8A", "color": "#DBEAFE", "companion_internal": "set_page:1"},
                    {"row": 1, "col": 0, "label": "PAD 5", "bgcolor": "#1E3A5F", "color": "#BAE6FD", "osc_path": "/cart/5/trig"},
                    {"row": 1, "col": 1, "label": "PAD 6", "bgcolor": "#1E3A5F", "color": "#BAE6FD", "osc_path": "/cart/6/trig"},
                    {"row": 1, "col": 2, "label": "PAD 7", "bgcolor": "#5F4322", "color": "#FDE68A", "osc_path": "/cart/7/trig"},
                    {"row": 1, "col": 3, "label": "PAD 8", "bgcolor": "#5F4322", "color": "#FDE68A", "osc_path": "/cart/8/trig"},
                    {"row": 1, "col": 4, "label": "STOP CART", "bgcolor": "#7C2D12", "color": "#FED7AA", "osc_path": "/cart/stop"},
                    {"row": 2, "col": 0, "label": "PAD 9", "bgcolor": "#5F4322", "color": "#FDE68A", "osc_path": "/cart/9/trig"},
                    {"row": 2, "col": 1, "label": "PAD 10", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/cart/10/trig"},
                    {"row": 2, "col": 2, "label": "PAD 11", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/cart/11/trig"},
                    {"row": 2, "col": 3, "label": "PAD 12", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/cart/12/trig"},
                    {"row": 2, "col": 4, "label": "PANIC", "bgcolor": "#991B1B", "color": "#FFFFFF", "osc_path": "/panic"},
                ],
            },
            {
                "page": 3,
                "name": "QStack Commandes & Macros",
                "buttons": [
                    {"row": 0, "col": 0, "label": "GOTO CUE 1", "bgcolor": "#1E3A5F", "color": "#E0F2FE", "osc_path": "/qstack/cmd", "osc_string": "goto cue 1"},
                    {"row": 0, "col": 1, "label": "CUE 1 GO", "bgcolor": "#22543D", "color": "#F0FFF4", "osc_path": "/qstack/cmd", "osc_string": "goto cue 1 go"},
                    {"row": 0, "col": 2, "label": "GOTO CUE 5", "bgcolor": "#1E3A5F", "color": "#E0F2FE", "osc_path": "/qstack/cmd", "osc_string": "goto cue 5"},
                    {"row": 0, "col": 3, "label": "GOTO CUE 10", "bgcolor": "#1E3A5F", "color": "#E0F2FE", "osc_path": "/qstack/cmd", "osc_string": "goto cue 10"},
                    {"row": 0, "col": 4, "label": "<- TRANSP.", "bgcolor": "#1E3A8A", "color": "#DBEAFE", "companion_internal": "set_page:1"},
                    {"row": 1, "col": 0, "label": "CUE 10 GO", "bgcolor": "#22543D", "color": "#F0FFF4", "osc_path": "/qstack/cmd", "osc_string": "goto cue 10 go"},
                    {"row": 1, "col": 1, "label": "CUES 1-5 FADE 2s", "bgcolor": "#5F4322", "color": "#FEF3C7", "osc_path": "/qstack/cmd", "osc_string": "cue 1 thru 5 fade 2"},
                    {"row": 1, "col": 3, "label": "<- CART", "bgcolor": "#1E3A8A", "color": "#DBEAFE", "companion_internal": "set_page:2"},
                    {"row": 1, "col": 4, "label": "GO", "bgcolor": "#22543D", "color": "#FFFFFF", "osc_path": "/go"},
                    {"row": 2, "col": 0, "label": "MACRO #1", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/qstack/macro/1"},
                    {"row": 2, "col": 1, "label": "MACRO #2", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/qstack/macro/2"},
                    {"row": 2, "col": 2, "label": "MACRO #3", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/qstack/macro/3"},
                    {"row": 2, "col": 3, "label": "MACRO #4", "bgcolor": "#3B2D5C", "color": "#DDD6FE", "osc_path": "/qstack/macro/4"},
                    {"row": 2, "col": 4, "label": "PANIC", "bgcolor": "#991B1B", "color": "#FFFFFF", "osc_path": "/panic"},
                ],
            },
        ],
    }
    return json.dumps(tpl, indent=2, ensure_ascii=False) + "\n"


def build_companion_generator_script() -> str:
    """Retourne le code source du script CLI Extras/Companion/generate_companion_config.py."""
    return r'''# -*- coding: utf-8 -*-
"""
QStack v1.2 — Utilitaire CLI de génération du profil Bitfocus Companion (.companionconfig)
Appelle le générateur partagé `companion_profile.py` situé à la racine de QStack.

Usage :
    python generate_companion_config.py
    python generate_companion_config.py --host 192.168.1.50 --port 53000
    python generate_companion_config.py --output "C:\\Chemin\\MonProfil.companionconfig"
"""

import argparse
import os
import sys


def _import_companion_profile():
    here = os.path.dirname(os.path.abspath(__file__))
    qstack_root = os.path.normpath(os.path.join(here, "..", ".."))
    if qstack_root not in sys.path:
        sys.path.insert(0, qstack_root)
    import companion_profile  # type: ignore
    return companion_profile


def main() -> int:
    cp = _import_companion_profile()
    default_out = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        cp.COMPANION_PROFILE_FILENAME,
    )

    parser = argparse.ArgumentParser(
        description="Génère le profil Bitfocus Companion v3+ (.companionconfig) pour QStack."
    )
    parser.add_argument(
        "--host",
        default=cp.DEFAULT_OSC_HOST,
        help=f"Adresse IP cible du PC QStack (défaut : {cp.DEFAULT_OSC_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=cp.DEFAULT_OSC_PORT,
        help=f"Port UDP OSC actif dans QStack (défaut : {cp.DEFAULT_OSC_PORT})",
    )
    parser.add_argument(
        "--output",
        default=default_out,
        help=f"Chemin du fichier .companionconfig de sortie (défaut : {default_out})",
    )
    args = parser.parse_args()

    out_path = cp.write_companion_config_file(
        output_path=args.output,
        host=args.host,
        port=args.port,
    )
    print(f"Profil Bitfocus Companion généré : {out_path}")
    print(f"  -> Cible OSC : {cp.sanitize_osc_host(args.host)}:{cp.sanitize_osc_port(args.port)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def resolve_companion_extras_dir(base_dir: Optional[str] = None) -> str:
    """Résout le chemin vers Extras/Companion/ depuis le répertoire réel de QStack
    (fonctionne en exécution Python classique comme en binaire empaqueté PyInstaller)."""
    if base_dir:
        return os.path.normpath(os.path.join(os.path.abspath(base_dir), "Extras", "Companion"))

    candidates: List[str] = []
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates.append(os.path.join(exe_dir, "Extras", "Companion"))
        candidates.append(os.path.join(exe_dir, "_internal", "Extras", "Companion"))
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            candidates.append(os.path.join(meipass, "Extras", "Companion"))
    script_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(script_dir, "Extras", "Companion"))

    for cand in candidates:
        if os.path.isdir(cand):
            return os.path.normpath(cand)
    return os.path.normpath(candidates[0])


def ensure_companion_extras_dir(
    host: str = DEFAULT_OSC_HOST,
    port: int = DEFAULT_OSC_PORT,
    force_update_profile: bool = False,
    base_dir: Optional[str] = None,
) -> Tuple[str, List[str]]:
    """Garantit que Extras/Companion/ existe et contient tous les fichiers Companion à jour
    (profil .companionconfig, script generate_companion_config.py, guide et référence OSC).
    Retourne `(dossier_resolu, fichiers_ecrits)`."""
    primary_dir = resolve_companion_extras_dir(base_dir=base_dir)
    fallback_dir = os.path.normpath(
        os.path.join(os.path.expanduser("~"), "Documents", "QStack", "Extras", "Companion")
    )

    files_map: Dict[str, str] = {
        COMPANION_PROFILE_FILENAME: generate_companion_config_json(host=host, port=port),
        COMPANION_GENERATOR_FILENAME: build_companion_generator_script(),
        COMPANION_GUIDE_FILENAME: build_companion_guide_md(port=port),
        COMPANION_OSC_REF_FILENAME: build_companion_osc_reference_md(port=port),
        COMPANION_TEMPLATE_JSON_FILENAME: build_companion_mapping_example_json(port=port),
    }

    def _populate(target_dir: str) -> List[str]:
        os.makedirs(target_dir, exist_ok=True)
        written: List[str] = []
        for fname, content in files_map.items():
            fpath = os.path.join(target_dir, fname)
            must_write = (
                bool(force_update_profile)
                or (not os.path.isfile(fpath))
                or (os.path.getsize(fpath) == 0)
            )
            if must_write:
                with open(fpath, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(content)
                written.append(fname)
        return written

    try:
        regenerated = _populate(primary_dir)
        return primary_dir, regenerated
    except OSError:
        os.makedirs(fallback_dir, exist_ok=True)
        if os.path.isdir(primary_dir):
            for entry in os.listdir(primary_dir):
                src_p = os.path.join(primary_dir, entry)
                dst_p = os.path.join(fallback_dir, entry)
                if os.path.isfile(src_p) and not os.path.exists(dst_p):
                    try:
                        shutil.copy2(src_p, dst_p)
                    except OSError:
                        pass
        regenerated = _populate(fallback_dir)
        return fallback_dir, regenerated
