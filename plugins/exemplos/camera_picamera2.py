# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""SUGESTAO para a camera CSI do Raspberry Pi, com a biblioteca 'picamera2'.

Perfil:   camera: {fonte: "picamera2"}        ou "picamera2:1" para a segunda camera
Rode com: --plugins plugins/exemplos (ou copie este arquivo para a sua pasta de plugins)

O picamera2 vem do sistema ('sudo apt install python3-picamera2'); para o ambiente virtual
enxerga-lo, crie-o com '--system-site-packages' (VERIFICAR na sua versao do sistema).

NUNCA TESTADO numa camera (so com uma biblioteca falsa).
"""

from villanav.camera.sources import register_camera


@register_camera("picamera2")
class Picamera:
    def __init__(self, argument):
        try:
            from picamera2 import Picamera2
        except ImportError as exc:
            raise RuntimeError("picamera2 nao encontrado (Raspberry Pi OS); veja "
                               "docs/teste_raspberry.md") from exc
        self.camera = Picamera2(int(argument)) if argument else Picamera2()
        # no picamera2, "RGB888" entrega os bytes na ordem BGR, que e a do OpenCV
        self.camera.configure(self.camera.create_video_configuration(main={"format": "RGB888"}))
        self.camera.start()

    def read(self):
        return self.camera.capture_array()

    def close(self):
        self.camera.stop()
        self.camera.close()
