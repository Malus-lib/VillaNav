# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Fase 1: preflight no SITL, com falhas simuladas que precisam bloquear."""

import time

import pytest

from tests.sitl import VEHICLE_URL, Sitl, wait_flight_ready
from villanav.cli import main
from villanav.flight.pymavlink_adapter import PymavlinkAdapter
from villanav.safety.preflight import run_preflight
from villanav.safety.profile import load_profile

pytestmark = pytest.mark.sitl
PROFILE = "profiles/vehicles/sitl_quad.yaml"     # aponta para a instancia 0


@pytest.fixture(scope="module")
def stack():
    with Sitl() as sitl:
        vehicle = PymavlinkAdapter(VEHICLE_URL)
        vehicle.connect()
        assert wait_flight_ready(vehicle)
        yield vehicle, sitl.open_pilot()
        vehicle.close()


def failures(vehicle):
    return [f"{i.group}: {i.name}" for i in
            run_preflight(vehicle, load_profile(PROFILE)).failures()]


def test_sitl_configurado_passa(stack):
    vehicle, _ = stack
    report = run_preflight(vehicle, load_profile(PROFILE))
    assert report.ok, report.render()
    assert {i.group for i in report.items} >= {"Veiculo", "GPS", "Bateria", "Failsafes",
                                               "Radio", "Telemetria"}
    assert vehicle.armed is False


@pytest.mark.parametrize("param,bad,good,expected", [
    ("SIM_BATT_VOLTAGE", 10.8, 12.6, "Bateria: tensao total"),
    ("FENCE_ENABLE", 0, 1, "Failsafes: geofence ligada"),
    ("FENCE_ALT_MAX", 12, 50, "Failsafes: geofence: teto"),
    ("BATT_FS_LOW_ACT", 0, 2, "Failsafes: bateria baixa"),
    ("FS_GCS_ENABLE", 0, 1, "Failsafes: estacao de solo (GCS)"),
    ("FLTMODE2", 5, 9, "Radio: LAND acessivel pelo radio"),
    ("SIM_RC_FAIL", 1, 0, "Radio: radio ligado, com sinal recente"),
    ("ARMING_SKIPCHK", 2, 0, "Veiculo: checagens de armamento"),
    ("SIM_GPS1_NUMSATS", 5, 10, "GPS: satelites"),
])
def test_falha_simulada_bloqueia(stack, param, bad, good, expected):
    vehicle, pilot = stack
    pilot.set_param(param, bad)
    try:
        deadline = time.monotonic() + 25
        found = []
        while time.monotonic() < deadline:
            time.sleep(2)
            found = failures(vehicle)
            if expected in found:
                break
        assert expected in found, found
    finally:
        pilot.set_param(param, good)
        time.sleep(3)


def test_checagens_desligadas_passam_so_com_permissao_no_perfil(stack):
    vehicle, pilot = stack
    profile = load_profile(PROFILE)
    profile.allow_skipped_arming_checks = True
    pilot.set_param("ARMING_SKIPCHK", 2)
    try:
        deadline = time.monotonic() + 25
        report = None
        while time.monotonic() < deadline:
            time.sleep(2)
            report = run_preflight(vehicle, profile)
            item = next(i for i in report.items if i.name == "checagens de armamento")
            if report.ok and item.status == "AVISO":
                break
        assert report.ok and item.status == "AVISO", report.render()
        assert "Veiculo: checagens de armamento" in failures(vehicle)    # sem a permissao
    finally:
        pilot.set_param("ARMING_SKIPCHK", 0)
        time.sleep(3)


# os testes daqui para baixo fecham a conexao compartilhada: ficam por ultimo
def run_check(tmp_path, capsys, camera):
    """'check --rotina' com camera de plugin declarada em 'exige'."""
    profile = tmp_path / "p.yaml"
    profile.write_text(open(PROFILE).read() + f'camera: {{fonte: "{camera}"}}\n')
    routine = tmp_path / "r.py"
    routine.write_text("from villanav.core.routine import Limites, Rotina\n"
                       "ROTINA = Rotina('c', Limites(8, 15, 1, 60), exige={'camera'})\n"
                       "def executar(drone):\n    pass\n")
    code = main(["check", "--perfil", str(profile), "--rotina", str(routine),
                 "--plugins", "plugins/exemplos"])
    return code, capsys.readouterr().out


def test_comando_check_confere_capacidades_da_rotina(stack, tmp_path, capsys):
    pytest.importorskip("cv2")
    vehicle, _ = stack
    vehicle.close()                      # a porta aceita um cliente por vez
    time.sleep(1)
    code, out = run_check(tmp_path, capsys, "teste:verde")
    assert code == 0 and "camera: quadro de 640x480" in out, out
    time.sleep(1)
    code, out = run_check(tmp_path, capsys, "teste:roxo")
    assert code == 1 and "cor desconhecida" in out, out
    assert not (tmp_path / "fotos").exists()


def test_comando_check(stack, capsys):
    vehicle, _ = stack
    vehicle.close()                      # a porta aceita um cliente por vez
    time.sleep(1)
    code = main(["check", "--perfil", PROFILE])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "LAND acessivel" in out and "nada foi armado" in out
