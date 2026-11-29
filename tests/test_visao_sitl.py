# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Visao em voo no SITL, com IMAGENS DE ARQUIVO no lugar da camera.

A imagem nao muda com o movimento do drone: o laco fechado de 'centralizar' NAO e testado.
"""

import json
import os
import time

import pytest

cv2 = pytest.importorskip("cv2")
piexif = pytest.importorskip("piexif")

from tests.missions import Flight                      # noqa: E402
from tools.gerar_imagens import scene                  # noqa: E402
from villanav import geo                               # noqa: E402

pytestmark = pytest.mark.sitl
HOME = (-22.0, -47.9)
LAND = 9


def with_camera(flight, image, rotation=0):
    folder = flight.tmp / "camera"
    folder.mkdir()
    cv2.imwrite(str(folder / "q.png"), image)
    with open(flight.profile, "a") as fh:
        fh.write(f'camera: {{fonte: "{folder}", hfov_graus: 62, rotacao_graus: {rotation}}}\n')
    return folder / "q.png"


def replace(path, image):
    cv2.imwrite(str(path) + ".tmp.png", image)
    os.replace(str(path) + ".tmp.png", path)


def start(flight, body, **header):
    return flight.start(body, extra=', exige={"camera"}', **header)


def test_acha_centraliza_e_fotografa_com_posicao(tmp_path):
    with Flight(tmp_path) as f:
        with_camera(f, scene())
        start(f, "drone.decolar(altura_m=4)\n"
                 "alvo = drone.procurar_aruco(id=7)\n"
                 "if alvo and drone.centralizar(alvo):\n"
                 "    drone.capturar_foto()\n"
                 "drone.pousar()")
        f.wait(lambda: f.state().get("final"), 150, "fim")
        assert f.finish()["phase"] == "concluido", f.messages()
        photos = os.path.join(f.run_dir, "fotos")
        lines = open(os.path.join(photos, "geo.txt")).read().splitlines()
        assert lines[0] == "EPSG:4326" and len(lines) == 2
        name, lon, lat, alt, *angles = lines[1].split()
        assert geo.distance_m(*HOME, float(lat), float(lon)) < 3 and len(angles) == 3
        assert 801 < float(alt) < 806                    # home a 800 m + ~4 m
        gps = piexif.load(os.path.join(photos, "images", name))["GPS"]
        assert gps[piexif.GPSIFD.GPSLatitudeRef] == b"S"


def test_condicao_sem_alvo_segue_o_outro_ramo(tmp_path):
    with Flight(tmp_path) as f:
        with_camera(f, scene(marker=None))
        start(f, "drone.decolar(altura_m=4)\n"
                 "if drone.procurar_aruco(tempo_limite_s=3):\n"
                 "    drone.registrar('ramo: achou')\n"
                 "else:\n"
                 "    drone.registrar('ramo: nao achou')\n"
                 "    drone.mover(frente_m=3)\n"
                 "drone.pousar()")
        f.wait(lambda: f.state().get("final"), 150, "fim")
        assert f.finish()["phase"] == "concluido" and "ramo: nao achou" in f.messages()


# alvo acima e a direita na imagem; com a camera a 90 graus isso e atras e a direita
@pytest.mark.parametrize("rotation,north_sign", [(0, 1), (90, -1)])
def test_centralizar_anda_para_o_lado_do_alvo(tmp_path, rotation, north_sign):
    with Flight(tmp_path) as f:
        with_camera(f, scene((480, 120), color=(0, 0, 220)), rotation)
        start(f, "drone.decolar(altura_m=4)\n"
                 "alvo = drone.procurar_cor('vermelho')\n"
                 "ok = drone.centralizar(alvo, velocidade_max_ms=0.5, tempo_limite_s=8)\n"
                 "drone.registrar(f'centralizado={ok}')\n"
                 "n, l = drone.posicao\n"
                 "drone.registrar(f'norte={n:.2f} leste={l:.2f}')\n"
                 "drone.pousar()")
        f.wait(lambda: f.state().get("final"), 150, "fim")
        assert f.finish()["phase"] == "concluido", f.messages()
        assert "centralizado=False" in f.messages()
        text = f.messages().split("norte=")[1].split(" |")[0]
        north, east = float(text.split()[0]), float(text.split("leste=")[1])
        assert north * north_sign > 1.0 and east > 1.0, (north, east)      # heading inicial = norte


def test_alvo_perdido_para_o_drone(tmp_path):
    with Flight(tmp_path) as f:
        path = with_camera(f, scene((480, 120)))
        start(f, "drone.decolar(altura_m=4)\n"
                 "alvo = drone.procurar_aruco(id=7)\n"
                 "drone.centralizar(alvo, velocidade_max_ms=0.5, tempo_limite_s=60)\n"
                 "drone.esperar(segundos=60)")
        f.wait_block("centralizar")
        time.sleep(3)
        replace(path, scene(marker=None))
        f.wait(lambda: "alvo perdido" in f.messages(), 20, "alvo perdido")
        f.wait_block("esperar")
        time.sleep(4)
        speed = f.pilot.state["GLOBAL_POSITION_INT"]
        assert abs(speed.vx) < 15 and abs(speed.vy) < 15       # cm/s: parado
        f.ctrl_c()
        assert f.finish()["phase"] == "abortado"


def test_camera_desconectada_segue_em_falha(tmp_path):
    with Flight(tmp_path) as f:
        path = with_camera(f, scene((480, 120)))
        start(f, "drone.decolar(altura_m=4)\n"
                 "alvo = drone.procurar_aruco(id=7)\n"
                 "drone.centralizar(alvo, tempo_limite_s=60)", em_falha="pousar")
        f.wait_block("centralizar")
        time.sleep(2)
        path.unlink()
        f.wait_pilot(lambda p: p.mode_number == LAND, 20, "LAND")
        assert f.finish()["phase"] == "abortado" and "camera" in f.state()["reason"].lower() \
            + f.messages().lower()


def test_preflight_sem_camera_bloqueia(tmp_path):
    with Flight(tmp_path) as f:
        start(f, "drone.decolar(altura_m=4)")
        assert f.finish(60)["phase"] == "bloqueado" and not f.pilot.armed
        assert "camera" in f.messages()
