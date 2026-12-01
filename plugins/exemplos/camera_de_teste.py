# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo de camera propria: gera uma imagem com um quadrado colorido, sem hardware.

No perfil:   camera: {fonte: "teste:vermelho"}       (vermelho, verde ou azul)
Na rotina:   exige={"camera"}  e  drone.procurar_cor("vermelho")
Rode com:    --plugins plugins/exemplos

Para a SUA camera, troque o corpo das tres funcoes. Por exemplo, com um pipeline de
GStreamer (exige um OpenCV compilado com GStreamer; o do pip nao vem assim; nunca testado):

    def __init__(self, argumento):
        self.captura = cv2.VideoCapture(argumento, cv2.CAP_GSTREAMER)
    def read(self):
        ok, imagem = self.captura.read()
        return imagem if ok else None
    def close(self):
        self.captura.release()
"""

from villanav.camera.sources import register_camera

CORES = {"vermelho": (0, 0, 220), "verde": (0, 200, 0), "azul": (220, 0, 0)}   # BGR


@register_camera("teste")
class CameraDeTeste:
    def __init__(self, argumento):
        import numpy as np          # aqui dentro: o plugin carrega mesmo sem os extras

        cor = argumento or "vermelho"
        if cor not in CORES:
            raise ValueError(f"cor desconhecida: {cor}")
        self.imagem = np.full((480, 640, 3), 128, np.uint8)
        self.imagem[90:150, 450:510] = CORES[cor]        # acima e a direita do centro

    def read(self):
        return self.imagem.copy()

    def close(self):
        pass
