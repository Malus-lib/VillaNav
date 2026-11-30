# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Processo da missao, separado da sessao do terminal.

Iniciado somente por 'villanav run', depois do preflight e da confirmacao do operador.
Ctrl+C chega como SIGINT, repassado pelo acompanhamento. A queda do terminal nao o encerra
(a deteccao de presenca do operador, camada 3, ainda nao existe).
"""

import json
import os
import signal
import sys
import threading
import time
import traceback

from villanav.core import session
from villanav.core.capabilities import build_services
from villanav.core.executor import DONE, FINAL_PHASES, Executor
from villanav.core.log import EventLog
from villanav.core.plugins import load_plugins
from villanav.core.routine import file_digest, load_routine
from villanav.flight.adapter import FlightError
from villanav.flight.pymavlink_adapter import PymavlinkAdapter
from villanav.safety.preflight import run_preflight
from villanav.safety.profile import load_profile

CONFIRMATION_VALID_S = 60.0


class Publisher(threading.Thread):
    """Grava state.json duas vezes por segundo."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path = path
        self.executor = None
        self.info = None                  # nome e limites da rotina, para quem acompanha
        self.static = {"phase": "preparando", "final": False}
        self._halt = threading.Event()
        self._lock = threading.Lock()

    def extras(self):
        data = {}
        if self.info:
            data["info"] = self.info
        if self.executor is not None:
            since = self.executor.vehicle.airborne_since    # o mesmo relogio do limite
            if since is not None:
                data["elapsed_s"] = int(time.monotonic() - since)
        return data

    def publish(self):
        with self._lock:
            data = dict(self.static)
            tick_age = 0.0
            if self.executor is not None:
                data = self.executor.snapshot()
                tick_age = time.monotonic() - self.executor.tick
            data.update(self.extras(), updated=time.time(), pid=os.getpid(),
                        tick_age=round(tick_age, 1))
            session.write_json(self.path, data)
            if self.executor is not None:
                self._record()

    def _record(self):
        """Telemetria do voo (RNF3): uma linha a cada gravacao do estado."""
        t = self.executor.adapter.telemetry()
        row = {"t": round(time.time(), 3), "phase": self.executor.phase, "mode": t.mode,
               "armed": t.armed, "lat": t.lat, "lon": t.lon, "alt_rel": t.alt_rel, "vn": t.vn,
               "ve": t.ve, "vd": t.vd, "heading": t.heading, "voltage": t.voltage,
               "current": t.current, "remaining_pct": t.remaining_pct, "fix": t.fix_type,
               "satellites": t.satellites}
        path = os.path.join(os.path.dirname(self.path), "telemetry.jsonl")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    def run(self):
        while not self._halt.wait(0.5):
            try:
                self.publish()
            except Exception as exc:  # nao derrubar a missao por causa do estado
                print(f"estado nao gravado: {exc}", file=sys.stderr)

    def stop(self):
        self._halt.set()
        self.join(2.0)


class Blocked(RuntimeError):
    pass


def check_confirmation(job):
    age = time.time() - job["confirmed_at"]
    if not 0 <= age <= CONFIRMATION_VALID_S:
        raise Blocked(f"confirmacao expirada ({age:.0f} s; vale {CONFIRMATION_VALID_S:.0f} s). "
                      "Rode 'villanav run' de novo.")


def flight_info(profile, header):
    limits = header.limites
    return {"routine": header.nome, "max_alt_m": limits.altura_max_m,
            "max_dist_m": limits.distancia_max_m, "max_s": limits.duracao_max_s,
            "min_voltage": round(profile.min_cell_flight_v * profile.cells, 2),
            "full_voltage": round(4.2 * profile.cells, 2)}


def run_mission(run_dir):
    interrupts = [0]

    def on_sigint(_sig, _frame):
        interrupts[0] += 1

    signal.signal(signal.SIGINT, on_sigint)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)

    log = EventLog(os.path.join(run_dir, "events.jsonl"))
    state_path = os.path.join(run_dir, "state.json")
    publisher = Publisher(state_path)
    publisher.publish()
    publisher.start()
    adapter = services = None
    lock = session.Lock(os.path.join(session.runs_root(), "mission.lock"), "missao")
    phase, reason = "bloqueado", ""
    try:
        job = session.read_json(os.path.join(run_dir, "job.json"))
        if not job:
            raise Blocked("job.json ausente")
        check_confirmation(job)
        if not lock.acquire():
            raise Blocked(f"ja ha uma missao em andamento: {lock.holder}")
        load_plugins(job.get("plugins"))
        profile = load_profile(job["profile"])
        loaded = load_routine(job["routine"])
        if loaded.digest != job["routine_digest"] \
                or file_digest(job["profile"]) != job["profile_digest"]:
            raise Blocked("rotina ou perfil mudaram depois da confirmacao")
        publisher.info = flight_info(profile, loaded.header)
        services = build_services(profile, loaded.header, log, run_dir)
        adapter = PymavlinkAdapter(profile.device, profile.baud, log=log)
        adapter.connect()
        for service in services.objects.values():
            if hasattr(service, "attach"):          # ex.: camera registra posicao e atitude
                service.attach(adapter)

        def preflight():
            report = run_preflight(adapter, profile, loaded.header, services.checks)
            if not report.ok:
                for item in report.failures():
                    log.event(f"FALHA {item.group}: {item.name}: {item.value}")
                raise Blocked("preflight reprovado")

        def pre_arm():
            preflight()                    # valores relidos imediatamente antes de armar
            check_confirmation(job)

        preflight()
        if interrupts[0]:
            raise Blocked("cancelado pelo operador antes de armar")
        log.write("flight", routine=loaded.path, routine_sha256=loaded.digest,
                  profile=job["profile"], profile_sha256=job["profile_digest"])
        executor = Executor(adapter, profile, loaded, log, interrupts=lambda: interrupts[0],
                            services=services.objects, pre_arm=pre_arm)
        publisher.executor = executor
        log.event(f"missao '{loaded.header.nome}' iniciada")
        phase = executor.run()
        reason = executor.reason
        if phase == DONE and "gpio" in services.objects:
            services.objects["gpio"].finish(log)
    except Exception as exc:
        if publisher.executor is None:
            reason = str(exc) if isinstance(exc, (Blocked, FlightError, ValueError)) \
                else f"{type(exc).__name__}: {exc}"
            log.event(f"voo bloqueado: {reason}")
        else:                       # com o executor iniciado, nunca e 'bloqueado'
            phase = "falhou"
            reason = f"erro interno: {type(exc).__name__}: {exc}"
            log.write("internal_error", error=reason, trace=traceback.format_exc())
            log.event(reason)
    finally:
        publisher.stop()
        final = {}
        if publisher.executor:
            try:
                final = publisher.executor.snapshot()
            except Exception:
                final = {"armed": None, "arm_attempted": True}
        final.update(publisher.extras())
        final.update(phase=phase, reason=reason, final=phase in FINAL_PHASES,
                     updated=time.time(), pid=os.getpid(), tick_age=0.0)
        session.write_json(state_path, final)
        if services:
            services.close()
        if adapter:
            adapter.close()
        lock.release()
        log.close()
    return 0 if phase == "concluido" else 1


if __name__ == "__main__":
    sys.exit(run_mission(sys.argv[1]))
