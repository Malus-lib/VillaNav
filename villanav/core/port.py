# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Quem esta com a porta da Pixhawk (somente leitura).

Dois programas na mesma porta serial dividem as mensagens. A captura e reconhecida pelo arquivo
que ela grava em runs/capture.json (mesma pasta de projeto) ou pelo servico 'villanav-captura'
(em qualquer pasta).
"""

import os
import subprocess
import time

from villanav.core import session

SERVICE = "villanav-captura"
CAPTURE_STALE_S = 20.0           # o modo captura grava a cada segundo; leituras demoram


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except PermissionError:          # o servico pode rodar como outro usuario
        return True
    except (OSError, TypeError, ValueError):
        return False
    return True


def capture_state():
    """O que o modo captura gravou em runs/capture.json, com 'running'; None se nunca rodou."""
    state = session.read_json(os.path.join(session.runs_root(), "capture.json"))
    if not state:
        return None
    running = state.get("status") not in ("encerrada", "falhou") \
        and time.time() - state.get("updated", 0) < CAPTURE_STALE_S and _alive(state.get("pid"))
    return dict(state, running=running)


def service(question):
    """'is-active' ou 'is-enabled' do servico (so leitura, sem privilegio)."""
    try:
        return subprocess.run(["systemctl", question, SERVICE], capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def capture_holds_port():
    """Motivo, se a captura (comando ou servico) esta com a porta da Pixhawk."""
    state = capture_state()
    if (state and state["running"]) or service("is-active") == "active":
        return "a captura esta rodando e a porta da Pixhawk e dela. Pare a captura antes."
    return None
