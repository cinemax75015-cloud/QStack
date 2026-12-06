# -*- coding: utf-8 -*-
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
