# Référence des Commandes OSC — QStack v1.2

Ce document recense toutes les adresses OSC entrantes reconnues par le serveur OSC intégré de **QStack** (fichier source : `network_engine.py`, raccordé à `media_engine.py` et `main.py`).

---

## 1. Paramètres Réseau par défaut

| Protocole | Sens | Adresse / Interface | Port UDP par défaut | Modifiable ? |
| :--- | :--- | :--- | :--- | :--- |
| **OSC (Entrée QStack)** | Companion / Console → QStack | `0.0.0.0` (toutes interfaces LAN + `127.0.0.1`) | **`53000`** | Oui (clic sur le badge vert `OSC : 53000 OK` en haut à droite, ou dans le projet `.qst`) |
| **OSC (Sortie QStack)** | QStack → Console / Companion | IP cible configurée sur la Cue ou le Pad | `53000` (configurable) | Oui par Cue / Pad |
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
| **Lancer une Cue précise** | `/cue/{num}/start` | `/cue/4/start` | *(aucun)* | Lance immédiatement la Cue portant le numéro `{num}` et avance le curseur Standby sur la Cue suivante. |
| **Déclencher une Colonne Dashboard** | `/column/{index}/trig` | `/column/2/trig` | *(aucun)* | Déclenche simultanément toutes les pistes/layers de la colonne `{index}` (numérotation à partir de `1` : `1` = Colonne 1). |
| **Opacité Maître d'un Layer** | `/layer/{name}/opacity` | `/layer/Layer_1/opacity` | `float` (`0.0` à `1.0` normalisé, ou `> 1` jusqu'à `100` en %) | Pilote en temps réel l'opacité du Layer ciblé (`1.0` = 100 %). Remplacez les espaces par `_` (ou utilisez simplement `/layer/1/opacity`, `/layer/2/opacity`, `/layer/3/opacity`). |
| **Ligne de commande distante** | `/qstack/cmd` | `/qstack/cmd` | `string` (ex. `"goto cue 10"`, `"macro 1"`, `"cue 2 thru 5 fade 2"`) | Exécute la chaîne dans le parseur de syntaxe pupitre lumière QStack (même protection **Show Lock** et retour visuel dans la barre de commande). |
| **Exécuter une Macro** | `/qstack/macro/{num}` *(alias `/macro/{num}`)* | `/qstack/macro/1` | *(aucun)* | Lance immédiatement la Macro numéro `{num}` du projet (séquence d'étapes avec délais `Wait` optionnels). |

---

## 4. Déclenchement du Cartouchier (« Cart »)

Les pads du Cartouchier sont numérotés de **`1` à `24`** (grille par défaut **3×4 = 12 pads**, de gauche à droite, ligne par ligne).

| Action régie | Adresse OSC | Exemple | Argument(s) | Comportement dans QStack |
| :--- | :--- | :--- | :--- | :--- |
| **Déclencher / Arrêter un Pad** | `/cart/{num}/trig` | `/cart/1/trig` | *(aucun)* | Lance le Pad `#{num}` en parallèle de la conduite (sans couper la Cue active ni déplacer GO). Un 2e envoi sur un pad actif l'arrête proprement. |
| **Arrêter tous les Pads Cart** | `/cart/stop` | `/cart/stop` | *(aucun)* | Arrête immédiatement tous les pads actifs du Cartouchier sans impacter la conduite principale. |

---

## 5. Vérification dans QStack

1. Ouvrez la **Console Log** (`F12`) ou activez la **Barre d'état technique** (*Affichage → Barre d'état technique*).
2. À chaque message OSC reçu par QStack :
   - La Console Log affiche `OSC IN <- /adresse ...`.
   - Dans la barre d'état technique, l'indicateur passe brièvement en vert **`OSC/Companion :53000 ● RX`**.
