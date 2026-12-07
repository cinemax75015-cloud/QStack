# -*- coding: utf-8 -*-
"""
QStack — Système de vérification et de mise à jour semi-automatique (GitHub Releases)
Conçu pour la sécurité d'une régie spectacle live :
- Exécution strictement non bloquante dans un QThread dédié (timeout court 3 s)
- Échec 100 % silencieux hors ligne ou sur réseau local régie isolé (mode automatique)
- Jamais de pop-up pendant la lecture d'une Cue ou sous Show Lock (vérifié côté appelant)
- Téléchargement sécurisé de l'installateur Windows (.exe) avec barre de progression dans le
  dossier temporaire, lancement via subprocess.Popen et fermeture propre de QStack
- Ouverture directe de la Release dans le navigateur par défaut sur macOS / Linux.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import webbrowser
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)


GITHUB_REPO = "cinemax75015-cloud/QStack"
GITHUB_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_HTML_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
REQUEST_TIMEOUT_SEC = 3.0
DOWNLOAD_TIMEOUT_SEC = 15.0


# ==============================================================================
# COMPARAISON DE VERSIONS (SEMVER SOUPLE : "1.2", "v1.2.1", "v1.3.0-beta1")
# ==============================================================================
def normalize_version_tag(raw_tag: str) -> str:
    txt = str(raw_tag or "").strip()
    if txt.lower().startswith("v"):
        txt = txt[1:].strip()
    return txt


def parse_version(raw_tag: str) -> Tuple[Tuple[int, ...], int, str]:
    """Parse une version SemVer en ((major, minor, patch, ...), is_final, prerelease_str).
    `is_final` vaut 1 pour une release stable et 0 pour une pré-version (-alpha/-beta/-rc),
    de sorte que 1.2.1 > 1.2.1-rc1 > 1.2.0."""
    cleaned = normalize_version_tag(raw_tag)
    if not cleaned:
        return ((0, 0, 0), 1, "")
    main_part = cleaned
    pre_part = ""
    if "-" in cleaned:
        main_part, pre_part = cleaned.split("-", 1)
    nums: List[int] = []
    for tok in re.split(r"[._+]", main_part):
        m = re.match(r"^(\d+)", tok.strip())
        if m:
            nums.append(int(m.group(1)))
    while len(nums) < 3:
        nums.append(0)
    is_final = 0 if pre_part.strip() else 1
    return (tuple(nums), is_final, pre_part.strip().lower())


def is_newer_version(candidate_tag: str, current_version: str) -> bool:
    """Retourne True uniquement si `candidate_tag` est strictement plus récent que `current_version`."""
    cand_nums, cand_final, cand_pre = parse_version(candidate_tag)
    cur_nums, cur_final, cur_pre = parse_version(current_version)
    max_len = max(len(cand_nums), len(cur_nums))
    c_pad = cand_nums + (0,) * (max_len - len(cand_nums))
    k_pad = cur_nums + (0,) * (max_len - len(cur_nums))
    if c_pad != k_pad:
        return c_pad > k_pad
    if cand_final != cur_final:
        return cand_final > cur_final
    if cand_final == 0 and cand_pre != cur_pre:
        return cand_pre > cur_pre
    return False


def find_windows_installer_asset(assets: Any) -> Optional[Tuple[str, str, int]]:
    """Recherche un installateur Windows (.exe) parmi les assets de la GitHub Release.
    Privilégie un fichier contenant 'setup' ou 'installer', puis tout autre .exe."""
    if not isinstance(assets, list):
        return None
    preferred: Optional[Tuple[str, str, int]] = None
    fallback: Optional[Tuple[str, str, int]] = None
    for item in assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        url = str(item.get("browser_download_url") or "").strip()
        try:
            size = max(0, int(item.get("size") or 0))
        except (TypeError, ValueError):
            size = 0
        if not name or not url or not name.lower().endswith(".exe"):
            continue
        low = name.lower()
        if "setup" in low or "installer" in low or "install" in low:
            preferred = (name, url, size)
            break
        if fallback is None:
            fallback = (name, url, size)
    return preferred or fallback


# ==============================================================================
# THREAD D'ARRIÈRE-PLAN : INTERROGATION GITHUB RELEASES (TIMEOUT 3 S)
# ==============================================================================
class UpdateCheckThread(QThread):
    """Interroge l'API GitHub Releases en arrière-plan sans jamais bloquer l'interface.
    Timeout court (3 s) pour échouer instantanément et silencieusement hors ligne."""

    sig_update_available = pyqtSignal(dict)
    sig_up_to_date = pyqtSignal(str)
    sig_check_failed = pyqtSignal(str)

    def __init__(self, current_version: str, manual: bool = False, parent=None):
        super().__init__(parent)
        self.current_version = str(current_version or "1.2.2")
        self.manual = bool(manual)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        if self._cancelled:
            return
        try:
            req = urllib.request.Request(
                GITHUB_LATEST_RELEASE_API,
                headers={
                    "User-Agent": f"QStack/{self.current_version}",
                    "Accept": "application/vnd.github+json",
                },
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
                if self._cancelled:
                    return
                raw = resp.read(512 * 1024)
            data = json.loads(raw.decode("utf-8", errors="replace"))
            if not isinstance(data, dict):
                self.sig_check_failed.emit("Réponse GitHub invalide.")
                return

            tag_name = str(data.get("tag_name") or "").strip()
            if not tag_name:
                self.sig_check_failed.emit("Aucune release publiée trouvée.")
                return

            if is_newer_version(tag_name, self.current_version):
                win_asset = find_windows_installer_asset(data.get("assets"))
                info = {
                    "tag_name": tag_name,
                    "version": normalize_version_tag(tag_name),
                    "current_version": self.current_version,
                    "release_name": str(data.get("name") or tag_name).strip(),
                    "body": str(data.get("body") or "").strip(),
                    "html_url": str(data.get("html_url") or GITHUB_RELEASES_HTML_URL).strip(),
                    "installer_name": win_asset[0] if win_asset else "",
                    "installer_url": win_asset[1] if win_asset else "",
                    "installer_size": win_asset[2] if win_asset else 0,
                    "manual": self.manual,
                }
                if not self._cancelled:
                    self.sig_update_available.emit(info)
            else:
                if not self._cancelled:
                    self.sig_up_to_date.emit(tag_name)
        except urllib.error.HTTPError as exc:
            if not self._cancelled:
                self.sig_check_failed.emit(f"HTTP {exc.code} ({exc.reason})")
        except Exception as exc:
            if not self._cancelled:
                self.sig_check_failed.emit(str(exc) or "Réseau indisponible")


# ==============================================================================
# THREAD DE TÉLÉCHARGEMENT STREAMING DE L'INSTALLATEUR WINDOWS (.EXE)
# ==============================================================================
class UpdateDownloadThread(QThread):
    """Télécharge l'installateur Windows (.exe) dans le dossier temporaire avec progression."""

    sig_progress = pyqtSignal(int, int)   # (octets_recus, octets_totaux)
    sig_finished = pyqtSignal(str)       # chemin local vérifié
    sig_failed = pyqtSignal(str)         # message d'erreur

    def __init__(self, url: str, filename: str, expected_size: int = 0, current_version: str = "1.2.2", parent=None):
        super().__init__(parent)
        self.url = str(url or "").strip()
        self.filename = str(filename or "QStack-Setup.exe").strip()
        self.expected_size = max(0, int(expected_size or 0))
        self.current_version = str(current_version or "1.2.2")
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(self.filename)) or "QStack-Setup.exe"
        if not safe_name.lower().endswith(".exe"):
            safe_name += ".exe"
        dest_dir = os.path.join(tempfile.gettempdir(), "QStack_Updates")
        dest_path = os.path.join(dest_dir, safe_name)
        part_path = dest_path + ".part"
        try:
            os.makedirs(dest_dir, exist_ok=True)
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass

            req = urllib.request.Request(
                self.url,
                headers={"User-Agent": f"QStack/{self.current_version}"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT_SEC) as resp:
                total = self.expected_size
                hdr_len = resp.headers.get("Content-Length")
                if hdr_len:
                    try:
                        total = max(total, int(hdr_len))
                    except ValueError:
                        pass
                received = 0
                self.sig_progress.emit(0, total)
                with open(part_path, "wb") as out_f:
                    while True:
                        if self._cancelled:
                            break
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        received += len(chunk)
                        self.sig_progress.emit(received, total)

            if self._cancelled:
                try:
                    if os.path.exists(part_path):
                        os.remove(part_path)
                except OSError:
                    pass
                self.sig_failed.emit("Téléchargement annulé par l'utilisateur.")
                return

            if not os.path.isfile(part_path) or os.path.getsize(part_path) <= 0:
                self.sig_failed.emit("Le fichier téléchargé est vide ou introuvable.")
                return

            if total > 0 and os.path.getsize(part_path) < total:
                try:
                    os.remove(part_path)
                except OSError:
                    pass
                self.sig_failed.emit("Téléchargement incomplet : veuillez réessayer.")
                return

            os.replace(part_path, dest_path)
            if not os.path.isfile(dest_path) or os.path.getsize(dest_path) <= 0:
                self.sig_failed.emit("Impossible de valider le fichier installateur téléchargé.")
                return

            self.sig_finished.emit(dest_path)
        except Exception as exc:
            try:
                if os.path.exists(part_path):
                    os.remove(part_path)
            except OSError:
                pass
            self.sig_failed.emit(f"Échec du téléchargement : {exc}")


# ==============================================================================
# BOÎTE DE DIALOGUE : MISE À JOUR DISPONIBLE (3 CHOIX)
# ==============================================================================
class UpdateAvailableDialog(QDialog):
    """Présente la nouvelle version disponible, ses notes de version et 3 actions claires :
    - Mettre à jour maintenant (RESULT_UPDATE)
    - Plus tard (RESULT_LATER)
    - Ignorer cette version (RESULT_IGNORE)"""

    RESULT_LATER = 0
    RESULT_UPDATE = 1
    RESULT_IGNORE = 2

    def __init__(self, release_info: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.release_info = dict(release_info or {})
        self.user_choice: int = self.RESULT_LATER

        tag = self.release_info.get("tag_name") or ""
        cur = self.release_info.get("current_version") or ""
        rel_name = self.release_info.get("release_name") or tag
        body = self.release_info.get("body") or "Aucune note de version détaillée pour cette release."
        has_win_exe = bool(sys.platform == "win32" and self.release_info.get("installer_url"))

        self.setWindowTitle("Mise à jour QStack disponible")
        self.setMinimumSize(540, 400)
        self.resize(580, 440)
        self.setStyleSheet("""
            QDialog {
                background-color: #1B1D23;
                color: #F1F5F9;
            }
            QLabel {
                background: transparent;
                border: none;
            }
            QTextBrowser {
                background-color: #15171D;
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
                padding: 8px 10px;
                font-size: 12px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # En-tête visuel
        hdr_frame = QFrame(self)
        hdr_frame.setStyleSheet("""
            QFrame {
                background-color: #23262F;
                border: 1px solid rgba(144, 205, 244, 0.35);
                border-radius: 10px;
            }
        """)
        hv = QVBoxLayout(hdr_frame)
        hv.setContentsMargins(14, 12, 14, 12)
        hv.setSpacing(4)

        lbl_title = QLabel(f"✨ Nouvelle version de QStack disponible : {tag}", hdr_frame)
        lbl_title.setStyleSheet("color: #90CDF4; font-size: 15px; font-weight: 700;")
        hv.addWidget(lbl_title)

        sub_txt = f"Version installée : v{normalize_version_tag(cur)}   →   Nouvelle version : {rel_name}"
        lbl_sub = QLabel(sub_txt, hdr_frame)
        lbl_sub.setStyleSheet("color: #A7F3D0; font-size: 12px; font-weight: 600;")
        hv.addWidget(lbl_sub)

        if has_win_exe:
            inst_name = self.release_info.get("installer_name") or "Installateur Windows (.exe)"
            inst_sz = int(self.release_info.get("installer_size") or 0)
            sz_txt = f" ({inst_sz / (1024 * 1024):.1f} Mo)" if inst_sz > 0 else ""
            hint_txt = f"Installateur prêt à télécharger : {inst_name}{sz_txt}"
        else:
            hint_txt = "Le clic sur « Mettre à jour maintenant » ouvrira la page GitHub de la Release."
        lbl_hint = QLabel(hint_txt, hdr_frame)
        lbl_hint.setStyleSheet("color: #94A3B8; font-size: 11px;")
        hv.addWidget(lbl_hint)
        layout.addWidget(hdr_frame)

        lbl_notes = QLabel("Notes de version :", self)
        lbl_notes.setStyleSheet("color: #E2E8F0; font-size: 12px; font-weight: 700;")
        layout.addWidget(lbl_notes)

        notes_view = QTextBrowser(self)
        notes_view.setOpenExternalLinks(True)
        try:
            notes_view.setMarkdown(body)
        except Exception:
            notes_view.setPlainText(body)
        layout.addWidget(notes_view, 1)

        # Boutons (3 choix demandés)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_ignore = QPushButton("Ignorer cette version", self)
        btn_ignore.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ignore.setToolTip(f"Ne plus proposer la version {tag} au démarrage")
        btn_ignore.setStyleSheet("""
            QPushButton {
                background-color: #23262F;
                color: #94A3B8;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #2E323F; color: #F1F5F9; }
        """)
        btn_ignore.clicked.connect(self._choose_ignore)
        btn_row.addWidget(btn_ignore)

        btn_row.addStretch(1)

        btn_later = QPushButton("Plus tard", self)
        btn_later.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_later.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 7px;
                padding: 7px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #363C4D; }
        """)
        btn_later.clicked.connect(self._choose_later)
        btn_row.addWidget(btn_later)

        btn_update = QPushButton("⬇ Mettre à jour maintenant", self)
        btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_update.setDefault(True)
        btn_update.setStyleSheet("""
            QPushButton {
                background-color: #22543D;
                color: #F0FFF4;
                border: 1px solid #68D391;
                border-radius: 7px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #2A684B; border-color: #9AE6B4; }
        """)
        btn_update.clicked.connect(self._choose_update)
        btn_row.addWidget(btn_update)

        layout.addLayout(btn_row)

    def _choose_update(self):
        self.user_choice = self.RESULT_UPDATE
        self.accept()

    def _choose_later(self):
        self.user_choice = self.RESULT_LATER
        self.reject()

    def _choose_ignore(self):
        self.user_choice = self.RESULT_IGNORE
        self.accept()


# ==============================================================================
# BOÎTE DE DIALOGUE : TÉLÉCHARGEMENT AVEC BARRE DE PROGRESSION
# ==============================================================================
class UpdateDownloadDialog(QDialog):
    """Télécharge l'installateur Windows (.exe) en arrière-plan avec barre de progression et annulation."""

    def __init__(self, url: str, filename: str, expected_size: int = 0, current_version: str = "1.2.2", parent=None):
        super().__init__(parent)
        self.downloaded_path: str = ""
        self.error_message: str = ""
        self.setWindowTitle("Téléchargement de la mise à jour QStack")
        self.setMinimumWidth(450)
        self.setModal(True)
        self.setStyleSheet("""
            QDialog {
                background-color: #1B1D23;
                color: #F1F5F9;
            }
            QLabel { background: transparent; border: none; }
            QProgressBar {
                background-color: #14171F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                height: 18px;
                text-align: center;
                color: #F8FAFC;
                font-size: 11px;
                font-weight: 700;
            }
            QProgressBar::chunk {
                background-color: #2A684B;
                border-radius: 5px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        lbl_head = QLabel(f"⬇ Téléchargement de {filename}...", self)
        lbl_head.setStyleSheet("color: #90CDF4; font-size: 13px; font-weight: 700;")
        layout.addWidget(lbl_head)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100 if expected_size > 0 else 0)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        self.lbl_status = QLabel("Connexion à GitHub Releases...", self)
        self.lbl_status.setStyleSheet("color: #94A3B8; font-size: 11px;")
        layout.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton("Annuler", self)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._on_cancel)
        btn_row.addWidget(self.btn_cancel)
        layout.addLayout(btn_row)

        self._worker = UpdateDownloadThread(
            url=url,
            filename=filename,
            expected_size=expected_size,
            current_version=current_version,
            parent=self,
        )
        self._worker.sig_progress.connect(self._on_progress)
        self._worker.sig_finished.connect(self._on_finished)
        self._worker.sig_failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, received: int, total: int):
        mb_rx = received / (1024.0 * 1024.0)
        if total > 0:
            pct = max(0, min(100, int(round((received / float(total)) * 100.0))))
            if self.progress_bar.maximum() != 100:
                self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            mb_tot = total / (1024.0 * 1024.0)
            self.lbl_status.setText(f"{mb_rx:.1f} Mo / {mb_tot:.1f} Mo ({pct} %)")
        else:
            if self.progress_bar.maximum() != 0:
                self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(f"{mb_rx:.1f} Mo téléchargés...")

    def _on_finished(self, local_path: str):
        self.downloaded_path = local_path
        self.accept()

    def _on_failed(self, err: str):
        self.error_message = err
        self.reject()

    def _on_cancel(self):
        self.btn_cancel.setEnabled(False)
        self.lbl_status.setText("Annulation en cours...")
        if self._worker.isRunning():
            self._worker.cancel()

    def closeEvent(self, event):
        if self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(1500)
        super().closeEvent(event)


# ==============================================================================
# UTILITAIRES DE LANCEMENT (WINDOWS .EXE / NAVIGATEUR MACOS & LINUX)
# ==============================================================================
def open_release_in_browser(url: str) -> bool:
    target = str(url or GITHUB_RELEASES_HTML_URL).strip() or GITHUB_RELEASES_HTML_URL
    try:
        if QDesktopServices.openUrl(QUrl(target)):
            return True
    except Exception:
        pass
    try:
        return bool(webbrowser.open(target))
    except Exception:
        return False


def launch_windows_installer(installer_path: str) -> bool:
    """Lance l'installateur Windows (.exe) en processus détaché via subprocess.Popen
    (avec repli os.startfile en cas de demande d'élévation UAC)."""
    if not installer_path or not os.path.isfile(installer_path) or os.path.getsize(installer_path) <= 0:
        return False
    try:
        kwargs: Dict[str, Any] = {"close_fds": True}
        if sys.platform == "win32":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if flags:
                kwargs["creationflags"] = flags
        subprocess.Popen([installer_path], **kwargs)
        return True
    except OSError:
        if sys.platform == "win32" and hasattr(os, "startfile"):
            try:
                os.startfile(installer_path)  # type: ignore[attr-defined]
                return True
            except Exception:
                return False
        return False
    except Exception:
        return False
