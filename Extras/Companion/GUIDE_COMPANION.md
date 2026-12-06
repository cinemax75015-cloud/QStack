# Guide de connexion — Bitfocus Companion & Stream Deck → QStack

Ce guide explique étape par étape comment piloter **QStack** depuis **Bitfocus Companion** (v3.x / v4.x) et un **Elgato Stream Deck** (ou une tablette / navigateur Web via l'émulateur Companion) en quelques minutes, **100 % hors ligne** sur votre PC ou sur réseau local (LAN).

> **Astuce rapide :** vous pouvez aussi exporter directement `QStack_Companion_Profile.companionconfig` ou copier sa configuration JSON depuis QStack via **Aide → Manuel utilisateur (`F1`) → Chapitre 8 : Bitfocus Companion & Stream Deck**.

---

## Fichiers fournis dans `Extras/Companion/`

- **`QStack_Companion_Profile.companionconfig`** — profil standard Bitfocus Companion v3+ prêt à importer (connexion `Generic: OSC` nommée `QStack`, **3 pages** : Page 1 *QStack Transport*, Page 2 *QStack Cart* et Page 3 *QStack Commandes & Macros*).
- **`generate_companion_config.py`** — script utilitaire pour régénérer le profil `.companionconfig` avec une IP ou un port UDP personnalisé (`python generate_companion_config.py --host 192.168.1.50 --port 53000`).
- **`QSTACK_OSC_REFERENCE.md`** — fiche complète de toutes les adresses OSC entrantes acceptées par QStack.
- **`qstack_companion_mapping_example.json`** — vue synthétique lisible du mappage de boutons.

---

## Étape 1 — Vérifier le port OSC actif dans QStack

1. Lancez **QStack v1.2** et vérifiez le badge vert **`OSC : 53000 OK`** en haut à droite.
   - Par défaut, QStack écoute sur **toutes les interfaces réseau** (`0.0.0.0`, boucle locale + LAN) sur le port **UDP `53000`**.
   - Pour changer le port, cliquez sur le badge vert et saisissez le numéro de port souhaité.
2. Relevez l'adresse IP cible :
   - **Companion et QStack sur le MÊME PC :** conservez **`127.0.0.1`** (pré-configuré dans le profil).
   - **Companion sur un AUTRE PC / Raspberry Pi du réseau régie :** ouvrez `cmd` sur le PC QStack, exécutez `ipconfig` et notez son adresse **IPv4 locale** (ex. `192.168.1.50`).
3. *(Uniquement sur 2 machines en LAN)* : autorisez **UDP 53000** en entrée dans le Pare-feu Windows (profil *Réseau privé*) ou autorisez QStack / `python.exe`.

---

## Étape 2 — Importer le profil `.companionconfig` dans Bitfocus Companion

1. Ouvrez l'interface Web de Bitfocus Companion (`http://127.0.0.1:8000`).
2. Allez dans l'onglet **Import / Export** → cliquez sur **Import**.
3. Sélectionnez le fichier **`QStack_Companion_Profile.companionconfig`** (situé dans `Extras/Companion/` ou enregistré depuis le manuel `F1`).
4. Validez l'importation (**Import full configuration** ou sélection des 3 pages `QStack Transport`, `QStack Cart`, `QStack Commandes & Macros` et de la connexion `QStack`).
5. **Si Companion tourne sur un autre PC que QStack :**
   - Ouvrez l'onglet **Connections**, sélectionnez la connexion **`QStack`** (`generic-osc`).
   - Remplacez **Target IP** (`127.0.0.1`) par l'IP LAN du PC QStack (ex. `192.168.1.50`), vérifiez **Target Port = `53000`**, puis cliquez sur **Save**.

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
- **`/qstack/macro/{num}`** (alias `/macro/{num}`, action Companion **`Send message without arguments`**) : exécute immédiatement la **Macro** numéro `{num}` du projet QStack (séquence multi-étapes avec délais `Wait`, commandes, layers, mire, freeze, OSC/Art-Net/MIDI).
- Sous **Show Lock (`Ctrl+L`)**, toutes les commandes de transport, navigation, Cartouchier et Macros (`goto cue 10`, `macro 1`, `/qstack/macro/1`, `go`, `pause`, `stop`, `panic`, `blackout`) restent **100 % autorisées**, tandis que toute commande `/qstack/cmd` de modification ou suppression (`delete`, `time`, `fade`, `delay`, `copy`, `move`, `label`) est bloquée avec un message rouge explicite dans la barre de commande de QStack.

> Consultez [`QSTACK_OSC_REFERENCE.md`](QSTACK_OSC_REFERENCE.md) pour les commandes avancées supplémentaires (`/cue/{num}/start`, `/column/{index}/trig`, `/layer/{name}/opacity`, `/cart/13/trig`..`/cart/24/trig`).

---

## Étape 4 — Procédure de test avant spectacle (Check-list 2 minutes)

1. Dans QStack, activez **Affichage → Barre d'état technique (FPS / Audio / OSC-MIDI)** (ou ouvrez la Console Log via **`F12`**).
2. Appuyez sur **`CUE PRÉC.`** (`/previous`) et **`CUE SUIV.`** (`/next`) sur le Stream Deck :
   - Le curseur de sélection monte et descend dans la Cue List sans lancer de média.
   - La barre d'état technique clignote en vert **`OSC/Companion :53000 ● RX`**.
3. Testez **`GO`**, **`PAUSE`**, **`STOP`**, **`NOIR VIDÉO`** et **`PANIC`** (1 appui = fondu doux 2 s ; 2 appuis rapides = coupure nette).
4. Passez sur la page **`QStack Cart`**, déclenchez **`PAD 1`** puis **`STOP CART`** : le pad démarre et s'arrête sans couper la Cue principale.
5. Enclenchez **Show Lock (`Ctrl+L`)** dans QStack et vérifiez que le Stream Deck continue de piloter instantanément GO, PAUSE, STOP, PANIC et tous les pads Cart.
