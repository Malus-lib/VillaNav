# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo de adaptador proprio: YOLOX exportado para ONNX.

Serve de modelo para escrever o seu: so e preciso load() e infer(). O que muda de um modelo
para outro e o preparo da imagem e a leitura da saida.

Modelo publico testado: yolox_nano.onnx (release 0.1.1rc0 de Megvii-BaseDetection/YOLOX,
codigo Apache-2.0; os autores nao declaram a licenca dos pesos). O nome do arquivo deve
comecar com 'yolox'. Precisa de: pip install villanav[visao,onnx]
"""

from villanav.vision.detector import Detection, Detector
from villanav.vision.registry import register_detector

COCO = (
    "person,bicycle,car,motorcycle,airplane,bus,train,truck,boat,traffic light,fire hydrant,"
    "stop sign,parking meter,bench,bird,cat,dog,horse,sheep,cow,elephant,bear,zebra,giraffe,"
    "backpack,umbrella,handbag,tie,suitcase,frisbee,skis,snowboard,sports ball,kite,"
    "baseball bat,baseball glove,skateboard,surfboard,tennis racket,bottle,wine glass,cup,"
    "fork,knife,spoon,bowl,banana,apple,sandwich,orange,broccoli,carrot,hot dog,pizza,donut,"
    "cake,chair,couch,potted plant,bed,dining table,toilet,tv,laptop,mouse,remote,keyboard,"
    "cell phone,microwave,oven,toaster,sink,refrigerator,book,clock,vase,scissors,teddy bear,"
    "hair drier,toothbrush").split(",")


@register_detector("yolox_nano.onnx", "yolox_tiny.onnx")
class YoloxOnnx(Detector):
    confidence = 0.35
    iou = 0.45

    def load(self, path, classes=None):
        import numpy as np
        import onnxruntime as ort

        self.np = np
        self.session = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        node = self.session.get_inputs()[0]
        self.input_name = node.name
        self.height, self.width = node.shape[2], node.shape[3]
        missing = set(classes or ()) - set(COCO)
        if missing:
            raise ValueError(f"o modelo nao tem as classes: {', '.join(sorted(missing))}")
        # grade de decodificacao (passos 8, 16 e 32)
        grids, strides = [], []
        for stride in (8, 16, 32):
            h, w = self.height // stride, self.width // stride
            xs, ys = np.meshgrid(np.arange(w), np.arange(h))
            grids.append(np.stack((xs, ys), 2).reshape(-1, 2))
            strides.append(np.full((h * w, 1), stride))
        self.grid = np.concatenate(grids)
        self.stride = np.concatenate(strides)

    def infer(self, image):
        import cv2
        np = self.np

        # preparo: redimensiona mantendo a proporcao e completa com cinza (114)
        ratio = min(self.height / image.shape[0], self.width / image.shape[1])
        small = cv2.resize(image, (int(image.shape[1] * ratio), int(image.shape[0] * ratio)))
        canvas = np.full((self.height, self.width, 3), 114, np.uint8)
        canvas[:small.shape[0], :small.shape[1]] = small
        tensor = canvas.transpose(2, 0, 1)[None].astype(np.float32)

        # saida: [cx, cy, w, h, objeto, 80 classes] por celula da grade
        out = self.session.run(None, {self.input_name: tensor})[0][0]
        centers = (out[:, :2] + self.grid) * self.stride
        sizes = np.exp(out[:, 2:4]) * self.stride
        scores = out[:, 4:5] * out[:, 5:]
        best = scores.argmax(1)
        score = scores[np.arange(len(best)), best]
        keep = score >= self.confidence
        boxes = np.concatenate((centers - sizes / 2, sizes), 1)[keep] / ratio   # x, y, w, h
        score, best = score[keep], best[keep]
        if not len(score):
            return []
        chosen = cv2.dnn.NMSBoxesBatched(boxes.tolist(), score.tolist(), best.tolist(),
                                         self.confidence, self.iou)
        size = (image.shape[1], image.shape[0])
        return [Detection(COCO[best[i]], float(score[i]),
                          (float(boxes[i][0]), float(boxes[i][1]),
                           float(boxes[i][0] + boxes[i][2]), float(boxes[i][1] + boxes[i][3])),
                          size)
                for i in np.array(chosen).flatten()]
