# -*- coding: utf-8 -*-
"""
QStack - Outils de régie terrain :
- GoToCueDialog (Ctrl+G) : saut rapide au numéro de Cue avec aperçu instantané et pré-chargement
- SchedulerDialog : Planificateur horaire (déclenchement automatique d'une Cue à HH:MM:SS)
- export_cue_sheet_html / export_cue_sheet_csv : Export du Conducteur régie imprimable (HTML / CSV)
"""

import csv
import html
import os
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QTime, QTimer
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
)

from models import Cue, ProjectModel


# ==============================================================================
# DIALOGUE GO TO CUE (CTRL+G)
# ==============================================================================
class GoToCueDialog(QDialog):
    """Dialogue compact permettant de saisir un numéro de Cue pour positionner immédiatement
    la sélection et le curseur Standby (et optionnellement déclencher GO)."""

    def __init__(self, model: ProjectModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.selected_cue_index: int = -1
        self.trigger_immediately: bool = False

        self.setWindowTitle("Go To Cue (Ctrl+G)")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setStyleSheet("""
            QDialog {
                background-color: #141923;
                color: #E2E8F0;
            }
            QLabel {
                color: #CBD5E1;
            }
            QLineEdit {
                background-color: #0F141C;
                color: #F8FAFC;
                border: 2px solid #3B82F6;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 16pt;
                font-weight: bold;
            }
            QPushButton {
                background-color: #243042;
                color: #E2E8F0;
                border: 1px solid #334155;
                border-radius: 5px;
                padding: 7px 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #334155;
            }
            QPushButton#btnPrimary {
                background-color: #2563EB;
                border: 1px solid #3B82F6;
                color: #FFFFFF;
            }
            QPushButton#btnPrimary:hover {
                background-color: #1D4ED8;
            }
            QPushButton#btnGoNow {
                background-color: #16A34A;
                border: 1px solid #22C55E;
                color: #FFFFFF;
            }
            QPushButton#btnGoNow:hover {
                background-color: #15803D;
            }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        lbl_title = QLabel("Aller à la Cue n° :")
        lbl_title.setStyleSheet("font-size: 11pt; font-weight: bold; color: #F1F5F9;")
        lay.addWidget(lbl_title)

        self.ed_num = QLineEdit()
        self.ed_num.setPlaceholderText("Ex : 12 (Entrée = positionner Standby)")
        self.ed_num.textChanged.connect(self._update_preview)
        self.ed_num.returnPressed.connect(self._accept_standby)
        lay.addWidget(self.ed_num)

        self.lbl_preview = QLabel("Saisissez un numéro de Cue jouable...")
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet(
            "background-color: #1E2532; border: 1px solid #334155; border-radius: 5px;"
            " padding: 8px 10px; color: #94A3B8; font-size: 9.5pt;"
        )
        lay.addWidget(self.lbl_preview)

        hint = QLabel("Astuce : En dehors des champs texte, tapez directement un numéro puis Entrée dans la conduite.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 8.5pt;")
        lay.addWidget(hint)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Annuler (Échap)")
        btn_cancel.clicked.connect(self.reject)
        self.btn_standby = QPushButton("Positionner Standby (Entrée)")
        self.btn_standby.setObjectName("btnPrimary")
        self.btn_standby.setDefault(True)
        self.btn_standby.clicked.connect(self._accept_standby)
        self.btn_go = QPushButton("Aller + GO")
        self.btn_go.setObjectName("btnGoNow")
        self.btn_go.clicked.connect(self._accept_go_now)
        btn_row.addWidget(btn_cancel)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_go)
        btn_row.addWidget(self.btn_standby)
        lay.addLayout(btn_row)

        self._update_preview("")
        self.ed_num.setFocus()

    def _update_preview(self, text: str):
        raw = (text or "").strip()
        if not raw:
            playable_count = sum(1 for c in self.model.cues if c.is_playable())
            self.selected_cue_index = -1
            self.lbl_preview.setText(f"{playable_count} Cue(s) jouable(s) dans le projet.")
            self.lbl_preview.setStyleSheet(
                "background-color: #1E2532; border: 1px solid #334155; border-radius: 5px;"
                " padding: 8px 10px; color: #94A3B8; font-size: 9.5pt;"
            )
            self.btn_standby.setEnabled(False)
            self.btn_go.setEnabled(False)
            return

        idx = self.model.find_cue_index_by_num(raw)
        if 0 <= idx < len(self.model.cues):
            cue = self.model.cues[idx]
            self.selected_cue_index = idx
            note_part = f"\nNote : {cue.notes.strip()[:120]}" if (cue.notes or "").strip() else ""
            self.lbl_preview.setText(
                f"Cue {cue.num} — {cue.name}  [{cue.display_type()}]\n"
                f"Cible : {cue.display_target()}{note_part}"
            )
            self.lbl_preview.setStyleSheet(
                "background-color: #162B20; border: 1px solid #22C55E; border-radius: 5px;"
                " padding: 8px 10px; color: #DCFCE7; font-size: 9.5pt; font-weight: bold;"
            )
            self.btn_standby.setEnabled(True)
            self.btn_go.setEnabled(True)
        else:
            self.selected_cue_index = -1
            self.lbl_preview.setText(f"Aucune Cue jouable portant le numéro « {raw} ».")
            self.lbl_preview.setStyleSheet(
                "background-color: #2B181A; border: 1px solid #EF4444; border-radius: 5px;"
                " padding: 8px 10px; color: #FECACA; font-size: 9.5pt;"
            )
            self.btn_standby.setEnabled(False)
            self.btn_go.setEnabled(False)

    def _accept_standby(self):
        if 0 <= self.selected_cue_index < len(self.model.cues):
            self.trigger_immediately = False
            self.accept()

    def _accept_go_now(self):
        if 0 <= self.selected_cue_index < len(self.model.cues):
            self.trigger_immediately = True
            self.accept()


# ==============================================================================
# PLANIFICATEUR HORAIRE (TIME SCHEDULER)
# ==============================================================================
class SchedulerDialog(QDialog):
    """Fenêtre de configuration du Planificateur horaire : permet d'associer une heure fixe (HH:MM:SS)
    à une Cue pour un déclenchement automatique (salle, expo, top horaire précis)."""

    def __init__(self, model: ProjectModel, fired_log: Optional[Dict[str, str]] = None, parent=None):
        super().__init__(parent)
        self.model = model
        self.fired_log: Dict[str, str] = fired_log if fired_log is not None else {}

        self.setWindowTitle("Planificateur horaire — Déclenchements automatiques")
        self.setMinimumSize(680, 440)
        self.setStyleSheet("""
            QDialog {
                background-color: #141923;
                color: #E2E8F0;
            }
            QLabel {
                color: #CBD5E1;
            }
            QTableWidget {
                background-color: #0F141C;
                color: #E2E8F0;
                gridline-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 5px;
                selection-background-color: #1E3A5F;
            }
            QHeaderView::section {
                background-color: #1E2532;
                color: #CBD5E1;
                padding: 6px;
                border: 1px solid #2C3546;
                font-weight: bold;
            }
            QTimeEdit, QComboBox, QLineEdit {
                background-color: #0F141C;
                color: #F8FAFC;
                border: 1px solid #334155;
                border-radius: 4px;
                padding: 5px 8px;
            }
            QPushButton {
                background-color: #243042;
                color: #E2E8F0;
                border: 1px solid #334155;
                border-radius: 5px;
                padding: 6px 12px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #334155;
            }
            QPushButton#btnAdd {
                background-color: #2563EB;
                border: 1px solid #3B82F6;
                color: #FFFFFF;
            }
            QPushButton#btnAdd:hover {
                background-color: #1D4ED8;
            }
            QPushButton#btnDel {
                background-color: #7F1D1D;
                border: 1px solid #EF4444;
                color: #FEE2E2;
            }
            QPushButton#btnDel:hover {
                background-color: #991B1B;
            }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        # Bandeau supérieur : activation globale + horloge murale live
        top_frame = QFrame()
        top_frame.setStyleSheet(
            "QFrame { background-color: #1C2331; border: 1px solid #334155; border-radius: 6px; padding: 6px; }"
        )
        top_row = QHBoxLayout(top_frame)
        top_row.setContentsMargins(10, 6, 10, 6)

        self.chk_enabled = QCheckBox("Activer le planificateur horaire (déclenchement auto à l'heure exacte)")
        self.chk_enabled.setChecked(bool(self.model.scheduler_enabled))
        self.chk_enabled.setStyleSheet("font-weight: bold; font-size: 10pt; color: #F8FAFC;")
        self.chk_enabled.toggled.connect(self._on_toggle_enabled)
        top_row.addWidget(self.chk_enabled)
        top_row.addStretch()

        self.lbl_clock = QLabel(datetime.now().strftime("Heure système : %H:%M:%S"))
        self.lbl_clock.setStyleSheet(
            "font-family: 'Consolas', monospace; font-size: 11pt; font-weight: bold; color: #38BDF8;"
        )
        top_row.addWidget(self.lbl_clock)
        lay.addWidget(top_frame)

        # Ligne d'ajout d'un événement horaire
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        add_row.addWidget(QLabel("Heure (HH:MM:SS) :"))
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm:ss")
        now_t = QTime.currentTime().addSecs(60)
        self.time_edit.setTime(QTime(now_t.hour(), now_t.minute(), 0))
        add_row.addWidget(self.time_edit)

        add_row.addWidget(QLabel("Cue cible :"))
        self.cb_cue = QComboBox()
        self.cb_cue.setMinimumWidth(230)
        self._populate_cue_combo()
        add_row.addWidget(self.cb_cue, 1)

        self.ed_label = QLineEdit()
        self.ed_label.setPlaceholderText("Libellé optionnel (ex: Ouverture portes)")
        add_row.addWidget(self.ed_label, 1)

        btn_add = QPushButton("+ Planifier")
        btn_add.setObjectName("btnAdd")
        btn_add.clicked.connect(self._on_add_event)
        add_row.addWidget(btn_add)
        lay.addLayout(add_row)

        # Tableau des déclenchements programmés
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Actif", "Heure", "Cue cible", "Libellé", "État"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.table, 1)

        # Boutons bas
        bot_row = QHBoxLayout()
        btn_del = QPushButton("Supprimer la ligne")
        btn_del.setObjectName("btnDel")
        btn_del.clicked.connect(self._on_remove_selected)
        btn_reset = QPushButton("Réarmer tous les tops du jour")
        btn_reset.clicked.connect(self._on_reset_fired)
        btn_close = QPushButton("Fermer")
        btn_close.clicked.connect(self.accept)
        bot_row.addWidget(btn_del)
        bot_row.addWidget(btn_reset)
        bot_row.addStretch()
        bot_row.addWidget(btn_close)
        lay.addLayout(bot_row)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(500)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start()

        self.model.scheduler_changed.connect(self._refresh_table)
        self._refresh_table()

    def _populate_cue_combo(self):
        self.cb_cue.clear()
        for c in self.model.cues:
            if c.is_playable():
                self.cb_cue.addItem(f"Cue {c.num} — {c.name} [{c.display_type()}]", c.id)

    def _tick_clock(self):
        self.lbl_clock.setText(datetime.now().strftime("Heure système : %H:%M:%S"))
        self._refresh_status_column()

    def _on_toggle_enabled(self, checked: bool):
        self.model.set_scheduler_enabled(bool(checked))

    def _on_add_event(self):
        if self.cb_cue.count() == 0:
            return
        cue_id = str(self.cb_cue.currentData() or "")
        cue = self.model.get_cue_by_id(cue_id)
        if cue is None:
            return
        t_str = self.time_edit.time().toString("HH:mm:ss")
        lbl = self.ed_label.text().strip() or cue.name
        self.model.add_scheduled_event(time_hms=t_str, cue_id=cue.id, cue_num=cue.num, label=lbl, enabled=True)
        self.ed_label.clear()
        self._refresh_table()

    def _on_remove_selected(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.model.scheduled_events):
            ev_id = str(self.model.scheduled_events[row].get("id", ""))
            self.model.remove_scheduled_event(ev_id)
            self.fired_log.pop(ev_id, None)
            self._refresh_table()

    def _on_reset_fired(self):
        self.fired_log.clear()
        self._refresh_status_column()
        self.model.log("⏰ Planificateur : tous les déclenchements horaires du jour ont été réarmés.")

    def _on_row_check_toggled(self, event_id: str, checked: bool):
        for ev in self.model.scheduled_events:
            if str(ev.get("id", "")) == event_id:
                if bool(ev.get("enabled", True)) != bool(checked):
                    self.model.push_undo_state("Activation événement horaire")
                    ev["enabled"] = bool(checked)
                    self.model.scheduler_changed.emit()
                break

    def _refresh_table(self):
        self.chk_enabled.blockSignals(True)
        self.chk_enabled.setChecked(bool(self.model.scheduler_enabled))
        self.chk_enabled.blockSignals(False)

        events = self.model.scheduled_events
        self.table.setRowCount(len(events))
        for r, ev in enumerate(events):
            ev_id = str(ev.get("id", ""))
            chk = QCheckBox()
            chk.setChecked(bool(ev.get("enabled", True)))
            chk.toggled.connect(lambda state, eid=ev_id: self._on_row_check_toggled(eid, state))
            cell_w = QFrame()
            cell_l = QHBoxLayout(cell_w)
            cell_l.setContentsMargins(0, 0, 0, 0)
            cell_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell_l.addWidget(chk)
            self.table.setCellWidget(r, 0, cell_w)

            it_time = QTableWidgetItem(str(ev.get("time_hms", "00:00:00")))
            it_time.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_time.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
            self.table.setItem(r, 1, it_time)

            cue = self.model.get_cue_by_id(str(ev.get("cue_id", ""))) or self.model.get_cue_by_num(str(ev.get("cue_num", "")))
            if cue is not None:
                cue_txt = f"Cue {cue.num} — {cue.name}"
            else:
                cue_txt = f"⚠ Cue {ev.get('cue_num', '?')} introuvable"
            self.table.setItem(r, 2, QTableWidgetItem(cue_txt))
            self.table.setItem(r, 3, QTableWidgetItem(str(ev.get("label", ""))))
            self.table.setItem(r, 4, QTableWidgetItem(""))

        self._refresh_status_column()

    def _refresh_status_column(self):
        today = datetime.now().strftime("%Y-%m-%d")
        for r, ev in enumerate(self.model.scheduled_events):
            if r >= self.table.rowCount():
                break
            ev_id = str(ev.get("id", ""))
            it = self.table.item(r, 4)
            if it is None:
                it = QTableWidgetItem("")
                self.table.setItem(r, 4, it)
            if not ev.get("enabled", True):
                it.setText("Désactivé")
                it.setForeground(QColor("#64748B"))
            elif self.fired_log.get(ev_id, "").startswith(today):
                fired_time = self.fired_log[ev_id].split(" ")[-1]
                it.setText(f"✓ Lancé ({fired_time})")
                it.setForeground(QColor("#4ADE80"))
            elif self.model.scheduler_enabled:
                it.setText("Armé (En attente)")
                it.setForeground(QColor("#38BDF8"))
            else:
                it.setText("En veille (Planif. OFF)")
                it.setForeground(QColor("#F59E0B"))


