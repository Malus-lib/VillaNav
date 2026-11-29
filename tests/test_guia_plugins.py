# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Todo exemplo de codigo de docs/plugins.md e executado aqui, com pecas falsas."""

import re
import textwrap

import pytest
import yaml

from villanav import gpio
from villanav.blocks.base import REGISTRY
from villanav.core.capabilities import FACTORIES, build_services
from villanav.core.log import EventLog
from villanav.core.plugins import load_plugins
from villanav.core.routine import load_routine
from villanav.core.sim import simulate
from villanav.safety.preflight import Report
from villanav.safety.profile import load_profile

GUIDE = open("docs/plugins.md", encoding="utf-8").read()
FOUND = re.findall(r"<!-- teste: (\w+) -->\n```(\w+)\n(.*?)```", GUIDE, re.S)
EXAMPLES = {name: code for name, _, code in FOUND}


def test_nenhum_exemplo_sem_marca():
    code_blocks = len(re.findall(r"```(?:python|yaml|toml)\n", GUIDE))
    assert code_blocks == len(FOUND), "exemplo sem '<!-- teste: nome -->'"
    assert set(EXAMPLES) == {"funcao", "variacao", "bloco", "camera", "sensor", "detector",
                             "driver", "perfil_gpio", "capacidade", "pacote"}


def load(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    (folder / f"{name}.py").write_text(EXAMPLES[name])
    load_plugins(str(folder))


def routine(tmp_path, body, exige="set()"):
    path = tmp_path / "rotina.py"
    path.write_text("from villanav.core.routine import Limites, Rotina\n"
                    f"ROTINA = Rotina('g', Limites(8, 20, 2, 60), exige={exige})\n"
                    "def executar(drone):\n" + textwrap.indent(body, "    ") + "\n")
    return load_routine(str(path))


def test_funcao_na_rotina(tmp_path):
    path = tmp_path / "rotina.py"
    path.write_text(EXAMPLES["funcao"])
    trace = simulate(load_routine(str(path)), EventLog())
    assert sum(line.startswith("ir para") for line in trace) == 8


def test_variacao_de_bloco_e_bloco_novo(tmp_path):
    load(tmp_path, "variacao")
    load(tmp_path, "bloco")
    loaded = routine(tmp_path, "drone.decolar(altura_m=3)\n"
                               "drone.mover_devagar(frente_m=2)\n"
                               "drone.avisar('cheguei')")
    trace = simulate(loaded, EventLog())
    assert any(line.startswith("ir para norte=2.0") for line in trace)
    assert "msg: aviso: cheguei" in trace and REGISTRY["mover"].name == "mover"


def test_camera(tmp_path):
    pytest.importorskip("numpy")
    from villanav.camera.sources import CAMERAS, Camera

    load(tmp_path, "camera")
    camera = Camera("cinza:320")
    assert camera.read().image.shape == (480, 320, 3)
    camera.close()
    CAMERAS.pop("cinza")


def test_sensor_e_capacidade(tmp_path):
    load(tmp_path, "sensor")
    load(tmp_path, "capacidade")
    loaded = routine(tmp_path, "drone.registrar(f'{drone.ler_distancia()} {drone.contar()} "
                               "{drone.contar()}')", exige="{'distancia', 'contador'}")
    services = build_services(load_profile("profiles/vehicles/sitl_quad.yaml"), loaded.header,
                              EventLog(), str(tmp_path))
    report = Report()
    for check in services.checks:
        check(report)
    assert report.ok, report.render()
    trace = simulate(loaded, EventLog(), services.objects)
    services.close()
    assert trace == ["msg: 1.5 1 2"]
    FACTORIES.pop("distancia"), FACTORIES.pop("contador")


def test_detector(tmp_path):
    pytest.importorskip("numpy")
    import numpy as np

    from villanav.vision.registry import create_detector

    load(tmp_path, "detector")
    model = tmp_path / "m.meuformato"
    model.write_bytes(b"x")
    found = create_detector(str(model), ["coisa"]).infer(np.zeros((48, 64, 3), np.uint8))
    assert found[0].cls == "coisa"
    with pytest.raises(ValueError, match="classes"):
        create_detector(str(model), ["outra"])


def test_driver_com_o_perfil_do_guia(tmp_path, capsys):
    load(tmp_path, "driver")
    config = gpio.validate_config(yaml.safe_load(EXAMPLES["perfil_gpio"])["gpio"])
    out = gpio.Outputs(config)
    assert out.check("reles", "garra") is None and out.check("servos", "tampa") is None
    out.set_relay("garra", True)
    out.set_servo("tampa", 90)
    out.finish(EventLog())
    out.close()
    assert capsys.readouterr().out.split("\n")[:3] == ["rele A True", "servo B 90",
                                                       "rele A False"]


def test_pyproject_do_pacote():
    tomllib = pytest.importorskip("tomllib")          # Python 3.11+
    data = tomllib.loads(EXAMPLES["pacote"])
    assert data["project"]["entry-points"]["villanav.blocks"] == {"meu": "meu_pacote"}


def test_codigo_do_roteiro_do_raspberry(tmp_path, monkeypatch):
    """O script e a rotina do roteiro, com os pinos de mentira do gpiozero."""
    gpiozero = pytest.importorskip("gpiozero")
    from gpiozero.pins.mock import MockFactory, MockPWMPin

    from villanav.vision.simulated import simulated_services

    text = open("docs/teste_raspberry.md", encoding="utf-8").read()
    code = dict(re.findall(r"<!-- teste: (\w+) -->\n```python\n(.*?)```", text, re.S))
    section = re.search(r"```yaml\n(gpio:.*?)```", text, re.S).group(1)
    profile = tmp_path / "p.yaml"
    profile.write_text(open("profiles/vehicles/sitl_quad.yaml").read() + section)

    factory = MockFactory(pin_class=MockPWMPin)
    monkeypatch.setattr(gpiozero.Device, "pin_factory", factory)      # nenhum pino real
    monkeypatch.setattr("builtins.input", lambda prompt="": "s")
    monkeypatch.setattr("sys.argv", ["testar_saidas.py", str(profile)])
    exec(compile(code["saidas"], "testar_saidas.py", "exec"), {})
    assert {pin.info.name for pin in factory.pins.values()} == {"GPIO17", "GPIO18"}

    path = tmp_path / "teste_pi.py"
    path.write_text(code["rotina_pi"])
    loaded = load_routine(str(path))
    services = simulated_services(loaded.header, "achou", load_profile(str(profile)))
    trace = simulate(loaded, EventLog(), services)
    assert "msg: rele 'led' ligado (simulado)" in trace
    assert "msg: servo 'tampa' em 90 graus (simulado)" in trace
