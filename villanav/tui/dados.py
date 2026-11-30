# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Leituras extras que a tela faz da pasta da execucao (somente leitura)."""

import json
import os
import time

from villanav.core import session

CAPTURE_STALE_S = 20.0           # o modo captura grava a cada segundo; leituras demoram


def last_gps(run_dir):
    """(fix, satelites) da ultima linha de telemetry.jsonl, ou None."""
    try:
        with open(os.path.join(run_dir, "telemetry.jsonl"), "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 4096))
            lines = fh.read().split(b"\n")
    except OSError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
            return row.get("fix"), row.get("satellites")
        except ValueError:
            continue
    return None


def capture_state():
    """O que o modo captura gravou em runs/capture.json, com 'running'; None se nunca rodou."""
    state = session.read_json(os.path.join(session.runs_root(), "capture.json"))
    if not state:
        return None
    running = state.get("status") not in ("encerrada", "falhou") \
        and time.time() - state.get("updated", 0) < CAPTURE_STALE_S and _alive(state.get("pid"))
    return dict(state, running=running)


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except PermissionError:          # o servico pode rodar como outro usuario
        return True
    except (OSError, TypeError, ValueError):
        return False
    return True


def capture_lines(state):
    if not state or not state["running"]:
        return ["Captura: parada"]
    lines = [f"Captura: rodando ({state.get('status')})   Pedidas {state.get('requested', 0)}  "
             f"Salvas {state.get('saved', 0)}  Erros {state.get('errors', 0)}",
             f"Pasta: ...{os.sep}{os.path.basename(str(state.get('directory')))}"]
    lines += list(state.get("messages") or [])[-2:]
    return [line.encode("ascii", "replace").decode() for line in lines]
