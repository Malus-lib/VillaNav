# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Acompanhamento no terminal (RF19), repasse do Ctrl+C e alerta de queda (RF29).

Este programa so mostra e repassa sinais; nao controla o voo.
"""

import json
import os
import signal
import time

from villanav.core import session
from villanav.core.executor import LAND_OK, MSG_LAND_SENT

ALERT = "VILLANAV PAROU — ASSUMA PELO RADIO (LAND)"
STALE_STATE_S = 3.0
STUCK_LOOP_S = 20.0


def pid_alive(pid):
    if not pid:
        return False
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


class Monitor:
    def __init__(self, run_dir, process=None, out=print):
        self.run_dir = run_dir
        self.process = process          # Popen, quando fomos nos que iniciamos
        self.out = out
        self._offset = 0
        self._interrupts = 0
        self._handled = 0
        self.started = time.time()
        self._previous = None

    def capture_ctrl_c(self):
        """Passa a guardar os Ctrl+C. Chamar ANTES de iniciar a missao, para nenhum se
        perder nem encerrar o terminal com a missao no ar."""
        if self._previous is None:
            self._previous = signal.signal(signal.SIGINT, self._on_sigint)

    def _on_sigint(self, _sig, _frame):
        self._interrupts += 1

    def _print_events(self):
        path = os.path.join(self.run_dir, "events.jsonl")
        try:
            with open(path, "rb") as fh:
                fh.seek(self._offset)
                chunk = fh.read()
        except OSError:
            return
        end = chunk.rfind(b"\n") + 1
        self._offset += end
        for line in chunk[:end].splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            stamp = time.strftime("%H:%M:%S", time.localtime(record.get("t", 0)))
            if record.get("kind") == "event":
                self.out(f"{stamp} {record['message']}")
            elif record.get("kind") == "block_start":
                self.out(f"{stamp} bloco {record['block']}")
            elif record.get("kind") == "statustext":
                self.out(f"{stamp} autopiloto: {record['text']}")

    def _alive(self, state):
        if self.process is not None:
            return self.process.poll() is None
        return pid_alive((state or {}).get("pid"))

    def follow(self, poll=0.2, status_every=2.0):
        """Segue ate o fim da missao. Codigos: 0 concluido, 1 nao concluido, 3 queda."""
        self.capture_ctrl_c()
        state_path = os.path.join(self.run_dir, "state.json")
        last_status, last_alert = 0.0, 0.0
        try:
            while True:
                state = session.read_json(state_path)
                alive = self._alive(state)
                if not alive:
                    state = session.read_json(state_path) or state    # escrita final
                self._print_events()
                now = time.time()
                if state and state.get("final"):
                    if state.get("arm_attempted") and state.get("armed") is not False \
                            and state["phase"] != "piloto_assumiu":
                        self.out(f"\a{ALERT}")
                        self.out(f"(a missao terminou sem confirmar o desarme: "
                                 f"{state.get('reason')}; log em {self.run_dir})")
                        return 3
                    self.out(f"fim: {state['phase']}"
                             + (f" — {state['reason']}" if state.get("reason") else ""))
                    return 0 if state["phase"] == "concluido" else 1
                if not alive and (state or now - self.started > 10.0):
                    self.out(f"\a{ALERT}")
                    self.out(f"(o processo da missao terminou sem aviso; log em {self.run_dir})")
                    return 3
                stale = state and (now - state["updated"] > STALE_STATE_S
                                   or state.get("tick_age", 0) > STUCK_LOOP_S)
                if stale and now - last_alert > 2.0:
                    last_alert = now
                    self.out(f"\a{ALERT}  (sem sinal da missao)")
                # so repassa quando a missao ja publicou o pid; ate la o Ctrl+C fica guardado
                if self._interrupts > self._handled and state and state.get("pid"):
                    self._handled = self._interrupts
                    if self._interrupt(state, alive):
                        return 1
                if state and now - last_status >= status_every:
                    last_status = now
                    self.out("  [{phase}] modo={mode} altura={alt} m dist={dist} m "
                             "bateria={volt} V".format(
                                 phase=state.get("phase"), mode=state.get("mode"),
                                 alt=state.get("alt_m"), dist=state.get("dist_m"),
                                 volt=state.get("voltage")))
                time.sleep(poll)
        finally:
            signal.signal(signal.SIGINT, self._previous)
            self._previous = None

    def _interrupt(self, state, alive):
        """True = fechar o acompanhamento."""
        if state and state.get("phase") == LAND_OK:
            self.out("acompanhamento encerrado; o LAND segue no autopiloto.")
            return True
        if not alive:
            return False
        self.out(MSG_LAND_SENT)
        try:
            os.kill(state["pid"], signal.SIGINT)
        except OSError:
            self.out(f"\a{ALERT}")
        return False
