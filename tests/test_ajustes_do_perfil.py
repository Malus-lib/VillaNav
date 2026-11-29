# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Escolhas do dono no perfil: checagens de armamento e ajustes da vigilancia (sem voo)."""

import shutil

import pytest

from villanav.safety import confirm as confirm_module
from villanav.safety.preflight import Report, check_vehicle
from villanav.safety.profile import ProfileError, load_profile

PROFILE = "profiles/vehicles/sitl_quad.yaml"


def profile_with(tmp_path, text):
    path = tmp_path / "p.yaml"
    shutil.copy(PROFILE, path)
    with open(path, "a") as fh:
        fh.write(text + "\n")
    return load_profile(str(path))


class Vehicle:
    sysid, vehicle_type = 1, 2

    def __init__(self, params):
        self.params = params

    def telemetry(self):
        return type("T", (), {"armed": False, "prearm_ok": True})()

    def recent_statustext(self, seconds):
        return []

    def get_param(self, name):
        return self.params.get(name)


def arming_item(params, allow):
    report = Report()
    check_vehicle(Vehicle(params), report, allow)
    return report, report.items[-1]


@pytest.mark.parametrize("params", [{"ARMING_SKIPCHK": 2}, {"ARMING_CHECK": 0}])
def test_checagens_desligadas_so_passam_com_o_perfil(params):
    assert not arming_item(params, False)[0].ok
    report, item = arming_item(params, True)
    assert report.ok and item.status == "AVISO" and "DESATIVADAS" in item.value


def test_sem_conseguir_ler_o_parametro_continua_bloqueando():
    assert not arming_item({}, True)[0].ok


def test_permissao_e_falsa_por_padrao(tmp_path):
    assert load_profile(PROFILE).allow_skipped_arming_checks is False
    allowed = profile_with(tmp_path, "permitir: {armamento_sem_checagens: true}")
    assert allowed.allow_skipped_arming_checks is True


@pytest.mark.parametrize("params,groups", [
    ({"ARMING_SKIPCHK": 2}, ["Veiculo"]), ({"ARMING_SKIPCHK": 0}, []),
])
def test_voar_sem_checagens_pede_confirmacao_propria(monkeypatch, params, groups):
    asked = []
    monkeypatch.setattr(confirm_module.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(confirm_module, "_ask", lambda prompt: asked.append(prompt) or "n")
    report = arming_item(params, True)[0]
    report.add("GPS", "x", True, "ok")
    assert confirm_module.confirm(report, "r", 0.0) is False
    assert asked[0].startswith(f"Confirma o grupo {(groups or ['GPS'])[0]}?")


def test_ajustes_da_vigilancia(tmp_path):
    tuned = profile_with(tmp_path, "ajustes_vigilancia: {folga_altura_m: 4, gps_s: 1}")
    assert tuned.watch_tuning["folga_altura_m"] == 4 and tuned.watch_tuning["gps_s"] == 1
    assert tuned.watch_tuning["bateria_s"] == 5.0
    from villanav.core.routine import Limites
    from villanav.safety.watch import Watch
    watch = Watch(None, tuned, Limites(8, 15, 2, 100))
    assert watch.hold_s["gps"] == 1 and watch.tuning["folga_altura_m"] == 4


@pytest.mark.parametrize("text", [
    "ajustes_vigilancia: {folga_altura: 4}", "ajustes_vigilancia: {gps_s: -1}",
    "ajustes_vigilancia: {gps_s: rapido}", "permitir: {armamento_sem_checagens: sim}",
    "permitir: {tudo: true}",
])
def test_ajuste_errado_recusa_o_perfil(tmp_path, text):
    with pytest.raises(ProfileError):
        profile_with(tmp_path, text)
