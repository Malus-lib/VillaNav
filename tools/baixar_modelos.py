#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Baixa os modelos publicos usados nos exemplos para modelos/ e confere o SHA-256.

Licencas: yolox_nano.onnx — projeto YOLOX, Apache-2.0 (VERIFICAR se vale para os pesos);
yolo11n.pt — Ultralytics, AGPL-3.0. Os arquivos nao vao para o repositorio.
"""

import hashlib
import os
import urllib.request

MODELS = {
    "yolox_nano.onnx": (
        "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/"
        "yolox_nano.onnx",
        "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"),
    "yolo11n.pt": (
        "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt",
        "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1"),
}

if __name__ == "__main__":
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modelos")
    os.makedirs(folder, exist_ok=True)
    for name, (url, digest) in MODELS.items():
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            urllib.request.urlretrieve(url, path)
        with open(path, "rb") as fh:
            found = hashlib.sha256(fh.read()).hexdigest()
        if found != digest:
            os.remove(path)
            raise SystemExit(f"{name}: conteudo diferente do esperado; apagado")
        print("ok", os.path.normpath(path))
