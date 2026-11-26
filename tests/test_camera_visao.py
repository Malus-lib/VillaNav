# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Camera por arquivos, ArUco, cor, relogio e interpolacao. Exige OpenCV."""

import subprocess
import sys
import time

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from villanav.camera.sources import Camera, CameraError          # noqa: E402
from villanav.geo.history import PoseHistory                     # noqa: E402
from villanav.timesync import ClockSync                          # noqa: E402
from villanav.vision.classic import find_aruco, find_color       # noqa: E402


def scene(center=(320, 240), marker=7, color=None):
    image = np.full((480, 640, 3), 200, np.uint8)
    x, y = center
    if color is None:
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        pattern = cv2.aruco.generateImageMarker(dictionary, marker, 100)
        image[y - 70:y + 70, x - 70:x + 70] = 255
        image[y - 50:y + 50, x - 50:x + 50] = pattern[..., None]
    else:
        cv2.circle(image, (x, y), 40, color, -1)
    return image


def test_aruco_posicao_e_id():
    found = find_aruco(scene((480, 120), marker=3))
    assert [d.cls for d in found] == ["3"]
    dx, dy = found[0].offset
    assert dx == pytest.approx(0.5, abs=0.02) and dy == pytest.approx(-0.5, abs=0.02)
    assert find_aruco(np.zeros((480, 640, 3), np.uint8)) == []


@pytest.mark.parametrize("name,bgr", [("vermelho", (0, 0, 220)), ("verde", (0, 200, 0)),
                                      ("azul", (220, 60, 0)), ("amarelo", (0, 230, 230))])
def test_cor(name, bgr):
    image = scene((160, 360), color=bgr)
    found = find_color(image, name)
    assert len(found) == 1 and found[0].offset[0] == pytest.approx(-0.5, abs=0.02)
    for other in {"vermelho", "verde", "azul"} - {name}:
        assert find_color(image, other) == []


def test_camera_de_arquivos_video_e_perfis(tmp_path):
    big = cv2.resize(scene(), (1280, 960))
    cv2.imwrite(str(tmp_path / "a.png"), big)
    camera = Camera(str(tmp_path), "video", fps=100)
    assert camera.read().image.shape[1] == 640
    assert camera.read("foto").image.shape[1] == 1280
    camera.close()
    video = str(tmp_path / "v.avi")
    writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 480))
    for x in range(100, 560, 20):
        writer.write(scene((x, 240), marker=5))
    writer.release()
    camera = Camera(video)
    xs = [find_aruco(camera.read().image)[0].center[0] for _ in range(20)]
    camera.close()
    assert xs == sorted(xs) and xs[-1] - xs[0] > 300


def test_camera_exclusiva_entre_processos(tmp_path):
    path = str(tmp_path / "a.png")
    cv2.imwrite(path, scene())
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys,time; from villanav.camera.sources import Camera; "
         f"c=Camera({path!r}, owner='captura'); print('ok', flush=True); time.sleep(60)"],
        stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "ok"
        with pytest.raises(CameraError, match="captura"):
            Camera(path)
    finally:
        holder.kill()
        holder.wait(5)
    time.sleep(0.2)
    Camera(path).close()                     # a trava cai quando o processo morre


def test_camera_desconectada(tmp_path):
    path = tmp_path / "a.png"
    cv2.imwrite(str(path), scene())
    camera = Camera(str(path), fps=100)
    camera.read()
    path.unlink()
    with pytest.raises(CameraError, match="removida"):
        camera.read()
    camera.close()


def test_relogio_e_interpolacao():
    sync = ClockSync()
    for i in range(20):
        sync.add(i * 100, 50.0 + i * 0.1 + 0.02 + (0.05 if i % 3 else 0.0))
    assert sync.to_local(1000) == pytest.approx(51.02, abs=1e-6)
    history = PoseHistory()
    history.position.add(1.0, lat=-22.0, lon=-47.0, alt=10.0)
    history.position.add(1.2, lat=-22.0002, lon=-47.0, alt=12.0)
    history.attitude.add(1.0, roll=0.0, pitch=2.0, yaw=350.0)
    history.attitude.add(1.2, roll=0.0, pitch=-2.0, yaw=10.0)
    pose = history.at(1.1)
    assert pose["alt"] == pytest.approx(11.0) and pose["yaw"] == pytest.approx(0.0, abs=1e-6)
    assert pose["pitch"] == pytest.approx(0.0)
    assert history.at(5.0) is None
