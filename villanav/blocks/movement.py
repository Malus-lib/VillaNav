# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Blocos de movimento: decolar, mover, ir_para_gps, girar, esperar, pairar,
pousar, rtl. Servem tambem de exemplo para quem for criar blocos.

Os movimentos por posicao enviam UM alvo e esperam a 'chegada' do perfil; quem acelera, freia e
segura o ponto e o ArduPilot. Resumo de cada bloco: docs/como_criar_um_bloco.md.
"""

import math
from dataclasses import dataclass

from villanav import geo
from villanav.blocks.base import Block, BlockError, NoParams, register
from villanav.flight.pymavlink_adapter import LANDED_ON_GROUND

def _goto_and_wait(ctx, lat, lon, alt_m, speed_ms):
    """Envia um alvo e espera a 'chegada' do perfil (ctx.arrival). Interna: pode mudar."""
    vehicle = ctx.vehicle
    vehicle.set_speed(speed_ms)
    t = vehicle.telemetry()
    if t.lat is None:
        raise BlockError("sem posicao")
    length = math.hypot(geo.distance_m(t.lat, t.lon, lat, lon), alt_m - t.alt_rel)
    vehicle.goto(lat, lon, alt_m)
    tolerance = ctx.arrival

    def arrived(t):
        return (t.lat is not None
                and geo.distance_m(t.lat, t.lon, lat, lon) <= tolerance["raio_m"]
                and abs(t.alt_rel - alt_m) <= tolerance["altura_m"]
                and math.hypot(t.vn, t.ve) < tolerance["velocidade_ms"])

    timeout = tolerance["tempo_base_s"] + tolerance["fator_tempo"] * length / min(speed_ms, 2.0)
    ctx.allow(timeout + 5.0)        # o supervisor nao pode cortar antes de a espera vencer
    ctx.wait_for(arrived, timeout, "chegar ao alvo")


@dataclass
class TakeoffParams:
    altura_m: float


@register
class Takeoff(Block):
    """Arma (uma vez por execucao) e sobe ate a altura pedida, menos 0,4 m ou 8 %."""
    name = "decolar"
    Params = TakeoffParams

    def timeout(self, p):
        return 40.0 + 2.0 * p.altura_m

    def plan(self, p, ctx):
        return {"altura_m": p.altura_m}

    def run(self, p, ctx):
        ctx.vehicle.takeoff(p.altura_m)
        ctx.wait_for(lambda t: t.alt_rel is not None and t.alt_rel >= p.altura_m - max(
            0.4, 0.08 * p.altura_m) and abs(t.vd) < 0.25, self.timeout(p) - 5, "decolar")
        ctx.vehicle.set_speed(ctx.vehicle.limits.velocidade_max_ms)


def _one_direction(block, params, first, second):
    """Valor com sinal a partir de dois nomes opostos, ambos so positivos."""
    values = getattr(params, first), getattr(params, second)
    for name, other, value in ((first, second, values[0]), (second, first, values[1])):
        if value < 0:
            raise BlockError(f"{block}(): '{name}' nao pode ser negativo; use '{other}'")
    if values[0] and values[1]:
        raise BlockError(f"{block}(): use '{first}' ou '{second}', nao os dois")
    return values[0] - values[1]


@dataclass
class MoveParams:
    frente_m: float = 0.0
    tras_m: float = 0.0
    direita_m: float = 0.0
    esquerda_m: float = 0.0
    cima_m: float = 0.0
    baixo_m: float = 0.0
    velocidade_ms: float = None


def _displacement(p):
    return (_one_direction("mover", p, "frente_m", "tras_m"),
            _one_direction("mover", p, "direita_m", "esquerda_m"),
            _one_direction("mover", p, "cima_m", "baixo_m"))


@register
class Move(Block):
    """Anda em relacao a frente do drone, sem virar o nariz, a partir do alvo do movimento
    anterior (se o drone estiver perto dele) ou da posicao atual."""
    name = "mover"
    Params = MoveParams
    requires = frozenset({"position"})
    timeout_s = 180.0

    def plan(self, p, ctx):
        forward, right, up = _displacement(p)
        return {"deslocamento_m": math.hypot(forward, right), "subida_m": up}

    def run(self, p, ctx):
        forward, right, up = _displacement(p)
        start = ctx.vehicle.start_point()
        heading = ctx.vehicle.heading()
        if start is None or heading is None:
            raise BlockError("sem posicao ou proa")
        north, east = geo.body_to_north_east(forward, right, heading)
        lat, lon = geo.offset_latlon(start[0], start[1], north, east)
        _goto_and_wait(ctx, lat, lon, start[2] + up,
                       p.velocidade_ms or ctx.vehicle.limits.velocidade_max_ms)


@dataclass
class GotoGpsParams:
    lat: float
    lon: float
    altura_m: float
    velocidade_ms: float = None


@register
class GotoGps(Block):
    """Vai a uma coordenada, sem virar o nariz; altura acima do ponto de decolagem."""
    name = "ir_para_gps"
    Params = GotoGpsParams
    requires = frozenset({"position"})
    timeout_s = 180.0

    def run(self, p, ctx):
        _goto_and_wait(ctx, p.lat, p.lon, p.altura_m,
                       p.velocidade_ms or ctx.vehicle.limits.velocidade_max_ms)


@dataclass
class YawParams:
    direita_graus: float = 0.0
    esquerda_graus: float = 0.0


@register
class Yaw(Block):
    """Gira o nariz ate 180 graus a partir da proa pedida antes (ou da atual)."""
    name = "girar"
    Params = YawParams
    timeout_s = 30.0

    def run(self, p, ctx):
        degrees = _one_direction("girar", p, "direita_graus", "esquerda_graus")
        if not 0 < abs(degrees) <= 180.0:
            raise BlockError("girar(): informe direita_graus ou esquerda_graus, de 0 a 180")
        t = ctx.vehicle.telemetry()
        base = ctx.vehicle.heading()
        if t.heading is None or base is None:
            raise BlockError("sem proa")
        target = (base + degrees) % 360
        # o comando e relativo a proa lida: inclui o que faltou do giro anterior
        turn = degrees + geo.wrap_deg(base - t.heading)
        ctx.vehicle.set_yaw(abs(turn), relative=True, clockwise=turn > 0)
        ctx.wait_for(lambda t: t.heading is not None
                     and abs((t.heading - target + 180) % 360 - 180) < 5.0, 25.0, "girar")


@dataclass
class WaitParams:
    segundos: float


@register
class Wait(Block):
    """Espera sem enviar nada; o ultimo alvo continua valendo no ArduPilot."""
    name = "esperar"
    Params = WaitParams

    def timeout(self, p):
        return p.segundos + 5.0

    def run(self, p, ctx):
        if p.segundos < 0:
            raise BlockError("tempo negativo")
        ctx.sleep(p.segundos)


@register
class Hold(Block):
    """Para no lugar (velocidade zero); o proximo 'mover' parte de onde o drone esta."""
    name = "pairar"
    Params = NoParams

    def run(self, p, ctx):
        ctx.vehicle.hold()
        ctx.sleep(1.0)


def _wait_landed(ctx, timeout, what):
    ctx.wait_for(lambda t: t.armed is False and t.landed_state in (None, LANDED_ON_GROUND),
                 timeout, what)


@register
class Land(Block):
    """LAND e espera desarmar no chao."""
    name = "pousar"
    timeout_s = 150.0

    def run(self, p, ctx):
        ctx.vehicle.land()
        _wait_landed(ctx, 140.0, "pousar")


@register
class Rtl(Block):
    """RTL e espera desarmar no chao, ate 'rtl.tempo_limite_s' do perfil."""
    name = "rtl"
    timeout_s = 240.0

    def run(self, p, ctx):
        ctx.vehicle.rtl()
        ctx.allow(ctx.rtl_timeout_s + 5.0)       # o supervisor nao corta antes da espera
        _wait_landed(ctx, ctx.rtl_timeout_s, "voltar e pousar")
