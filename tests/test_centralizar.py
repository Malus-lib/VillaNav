# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""'centralizar': sentido com a camera girada, ganho e velocidade maxima (sem voo)."""

import math

import pytest

from villanav.blocks.vision import center_velocity

CIMA, DIREITA_DA_IMAGEM = (0.0, -1.0), (1.0, 0.0)      # (dx, dy) do alvo na imagem
FRENTE, DIREITA, TRAS, ESQUERDA = (1, 0), (0, 1), (-1, 0), (0, -1)


# Camera girada no sentido horario visto de cima: para onde aponta o topo da imagem.
@pytest.mark.parametrize("rotacao,alvo,sentido", [
    (0, CIMA, FRENTE), (0, DIREITA_DA_IMAGEM, DIREITA),
    (90, CIMA, DIREITA), (90, DIREITA_DA_IMAGEM, TRAS),
    (180, CIMA, TRAS), (180, DIREITA_DA_IMAGEM, ESQUERDA),
    (270, CIMA, ESQUERDA), (270, DIREITA_DA_IMAGEM, FRENTE),
    (-90, CIMA, ESQUERDA),
])
def test_sentido(rotacao, alvo, sentido):
    velocity = center_velocity(*alvo, rotacao, 0.4, 2.0)
    assert velocity == pytest.approx((0.4 * sentido[0], 0.4 * sentido[1]), abs=1e-9)


@pytest.mark.parametrize("gain", [0.1, 2.0, 50.0])
@pytest.mark.parametrize("rotacao", [0, 33, 90, 217])
def test_nunca_passa_da_velocidade_maxima(rotacao, gain):
    for dx in (-1.0, -0.3, 0.05, 1.0):
        for dy in (-1.0, 0.2, 1.0):
            assert math.hypot(*center_velocity(dx, dy, rotacao, 0.4, gain)) <= 0.4 + 1e-9


@pytest.mark.parametrize("gain,speed", [(2.0, 0.2), (1.0, 0.1), (4.0, 0.4), (10.0, 0.4)])
def test_ganho(gain, speed):
    # erro de um quarto de meia imagem, velocidade maxima 0,4 m/s
    assert center_velocity(0.25, 0.0, 0, 0.4, gain) == pytest.approx((0.0, speed))


def test_alvo_no_centro_nao_move():
    assert center_velocity(0.0, 0.0, 90, 0.4, 2.0) == (0.0, 0.0)
