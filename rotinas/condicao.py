# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo de condicao com o 'if' do Python: decide o caminho conforme uma leitura."""

from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(
    nome="condicao",
    limites=Limites(altura_max_m=6, distancia_max_m=15, velocidade_max_ms=2.0,
                    duracao_max_s=150),
    em_falha="rtl",
)

TENSAO_MINIMA_V = 11.8      # PROVISORIO, para a bateria de 3 celulas do SITL


def executar(drone):
    drone.decolar(altura_m=4)
    if drone.bateria_v > TENSAO_MINIMA_V:
        drone.registrar("bateria boa: avanco 6 m")
        drone.mover(frente_m=6)
        drone.ir_para(norte_m=0, leste_m=0, altura_m=4)
    else:
        drone.registrar("bateria baixa: so giro")
        drone.girar(graus=90)
    drone.pousar()
