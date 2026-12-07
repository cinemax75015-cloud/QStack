# -*- coding: utf-8 -*-
"""
QStack v1.2.2 — Manuel Utilisateur Intégré & Fenêtre « À propos »
Documentation complète orientée régie spectacle (10 chapitres synchronisés avec le manuel web,
dont Démarrage mono/multi-écrans, Dashboard, Soft-Edge, Masques hors surface, Feedback OSC/MIDI
et la rubrique complète Bitfocus Companion & Stream Deck avec accès/export directs des fichiers Extras/Companion/),
recherche rapide par mot-clé avec surlignage instantané, sommaire cliquable et esthétique sombre pastel ardoise QStack.
"""

import html
import os
import re
from typing import Dict, List

from PyQt6.QtCore import Qt, QRectF, QSize, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from companion_profile import (
    COMPANION_PROFILE_FILENAME,
    DEFAULT_OSC_HOST,
    DEFAULT_OSC_PORT,
    ensure_companion_extras_dir,
    generate_companion_config_json,
    sanitize_osc_port,
    write_companion_config_file,
)
from line_icons import draw_qstack_logo_png, get_line_icon


# ==============================================================================
# FEUILLE DE STYLE HTML DU MANUEL (DARK PASTEL ARDOISE QSTACK)
# ==============================================================================
_MANUAL_CSS = """
<style>
  body {
    background-color: #1B1D23;
    color: #E2E8F0;
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 13px;
    line-height: 1.55;
    margin: 0;
    padding: 4px 8px;
  }
  h1 {
    color: #90CDF4;
    font-size: 20px;
    font-weight: 700;
    margin: 4px 0 12px 0;
    padding-bottom: 6px;
    border-bottom: 1px solid #2E3442;
  }
  h2 {
    color: #A7F3D0;
    font-size: 15px;
    font-weight: 700;
    margin: 18px 0 8px 0;
  }
  h3 {
    color: #DDD6FE;
    font-size: 13px;
    font-weight: 700;
    margin: 12px 0 5px 0;
  }
  p {
    margin: 6px 0 10px 0;
    color: #CBD5E1;
  }
  ul, ol {
    margin: 6px 0 12px 18px;
    padding: 0;
  }
  li {
    margin: 4px 0;
    color: #CBD5E1;
  }
  b, strong {
    color: #F8FAFC;
  }
  code {
    background-color: #2B2F3A;
    color: #90CDF4;
    padding: 1px 5px;
    border-radius: 4px;
    font-family: 'Consolas', 'Courier New', monospace;
    font-size: 12px;
  }
  kbd {
    background-color: #2A4365;
    color: #EBF8FF;
    padding: 1px 6px;
    border-radius: 4px;
    font-family: 'Consolas', 'Segoe UI', monospace;
    font-size: 11px;
    font-weight: 700;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 10px 0 14px 0;
    background-color: #23262F;
  }
  th {
    background-color: #2B2F3A;
    color: #90CDF4;
    text-align: left;
    padding: 7px 9px;
    border: 1px solid #333A48;
    font-size: 12px;
  }
  td {
    padding: 6px 9px;
    border: 1px solid #2E3442;
    color: #CBD5E1;
    font-size: 12px;
    vertical-align: top;
  }
  .tip {
    background-color: #1F322A;
    border-left: 4px solid #68D391;
    padding: 9px 12px;
    margin: 10px 0;
    color: #E6FFFA;
  }
  .warn {
    background-color: #362C1E;
    border-left: 4px solid #FBD38D;
    padding: 9px 12px;
    margin: 10px 0;
    color: #FEF3C7;
  }
  .danger {
    background-color: #3D2327;
    border-left: 4px solid #FEB2B2;
    padding: 9px 12px;
    margin: 10px 0;
    color: #FFF5F5;
  }
  .info {
    background-color: #223044;
    border-left: 4px solid #90CDF4;
    padding: 9px 12px;
    margin: 10px 0;
    color: #EBF8FF;
  }
  mark {
    background-color: #92400E;
    color: #FFFBEB;
    padding: 0 2px;
  }
  a {
    color: #90CDF4;
    text-decoration: underline;
    font-weight: 600;
  }
</style>
"""


