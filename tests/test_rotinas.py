# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rotinas: validacao offline, limites e drone simulado (sem SITL)."""

import glob
import textwrap

import pytest

from villanav.blocks.base import BlockError, LimitExceeded
from villanav.cli import main
from villanav.core.log import EventLog
from villanav.core.routine import RoutineError, load_routine
from villanav.core.sim import simulate

PROFILE = "profiles/vehicles/sitl_quad.yaml"
HEAD = """
from villanav.core.routine import Limites, Rotina
ROTINA = Rotina(nome="t", limites=Limites(altura_max_m=8, distancia_max_m=15,
                velocidade_max_ms=2, duracao_max_s=60))
def executar(drone):
"""


def routine(tmp_path, body, head=HEAD):
    path = tmp_path / "r.py"
    path.write_text(head + textwrap.indent(body, "    ") + "\n")
    return str(path)


@pytest.mark.parametrize("body,error", [
    ("drone.decolar(altura_m=20)", LimitExceeded),
    ("drone.decolar(altura_m=5)\ndrone.mover(frente_m=40)", LimitExceeded),
    ("drone.decolar(altura_m=5)\ndrone.mover(cima_m=10)", LimitExceeded),
    ("drone.decolar(altura_m=5)\ndrone.mover(frente_m=1, velocidade_ms=9)", LimitExceeded),
    ("drone.decolar(altura_m=5)\ndrone.pousar()\ndrone.decolar(altura_m=5)", BlockError),
    ("drone.decolar(altura_m=float('nan'))", BlockError),
    ("drone.decolar(altura_m='5')", BlockError),
    ("drone.decolar(metros=5)", BlockError),
    ("drone.armar()", AttributeError),
])
def test_limites_e_erros_no_simulador(tmp_path, body, error):
    with pytest.raises(error):
        simulate(load_routine(routine(tmp_path, body)), EventLog())


@pytest.mark.parametrize("old,new", [
    ("altura_max_m=8", "altura_max_m=-1"), ('nome="t"', 'nome="t", em_falha="continuar"'),
    ('nome="t"', 'nome="t", ao_perder_ssh="continuar"'), ("def executar", "def outra"),
    ("ROTINA =", "X ="), ("from villanav", "import nao_existe\nfrom villanav"),
])
def test_rotina_invalida(tmp_path, old, new):
    with pytest.raises(RoutineError):
        load_routine(routine(tmp_path, "pass", HEAD.replace(old, new)))


@pytest.mark.parametrize("path", sorted(glob.glob("rotinas/*.py")))
def test_dry_run_das_rotinas_de_exemplo(path, capsys):
    profile = PROFILE
    if "camera" in load_routine(path).header.exige:
        pytest.importorskip("cv2")
        import subprocess
        import sys
        subprocess.run([sys.executable, "tools/gerar_imagens.py"], check=True)
        profile = "profiles/vehicles/sitl_quad_camera.yaml"
    code = main(["run", path, "--perfil", profile, "--dry-run"])
    assert code == 0, capsys.readouterr().out


def test_dry_run_acima_do_perfil(tmp_path, capsys):
    path = routine(tmp_path, "pass", HEAD.replace("altura_max_m=8", "altura_max_m=80"))
    assert main(["run", path, "--perfil", PROFILE, "--dry-run"]) == 1
    assert "FALHA" in capsys.readouterr().out
