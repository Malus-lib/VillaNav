#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Fase 0: prova de conexao, decolagem e pouso. SOMENTE SITL.

Uso:  python tools/prova_decolagem.py [--so-conectar]
O script sobe o proprio SITL; recusa-se a armar se nao for simulacao local.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.sitl import VEHICLE_URL, Sitl, wait_flight_ready  # noqa: E402
from villanav.flight.pymavlink_adapter import LANDED_ON_GROUND, PymavlinkAdapter  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--so-conectar", action="store_true")
    parser.add_argument("--altura", type=float, default=3.0)
    args = parser.parse_args()
    with Sitl():
        vehicle = PymavlinkAdapter(VEHICLE_URL)
        vehicle.connect()
        try:
            assert vehicle.wait_for(lambda t: t.mode is not None, 10), "sem modo"
            print(f"Python {sys.version.split()[0]}: conectado, modo {vehicle.mode}")
            if args.so_conectar:
                return
            # trava: so SITL local
            assert vehicle.device.startswith("tcp:127.0.0.1:")
            assert vehicle.get_param("SIM_SPEEDUP") is not None, "nao parece SITL"
            assert wait_flight_ready(vehicle), "SITL nao ficou pronto"
            vehicle.set_mode("GUIDED")
            vehicle.arm()
            vehicle.takeoff(args.altura)
            assert vehicle.wait_for(
                lambda t: t.alt_rel is not None and t.alt_rel > 0.85 * args.altura
                and abs(t.vd) < 0.2, 40), "nao decolou"
            print(f"decolou: {vehicle.telemetry().alt_rel:.2f} m")
            time.sleep(3)
            vehicle.land()
            assert vehicle.wait_for(
                lambda t: t.armed is False and t.landed_state == LANDED_ON_GROUND, 60), "nao pousou"
            print("pousou e desarmou")
        finally:
            vehicle.close()


if __name__ == "__main__":
    main()
