# QStack v1.2.2 — Régie Spectacle Hybride (QLab + Millumin)

**QStack** est une application de régie spectacle pour Windows combinant dans une seule interface la conduite linéaire séquentielle (**Cue List** façon QLab) et la matrice multi-couches (**Dashboard** façon Millumin), avec compositeur vidéo **OpenGL GPU**, mapping 4 coins, masques vectoriels Bézier & FX, Cartouchier parallèle, audio WASAPI et pilotage **OSC / Bitfocus Companion**, **Art-Net DMX** et **MIDI**.

---

## Fonctionnalités principales

- **Double vue synchronisée :** **Cue List** (`Ctrl+1`) et **Dashboard Multi-Layers** (`Ctrl+2`) partageant le même projet `.qst`.
- **Moteur Audio & Vidéo temps réel :** Audio polyphonique WASAPI (forme d'onde, Crop In/Out, courbes S-Curve/Linéaire), sortie vidéo OpenGL sans bordure avec mire de calibration HD, **Cues Fade** Audio &/ou Vidéo, **Notes de régie** intégrées.
- **Mini-lecteur dans « En cours » :** scrubbing fluide, Lecture/Pause, `-5 s / +5 s` et sélecteur de fin de lecture (*Boucle*, *Cue suivante*, *Freeze*).
- **Mapping 4 coins & Masques Vectoriels FX :** homographie projective 3×3, 5 cartes de coordonnées (Centre + 4 coins), mire unifiée de cadrage/calibration, masques globaux ou ciblés par Layer, mode Main (`Espace` + glisser), **Tracé libre**, **Arrondi Bézier**, duplication `Ctrl+D`, aimantation **Snap** avec repères visuels.
- **Ligne de commande, Keypad & Macros (style console lumière) :** barre de commande et clavier virtuel **Keypad** (`Ctrl+K`), syntaxe `goto / thru / fade / time / delay / copy / move / label / delete`, système de **Macros** multi-étapes (`Ctrl+M`, mode **Learn**, délais `Wait`, Cues Macro, pads Cart, OSC `/qstack/cmd` et `/qstack/macro/{num}`).
- **Cartouchier (« Cart ») :** pads parallèles (médias, Cues, Macros, OSC, Art-Net, Blackout, Undo) détachables en fenêtre flottante.
- **Sécurité spectacle :** mode **Show**, verrouillage **Show Lock (`Ctrl+L`)**, **Barre d'état technique** optionnelle (*Affichage → Barre d'état technique*), autosave automatique toutes les 5 min (rotation 20 copies), historique complet `Ctrl+Z / Ctrl+Y / Ctrl+H`, export autonome avec médias.
- **Contrôle externe hors ligne (LAN) :** **Bitfocus Companion / Stream Deck (OSC UDP 53000)**, **Art-Net DMX (UDP 6454)** et **MIDI Learn** natif Windows.

---

## Prérequis

- **Système :** Windows 10 ou Windows 11 (64 bits) avec carte graphique compatible OpenGL 3.3+.
- **Python :** Python **3.10**, **3.11** ou **3.12** installé avec `pip`.

---

## Installation & Lancement

1. Ouvrez un terminal (PowerShell ou Invite de commandes) dans le dossier `QStack` :

```powershell
# 1. Créer un environnement virtuel isolé
python -m venv .venv

# 2. Activer l'environnement virtuel (PowerShell)
.\.venv\Scripts\Activate.ps1
# (En Invite de commandes CMD : .venv\Scripts\activate.bat)

# 3. Installer les dépendances
pip install -r requirements.txt
```

2. Lancer QStack :

```powershell
python main.py
```

*(Vous pouvez aussi ouvrir directement un spectacle en passant son fichier `.qst` en argument : `python main.py "C:\Chemin\MonSpectacle.qst"`.)*

---

## Raccourcis essentiels

