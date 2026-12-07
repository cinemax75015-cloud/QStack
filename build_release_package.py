# -*- coding: utf-8 -*-
"""
QStack — Utilitaire de préparation d'un package propre de diffusion (dossier + archive .zip)
Exclut automatiquement les environnements virtuels (.venv/), caches (__pycache__/),
réglages personnels (settings.json), projets .qst de test, Autosaves/ et médias locaux,
tout en conservant le code complet, qstack_logo.png, requirements.txt, README.md et Extras/Companion/.

Usage :
    python build_release_package.py
    python build_release_package.py --dry-run
    python build_release_package.py --out-dir C:\\Partage\\Releases --version 1.2.2
"""

import argparse
import fnmatch
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import List, Optional, Set, Tuple


DEFAULT_VERSION = "1.2.2"

# Fichiers obligatoires devant impérativement figurer dans le package final
MANDATORY_FILES: Tuple[str, ...] = (
    "main.py",
    "models.py",
    "media_engine.py",
    "network_engine.py",
    "opengl_canvas.py",
    "mapping_editor.py",
    "mask_renderer.py",
    "cart_widget.py",
    "line_icons.py",
    "background_generator.py",
    "companion_profile.py",
    "help_manual.py",
    "show_tools.py",
    "command_line.py",
    "macro_editor.py",
    "updater.py",
    "requirements.txt",
    "README.md",
    "qstack_logo.png",
    "Extras/Companion/QStack_Companion_Profile.companionconfig",
    "Extras/Companion/generate_companion_config.py",
    "Extras/Companion/GUIDE_COMPANION.md",
    "Extras/Companion/QSTACK_OSC_REFERENCE.md",
    "Extras/Companion/qstack_companion_mapping_example.json",
)

# Dossiers systématiquement exclus (à n'importe quel niveau)
EXCLUDED_DIR_NAMES: Set[str] = {
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".git",
    ".github",
    ".vscode",
    ".idea",
    ".pytest_cache",
    ".mypy_cache",
    "autosaves",
    "dist",
    "build",
    "media",
    "medias",
    "fonds",
    "logs",
    "tmp",
    "temp",
}

# Fichiers exclus à la racine du projet (réglages personnels, projets locaux, icône régénérée)
EXCLUDED_ROOT_FILES: Set[str] = {
    "settings.json",
    "qstack.ico",
    "build_release_package.py",
}

# Motifs de fichiers exclus partout (fichiers projets personnels, compilés, temporaires)
EXCLUDED_FILE_PATTERNS: Tuple[str, ...] = (
    "*.qst",
    "*.zip",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.tmp",
    "*.bak",
    "*.log",
    ".ds_store",
    "thumbs.db",
    "desktop.ini",
)


def _should_exclude_dir(dir_name: str) -> bool:
    return dir_name.strip().lower() in EXCLUDED_DIR_NAMES


def _should_exclude_file(rel_posix: str, include_packager: bool = False) -> bool:
    low_rel = rel_posix.lower()
    fname_low = os.path.basename(low_rel)
    is_root = "/" not in low_rel

    if is_root:
        if fname_low == "build_release_package.py" and include_packager:
            return False
        if fname_low in EXCLUDED_ROOT_FILES:
            return True
        # Exclure les anciens projets JSON à la racine (ex. Projet_01.json), tout en conservant Extras/**/*.json
        if fname_low.endswith(".json"):
            return True

    for pat in EXCLUDED_FILE_PATTERNS:
        if fnmatch.fnmatch(fname_low, pat):
            return True

    return False


def collect_release_files(
    source_root: Path,
    include_packager: bool = False,
    exclude_dir: Optional[Path] = None,
) -> List[Path]:
    """Parcourt `source_root` et retourne la liste triée des chemins relatifs à inclure."""
    included: List[Path] = []
    resolved_excl = exclude_dir.resolve() if exclude_dir is not None else None
    for root, dirs, files in os.walk(source_root):
        root_path = Path(root)
        filtered_dirs = []
        for d in sorted(dirs):
            if _should_exclude_dir(d):
                continue
            if resolved_excl is not None:
                try:
                    cand = (root_path / d).resolve()
                    if cand == resolved_excl or resolved_excl in cand.parents:
                        continue
                except OSError:
                    pass
            filtered_dirs.append(d)
        dirs[:] = filtered_dirs
        for fn in sorted(files):
            full_path = root_path / fn
            rel_path = full_path.relative_to(source_root)
            rel_posix = rel_path.as_posix()
            if _should_exclude_file(rel_posix, include_packager=include_packager):
                continue
            included.append(rel_path)
    return included


