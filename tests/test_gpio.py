# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rele e servo com pinos FALSOS. Nenhum pino real e aberto; nada eletrico e verificado."""

import os
import shutil
import subprocess
import sys
import types

import pytest

from villanav import gpio
from villanav.blocks.base import BlockError
from villanav.core.capabilities import build_services
from villanav.core.log import EventLog
from villanav.core.plugins import load_plugins
from villanav.core.routine import load_routine
from villanav.core.sim import simulate
from villanav.safety.preflight import Report
from villanav.safety.profile import ProfileError, load_profile
from villanav.vision.simulated import simulated_services

PROFILE = "profiles/vehicles/sitl_quad.yaml"
EXAMPLES = "plugins/exemplos"
load_plugins(EXAMPLES)


@pytest.fixture
def board(tmp_path, monkeypatch):
    """Uma placa de mentira: modulo gpiod falso e /sys/class/pwm numa pasta."""
    calls = []
    chip_file = tmp_path / "gpiochip0"
    chip_file.write_text("")

    class Request:
        def set_value(self, line, value):
            calls.append(("set", line, value))

        def release(self):
            calls.append(("release",))

    class Chip:
        used = False

        def __init__(self, path):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get_info(self):
            return types.SimpleNamespace(num_lines=8)

        def get_line_info(self, line):
            return types.SimpleNamespace(used=Chip.used, consumer="outro")

    def request_lines(path, consumer, config):
        calls.append(("request", config))
        return Request()

    line = types.ModuleType("gpiod.line")
    line.Value = types.SimpleNamespace(ACTIVE="on", INACTIVE="off")
    line.Direction = types.SimpleNamespace(OUTPUT="out")
    fake = types.ModuleType("gpiod")
    fake.line, fake.Chip, fake.request_lines = line, Chip, request_lines
    fake.LineSettings = lambda **kw: kw
    monkeypatch.setitem(sys.modules, "gpiod", fake)
    monkeypatch.setitem(sys.modules, "gpiod.line", line)

    root = tmp_path / "pwm"
    channel = root / "pwmchip0" / "pwm1"
    channel.mkdir(parents=True)
    (channel.parent / "npwm").write_text("2\n")
    (channel.parent / "export").write_text("")
    for name in ("period", "duty_cycle", "enable"):
        (channel / name).write_text("0\n")

    relay = f"driver: gpiod, chip: {chip_file}, linha: 3, ativo_baixo: true"
    servo = f"driver: pwm_kernel, canal: 1, raiz: {root}"
    profile = tmp_path / "p.yaml"
    shutil.copy(PROFILE, profile)
    with open(profile, "a") as fh:
        fh.write(f"gpio:\n  reles: {{garra: {{{relay}}}}}\n  servos: {{tampa: {{{servo}}}}}\n")
    return types.SimpleNamespace(calls=calls, channel=channel, profile=str(profile), chip=Chip,
                                 root=str(root), chip_file=str(chip_file))


def routine(tmp_path, body):
    path = tmp_path / "r.py"
    path.write_text("from villanav.core.routine import Limites, Rotina\n"
                    "ROTINA = Rotina('g', Limites(8, 10, 1, 60), exige={'gpio'})\n"
                    f"def executar(drone):\n    {body}\n")
    return load_routine(str(path))


def checked(board, tmp_path):
    header = routine(tmp_path, "pass").header
    services = build_services(load_profile(board.profile), header, EventLog(), None)
    report = Report()
    for check in services.checks:
        check(report)
    return services, report


def test_nucleo_nao_traz_driver_nem_biblioteca():
    code = ("import sys, villanav.cli, villanav.core.drone\n"
            "from villanav.gpio import DRIVERS\n"
            "assert DRIVERS == {'reles': {}, 'servos': {}}\n"
            "assert 'gpiod' not in sys.modules and 'gpiozero' not in sys.modules\n")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=os.getcwd())


def test_exemplos_carregam_sem_as_bibliotecas():
    assert set(gpio.DRIVERS["reles"]) >= {"gpiod", "gpiozero"}
    assert set(gpio.DRIVERS["servos"]) >= {"pwm_kernel", "gpiozero"}


def test_checagem_so_le(board, tmp_path):
    services, report = checked(board, tmp_path)
    assert report.ok, report.render()
    services.close()
    assert board.calls == [] and (board.channel / "duty_cycle").read_text() == "0\n"


def test_canal_ja_em_uso_avisa_sem_bloquear(board, tmp_path):
    _, report = checked(board, tmp_path)              # a placa falsa ja tem o canal exportado
    assert report.ok and "canal ja em uso" in report.render()
    shutil.rmtree(board.channel)
    _, report = checked(board, tmp_path)
    assert report.ok and "canal ja em uso" not in report.render()


def test_pino_em_uso_ou_sem_pwm_reprova(board, tmp_path):
    board.chip.used = True
    shutil.rmtree(board.channel.parent)
    _, report = checked(board, tmp_path)
    text = report.render()
    assert not report.ok and "em uso por 'outro'" in text and "PWM nao habilitado" in text


def test_aciona_rele_e_servo(board):
    out = gpio.Outputs(load_profile(board.profile).gpio)
    out.set_relay("garra", True)
    out.set_relay("garra", False)
    (kind, config), second = board.calls
    assert kind == "request" and config[3] == {"direction": "out", "active_low": True,
                                               "output_value": "on"}
    assert second == ("set", 3, "off")
    out.set_servo("tampa", 90)
    assert (board.channel / "duty_cycle").read_text() == "1500000"
    assert (board.channel / "period").read_text() == "20000000"
    out.close()
    assert board.calls[-1] == ("release",)
    assert (board.channel / "enable").read_text() == "1"        # o servo fica como esta
    with pytest.raises(gpio.GpioError, match="angulo"):
        out.set_servo("tampa", 181)
    with pytest.raises(gpio.GpioError, match="ha: garra"):
        out.set_relay("gara", True)


