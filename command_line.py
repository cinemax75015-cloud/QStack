# -*- coding: utf-8 -*-
"""
QStack v1.2 — Ligne de Commande (Command Line), Parseur de syntaxe pupitre lumière
(ETC Eos / grandMA2 / MagicQ) et Clavier virtuel (Keypad) escamotable / détachable.

Syntaxe souple insensible à la casse (ordre Objet -> Action ou Action -> Objet) :
  - Navigation / Lecture (autorisées sous Show Lock) :
      goto cue 10 | goto cue 10 go | cue 10 | cue 10 go | go
  - Suppression (1 seule étape Undo Ctrl+Z, bloquée sous Show Lock) :
      cue 2 thru 5 delete | delete cue 2 thru 5 | delete cue 4
  - Temps / Fondu / Delay (1 seule étape Undo Ctrl+Z, bloquées sous Show Lock) :
      cue 4 time 3.5 | cue 2 thru 8 fade 2 | cue 3 delay 1.5
  - Copie / Déplacement / Renommage (1 seule étape Undo Ctrl+Z, bloquées sous Show Lock) :
      cue 6 copy 12 | cue 6 move 12 | cue 3 label Nouveau Nom
"""

import copy
import re
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from models import Cue, ProjectModel


# ==============================================================================
# RÉSULTAT D'EXÉCUTION ET PARSEUR DE SYNTAXE LUMIÈRE
# ==============================================================================
@dataclass
class CommandResult:
    ok: bool
    status: str  # "ok", "error", "locked", "empty"
    message: str
    action: str = ""
    raw_command: str = ""


_INT_RE = re.compile(r"^\d+$")
_MUTATING_ACTIONS = {"delete", "time", "fade", "delay", "copy", "move", "label"}


def _parse_float_token(tok: str) -> Optional[float]:
    if not tok:
        return None
    cleaned = tok.strip().lower().rstrip("s")
    cleaned = cleaned.replace(",", ".")
    try:
        val = float(cleaned)
        if val >= 0.0:
            return round(val, 3)
    except ValueError:
        pass
    return None


def _parse_cue_selector_tokens(tokens: List[str]) -> Tuple[List[Tuple[str, ...]], List[str]]:
    """Extrait un sélecteur de Cues depuis le début de `tokens` :
    ex. ['cue', '2', 'thru', '5', 'delete'] -> ([('range', '2', '5')], ['delete'])
    ex. ['4', 'time', '3.5']                -> ([('single', '4')], ['time', '3.5'])
    ex. ['cue', '2', '+', '4', 'delete']    -> ([('single', '2'), ('single', '4')], ['delete'])
    """
    idx = 0
    n = len(tokens)
    if idx < n and tokens[idx].lower() in ("cue", "cues", "q"):
        idx += 1

    selectors: List[Tuple[str, ...]] = []
    while idx < n:
        tok = tokens[idx].strip()
        if not tok:
            idx += 1
            continue
        # Support format compact "2..5" ou "2-5"
        m_compact = re.match(r"^(\d+)(?:\.\.|-)(\d+)$", tok)
        if m_compact:
            selectors.append(("range", m_compact.group(1), m_compact.group(2)))
            idx += 1
        elif _INT_RE.match(tok):
            start_num = tok
            idx += 1
            # Vérifier 'thru' / 'through' / '-' suivi d'un numéro
            if idx < n and tokens[idx].lower() in ("thru", "through", "to", "-"):
                if idx + 1 < n and tokens[idx + 1].lower() in ("cue", "q") and idx + 2 < n and _INT_RE.match(tokens[idx + 2]):
                    selectors.append(("range", start_num, tokens[idx + 2]))
                    idx += 3
                elif idx + 1 < n and _INT_RE.match(tokens[idx + 1]):
                    selectors.append(("range", start_num, tokens[idx + 1]))
                    idx += 2
                else:
                    # 'thru' sans fin valide -> erreur de syntaxe
                    return [], tokens
            else:
                selectors.append(("single", start_num))
        else:
            break

        # Enchaînement optionnel '+' ou ',' pour sélection multiple (ex: cue 2 + 4 + 6)
        if idx < n and tokens[idx] in ("+", ","):
            idx += 1
            if idx < n and tokens[idx].lower() in ("cue", "q"):
                idx += 1
            continue
        break

    return selectors, tokens[idx:]


