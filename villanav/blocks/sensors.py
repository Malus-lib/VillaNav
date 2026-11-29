# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Blocos de carga util: capturar_foto e levantamento (fotogrametria)."""

from dataclasses import dataclass

from villanav import geo
from villanav.blocks.base import Block, BlockError, NoParams, register
from villanav.blocks.movement import _goto_and_wait
from villanav.blocks.vision import _camera, _simulated
from villanav.geo.survey import plan_survey


@register
class CapturePhoto(Block):
    """Fotografa e grava a posicao e a atitude do instante. Devolve o caminho."""
    name = "capturar_foto"
    Params = NoParams
    requires = frozenset({"camera"})
    timeout_s = 20.0

    def run(self, p, ctx):
        if _simulated(ctx) is not None:
            ctx.log.event("foto (simulada)")
            return "simulada.jpg"
        try:
            path, _pose = _camera(ctx).take()
        except Exception as exc:
            raise BlockError(f"falha ao fotografar: {exc}") from exc
        ctx.log.event(f"foto gravada: {path}")
        return path


@dataclass
class SurveyParams:
    largura_m: float                    # para a direita
    comprimento_m: float                # para a frente
    altura_m: float
    # o guia do ODM fala em cerca de 70% ou mais; ajuste ao seu terreno
    sobreposicao_frontal: float = 0.75
    sobreposicao_lateral: float = 0.70
    velocidade_ms: float = None


@register
class Survey(Block):
    """Cobre um retangulo a frente e a direita da posicao atual, parando para fotografar."""
    name = "levantamento"
    Params = SurveyParams
    requires = frozenset({"camera", "position"})

    def timeout(self, p):
        return 900.0

    def run(self, p, ctx):
        simulated = _simulated(ctx) is not None
        if simulated:
            hfov, aspect = 62.0, 0.75
        else:
            camera = _camera(ctx)
            if camera.hfov_deg is None:
                raise BlockError("defina 'camera.hfov_graus' no perfil para o levantamento")
            image = camera.read("foto").image
            hfov, aspect = camera.hfov_deg, image.shape[0] / image.shape[1]
        points = plan_survey(p.largura_m, p.comprimento_m, p.altura_m, hfov, aspect,
                             p.sobreposicao_frontal, p.sobreposicao_lateral)
        t = ctx.vehicle.telemetry()
        if t.lat is None or t.heading is None:
            raise BlockError("sem posicao ou proa")
        targets = []
        for forward, right in points:
            north, east = geo.body_to_north_east(forward, right, t.heading)
            targets.append(geo.offset_latlon(t.lat, t.lon, north, east))
        for lat, lon in targets:             # confere tudo antes de sair do lugar
            ctx.vehicle.check_target(lat, lon, p.altura_m)
        ctx.log.event(f"levantamento: {len(targets)} fotos")
        speed = p.velocidade_ms or ctx.vehicle.limits.velocidade_max_ms
        for number, (lat, lon) in enumerate(targets, 1):
            _goto_and_wait(ctx, lat, lon, p.altura_m, speed)
            ctx.sleep(0.5)                   # assentar antes de fotografar
            if not simulated:
                try:
                    _camera(ctx).take()
                except Exception as exc:
                    raise BlockError(f"falha na foto {number}: {exc}") from exc
            ctx.log.event(f"levantamento: foto {number} de {len(targets)}")
        return len(targets)
