# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rele e servo com pinos FALSOS. Nenhum pino real e aberto; nada eletrico e verificado."""

import os
import shutil
import sys
import types

import pytest

from villanav import gpio
from villanav.blocks.base import BlockError
from villanav.core.capabilities import build_services
from villanav.core.log import EventLog
from villanav.core.routine import load_routine
from villanav.core.sim import simulate
from villanav.safety.preflight import Report
from villanav.safety.profile import ProfileError, load_profile
from villanav.vision.simulated import simulated_services

PROFILE = "profiles/vehicles/sitl_quad.yaml"
OUTPUTS = ("gpio:\n"
           "  reles: {garra: {chip: CHIP, linha: 3, ativo_baixo: true}}\n"
           "  servos: {tampa: {canal: 1}}\n")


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

    channel = tmp_path / "pwm" / "pwmchip0" / "pwm1"
    channel.mkdir(parents=True)
    (channel.parent / "npwm").write_text("2\n")
    (channel.parent / "export").write_text("")
    for name in ("period", "duty_cycle", "enable"):
        (channel / name).write_text("0\n")
    monkeypatch.setattr(gpio, "PWM_ROOT", str(tmp_path / "pwm"))

    profile = tmp_path / "p.yaml"
    shutil.copy(PROFILE, profile)
    with open(profile, "a") as fh:
        fh.write(OUTPUTS.replace("CHIP", str(chip_file)))
    return types.SimpleNamespace(calls=calls, channel=channel, profile=str(profile), chip=Chip)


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


def test_canal_ja_em_uso_avisa_sem_bloquear(board, tmp_path):
    _, report = checked(board, tmp_path)              # a placa falsa ja tem o canal exportado
    assert report.ok and "canal ja em uso" in report.render()
    shutil.rmtree(board.channel)
    _, report = checked(board, tmp_path)
    assert report.ok and "canal ja em uso" not in report.render()


def test_checagem_so_le(board, tmp_path):
    services, report = checked(board, tmp_path)
    assert report.ok, report.render()
    assert board.calls == [] and (board.channel / "duty_cycle").read_text() == "0\n"
    services.close()
    assert board.calls == []


def test_pino_em_uso_ou_sem_pwm_reprova(board, tmp_path):
    board.chip.used = True
    shutil.rmtree(board.channel.parent)
    _, report = checked(board, tmp_path)
    text = report.render()
    assert not report.ok and "em uso por 'outro'" in text and "PWM nao habilitado" in text


def test_aciona_rele_e_servo(board):
    profile = load_profile(board.profile)
    out = gpio.Outputs(profile.gpio)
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


@pytest.mark.parametrize("text", [
    "gpio: {rele: {}}", "gpio: {reles: {a: {pino: 3}}}", "gpio: {reles: {a: {linha: -1}}}",
    "gpio: {servos: {a: {canal: 0, pulso_min_us: 2000, pulso_max_us: 1000}}}",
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


def test_nucleo_importa_sem_gpiod():
    import subprocess
    code = "import sys, villanav.cli, villanav.core.drone; assert 'gpiod' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=os.getcwd())


def test_estado_final_do_perfil(board, tmp_path):
    config = gpio.validate_config({"reles": {"a": {"linha": 1, "chip": str(tmp_path / "gpiochip0"),
                                                   "ao_terminar": "desligado"},
                                             "b": {"linha": 2}},
                                   "servos": {"s": {"canal": 1, "ao_terminar_graus": 180}}})
    out = gpio.Outputs(config)
    out.finish(EventLog())
    (kind, lines), = board.calls                     # so o rele que declarou estado
    assert kind == "request" and lines[1]["output_value"] == "off"
    assert (board.channel / "duty_cycle").read_text() == "2000000"


@pytest.mark.parametrize("section", [
    {"reles": {"a": {"linha": 1, "ao_terminar": True}}},
    {"servos": {"s": {"canal": 0, "ao_terminar_graus": 200}}},
])
def test_estado_final_errado_e_recusado(section):
    with pytest.raises(ValueError):
        gpio.validate_config(section)
