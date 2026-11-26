# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Modelos de terceiros. Exige: python tools/baixar_modelos.py (senao os testes sao pulados).

A imagem de teste (bus.jpg) vem do pacote ultralytics e nao vai para o repositorio.
"""

import os
import shutil
import subprocess
import sys

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
pytest.importorskip("onnxruntime")

from tests.missions import ROOT, Flight                        # noqa: E402
from villanav.core.plugins import load_plugins                 # noqa: E402
from villanav.vision.registry import create_detector           # noqa: E402

YOLOX = os.path.join(ROOT, "modelos", "yolox_nano.onnx")
ULTRA = os.path.join(ROOT, "modelos", "yolo11n.pt")
EXAMPLES = os.path.join(ROOT, "plugins", "exemplos")
needs_models = pytest.mark.skipif(not (os.path.exists(YOLOX) and os.path.exists(ULTRA)),
                                  reason="rode tools/baixar_modelos.py")


def bus_image():
    ultralytics = pytest.importorskip("ultralytics")
    return os.path.join(os.path.dirname(ultralytics.__file__), "assets", "bus.jpg")


@needs_models
@pytest.mark.parametrize("model", [YOLOX, ULTRA])
def test_adaptadores_acham_onibus_e_pessoas(model):
    load_plugins(EXAMPLES)
    found = create_detector(model, ["bus", "person"]).infer(cv2.imread(bus_image()))
    classes = [d.cls for d in found]
    assert classes.count("bus") == 1 and classes.count("person") >= 3
    bus = next(d for d in found if d.cls == "bus")
    assert bus.confidence > 0.8 and bus.box[0] < 50 and bus.box[2] > 750
    assert create_detector(model).infer(np.zeros((480, 640, 3), np.uint8)) == []


@needs_models
@pytest.mark.parametrize("model", [YOLOX, ULTRA])
def test_classe_inexistente_e_recusada(model):
    load_plugins(EXAMPLES)
    with pytest.raises(ValueError, match="classes"):
        create_detector(model, ["defeito"])


def test_modelo_sem_adaptador(tmp_path):
    path = tmp_path / "x.tflite"
    path.write_bytes(b"x")
    with pytest.raises(ValueError, match="adaptador"):
        create_detector(str(path))


def fly(tmp_path, model, plugins, interrupt=False):
    with Flight(tmp_path) as f:
        folder = tmp_path / "camera"
        folder.mkdir()
        shutil.copy(bus_image(), folder / "q.jpg")
        shutil.copy(model, tmp_path / os.path.basename(model))     # modelo "de fora"
        with open(f.profile, "a") as fh:
            fh.write(f'camera: {{fonte: "{folder}"}}\n')
        name = os.path.basename(model)
        tail = "drone.esperar(segundos=60)" if interrupt else "drone.pousar()"
        f.start("drone.decolar(altura_m=4)\n"
                f"alvo = drone.procurar(modelo='{name}', classe='bus')\n"
                "if alvo:\n"
                "    drone.registrar('ramo: onibus')\n"
                "    drone.capturar_foto()\n"
                "else:\n"
                "    drone.registrar('ramo: nada')\n" + tail,
                plugins=plugins, extra=f', exige={{"camera", "detector"}}, '
                                       f'modelos={{"{name}": ["bus"]}}')
        if interrupt:
            f.wait_block("esperar", 150)
            f.ctrl_c()
        f.wait(lambda: f.state().get("final"), 150, "fim")
        phase = f.finish()["phase"]
        assert phase == ("abortado" if interrupt else "concluido"), f.messages()
        assert "ramo: onibus" in f.messages()
        assert os.listdir(os.path.join(f.run_dir, "fotos", "images"))


@needs_models
@pytest.mark.sitl
def test_modelo_e_adaptador_de_fora_numa_rotina(tmp_path):
    """Aceite da fase 6: o adaptador e um plugin e o modelo um arquivo solto."""
    plugins = tmp_path / "meus_plugins"
    plugins.mkdir()
    shutil.copy(os.path.join(EXAMPLES, "adaptador_yolox.py"), plugins)
    fly(tmp_path, YOLOX, str(plugins))


@needs_models
@pytest.mark.sitl
def test_ultralytics_em_voo_e_ctrl_c(tmp_path):
    fly(tmp_path, ULTRA, None, interrupt=True)


@needs_models
def test_dry_run_do_exemplo(tmp_path):
    profile = tmp_path / "p.yaml"
    shutil.copy(os.path.join(ROOT, "profiles/vehicles/sitl_quad.yaml"), profile)
    folder = tmp_path / "camera"
    folder.mkdir()
    cv2.imwrite(str(folder / "q.png"), np.zeros((480, 640, 3), np.uint8))
    with open(profile, "a") as fh:
        fh.write(f'camera: {{fonte: "{folder}"}}\n')
    result = subprocess.run(
        [sys.executable, "-m", "villanav.cli", "run", "rotinas/com_modelo/onibus.py",
         "--perfil", str(profile), "--plugins", "plugins/exemplos", "--dry-run"],
        cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
