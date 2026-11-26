# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Interface de detector. As rotinas nao sabem qual modelo ou biblioteca esta rodando.

Um adaptador implementa load(caminho, classes) e infer(imagem) -> [Detection].
"""

from dataclasses import dataclass


@dataclass
class Detection:
    cls: str                 # nome da classe (ou id do marcador)
    confidence: float        # 0 a 1
    box: tuple               # (x1, y1, x2, y2) em pixels
    size: tuple              # (largura, altura) da imagem analisada

    @property
    def center(self):
        return (self.box[0] + self.box[2]) / 2.0, (self.box[1] + self.box[3]) / 2.0

    @property
    def offset(self):
        """(dx, dy) do centro em relacao ao meio da imagem, de -1 a 1 (dy para baixo)."""
        x, y = self.center
        return (2.0 * x / self.size[0] - 1.0, 2.0 * y / self.size[1] - 1.0)


class Detector:
    """Base dos adaptadores. Veja docs/modelos_proprios.md."""

    def load(self, path, classes=None):
        raise NotImplementedError

    def infer(self, image):
        """image: matriz BGR do OpenCV. Devolve lista de Detection."""
        raise NotImplementedError
