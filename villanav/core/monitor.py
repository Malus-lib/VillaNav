# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Acompanhamento no terminal, repasse do Ctrl+C e alerta de queda.

Este programa so mostra e repassa sinais; nao controla o voo.

step() faz uma passada: le a missao, repassa os Ctrl+C pendentes e devolve o que mostrar, sem
imprimir nem esperar. follow() e o laco dele para a linha de comando; outra tela pode chamar
step() no proprio ritmo e interrupt() quando receber o Ctrl+C como tecla.
"""

import json
import os
import signal
import time
from dataclasses import dataclass, field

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


@dataclass
class Step:
    lines: list = field(default_factory=list)   # o que mostrar, na ordem
    state: dict = None                          # ultimo state.json da missao
    alert: str = None                           # ALERT enquanto a situacao durar
    code: int = None                            # fim: 0 concluido, 1 nao concluido, 3 queda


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
        self._last_status = 0.0
        self._last_alert = 0.0

    def capture_ctrl_c(self):
        """Passa a guardar os Ctrl+C. Chamar ANTES de iniciar a missao, para nenhum se
        perder nem encerrar o terminal com a missao no ar. So na thread principal."""
        if self._previous is None:
            self._previous = signal.signal(signal.SIGINT, lambda _sig, _frame: self.interrupt())

    def release(self):
        """Devolve o Ctrl+C a quem o tinha antes."""
        if self._previous is not None:
            signal.signal(signal.SIGINT, self._previous)
            self._previous = None

    def interrupt(self):
        """Um Ctrl+C do operador; sera repassado no proximo step()."""
        self._interrupts += 1

    def _read_events(self, lines):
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
                lines.append(f"{stamp} {record['message']}")
            elif record.get("kind") == "block_start":
                lines.append(f"{stamp} bloco {record['block']}")
            elif record.get("kind") == "statustext":
                lines.append(f"{stamp} autopiloto: {record['text']}")

    def _alive(self, state):
        if self.process is not None:
            return self.process.poll() is None
        return pid_alive((state or {}).get("pid"))

    def step(self, status_every=2.0):
        """Uma passada. Nao espera e nao imprime."""
        result = Step()
        say = result.lines.append
        state_path = os.path.join(self.run_dir, "state.json")
        state = session.read_json(state_path)
        alive = self._alive(state)
        if not alive:
            # a missao pode ter terminado depois da primeira leitura: le o estado final
            state = session.read_json(state_path) or state
        result.state = state
        self._read_events(result.lines)
        now = time.time()
        if state and state.get("final"):
            if state.get("arm_attempted") and state.get("armed") is not False \
                    and state["phase"] != "piloto_assumiu":
                say(f"\a{ALERT}")
                say(f"(a missao terminou sem confirmar o desarme: "
                    f"{state.get('reason')}; log em {self.run_dir})")
                result.alert, result.code = ALERT, 3
                return result
            say(f"fim: {state['phase']}"
                + (f" — {state['reason']}" if state.get("reason") else ""))
            result.code = 0 if state["phase"] == "concluido" else 1
            return result
        if not alive and (state or now - self.started > 10.0):
            say(f"\a{ALERT}")
            say(f"(o processo da missao terminou sem aviso; log em {self.run_dir})")
            result.alert, result.code = ALERT, 3
            return result
        stale = state and (now - state["updated"] > STALE_STATE_S
                           or state.get("tick_age", 0) > STUCK_LOOP_S)
        if stale:
            result.alert = ALERT
            if now - self._last_alert > 2.0:
                self._last_alert = now
                say(f"\a{ALERT}  (sem sinal da missao)")
        # so repassa quando a missao ja publicou o pid; ate la o Ctrl+C fica guardado
        if self._interrupts > self._handled and state and state.get("pid"):
            self._handled = self._interrupts
            if self._forward(state, alive, result):
                result.code = 1
                return result
        if state and now - self._last_status >= status_every:
            self._last_status = now
            say("  [{phase}] modo={mode} altura={alt} m dist={dist} m "
                "bateria={volt} V".format(
                    phase=state.get("phase"), mode=state.get("mode"),
                    alt=state.get("alt_m"), dist=state.get("dist_m"),
                    volt=state.get("voltage")))
        return result

    def _forward(self, state, alive, result):
        """Repassa o Ctrl+C a missao. True = fechar o acompanhamento."""
        if state.get("phase") == LAND_OK:
            result.lines.append("acompanhamento encerrado; o LAND segue no autopiloto.")
            return True
        if not alive:
            return False
        result.lines.append(MSG_LAND_SENT)
        try:
            os.kill(state["pid"], signal.SIGINT)
        except OSError:
            result.lines.append(f"\a{ALERT}")
            result.alert = ALERT
        return False

    def follow(self, poll=0.2, status_every=2.0):
        """Segue ate o fim da missao. Codigos: 0 concluido, 1 nao concluido, 3 queda."""
        self.capture_ctrl_c()
        try:
            while True:
                result = self.step(status_every)
                for line in result.lines:
                    self.out(line)
                if result.code is not None:
                    return result.code
                time.sleep(poll)
        finally:
            self.release()