# ==============================================================================
# EXPORT CONDUCTEUR RÉGIE (HTML IMPRIMABLE & CSV EXCEL)
# ==============================================================================
def _format_outbound_summary(cue: Cue) -> str:
    """Retourne un résumé compact des sorties externes (OSC, Art-Net DMX, MIDI) configurées sur la Cue."""
    parts: List[str] = []
    if cue.cue_type in ("OSC", "OSC/Art-Net") or getattr(cue, "send_osc_on_trigger", False):
        if (cue.osc_address or "").strip():
            parts.append(f"OSC {cue.osc_address} ({cue.osc_ip}:{cue.osc_port})")
    if cue.cue_type in ("OSC", "OSC/Art-Net") or getattr(cue, "send_artnet_on_trigger", False):
        parts.append(f"DMX U{cue.artnet_universe}.Ch{cue.artnet_channel}={cue.artnet_value}")
    if getattr(cue, "send_midi_on_trigger", False):
        mtype = str(getattr(cue, "midi_out_type", "Note") or "Note")
        mch = int(getattr(cue, "midi_out_channel", 1) or 1)
        mnum = int(getattr(cue, "midi_out_number", 60) or 0)
        mval = int(getattr(cue, "midi_out_value", 127) or 0)
        if mtype.upper() == "PC":
            parts.append(f"MIDI PC#{mnum} Ch{mch}")
        else:
            parts.append(f"MIDI {mtype}#{mnum}={mval} Ch{mch}")
    return " | ".join(parts)


