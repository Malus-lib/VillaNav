# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Movimento em voo no SITL: o nariz so muda com 'girar'."""

import os
import re

import pytest

from tests.missions import ROOT, Flight

pytestmark = pytest.mark.sitl


def test_mover_e_ir_para_gps_nao_viram_o_nariz(tmp_path):
    with Flight(tmp_path) as f:
        f.start("def anotar(nome):\n"
                "    n, l = drone.posicao\n"
                "    drone.registrar(f'{nome}: {drone.rumo_graus:.0f} {n:.1f} {l:.1f};')\n"
                "drone.decolar(altura_m=4)\n"
                "drone.girar(direita_graus=90)\n"
                "anotar('girou')\n"
                "drone.mover(direita_m=6)\n"
                "anotar('direita')\n"
                "drone.mover(tras_m=6)\n"
                "anotar('tras')\n"
                "drone.mover(tras_m=6)\n"
                "anotar('tras2')\n"
                "drone.ir_para_gps(-22.0, -47.9, altura_m=4)\n"
                "anotar('gps')\n"
                "drone.pousar()", dist=30)
        f.wait(lambda: f.state().get("final"), 200, "fim")
        assert f.finish()["phase"] == "concluido", f.messages()
        found = {name: (float(h), float(n), float(l)) for name, h, n, l in re.findall(
            r"(\w+): (\d+) (-?[\d.]+) (-?[\d.]+);", f.messages())}
        # nariz para o leste: direita = sul, tras = oeste
        expected = {"girou": (0, 0), "direita": (-6, 0), "tras": (-6, -6),
                    "tras2": (-6, -12), "gps": (0, 0)}
        for name, (north, east) in expected.items():
            heading, n, l = found[name]
            assert abs(heading - 90) < 10, (name, found)
            assert abs(n - north) < 1.2 and abs(l - east) < 1.2, (name, found)


def test_pairar_e_panorama_em_voo(tmp_path):
    with Flight(tmp_path) as f:
        f.start("drone.decolar(altura_m=4)\n"
                "drone.mover(frente_m=4)\n"
                "drone.pairar()\n"
                "antes = drone.posicao\n"
                "drone.esperar(segundos=5)\n"
                "depois = drone.posicao\n"
                "drone.registrar(f'deriva {abs(depois[0] - antes[0]) + abs(depois[1] - antes[1]):.2f};')\n"
                "rumo = drone.rumo_graus\n"
                "drone.panorama(passos=4, pausa_s=0.5)\n"
                "drone.registrar(f'rumos {rumo:.0f} {drone.rumo_graus:.0f};')\n"
                "drone.pousar()", plugins=os.path.join(ROOT, "plugins", "exemplos"))
        f.wait(lambda: f.state().get("final"), 200, "fim")
        assert f.finish()["phase"] == "concluido", f.messages()
        text = f.messages()
        assert float(re.search(r"deriva ([\d.]+);", text).group(1)) < 0.8, text
        assert "panorama: parada 4 de 4" in text
        before, after = map(float, re.search(r"rumos (\d+) (\d+);", text).groups())
        assert abs((after - before + 180) % 360 - 180) < 15, text


@pytest.mark.parametrize("body,expected", [
    ("drone.servo('t', angulo_graus=0)", "2000000"),                     # conclui: aplica
    ("drone.servo('t', angulo_graus=0)\nraise RuntimeError('x')", "1000000"),   # falha: nao
])
def test_estado_final_so_quando_a_rotina_conclui(tmp_path, body, expected):
    channel = tmp_path / "sys" / "pwmchip0" / "pwm0"              # PWM falso: nenhum pino real
    channel.mkdir(parents=True)
    (channel.parent / "npwm").write_text("1")
    (channel.parent / "export").write_text("")
    for name in ("period", "duty_cycle", "enable"):
        (channel / name).write_text("0")
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "pwm_falso.py").write_text(
        f"from villanav import gpio\ngpio.PWM_ROOT = {str(tmp_path / 'sys')!r}\n")
    with Flight(tmp_path) as f:
        with open(f.profile, "a") as fh:
            fh.write("gpio: {servos: {t: {canal: 0, ao_terminar_graus: 180}}}\n")
        f.start(body, plugins=str(plugins), extra=", exige={'gpio'}")
        f.wait(lambda: f.state().get("final"), 120, "fim")
        f.finish()
        assert (channel / "duty_cycle").read_text() == expected, f.messages()
