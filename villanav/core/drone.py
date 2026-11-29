# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""A API que a rotina recebe: um metodo por bloco, mais leituras. Sem armar e sem MAVLink.

A API restrita evita erros; ela NAO isola codigo malicioso.
"""

import dataclasses
import math
import time

from villanav.blocks import movement, outputs, sensors, vision  # noqa: F401  (registram os blocos)
from villanav.blocks.base import REGISTRY, BlockError


def make_params(block, args, kwargs):
    try:
        params = block.Params(*args, **kwargs)
    except TypeError as exc:
        raise BlockError(f"{block.name}(): parametros invalidos: {exc}") from None
    for item in dataclasses.fields(params):
        value = getattr(params, item.name)
        if isinstance(value, float) and not math.isfinite(value):
            raise BlockError(f"{block.name}(): '{item.name}' nao e um numero finito")
        if item.type in (float, "float") and value is not None \
                and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise BlockError(f"{block.name}(): '{item.name}' deve ser numero")
    return params


class Drone:
    def __init__(self, context):
        self._ctx = context

    def __getattr__(self, name):
        cls = REGISTRY.get(name)
        if cls is None:
            raise AttributeError(f"drone nao tem o bloco '{name}'. Disponiveis: "
                                 f"{', '.join(sorted(REGISTRY))}")

        def call(*args, **kwargs):
            return self._run_block(cls(), args, kwargs)

        return call

    def _run_block(self, block, args, kwargs):
        ctx = self._ctx
        params = make_params(block, args, kwargs)
        ctx.check()
        missing = set(block.requires) - set(ctx.services) - {"position"}
        if missing:
            raise BlockError(f"{block.name}(): a rotina precisa declarar em 'exige' e ter "
                             f"disponivel: {', '.join(sorted(missing))}")
        outer = (ctx.block_name, ctx.block_deadline, ctx.outer_deadline)
        ctx.outer_deadline = ctx.block_deadline
        deadline = time.monotonic() + block.timeout(params)
        ctx.block_name = block.name
        ctx.block_deadline = deadline if outer[1] is None else min(deadline, outer[1])
        ctx.log.write("block_start", block=block.name, params=dataclasses.asdict(params))
        try:
            result = block.run(params, ctx)
        except BaseException as exc:
            ctx.log.write("block_end", block=block.name, result=type(exc).__name__,
                          detail=str(exc))
            raise
        finally:
            ctx.block_name, ctx.block_deadline, ctx.outer_deadline = outer
        ctx.log.write("block_end", block=block.name, result="ok")
        return result

    def registrar(self, mensagem):
        """Escreve uma mensagem no log e no acompanhamento."""
        self._ctx.log.event(str(mensagem))

    @property
    def altura_m(self):
        return self._ctx.vehicle.telemetry().alt_rel

    @property
    def posicao(self):
        """(norte_m, leste_m) a partir do ponto de decolagem."""
        return self._ctx.vehicle.offset_from_home()

    @property
    def distancia_m(self):
        return math.hypot(*self.posicao)

    @property
    def rumo_graus(self):
        return self._ctx.vehicle.telemetry().heading

    @property
    def bateria_v(self):
        return self._ctx.vehicle.telemetry().voltage