def fmt_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} o"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} Ko"
    return f"{num_bytes / (1024.0 * 1024.0):.2f} Mo"


def _refresh_companion_extras(source_root: Path) -> None:
    """Régénère le profil Bitfocus Companion (.companionconfig) et les fichiers manquants
    dans Extras/Companion/ via le générateur partagé `companion_profile.py`."""
    src_str = str(source_root)
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
    try:
        import companion_profile  # type: ignore

        _, updated = companion_profile.ensure_companion_extras_dir(
            force_update_profile=True,
            base_dir=src_str,
        )
        if updated:
            print(f"Extras/Companion/ synchronisé ({', '.join(updated)})")
    except Exception as exc:
        print(f"AVERTISSEMENT : Impossible de rafraîchir Extras/Companion/ : {exc}")


def build_package(
    source_root: Path,
    out_dir: Path,
    version: str = DEFAULT_VERSION,
    make_zip: bool = True,
    dry_run: bool = False,
    include_packager: bool = False,
) -> int:
    if not dry_run:
        _refresh_companion_extras(source_root)

    files = collect_release_files(
        source_root,
        include_packager=include_packager,
        exclude_dir=out_dir,
    )
    included_posix = {p.as_posix() for p in files}

    missing = [m for m in MANDATORY_FILES if m not in included_posix]
    if missing:
        print("ERREUR : Fichier(s) obligatoire(s) manquant(s) dans la source :")
        for m in missing:
            print(f"  - {m}")
        return 1

    pkg_name = f"QStack_v{version}_Release"
    target_folder = out_dir / pkg_name
    zip_path = out_dir / f"{pkg_name}.zip"
    total_bytes = sum((source_root / rel).stat().st_size for rel in files)

    print(f"=== Préparation du package {pkg_name} ===")
    print(f"Source        : {source_root}")
    print(f"Destination   : {target_folder}")
    print(f"Fichiers      : {len(files)} ({fmt_size(total_bytes)})")

    if dry_run:
        print("\n[MODE DRY-RUN] Fichiers inclus :")
        for rel in files:
            print(f"  + {rel.as_posix()}")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    if target_folder.exists():
        shutil.rmtree(target_folder)
    target_folder.mkdir(parents=True, exist_ok=True)

    for rel in files:
        src = source_root / rel
        dst = target_folder / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    print(f"Dossier propre créé : {target_folder}")

    if make_zip:
        if zip_path.exists():
            zip_path.unlink()
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for rel in files:
                src = source_root / rel
                arcname = f"{pkg_name}/{rel.as_posix()}"
                zf.write(src, arcname=arcname)
        zip_sz = zip_path.stat().st_size
        print(f"Archive ZIP créée   : {zip_path} ({fmt_size(zip_sz)})")

    print("\nVérification : aucun fichier .venv/, __pycache__/, settings.json, *.qst ni Autosaves/ inclus.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Génère un dossier et une archive ZIP propres de QStack prêts pour la diffusion aux collègues."
    )
    parser.add_argument(
        "--version",
        default=DEFAULT_VERSION,
        help=f"Numéro de version pour nommer le package (défaut : {DEFAULT_VERSION})",
    )
    parser.add_argument(
        "--out-dir",
        default="",
        help="Dossier de sortie (défaut : <dossier_QStack>/dist)",
    )
    parser.add_argument(
        "--no-zip",
        action="store_true",
        help="Ne crée que le dossier propre sans générer l'archive .zip.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Liste les fichiers inclus sans rien copier ni compresser.",
    )
    parser.add_argument(
        "--include-packager",
        action="store_true",
        help="Inclut également build_release_package.py dans le package diffusé.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source_root = Path(__file__).resolve().parent
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (source_root / "dist")
    return build_package(
        source_root=source_root,
        out_dir=out_dir,
        version=str(args.version).strip() or DEFAULT_VERSION,
        make_zip=not args.no_zip,
        dry_run=bool(args.dry_run),
        include_packager=bool(args.include_packager),
    )


if __name__ == "__main__":
    sys.exit(main())
