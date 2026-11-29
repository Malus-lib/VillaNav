# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""O que o 'check' assume sobre o radio, conferido contra o ArduPilot no SITL (sem armar)."""

import time

import pytest

from tests.sitl import VEHICLE_URL, Sitl, wait_flight_ready
from villanav.flight.modes import MODE_NUMBERS
from villanav.flight.pymavlink_adapter import PymavlinkAdapter
from villanav.safety.preflight import MODE_SWITCH_RANGES, Report, check_radio

pytestmark = pytest.mark.sitl
LAND = MODE_NUMBERS["LAND"]


def hold_channel(pilot, channel, pwm, seconds=1.2):
    """Radio de mentira: mantem um canal num valor (os outros ficam como estao)."""
    values = [65535] * 8
    values[channel - 1] = pwm
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with pilot.lock:
            pilot.conn.mav.rc_channels_override_send(1, 1, *values)
        time.sleep(0.1)


def radio_report(vehicle):
    report = Report()
    check_radio(vehicle, report)
    return next(i for i in report.items if i.name == "LAND acessivel pelo radio")


def test_faixas_de_pwm_da_chave_de_modos(tmp_path):
    modes = [0, 2, 9, 1, 0, 2]      # modos das posicoes 1 a 6 (nenhum exige GPS)
    params = {f"FLTMODE{n}": mode for n, mode in enumerate(modes, 1)}
    with Sitl(extra_params={**params, "FLTMODE_CH": 5}) as sitl:
        vehicle = PymavlinkAdapter(VEHICLE_URL)
        vehicle.connect()
        assert wait_flight_ready(vehicle)
        pilot = sitl.open_pilot()
        # os dois extremos de cada faixa que o 'check' mostra
        edges = [(1000, 1), (1230, 1), (1231, 2), (1360, 2), (1361, 3), (1490, 3),
                 (1491, 4), (1620, 4), (1621, 5), (1749, 5), (1750, 6), (2000, 6)]
        wrong = []
        for pwm, slot in edges:
            hold_channel(pilot, 5, pwm)
            if pilot.mode_number != modes[slot - 1]:
                wrong.append((pwm, slot, pilot.mode_number))
        assert not wrong, wrong
        item = radio_report(vehicle)
        assert item.status.strip() == "OK" and MODE_SWITCH_RANGES[2] in item.value
        assert not vehicle.armed
        vehicle.close()


def test_chave_auxiliar_18_e_land(tmp_path):
    params = {f"FLTMODE{n}": 0 for n in range(1, 7)}
    with Sitl(extra_params=params) as sitl:
        # a porta do "piloto" so abre depois de um primeiro cliente na principal
        first = PymavlinkAdapter(VEHICLE_URL)
        first.connect()
        sitl.set_and_reboot({"RC7_OPTION": 18})
        first.close()
        vehicle = PymavlinkAdapter(VEHICLE_URL)
        vehicle.connect()
        assert wait_flight_ready(vehicle)
        pilot = sitl.open_pilot()
        item = radio_report(vehicle)
        assert item.status.strip() == "OK" and "canal 7" in item.value, item
        hold_channel(pilot, 7, 1000, 2.0)
        assert pilot.mode_number != LAND
        hold_channel(pilot, 7, 2000, 2.0)
        assert pilot.mode_number == LAND, pilot.mode_number
        vehicle.close()
