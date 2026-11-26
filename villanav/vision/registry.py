# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Qual adaptador carrega qual modelo. Plugins registram os seus com @register_detector.

ATENCAO: carregar um modelo de terceiro pode executar codigo (arquivos .pt do PyTorch sao
pickle). So use modelos em que voce confia, e confira a licenca dos pesos.
"""

import os

from villanav.vision.detector import Detector

_ADAPTERS = {}      # chave (nome de arquivo ou extensao) -> classe


def register_detector(*keys):
    """@register_detector(".onnx") ou @register_detector("meu_modelo.onnx")."""
    def decorator(cls):
        if not issubclass(cls, Detector):
            raise TypeError("o adaptador deve herdar de Detector")
        for key in keys:
            _ADAPTERS[key.lower()] = cls
        return cls
    return decorator


def create_detector(path, classes=None):
    name = os.path.basename(path).lower()
    cls = _ADAPTERS.get(name) or _ADAPTERS.get(os.path.splitext(name)[1])
    if cls is None and name.endswith(".pt"):
        from villanav.vision.adapters.ultralytics_adapter import UltralyticsDetector
        cls = UltralyticsDetector
    if cls is None:
        raise ValueError(f"nao ha adaptador para '{name}'. Escreva um (ver "
                         "docs/modelos_proprios.md) e carregue-o com --plugins")
    if not os.path.isfile(path):
        raise ValueError(f"modelo nao encontrado: {path}")
    detector = cls()
    detector.load(path, classes)
    return detector
