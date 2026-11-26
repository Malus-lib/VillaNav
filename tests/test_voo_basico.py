# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rotinas de exemplo voando no SITL pelo processo real da missao."""

import json
import math

import pytest

from tests.missions import Flight

pytestmark = pytest.mark.sitl
SQUARE = open("rotinas/quadrado.py").read().split("def executar(drone):")[1]
SQUARE = "\n".join(line[4:] for line in SQUARE.strip("\n").splitlines())


def test_quadrado_voa_e_respeita_velocidade(tmp_path):
    speeds = []
    with Flight(tmp_path) as f:
        f.start(SQUARE, speed=2.0, duration=240)

        def done():
            m = f.pilot.state.get("GLOBAL_POSITION_INT")
            if m:
                speeds.append(math.hypot(m.vx, m.vy) / 100.0)
            return f.state().get("final")

        f.wait(done, 220, "fim da missao")
        state = f.finish()
        assert state["phase"] == "concluido", f.messages()
        f.wait_on_ground()
        assert max(speeds) <= 2.6, max(speeds)
        blocks = [e["block"] for e in f.events() if e["kind"] == "block_end"
                  and e["result"] == "ok"]
        assert blocks.count("mover") == 4 and blocks[-1] == "pousar"
        kinds = {e["kind"] for e in f.events()}
        assert {"flight", "preflight", "ack", "goto", "mode", "armed"} <= kinds, kinds   # RNF3
        rows = [json.loads(line) for line in open(f.run_dir + "/telemetry.jsonl")]
        assert len(rows) > 50 and max(r["alt_rel"] or 0 for r in rows) > 4.5
        assert all(r["lat"] for r in rows if r["armed"])
