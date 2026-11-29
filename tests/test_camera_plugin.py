# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Camera registrada por plugin, sem alterar o nucleo."""

import shutil
import textwrap

import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")

from villanav.camera.sources import CAMERAS, Camera, CameraError, register_camera  # noqa: E402
from villanav.core.capabilities import build_services          # noqa: E402
from villanav.core.log import EventLog                         # noqa: E402
from villanav.core.plugins import load_plugins                 # noqa: E402
from villanav.core.routine import load_routine                 # noqa: E402
from villanav.safety.preflight import Report                   # noqa: E402
from villanav.safety.profile import load_profile               # noqa: E402
from villanav.vision.classic import find_color                 # noqa: E402

EXAMPLES = "plugins/exemplos"


def test_exemplo_pelo_perfil_ate_a_deteccao(tmp_path):
    load_plugins(EXAMPLES)
    profile = tmp_path / "p.yaml"
    shutil.copy("profiles/vehicles/sitl_quad.yaml", profile)
    with open(profile, "a") as fh:
        fh.write('camera: {fonte: "teste:verde"}\n')
    path = tmp_path / "r.py"
    path.write_text(textwrap.dedent("""
        from villanav.core.routine import Limites, Rotina
        ROTINA = Rotina("c", Limites(8, 10, 1, 60), exige={"camera"})
        def executar(drone):
            pass
    """))
    services = build_services(load_profile(str(profile)), load_routine(str(path)).header,
                              EventLog(), str(tmp_path))
    report = Report()
    for check in services.checks:
        check(report)
    assert report.ok and "640x480" in report.render(), report.render()
    found = find_color(services.objects["camera"].read("video").image, "verde")
    services.close()
    assert found and found[0].offset[0] > 0 and found[0].offset[1] < 0


def test_mesma_fonte_e_exclusiva_e_erro_do_plugin_vira_erro_de_camera():
    load_plugins(EXAMPLES)
    camera = Camera("teste:azul", owner="captura")
    with pytest.raises(CameraError, match="captura"):
        Camera("teste:azul")
    camera.close()
    with pytest.raises(CameraError, match="cor desconhecida"):
        Camera("teste:roxo")
    Camera("teste:azul").close()                # a trava foi liberada


def test_camera_que_falha_ou_levanta_vira_erro():
    @register_camera("quebrada")
    class Quebrada:
        def __init__(self, argumento):
            self.argumento = argumento

        def read(self):
            if self.argumento == "erro":
                raise OSError("x")
            return None

        def close(self):
            pass

    try:
        for spec in ("quebrada", "quebrada:erro"):
            camera = Camera(spec)
            with pytest.raises(CameraError, match="sem imagem"):
                camera.read()
            camera.close()
    finally:
        CAMERAS.pop("quebrada")


@pytest.mark.parametrize("name", ["", "a:b", "3", "/dev/x"])
def test_nome_reservado_e_recusado(name):
    with pytest.raises(ValueError, match="invalido"):
        register_camera(name)(object)


def test_sem_o_plugin_a_mensagem_ajuda():
    with pytest.raises(CameraError, match="--plugins"):
        Camera("inexistente:x")


def test_picamera2_entra_por_plugin(monkeypatch):
    """Com uma biblioteca FALSA: o picamera2 real nunca foi executado."""
    import sys
    import types

    import numpy as np

    calls = []

    class Fake:
        def create_video_configuration(self, main):
            return main

        def configure(self, config):
            calls.append(config["format"])

        def start(self):
            calls.append("start")

        def capture_array(self):
            return np.zeros((480, 640, 3), np.uint8)

        def stop(self):
            calls.append("stop")

        def close(self):
            calls.append("close")

    module = types.ModuleType("picamera2")
    module.Picamera2 = Fake
    monkeypatch.setitem(sys.modules, "picamera2", module)
    load_plugins(EXAMPLES)
    camera = Camera("picamera2")
    assert camera.read().image.shape == (480, 640, 3)
    camera.close()
    assert calls == ["RGB888", "start", "stop", "close"]
    monkeypatch.setitem(sys.modules, "picamera2", None)          # biblioteca ausente
    with pytest.raises(CameraError, match="picamera2"):
        Camera("picamera2")
