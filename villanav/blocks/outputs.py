# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Blocos 'rele' e 'servo': saidas do computador de bordo (drivers por plugin, ver
villanav/gpio)."""

from dataclasses import dataclass

from villanav import gpio
from villanav.blocks.base import Block, BlockError, register


def _drive(ctx, kind, name, check, act):
    """Valida e aciona; no --simular so valida contra o perfil."""
    try:
        if "simulacao" in ctx.services:
            config = ctx.services.get("saidas")
            if config is not None:
                item = gpio.find(config, kind, name)
                check(item)
                gpio.create_driver(kind, name, item)       # confere driver e opcoes
            return " (simulado)"
        act(ctx.services["gpio"])
        return ""
    except gpio.GpioError as exc:
        raise BlockError(str(exc)) from exc


@dataclass
class RelayParams:
    nome: str
    ligado: bool


@register
class Relay(Block):
    name = "rele"
    Params = RelayParams
    requires = frozenset({"gpio"})
    timeout_s = 10.0

    def run(self, p, ctx):
        if not isinstance(p.ligado, bool):
            raise BlockError("rele(): 'ligado' deve ser True ou False")
        suffix = _drive(ctx, "reles", p.nome, lambda item: None,
                        lambda out: out.set_relay(p.nome, p.ligado))
        ctx.log.event(f"rele '{p.nome}' {'ligado' if p.ligado else 'desligado'}{suffix}")


@dataclass
class ServoParams:
    nome: str
    angulo_graus: float


@register
class Servo(Block):
    name = "servo"
    Params = ServoParams
    requires = frozenset({"gpio"})
    timeout_s = 10.0

    def run(self, p, ctx):
        suffix = _drive(ctx, "servos", p.nome,
                        lambda item: gpio.check_angle(item, p.angulo_graus),
                        lambda out: out.set_servo(p.nome, p.angulo_graus))
        ctx.log.event(f"servo '{p.nome}' em {p.angulo_graus:g} graus{suffix}")