def parse_qstack_command(raw_text: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Parse une chaîne de commande style pupitre lumière (Eos / grandMA2 / MagicQ).
    Retourne `(parsed_dict, error_message)` ; si valide, `error_message == ""`."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None, ""

    # 1. Traitement prioritaire de LABEL (préserve exactement la casse et les espaces du nouveau nom)
    # Variante Eos : "cue 3 label Nouveau Nom" ou "3 label Nouveau Nom"
    m_lbl_eos = re.match(
        r"^(?:(?:cue|cues|q)\s+)?(\d+)\s+(?:label|name)\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m_lbl_eos:
        lbl = m_lbl_eos.group(2).strip().strip('"').strip("'").strip()
        if not lbl:
            return None, "Syntaxe Label : précisez le nouveau nom (ex. cue 3 label Intro)."
        return {
            "action": "label",
            "selectors": [("single", m_lbl_eos.group(1))],
            "label": lbl,
        }, ""

    # Variante MA : "label cue 3 Nouveau Nom" ou "label 3 Nouveau Nom"
    m_lbl_ma = re.match(
        r"^(?:label|name)\s+(?:(?:cue|cues|q)\s+)?(\d+)\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m_lbl_ma:
        lbl = m_lbl_ma.group(2).strip().strip('"').strip("'").strip()
        if not lbl:
            return None, "Syntaxe Label : précisez le nouveau nom (ex. label cue 3 Intro)."
        return {
            "action": "label",
            "selectors": [("single", m_lbl_ma.group(1))],
            "label": lbl,
        }, ""

    # Normaliser les séparateurs '+' / ',' pour la tokenisation
    norm = re.sub(r"([+,])", r" \1 ", cleaned)
    tokens = [t for t in norm.split() if t]
    if not tokens:
        return None, ""

    low0 = tokens[0].lower()

    # 2. Commande "go" seule ou "go cue 10" + commandes transport directes (pause, stop, panic, blackout) + Macro
    if low0 == "go":
        if len(tokens) == 1:
            return {"action": "go_global"}, ""
        sels, rem = _parse_cue_selector_tokens(tokens[1:])
        if len(sels) == 1 and sels[0][0] == "single" and not rem:
            return {"action": "goto", "target_num": sels[0][1], "trigger_go": True}, ""
        return None, "Syntaxe Go : utilisez « go » ou « goto cue 10 go »."

    if low0 in ("pause", "stop", "panic", "blackout") and len(tokens) == 1:
        return {"action": f"transport_{low0}"}, ""

    if low0 in ("macro", "macros", "m"):
        rest_m = tokens[1:]
        if rest_m and rest_m[0].lower() in ("#", "n", "no"):
            rest_m = rest_m[1:]
        if rest_m and rest_m[0].startswith("#"):
            rest_m = [rest_m[0][1:]] + rest_m[1:]
        if len(rest_m) >= 1 and _INT_RE.match(rest_m[0]):
            tail = [t.lower() for t in rest_m[1:]]
            if not tail or tail in (["go"], ["enter"], ["run"], ["start"]):
                return {"action": "macro", "macro_num": int(rest_m[0])}, ""
        return None, "Syntaxe Macro : indiquez un numéro (ex. « macro 1 » ou « macro 4 »)."

    if low0 == "run" and len(tokens) >= 3 and tokens[1].lower() in ("macro", "m") and _INT_RE.match(tokens[2].lstrip("#")):
        return {"action": "macro", "macro_num": int(tokens[2].lstrip("#"))}, ""

    # 3. Commande "goto" (goto cue 10 | goto 10 | goto cue 10 go | goto 10 go)
    if low0 in ("goto", "go_to"):
        sels, rem = _parse_cue_selector_tokens(tokens[1:])
        if len(sels) != 1 or sels[0][0] != "single":
            return None, "Syntaxe GoTo : précisez un numéro de Cue (ex. goto cue 10 ou goto cue 10 go)."
        rem_low = [r.lower() for r in rem]
        if not rem_low:
            return {"action": "goto", "target_num": sels[0][1], "trigger_go": False}, ""
        if rem_low in (["go"], ["enter", "go"], ["start"], ["play"]):
            return {"action": "goto", "target_num": sels[0][1], "trigger_go": True}, ""
        return None, f"Argument inattendu après GoTo Cue {sels[0][1]} : « {' '.join(rem)} »."

    # 4. Ordre Action -> Objet (style grandMA : delete / time / fade / delay / copy / move)
    if low0 in ("delete", "del", "remove"):
        sels, rem = _parse_cue_selector_tokens(tokens[1:])
        if not sels or rem:
            return None, "Syntaxe Delete : ex. « delete cue 4 » ou « delete cue 2 thru 5 »."
        return {"action": "delete", "selectors": sels}, ""

    if low0 in ("time", "fade", "delay"):
        act = low0
        rest = tokens[1:]
        fade_part = "both"
        if act == "fade" and rest and rest[0].lower() in ("in", "out"):
            fade_part = rest[0].lower()
            rest = rest[1:]
        if not rest:
            return None, f"Syntaxe {act.title()} : précisez la Cue et la durée (ex. cue 4 {act} 2.5)."
        # Variante "fade 2 cue 2 thru 8" ou "time 3.5 cue 4"
        val_first = _parse_float_token(rest[0])
        if val_first is not None and len(rest) >= 2:
            sels, rem = _parse_cue_selector_tokens(rest[1:])
            if sels and not rem:
                return {"action": act, "selectors": sels, "value": val_first, "fade_part": fade_part}, ""
        # Variante "fade cue 2 thru 8 2"
        sels, rem = _parse_cue_selector_tokens(rest)
        if sels and len(rem) == 1:
            val_last = _parse_float_token(rem[0])
            if val_last is not None:
                return {"action": act, "selectors": sels, "value": val_last, "fade_part": fade_part}, ""
        return None, f"Syntaxe {act.title()} invalide : ex. « cue 4 {act} 3.5 » ou « cue 2 thru 8 {act} 2 »."

    if low0 in ("copy", "move"):
        act = low0
        sels, rem = _parse_cue_selector_tokens(tokens[1:])
        if not sels:
            return None, f"Syntaxe {act.title()} : précisez la Cue source et la destination (ex. cue 6 {act} 12)."
        # Tolérer "at" / "to" / "cue" avant la destination
        r_idx = 0
        while r_idx < len(rem) and rem[r_idx].lower() in ("at", "to", "cue", "q"):
            r_idx += 1
        if r_idx < len(rem) and _INT_RE.match(rem[r_idx]) and r_idx == len(rem) - 1:
            return {"action": act, "selectors": sels, "dest_num": rem[r_idx]}, ""
        return None, f"Syntaxe {act.title()} invalide : précisez le numéro cible (ex. {act} cue 6 at 12)."

    # 5. Ordre Objet -> Action (style ETC Eos : cue 10 | cue 2 thru 5 delete | cue 4 time 3.5 | cue 6 copy 12...)
    sels, rem = _parse_cue_selector_tokens(tokens)
    if not sels:
        return None, f"Commande non reconnue : « {cleaned} »."

    # Sélection directe : "cue 10" (ou "10")
    if not rem:
        if len(sels) == 1 and sels[0][0] == "single":
            return {"action": "select", "target_num": sels[0][1]}, ""
        return None, "Précisez une action pour cette plage de Cues (delete, time, fade, delay, copy, move)."

    act_tok = rem[0].lower()
    act_args = rem[1:]

    if act_tok in ("go", "start", "play"):
        if len(sels) == 1 and sels[0][0] == "single" and not act_args:
            return {"action": "goto", "target_num": sels[0][1], "trigger_go": True}, ""
        return None, "Syntaxe Go : utilisez « goto cue 10 go » ou « cue 10 go »."

    if act_tok in ("goto", "go_to"):
        if len(sels) == 1 and sels[0][0] == "single":
            if not act_args:
                return {"action": "goto", "target_num": sels[0][1], "trigger_go": False}, ""
            if [a.lower() for a in act_args] == ["go"]:
                return {"action": "goto", "target_num": sels[0][1], "trigger_go": True}, ""
        return None, "Syntaxe GoTo : utilisez « goto cue 10 » ou « goto cue 10 go »."

    if act_tok in ("delete", "del", "remove"):
        if act_args:
            return None, f"Argument inattendu après Delete : « {' '.join(act_args)} »."
        return {"action": "delete", "selectors": sels}, ""

    if act_tok in ("time", "fade", "delay"):
        fade_part = "both"
        if act_tok == "fade" and act_args and act_args[0].lower() in ("in", "out"):
            fade_part = act_args[0].lower()
            act_args = act_args[1:]
        if len(act_args) == 1:
            val = _parse_float_token(act_args[0])
            if val is not None:
                return {"action": act_tok, "selectors": sels, "value": val, "fade_part": fade_part}, ""
        return None, f"Syntaxe {act_tok.title()} : indiquez une durée en secondes (ex. cue 4 {act_tok} 3.5)."

    if act_tok in ("copy", "move"):
        a_idx = 0
        while a_idx < len(act_args) and act_args[a_idx].lower() in ("at", "to", "cue", "q"):
            a_idx += 1
        if a_idx < len(act_args) and _INT_RE.match(act_args[a_idx]) and a_idx == len(act_args) - 1:
            return {"action": act_tok, "selectors": sels, "dest_num": act_args[a_idx]}, ""
        return None, f"Syntaxe {act_tok.title()} : précisez le numéro de destination (ex. cue 6 {act_tok} 12)."

    return None, f"Action non reconnue : « {rem[0]} ». Essayez GoTo, Delete, Time, Fade, Delay, Copy, Move ou Label."


def resolve_cue_indices(model: ProjectModel, selectors: List[Tuple[str, ...]]) -> Tuple[List[int], str]:
    """Résout une liste de sélecteurs ('single' / 'range') en indices triés uniques de Cues jouables."""
    matched_indices: List[int] = []
    seen = set()

    for sel in selectors:
        kind = sel[0]
        if kind == "single":
            idx = model.find_cue_index_by_num(sel[1])
            if idx < 0:
                return [], f"Cue {sel[1]} introuvable dans la conduite."
            if idx not in seen:
                seen.add(idx)
                matched_indices.append(idx)
        elif kind == "range":
            s_str, e_str = sel[1], sel[2]
            idx_a = model.find_cue_index_by_num(s_str)
            idx_b = model.find_cue_index_by_num(e_str)
            if idx_a >= 0 and idx_b >= 0:
                lo, hi = min(idx_a, idx_b), max(idx_a, idx_b)
                for idx in range(lo, hi + 1):
                    if model.cues[idx].is_playable() and idx not in seen:
                        seen.add(idx)
                        matched_indices.append(idx)
            else:
                # Repli numérique souple si une borne a déjà été supprimée
                try:
                    n_lo, n_hi = sorted((int(s_str), int(e_str)))
                except ValueError:
                    return [], f"Plage invalide : {s_str} thru {e_str}."
                found_any = False
                for idx, c in enumerate(model.cues):
                    if not c.is_playable():
                        continue
                    try:
                        cn = int(str(c.num).strip())
                    except ValueError:
                        continue
                    if n_lo <= cn <= n_hi:
                        found_any = True
                        if idx not in seen:
                            seen.add(idx)
                            matched_indices.append(idx)
                if not found_any:
                    return [], f"Aucune Cue jouable trouvée dans la plage {s_str} thru {e_str}."

    matched_indices.sort()
    return matched_indices, ""


def _resolve_insert_list_index_for_cue_num(model: ProjectModel, dest_num_str: str) -> int:
    """Convertit un numéro de Cue cible (ex. '12') en index d'insertion dans `model.cues`."""
    try:
        dest_n = max(1, int(dest_num_str))
    except ValueError:
        return len(model.cues)
    playable_seen = 0
    for idx, c in enumerate(model.cues):
        if c.is_playable():
            playable_seen += 1
            if playable_seen == dest_n:
                return idx
    return len(model.cues)


def execute_parsed_command(
    raw_text: str,
    model: ProjectModel,
    *,
    show_lock_active: bool,
    on_go_global: Callable[[], None],
    on_jump_to_cue: Callable[[int, bool], None],
    on_rebuild_views: Optional[Callable[[], None]] = None,
    on_run_macro: Optional[Callable[[int], Tuple[bool, str]]] = None,
    on_pause: Optional[Callable[[], None]] = None,
    on_stop: Optional[Callable[[], None]] = None,
    on_panic: Optional[Callable[[], None]] = None,
    on_blackout: Optional[Callable[[], None]] = None,
) -> CommandResult:
    """Exécute une commande sur `model` en respectant Show Lock et l'historique Undo/Redo (1 étape par commande)."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return CommandResult(ok=False, status="empty", message="", raw_command="")

    parsed, err = parse_qstack_command(cleaned)
    if err or parsed is None:
        return CommandResult(ok=False, status="error", message=err or "Syntaxe invalide.", raw_command=cleaned)

    action = str(parsed.get("action", ""))

    # Vérification stricte Show Lock : seules les commandes de navigation / lecture / Macro sont autorisées
    if show_lock_active and action in _MUTATING_ACTIONS:
        return CommandResult(
            ok=False,
            status="locked",
            message=f"🔒 Show Lock actif : commande « {action.upper()} » bloquée (navigation / GoTo / Macro uniquement).",
            action=action,
            raw_command=cleaned,
        )

    # 1. GO global et transport direct (pause / stop / panic / blackout)
    if action == "go_global":
        on_go_global()
        return CommandResult(ok=True, status="ok", message="▶ GO exécuté", action=action, raw_command=cleaned)

    if action == "transport_pause":
        if on_pause is not None:
            on_pause()
            return CommandResult(ok=True, status="ok", message="⏸ Pause / Reprendre exécuté", action=action, raw_command=cleaned)
        return CommandResult(ok=False, status="error", message="Action Pause indisponible.", action=action, raw_command=cleaned)

    if action == "transport_stop":
        if on_stop is not None:
            on_stop()
            return CommandResult(ok=True, status="ok", message="⏹ Stop exécuté", action=action, raw_command=cleaned)
        return CommandResult(ok=False, status="error", message="Action Stop indisponible.", action=action, raw_command=cleaned)

    if action == "transport_panic":
        if on_panic is not None:
            on_panic()
            return CommandResult(ok=True, status="ok", message="⚠ PANIC exécuté", action=action, raw_command=cleaned)
        return CommandResult(ok=False, status="error", message="Action PANIC indisponible.", action=action, raw_command=cleaned)

    if action == "transport_blackout":
        if on_blackout is not None:
            on_blackout()
            return CommandResult(ok=True, status="ok", message="■ Blackout basculé", action=action, raw_command=cleaned)
        return CommandResult(ok=False, status="error", message="Action Blackout indisponible.", action=action, raw_command=cleaned)

    # 1b. Exécution directe d'une Macro ("macro 1")
    if action == "macro":
        m_num = int(parsed.get("macro_num", 0) or 0)
        if on_run_macro is None:
            return CommandResult(ok=False, status="error", message="Moteur de Macros indisponible.", action=action, raw_command=cleaned)
        ok, msg = on_run_macro(m_num)
        return CommandResult(
            ok=bool(ok),
            status="ok" if ok else "error",
            message=f"⚡ {msg}" if ok else msg,
            action=action,
            raw_command=cleaned,
        )

    # 2. Navigation / GoTo / Sélection
    if action in ("goto", "select"):
        t_num = str(parsed.get("target_num", ""))
        idx = model.find_cue_index_by_num(t_num)
        if idx < 0:
            return CommandResult(
                ok=False,
                status="error",
                message=f"Cue {t_num} introuvable dans la conduite.",
                action=action,
                raw_command=cleaned,
            )
        cue = model.cues[idx]
        trigger_go = bool(parsed.get("trigger_go", False))
        on_jump_to_cue(idx, trigger_go)
        if trigger_go:
            return CommandResult(
                ok=True,
                status="ok",
                message=f"▶ GoTo Cue {cue.num} ({cue.name}) — Lancée",
                action=action,
                raw_command=cleaned,
            )
        return CommandResult(
            ok=True,
            status="ok",
            message=f"🎯 Standby positionné sur Cue {cue.num} ({cue.name})",
            action=action,
            raw_command=cleaned,
        )

    # Résolution des indices cibles pour toutes les opérations d'édition
    selectors = parsed.get("selectors", [])
    indices, sel_err = resolve_cue_indices(model, selectors)
    if sel_err or not indices:
        return CommandResult(
            ok=False,
            status="error",
            message=sel_err or "Aucune Cue cible trouvée.",
            action=action,
            raw_command=cleaned,
        )

    # 3. Suppression (single ou plage Thru en 1 seule étape Undo Ctrl+Z)
    if action == "delete":
        nums_lbl = ", ".join(model.cues[i].num for i in indices)
        undo_lbl = f"Suppression Cue {nums_lbl}" if len(indices) == 1 else f"Suppression Cues ({len(indices)})"
        model.push_undo_state(undo_lbl)
        first_idx = indices[0]
        for idx in reversed(indices):
            model.cues.pop(idx)
        model._renumber_cues()
        if model.cues:
            new_sel = min(first_idx, len(model.cues) - 1)
            nxt_p = model.find_next_playable_index(new_sel, inclusive=True)
            model.selected_index = nxt_p if nxt_p >= 0 else new_sel
        else:
            model.selected_index = -1
        model.cue_removed.emit(first_idx)
        model.cues_reordered.emit()
        model.selection_changed.emit(model.selected_index)
        model._auto_commit_check(undo_lbl)
        model.mark_dirty()
        if on_rebuild_views is not None:
            on_rebuild_views()
        model.log(f"⌨ CMD : {len(indices)} Cue(s) supprimée(s) (#{nums_lbl})")
        return CommandResult(
            ok=True,
            status="ok",
            message=f"✓ {len(indices)} Cue(s) supprimée(s) (Ctrl+Z pour annuler)",
            action=action,
            raw_command=cleaned,
        )

    # 4. Temps / Fondu / Delay (single ou plage Thru en 1 seule étape Undo Ctrl+Z)
    if action in ("time", "fade", "delay"):
        val = round(max(0.0, float(parsed.get("value", 0.0))), 2)
        fade_part = str(parsed.get("fade_part", "both"))
        undo_lbl = f"CMD {action.title()} {val:.1f}s ({len(indices)} Cue(s))"
        model.push_undo_state(undo_lbl)
        for idx in indices:
            c = model.cues[idx]
            if action == "delay":
                c.pre_wait = val
            elif action == "fade":
                if c.cue_type == "Fade":
                    c.duration = max(0.05, val) if val > 0 else 0.0
                else:
                    if fade_part in ("both", "in"):
                        c.fade_in_duration = val
                    if fade_part in ("both", "out"):
                        c.fade_out_duration = val
            else:  # "time"
                if c.cue_type in ("Fade", "Wait"):
                    c.duration = val
                else:
                    c.fade_in_duration = val
                    c.fade_out_duration = val
            model.cue_updated.emit(idx)
        model._auto_commit_check(undo_lbl)
        model.mark_dirty()
        if action == "delay":
            what = f"Pré-wait (Delay) = {val:.2f} s"
        elif action == "fade":
            part_txt = "Fade-In" if fade_part == "in" else ("Fade-Out" if fade_part == "out" else "Fade In/Out")
            what = f"{part_txt} = {val:.2f} s"
        else:
            what = f"Time = {val:.2f} s"
        target_lbl = f"Cue {model.cues[indices[0]].num}" if len(indices) == 1 else f"{len(indices)} Cues"
        model.log(f"⌨ CMD : {target_lbl} → {what}")
        return CommandResult(
            ok=True,
            status="ok",
            message=f"✓ {target_lbl} : {what}",
            action=action,
            raw_command=cleaned,
        )

    # 5. Copie (Copy) en 1 seule étape Undo Ctrl+Z
    if action == "copy":
        dest_num = str(parsed.get("dest_num", "1"))
        undo_lbl = f"CMD Copy ({len(indices)} Cue(s) -> #{dest_num})"
        model.push_undo_state(undo_lbl)
        clones: List[Cue] = []
        for idx in indices:
            d = copy.deepcopy(model.cues[idx].to_dict())
            d["id"] = str(uuid.uuid4())
            clones.append(Cue.from_dict(d))
        insert_pos = _resolve_insert_list_index_for_cue_num(model, dest_num)
        for offset, cl in enumerate(clones):
            model.cues.insert(insert_pos + offset, cl)
        model._renumber_cues()
        model.selected_index = min(insert_pos, len(model.cues) - 1)
        model.cues_reordered.emit()
        model.selection_changed.emit(model.selected_index)
        model._auto_commit_check(undo_lbl)
        model.mark_dirty()
        if on_rebuild_views is not None:
            on_rebuild_views()
        first_new_num = clones[0].num
        model.log(f"⌨ CMD : {len(clones)} Cue(s) copiée(s) en position #{first_new_num}")
        return CommandResult(
            ok=True,
            status="ok",
            message=f"✓ {len(clones)} Cue(s) copiée(s) → Cue {first_new_num}",
            action=action,
            raw_command=cleaned,
        )

    # 6. Déplacement (Move) en 1 seule étape Undo Ctrl+Z
    if action == "move":
        dest_num = str(parsed.get("dest_num", "1"))
        undo_lbl = f"CMD Move ({len(indices)} Cue(s) -> #{dest_num})"
        model.push_undo_state(undo_lbl)
        moving_cues = [model.cues[i] for i in indices]
        for idx in reversed(indices):
            model.cues.pop(idx)
        insert_pos = _resolve_insert_list_index_for_cue_num(model, dest_num)
        for offset, mc in enumerate(moving_cues):
            model.cues.insert(insert_pos + offset, mc)
        model._renumber_cues()
        model.selected_index = min(insert_pos, len(model.cues) - 1)
        model.cues_reordered.emit()
        model.selection_changed.emit(model.selected_index)
        model._auto_commit_check(undo_lbl)
        model.mark_dirty()
        if on_rebuild_views is not None:
            on_rebuild_views()
        first_moved_num = moving_cues[0].num
        model.log(f"⌨ CMD : {len(moving_cues)} Cue(s) déplacée(s) en position #{first_moved_num}")
        return CommandResult(
            ok=True,
            status="ok",
            message=f"✓ {len(moving_cues)} Cue(s) déplacée(s) → Cue {first_moved_num}",
            action=action,
            raw_command=cleaned,
        )

    # 7. Renommage (Label) en 1 seule étape Undo Ctrl+Z
    if action == "label":
        new_label = str(parsed.get("label", "")).strip()
        if not new_label:
            return CommandResult(ok=False, status="error", message="Nouveau nom vide.", action=action, raw_command=cleaned)
        target_idx = indices[0]
        target_cue = model.cues[target_idx]
        old_name = target_cue.name
        model.push_undo_state(f"Renommage Cue {target_cue.num}")
        target_cue.name = new_label
        model.cue_updated.emit(target_idx)
        model._auto_commit_check(f"Renommage Cue {target_cue.num}")
        model.mark_dirty()
        model.log(f"⌨ CMD : Cue {target_cue.num} renommée « {old_name} » → « {new_label} »")
        return CommandResult(
            ok=True,
            status="ok",
            message=f"✓ Cue {target_cue.num} renommée : « {new_label} »",
            action=action,
            raw_command=cleaned,
        )

    return CommandResult(ok=False, status="error", message=f"Action non supportée : {action}", raw_command=cleaned)


# ==============================================================================
# WIDGETS UI : BARRE DE LIGNE DE COMMANDE & CLAVIER VIRTUEL (KEYPAD LUMIÈRE)
# ==============================================================================
class CommandLineEdit(QLineEdit):
    """Champ de saisie dédié à la Ligne de commande :
    - Historique des commandes par Flèche Haut / Bas
    - Validation par Entrée, annulation / effacement par Échap
    - Propriété `qstack_command_line=True` permettant à Espace = GO de rester 100 % actif quand le champ est vide."""

    sig_submit = pyqtSignal()
    sig_cancel = pyqtSignal()
    sig_history_prev = pyqtSignal()
    sig_history_next = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("qstack_command_line", True)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Up:
            self.sig_history_prev.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Down:
            self.sig_history_next.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.sig_submit.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.sig_cancel.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class CommandLineBar(QFrame):
    """Barre de ligne de commande style pupitre lumière (ardoise pastel QStack)
    avec retour visuel ambre (saisie), vert (succès) et rouge (erreur / Show Lock)."""

    sig_command_submitted = pyqtSignal(str)
    sig_toggle_keypad = pyqtSignal()
    sig_text_changed_sync = pyqtSignal(str)
    sig_cleared_or_cancelled = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CommandLineBarFrame")
        self.setFixedHeight(36)
        self._history: List[str] = []
        self._history_idx: int = -1
        self._last_state: str = "idle"

        self._reset_style_timer = QTimer(self)
        self._reset_style_timer.setSingleShot(True)
        self._reset_style_timer.setInterval(4500)
        self._reset_style_timer.timeout.connect(self._on_feedback_timeout)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 3, 8, 3)
        row.setSpacing(6)

        self.lbl_prompt = QLabel("CMD ›", self)
        self.lbl_prompt.setFixedWidth(48)
        self.lbl_prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_prompt.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_prompt.setToolTip("Ligne de commande pupitre lumière — Cliquez pour saisir une commande (Ctrl+K : Keypad)")
        self.lbl_prompt.mousePressEvent = lambda _ev: self.focus_input()
        row.addWidget(self.lbl_prompt)

        self.ed_cmd = CommandLineEdit(self)
        self.ed_cmd.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        self.ed_cmd.setPlaceholderText(
            "Commande : goto cue 10 • macro 1 • cue 2 thru 5 fade 2 • cue 6 copy 12  (Ctrl+K : Keypad)"
        )
        self.ed_cmd.setMinimumHeight(26)
        self.ed_cmd.textChanged.connect(self._on_text_changed)
        self.ed_cmd.sig_submit.connect(self.submit)
        self.ed_cmd.sig_cancel.connect(self._on_cancel_key)
        self.ed_cmd.sig_history_prev.connect(self._history_prev)
        self.ed_cmd.sig_history_next.connect(self._history_next)
        row.addWidget(self.ed_cmd, 3)

        self.lbl_feedback = QLabel("", self)
        self.lbl_feedback.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.lbl_feedback.setMaximumWidth(420)
        self.lbl_feedback.hide()
        row.addWidget(self.lbl_feedback, 0)

        self.btn_clear = QPushButton("Clear", self)
        self.btn_clear.setFixedHeight(26)
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_clear.setToolTip("Effacer la ligne de commande (Échap)")
        self.btn_clear.clicked.connect(self.clear_line)
        row.addWidget(self.btn_clear)

        self.btn_keypad = QPushButton("⌨ Keypad", self)
        self.btn_keypad.setCheckable(True)
        self.btn_keypad.setFixedHeight(26)
        self.btn_keypad.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_keypad.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_keypad.setToolTip("Afficher / Masquer le clavier virtuel style pupitre lumière (Ctrl+K)")
        self.btn_keypad.clicked.connect(self.sig_toggle_keypad.emit)
        row.addWidget(self.btn_keypad)

        self._apply_visual_state("idle")

    def _apply_visual_state(self, state: str):
        self._last_state = state
        if state == "typing":
            border = "#FBD38D"
            bg = "#252420"
            prompt_bg = "#5F4322"
            prompt_fg = "#FFFBEB"
            fb_style = "color: #FDE68A; font-size: 11px; font-weight: 600; background: transparent; border: none;"
        elif state == "ok":
            border = "#68D391"
            bg = "#1D2B24"
            prompt_bg = "#22543D"
            prompt_fg = "#F0FFF4"
            fb_style = "color: #86EFAC; font-size: 11px; font-weight: 700; background: transparent; border: none;"
        elif state in ("error", "locked"):
            border = "#FC8181"
            bg = "#2D1D20"
            prompt_bg = "#742A2A"
            prompt_fg = "#FFF5F5"
            fb_style = "color: #FCA5A5; font-size: 11px; font-weight: 700; background: transparent; border: none;"
        else:
            border = "rgba(255, 255, 255, 0.09)"
            bg = "#20232C"
            prompt_bg = "#2A4365"
            prompt_fg = "#BEE3F8"
            fb_style = "color: #94A3B8; font-size: 11px; font-weight: 600; background: transparent; border: none;"

        self.setStyleSheet(f"""
            QFrame#CommandLineBarFrame {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 9px;
            }}
        """)
        self.lbl_prompt.setStyleSheet(f"""
            QLabel {{
                background-color: {prompt_bg};
                color: {prompt_fg};
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                font-family: 'Consolas', monospace;
                font-size: 10px;
                font-weight: 700;
                padding: 2px 4px;
            }}
        """)
        self.ed_cmd.setStyleSheet("""
            QLineEdit {
                background-color: #16181F;
                color: #F8FAFC;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                padding: 2px 9px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 12px;
                font-weight: 600;
            }
            QLineEdit:focus {
                border: 1px solid #FBD38D;
                background-color: #1A1D26;
            }
        """)
        self.lbl_feedback.setStyleSheet(fb_style)
        self.btn_clear.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #4A2529;
                color: #FEB2B2;
                border-color: rgba(254, 178, 178, 0.45);
            }
        """)
        self.btn_keypad.setStyleSheet("""
            QPushButton {
                background-color: #2B2F3A;
                color: #E2E8F0;
                border: 1px solid rgba(144, 205, 244, 0.28);
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #2A4365;
                border-color: #90CDF4;
                color: #FFFFFF;
            }
            QPushButton:checked {
                background-color: #2A4365;
                border: 1px solid #90CDF4;
                color: #EBF8FF;
            }
        """)

    def set_keypad_checked(self, visible: bool):
        self.btn_keypad.blockSignals(True)
        self.btn_keypad.setChecked(bool(visible))
        self.btn_keypad.blockSignals(False)

    def focus_input(self):
        self.ed_cmd.setFocus()
        self.ed_cmd.setCursorPosition(len(self.ed_cmd.text()))

    def current_text(self) -> str:
        return self.ed_cmd.text()

    def _on_text_changed(self, txt: str):
        self._reset_style_timer.stop()
        if txt.strip():
            self._apply_visual_state("typing")
            self.lbl_feedback.setText("En saisie… (Entrée = exécuter)")
            self.lbl_feedback.show()
        else:
            if self._last_state == "typing":
                self._apply_visual_state("idle")
                self.lbl_feedback.hide()
        self.sig_text_changed_sync.emit(txt)

    def insert_token(self, token: str, *, is_digit_or_dot: bool = False, focus_after: bool = False):
        """Insère proprement un chiffre ou mot-clé depuis le Keypad avec espacement intelligent."""
        cur = self.ed_cmd.text()
        if is_digit_or_dot:
            new_txt = cur + token
        else:
            if not cur:
                new_txt = f"{token} "
            elif cur.endswith(" "):
                new_txt = f"{cur}{token} "
            else:
                new_txt = f"{cur} {token} "
        self.ed_cmd.setText(new_txt)
        self.ed_cmd.setCursorPosition(len(new_txt))
        if focus_after:
            self.ed_cmd.setFocus()

    def backspace(self):
        cur = self.ed_cmd.text()
        if not cur:
            return
        # Si le texte se termine par un espace + mot-clé, retirer 1 caractère proprement (comportement pupitre)
        new_txt = cur[:-1]
        self.ed_cmd.setText(new_txt)
        self.ed_cmd.setCursorPosition(len(new_txt))

    def clear_line(self):
        self._reset_style_timer.stop()
        self._history_idx = -1
        self.ed_cmd.clear()
        self.ed_cmd.clearFocus()
        self.lbl_feedback.hide()
        self._apply_visual_state("idle")
        self.sig_text_changed_sync.emit("")
        self.sig_cleared_or_cancelled.emit()

    def _on_cancel_key(self):
        self.clear_line()

    def submit(self):
        cmd = self.ed_cmd.text().strip()
        if not cmd:
            self.ed_cmd.clearFocus()
            self.sig_cleared_or_cancelled.emit()
            return
        if not self._history or self._history[-1] != cmd:
            self._history.append(cmd)
            if len(self._history) > 60:
                self._history.pop(0)
        self._history_idx = -1
        self.sig_command_submitted.emit(cmd)

    def show_result(self, result: CommandResult, echo_cmd: str = "", source: str = ""):
        """Affiche le retour visuel vert (succès) ou rouge (erreur / Show Lock) dans la barre."""
        self._reset_style_timer.stop()
        src_prefix = f"[{source}] " if source else ""
        if result.ok:
            # Ne pas effacer une saisie en cours si la commande vient d'une Macro ou d'OSC en arrière-plan
            if source not in ("Macro", "OSC"):
                self.ed_cmd.blockSignals(True)
                self.ed_cmd.clear()
                self.ed_cmd.blockSignals(False)
                self.ed_cmd.clearFocus()
                self.sig_text_changed_sync.emit("")
            self._apply_visual_state("ok")
            self.lbl_feedback.setText(f"{src_prefix}{result.message}")
            self.lbl_feedback.show()
            self._reset_style_timer.start()
        else:
            # Ne pas polluer le champ texte vide avec une erreur OSC / Macro distante
            if echo_cmd and source not in ("OSC", "Macro") and not self.ed_cmd.text().strip():
                self.ed_cmd.blockSignals(True)
                self.ed_cmd.setText(echo_cmd)
                self.ed_cmd.blockSignals(False)
                self.sig_text_changed_sync.emit(echo_cmd)
            self._apply_visual_state(result.status if result.status in ("error", "locked") else "error")
            self.lbl_feedback.setText(f"{src_prefix}{result.message}")
            self.lbl_feedback.show()
            self._reset_style_timer.start()

    def _on_feedback_timeout(self):
        if not self.ed_cmd.text().strip():
            self._apply_visual_state("idle")
            self.lbl_feedback.hide()

    def _history_prev(self):
        if not self._history:
            return
        if self._history_idx < 0:
            self._history_idx = len(self._history) - 1
        elif self._history_idx > 0:
            self._history_idx -= 1
        txt = self._history[self._history_idx]
        self.ed_cmd.setText(txt)
        self.ed_cmd.setCursorPosition(len(txt))

    def _history_next(self):
        if not self._history or self._history_idx < 0:
            return
        if self._history_idx < len(self._history) - 1:
            self._history_idx += 1
            txt = self._history[self._history_idx]
            self.ed_cmd.setText(txt)
            self.ed_cmd.setCursorPosition(len(txt))
        else:
            self._history_idx = -1
            self.ed_cmd.clear()