| Raccourci | Action |
| :--- | :--- |
| **`Espace`** | **GO** — Lancer la Cue sélectionnée et avancer sur la suivante |
| **`Échap`** *(1× / 2×)* | **PANIC** — 1 appui : Fade-Out doux 2 s ; 2 appuis rapides : Hard Cut immédiat |
| **`P`** | **PAUSE / REPRENDRE** — Mettre en pause ou reprendre les lectures actives |
| **`Retour arrière`** | **GO BACK** — Revenir et lancer la Cue précédente |
| **`↑` / `↓`** | Naviguer dans la Cue List sans déclencher |
| **`Entrée`** | Lancer la Cue sélectionnée (avance Standby si l'avancement automatique est actif) |
| **`Ctrl+L`** | **Mode Show Lock** — Verrouiller toute édition (GO, PAUSE, PANIC, Cart, Macros & OSC restent actifs) |
| **`Ctrl+G`** | **Go To Cue** — Aller rapidement à une Cue par numéro (Standby ou GO direct) |
| **`Ctrl+K`** | **Keypad pupitre lumière** — Ouvrir / Fermer le clavier virtuel détachable |
| **`Ctrl+M`** | **Éditeur de Macros** — Bibliothèque de Macros multi-étapes & mode Enregistrer (Learn) |
| **`Ctrl+Z` / `Ctrl+Y`** | Annuler / Rétablir la dernière modification |
| **`Ctrl+H`** | Ouvrir l'**Historique des actions** |
| **`Ctrl+D`** | Dupliquer la Surface (Mapping) ou le Masque sélectionné |
| **`F2` / Double-clic** | Renommer directement en ligne (Cue, Surface, Masque, Layer, Média Bin) |
| **`Suppr`** | Supprimer l'élément sélectionné (`Ctrl+Z` annule) |
| **`Ctrl+1` / `Ctrl+2`** | Basculer entre la vue **Cue List** et la vue **Dashboard** |
| **`F1`** | Ouvrir le **Manuel utilisateur intégré** (recherche par mot-clé) |
| **`F9` – `F12`** | Afficher / Masquer Sortie Vidéo, Live Layers, Inspecteur, Console Log |

---

## Intégration Bitfocus Companion & Stream Deck

QStack inclut un serveur OSC natif sur le port **UDP `53000`** compatible immédiatement avec le module **`Generic: OSC`** de Bitfocus Companion v3+ (transport GO / Pause / Stop / PANIC / Go Back, navigation, Blackout, Layers, pads du Cartouchier `/cart/1/trig` .. `/cart/24/trig`, ligne de commande `/qstack/cmd` et Macros `/qstack/macro/{num}`).

- **Profil prêt à importer (Bitfocus Companion v3+) :** [`Extras/Companion/QStack_Companion_Profile.companionconfig`](Extras/Companion/QStack_Companion_Profile.companionconfig) — importez-le dans Companion via **Import / Export → Import** (crée la connexion `QStack` + **3 pages** : Page 1 *QStack Transport*, Page 2 *QStack Cart* et Page 3 *QStack Commandes & Macros*).
- **Récupération directe depuis QStack (`F1`) :** ouvrez **Aide → Manuel utilisateur (`F1`) → Chapitre 8 (Bitfocus Companion & Stream Deck)** pour enregistrer le profil `.companionconfig` (pré-rempli avec votre port UDP actif), copier le JSON Companion dans le presse-papiers ou ouvrir directement `Extras/Companion/`.
- **Générateur CLI (IP/port personnalisé) :** [`Extras/Companion/generate_companion_config.py`](Extras/Companion/generate_companion_config.py) (`python Extras/Companion/generate_companion_config.py --host 192.168.1.50 --port 53000`).
- **Guide pas-à-pas :** [`Extras/Companion/GUIDE_COMPANION.md`](Extras/Companion/GUIDE_COMPANION.md)
- **Référence complète des commandes OSC :** [`Extras/Companion/QSTACK_OSC_REFERENCE.md`](Extras/Companion/QSTACK_OSC_REFERENCE.md)
- **Modèle synthétique du mappage (JSON) :** [`Extras/Companion/qstack_companion_mapping_example.json`](Extras/Companion/qstack_companion_mapping_example.json)

---

## Bonnes pratiques d'export & de tournée

1. **Toujours exporter un dossier autonome avant changement de machine :** utilisez **Fichier → Exporter le projet avec ses médias...**. QStack copie automatiquement tous les médias référencés (Cues, Dashboard, Cart, Fonds générés) dans un sous-dossier `Medias/` et écrit un fichier `.qst` aux chemins relatifs portables, sans interrompre votre session.
2. **Contrôle avant entrée public :** activez temporairement **Affichage → Barre d'état technique** pour vérifier `✓ Médias OK`, le FPS réel, le moteur Audio WASAPI et la réception OSC/Companion (`● RX`).
3. **Sécurisation en direct :** faites un `Ctrl+S`, passez en **Mode Show** et activez **Show Lock (`Ctrl+L`)**.
4. **Récupération rapide :** en cas d'erreur, utilisez `Ctrl+Z` / `Ctrl+H` ou **Fichier → Restaurer une sauvegarde automatique...** (sauvegarde auto toutes les 5 min, 20 copies conservées dans `Autosaves/`).

---

## Générer un package propre de diffusion (pour collègues)

Un script utilitaire sans dépendance externe permet de produire un dossier et une archive `.zip` propres dans `dist/`, en excluant automatiquement `.venv/`, `__pycache__/`, `settings.json`, les projets `.qst` de test, `Autosaves/` et les médias temporaires, tout en conservant `qstack_logo.png`, `Extras/Companion/` et l'ensemble des modules requis :

```powershell
python build_release_package.py
```

Options utiles :
- `python build_release_package.py --dry-run` : affiche la liste des fichiers qui seraient empaquetés sans rien écrire.
- `python build_release_package.py --out-dir C:\Partage\Releases` : choisit le dossier de sortie.
- `python build_release_package.py --no-zip` : génère uniquement le dossier propre sans archive `.zip`.