def _format_fades_summary(cue: Cue) -> str:
    if cue.is_chapter():
        return ""
    if cue.cue_type == "Fade":
        return f"{cue.duration:.1f}s ({cue.fade_curve})"
    parts: List[str] = []
    if cue.fade_in_duration > 0.01:
        parts.append(f"In {cue.fade_in_duration:.1f}s")
    if cue.fade_out_duration > 0.01:
        parts.append(f"Out {cue.fade_out_duration:.1f}s")
    return " / ".join(parts) if parts else "—"


def export_cue_sheet_csv(model: ProjectModel, out_path: str) -> Tuple[int, int]:
    """Exporte le conducteur complet en CSV (UTF-8 avec BOM, séparateur ';' compatible Excel FR).
    Retourne (nb_cues_jouables, nb_chapitres)."""
    playable_cnt = 0
    chapter_cnt = 0
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writer.writerow([
            "N°",
            "Type",
            "Nom de la Cue / Chapitre",
            "Pré-Wait (s)",
            "Durée",
            "Fade In / Out",
            "Gain / Trim (dB)",
            "Cible / Fichier",
            "Action suivante",
            "Sorties (OSC / Art-Net / MIDI)",
            "Note de régie",
        ])
        for cue in model.cues:
            if cue.is_chapter():
                chapter_cnt += 1
                writer.writerow([
                    "§",
                    "CHAPITRE",
                    cue.name.upper(),
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    (cue.notes or "").replace("\r\n", " ").replace("\n", " "),
                ])
                continue
            playable_cnt += 1
            gain_txt = ""
            if cue.cue_type in ("Audio", "Vidéo"):
                trim = float(getattr(cue, "trim_db", 0.0) or 0.0)
                trim_part = f" (Trim {trim:+.1f} dB)" if abs(trim) > 0.05 else ""
                gain_txt = f"{cue.volume_db:+.1f} dB{trim_part}"
            writer.writerow([
                cue.num,
                cue.display_type(),
                cue.name,
                f"{cue.pre_wait:.2f}" if cue.pre_wait > 0 else "0",
                cue.display_duration(),
                _format_fades_summary(cue),
                gain_txt,
                cue.display_target(),
                cue.display_next_action(),
                _format_outbound_summary(cue),
                (cue.notes or "").replace("\r\n", " | ").replace("\n", " | "),
            ])
    return playable_cnt, chapter_cnt