# ==============================================================================
# CONTENU COMPLET DU MANUEL UTILISATEUR (10 CHAPITRES TERRAIN — SYNCHRONISÉ WEB)
# ==============================================================================
MANUAL_CHAPTERS: List[Dict[str, str]] = [
    {
        "id": "ch1",
        "short": "1. Démarrage, Écrans & Interface",
        "title": "Chapitre 1 — Démarrage, Écrans & Interface",
        "body": """
<h1>Chapitre 1 — Démarrage, Écrans &amp; Interface</h1>
<p><b>QStack</b> est un logiciel de régie spectacle hybride réunissant dans une seule interface la conduite séquentielle façon <b>QLab</b> (Cue List) et la matrice multi-couches façon <b>Millumin</b> (Dashboard), avec un moteur vidéo OpenGL GPU temps réel (multi-sorties, mapping 4 coins, Soft-Edge, masques vectoriels &amp; Bézier hors surface) et le pilotage OSC / Companion, Art-Net DMX et MIDI.</p>

<h2>1.1 Démarrage : Mono-écran, Multi-écrans &amp; Multi-sorties</h2>
<ul>
  <li><b>Configuration mono-écran (préparation / encodage) :</b> lorsqu'un seul écran est détecté (ou si l'écran cible de sortie est le même que celui de la fenêtre principale), QStack ouvre automatiquement la sortie vidéo en <b>mode fenêtré redimensionnable</b> afin de ne jamais bloquer l'accès au panneau de contrôle. Si vous forcez manuellement le plein écran (par double-clic sur la fenêtre de sortie ou via le menu), appuyez à tout moment sur <kbd>Échap</kbd> pour <b>quitter immédiatement le plein écran</b> et revenir à l'interface de régie.</li>
  <li><b>Configuration multi-écrans &amp; Multi-sorties :</b> sur un écran externe ou vidéoprojecteur dédié, la sortie vidéo s'affiche en plein écran sans bordure (DWM Windows 11 neutralisé pour éliminer toute bordure claire ou coin arrondi) et reste verrouillée sur <kbd>Échap</kbd> en spectacle pour éviter toute sortie accidentelle. Configurez jusqu'à <b>6 sorties vidéo indépendantes</b> dans <b>Sortie Vidéo → Nombre de sorties vidéo</b> et routez chaque Surface vers la sortie de votre choix.</li>
  <li><b>Espace secondaire ancrable (Écran 2) :</b> déplacez librement l'Inspecteur, Live Layers, Sortie Vidéo / Cart, Média Bin, Console Log et les fenêtres Preview sur un second moniteur de régie.</li>
</ul>

<h2>1.2 Volets latéraux repliables en tiroir</h2>
<ul>
  <li>Cliquez sur le chevron <kbd>◂</kbd> dans l'en-tête du <b>Média Bin</b> (à gauche) ou sur <kbd>▸</kbd> dans la barre de titre des panneaux de droite (<b>Sortie Vidéo | En cours &amp; Cart</b>, <b>Inspecteur Contextuel</b>, <b>Live Layers</b>) pour replier un volet en bandeau vertical cliquable et libérer un maximum d'espace pour la conduite centrale.</li>
  <li>Un simple clic sur le bandeau replié (ex. <code>▸ BIN</code>, <code>◂ Inspecteur</code>, <code>◂ Sortie Vidéo</code>) redéploie instantanément le panneau à sa largeur précédente.</li>
  <li>L'état replié/déplié et les largeurs des volets sont automatiquement mémorisés dans <code>settings.json</code>.</li>
</ul>

<h2>1.3 Vue d'ensemble des zones de travail</h2>
<table>
  <tr><th>Zone</th><th>Rôle en régie</th></tr>
  <tr><td><b>Barre de transport (Haut)</b></td><td>Boutons <b>GO</b> (vert sauge), <b>GO BACK</b>, <b>PAUSE</b> (ambre), <b>NOIR</b> (Blackout vidéo toggle), <b>PANIC</b> (corail), sélecteur de vue (<b>Cue List</b> / <b>Dashboard</b>), bascule <b>Édition / Show</b>, verrou <b>Show Lock (<kbd>Ctrl+L</kbd>)</b> et afficheurs Temps Passé / Temps Restant.</td></tr>
  <tr><td><b>Média Bin (Colonne gauche)</b></td><td>Chutier central de tous les fichiers audio, vidéo, images et fonds générés du projet (repliable en tiroir). Glissez-déposez directement un média vers la Cue List, le Dashboard ou le Cartouchier. Double-clic / <kbd>F2</kbd> pour renommer, <kbd>Suppr</kbd> pour retirer (<kbd>Ctrl+Z</kbd> annule).</td></tr>
  <tr><td><b>Conduite centrale (Cue List ou Dashboard)</b></td><td><b>Vue Cue List</b> (<kbd>Ctrl+1</kbd>) : conduite linéaire numérotée à colonnes personnalisables par projet avec aperçu des <b>notes de régie</b>. <b>Vue Dashboard</b> (<kbd>Ctrl+2</kbd>) : matrice colonnes × pistes (Layers vidéo, Audio Master, OSC/Art-Net/MIDI) avec continuité inter-colonnes.</td></tr>
  <tr><td><b>Barre « Sortie Vidéo » (Haut droite)</b></td><td>Sélecteur d'écran / vidéoprojecteur cible (jusqu'à 6 sorties) et accès 1 clic : <b>Preview externe OpenGL</b> (actif uniquement ouvert), <b>Mapping 4 coins &amp; Soft-Edge</b>, <b>Masques FX</b>, <b>Output On/Off</b> et <b>Mire de réglage complète</b>.</td></tr>
  <tr><td><b>Onglets [ En cours | Cart ] (Droite)</b></td><td><b>En cours</b> : liste en direct des Cues actives + <b>mini-lecteur de transport</b> (curseur de scrubbing, Lecture/Pause, <code>-5 s / +5 s</code> et choix de fin de lecture : <i>Boucle</i>, <i>Cue suivante</i> ou <i>Freeze</i>). <b>Cart</b> : Cartouchier de pads instantanés parallèles réordonnables par glisser-déposer (détachable en fenêtre flottante ou sur Écran 2).</td></tr>
  <tr><td><b>Inspecteur Contextuel (4 onglets)</b></td><td>Réglages détaillés de la Cue sélectionnée répartis en 4 onglets : <b>Général</b> (dont paramètres <b>Fade</b> et <b>Note de régie</b>), <b>Audio</b> (volume dB, Trim individuel, forme d'onde, Crop In/Out), <b>Vidéo</b> (Layer, Surface, Blend Mode, réglages locaux) et <b>OSC / DMX / MIDI</b>.</td></tr>
</table>

<h2>1.4 Mode Édition, Mode Show &amp; Show Lock (<kbd>Ctrl+L</kbd>)</h2>
<ul>
  <li><b>Mode Édition :</b> toutes les barres de création (ajout rapide de Cues, édition du Cartouchier, Inspecteur) sont accessibles pour préparer, encoder et ajuster le spectacle.</li>
  <li><b>Mode Show :</b> épure l'interface pour le direct (masque la barre d'ajout de Cues et le Média Bin, passe le Cartouchier en déclenchement direct).</li>
  <li><b>Mode Show Lock (<kbd>Ctrl+L</kbd> ou bouton <code>🔒 Lock</code> en haut) :</b>
    <ul>
      <li><b>Actions bloquées sous Show Lock :</b> glisser-déposer et suppression (<kbd>Suppr</kbd>) dans la Cue List, le Dashboard et le Cartouchier, édition des champs de l'Inspecteur (passés en lecture seule), ajout/modification de Cues, édition Mapping/Masques/Média Bin, <kbd>Ctrl+Z</kbd> et commandes d'édition <code>/qstack/cmd</code>.</li>
      <li><b>Actions 100 % opérationnelles :</b> <b>GO / Espace</b>, <b>GO BACK</b>, <b>PAUSE</b>, <b>Stop / PANIC</b>, <b>Noir Vidéo</b>, les faders des <b>Live Layers</b>, le <b>mini-lecteur</b>, le déclenchement des pads du <b>Cartouchier</b>, la réception <b>OSC / Companion / MIDI</b> et le déverrouillage via le bouton <code>Lock</code> (<kbd>Ctrl+L</kbd>).</li>
    </ul>
  </li>
</ul>

<h2>1.5 Barre d'état technique optionnelle &amp; Mises à jour</h2>
<p>Activez ou masquez à la volée la barre technique en bas de fenêtre via <b>Affichage → Barre d'état technique (FPS / Audio / OSC-MIDI)</b> ou <b>Paramètres → Interface</b>. Masquée par défaut pour garder l'écran sobre, elle affiche en temps réel :</p>
<ul>
  <li><b>Vidéo (FPS réel) :</b> fréquence réelle du compositeur OpenGL (Output / Preview / Veille) ;</li>
  <li><b>Moteur Audio :</b> état réel du moteur WASAPI (Prêt, Actif avec nombre de flux, Pause) ;</li>
  <li><b>OSC / Companion &amp; MIDI :</b> port UDP actif (clignote en vert <code>● RX</code> à chaque commande reçue) et périphérique MIDI connecté ;</li>
  <li><b>Autosave :</b> heure de la dernière sauvegarde automatique réussie ;</li>
  <li><b>Alerte Médias Offline :</b> badge vert <code>✓ Médias OK</code> ou alerte rouge cliquable ouvrant directement le Média Bin si un fichier est introuvable.</li>
</ul>
<p><b>Mises à jour :</b> QStack peut vérifier discrètement les nouvelles versions publiées sur GitHub Releases (et lancer directement l'installateur Windows) via <b>Aide → Vérifier les mises à jour...</b>. Hors connexion en salle, l'application reste 100 % silencieuse et autonome.</p>

<div class="tip">
  <b>Astuce régie :</b> utilisez les <b>Mémoires d'Interface</b> (menu <b>Affichage → Mémoires d'Interface</b>) pour basculer instantanément entre Création, Répétition, Spectacle Live, Calage Mapping ou Régie 2 Écrans. Les docks peuvent aussi être affichés/masqués via <kbd>F9</kbd> à <kbd>F12</kbd>.
</div>
""",
    },
    {
        "id": "ch2",
        "short": "2. Projets .qst, Autosave & Export",
        "title": "Chapitre 2 — Projets .qst, Sauvegarde automatique & Export",
        "body": """
<h1>Chapitre 2 — Projets <code>.qst</code>, Sauvegarde automatique &amp; Export</h1>

<h2>2.1 Format de fichier <code>.qst</code></h2>
<p>Un projet QStack est enregistré dans un fichier <code>.qst</code> (structure JSON UTF-8 écrite de façon atomique pour éviter toute corruption en cas de coupure). Il contient la <b>Cue List</b> (incluant sa configuration personnalisée de colonnes), le <b>Dashboard Multi-Layers</b>, le <b>Cartouchier</b> (et l'ordre exact des pads), le <b>Média Bin</b>, les <b>Surfaces de Mapping 4 coins &amp; Soft-Edge</b>, les <b>Layers</b>, les <b>Masques FX</b> (y compris leurs coordonnées étendues hors surface), les <b>Macros</b> et le <b>Planificateur horaire</b>. Les anciens fichiers <code>.json</code> restent 100 % compatibles à l'ouverture.</p>

<h2>2.2 Dossier de sauvegarde centralisé (Paramètres)</h2>
<p>Pour éviter l'éparpillement des fichiers sur le PC de régie, configurez un dossier unique dans <b>Paramètres → Conduite &amp; Réseau → Dossier des projets / sauvegardes</b> (par défaut <code>Documents/QStack/Projets</code>). Tous les nouveaux projets et boîtes d'enregistrement s'y ouvrent automatiquement.</p>

<h2>2.3 Sauvegarde automatique (5 min, rotation à 20 fichiers)</h2>
<ul>
  <li>Toutes les <b>5 minutes</b> (configurable), si le projet a été modifié (indicateur <code>*</code> dans la barre de titre), QStack enregistre automatiquement une copie horodatée (ex. <code>MonSpectacle_20261205_215500.qst</code>) dans le sous-dossier <code>Autosaves/</code>.</li>
  <li>Une rotation automatique conserve les <b>20 sauvegardes les plus récentes</b> et supprime les plus anciennes pour ne pas saturer le disque.</li>
  <li>En cas de fausse manœuvre, ouvrez <b>Fichier → Restaurer une sauvegarde automatique...</b> pour recharger l'une des 20 copies sans écraser votre fichier principal avant votre confirmation via <kbd>Ctrl+S</kbd>.</li>
</ul>

<h2>2.4 Historique des actions (<kbd>Ctrl+Z</kbd> / <kbd>Ctrl+Y</kbd> / <kbd>Ctrl+H</kbd>)</h2>
<p>Toutes les modifications de conduite, de mapping, de layers, de masques et du Cartouchier sont annulables et rétablissables via le menu <b>Édition</b> (<kbd>Ctrl+Z</kbd>, <kbd>Ctrl+Y</kbd> / <kbd>Ctrl+Maj+Z</kbd>). L'entrée <b>Édition → Historique des actions...</b> (<kbd>Ctrl+H</kbd>) affiche la chronologie complète et permet de revenir directement à une étape précise (aussi assignable sur un pad du Cartouchier).</p>

<h2>2.5 Export autonome avec médias (changement de machine / tournée)</h2>
<p>Avant de partir en tournée ou de transférer un spectacle à un collègue, utilisez <b>Fichier → Exporter le projet avec ses médias...</b> :</p>
<ol>
  <li>QStack inventorie tous les médias référencés (Cues, cellules Multi-Layers, Cartouchier, Média Bin et fonds générés) et signale clairement les éventuels fichiers <b>Offline</b> sans bloquer l'export.</li>
  <li>Tous les fichiers existants sont copiés dans un sous-dossier <code>Medias/</code> (les doublons de noms sont renommés automatiquement).</li>
  <li>Un fichier <code>.qst</code> autonome aux chemins relatifs portables (<code>Medias/...</code>) est créé, tandis que votre projet ouvert et votre lecture en cours restent totalement intacts.</li>
</ol>

<div class="info">
  <b>Bonne pratique :</b> faites toujours un <b>Export autonome avec médias</b> avant le départ en salle afin que le spectacle puisse être ouvert instantanément sur un PC de secours.
</div>
""",
    },
    {
        "id": "ch3",
        "short": "3. Inspecteur, Média Bin & Fonds",
        "title": "Chapitre 3 — Inspecteur Contextuel, Média Bin & Générateur de fonds",
        "body": """
<h1>Chapitre 3 — Inspecteur Contextuel, Média Bin &amp; Générateur de fonds</h1>

<h2>3.1 Importer et organiser vos médias (Média Bin)</h2>
<ul>
  <li>Cliquez sur le gros bouton <b>+</b> dans l'en-tête du Média Bin (ou glissez-déposez des fichiers depuis l'Explorateur) pour importer vos fichiers Audio (<code>.wav</code>, <code>.mp3</code>, <code>.flac</code>, <code>.ogg</code>...), Vidéo (<code>.mp4</code>, <code>.mov</code>, <code>.mkv</code>, <code>.webm</code>...) et Images (<code>.png</code> avec transparence alpha, <code>.jpg</code>, <code>.webp</code>...).</li>
  <li>Filtrez le Bin par type (Tous, Vidéo, Image, Audio) via les icônes de filtre.</li>
  <li><b>Détection Offline &amp; Re-link :</b> un fichier déplacé ou renommé apparaît en ambre <code>[OFFLINE]</code>. Un clic droit permet de re-linker un fichier précis ou de lancer un <b>Re-link automatique depuis un dossier</b> qui met à jour d'un coup toutes les Cues, cellules Dashboard et pads Cartouchier associés.</li>
</ul>

<h2>3.2 Générateur de fonds visuels intégré (style Millumin)</h2>
<p>Cliquez sur le bouton <b>Dégradé / Palette</b> (à côté du <b>+</b> dans le Média Bin, ou via clic droit → <i>Générer un fond...</i>) pour ouvrir le générateur avec aperçu 16:9 temps réel :</p>
<ul>
  <li><b>Résolution :</b> <code>1920×1080</code> (Full HD), <code>3840×2160</code> (4K UHD), <code>2560×1440</code> ou <code>1280×720</code>.</li>
  <li><b>Préréglages 1 clic :</b> Noir <code>#000000</code>, Blanc <code>#FFFFFF</code>, Bleu Cyclo, Nuit Cyclo, Halo Scène, Ambre Soir.</li>
  <li><b>Remplissage :</b> couleur unie ou dégradé multi-couleurs à <b>2 ou 3 stops</b> (avec bouton d'inversion <code>⇄</code>).</li>
  <li><b>Géométries :</b> Linéaire (raccourcis <code>↓ ↑ → ↘ ↗</code> + angle libre 0°–359°), Radial (cercle depuis le centre), Carré, Losange, Triangle et Cône (balayage angulaire).</li>
  <li><b>Effets &amp; Textures :</b> curseurs <b>Vignettage doux</b>, <b>Grain / Bruit subtil</b> (évite le banding vidéo) et <b>Trame / Grille fine</b>.</li>
</ul>
<p>À la validation, le PNG haute définition est enregistré dans le sous-dossier <code>Fonds/</code> du projet (résolu automatiquement à l'ouverture du <code>.qst</code>) et sélectionné dans le Média Bin, prêt à être glissé partout.</p>

<h2>3.3 Bouton rapide « Cue Fond / Noir »</h2>
<p>Dans la barre d'ajout de Cues en bas (juste après l'icône Image), le bouton <b>Fond / Noir</b> (carré plein) insère immédiatement une Cue Image pointant vers un fond noir <code>#000000</code> en mode de fusion <b>Normal</b> avec un fondu d'entrée doux (1,5 s par défaut ou la durée configurée dans les Paramètres). Idéal pour intercaler un fondu au noir propre entre deux tableaux vidéo sans couper l'audio.</p>

<h2>3.4 Inspecteur Contextuel (4 onglets)</h2>
<ol>
  <li><b>Général :</b> identité (numéro, nom, type), fichier média, durée, Pré-wait / Post-wait, action suivante (<i>Stop</i>, <i>Auto-Continue</i>, <i>Follow</i>), réglages de <b>Cue Fade</b> / <b>Macro</b> et <b>Note de régie</b>.</li>
  <li><b>Audio :</b> volume principal en dB (<code>-60</code> à <code>+6 dB</code>), <b>Trim individuel (dB)</b>, forme d'onde interactive, découpe <b>Crop In / Out</b>, Fade-In / Fade-Out, courbes S-Curve / Linéaire et sélection du périphérique de sortie audio.</li>
  <li><b>Vidéo :</b> Layer cible, Surface de projection, <b>Blend Mode</b> (<i>Normal, Add, Multiply, Screen</i>), opacité, boucle, <i>Hold Last Frame</i> et <b>réglages locaux du média</b> (position, échelle, rotation, luminosité, contraste, saturation).</li>
  <li><b>OSC / DMX / MIDI :</b> liste dynamique d'envois réseau multi-protocoles (OSC UDP, Art-Net DMX, MIDI Out) déclenchés simultanément avec la Cue, avec bouton de test direct.</li>
</ol>
""",
    },
    {
        "id": "ch4",
        "short": "4. Cue List & Types de Cues",
        "title": "Chapitre 4 — Cue List (Conduite séquentielle) & Types de Cues",
        "body": """
<h1>Chapitre 4 — Cue List (Conduite séquentielle — <kbd>Ctrl+1</kbd>) &amp; Types de Cues</h1>
<p>La Cue List organise votre spectacle étape par étape, avec numérotation automatique, chapitres colorés et suivi temps réel.</p>

<h2>4.1 Colonnes par défaut &amp; personnalisation par projet <code>.qst</code></h2>
<p>À la création d'un nouveau projet, QStack affiche les <b>6 colonnes essentielles</b> (+ la fine colonne verrouillée de repère couleur de chapitre tout à gauche) : <b>Cue</b>, <b>Nom</b>, <b>Type</b>, <b>Durée (Passé | Restant)</b>, <b>Action</b> et <b>Statut</b>.</p>
<ul>
  <li>Cliquez sur le bouton <code>…</code> (en haut à droite du tableau) ou faites un <b>clic droit sur l'en-tête</b> pour afficher ou masquer les colonnes optionnelles : <b>Cible / Fichier</b>, <b>Pré-attente</b>, <b>Post-attente</b> et <b>Note de régie</b>.</li>
  <li>Vous pouvez librement <b>réordonner</b> et <b>redimensionner</b> les colonnes : toute votre configuration est sauvegardée directement dans le fichier <code>.qst</code> du projet.</li>
</ul>

<h2>4.2 Transport &amp; exécution en direct</h2>
<table>
  <tr><th>Commande</th><th>Raccourci</th><th>Effet en régie</th></tr>
  <tr><td><b>GO</b></td><td><kbd>Espace</kbd></td><td>Lance la Cue sélectionnée et avance automatiquement le curseur sur la suivante. (Désactivé automatiquement lorsqu'un champ texte est en cours de saisie.)</td></tr>
  <tr><td><b>GO BACK</b></td><td><kbd>Retour arrière</kbd></td><td>Revient sur la Cue précédente et la déclenche.</td></tr>
  <tr><td><b>PAUSE / REPRENDRE</b></td><td><kbd>P</kbd></td><td>Met en pause ou reprend simultanément les lectures audio/vidéo actives.</td></tr>
  <tr><td><b>Lancer sélection</b></td><td><kbd>Entrée</kbd></td><td>Lance immédiatement la Cue sélectionnée (et avance le curseur Standby sur la Cue jouable suivante si l'avancement automatique est actif ; même comportement au double-clic).</td></tr>
  <tr><td><b>Navigation libre</b></td><td><kbd>↑</kbd> / <kbd>↓</kbd></td><td>Déplace le curseur de sélection dans la conduite <b>sans déclencher</b> de Cue.</td></tr>
  <tr><td><b>Échap (Mono-écran plein écran)</b></td><td><kbd>Échap</kbd></td><td>Si la sortie vidéo est en plein écran sur le même écran que la régie, <b>quitte immédiatement le plein écran</b> pour rendre la main.</td></tr>
  <tr><td><b>PANIC (1 appui / 2 appuis)</b></td><td><kbd>Échap</kbd> × 1 / × 2</td><td>1 appui : <b>Fade-Out général doux</b> (2 s) sur tous les lecteurs audio, vidéo et pads du Cartouchier. 2 appuis rapides (&lt; 450 ms) : <b>Hard Cut immédiat</b>.</td></tr>
</table>

<h2>4.3 Les types de Cues</h2>
<table>
  <tr><th>Type</th><th>Usage principal</th></tr>
  <tr><td><b>Audio</b></td><td>Lecture polyphonique WASAPI avec gain en dB (<code>-60</code> à <code>+6 dB</code>), <b>Trim individuel</b>, forme d'onde interactive, découpe <b>Crop In / Out</b> et courbes <b>S-Curve</b> ou <b>Linéaire</b>.</td></tr>
  <tr><td><b>Vidéo / Image</b></td><td>Rendu OpenGL GPU sur Layer / Surface 4 coins, boucle (<i>Loop</i>), maintien dernière image (<i>Hold Last Frame</i>), transparence alpha PNG et fondus entrée/sortie. Une Image de durée <code>0.00 s</code> reste affichée avec chrono montant jusqu'à la Cue suivante.</td></tr>
  <tr><td><b>Fade</b></td><td>Fondu progressif de <b>volume audio (dB)</b>, d'<b>opacité vidéo (0–100 %)</b> et/ou de <b>canal DMX Art-Net</b> sur une Cue cible sans couper la lecture (option <i>« Arrêter le média cible en fin de fondu »</i> disponible).</td></tr>
  <tr><td><b>Wait / Chapitre</b></td><td>Temporisation régie pure (<i>Wait</i>) ou séparateur visuel d'acte coloré (<i>Chapitre</i>, automatiquement ignoré au GO).</td></tr>
  <tr><td><b>OSC / Art-Net / MIDI</b></td><td>Envoi simultané de commandes réseau multi-protocoles (<b>OSC UDP</b>, <b>Art-Net DMX</b>, <b>MIDI Out</b>).</td></tr>
  <tr><td><b>Macro</b></td><td>Déclenche une séquence multi-étapes horodatée avec délais <code>Wait</code> non bloquants (compatible Pré-wait, Follow et GO).</td></tr>
</table>

<h2>4.4 Notes de régie, Édition directe &amp; Enchaînements</h2>
<ul>
  <li><b>Notes de régie :</b> renseignez un repère de jeu, une entrée comédien ou une consigne dans la section <b>📝 NOTE DE RÉGIE</b> de l'Inspecteur Général (ou via <b>Clic droit sur la Cue → 📝 Modifier la note de régie...</b>). Un aperçu discret en italique ambre s'affiche sous le nom de la Cue, le texte complet apparaît en infobulle, et le champ <b>Filtrer...</b> recherche aussi dans vos notes.</li>
  <li><b>Interactions rapides :</b> double-cliquez sur le nom d'une Cue (ou <kbd>F2</kbd>) pour la renommer en ligne ; appuyez sur <kbd>Suppr</kbd> pour supprimer (<kbd>Ctrl+Z</kbd> restaure).</li>
  <li><b>Pré-attente &amp; Actions suivantes :</b> <code>Stop</code> (attend le prochain GO), <code>Auto-Continue</code> (lance la suivante simultanément), <code>Follow</code> (lance la suivante après durée + Post-wait).</li>
  <li><b>Réorganisation en direct :</b> déplacer une Cue par glisser-déposer met à jour les numéros et les cibles de Fade <b>sans couper la lecture en cours ni le Cartouchier</b>.</li>
</ul>

<div class="danger">
  <b>Noir Régie (Blackout) :</b> le bouton <b>NOIR</b> fonctionne en <b>mode Toggle</b> (cliquer une fois coupe la vidéo au noir ; cliquer à nouveau retire le noir forcé et réaffiche immédiatement les calques actifs).
</div>
""",
    },
    {
        "id": "ch_dashboard",
        "short": "5. Dashboard Multi-Layers",
        "title": "Chapitre 5 — Dashboard Multi-Layers (Matrice)",
        "body": """
<h1>Chapitre 5 — Dashboard Multi-Layers (Matrice — <kbd>Ctrl+2</kbd>)</h1>
<p>Le <b>Dashboard</b> présente votre spectacle sous forme de matrice synchronisée avec la Cue List : vos <b>Cues en colonnes</b> et vos <b>pistes en lignes</b> (Layers vidéo de haut en bas = du premier plan au fond, suivis par <b>Audio Master</b> et <b>OSC / Art-Net / MIDI</b>).</p>

<h2>5.1 Sélection vs Déclenchement strict</h2>
<ul>
  <li><b>Simple clic (Préparation) :</b> un simple clic sur l'en-tête de colonne (mis en évidence en <b>jaune ambré</b>) ou sur une cellule <b>sélectionne et prépare</b> la colonne dans l'Inspecteur <b>sans lancer la lecture</b>.</li>
  <li><b>Déclenchement live :</b> pour lancer la colonne, faites un <b>double-clic</b> sur l'en-tête ou sur une cellule, cliquez sur le bouton <b>GO</b> ou appuyez sur <kbd>Espace</kbd>.</li>
</ul>

<h2>5.2 Lecture continue (Continuité Millumin)</h2>
<ul>
  <li>Étirez la poignée droite ou gauche d'un bloc média sur plusieurs colonnes (ou cliquez sur le bouton <b>Continuité</b>) afin qu'un média vidéo, image ou audio <b>poursuive sa lecture sans aucune coupure</b> lors du passage aux colonnes suivantes.</li>
  <li>Les réglages de fondu croisé entre colonnes du Dashboard sont sauvegardés dans le fichier projet <code>.qst</code>.</li>
</ul>

<h2>5.3 Défilement horizontal complet, Zoom &amp; Verrouillage de pistes</h2>
<ul>
  <li><b>Défilement horizontal complet :</b> utilisez la <b>barre de défilement horizontale dédiée</b> en bas de la grille, la combinaison <kbd>Maj</kbd> + Molette, le défilement horizontal du pavé tactile ou la molette directement sur la bande d'en-tête des colonnes pour atteindre librement jusqu'à la toute dernière colonne même lorsque les panneaux latéraux sont ouverts.</li>
  <li><b>Zoom &amp; hauteur des lignes :</b> <kbd>Ctrl</kbd> + Molette ajuste l'échelle globale de la matrice, et <kbd>Alt</kbd> + Molette ajuste la hauteur des lignes.</li>
  <li><b>Verrouillage individuel de piste :</b> cliquez sur le cadenas (<code>🔒</code>) dans l'en-tête d'une piste (Layer vidéo, Audio ou Réseau) pour empêcher toute modification accidentelle de cette ligne.</li>
</ul>

<div class="tip">
  <b>Double vue synchronisée :</b> toute modification effectuée dans le Dashboard (ajout de média, renommage, ordre des Layers, continuité) se reflète immédiatement dans la <b>Cue List (<kbd>Ctrl+1</kbd>)</b> et réciproquement.
</div>
""",
    },
    {
        "id": "ch5",
        "short": "6. Cartouchier & Live Layers",
        "title": "Chapitre 6 — Cartouchier (Cart) & Pile Live Layers",
        "body": """
<h1>Chapitre 6 — Cartouchier (« Cart ») &amp; Pile Live Layers</h1>

<h2>6.1 Cartouchier parallèle (« Cart »)</h2>
<p>Accessible dans l'onglet <code>[ En cours | Cart ]</code> à droite (et détachable en fenêtre flottante ou sur <b>Écran 2</b>), le Cartouchier permet de déclencher des sons, jingles, effets visuels, Macros, commandes réseau ou actions système <b>en parallèle total</b> de la conduite principale.</p>
<ul>
  <li><b>Configurer un Pad :</b> cliquez sur une case vide (<code>+</code>) en mode Édition ou faites <b>Clic droit → Configurer le pad</b>, ou glissez directement un fichier média (ou une Macro depuis l'Éditeur de Macros) sur une case.</li>
  <li><b>Actions disponibles :</b>
    <ul>
      <li><b>Média parallèle</b> (Audio, Vidéo ou Image sur le Layer de votre choix, avec volume dB et option Boucle) ;</li>
      <li><b>Cue du spectacle</b> (déclenche une Cue précise sans déplacer la conduite) ;</li>
      <li><b>Macro du projet</b> (badge <code>MACRO #N</code>, exécution parallèle non bloquante) ;</li>
      <li><b>Commande OSC</b> ou <b>Valeur Art-Net DMX</b> ;</li>
      <li><b>Noir Régie (Blackout)</b>, <b>Annuler (Ctrl+Z)</b> ou <b>Ouvrir l'Historique des actions</b>.</li>
    </ul>
  </li>
  <li>Personnalisez le libellé, la couleur pastel, un <b>raccourci clavier</b> dédié (ex. <kbd>F5</kbd>, <kbd>Alt+1</kbd>) et une <b>note MIDI</b>.</li>
</ul>

<h2>6.2 Glisser-déposer libre &amp; Utilisation en direct</h2>
<ul>
  <li><b>Déplacer ou permuter des pads :</b> faites <b>glisser un pad existant vers une autre case</b> — sur une case vide pour le déplacer, ou sur une case occupée pour <b>permuter deux pads</b>. La disposition complète est sauvegardée dans le fichier <code>.qst</code>.</li>
  <li><b>Contrôle direct :</b> cliquez sur un pad actif pour le relancer ou l'arrêter proprement (avec libération immédiate des ressources audio/vidéo et barre de progression intégrée). Le bouton <b>Stop Cart</b> (et <kbd>Échap</kbd> PANIC) stoppe tous les pads actifs.</li>
  <li><b>Fenêtre flottante / 2ᵉ écran :</b> cliquez sur l'icône de détachement dans l'angle supérieur de l'onglet Cart pour ouvrir le Cartouchier en fenêtre indépendante redimensionnable.</li>
</ul>

<h2>6.3 Pile Live Layers</h2>
<ul>
  <li>Affiche tous les calques vidéo dans l'<b>ordre exact de compositing</b> (<b>Haut = 1er plan</b>, <b>Bas = fond</b>).</li>
  <li>Pour chaque Layer : œil de visibilité, cadenas de verrouillage, boutons <b>↑ / ↓</b> de réorganisation Z-order, sélection de la <b>Surface cible</b>, mode de fusion (<i>Normal, Add, Multiply, Screen</i>), <b>fader d'opacité en direct</b> et <b>vumètre d'activité</b>.</li>
  <li>Les faders d'opacité des Live Layers restent <b>100 % actifs même sous Show Lock (<kbd>Ctrl+L</kbd>)</b> et peuvent être pilotés par OSC (<code>/layer/{name}/opacity</code>) ou MIDI avec retour d'état temps réel.</li>
</ul>
""",
    },
    {
        "id": "ch6",
        "short": "7. Mapping, Mires, Soft-Edge & Masques",
        "title": "Chapitre 7 — Mapping 4 coins, Mires, Soft-Edge & Masques hors surface",
        "body": """
<h1>Chapitre 7 — Mapping 4 coins, Mires, Soft-Edge &amp; Masques hors surface</h1>

<h2>7.1 Barre « Sortie Vidéo », Multi-sorties &amp; Mire de réglage complète</h2>
<p>La colonne de droite embarque une barre compacte <b>Sortie Vidéo</b> qui évite tout double rendu GPU inutile :</p>
<ul>
  <li><b>Multi-sorties vidéo (jusqu'à 6) :</b> sélectionnez l'écran / vidéoprojecteur cible (avec sa résolution physique réelle) ou configurez plusieurs sorties indépendantes via <b>Sortie Vidéo → Nombre de sorties vidéo</b>, puis routez chaque Surface vers la sortie voulue.</li>
  <li><b>Œil (Preview externe) :</b> ouvre/ferme une fenêtre de prévisualisation OpenGL flottante (le rendu Preview ne consomme du GPU que lorsqu'elle est ouverte).</li>
  <li><b>Output (Écran) :</b> active/désactive la sortie vidéo OpenGL sans bordure ni coins arrondis (DWM Windows 11 neutralisé). Double-clic sur l'Output pour basculer Plein Écran ↔ Fenêtré (en mono-écran, ouverture fenêtrée automatique + sortie plein écran par <kbd>Échap</kbd>).</li>
  <li><b>Mire de réglage complète QStack :</b> affiche la mire HD unifiée (grille géométrique carrée 80×80, cercle central avec <b>logo QStack</b>, diagonales, barres de colorimétrie <b>SMPTE/EBU</b>, échelle de luminosité / niveaux de gris) avec cartouche dynamique de la <b>résolution réelle de sortie</b> (ex. <code>Écran 2 — 1920 × 1080</code>).</li>
</ul>

<h2>7.2 Ordre d'empilement des Layers (Z-order) &amp; Transparence</h2>
<ul>
  <li>L'ordre est identique partout (Dashboard, Live Layers, Inspecteur Vidéo et rendu OpenGL) : le Layer tout en haut est le <b>1er plan / Dessus</b>, celui tout en bas est le <b>Fond / Dessous</b>.</li>
  <li>Les images PNG transparentes (ex. logos) et les opacités calque × surface sont compositées en transparence alpha exacte.</li>
  <li><b>Avertissement d'occlusion :</b> si une Surface ou un Layer est placé sous un calque supérieur opaque plein écran (mode <code>Normal</code> à 95–100 %), un avertissement ambre discret vous prévient dans l'Inspecteur Vidéo, Live Layers et l'Éditeur de Mapping.</li>
</ul>

<h2>7.3 Éditeur de Mapping 4 coins (Homographie 3×3)</h2>
<p>Chaque Layer pointe vers une <b>Surface de projection</b>. Dans la liste des Surfaces : <b>double-clic / <kbd>F2</kbd></b> pour renommer en ligne, <b><kbd>Ctrl+D</kbd></b> (ou clic droit) pour dupliquer avec un léger décalage, et <b><kbd>Suppr</kbd></b> pour supprimer (annulable par <kbd>Ctrl+Z</kbd> directement depuis la fenêtre Mapping).</p>
<table>
  <tr><th>Geste / Contrôle</th><th>Action géométrique</th></tr>
  <tr><td><b>4 poignées carrées vertes (Coins)</b></td><td>Déformation 4 coins (Corner Pin / Keystone) calculée par homographie projective 3×3 sur GPU sans cassure diagonale.</td></tr>
  <tr><td><b>Poignée centrale bleue (✥) ou intérieur</b></td><td>Déplacement global des 4 coins ensemble sans altérer la perspective. Sur une petite surface, les poignées secondaires s'effacent automatiquement (LOD) pour faciliter la prise.</td></tr>
  <tr><td><b>Mode Main (<kbd>Espace</kbd> + glisser ou molette) &amp; Flèches</b></td><td>Déplace toute la Surface depuis n'importe où sur le canevas. Les touches <b>Flèches</b> déplacent finement de <b>1 px</b> (<kbd>Maj</kbd> + Flèches = <b>10 px</b>).</td></tr>
  <tr><td><b>Centre X / Y global (barre inférieure)</b></td><td>Positionne directement le centre de la Surface au pixel près en déplaçant les 4 coins simultanément.</td></tr>
  <tr><td><b>Molette souris</b> ou <b><kbd>Alt</kbd> + coin vert</b> ou champ <b>Échelle %</b></td><td><b>Zoom proportionnel global</b> autour du centre (ex. bouton <b>50%</b> pour réduire immédiatement un logo plein écran ; <kbd>Maj</kbd> + Molette pour pas fin).</td></tr>
  <tr><td><b>4 poignées losanges bleues (Milieux des côtés)</b></td><td>Étire ou compresse un seul côté (Haut, Bas, Gauche, Droite) selon sa normale.</td></tr>
  <tr><td><b>Mode <code>⏢ Trapèze</code></b> (bouton ou <kbd>Alt</kbd>/<kbd>Maj</kbd> + losange milieu)</td><td>Déplace symétriquement les 2 coins adjacents en sens opposé pour former un <b>trapèze régulier</b> instantané.</td></tr>
  <tr><td><b>Poignée circulaire violette (↻)</b> ou champ <b>Rotation °</b></td><td>Pivotement global des 4 coins autour du barycentre (<kbd>Maj</kbd> = pas de 5°, boutons <code>↺ -90°</code> / <code>↻ +90°</code>).</td></tr>
  <tr><td><b>Ratio d'origine</b>, <b>⌖ Centrer</b> &amp; <b>Réinitialiser</b></td><td><b>Ratio d'origine</b> remet la forme en rectangle droit au ratio natif du média sans changer sa position ni son échelle ; <b>Centrer</b> recentre la forme ; <b>Réinitialiser</b> remet en plein cadre 100 %.</td></tr>
  <tr><td><b>🧲 Snap (Aimantation &amp; Repères)</b></td><td>Active le magnétisme vers les bords, le centre du canevas et les autres Surfaces avec guides pointillés en direct (maintenez <kbd>Ctrl</kbd> en glissant pour suspendre temporairement l'aimantation).</td></tr>
</table>

<h2>7.4 Soft-Edge par Surface (fusion multi-projecteurs)</h2>
<ul>
  <li>Réglez indépendamment la largeur d'adoucissement des <b>4 bords (Gauche, Droite, Haut, Bas)</b> de <b>0 % à 50 %</b> ainsi que la <b>courbe Gamma (0.5 à 4.0)</b> directement sur GPU dans l'Éditeur de Mapping.</li>
  <li>Le Soft-Edge s'applique sur tous les médias, les masques et la mire de réglage pour obtenir un recouvrement homogène et invisible entre vidéoprojecteurs.</li>
</ul>

<h2>7.5 Masques vectoriels, Courbes Bézier, FX &amp; Placement libre hors surface</h2>
<ul>
  <li><b>Formes &amp; Tracé libre :</b> créez des masques <b>Triangle</b>, <b>Rectangle</b>, <b>Polygone libre (N points)</b>, <b>Cercle / Ellipse</b> ou cliquez sur <b>✏ Tracé libre</b> pour dessiner point par point sur le canevas (<kbd>Entrée</kbd> valide la forme, <kbd>Retour arrière</kbd> retire le dernier point, <kbd>Échap</kbd> annule).</li>
  <li><b>Arrondi Bézier &amp; Shade / Feather :</b> le curseur <b>Arrondi (Bézier)</b> adoucit les angles par courbes de Bézier quadratiques ; <b>Shade / Feather</b> adoucit les bords par champ de distance signée (SDF) en temps réel sur GPU.</li>
  <li><b>3 modes GPU + ciblage par Layers :</b> <b>Découpe noire (Soustractif)</b>, <b>Cache coloré (Additif)</b> ou <b>Effet Localisé FX</b> (Flou, Luminosité, Contraste, Saturation, Teinte uniquement dans la zone masquée), en surcouche globale ou ciblé sur des Layers précis.</li>
  <li><b>Placement libre hors surface :</b> les sommets, points de tracé libre, cercles et poignées peuvent être placés et déplacés <b>en dehors de la surface de projection</b> (plage étendue <code>[-0.75, +1.75]</code>). Un contour pointillé discret indique en permanence les limites exactes <code>[0..1]</code> de la surface. Cette liberté permet notamment d'amener un masque adouci jusqu'au bord de l'écran sans dégradé indésirable sur les côtés extérieurs ; toutes les coordonnées étendues sont conservées dans les fichiers <code>.qst</code>.</li>
  <li><b>Édition directe &amp; Aimantation :</b> double-clic sur un segment pour ajouter un sommet, clic droit sur un sommet pour le supprimer ; glisser l'intérieur (ou <kbd>Espace</kbd>+glisser / Flèches 1 px / <kbd>Maj</kbd>+Flèches 10 px), poignée de rotation (↻), molette pour l'échelle, <kbd>F2</kbd> renommer, <kbd>Ctrl+D</kbd> dupliquer, <kbd>Suppr</kbd> supprimer, <b>🧲 Snap</b> (<kbd>Ctrl</kbd> suspend).</li>
</ul>
""",
    },
    {
        "id": "ch7",
        "short": "8. OSC, Art-Net, MIDI & Feedback",
        "title": "Chapitre 8 — OSC, Art-Net DMX, MIDI & Retour d'état événementiel",
        "body": """
<h1>Chapitre 8 — OSC, Art-Net DMX, MIDI &amp; Retour d'état événementiel</h1>
<p>QStack fonctionne <b>100 % hors ligne sur réseau local (LAN)</b> pour communiquer avec vos consoles lumière (ETC Eos, GrandMA, Chamsys MagicQ), consoles son, contrôleurs MIDI USB et <b>Bitfocus Companion / Stream Deck</b>. Les commandes de transport, navigation, Cartouchier et Macros restent <b>100 % actives en mode Show Lock (<kbd>Ctrl+L</kbd>)</b> ; seules les commandes d'édition envoyées sur <code>/qstack/cmd</code> sont bloquées sous Show Lock.</p>

<div class="info">
  <b>Piloter QStack avec Bitfocus Companion &amp; Stream Deck :</b> consultez la rubrique dédiée <a href="qstack://chapter/ch_companion">Chapitre 9 — Bitfocus Companion &amp; Stream Deck</a> (procédure complète en 4 étapes, tableau des adresses OSC et accès/export direct des fichiers prêts à l'emploi).
</div>

<h2>8.1 Serveur OSC entrant (UDP 53000)</h2>
<p>Le serveur OSC intégré écoute sur toutes les interfaces réseau (<code>0.0.0.0</code>, port <b>UDP 53000</b> par défaut — modifiable en cliquant sur le badge vert <code>OSC : 53000 OK</code> en haut à droite). Toutes les commandes de transport (<code>/go</code>, <code>/pause</code>, <code>/panic</code>, <code>/stop</code>, <code>/goback</code>, <code>/previous</code>, <code>/next</code>, <code>/blackout</code>), de Cues/Dashboard (<code>/cue/{num}/start</code>, <code>/column/{index}/trig</code>, <code>/layer/{name}/opacity</code>), de Cartouchier (<code>/cart/{num}/trig</code>, <code>/cart/stop</code>), de ligne de commande distante (<code>/qstack/cmd</code>) et de Macros (<code>/qstack/macro/{num}</code> / <code>/macro/{num}</code>) sont détaillées dans le <a href="qstack://chapter/ch_companion">Chapitre 9</a>.</p>

<h2>8.2 Envoi OSC, Art-Net DMX &amp; MIDI Out (Piloter la lumière / le son depuis QStack)</h2>
<ul>
  <li><b>OSC sortant :</b> dans l'onglet <b>OSC / DMX / MIDI</b> de l'Inspecteur (liste dynamique d'envois multi-protocoles) ou sur un pad Cart, renseignez l'IP cible, le port UDP et l'adresse OSC (ex. <code>/eos/cue/12/fire</code>). Le bouton <b>▶</b> permet de tester l'envoi immédiatement.</li>
  <li><b>Art-Net DMX (UDP 6454) :</b> QStack génère nativement des trames <b>Art-Net OpDMX (0x5000)</b> sur l'IP cible (ou broadcast LAN) avec choix de l'<b>Univers</b> (<code>0–15</code>), du <b>Canal (1–512)</b> et de la <b>Valeur (0–255)</b>. Activez <i>Fondu DMX progressif</i> sur une Cue Fade pour interpoler en douceur un circuit lumière.</li>
  <li><b>MIDI Out :</b> envoyez des messages MIDI (Note On, CC, Program Change) vers un périphérique matériel ou virtuel directement au déclenchement d'une Cue ou d'une Macro.</li>
</ul>

<h2>8.3 Contrôle MIDI natif Windows (MIDI Learn)</h2>
<p>Ouvrez <b>Contrôle MIDI → Studio de Paramétrage MIDI...</b> pour connecter n'importe quel contrôleur USB-MIDI (via <code>winmm.dll</code>, sans pilote supplémentaire) :</p>
<ol>
  <li>Sélectionnez votre contrôleur dans la liste et cliquez sur <b>Connecter</b>.</li>
  <li>Cliquez sur <b>MIDI Learn</b> en face d'une action (GO, GO BACK, Pause, PANIC, Blackout, Sélection ±, Fader Volume, Fader Opacité, Fader Fade-Out) puis appuyez sur la touche ou bougez le fader du contrôleur.</li>
  <li>Chaque pad du Cartouchier peut également recevoir sa propre note MIDI dans sa fenêtre de configuration.</li>
</ol>

<h2>8.4 Retour d'état événementiel OSC &amp; MIDI (Feedback Companion / nanoKONTROL)</h2>
<p>Activez le retour d'état dans <b>Paramètres → Réseau &amp; Feedback</b> (IP + port UDP cible pour OSC, port de sortie et canal pour MIDI). Les messages ne sont émis qu'à chaque <b>changement réel d'état</b> (zéro polling lourd) :</p>
<table>
  <tr><th>Adresse OSC sortante</th><th>Contenu envoyé</th></tr>
  <tr><td><code>/qstack/cue/active</code></td><td>Numéro et nom de la Cue actuellement active</td></tr>
  <tr><td><code>/qstack/cue/next</code></td><td>Numéro et nom de la prochaine Cue en Standby</td></tr>
  <tr><td><code>/qstack/state/playing</code></td><td>État lecture en cours (<code>0</code> / <code>1</code>)</td></tr>
  <tr><td><code>/qstack/state/paused</code></td><td>État Pause actif (<code>0</code> / <code>1</code>)</td></tr>
  <tr><td><code>/qstack/state/blackout</code></td><td>État Noir Vidéo actif (<code>0</code> / <code>1</code>)</td></tr>
  <tr><td><code>/qstack/state/locked</code></td><td>État <b>Show Lock</b> actif (<code>0</code> / <code>1</code>)</td></tr>
  <tr><td><code>/qstack/time/remaining</code></td><td>Temps restant de la Cue active (arrondi à la seconde)</td></tr>
  <tr><td><code>/qstack/layer/{index}/opacity</code></td><td>Opacité temps réel des Live Layers</td></tr>
</table>
<ul>
  <li><b>Retour MIDI :</b> mise à jour automatique des LEDs (<code>Note On / Off</code>) pour les états Lecture, Pause, Blackout et Show Lock, ainsi que des <code>CC</code> retour pour les faders motorisés / contrôleurs type Korg nanoKONTROL.</li>
</ul>
""",
    },
    {
        "id": "ch_companion",
        "short": "9. Bitfocus Companion & Stream Deck",
        "title": "Chapitre 9 — Bitfocus Companion & Stream Deck",
        "body": """
<h1>Chapitre 9 — Bitfocus Companion &amp; Stream Deck</h1>
<p>Pilotez <b>QStack</b> depuis <b>Bitfocus Companion</b> (v3.x / v4.x) et un <b>Elgato Stream Deck</b> (ou une tablette / navigateur Web via l'émulateur Companion) en quelques clics, <b>100 % hors ligne</b> sur le même PC ou sur réseau local régie.</p>

<div class="info">
  <b>Profil Bitfocus Companion prêt à importer (<code>QStack_Companion_Profile.companionconfig</code>) :</b><br>
  <a href="qstack://save-companion-profile">Enregistrer le profil .companionconfig...</a> &nbsp;•&nbsp;
  <a href="qstack://copy-companion-json">Copier le JSON Companion</a> &nbsp;•&nbsp;
  <a href="qstack://open-companion">Ouvrir le dossier Extras/Companion</a><br>
  Ces trois actions sont également disponibles en permanence dans la barre d'actions Companion en bas de cette fenêtre et intègrent automatiquement le <b>port UDP actif</b> de QStack.
</div>

<h2>Étape 1 — Côté QStack : vérifier le port OSC actif</h2>
<ol>
  <li>Vérifiez la présence du badge vert <b><code>OSC : 53000 OK</code></b> en haut à droite de QStack.</li>
  <li>Le serveur OSC intégré écoute sur <b>toutes les interfaces réseau</b> (<code>0.0.0.0</code>, boucle locale + LAN) sur le port <b>UDP 53000</b> par défaut. Pour le changer, cliquez sur ce badge vert et saisissez votre port.</li>
  <li>Relevez l'adresse IP cible :
    <ul>
      <li><b>Companion sur le même PC que QStack :</b> conservez <code>127.0.0.1</code> (déjà pré-configuré dans le profil <code>.companionconfig</code>).</li>
      <li><b>Companion sur un autre PC ou Raspberry Pi du réseau régie :</b> ouvrez <code>cmd</code> sur le PC QStack, exécutez <code>ipconfig</code> et notez son adresse <b>IPv4 locale</b> (ex. <code>192.168.1.50</code>).</li>
    </ul>
  </li>
</ol>
<div class="tip">
  <b>Sécurité spectacle &amp; Feedback :</b> toutes les commandes OSC de transport, navigation, Cartouchier et Macros restent <b>100 % actives en mode Show Lock (<kbd>Ctrl+L</kbd>)</b> ; seules les commandes de modification/suppression envoyées sur <code>/qstack/cmd</code> sont bloquées sous Show Lock. Pour recevoir le retour d'état en direct sur vos boutons Companion (Cue active, Pause, Blackout, Show Lock, temps restant), activez <b>Paramètres → Réseau &amp; Feedback</b> (voir <a href="qstack://chapter/ch7">Chapitre 8.4</a>).
</div>

<h2>Étape 2 — Importer le profil dans Bitfocus Companion (v3+)</h2>
<ol>
  <li>Exportez le profil via le bouton <b>Enregistrer le profil .companionconfig...</b> ci-dessous (ou utilisez directement <code>Extras/Companion/QStack_Companion_Profile.companionconfig</code>).</li>
  <li>Ouvrez l'interface Web de Bitfocus Companion (<code>http://127.0.0.1:8000</code>).</li>
  <li>Ouvrez l'onglet <b>Import / Export</b> → cliquez sur <b>Import</b> → sélectionnez <b><code>QStack_Companion_Profile.companionconfig</code></b>.</li>
  <li>Validez l'importation : Companion crée automatiquement la connexion <b><code>QStack</code></b> (<code>generic-osc</code> sur <code>127.0.0.1:53000</code>) ainsi que les <b>trois pages</b> de boutons reliées entre elles :
    <ul>
      <li><b>Page 1 — <code>QStack Transport</code> :</b> <b>GO</b> (vert), <b>PAUSE</b> (ambre), <b>STOP</b> (ardoise), <b>NOIR VIDÉO</b>, <b>PANIC</b> (rouge), <b>CUE PRÉC.</b>, <b>CUE SUIV.</b>, <b>GO BACK</b>, <b>STOP CART</b>, accès rapide <b>CART #1–#4</b> et bascules <b>PAGE CART ➔</b> (Page 2) et <b>CMD / MACROS ➔</b> (Page 3).</li>
      <li><b>Page 2 — <code>QStack Cart</code> :</b> <b>PAD 1 à PAD 12</b> (grille Cartouchier 3×4), retour <b>⬅ TRANSP.</b> (Page 1), <b>STOP CART</b> et <b>PANIC</b>.</li>
      <li><b>Page 3 — <code>QStack Commandes &amp; Macros</code> :</b> raccourcis de syntaxe <code>/qstack/cmd</code> (<code>goto cue 1/5/10</code>, <code>fade</code>), déclencheurs <b>MACRO #1 à #4</b> (<code>/qstack/macro/1..4</code>), retours <b>⬅ TRANSP.</b> / <b>⬅ CART</b>, <b>GO</b> et <b>PANIC</b>.</li>
    </ul>
  </li>
  <li><b>Si Companion tourne sur un autre PC que QStack :</b> allez dans l'onglet <b>Connections</b> → sélectionnez <b><code>QStack</code></b> → remplacez <b>Target IP</b> (<code>127.0.0.1</code>) par l'IP LAN du PC QStack (ex. <code>192.168.1.50</code>), vérifiez <b>Target Port</b> (<code>53000</code>) puis cliquez sur <b>Save</b>.</li>
</ol>

<h2>Étape 3 — Tableau récapitulatif exact des adresses OSC (Transport, Cart, Commandes &amp; Macros)</h2>
<p>Le dossier <b><code>Extras/Companion/</code></b> regroupe également <code>generate_companion_config.py</code> (script CLI avec options <code>--host</code> / <code>--port</code>), <code>GUIDE_COMPANION.md</code>, <code>QSTACK_OSC_REFERENCE.md</code> et <code>qstack_companion_mapping_example.json</code>. Toutes les adresses OSC reconnues par QStack :</p>
<table>
  <tr><th>Action régie</th><th>Adresse OSC</th><th>Alias</th><th>Paramètre</th><th>Effet dans QStack</th></tr>
  <tr><td><b>GO</b></td><td><code>/go</code></td><td>—</td><td><i>(aucun)</i></td><td>Lance la Cue sélectionnée et avance sur la suivante (ou reprend si en Pause).</td></tr>
  <tr><td><b>PAUSE / REPRENDRE</b></td><td><code>/pause</code></td><td>—</td><td><i>(aucun)</i></td><td>Met en pause ou reprend simultanément les lectures audio et vidéo actives.</td></tr>
  <tr><td><b>STOP ALL</b></td><td><code>/stop</code></td><td>—</td><td><i>(aucun)</i></td><td>Coupure immédiate (<b>Hard Cut direct</b>) de toutes les Cues et pads Cartouchier.</td></tr>
  <tr><td><b>PANIC</b></td><td><code>/panic</code></td><td>—</td><td><i>(aucun)</i></td><td>1er appui : <b>Fade-Out doux (2 s)</b> ; 2e appui rapide (&lt; 450 ms) : <b>Hard Cut immédiat</b>.</td></tr>
  <tr><td><b>Cue précédente (Sélection)</b></td><td><code>/previous</code></td><td><code>/select/previous</code></td><td><i>(aucun)</i></td><td>Déplace le curseur sur la Cue précédente <b>sans la lancer</b>.</td></tr>
  <tr><td><b>Cue suivante (Sélection)</b></td><td><code>/next</code></td><td><code>/select/next</code></td><td><i>(aucun)</i></td><td>Déplace le curseur sur la Cue suivante <b>sans la lancer</b>.</td></tr>
  <tr><td><b>GO BACK</b></td><td><code>/goback</code></td><td><code>/cue/previous</code></td><td><i>(aucun)</i></td><td>Arrête la Cue en cours, recule sur la Cue précédente et la déclenche.</td></tr>
  <tr><td><b>Noir Vidéo (Blackout)</b></td><td><code>/blackout</code></td><td>—</td><td><i>(aucun)</i> ou <code>0</code> / <code>1</code></td><td>Sans argument : bascule ON/OFF ; <code>1</code> = Noir ON ; <code>0</code> = Noir OFF.</td></tr>
  <tr><td><b>Pad Cartouchier #1–#12</b> <i>(jusqu'à #24)</i></td><td><code>/cart/{num}/trig</code></td><td>—</td><td><i>(aucun)</i></td><td>Déclenche (ou arrête si actif) le pad Cartouchier <code>#{num}</code> (ex. <code>/cart/1/trig</code> .. <code>/cart/12/trig</code>).</td></tr>
  <tr><td><b>Arrêt global Cart</b></td><td><code>/cart/stop</code></td><td>—</td><td><i>(aucun)</i></td><td>Arrête tous les pads actifs du Cartouchier sans couper la conduite principale.</td></tr>
  <tr><td><b>Cue directe</b></td><td><code>/cue/{num}/start</code></td><td>—</td><td><i>(aucun)</i></td><td>Lance directement la Cue numéro <code>{num}</code> (ex. <code>/cue/4/start</code>) et avance Standby sur <code>N+1</code>.</td></tr>
  <tr><td><b>Colonne Dashboard</b></td><td><code>/column/{index}/trig</code></td><td>—</td><td><i>(aucun)</i></td><td>Déclenche la colonne <code>{index}</code> du Dashboard (à partir de <code>1</code>, ex. <code>/column/1/trig</code>).</td></tr>
  <tr><td><b>Opacité d'un Layer</b></td><td><code>/layer/{name}/opacity</code></td><td>—</td><td><code>float</code> (<code>0.0–1.0</code> normalisé ou <code>&gt;1–100</code> en %)</td><td>Pilote l'opacité maître d'un Layer (action Companion <i>Send float</i>, <code>1.0</code> = 100 %, ex. <code>/layer/1/opacity</code>).</td></tr>
  <tr><td><b>Ligne de commande distante</b></td><td><code>/qstack/cmd</code></td><td>—</td><td><code>string</code> (ex. <code>goto cue 10</code>, <code>macro 1</code>)</td><td>Exécute une commande de syntaxe pupitre lumière (action Companion <i>Send string</i>) avec protection <b>Show Lock</b> et retour visuel.</td></tr>
  <tr><td><b>Exécuter une Macro</b></td><td><code>/qstack/macro/{num}</code></td><td><code>/macro/{num}</code></td><td><i>(aucun)</i></td><td>Lance immédiatement la <b>Macro #{num}</b> du projet (ex. <code>/qstack/macro/1</code>) avec délais <code>Wait</code> non bloquants.</td></tr>
</table>

<h2>Étape 4 — Procédure de test avant spectacle &amp; bonnes pratiques réseau</h2>
<ol>
  <li><b>Activer le retour visuel dans QStack :</b> cochez <b>Affichage → Barre d'état technique (FPS / Audio / OSC-MIDI)</b> et/ou ouvrez la <b>Console Log (<kbd>F12</kbd>)</b>.</li>
  <li><b>Vérifier la réception :</b> appuyez sur <b>CUE PRÉC.</b> (<code>/previous</code>) et <b>CUE SUIV.</b> (<code>/next</code>) sur le Stream Deck : la sélection bouge dans QStack, la Console Log affiche <code>OSC IN &lt;- /previous</code> et le voyant de la barre technique clignote en vert <b><code>OSC/Companion :53000 ● RX</code></b>.</li>
  <li><b>Tester les commandes critiques :</b> validez <b>GO</b>, <b>PAUSE</b>, <b>STOP</b>, <b>NOIR VIDÉO</b> et <b>PANIC</b> (1× fondu, 2× coupure nette), puis passez en Page 2 (<b>QStack Cart</b>) et validez <b>PAD 1</b> + <b>STOP CART</b>.</li>
  <li><b>Tester sous Show Lock :</b> enclenchez <b>Show Lock (<kbd>Ctrl+L</kbd>)</b> et confirmez que le Stream Deck continue de piloter QStack instantanément.</li>
</ol>
<div class="warn">
  <b>Bonnes pratiques réseau en régie (2 machines sur LAN) :</b>
  <ul>
    <li><b>Pare-feu Windows :</b> autorisez le trafic entrant sur le port <b>UDP 53000</b> (profil <i>Réseau privé</i>) ou autorisez QStack / <code>python.exe</code> dans le Pare-feu Windows Defender.</li>
    <li><b>Adresse IP fixe :</b> attribuez une <b>IPv4 statique</b> (ou un bail DHCP réservé sur votre switch/routeur régie) au PC QStack afin que l'IP saisie dans Companion ne change jamais.</li>
    <li><b>Liaison filaire :</b> privilégiez un câble <b>Ethernet</b> (ou <code>127.0.0.1</code> si Companion tourne sur le même PC) et désactivez la mise en veille des cartes réseau Windows.</li>
  </ul>
</div>
""",
    },
    {
        "id": "ch8",
        "short": "10. Commandes, Macros & Raccourcis",
        "title": "Chapitre 10 — Commandes, Macros, Raccourcis & Dépannage",
        "body": """
<h1>Chapitre 10 — Commandes, Macros, Raccourcis clavier &amp; Dépannage</h1>

<h2>10.1 Tableau complet des raccourcis clavier</h2>
<table>
  <tr><th>Raccourci</th><th>Action</th></tr>
  <tr><td><kbd>Espace</kbd></td><td><b>GO</b> — Lancer la Cue / Colonne sélectionnée et avancer sur la suivante</td></tr>
  <tr><td><kbd>Retour arrière</kbd></td><td><b>GO BACK</b> — Revenir et lancer la Cue précédente</td></tr>
  <tr><td><kbd>P</kbd></td><td><b>PAUSE / REPRENDRE</b> — Mettre en pause ou reprendre les lectures actives</td></tr>
  <tr><td><kbd>Échap</kbd> (1× / 2×)</td><td>En mono-écran plein écran : <b>quitte le plein écran</b>. Sinon <b>PANIC</b> — 1 appui : Fade-Out doux 2 s ; 2 appuis rapides : Hard Cut immédiat</td></tr>
  <tr><td><kbd>↑</kbd> / <kbd>↓</kbd></td><td>Sélectionner la Cue précédente / suivante sans la déclencher</td></tr>
  <tr><td><kbd>Entrée</kbd></td><td>Lancer immédiatement la Cue sélectionnée (avance le curseur Standby si l'avancement automatique est actif)</td></tr>
  <tr><td><kbd>Ctrl+S</kbd> / <kbd>Ctrl+Maj+S</kbd></td><td>Enregistrer le projet (.qst) / Enregistrer sous...</td></tr>
  <tr><td><kbd>Ctrl+N</kbd> / <kbd>Ctrl+O</kbd></td><td>Nouveau projet / Ouvrir un projet (.qst / .json)</td></tr>
  <tr><td><kbd>Ctrl+L</kbd></td><td><b>Mode Show Lock</b> — Verrouiller / Déverrouiller toute édition en direct (GO, PAUSE, PANIC, Live Layers, Cart &amp; OSC restent actifs)</td></tr>
  <tr><td><kbd>Ctrl+G</kbd></td><td><b>Go To Cue</b> — Positionner rapidement le curseur Standby sur un numéro de Cue (ou lancer directement)</td></tr>
  <tr><td><kbd>Ctrl+K</kbd></td><td><b>Keypad pupitre lumière</b> — Ouvrir / Fermer le clavier virtuel détachable (Eos / grandMA / MagicQ)</td></tr>
  <tr><td><kbd>Ctrl+M</kbd></td><td><b>Éditeur de Macros</b> — Ouvrir la bibliothèque de Macros multi-étapes &amp; le mode <b>Enregistrer (Learn)</b></td></tr>
  <tr><td><kbd>Ctrl+Z</kbd></td><td>Annuler la dernière modification (Undo)</td></tr>
  <tr><td><kbd>Ctrl+Y</kbd> / <kbd>Ctrl+Maj+Z</kbd></td><td>Rétablir la modification annulée (Redo)</td></tr>
  <tr><td><kbd>Ctrl+H</kbd></td><td>Ouvrir l'<b>Historique des actions</b> (retour direct à une étape)</td></tr>
  <tr><td><kbd>F2</kbd> / <kbd>Double-clic</kbd></td><td>Renommer directement en ligne (Cue, Surface, Masque, Layer ou Média Bin)</td></tr>
  <tr><td><kbd>Suppr</kbd></td><td>Supprimer l'élément sélectionné (Cue, Surface, Masque, Layer, Média — annulable via <kbd>Ctrl+Z</kbd>)</td></tr>
  <tr><td><kbd>Ctrl+D</kbd></td><td>Dupliquer la Surface (Mapping) ou le Masque sélectionné avec léger décalage (<kbd>Ctrl+Z</kbd> annule)</td></tr>
  <tr><td><kbd>Ctrl+1</kbd> / <kbd>Ctrl+2</kbd></td><td>Basculer entre la vue <b>Cue List (QLab)</b> et la vue <b>Dashboard (Millumin)</b></td></tr>
  <tr><td><kbd>F1</kbd></td><td>Ouvrir ce <b>Manuel utilisateur QStack</b></td></tr>
  <tr><td><kbd>F9</kbd> / <kbd>F10</kbd> / <kbd>F11</kbd> / <kbd>F12</kbd></td><td>Afficher / Masquer Sortie Vidéo, Live Layers, Inspecteur, Console Log</td></tr>
  <tr><td><b>Dashboard :</b> <kbd>Maj</kbd> / <kbd>Ctrl</kbd> / <kbd>Alt</kbd> + Molette</td><td>Défilement horizontal / Zoom global / Hauteur des lignes</td></tr>
  <tr><td><b>Mapping &amp; Masques :</b> <kbd>Espace</kbd>+glisser / Flèches / <kbd>Ctrl</kbd></td><td>Déplacement global (Mode Main) / Déplacement fin 1 px (<kbd>Maj</kbd> = 10 px) / Suspendre l'aimantation Snap</td></tr>
  <tr><td><b>Mapping :</b> <kbd>Molette</kbd> / <kbd>Alt</kbd> / <kbd>Maj</kbd></td><td>Zoom proportionnel / Trapèze symétrique / Rotation par pas de 5°</td></tr>
</table>

<h2>10.2 Ligne de commande (Command Line), Keypad (<kbd>Ctrl+K</kbd>) &amp; OSC <code>/qstack/cmd</code></h2>
<div class="tip">
  <p>La <b>barre de ligne de commande</b> sous la conduite et le <b>clavier virtuel Keypad</b> (<kbd>Ctrl+K</kbd> ou bouton <b>Keypad</b> en haut) permettent de piloter et d'éditer la conduite avec une syntaxe inspirée des pupitres lumière (<b>ETC Eos / grandMA2 / MagicQ</b>), insensible à la casse et tolérant aussi bien l'ordre <i>Objet → Action</i> que <i>Action → Objet</i>.</p>
  <ul>
    <li><b>Retour visuel immédiat :</b> <b>ambre</b> pendant la saisie, <b>vert</b> lors de l'exécution, <b>rouge</b> en cas d'erreur ou de blocage <b>Show Lock</b>. Historique des commandes par <kbd>↑</kbd> / <kbd>↓</kbd>, validation par <kbd>Entrée</kbd>, effacement par <kbd>Échap</kbd>. Lorsque la ligne est vide ou non focalisée, <kbd>Espace</kbd> reste 100 % réservé au <b>GO</b>.</li>
    <li><b>Route OSC distante <code>/qstack/cmd</code> :</b> envoyez une chaîne texte (ex. <code>goto cue 10</code>, <code>goto cue 10 go</code>, <code>cue 2 thru 5 fade 2</code>) depuis un clavier programmable externe, un Stream Deck ou <b>Bitfocus Companion</b> (<i>Send string</i>) sur le port UDP <code>53000</code>.</li>
    <li><b>Protection Show Lock (<kbd>Ctrl+L</kbd>) :</b> sous Show Lock, les commandes de navigation / lecture, de transport direct et de Macros (<code>goto</code>, sélection <code>cue N</code>, <code>go</code>, <code>pause</code>, <code>stop</code>, <code>panic</code>, <code>blackout</code>, <code>macro N</code>) restent <b>100 % autorisées</b> ; toute modification ou suppression (<code>delete</code>, <code>time</code>, <code>fade</code>, <code>delay</code>, <code>copy</code>, <code>move</code>, <code>label</code>) est bloquée proprement.</li>
  </ul>
</div>
<table>
  <tr><th>Catégorie</th><th>Exemples de syntaxe acceptés</th><th>Effet dans QStack</th></tr>
  <tr><td><b>Navigation / Lecture</b></td><td><code>goto cue 10</code> &nbsp;•&nbsp; <code>goto cue 10 go</code> &nbsp;•&nbsp; <code>cue 10</code></td><td>Positionne le curseur Standby sur la Cue 10 (et pré-charge), ou la lance immédiatement avec <code>go</code>. <i>(Actif sous Show Lock)</i></td></tr>
  <tr><td><b>Suppression (Plage Thru)</b></td><td><code>cue 2 thru 5 delete</code> &nbsp;•&nbsp; <code>delete cue 2 thru 5</code> &nbsp;•&nbsp; <code>delete cue 4</code></td><td>Supprime la ou les Cues ciblées en <b>une seule étape Undo (<kbd>Ctrl+Z</kbd>)</b>.</td></tr>
  <tr><td><b>Temps, Fondu &amp; Delay</b></td><td><code>cue 4 time 3.5</code> &nbsp;•&nbsp; <code>cue 2 thru 8 fade 2</code> &nbsp;•&nbsp; <code>cue 3 delay 1.5</code></td><td>Modifie la durée / les fondus (In/Out) ou le Pré-wait (<code>delay</code>) sur une Cue ou une plage <code>Thru</code> (1 étape Undo).</td></tr>
  <tr><td><b>Copie &amp; Déplacement</b></td><td><code>cue 6 copy 12</code> &nbsp;•&nbsp; <code>copy cue 6 at 12</code> &nbsp;•&nbsp; <code>cue 6 move 12</code></td><td>Duplique ou déplace la Cue (ou une plage <code>Thru</code>) vers la position 12 (1 étape Undo).</td></tr>
  <tr><td><b>Nommage (Label)</b></td><td><code>cue 3 label Nouveau Nom</code> &nbsp;•&nbsp; <code>label cue 3 Intro</code></td><td>Renomme directement la Cue 3 en conservant la casse exacte (1 étape Undo).</td></tr>
  <tr><td><b>Macros &amp; Transport</b></td><td><code>macro 1</code> &nbsp;•&nbsp; <code>pause</code> &nbsp;•&nbsp; <code>stop</code> &nbsp;•&nbsp; <code>panic</code> &nbsp;•&nbsp; <code>blackout</code></td><td>Exécute la Macro #1 (également accessible via la touche <b>⚡ Macro</b> du Keypad) ou une action de transport directe. <i>(Actif sous Show Lock)</i></td></tr>
</table>

<h2>10.3 Système de Macros (Console Lumière — <kbd>Ctrl+M</kbd>)</h2>
<div class="tip">
  <p>Inspiré des consoles <b>ETC Eos / grandMA2</b>, l'<b>Éditeur de Macros</b> (<b>Édition → Éditeur de Macros...</b>, bouton <b>⚡ Macros</b> ou <kbd>Ctrl+M</kbd>) permet de créer des séquences d'actions enregistrées dans votre projet <code>.qst</code> avec délai optionnel <b>Wait (s)</b> entre chaque étape :</p>
  <ul>
    <li><b>Actions supportées :</b> commandes de syntaxe / transport (<code>go</code>, <code>pause</code>, <code>panic</code>, <code>goto cue 10 go</code>, <code>cue 2 thru 5 fade 2</code>), visibilité et opacité d'un <b>Layer</b>, bascule <b>Mire</b>, <b>Freeze vidéo</b>, <b>Blackout</b>, <b>Show Lock</b>, ainsi que l'envoi de sorties externes <b>OSC Out</b>, <b>Art-Net DMX</b> et <b>MIDI Out</b>.</li>
    <li><b>Mode Enregistrer (Learn) :</b> cliquez sur <b>🔴 Enregistrer (Learn)</b> dans l'Éditeur de Macros (fenêtre non bloquante), puis réalisez vos actions directement dans QStack : chaque action est ajoutée automatiquement comme étape ordonnée (avec option de capture des délais réels).</li>
    <li><b>4 façons de déclencher une Macro :</b>
      <ol>
        <li><b>Cue de type <code>Macro</code> :</b> ajoutez une Cue <b>⚡ Macro</b> dans la conduite, choisissez la Macro cible dans l'Inspecteur — compatible <b>Pre-Wait</b>, <b>Follow / Auto-Continue</b> et avancement <b>GO</b>.</li>
        <li><b>Pad du Cartouchier :</b> glissez-déposez une Macro depuis l'Éditeur directement sur un pad Cart (ou clic droit → <i>⚡ Affecter une Macro...</i>). Le pad affiche un badge <b><code>MACRO #N</code></b> et exécute la Macro en parallèle sans déplacer GO.</li>
        <li><b>Keypad / Ligne de commande :</b> tapez <code>macro 1</code> + <kbd>Entrée</kbd> (ou touche <b>⚡ Macro</b> sur le Keypad).</li>
        <li><b>OSC / Bitfocus Companion :</b> envoyez <code>/qstack/macro/&lt;numero&gt;</code> (ex. <code>/qstack/macro/1</code> — 4 boutons pré-configurés en Page 3 du profil Companion).</li>
      </ol>
    </li>
  </ul>
</div>

<h2>10.4 Check-list de vérification avant spectacle</h2>
<div class="tip">
  <ol>
    <li><b>Affichage Windows :</b> vérifiez que Windows est en mode <b>Étendre ces affichages</b> (<kbd>Win+P</kbd>) et préférez une mise à l'échelle à <b>100 %</b> sur le vidéoprojecteur. Désactivez les notifications et la mise en veille écran.</li>
    <li><b>Mire &amp; Sortie Vidéo :</b> sélectionnez l'écran projecteur dans la barre <b>Sortie Vidéo</b>, activez <b>Output</b> + <b>Mire</b> et contrôlez la résolution affichée sur la mire (ex. <code>1920 × 1080</code>), le Soft-Edge, les masques et l'absence de bordure.</li>
    <li><b>Médias &amp; Barre d'état technique :</b> activez temporairement <b>Affichage → Barre d'état technique</b> pour contrôler d'un coup d'œil : <code>✓ Médias OK</code> (aucun <code>[OFFLINE]</code>), FPS réel, moteur Audio WASAPI et réception <b>OSC / Companion</b> (<code>● RX</code>).</li>
    <li><b>Audio :</b> vérifiez le périphérique de sortie WASAPI sur vos Cues audio et testez le niveau + le PANIC (<kbd>Échap</kbd>).</li>
    <li><b>Sécurité &amp; Sauvegarde :</b> faites un <kbd>Ctrl+S</kbd> (et un <b>Export autonome avec médias</b> si besoin), puis basculez en <b>Mode Show</b> et activez <b>Show Lock (<kbd>Ctrl+L</kbd>)</b> avant l'entrée du public.</li>
  </ol>
</div>

<h2>10.5 Dépannage rapide</h2>
<ul>
  <li><b>« Je ne vois pas ma vidéo / ma Surface mappée » :</b> vérifiez 1) que le bouton <b>NOIR</b> (Blackout) n'est pas enclenché, 2) que le Layer cible a l'œil actif et une opacité &gt; 0 %, 3) qu'un Layer supérieur opaque (mode <code>Normal</code>) ne le masque pas (avertissement ambre dans l'Inspecteur Vidéo / Mapping).</li>
  <li><b>« La sortie vidéo masque mon écran en mono-écran » :</b> appuyez sur <kbd>Échap</kbd> pour quitter immédiatement le plein écran et revenir en mode fenêtré.</li>
  <li><b>« La barre Espace ne lance pas le GO » :</b> un champ de saisie texte a probablement le focus clavier — cliquez sur le tableau de Cues ou appuyez sur <kbd>Entrée</kbd> pour quitter le champ.</li>
  <li><b>« Pas de son sur une Cue Audio » :</b> vérifiez le volume et le Trim de la Cue (pas à -60 dB), le périphérique WASAPI dans l'onglet Audio, et que le fichier n'est pas marqué <code>[OFFLINE]</code>.</li>
</ul>
""",
    },
]


