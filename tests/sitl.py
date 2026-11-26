# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Sobe o ArduCopter SITL (sem Gazebo) para testes, e faz o papel do piloto/estacao.

Somente simulacao. Cada instancia usa um diretorio novo (o eeprom.bin guarda parametros).
Portas: 5760 = VillaNav; 5762 = "piloto" (testes).
"""

import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time

from pymavlink import mavutil

ARDUPILOT = os.environ.get("ARDUPILOT", os.path.expanduser("~/src/ardupilot"))
BINARY = os.path.join(ARDUPILOT, "build/sitl/bin/arducopter")
COPTER_PARM = os.path.join(ARDUPILOT, "Tools/autotest/default_params/copter.parm")
SAFE_PARM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sitl_params.parm")
HOME = "-22.0,-47.9,800,0"
# Outra instancia (portas +10) permite rodar duas suites ao mesmo tempo.
INSTANCE = int(os.environ.get("VILLANAV_SITL_INSTANCE", "0"))
VEHICLE_PORT = 5760 + 10 * INSTANCE
VEHICLE_URL = f"tcp:127.0.0.1:{VEHICLE_PORT}"
PILOT_URL = f"tcp:127.0.0.1:{VEHICLE_PORT + 2}"


def port_open(port):
    out = subprocess.run(["ss", "-tln"], capture_output=True, text=True).stdout
    return f":{port} " in out


class Sitl:
    def __init__(self, extra_params=None, safe=True):
        self._defaults = None
        self.extra_params = extra_params or {}
        self.safe = safe
        self.proc = None
        self.workdir = None
        self.pilot = None

    def start(self):
        if not os.path.exists(BINARY):
            raise RuntimeError(f"binario SITL nao encontrado: {BINARY}")
        for _ in range(40):
            if not port_open(VEHICLE_PORT):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError(f"porta {VEHICLE_PORT} ocupada: ha outro SITL rodando")
        self.workdir = tempfile.mkdtemp(prefix="villanav-sitl-")
        defaults = [COPTER_PARM] + ([SAFE_PARM] if self.safe else [])
        if self.extra_params:
            path = os.path.join(self.workdir, "extra.parm")
            with open(path, "w") as fh:
                fh.writelines(f"{k} {v}\n" for k, v in self.extra_params.items())
            defaults.append(path)
        self._defaults = defaults
        return self._launch()

    def set_and_reboot(self, params):
        """Grava parametros e reinicia o SITL mantendo o eeprom (como numa Pixhawk)."""
        self._launch_pilot = Pilot()
        for name, value in params.items():
            self._launch_pilot.set_param(name, value)
        time.sleep(2.0)
        self._launch_pilot.close()
        self.proc.terminate()
        self.proc.wait(10)
        for _ in range(40):
            if not port_open(VEHICLE_PORT):
                break
            time.sleep(0.25)
        return self._launch(wipe=False)

    def _launch(self, wipe=True):
        defaults = self._defaults
        self.proc = subprocess.Popen(
            [BINARY, "--model", "quad", "--speedup", "1", f"-I{INSTANCE}", "--home", HOME,
             "--defaults", ",".join(defaults)],
            cwd=self.workdir, stdin=subprocess.DEVNULL,
            stdout=open(os.path.join(self.workdir, "sitl.log"), "w"),
            stderr=subprocess.STDOUT)
        for _ in range(80):
            if port_open(VEHICLE_PORT):
                return self
            time.sleep(0.25)
        self.stop()
        raise RuntimeError(f"SITL nao abriu a porta {VEHICLE_PORT}")

    def stop(self):
        if self.pilot:
            self.pilot.close()
            self.pilot = None
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
            self.proc = None
        if self.workdir:
            shutil.rmtree(self.workdir, ignore_errors=True)
            self.workdir = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def open_pilot(self):
        """Chamar depois que o VillaNav (ou outro cliente) conectou na 5760."""
        if self.pilot is None:
            self.pilot = Pilot()
        return self.pilot


class Pilot:
    """O piloto com radio / a estacao de solo, pela segunda porta."""

    def __init__(self):
        self.conn = mavutil.mavlink_connection(PILOT_URL, source_system=255,
                                               source_component=190)
        self.lock = threading.Lock()
        self.messages = []        # (componente, texto) dos STATUSTEXT vistos
        self.feedback = []        # CAMERA_FEEDBACK (instante de cada disparo)
        self.mission_msgs = []
        self.state = {}
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 20
        while "HEARTBEAT" not in self.state:
            if time.monotonic() > deadline:
                raise RuntimeError("piloto de teste sem HEARTBEAT")
            time.sleep(0.1)

    def _loop(self):
        last = 0.0
        while not self._stop.is_set():
            try:
                if time.monotonic() - last > 1.0:
                    last = time.monotonic()
                    with self.lock:
                        self.conn.mav.heartbeat_send(6, 8, 0, 0, 0)
                        self.conn.mav.request_data_stream_send(1, 1, 0, 4, 1) \
                            if "GLOBAL_POSITION_INT" not in self.state else None
                msg = self.conn.recv_match(blocking=True, timeout=0.1)
            except Exception:
                time.sleep(0.1)
                continue
            if msg is None or msg.get_srcSystem() != 1:
                continue
            kind = msg.get_type()
            if kind == "STATUSTEXT":
                self.messages.append((msg.get_srcComponent(), msg.text))
            if msg.get_srcComponent() != 1:
                continue
            self.state[kind] = msg
            if kind == "CAMERA_FEEDBACK":
                self.feedback.append(msg)
            if kind in ("MISSION_REQUEST", "MISSION_REQUEST_INT", "MISSION_ACK"):
                self.mission_msgs.append(msg)

    def set_param(self, name, value):
        with self.lock:
            self.conn.mav.param_set_send(1, 1, name.encode(), float(value),
                                         mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
        time.sleep(0.2)

    def set_mode(self, number):
        with self.lock:
            self.conn.mav.command_long_send(
                1, 1, mavutil.mavlink.MAV_CMD_DO_SET_MODE, 0, 1, number, 0, 0, 0, 0, 0)

    def command(self, command, *params):
        p = list(params) + [0] * (7 - len(params))
        with self.lock:
            self.conn.mav.command_long_send(1, 1, command, 0, *p)

    def upload_mission(self, items):
        """items: (comando, p1, lat, lon, alt). O item 0 (home) e acrescentado."""
        items = [(16, 0, 0.0, 0.0, 0.0)] + list(items)
        self.mission_msgs.clear()
        with self.lock:
            self.conn.mav.mission_count_send(1, 1, len(items))
        end = time.monotonic() + 20
        while time.monotonic() < end:
            if not self.mission_msgs:
                time.sleep(0.02)
                continue
            msg = self.mission_msgs.pop(0)
            if msg.get_type() == "MISSION_ACK":
                assert msg.type == 0, f"missao recusada: {msg.type}"
                return
            command, p1, lat, lon, alt = items[msg.seq]
            with self.lock:
                self.conn.mav.mission_item_int_send(
                    1, 1, msg.seq, 3, command, 0, 1, p1, 0, 0, 0, int(lat * 1e7),
                    int(lon * 1e7), alt)
        raise RuntimeError("missao nao carregada")

    @property
    def mode_number(self):
        return self.state["HEARTBEAT"].custom_mode

    @property
    def armed(self):
        return bool(self.state["HEARTBEAT"].base_mode & 128)

    @property
    def alt_rel(self):
        m = self.state.get("GLOBAL_POSITION_INT")
        return None if m is None else m.relative_alt / 1000.0

    def close(self):
        self._stop.set()
        self.thread.join(2)
        self.conn.close()


def wait_flight_ready(adapter, timeout=120.0):
    """Espera o SITL ficar apto a armar (EKF, GPS, home, pre-armamento)."""
    return adapter.wait_for(
        lambda t: bool(t.prearm_ok and t.fix_type and t.fix_type >= 3 and t.home
                       and t.lat is not None),
        timeout, poll=0.5)