class LightingKeypadDialog(QDialog):
    """Clavier virtuel compact, non bloquant et déplaçable inspiré des pupitres lumière
    (ETC Eos / grandMA2 / MagicQ) — raccourci Ctrl+K."""

    sig_key_token = pyqtSignal(str, bool, bool)  # (token, is_digit_or_dot, focus_after)
    sig_backspace = pyqtSignal()
    sig_clear = pyqtSignal()
    sig_enter = pyqtSignal()
    sig_go_pressed = pyqtSignal()
    sig_visibility_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keypad Régie — QStack (Ctrl+K)")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setModal(False)
        self.setMinimumSize(430, 320)
        self.resize(456, 336)

        self.setStyleSheet("""
            QDialog {
                background-color: #181B22;
                color: #F1F5F9;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QLabel#KeypadMirror {
                background-color: #11131A;
                color: #FDE68A;
                border: 1px solid rgba(251, 211, 141, 0.35);
                border-radius: 7px;
                padding: 6px 10px;
                font-family: 'Consolas', monospace;
                font-size: 13px;
                font-weight: 700;
            }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Afficheur miroir de la ligne de commande en haut du Keypad
        self.lbl_mirror = QLabel("CMD › (prêt — ex. GoTo Cue 10 Enter)", self)
        self.lbl_mirror.setObjectName("KeypadMirror")
        self.lbl_mirror.setMinimumHeight(34)
        root.addWidget(self.lbl_mirror)

        # Grille principale : 3 colonnes Syntaxe (gauche) + séparateur + 3 colonnes Pavé Numérique (droite)
        mid_row = QHBoxLayout()
        mid_row.setSpacing(10)

        # Bloc gauche : Touches de syntaxe pupitre lumière
        syn_grid = QGridLayout()
        syn_grid.setSpacing(5)
        syntax_specs = [
            # (row, col, label, token, bg, hover, border, fg, focus_after)
            (0, 0, "GoTo",   "GoTo",   "#1E3A5F", "#2A4E7C", "#60A5FA", "#E0F2FE", False),
            (0, 1, "Cue",    "Cue",    "#263348", "#324460", "#90CDF4", "#F8FAFC", False),
            (0, 2, "Thru",   "Thru",   "#263348", "#324460", "#90CDF4", "#F8FAFC", False),
            (1, 0, "Time",   "Time",   "#3F3320", "#57452B", "#FBD38D", "#FEF3C7", False),
            (1, 1, "Delay",  "Delay",  "#3F3320", "#57452B", "#FBD38D", "#FEF3C7", False),
            (1, 2, "Fade",   "Fade",   "#3F3320", "#57452B", "#FBD38D", "#FEF3C7", False),
            (2, 0, "Copy",   "Copy",   "#2D264A", "#3D3466", "#C4B5FD", "#EDE9FE", False),
            (2, 1, "Move",   "Move",   "#2D264A", "#3D3466", "#C4B5FD", "#EDE9FE", False),
            (2, 2, "Label",  "Label",  "#1D3A39", "#27504E", "#6EE7B7", "#D1FAE5", True),
            (3, 0, "Delete", "Delete", "#5A2328", "#7A2E35", "#FC8181", "#FEE2E2", False),
            (3, 1, "Clear",  "__CLR__", "#4A3219", "#634321", "#FDBA74", "#FFEDD5", False),
            (3, 2, "Go",     "__GO__",  "#1F5137", "#296B48", "#68D391", "#F0FFF4", False),
        ]
        for r, c, text, tok, bg, hov, bdr, fg, focus_after in syntax_specs:
            btn = self._make_key_btn(text, bg, hov, bdr, fg, min_h=44, font_px=12)
            if tok == "__CLR__":
                btn.clicked.connect(self.sig_clear.emit)
            elif tok == "__GO__":
                btn.clicked.connect(self.sig_go_pressed.emit)
            else:
                btn.clicked.connect(
                    lambda checked=False, t=tok, fa=focus_after: self.sig_key_token.emit(t, False, fa)
                )
            syn_grid.addWidget(btn, r, c)
        mid_row.addLayout(syn_grid, 3)

        # Séparateur vertical discret
        sep = QFrame(self)
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: rgba(255, 255, 255, 0.10);")
        mid_row.addWidget(sep)

        # Bloc droit : Pavé numérique 0-9, ., ⌫
        num_grid = QGridLayout()
        num_grid.setSpacing(5)
        num_specs = [
            (0, 0, "7"), (0, 1, "8"), (0, 2, "9"),
            (1, 0, "4"), (1, 1, "5"), (1, 2, "6"),
            (2, 0, "1"), (2, 1, "2"), (2, 2, "3"),
            (3, 0, "0"), (3, 1, "."), (3, 2, "⌫"),
        ]
        for r, c, lbl in num_specs:
            if lbl == "⌫":
                btn = self._make_key_btn(lbl, "#332B2E", "#4D3D42", "#FCA5A5", "#FECACA", min_h=44, font_px=15)
                btn.clicked.connect(self.sig_backspace.emit)
            else:
                btn = self._make_key_btn(lbl, "#262A34", "#343A48", "rgba(255,255,255,0.16)", "#F8FAFC", min_h=44, font_px=15)
                btn.clicked.connect(lambda checked=False, d=lbl: self.sig_key_token.emit(d, True, False))
            num_grid.addWidget(btn, r, c)
        mid_row.addLayout(num_grid, 3)
        root.addLayout(mid_row, 1)

        # Rangée inférieure : touche Macro dédiée + statut Show Lock + touche ENTER (comme sur Eos / MA / MagicQ)
        bot_row = QHBoxLayout()
        bot_row.setSpacing(8)

        self.btn_macro = self._make_key_btn("⚡ Macro", "#362752", "#4B3673", "#D6BCFA", "#FAF5FF", min_h=42, font_px=13)
        self.btn_macro.setMinimumWidth(112)
        self.btn_macro.setToolTip("Exécuter une Macro par son numéro (ex. Macro 1 Enter)")
        self.btn_macro.clicked.connect(lambda: self.sig_key_token.emit("Macro", False, False))
        bot_row.addWidget(self.btn_macro)

        self.lbl_lock_note = QLabel("Show Lock : OFF (toutes commandes actives)", self)
        self.lbl_lock_note.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 600;")
        bot_row.addWidget(self.lbl_lock_note, 1)

        self.btn_enter = self._make_key_btn("Enter ↵", "#2563EB", "#1D4ED8", "#93C5FD", "#FFFFFF", min_h=42, font_px=14)
        self.btn_enter.setMinimumWidth(155)
        self.btn_enter.clicked.connect(self.sig_enter.emit)
        bot_row.addWidget(self.btn_enter)
        root.addLayout(bot_row)

    @staticmethod
    def _make_key_btn(
        text: str,
        bg: str,
        hover: str,
        border: str,
        fg: str,
        *,
        min_h: int = 42,
        font_px: int = 12,
    ) -> QPushButton:
        btn = QPushButton(text)
        btn.setMinimumHeight(min_h)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {border};
                border-radius: 7px;
                font-size: {font_px}px;
                font-weight: 700;
                padding: 4px 6px;
            }}
            QPushButton:hover {{
                background-color: {hover};
                border-color: #FFFFFF;
            }}
            QPushButton:pressed {{
                background-color: #11131A;
            }}
        """)
        return btn

    def sync_command_text(self, text: str):
        clean = (text or "").strip()
        if clean:
            self.lbl_mirror.setText(f"CMD › {clean}")
            self.lbl_mirror.setStyleSheet("""
                QLabel#KeypadMirror {
                    background-color: #1D1B15;
                    color: #FDE68A;
                    border: 1px solid #FBD38D;
                    border-radius: 7px;
                    padding: 6px 10px;
                    font-family: 'Consolas', monospace;
                    font-size: 13px;
                    font-weight: 700;
                }
            """)
        else:
            self.lbl_mirror.setText("CMD › (prêt — ex. GoTo Cue 10 Enter)")
            self.lbl_mirror.setStyleSheet("""
                QLabel#KeypadMirror {
                    background-color: #11131A;
                    color: #94A3B8;
                    border: 1px solid rgba(255, 255, 255, 0.10);
                    border-radius: 7px;
                    padding: 6px 10px;
                    font-family: 'Consolas', monospace;
                    font-size: 12px;
                    font-weight: 600;
                }
            """)

    def show_result(self, result: CommandResult):
        if result.ok:
            self.lbl_mirror.setText(result.message)
            self.lbl_mirror.setStyleSheet("""
                QLabel#KeypadMirror {
                    background-color: #17271E;
                    color: #86EFAC;
                    border: 1px solid #68D391;
                    border-radius: 7px;
                    padding: 6px 10px;
                    font-family: 'Consolas', monospace;
                    font-size: 12px;
                    font-weight: 700;
                }
            """)
        else:
            self.lbl_mirror.setText(result.message)
            self.lbl_mirror.setStyleSheet("""
                QLabel#KeypadMirror {
                    background-color: #2B171A;
                    color: #FCA5A5;
                    border: 1px solid #FC8181;
                    border-radius: 7px;
                    padding: 6px 10px;
                    font-family: 'Consolas', monospace;
                    font-size: 12px;
                    font-weight: 700;
                }
            """)

    def set_show_lock_state(self, locked: bool):
        if locked:
            self.lbl_lock_note.setText("🔒 Show Lock ACTIF : GoTo / Go / Macro / Transport uniquement")
            self.lbl_lock_note.setStyleSheet("color: #FCA5A5; font-size: 10px; font-weight: 700;")
        else:
            self.lbl_lock_note.setText("Show Lock : OFF (toutes commandes actives)")
            self.lbl_lock_note.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 600;")

    def showEvent(self, event):
        super().showEvent(event)
        self.sig_visibility_changed.emit(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.sig_visibility_changed.emit(False)