def _highlight_html_text(html_fragment: str, query: str) -> str:
    """Surligne `query` uniquement dans les nœuds texte HTML (sans jamais altérer les balises)."""
    q = (query or "").strip()
    if not q:
        return html_fragment
    pattern = re.compile(re.escape(q), re.IGNORECASE)
    parts = re.split(r"(<[^>]+>)", html_fragment)
    out = []
    for part in parts:
        if part.startswith("<") and part.endswith(">"):
            out.append(part)
        else:
            out.append(pattern.sub(lambda m: f"<mark>{m.group(0)}</mark>", part))
    return "".join(out)


def _strip_html(html_fragment: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", html_fragment)
    return html.unescape(txt)


def _render_logo_pixmap(size: int = 44) -> QPixmap:
    dpr = 2
    px = QPixmap(size * dpr, size * dpr)
    px.setDevicePixelRatio(float(dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    draw_qstack_logo_png(p, QRectF(2.0, 2.0, float(size - 4), float(size - 4)))
    p.end()
    return px


# ==============================================================================
# FENÊTRE NON BLOQUANTE : MANUEL UTILISATEUR QSTACK
# ==============================================================================
class HelpManualDialog(QDialog):
    """Manuel Utilisateur QStack intégré, non bloquant, avec recherche instantanée par mot-clé,
    sommaire cliquable à gauche et affichage HTML stylisé aux couleurs de QStack à droite."""

    def __init__(self, parent=None, version: str = "1.2.2"):
        super().__init__(parent)
        self._version = str(version or "1.2.2").strip() or "1.2.2"
        self.setWindowTitle(f"Manuel utilisateur — QStack v{self._version}")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setModal(False)
        self.resize(980, 680)
        self.setMinimumSize(740, 500)
        self._visible_chapters: List[Dict[str, str]] = list(MANUAL_CHAPTERS)
        self._current_query: str = ""

        self.setStyleSheet("""
            QDialog {
                background-color: #1B1D23;
                color: #F1F5F9;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QLabel { color: #CBD5E1; }
            QLineEdit {
                background-color: #23262F;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 8px;
                padding: 5px 10px;
                font-size: 12px;
            }
            QLineEdit:focus { border-color: #90CDF4; }
            QListWidget {
                background-color: #23262F;
                color: #E2E8F0;
                border: 1px solid rgba(255, 255, 255, 0.08);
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
                font-weight: 700;
            }
            QListWidget::item:hover:!selected {
                background-color: #2B2F3A;
            }
            QTextBrowser {
                background-color: #1B1D23;
                color: #E2E8F0;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
                padding: 12px 16px;
            }
            QPushButton {
                background-color: #2B2F3A;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 7px;
                padding: 5px 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #363C4D; border-color: #90CDF4; }
            QPushButton:disabled { color: #64748B; background-color: #20232B; }
        """)

        self._build_ui()
        self._populate_toc()
        self.open_chapter(0)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Barre supérieure : Logo + Titre + Recherche rapide
        top_card = QFrame(self)
        top_card.setStyleSheet(
            "QFrame { background-color: #23262F; border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; }"
            "QLabel { border: none; background: transparent; }"
        )
        top_row = QHBoxLayout(top_card)
        top_row.setContentsMargins(12, 8, 12, 8)
        top_row.setSpacing(10)

        lbl_logo = QLabel(top_card)
        lbl_logo.setPixmap(_render_logo_pixmap(34))
        lbl_logo.setFixedSize(36, 36)
        top_row.addWidget(lbl_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        lbl_t = QLabel(f"Manuel utilisateur QStack v{self._version}", top_card)
        lbl_t.setStyleSheet("font-size: 15px; font-weight: 700; color: #F1F5F9;")
        lbl_sub = QLabel("Guide de régie spectacle — Audio, Vidéo OpenGL, Mapping, Soft-Edge, Masques, Cart & Réseau", top_card)
        lbl_sub.setStyleSheet("font-size: 11px; color: #94A3B8;")
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_sub)
        top_row.addLayout(title_col, 1)

        self.ed_search = QLineEdit(top_card)
        self.ed_search.setPlaceholderText("Rechercher (Soft-Edge, Hors surface, Dashboard, Feedback, Companion, Show Lock)...")
        self.ed_search.setFixedWidth(285)
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._on_search_changed)
        top_row.addWidget(self.ed_search)

        self.lbl_search_status = QLabel("", top_card)
        self.lbl_search_status.setStyleSheet("color: #FBD38D; font-size: 10px; font-weight: 600;")
        self.lbl_search_status.hide()
        top_row.addWidget(self.lbl_search_status)

        root.addWidget(top_card)

        # Zone principale : Sommaire cliquable à gauche + Lecteur HTML à droite
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(6)

        toc_wrap = QWidget(splitter)
        toc_lay = QVBoxLayout(toc_wrap)
        toc_lay.setContentsMargins(0, 0, 0, 0)
        toc_lay.setSpacing(5)
        lbl_toc = QLabel("SOMMAIRE", toc_wrap)
        lbl_toc.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 700; letter-spacing: 0.6px; padding-left: 4px;")
        toc_lay.addWidget(lbl_toc)

        self.list_toc = QListWidget(toc_wrap)
        self.list_toc.setMinimumWidth(215)
        self.list_toc.currentRowChanged.connect(self._on_toc_selected)
        toc_lay.addWidget(self.list_toc, 1)
        splitter.addWidget(toc_wrap)

        right_wrap = QWidget(splitter)
        right_lay = QVBoxLayout(right_wrap)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(8)

        self.browser = QTextBrowser(right_wrap)
        self.browser.setOpenExternalLinks(False)
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(self._on_browser_anchor_clicked)
        right_lay.addWidget(self.browser, 1)

        # Barre d'actions directe Bitfocus Companion (Enregistrer .companionconfig, Copier JSON, Ouvrir Extras/Companion)
        self.companion_bar = QFrame(right_wrap)
        self.companion_bar.setObjectName("CompanionActionBar")
        comp_col = QVBoxLayout(self.companion_bar)
        comp_col.setContentsMargins(10, 7, 10, 8)
        comp_col.setSpacing(6)

        comp_hdr = QHBoxLayout()
        comp_hdr.setContentsMargins(0, 0, 0, 0)
        comp_hdr.setSpacing(8)
        active_port = self._get_active_osc_port()
        self.lbl_companion_bar = QLabel(
            f"Profil Bitfocus Companion (.companionconfig — UDP {active_port})",
            self.companion_bar,
        )
        self.lbl_companion_bar.setToolTip(
            "Génère directement le profil Bitfocus Companion v3+ avec le port OSC actif de QStack"
        )
        self.lbl_companion_bar.setStyleSheet(
            "color: #94A3B8; font-size: 11px; font-weight: 700; border: none; background: transparent;"
        )
        comp_hdr.addWidget(self.lbl_companion_bar)
        comp_hdr.addStretch()

        self.lbl_companion_feedback = QLabel("", self.companion_bar)
        self.lbl_companion_feedback.setStyleSheet(
            "color: #68D391; font-size: 11px; font-weight: 700; border: none; background: transparent;"
        )
        self.lbl_companion_feedback.hide()
        comp_hdr.addWidget(self.lbl_companion_feedback)
        comp_col.addLayout(comp_hdr)

        comp_row = QHBoxLayout()
        comp_row.setContentsMargins(0, 0, 0, 0)
        comp_row.setSpacing(7)

        self.btn_save_companion_profile = QPushButton(
            " Enregistrer le profil .companionconfig...",
            self.companion_bar,
        )
        self.btn_save_companion_profile.setIcon(get_line_icon("download", "#A7F3D0", 16, stroke=1.8))
        self.btn_save_companion_profile.setIconSize(QSize(16, 16))
        self.btn_save_companion_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_companion_profile.setToolTip(
            "Génère et enregistre directement QStack_Companion_Profile.companionconfig\n"
            "à l'emplacement choisi (avec le port UDP actif de QStack)"
        )
        self.btn_save_companion_profile.setStyleSheet("""
            QPushButton {
                background-color: #1F3A33;
                color: #D1FAE5;
                border: 1px solid rgba(104, 211, 145, 0.50);
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #22543D;
                border-color: #68D391;
                color: #FFFFFF;
            }
        """)
        self.btn_save_companion_profile.clicked.connect(self._action_save_companion_profile)
        comp_row.addWidget(self.btn_save_companion_profile)

        self.btn_copy_companion_json = QPushButton(" Copier le JSON Companion", self.companion_bar)
        self.btn_copy_companion_json.setIcon(get_line_icon("copy", "#DDD6FE", 16, stroke=1.8))
        self.btn_copy_companion_json.setIconSize(QSize(16, 16))
        self.btn_copy_companion_json.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_companion_json.setToolTip(
            "Copie la configuration JSON Companion v3+ prête à importer dans le presse-papiers"
        )
        self.btn_copy_companion_json.setStyleSheet("""
            QPushButton {
                background-color: #2E2644;
                color: #EDE9FE;
                border: 1px solid rgba(196, 181, 253, 0.45);
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #3E335C;
                border-color: #C4B5FD;
                color: #FFFFFF;
            }
        """)
        self.btn_copy_companion_json.clicked.connect(self._action_copy_companion_json)
        comp_row.addWidget(self.btn_copy_companion_json)

        self.btn_open_companion_dir = QPushButton(" Ouvrir le dossier Extras/Companion", self.companion_bar)
        self.btn_open_companion_dir.setIcon(get_line_icon("folder", "#BAE6FD", 16, stroke=1.8))
        self.btn_open_companion_dir.setIconSize(QSize(16, 16))
        self.btn_open_companion_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_companion_dir.setToolTip(
            "Ouvre le dossier Extras/Companion/ dans l'explorateur Windows\n"
            "(régénère automatiquement les fichiers Companion s'ils sont absents)"
        )
        self.btn_open_companion_dir.setStyleSheet("""
            QPushButton {
                background-color: #233142;
                color: #E0F2FE;
                border: 1px solid rgba(144, 205, 244, 0.45);
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #2A4365;
                border-color: #90CDF4;
                color: #FFFFFF;
            }
        """)
        self.btn_open_companion_dir.clicked.connect(self._action_open_companion_dir)
        comp_row.addWidget(self.btn_open_companion_dir)

        comp_row.addStretch()
        comp_col.addLayout(comp_row)

        right_lay.addWidget(self.companion_bar)
        splitter.addWidget(right_wrap)
        splitter.setSizes([235, 715])
        root.addWidget(splitter, 1)

        # Pied de fenêtre : navigation Précédent / Suivant + Fermer
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.btn_prev = QPushButton("← Chapitre précédent", self)
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.clicked.connect(self._go_prev_chapter)
        self.btn_next = QPushButton("Chapitre suivant →", self)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.clicked.connect(self._go_next_chapter)
        footer.addWidget(self.btn_prev)
        footer.addWidget(self.btn_next)
        footer.addStretch()

        btn_close = QPushButton("Fermer", self)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.close)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    def _get_active_osc_port(self) -> int:
        """Retourne le port UDP OSC actif dans QStack (repli sûr : 53000)."""
        parent = self.parent()
        model = getattr(parent, "model", None) if parent is not None else None
        raw_port = getattr(model, "osc_listen_port", DEFAULT_OSC_PORT) if model is not None else DEFAULT_OSC_PORT
        return sanitize_osc_port(raw_port)

    def _set_companion_feedback(self, message: str, duration_ms: int = 4500):
        if not hasattr(self, "lbl_companion_feedback"):
            return
        self.lbl_companion_feedback.setText(message)
        self.lbl_companion_feedback.show()
        if duration_ms > 0:
            QTimer.singleShot(
                duration_ms,
                self,
                lambda m=message: (
                    self.lbl_companion_feedback.hide()
                    if self.lbl_companion_feedback.text() == m else None
                ),
            )

    def _populate_toc(self):
        self.list_toc.blockSignals(True)
        self.list_toc.clear()
        for ch in self._visible_chapters:
            it = QListWidgetItem(ch["short"])
            it.setData(Qt.ItemDataRole.UserRole, ch["id"])
            self.list_toc.addItem(it)
        self.list_toc.blockSignals(False)

    def _on_search_changed(self, text: str):
        q = text.strip()
        self._current_query = q
        if not q:
            self._visible_chapters = list(MANUAL_CHAPTERS)
            self.lbl_search_status.hide()
        else:
            q_low = q.lower()
            matched = []
            for ch in MANUAL_CHAPTERS:
                plain = (ch["title"] + " " + _strip_html(ch["body"])).lower()
                if q_low in plain:
                    matched.append(ch)
            self._visible_chapters = matched
            self.lbl_search_status.setText(f"{len(matched)} résultat(s)")
            self.lbl_search_status.show()

        self._populate_toc()
        if self._visible_chapters:
            self.list_toc.setCurrentRow(0)
            self._render_chapter(0)
        else:
            self.browser.setHtml(
                f"{_MANUAL_CSS}<h1>Aucun résultat pour « {html.escape(q)} »</h1>"
                "<p>Essayez un autre mot-clé (ex. <code>GO</code>, <code>PANIC</code>, <code>Mapping</code>, "
                "<code>Trapèze</code>, <code>Masque</code>, <code>Autosave</code>, <code>OSC</code>, <code>MIDI</code>).</p>"
            )
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)

    def _on_toc_selected(self, row: int):
        if 0 <= row < len(self._visible_chapters):
            self._render_chapter(row)

    def _render_chapter(self, row: int):
        if not (0 <= row < len(self._visible_chapters)):
            return
        ch = self._visible_chapters[row]
        raw_body = ch["body"]
        ch_id = ch.get("id", "")
        if ch_id in ("ch7", "ch_companion", "ch8"):
            active_port = self._get_active_osc_port()
            if active_port != DEFAULT_OSC_PORT:
                raw_body = raw_body.replace(str(DEFAULT_OSC_PORT), str(active_port))
        body_html = _highlight_html_text(raw_body, self._current_query)
        self.browser.setHtml(f"{_MANUAL_CSS}{body_html}")
        self.btn_prev.setEnabled(row > 0)
        self.btn_next.setEnabled(row < len(self._visible_chapters) - 1)
        self._update_companion_bar_emphasis(ch_id)

    def refresh_active_osc_port(self):
        """Met à jour dynamiquement le port UDP OSC affiché dans la barre Companion et le chapitre courant."""
        row = self.list_toc.currentRow()
        if 0 <= row < len(self._visible_chapters):
            self._render_chapter(row)
        elif hasattr(self, "companion_bar"):
            self._update_companion_bar_emphasis("")

    def _update_companion_bar_emphasis(self, chapter_id: str):
        if not hasattr(self, "companion_bar"):
            return
        active_port = self._get_active_osc_port()
        self.lbl_companion_bar.setText(
            f"Profil Bitfocus Companion (.companionconfig — UDP {active_port})"
        )
        is_comp = chapter_id in ("ch_companion", "ch7")
        if is_comp:
            self.companion_bar.setStyleSheet(
                "QFrame#CompanionActionBar { background-color: #202938; "
                "border: 1px solid rgba(144, 205, 244, 0.50); border-radius: 9px; }"
            )
            self.lbl_companion_bar.setStyleSheet(
                "color: #BAE6FD; font-size: 11px; font-weight: 700; border: none; background: transparent;"
            )
        else:
            self.companion_bar.setStyleSheet(
                "QFrame#CompanionActionBar { background-color: #23262F; "
                "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 9px; }"
            )
            self.lbl_companion_bar.setStyleSheet(
                "color: #94A3B8; font-size: 11px; font-weight: 600; border: none; background: transparent;"
            )

    def _on_browser_anchor_clicked(self, url: QUrl):
        if url.scheme() != "qstack":
            return
        host = (url.host() or "").lower()
        if host == "save-companion-profile":
            self._action_save_companion_profile()
        elif host == "copy-companion-json":
            self._action_copy_companion_json()
        elif host == "open-companion":
            self._action_open_companion_dir()
        elif host == "export-companion":
            self._action_save_companion_profile()
        elif host == "chapter":
            ch_id = (url.path() or "").lstrip("/")
            if ch_id:
                self.open_chapter(ch_id)

    def _action_save_companion_profile(self):
        active_port = self._get_active_osc_port()
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
        start_dir = desktop_dir if os.path.isdir(desktop_dir) else os.path.expanduser("~")
        default_path = os.path.join(start_dir, COMPANION_PROFILE_FILENAME)
        chosen_path, _ = QFileDialog.getSaveFileName(
            self,
            "Enregistrer le profil Bitfocus Companion (.companionconfig)",
            default_path,
            "Profil Bitfocus Companion (*.companionconfig);;Fichier JSON (*.json);;Tous les fichiers (*)",
        )
        if not chosen_path:
            return
        if not chosen_path.lower().endswith((".companionconfig", ".json")):
            chosen_path = f"{chosen_path}.companionconfig"

        try:
            saved_path = write_companion_config_file(
                output_path=chosen_path,
                host=DEFAULT_OSC_HOST,
                port=active_port,
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Erreur d'enregistrement du profil Companion",
                f"Impossible de générer le fichier .companionconfig :\n{exc}",
            )
            return

        self._set_companion_feedback(f"✓ Profil enregistré (UDP {active_port})")
        out_dir = os.path.dirname(saved_path)
        box = QMessageBox(self)
        box.setWindowTitle("Profil Bitfocus Companion enregistré")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(
            f"Le profil Bitfocus Companion v3+ a été généré avec succès :\n\n"
            f"Fichier : {saved_path}\n"
            f"Cible OSC pré-configurée : {DEFAULT_OSC_HOST}:{active_port}\n\n"
            "Dans Bitfocus Companion, importez-le via :\n"
            "  Import / Export → Import → sélectionnez ce fichier."
        )
        btn_open = box.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Fermer", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is btn_open and out_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(out_dir))

    def _action_copy_companion_json(self):
        active_port = self._get_active_osc_port()
        try:
            payload = generate_companion_config_json(host=DEFAULT_OSC_HOST, port=active_port)
            cb = QApplication.clipboard()
            if cb is None:
                raise RuntimeError("Presse-papiers système indisponible.")
            cb.setText(payload)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Erreur de copie",
                f"Impossible de copier le JSON Bitfocus Companion :\n{exc}",
            )
            return

        self._set_companion_feedback(f"✓ JSON Companion copié (UDP {active_port})")
        orig_text = " Copier le JSON Companion"
        self.btn_copy_companion_json.setText(" ✓ JSON copié !")
        QTimer.singleShot(
            2200,
            self,
            lambda: self.btn_copy_companion_json.setText(orig_text),
        )

    def _action_open_companion_dir(self):
        active_port = self._get_active_osc_port()
        try:
            comp_dir, regenerated = ensure_companion_extras_dir(
                host=DEFAULT_OSC_HOST,
                port=active_port,
                force_update_profile=True,
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Dossier Companion inaccessible",
                f"Impossible de préparer le dossier Extras/Companion/ :\n{exc}",
            )
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(comp_dir))
        if not opened:
            QMessageBox.warning(
                self,
                "Ouverture du dossier Companion",
                f"Impossible d'ouvrir l'explorateur automatiquement.\n\nChemin du dossier :\n{comp_dir}",
            )
        elif regenerated:
            self._set_companion_feedback(f"✓ Extras/Companion synchronisé ({len(regenerated)} fichier(s))")

    def _go_prev_chapter(self):
        row = self.list_toc.currentRow()
        if row > 0:
            self.list_toc.setCurrentRow(row - 1)

    def _go_next_chapter(self):
        row = self.list_toc.currentRow()
        if 0 <= row < self.list_toc.count() - 1:
            self.list_toc.setCurrentRow(row + 1)

    def open_chapter(self, index_or_id):
        """Affiche directement un chapitre par index ou identifiant ('ch1'..'ch8', 'ch_companion')."""
        if self._current_query:
            self.ed_search.clear()
        target_row = 0
        if isinstance(index_or_id, int):
            target_row = max(0, min(len(self._visible_chapters) - 1, index_or_id))
        elif isinstance(index_or_id, str):
            for i, ch in enumerate(self._visible_chapters):
                if ch["id"] == index_or_id:
                    target_row = i
                    break
        self.list_toc.setCurrentRow(target_row)
        self._render_chapter(target_row)


