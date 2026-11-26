# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Defeitos dentro do proprio VillaNav nao podem encerrar a execucao com o drone no ar."""

import threading
import time

import pytest

from villanav.core.executor import LAND_OK, WAIT_LAND, Executor
from villanav.core.log import EventLog
from villanav.core.routine import LoadedRoutine, Limites, Rotina
from villanav.core.sim import SimAdapter
from villanav.safety.profile import load_profile


class Broken(SimAdapter):
    takeover_reason = None
    disarm_reason = None

    def __init__(self, land_failures):
        super().__init__()
        self.land_failures = land_failures
        self.land_calls = 0

    @property
    def armed(self):
        return self.t.armed

    def age(self, name):
        return 0.1

    def land(self, timeout=5.0):
        self.land_calls += 1
        if self.land_calls <= self.land_failures:
            raise OSError("porta serial sumiu")
        self.t.mode = "LAND"                 # confirma, mas segue no ar


class BadWatch:
    def check(self, vehicle, em_falha):
        raise TypeError("defeito na vigilancia")


def build(adapter, body):
    header = Rotina("t", Limites(8, 15, 2, 100))
    loaded = LoadedRoutine(header, body, "r.py", "x")
    return Executor(adapter, load_profile("profiles/vehicles/sitl_quad.yaml"), loaded,
                    EventLog(), watch=BadWatch())


def hover(drone):
    drone.decolar(altura_m=4)
    time.sleep(60)


def test_defeito_na_vigilancia_e_no_envio_insistem_no_land():
    adapter = Broken(land_failures=3)
    executor = build(adapter, hover)
    thread = threading.Thread(target=executor.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while executor.phase != LAND_OK and time.monotonic() < deadline:
        assert thread.is_alive(), executor.phase
        time.sleep(0.05)
    assert executor.phase == LAND_OK and adapter.land_calls == 4
    assert adapter.motion_inhibited and "erro interno" in executor.reason
    time.sleep(0.5)
    assert thread.is_alive(), "so pode terminar depois do desarme"
    adapter.t.armed = False
    thread.join(5)
    assert not thread.is_alive() and executor.phase == "abortado"


def test_land_que_nunca_funciona_nunca_encerra():
    adapter = Broken(land_failures=10 ** 6)
    executor = build(adapter, hover)
    thread = threading.Thread(target=executor.run, daemon=True)
    thread.start()
    time.sleep(3)
    assert thread.is_alive() and executor.phase == WAIT_LAND and adapter.land_calls >= 3
    adapter.t.armed = False                  # encerra o teste
    executor.adapter.land_failures = 0
    thread.join(5)
