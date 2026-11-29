# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""'run --simular' mostra mensagens, fotos e o resultado da visao."""

import pytest

from villanav.blocks.base import BlockError
from villanav.core.log import EventLog
from villanav.core.routine import load_routine
from villanav.core.sim import simulate
from villanav.vision.simulated import simulated_services

BUS = "rotinas/com_modelo/onibus.py"       # simulado: nao precisa do modelo nem de OpenCV


def run(path, result):
    loaded = load_routine(path)
    return simulate(loaded, EventLog(), simulated_services(loaded.header, result))


def test_ramos_aparecem_diferentes():
    found, nothing = run(BUS, "achou"), run(BUS, "nada")
    assert "msg: alvo 'bus' encontrado (simulado)" in found
    assert "msg: foto (simulada)" in found
    assert "msg: onibus visto com confianca 1.00" in found
    assert "msg: 'bus' nao encontrado (simulado)" in nothing
    assert "msg: nenhum onibus" in nothing and "msg: foto (simulada)" not in nothing
    assert found.index("decolar 4 m") < found.index("msg: foto (simulada)") < found.index("LAND")


def test_ganho_invalido_e_recusado(tmp_path):
    path = tmp_path / "r.py"
    path.write_text(
        "from villanav.core.routine import Limites, Rotina\n"
        "ROTINA = Rotina(nome='g', limites=Limites(8, 10, 1, 60), exige={'camera'})\n"
        "def executar(drone):\n"
        "    drone.decolar(altura_m=3)\n"
        "    drone.centralizar(drone.procurar_cor('vermelho'), ganho=-1)\n")
    with pytest.raises(BlockError, match="ganho"):
        run(str(path), "achou")
