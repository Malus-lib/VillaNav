# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Modo captura numa missao AUTO no SITL e levantamento em missao propria. Imagens de arquivo."""

import os
import signal
import subprocess
import sys
import time

import pytest

cv2 = pytest.importorskip("cv2")
piexif = pytest.importorskip("piexif")

from tests.missions import ROOT, Flight                  # noqa: E402
from tests.sitl import VEHICLE_URL, wait_flight_ready   # noqa: E402
from tools.gerar_imagens import scene                    # noqa: E402
from villanav import geo                                 # noqa: E402
from villanav.camera.sources import Camera, CameraError  # noqa: E402
from villanav.core import session                          # noqa: E402
from villanav.flight.pymavlink_adapter import PymavlinkAdapter  # noqa: E402

pytestmark = pytest.mark.sitl
HOME = (-22.0, -47.9)
AUTO, GUIDED = 3, 4
TAKEOFF, WAYPOINT, RTL, TRIGGER_DIST, ARM = 22, 16, 20, 206, 400
CAMERA_COMP = 100


def enable_camera_trigger(flight):
    """CAM1_TYPE=5 (MAVLink) exige gravar e reiniciar, como numa Pixhawk."""
    flight.sitl.set_and_reboot({"CAM1_TYPE": 5})
    time.sleep(1.0)
    probe = PymavlinkAdapter(VEHICLE_URL)
    probe.connect()
    assert wait_flight_ready(probe) and probe.get_param("CAM1_TYPE") == 5
    probe.close()
    time.sleep(1.0)


def camera(flight):
    folder = flight.tmp / "camera"
    folder.mkdir()
    cv2.imwrite(str(folder / "q.png"), scene())
    with open(flight.profile, "a") as fh:
        fh.write(f'camera: {{fonte: "{folder}", hfov_graus: 62}}\n')
    return folder


def read_geo(folder):
    lines = open(os.path.join(folder, "geo.txt")).read().splitlines()
    assert lines[0] == "EPSG:4326"
    rows = [line.split() for line in lines[1:]]
    for row in rows:
        assert len(row) == 7
        assert os.path.exists(os.path.join(folder, "images", row[0]))
    return rows


def texts(pilot):
    return [text for comp, text in pilot.messages if comp == CAMERA_COMP]


def wait(predicate, timeout, what):
    end = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < end, what
        time.sleep(0.2)


def test_modo_captura_em_auto_sem_comandar_o_voo(tmp_path):
    with Flight(tmp_path, proxy=True) as f:
        enable_camera_trigger(f)
        folder = camera(f)
        out = tmp_path / "fotos"
        log = open(tmp_path / "captura.log", "w")
        process = subprocess.Popen(
            [sys.executable, "-m", "villanav.cli", "captura", "--perfil", str(f.profile),
             "--saida", str(out)], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, start_new_session=True,
            env=dict(os.environ, VILLANAV_RUNS=str(tmp_path / "runs")))
        try:
            time.sleep(1.0)
            pilot = f.sitl.open_pilot()
            wait(lambda: "VN captura pronta" in texts(pilot), 60, "pronto")
            with pytest.raises(CameraError, match="captura"):      # RF25
                Camera(str(folder))
            process.send_signal(signal.SIGHUP)                      # sessao fechada

            far = geo.offset_latlon(*HOME, 40.0, 0.0)
            pilot.upload_mission([(TAKEOFF, 0, 0, 0, 8), (TRIGGER_DIST, 6, 0, 0, 0),
                                  (WAYPOINT, 0, *far, 8), (TRIGGER_DIST, 0, 0, 0, 0),
                                  (RTL, 0, 0, 0, 0)])
            pilot.set_mode(GUIDED)
            time.sleep(1)
            pilot.command(ARM, 1)
            wait(lambda: pilot.armed, 15, "armar")
            pilot.command(TAKEOFF, 0, 0, 0, 0, 0, 0, 8)
            wait(lambda: pilot.alt_rel > 6, 40, "decolar")
            pilot.set_mode(AUTO)
            wait(lambda: not pilot.armed, 200, "fim da missao AUTO")
            time.sleep(3)
            assert process.poll() is None, "a captura deve continuar rodando"
            process.send_signal(signal.SIGTERM)
            assert process.wait(20) == 0
        finally:
            if process.poll() is None:
                process.kill()

        rows = read_geo(str(out))
        assert len(rows) >= 5 and len(rows) == len(pilot.feedback), (len(rows),
                                                                     len(pilot.feedback))
        errors = [geo.distance_m(fb.lat / 1e7, fb.lng / 1e7, float(r[2]), float(r[1]))
                  for r, fb in zip(rows, pilot.feedback)]
        print(f"{len(rows)} fotos; diferenca para o disparo: media "
              f"{sum(errors) / len(errors):.2f} m, maxima {max(errors):.2f} m")
        assert max(errors) < 3.0
        assert not any("AVISO" in t for t in texts(pilot)), pilot.messages   # CAM1_TYPE = 5
        state = session.read_json(str(tmp_path / "runs" / "capture.json"))
        assert state["status"] == "encerrada" and state["cam1_type"] == 5, state
        assert state["saved"] == len(rows) and state["directory"] == str(out), state
        summary = [t for t in texts(pilot) if t.startswith("VN fotos pedidas")]
        assert summary and summary[-1] == f"VN fotos pedidas {len(rows)} salvas {len(rows)}"
        # RF20: nenhum comando de voo, modo, armamento ou parametro saiu do VillaNav
        kinds = {m.get_type() for m in f.proxy.seen}
        assert kinds <= {"HEARTBEAT", "COMMAND_LONG", "PARAM_REQUEST_READ", "STATUSTEXT"}, kinds
        commands = {m.command for m in f.proxy.seen if m.get_type() == "COMMAND_LONG"}
        assert commands == {511}, commands               # so o pedido de taxa de mensagens


