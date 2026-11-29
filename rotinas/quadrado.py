# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo: decola, faz um quadrado de 5 m, gira e pousa."""

from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(
    nome="quadrado",
    limites=Limites(altura_max_m=8, distancia_max_m=15, velocidade_max_ms=2.0,
                    duracao_max_s=240),
    em_falha="pousar",      # pousar | rtl | pairar
)


def executar(drone):
    drone.decolar(altura_m=5)
    for lado in range(4):
        drone.registrar(f"lado {lado + 1} de 4")
        drone.mover(frente_m=5)
        drone.girar(direita_graus=90)
    drone.pousar()