def test_gpiozero_com_pinos_de_mentira(monkeypatch):
    gpiozero = pytest.importorskip("gpiozero")
    from gpiozero.pins.mock import MockFactory, MockPWMPin

    factory = MockFactory(pin_class=MockPWMPin)
    monkeypatch.setattr(gpiozero.Device, "pin_factory", factory)     # nenhum pino real
    config = gpio.validate_config({
        "reles": {"r": {"driver": "gpiozero", "pino": 17, "ativo_baixo": True}},
        "servos": {"s": {"driver": "gpiozero", "pino": 18}}})
    out = gpio.Outputs(config)
    assert out.check("reles", "r") and out.check("servos", "s")
    assert factory.pins == {}                                        # a checagem nao abre pino
    out.set_relay("r", True)
    assert factory.pin(17).state == 0                                # ativo em nivel baixo
    out.set_relay("r", False)
    assert factory.pin(17).state == 1
    out.set_servo("s", 90)
    pin = factory.pin(18)                       # 'state' e o ciclo ativo, de 0 a 1
    assert pin.state / pin.frequency == pytest.approx(1500e-6, abs=2e-5)
    out.close()


def test_driver_proprio_de_outra_biblioteca(tmp_path):
    seen = []

    @gpio.register_relay("meu_teste")
    class Mine:
        def __init__(self, options):
            gpio.reject_unknown(options, {"porta"})
            self.port = options["porta"]

        def check(self):
            return None

        def set(self, on):
            seen.append((self.port, on))

        def close(self):
            seen.append("fechou")

    try:
        out = gpio.Outputs(gpio.validate_config(
            {"reles": {"x": {"driver": "meu_teste", "porta": "A", "ao_terminar": "desligado"}}}))
        out.set_relay("x", True)
        out.finish(EventLog())
        out.close()
        assert seen == [("A", True), ("A", False), "fechou"]
    finally:
        gpio.DRIVERS["reles"].pop("meu_teste")


@pytest.mark.parametrize("section,text", [
    ({"reles": {"a": {"driver": "gpiod"}}}, "linha"),
    ({"reles": {"a": {"driver": "gpiod", "linha": 1, "pino": 3}}}, "desconhecidas: pino"),
    ({"servos": {"a": {"driver": "pwm_kernel", "canal": 0, "pulso_min_us": 3000}}}, "pulso"),
    ({"reles": {"a": {"driver": "inexistente"}}}, "nao registrado"),
])
def test_driver_confere_as_opcoes(section, text):
    out = gpio.Outputs(gpio.validate_config(section))
    kind = next(iter(section))
    with pytest.raises(gpio.GpioError, match=text):
        out.check(kind, "a")


@pytest.mark.parametrize("text", [
    "gpio: {rele: {}}", "gpio: {reles: {a: {linha: 3}}}",
    "gpio: {reles: {a: {driver: gpiod, ao_terminar: true}}}",
    "gpio: {servos: {a: {driver: pwm_kernel, ao_terminar_graus: 200}}}",
])
def test_perfil_recusa_saida_errada(tmp_path, text):
    path = tmp_path / "p.yaml"
    shutil.copy(PROFILE, path)
    with open(path, "a") as fh:
        fh.write(text + "\n")
    with pytest.raises(ProfileError):
        load_profile(str(path))


def run(board, tmp_path, body):
    loaded = routine(tmp_path, body)
    services = simulated_services(loaded.header, "nada", load_profile(board.profile))
    return simulate(loaded, EventLog(), services)


def test_simular_mostra_e_valida(board, tmp_path):
    trace = run(board, tmp_path, "drone.rele('garra', ligado=True)\n"
                                 "    drone.servo('tampa', angulo_graus=45)")
    assert trace == ["msg: rele 'garra' ligado (simulado)",
                     "msg: servo 'tampa' em 45 graus (simulado)"]
    assert board.calls == []
    for body, text in (("drone.rele('gara', ligado=True)", "gara"),
                       ("drone.rele('garra', ligado='nao')", "True ou False"),
                       ("drone.servo('tampa', angulo_graus=500)", "angulo")):
        with pytest.raises(BlockError, match=text):
            run(board, tmp_path, body)


def test_blocos_acionam_fora_da_simulacao(board, tmp_path):
    out = gpio.Outputs(load_profile(board.profile).gpio)
    loaded = routine(tmp_path, "drone.rele('garra', ligado=True)\n"
                               "    drone.servo('tampa', angulo_graus=0)")
    trace = simulate(loaded, EventLog(), {"gpio": out})     # sem 'simulacao': caminho real
    assert [kind for kind, *_ in board.calls] == ["request"]
    assert (board.channel / "duty_cycle").read_text() == "1000000"
    assert trace == ["msg: rele 'garra' ligado", "msg: servo 'tampa' em 0 graus"]


def test_estado_final_do_perfil(board):
    config = gpio.validate_config({
        "reles": {"a": {"driver": "gpiod", "linha": 1, "chip": board.chip_file,
                        "ao_terminar": "desligado"},
                  "b": {"driver": "gpiod", "linha": 2, "chip": board.chip_file}},
        "servos": {"s": {"driver": "pwm_kernel", "canal": 1, "raiz": board.root,
                         "ao_terminar_graus": 180}}})
    gpio.Outputs(config).finish(EventLog())
    (kind, lines), = board.calls                     # so o rele que declarou estado
    assert kind == "request" and lines[1]["output_value"] == "off"
    assert (board.channel / "duty_cycle").read_text() == "2000000"