def test_captura_avisa_cam1_type_e_continua(tmp_path):
    with Flight(tmp_path) as f:                    # SITL com o CAM1_TYPE de fabrica (0)
        camera(f)
        process = subprocess.Popen(
            [sys.executable, "-m", "villanav.cli", "captura", "--perfil", str(f.profile),
             "--saida", str(tmp_path / "x")], cwd=ROOT, stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT, env=dict(os.environ,
                                               VILLANAV_RUNS=str(tmp_path / "runs")))
        try:
            time.sleep(0.5)
            pilot = f.sitl.open_pilot()
            warning = "VN AVISO: CAM1_TYPE=0, precisa ser 5"
            wait(lambda: warning in texts(pilot), 90, "aviso do CAM1_TYPE")
            assert process.poll() is None
            state = session.read_json(str(tmp_path / "runs" / "capture.json"))
            assert state["status"] == "pronta" and state["cam1_type"] == 0, state
            screen = subprocess.run(
                [sys.executable, "-m", "villanav.tui.mapa", str(f.profile), "plugins"],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
                env=dict(os.environ, VILLANAV_RUNS=str(tmp_path / "runs"))).stdout
            assert "captura rodando: pronta" in screen, screen        # a porta e dela
            assert "CAM1_TYPE na Pixhawk: 0; precisa ser 5" in screen, screen
            routine = f.write_routine("drone.decolar(altura_m=4)")
            for command in (["check"], ["run", str(routine)]):       # a porta e dela
                result = subprocess.run(
                    [sys.executable, "-m", "villanav.cli", *command, "--perfil", str(f.profile)],
                    cwd=ROOT, capture_output=True, text=True, timeout=60,
                    env=dict(os.environ, VILLANAV_RUNS=str(tmp_path / "runs")))
                assert result.returncode == 1 and "a captura esta rodando" in result.stdout, \
                    (command, result.stdout, result.stderr)
            process.send_signal(signal.SIGTERM)
            assert process.wait(20) == 0
        finally:
            if process.poll() is None:
                process.kill()


def test_captura_avisa_erro_de_camera(tmp_path):
    with Flight(tmp_path) as f:
        with open(f.profile, "a") as fh:
            fh.write('camera: {fonte: "nao_existe"}\n')
        process = subprocess.Popen(
            [sys.executable, "-m", "villanav.cli", "captura", "--perfil", str(f.profile),
             "--saida", str(tmp_path / "x")], cwd=ROOT, stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT)
        time.sleep(0.5)
        pilot = f.sitl.open_pilot()
        assert process.wait(60) == 1
        time.sleep(1)
        assert any(t.startswith("VN ERRO: camera") for t in texts(pilot)), pilot.messages


def test_levantamento_em_missao_autonoma(tmp_path):
    with Flight(tmp_path) as f:
        camera(f)
        f.start("drone.decolar(altura_m=5)\n"
                "n = drone.levantamento(largura_m=6, comprimento_m=8, altura_m=5,\n"
                "                       sobreposicao_frontal=0.5, sobreposicao_lateral=0.5)\n"
                "drone.registrar(f'fotos={n}')\n"
                "drone.pousar()", extra=', exige={"camera"}', duration=400)
        f.wait(lambda: f.state().get("final"), 380, "fim")
        assert f.finish()["phase"] == "concluido", f.messages()
        rows = read_geo(os.path.join(f.run_dir, "fotos"))
        assert f"fotos={len(rows)}" in f.messages() and len(rows) >= 9
        offsets = [geo.north_east_m(*HOME, float(r[2]), float(r[1])) for r in rows]
        north, east = [o[0] for o in offsets], [o[1] for o in offsets]
        # heading inicial = norte: 8 m para a frente e 6 m para a direita
        assert -1.5 < min(north) < 1.5 and 6.5 < max(north) < 9.5, (min(north), max(north))
        assert -1.5 < min(east) < 1.5 and 4.5 < max(east) < 7.5, (min(east), max(east))
