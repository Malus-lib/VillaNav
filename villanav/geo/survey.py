# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Faixas e pontos de foto de um levantamento (RF14), a partir do campo de visao da camera.

Supoe camera apontada para baixo, terreno plano e a largura da imagem atravessada ao voo.
As sobreposicoes padrao sao PROVISORIAS (VERIFICAR na documentacao do OpenDroneMap).
"""

import math

MAX_PHOTOS = 500


def footprint(altura_m, hfov_graus, aspect):
    """(largura, comprimento) no solo, em metros. aspect = altura/largura da imagem."""
    if not 10 <= hfov_graus <= 170:
        raise ValueError("campo de visao horizontal deve estar entre 10 e 170 graus")
    width = 2.0 * altura_m * math.tan(math.radians(hfov_graus) / 2.0)
    return width, width * aspect


def _positions(length, spacing):
    count = max(1, math.ceil(length / spacing)) + 1
    return [length * i / (count - 1) for i in range(count)]


def plan_survey(largura_m, comprimento_m, altura_m, hfov_graus, aspect,
                sobreposicao_frontal=0.75, sobreposicao_lateral=0.70):
    """Pontos (frente_m, direita_m) a partir do canto inicial, em zigue-zague."""
    if min(largura_m, comprimento_m, altura_m) <= 0:
        raise ValueError("area e altura devem ser positivas")
    for value in (sobreposicao_frontal, sobreposicao_lateral):
        if not 0 <= value <= 0.95:
            raise ValueError("sobreposicao deve estar entre 0 e 0.95")
    ground_w, ground_l = footprint(altura_m, hfov_graus, aspect)
    lanes = _positions(largura_m, ground_w * (1 - sobreposicao_lateral))
    along = _positions(comprimento_m, ground_l * (1 - sobreposicao_frontal))
    if len(lanes) * len(along) > MAX_PHOTOS:
        raise ValueError(f"o levantamento teria {len(lanes) * len(along)} fotos "
                         f"(maximo {MAX_PHOTOS}): aumente a altura ou reduza a area")
    points = []
    for number, right in enumerate(lanes):
        for forward in (along if number % 2 == 0 else reversed(along)):
            points.append((forward, right))
    return points