def export_cue_sheet_html(model: ProjectModel, out_path: str) -> Tuple[int, int]:
    """Exporte un Conducteur régie HTML autonome prêt à imprimer (@media print, fond clair haute lisibilité,
    bandeaux Chapitres colorés et Notes de régie en gros caractères gras)."""
    playable_cues = [c for c in model.cues if c.is_playable()]
    chapter_cnt = sum(1 for c in model.cues if c.is_chapter())
    total_dur = sum(max(0.0, float(c.duration or 0.0)) for c in playable_cues if c.cue_type in ("Audio", "Vidéo", "Wait", "Fade"))
    proj_title = html.escape(os.path.splitext(model.project_name or "Conducteur_QStack")[0])
    gen_date = datetime.now().strftime("%d/%m/%Y à %H:%M")

    type_colors = {
        "Audio": "#1D4ED8",
        "Vidéo": "#7C3AED",
        "Image": "#0F766E",
        "Fade": "#C2410C",
        "OSC": "#0369A1",
        "OSC/Art-Net": "#0369A1",
        "Wait": "#475569",
        "Macro": "#6D28D9",
    }

    rows_html: List[str] = []
    for cue in model.cues:
        if cue.is_chapter():
            ch_bg = html.escape(str(getattr(cue, "chapter_color", "#2A4365") or "#2A4365"))
            ch_note = html.escape((cue.notes or "").strip()).replace("\n", "<br>")
            note_sub = f'<div class="chapter-note">{ch_note}</div>' if ch_note else ""
            rows_html.append(
                f'<tr class="chapter-row" style="background-color: {ch_bg};">'
                f'<td colspan="8"><div class="chapter-title">§ {html.escape(cue.name)}</div>{note_sub}</td>'
                f'</tr>'
            )
            continue

        badge_col = type_colors.get(cue.cue_type, "#334155")
        pre_txt = f"{cue.pre_wait:.1f}s" if cue.pre_wait > 0.01 else "—"
        dur_txt = html.escape(cue.display_duration())
        fade_txt = html.escape(_format_fades_summary(cue))
        target_txt = html.escape(cue.display_target())
        out_txt = _format_outbound_summary(cue)
        out_badge = f'<div class="outbound">{html.escape(out_txt)}</div>' if out_txt else ""
        trim_val = float(getattr(cue, "trim_db", 0.0) or 0.0)
        gain_badge = ""
        if cue.cue_type in ("Audio", "Vidéo") and (abs(cue.volume_db) > 0.05 or abs(trim_val) > 0.05):
            trim_s = f" • Trim {trim_val:+.1f} dB" if abs(trim_val) > 0.05 else ""
            gain_badge = f'<div class="meta-sub">Vol {cue.volume_db:+.1f} dB{trim_s}</div>'

        raw_note = (cue.notes or "").strip()
        note_html = (
            f'<div class="cue-note">{html.escape(raw_note).replace(chr(10), "<br>")}</div>'
            if raw_note
            else '<span class="muted">—</span>'
        )
        rows_html.append(
            "<tr>"
            f'<td class="col-num">{html.escape(str(cue.num))}</td>'
            f'<td class="col-type"><span class="badge" style="background:{badge_col};">{html.escape(cue.display_type())}</span></td>'
            f'<td class="col-name"><strong>{html.escape(cue.name)}</strong>{gain_badge}</td>'
            f'<td class="col-time">{pre_txt}</td>'
            f'<td class="col-time">{dur_txt}</td>'
            f'<td class="col-time">{fade_txt}</td>'
            f'<td class="col-target">{target_txt}{out_badge}</td>'
            f'<td class="col-note">{note_html}</td>'
            "</tr>"
        )

    sched_html = ""
    enabled_sched = [ev for ev in model.scheduled_events if ev.get("enabled", True)]
    if enabled_sched:
        items = "".join(
            f"<li><strong>{html.escape(str(ev.get('time_hms', '')))}</strong> → "
            f"Cue {html.escape(str(ev.get('cue_num', '?')))} ({html.escape(str(ev.get('label', '')))})</li>"
            for ev in enabled_sched
        )
        sched_html = (
            '<div class="sched-box">'
            '<strong>⏰ Planificateur horaire :</strong>'
            f'<ul>{items}</ul>'
            '</div>'
        )

    doc = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Conducteur Régie — {proj_title}</title>