# ==============================================================================
# FENÊTRE « À PROPOS DE QSTACK »
# ==============================================================================
class AboutQStackDialog(QDialog):
    """Boîte de dialogue « À propos de QStack » aux couleurs sombres pastel de l'application."""

    def __init__(self, version: str = "1.2.2", on_open_manual=None, parent=None):
        super().__init__(parent)
        self._on_open_manual = on_open_manual
        self.setWindowTitle(f"À propos de QStack v{version}")
        self.setFixedSize(460, 310)
        self.setStyleSheet("""
            QDialog { background-color: #1B1D23; color: #F1F5F9; font-family: 'Segoe UI', Arial, sans-serif; }
            QLabel { color: #CBD5E1; }
            QPushButton {
                background-color: #2B2F3A;
                color: #F1F5F9;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 7px;
                padding: 5px 14px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #363C4D; border-color: #90CDF4; }
        """)

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(20, 18, 20, 16)
        vbox.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(14)
        lbl_ico = QLabel(self)
        lbl_ico.setPixmap(_render_logo_pixmap(58))
        lbl_ico.setFixedSize(60, 60)
        hdr.addWidget(lbl_ico)

        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl_name = QLabel(f"QStack v{version}", self)
        lbl_name.setStyleSheet("font-size: 20px; font-weight: 700; color: #90CDF4;")
        lbl_sub = QLabel("Régie Spectacle Hybride — Audio, Vidéo OpenGL & Réseau", self)
        lbl_sub.setStyleSheet("font-size: 11px; color: #A7F3D0; font-weight: 600;")
        t_col.addWidget(lbl_name)
        t_col.addWidget(lbl_sub)
        hdr.addLayout(t_col, 1)
        vbox.addLayout(hdr)

        card = QFrame(self)
        card.setStyleSheet(
            "QFrame { background-color: #23262F; border: 1px solid rgba(255,255,255,0.08); border-radius: 9px; }"
            "QLabel { border: none; background: transparent; font-size: 11px; color: #CBD5E1; }"
        )
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(12, 10, 12, 10)
        c_lay.setSpacing(4)
        for line in (
            "• Conduite séquentielle (Cue List) & matrice Multi-Layers (Dashboard)",
            "• Compositeur vidéo OpenGL GPU : Multi-sorties, Mapping 4 coins, Soft-Edge & Masques hors surface",
            "• Audio polyphonique WASAPI, Cartouchier parallèle & Générateur de fonds HD",
            "• Contrôle & Feedback 100 % hors ligne : OSC / Companion, Art-Net DMX (6454) & MIDI",
            "• Format projet portable .qst avec sauvegardes automatiques & export médias",
        ):
            c_lay.addWidget(QLabel(line, card))
        vbox.addWidget(card)
        vbox.addStretch()

        row = QHBoxLayout()
        if self._on_open_manual is not None:
            btn_man = QPushButton("Ouvrir le Manuel (F1)", self)
            btn_man.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_man.setStyleSheet(
                "QPushButton { background-color: #2A4365; color: #EBF8FF; border: 1px solid #90CDF4; border-radius: 7px; padding: 5px 14px; font-weight: 700; }"
                "QPushButton:hover { background-color: #35547D; }"
            )
            btn_man.clicked.connect(lambda: (self.accept(), self._on_open_manual()))
            row.addWidget(btn_man)
        row.addStretch()
        btn_ok = QPushButton("Fermer", self)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        row.addWidget(btn_ok)
        vbox.addLayout(row)
