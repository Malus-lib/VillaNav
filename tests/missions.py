# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Auxiliares dos testes de voo: sobem o SITL e o processo real da missao."""

import json
import os
import signal
import subprocess
import sys
import textwrap
import time

from tests.proxy import PROXY_URL, Proxy
from tests.sitl import VEHICLE_URL, Sitl, wait_flight_ready
from villanav.core import session
from villanav.core.routine import file_digest
from villanav.flight.pymavlink_adapter import PymavlinkAdapter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HEADER = """
from villanav.core.routine import Limites, Rotina
ROTINA = Rotina(nome="teste", em_falha="{em_falha}", limites=Limites(
    altura_max_m={alt}, distancia_max_m={dist}, velocidade_max_ms={speed},
    duracao_max_s={duration}){extra})

def executar(drone):
"""

# decola e fica parado esperando a falha que o teste vai provocar
HOVER = "drone.decolar(altura_m=4)\ndrone.esperar(segundos=120)\ndrone.pousar()"


class Flight:
    def __init__(self, tmp_path, proxy=False, params=None):
        self.tmp = tmp_path
        self.use_proxy = proxy
        self.params = params
        self.process = None
        self.run_dir = None
        self.proxy = None
        self.sitl = None

    def __enter__(self):
        os.environ["VILLANAV_RUNS"] = str(self.tmp / "runs")
        self.sitl = Sitl(extra_params=self.params).start()
        probe = PymavlinkAdapter(VEHICLE_URL)
        probe.connect()
        assert wait_flight_ready(probe), "SITL nao ficou pronto"
        probe.close()
        time.sleep(0.5)
        if self.use_proxy:
            self.proxy = Proxy()
        self.profile = self.tmp / "perfil.yaml"
        text = open(os.path.join(ROOT, "profiles/vehicles/sitl_quad.yaml")).read()
        text = text.replace("tcp:127.0.0.1:5760", PROXY_URL if self.use_proxy else VEHICLE_URL)
        self.profile.write_text(text)
        self.pilot = None
        return self

    def kill_strays(self):
        """Missoes iniciadas pelo 'villanav run' dentro deste teste."""
        for state in self.tmp.glob("runs/*/state.json"):
            pid = (session.read_json(state) or {}).get("pid")
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as fh:
                    if str(state.parent).encode() in fh.read():
                        os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    def __exit__(self, *exc):
        self.kill_strays()
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(5)
        if exc[0] is not None and self.run_dir:
            for name in ("events.jsonl", "mission.log"):
                path = os.path.join(self.run_dir, name)
                if os.path.exists(path):
                    print(f"--- {name} ---\n" + open(path).read()[-6000:])
        if self.proxy:
            self.proxy.close()
        self.sitl.stop()
        os.environ.pop("VILLANAV_RUNS", None)

    def write_routine(self, body, em_falha="pousar", alt=8, dist=15, speed=2.0, duration=200,
                      extra=""):
        path = self.tmp / "rotina.py"
        head = HEADER.format(em_falha=em_falha, alt=alt, dist=dist, speed=speed,
                             duration=duration, extra=extra)
        path.write_text(head + textwrap.indent(body, "    ") + "\n")
        return path

    def start(self, body=HOVER, confirmed_at=None, plugins=None, **header):
        routine = self.write_routine(body, **header)
        self.run_dir = session.new_run_dir("teste")
        session.write_json(os.path.join(self.run_dir, "job.json"), {
            "routine": str(routine), "routine_digest": file_digest(routine),
            "profile": str(self.profile), "profile_digest": file_digest(self.profile),
            "plugins": plugins, "confirmed_at": confirmed_at or time.time()})
        self.process = subprocess.Popen(
            [sys.executable, "-m", "villanav.core.mission", self.run_dir], cwd=ROOT,
            stdin=subprocess.DEVNULL, stdout=open(self.run_dir + "/mission.log", "w"),
            stderr=subprocess.STDOUT, start_new_session=True)
        session.set_latest(self.run_dir)
        time.sleep(1.0)
        self.pilot = self.sitl.open_pilot()
        return self

    def state(self):
        return session.read_json(os.path.join(self.run_dir, "state.json")) or {}

    def events(self):
        path = os.path.join(self.run_dir, "events.jsonl")
        if not os.path.exists(path):
            return []
        return [json.loads(line) for line in open(path) if line.endswith("\n")]

    def messages(self):
        return " | ".join(e["message"] for e in self.events() if e["kind"] == "event")

    def wait(self, predicate, timeout, what):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if predicate():
                return
            if self.process and self.process.poll() is not None \
                    and self.state().get("final") and not predicate():
                break
            time.sleep(0.1)
        raise AssertionError(f"esperando {what}; estado={self.state()} msgs={self.messages()}")

    def wait_phase(self, phases, timeout=90):
        phases = (phases,) if isinstance(phases, str) else phases
        self.wait(lambda: self.state().get("phase") in phases, timeout, f"fase {phases}")
        return self.state()

    def wait_airborne(self, height=3.0, timeout=90):
        self.wait(lambda: (self.state().get("alt_m") or 0) >= height, timeout, "decolagem")
        time.sleep(2.0)

    def wait_block(self, name, timeout=90):
        self.wait(lambda: self.state().get("block") == name, timeout, f"bloco {name}")

    def ctrl_c(self):
        self.process.send_signal(signal.SIGINT)

    def wait_on_ground(self, timeout=90):
        self.wait_pilot(lambda p: not p.armed and abs(p.alt_rel) < 0.5, timeout, "pouso")

    def wait_pilot(self, predicate, timeout, what):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if predicate(self.pilot):
                return
            time.sleep(0.1)
        raise AssertionError(f"piloto esperando {what}: modo={self.pilot.mode_number} "
                             f"armado={self.pilot.armed} alt={self.pilot.alt_rel}")

    def finish(self, timeout=90):
        self.process.wait(timeout)
        return self.state()
