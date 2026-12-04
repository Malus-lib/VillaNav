# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Tolerancias de chegada e tempo limite do movimento (sem voo)."""

import shutil
import threading
import time

import pytest

from villanav import geo
from villanav.core.context import Context
from villanav.core.drone import Drone
from villanav.core.log import EventLog
from villanav.flight.pymavlink_adapter import Telemetry
from villanav.safety.profile import ProfileError, load_profile

PROFILE = "profiles/vehicles/sitl_quad.yaml"
HOME = (-22.0, -47.9)


class Vehicle:
    """Parado no ponto de partida; so registra para onde mandaram ir."""

    class limits:
        velocidade_max_ms = 2.0

    class _adapter:
        @staticmethod
        def check_authority():
            pass

    def __init__(self):
        self.target = None

    def telemetry(self):
        return Telemetry(lat=HOME[0], lon=HOME[1], alt_rel=5.0, heading=0.0, vn=0.0, ve=0.0)

    def heading(self):
        return 0.0

    def start_point(self):
        t = self.telemetry()
        return (t.lat, t.lon, t.alt_rel)

    def set_speed(self, speed):
        pass

    def goto(self, lat, lon, alt):
        self.target = (lat, lon, alt)


class Probe(Context):
    """Em vez de esperar, anota quanto o supervisor e a espera dariam de prazo."""

    def wait_for(self, predicate, timeout, what):
        self.waited = timeout
        self.allowed = self.block_deadline - time.monotonic()
        self.predicate = predicate


def context():
    return Probe(Vehicle(), EventLog(), threading.Event(), {})


@pytest.mark.parametrize("distance,speed", [(100, 0.5), (200, 1.0), (6, 1.0)])
def test_o_supervisor_da_ao_bloco_o_tempo_que_o_movimento_precisa(distance, speed):
    ctx = context()
    Drone(ctx).mover(frente_m=distance, velocidade_ms=speed)
    assert ctx.waited == pytest.approx(20 + 2.5 * distance / speed, rel=0.01)
    assert ctx.allowed >= ctx.waited, (ctx.allowed, ctx.waited)


def test_tolerancias_e_tempo_vem_do_perfil():
    ctx = context()
    ctx.arrival = {"raio_m": 3.0, "altura_m": 2.0, "velocidade_ms": 1.5,
                   "tempo_base_s": 5.0, "fator_tempo": 4.0}
    Drone(ctx).mover(frente_m=10, velocidade_ms=1.0)
    assert ctx.waited == pytest.approx(45.0, rel=0.01)
    lat, lon = geo.offset_latlon(*HOME, 10 - 2.5, 0.0)            # a 2,5 m do alvo
    near = Telemetry(lat=lat, lon=lon, alt_rel=6.5, vn=1.0, ve=0.0)
    assert ctx.predicate(near)
    ctx.arrival = {**ctx.arrival, "raio_m": 0.7}
    Drone(ctx).mover(frente_m=10, velocidade_ms=1.0)
    assert not ctx.predicate(near)


def test_bloco_externo_continua_limitando_o_movimento():
    ctx = context()
    ctx.block_deadline = time.monotonic() + 30            # dentro de um bloco de 30 s
    Drone(ctx).mover(frente_m=100, velocidade_ms=0.5)
    assert ctx.allowed <= 30


def profile_with(tmp_path, text):
    path = tmp_path / "p.yaml"
    shutil.copy(PROFILE, path)
    with open(path, "a") as fh:
        fh.write(text + "\n")
    return load_profile(str(path))


def test_padroes_e_ajuste_no_perfil(tmp_path):
    assert load_profile(PROFILE).arrival == {
        "raio_m": 0.7, "altura_m": 0.6, "velocidade_ms": 0.4, "tempo_base_s": 20.0,
        "fator_tempo": 2.5}
    tuned = profile_with(tmp_path, "chegada: {raio_m: 1.5}")
    assert tuned.arrival["raio_m"] == 1.5 and tuned.arrival["fator_tempo"] == 2.5


@pytest.mark.parametrize("text", [
    "chegada: {raio: 1}", "chegada: {raio_m: 0}", "chegada: {fator_tempo: 0.5}",
    "chegada: {tempo_base_s: -1}", "chegada: {altura_m: alto}",
])
def test_valor_errado_recusa_o_perfil(tmp_path, text):
    with pytest.raises(ProfileError):
        profile_with(tmp_path, text)
