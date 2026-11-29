# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Blocos externos (sem alterar o nucleo) e vigilancia em voo sem SITL."""

import textwrap
import time

import pytest

from villanav.blocks.base import REGISTRY, Block, BlockError, register
from villanav.core.log import EventLog
from villanav.core.plugins import PluginError, load_plugins
from villanav.core.routine import Limites, load_routine
from villanav.core.sim import SimAdapter, simulate
from villanav.safety.profile import load_profile
from villanav.safety.watch import Watch

PROFILE = "profiles/vehicles/sitl_quad.yaml"


def test_bloco_externo_vira_metodo(tmp_path):
    load_plugins("plugins/exemplos")
    assert "panorama" in REGISTRY
    path = tmp_path / "r.py"
    path.write_text(textwrap.dedent("""
        from villanav.core.routine import Limites, Rotina
        ROTINA = Rotina(nome="p", limites=Limites(8, 10, 1, 60))
        def executar(drone):
            drone.decolar(altura_m=3)
            drone.panorama(passos=4, pausa_s=0)
            drone.pousar()
    """))
    trace = simulate(load_routine(str(path)), EventLog())
    assert sum("girar" in line for line in trace) == 4


def test_plugin_com_erro_e_nome_repetido(tmp_path):
    (tmp_path / "ruim.py").write_text("import nao_existe_mesmo\n")
    with pytest.raises(PluginError, match="ruim.py"):
        load_plugins(str(tmp_path))

    class Outro(Block):
        name = "mover"

    with pytest.raises(BlockError, match="ja existe"):
        register(Outro)


class Fake:
    home = (-22.0, -47.9)
    airborne_since = None

    def __init__(self, adapter):
        self.adapter = adapter

    def telemetry(self):
        return self.adapter.telemetry()


def make(temperature=lambda: 40.0):
    adapter = SimAdapter()
    adapter.age = lambda name: 0.1
    adapter.t.alt_rel, adapter.t.fix_type, adapter.t.ekf_flags = 4.0, 6, 831
    watch = Watch(adapter, load_profile(PROFILE), Limites(8, 15, 2, 100), temperature)
    watch.HOLD_S = dict.fromkeys(Watch.HOLD_S, 0.0)
    return adapter, watch, Fake(adapter)


def test_sem_problema_nao_dispara():
    _, watch, vehicle = make()
    assert watch.check(vehicle, "pousar") is None


@pytest.mark.parametrize("field,value,name", [
    ("voltage", 10.0, "bateria"), ("fix_type", 1, "gps"), ("ekf_flags", 128, "gps"),
    ("alt_rel", 12.0, "geofence"), ("lat", -22.001, "geofence"),
])
def test_condicoes(field, value, name):
    adapter, watch, vehicle = make()
    setattr(adapter.t, field, value)
    assert watch.check(vehicle, "rtl")[0] == name


def test_temperatura_duracao_e_telemetria():
    adapter, watch, vehicle = make(temperature=lambda: 130.0)
    assert watch.check(vehicle, "rtl")[::2] == ("temperatura", "rtl")
    adapter, watch, vehicle = make()
    vehicle.airborne_since = time.monotonic() - 200
    assert watch.check(vehicle, "pairar")[::2] == ("duracao", "pairar")
    adapter, watch, vehicle = make()
    adapter.age = lambda name: 9.0
    assert watch.check(vehicle, "rtl")[::2] == ("telemetria", "pousar")


def test_condicao_precisa_persistir():
    adapter, watch, vehicle = make()
    watch.HOLD_S["bateria"] = 60.0
    adapter.t.voltage = 9.0
    assert watch.check(vehicle, "pousar") is None


def test_sensor_externo_avisa_que_nao_e_critico(tmp_path):
    """RF13/RF15: sensor de fora vira capacidade, com aviso no carregamento."""
    from villanav.core.capabilities import build_services
    from villanav.safety.preflight import Report

    load_plugins("plugins/exemplos")
    path = tmp_path / "r.py"
    path.write_text(textwrap.dedent("""
        from villanav.core.routine import Limites, Rotina
        ROTINA = Rotina("s", Limites(8, 10, 1, 60), exige={"temperatura_placa"})
        def executar(drone):
            drone.registrar(str(drone.ler_temperatura()))
    """))
    header = load_routine(str(path)).header
    log = EventLog(str(tmp_path / "e.jsonl"))
    services = build_services(load_profile(PROFILE), header, log, str(tmp_path))
    report = Report()
    for check in services.checks:
        check(report)
    services.close()
    log.close()
    assert "NAO e critico" in (tmp_path / "e.jsonl").read_text()
    assert report.items[0].status in ("AVISO", "FALHA") and "temperatura_placa" in \
        report.items[0].name


def test_ler_temperatura_executa(tmp_path):
    from villanav.sensors import Sensor

    class Falso(Sensor):
        def measure(self):
            return 42.0

    load_plugins("plugins/exemplos")
    path = tmp_path / "r.py"
    path.write_text("from villanav.core.routine import Limites, Rotina\n"
                    "ROTINA = Rotina('s', Limites(8, 10, 1, 60), exige={'temperatura_placa'})\n"
                    "def executar(drone):\n"
                    "    drone.registrar(f'li {drone.ler_temperatura():.0f}')\n")
    trace = simulate(load_routine(str(path)), EventLog(), {"temperatura_placa": Falso()})
    assert trace == ["msg: temperatura da placa: 42 C", "msg: li 42"]


def test_plugin_instalado_como_pacote(tmp_path, monkeypatch):
    """Entry point 'villanav.blocks', como o pip deixa um pacote instalado."""
    (tmp_path / "meu_pacote.py").write_text(
        "from villanav.blocks.base import Block, register\n"
        "@register\n"
        "class DoPacote(Block):\n"
        "    name = 'do_pacote'\n"
        "    def run(self, p, ctx):\n"
        "        return 1\n")
    info = tmp_path / "meu_pacote-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: meu-pacote\nVersion: 1.0\n")
    (info / "entry_points.txt").write_text("[villanav.blocks]\nmeu = meu_pacote\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        assert "meu" in load_plugins(str(tmp_path / "sem_pasta"))
        assert "do_pacote" in REGISTRY
    finally:
        REGISTRY.pop("do_pacote", None)
