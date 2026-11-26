# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Adaptador para modelos Ultralytics (.pt). Dependencia opcional: pip install villanav[yolo].

Ultralytics (codigo e modelos) segue a AGPL-3.0, ou licenca comercial deles.
"""

import os

from villanav.vision.detector import Detection, Detector


class UltralyticsDetector(Detector):
    def load(self, path, classes=None):
        os.environ.setdefault("YOLO_OFFLINE", "true")      # nada de rede em voo
        os.environ.setdefault("YOLO_AUTOINSTALL", "false")  # nunca instalar sozinho
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise ValueError("Ultralytics nao instalado: pip install villanav[yolo]") from exc
        self.model = YOLO(path)
        self.names = dict(self.model.names)
        missing = set(classes or ()) - set(self.names.values())
        if missing:
            raise ValueError(f"o modelo nao tem as classes: {', '.join(sorted(missing))}")

    def infer(self, image):
        result = self.model.predict(image, verbose=False, device="cpu", conf=0.25)[0]
        size = (image.shape[1], image.shape[0])
        return [Detection(self.names[int(c)], float(p), tuple(float(v) for v in box), size)
                for box, p, c in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(),
                                     result.boxes.cls.tolist())]
