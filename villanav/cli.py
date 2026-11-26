# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Entrada unica do VillaNav."""

import argparse
import sys

from villanav import __version__
from villanav.flight.adapter import FlightError
from villanav.safety.profile import ProfileError, load_profile


def cmd_check(args):
    from villanav.flight.pymavlink_adapter import PymavlinkAdapter
    from villanav.safety.diagnose import serial_problem
    from villanav.safety.preflight import run_preflight

    profile = load_profile(args.perfil)
    problem = serial_problem(profile.device)
    if problem:
        print(problem)
        return 1
    routine = None
    if args.rotina:
        from villanav.core.routine import load_routine
        routine = load_routine(args.rotina)
    vehicle = PymavlinkAdapter(profile.device, profile.baud)
    try:
        vehicle.connect()
    except FlightError as exc:
        print(f"CONEXAO: {exc} — voo e captura indisponiveis — ver docs/instalacao.md")
        return 1
    try:
        report = run_preflight(vehicle, profile, routine)
    finally:
        vehicle.close()
    print(report.render())
    if report.ok:
        print("\ncheck: nenhum impedimento encontrado (nada foi armado nem alterado)")
        return 0
    print(f"\ncheck: {len(report.failures())} impedimento(s); o voo esta bloqueado")
    return 1


def build_parser():
    parser = argparse.ArgumentParser(
        prog="villanav", description="Missoes para multirrotores ArduPilot no terminal.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="preflight somente leitura, sem armar")
    check.add_argument("--perfil", required=True, help="perfil de veiculo (YAML)")
    check.add_argument("--rotina", help="confere tambem os limites desta rotina")
    check.set_defaults(func=cmd_check)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ProfileError as exc:
        print(exc)
        return 2
    except FlightError as exc:
        print(f"FALHA: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
