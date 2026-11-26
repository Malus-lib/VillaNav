# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Processo da missao, separado da sessao do terminal.

Iniciado somente por 'villanav run', depois do preflight e da confirmacao do operador.
Ctrl+C chega como SIGINT, repassado pelo acompanhamento. A queda do terminal nao o encerra
(a deteccao de presenca do operador, camada 3, ainda nao existe).
"""

import os
import signal
import sys
import threading
import time
import traceback

from villanav.core import session
from villanav.core.capabilities import build_services
from villanav.core.executor import FINAL_PHASES, Executor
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
        self.static = {"phase": "preparando", "final": False}
        self._halt = threading.Event()
        self._lock = threading.Lock()

    def publish(self):
        with self._lock:
            data = dict(self.static)
            tick_age = 0.0
            if self.executor is not None:
                data = self.executor.snapshot()
                tick_age = time.monotonic() - self.executor.tick
            data.update(updated=time.time(), pid=os.getpid(), tick_age=round(tick_age, 1))
            session.write_json(self.path, data)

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
        executor = Executor(adapter, profile, loaded, log, interrupts=lambda: interrupts[0],
                            services=services.objects, pre_arm=pre_arm)
        publisher.executor = executor
        log.event(f"missao '{loaded.header.nome}' iniciada")
        phase = executor.run()
        reason = executor.reason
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
