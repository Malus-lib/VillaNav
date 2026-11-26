# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo de bloco do usuario: gira uma volta completa em passos, parando em cada um.

Use com:  villanav run rotina.py --perfil perfil.yaml --plugins plugins/exemplos
e na rotina:  drone.panorama(passos=4, pausa_s=1)
"""

from dataclasses import dataclass

from villanav.blocks.base import Block, BlockError, register


@dataclass
class PanoramaParams:
    passos: int = 4          # numero de paradas na volta
    pausa_s: float = 1.0     # tempo parado em cada uma


@register
class Panorama(Block):
    name = "panorama"                      # vira drone.panorama(...)
    Params = PanoramaParams

    def timeout(self, p):
        return 15.0 * p.passos + p.pausa_s * p.passos + 10.0

    def run(self, p, ctx):
        if not 3 <= p.passos <= 36:
            raise BlockError("panorama(): passos entre 3 e 36")
        step = 360.0 / p.passos
        for number in range(1, p.passos + 1):
            heading = ctx.vehicle.telemetry().heading
            target = (heading + step) % 360
            ctx.vehicle.set_yaw(step, relative=True, clockwise=True)
            ctx.wait_for(lambda t: abs((t.heading - target + 180) % 360 - 180) < 5, 12, "girar")
            ctx.log.event(f"panorama: parada {number} de {p.passos}")
            ctx.sleep(p.pausa_s)           # ctx.sleep respeita o cancelamento
