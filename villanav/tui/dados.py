# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Leituras extras que a tela faz da pasta da execucao (somente leitura)."""

import json
import os

from villanav.core.port import capture_state  # noqa: F401  (usado pelas telas)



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


def capture_lines(state):
    if not state or not state["running"]:
        return ["Captura: parada"]
    lines = [f"Captura: rodando ({state.get('status')})   Pedidas {state.get('requested', 0)}  "
             f"Salvas {state.get('saved', 0)}  Erros {state.get('errors', 0)}",
             f"Pasta: ...{os.sep}{os.path.basename(str(state.get('directory')))}"]
    lines += list(state.get("messages") or [])[-2:]
    return [line.encode("ascii", "replace").decode() for line in lines]