<style>
  @page {{
    size: A4 landscape;
    margin: 12mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", Arial, sans-serif;
    color: #0F172A;
    background: #FFFFFF;
    margin: 0;
    padding: 18px 22px;
    font-size: 10pt;
  }}
  header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    border-bottom: 3px solid #1E293B;
    padding-bottom: 10px;
    margin-bottom: 14px;
  }}
  h1 {{
    margin: 0;
    font-size: 18pt;
    color: #0F172A;
    letter-spacing: 0.3px;
  }}
  .subtitle {{
    color: #475569;
    font-size: 9.5pt;
    margin-top: 3px;
  }}
  .summary {{
    text-align: right;
    font-size: 9.5pt;
    color: #334155;
  }}
  .sched-box {{
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-left: 4px solid #2563EB;
    padding: 8px 12px;
    margin-bottom: 12px;
    border-radius: 4px;
    font-size: 9.5pt;
  }}
  .sched-box ul {{
    margin: 4px 0 0 18px;
    padding: 0;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }}
  thead th {{
    background: #1E293B;
    color: #F8FAFC;
    text-align: left;
    padding: 7px 8px;
    font-size: 9pt;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    border: 1px solid #1E293B;
  }}
  tbody td {{
    border: 1px solid #CBD5E1;
    padding: 7px 8px;
    vertical-align: top;
    word-wrap: break-word;
  }}
  tbody tr:nth-child(even):not(.chapter-row) {{
    background: #F8FAFC;
  }}
  tr.chapter-row td {{
    color: #FFFFFF;
    padding: 8px 12px;
    border-color: #1E293B;
  }}
  .chapter-title {{
    font-size: 11.5pt;
    font-weight: 800;
    letter-spacing: 0.6px;
    text-transform: uppercase;
  }}
  .chapter-note {{
    font-size: 9.5pt;
    margin-top: 3px;
    opacity: 0.92;
  }}
  .col-num {{
    width: 5%;
    text-align: center;
    font-weight: 800;
    font-size: 11pt;
    font-family: "Consolas", monospace;
  }}
  .col-type {{ width: 9%; text-align: center; }}
  .col-name {{ width: 17%; }}
  .col-time {{ width: 8%; font-family: "Consolas", monospace; font-size: 9pt; text-align: center; }}
  .col-target {{ width: 19%; font-size: 9pt; color: #334155; }}
  .col-note {{ width: 26%; }}
  .badge {{
    display: inline-block;
    color: #FFFFFF;
    padding: 2px 7px;
    border-radius: 10px;
    font-size: 8pt;
    font-weight: 700;
  }}
  .meta-sub {{
    font-size: 8.2pt;
    color: #475569;
    margin-top: 2px;
  }}
  .outbound {{
    margin-top: 3px;
    font-size: 8pt;
    color: #0369A1;
    font-family: "Consolas", monospace;
  }}
  .cue-note {{
    font-size: 10.5pt;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.35;
  }}
  .muted {{ color: #94A3B8; }}
  footer {{
    margin-top: 14px;
    font-size: 8.5pt;
    color: #64748B;
    display: flex;
    justify-content: space-between;
  }}
  @media print {{
    body {{ padding: 0; }}
    thead {{ display: table-header-group; }}
    tr {{ page-break-inside: avoid; }}
    .badge, tr.chapter-row td {{
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
  }}
</style>
</head>
<body>
  <header>
    <div>
      <h1>CONDUCTEUR RÉGIE — {proj_title}</h1>
      <div class="subtitle">Généré par QStack le {gen_date}</div>
    </div>
    <div class="summary">
      <strong>{len(playable_cues)}</strong> Cue(s) jouable(s) • <strong>{chapter_cnt}</strong> Chapitre(s)<br>
      Durée cumulée estimée : <strong>{Cue.format_time_long(total_dur)}</strong>
    </div>
  </header>
  {sched_html}
  <table>
    <thead>
      <tr>
        <th style="width:5%; text-align:center;">N°</th>
        <th style="width:9%; text-align:center;">Type</th>
        <th style="width:17%;">Nom de la Cue</th>
        <th style="width:8%; text-align:center;">Pré-Wait</th>
        <th style="width:8%; text-align:center;">Durée</th>
        <th style="width:8%; text-align:center;">Fades</th>
        <th style="width:19%;">Cible / Média / Sorties</th>
        <th style="width:26%;">Note de régie</th>
      </tr>
    </thead>
    <tbody>
      {"".join(rows_html) if rows_html else '<tr><td colspan="8" style="text-align:center; padding:18px; color:#64748B;">Aucune Cue dans ce projet.</td></tr>'}
    </tbody>
  </table>
  <footer>
    <span>QStack — Conduite Spectacle Audio / Vidéo / OSC / Art-Net / MIDI</span>
    <span>Imprimer via Ctrl+P (format A4 Paysage recommandé)</span>
  </footer>
</body>
</html>
"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return len(playable_cues), chapter_cnt
