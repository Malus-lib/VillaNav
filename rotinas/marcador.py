# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo de visao classica com condicao: se achar o marcador ArUco 7, centraliza e
fotografa; senao, avanca um pouco e volta."""

from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(
    nome="marcador",
    limites=Limites(altura_max_m=8, distancia_max_m=15, velocidade_max_ms=1.5,
                    duracao_max_s=180),
    exige={"camera"},
    em_falha="pousar",
)


def executar(drone):
    drone.decolar(altura_m=4)
    alvo = drone.procurar_aruco(id=7, tempo_limite_s=8)
    if alvo:
        if drone.centralizar(alvo, velocidade_max_ms=0.4, tempo_limite_s=30):
            drone.capturar_foto()
    else:
        drone.mover(frente_m=4)
        drone.ir_para(norte_m=0, leste_m=0, altura_m=4)
    drone.pousar()
