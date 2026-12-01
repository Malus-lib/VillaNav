# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Proa pedida em giros e movimentos, e tempo limite do 'rtl' (sem voo)."""

import shutil
import threading
import time

import pytest

from villanav import geo
from villanav.core.context import Context, VehicleFacade
from villanav.core.drone import Drone
from villanav.core.log import EventLog
from villanav.core.routine import Limites
from villanav.core.sim import HOME, SimAdapter
from villanav.safety.profile import ProfileError, load_profile

PROFILE = "profiles/vehicles/sitl_quad.yaml"
SHORT = 4.0                       # o giro e dado por concluido antes de assentar


class Lagging(SimAdapter):
    """Cada giro para 'SHORT' graus antes; uma posicao com proa faz o drone assentar nela."""

    def __init__(self):
        super().__init__()
        self.sent = []            # (norte, leste, proa) de cada alvo
        self.turns = []

    def set_yaw(self, degrees, relative=False, clockwise=True):
        signed = degrees if clockwise else -degrees
        self.turns.append(signed)
        short = SHORT if signed > 0 else -SHORT
        self.t.heading = (self.t.heading + signed - short) % 360

    def goto_global(self, lat, lon, alt, heading):
        super().goto_global(lat, lon, alt, heading)
        self.sent.append((*geo.north_east_m(*HOME, lat, lon), heading))


class Now(Context):
    def wait_for(self, predicate, timeout, what):
        self.waited = timeout


def flying():
    adapter = Lagging()
    event = threading.Event()
    vehicle = VehicleFacade(adapter, Limites(10, 100, 3, 600), event, EventLog())
    vehicle.home = HOME
    adapter.t.alt_rel = 5.0
    adapter.t.mode = "GUIDED"
    return adapter, vehicle, Now(vehicle, EventLog(), event, {})


def test_quadrado_com_giros_nao_acumula_o_que_faltou_em_cada_um():
    adapter, _, ctx = flying()
    drone = Drone(ctx)
    for _ in range(4):
        drone.mover(frente_m=5)
        drone.girar(direita_graus=90)
    headings = [round(h) % 360 for _, _, h in adapter.sent]
    assert headings == [0, 90, 180, 270]
    north, east, _ = adapter.sent[-1]
    assert (north, east) == pytest.approx((0.0, 0.0), abs=0.05)       # o quadrado fecha
    assert adapter.turns[1] == pytest.approx(90 + SHORT)              # pede o que faltou


def test_giro_pequeno_contra_o_que_faltou_vai_pelo_lado_curto():
    adapter, _, ctx = flying()
    drone = Drone(ctx)
    drone.girar(direita_graus=90)                                     # le 86, pediu 90
    drone.girar(esquerda_graus=2)                                     # alvo 88
    assert adapter.turns[-1] == pytest.approx(2.0)                    # 2 para a direita, nao 358


def test_mudanca_grande_de_rumo_por_fora_vale_a_leitura():
    adapter, vehicle, ctx = flying()
    Drone(ctx).girar(direita_graus=90)
    assert vehicle.heading() == pytest.approx(90.0)
    adapter.t.heading = 200.0
    assert vehicle.heading() == pytest.approx(200.0)
    adapter.t.heading = 355.0
    vehicle._asked_heading = 5.0                                      # perto, atravessando o norte
    assert vehicle.heading() == pytest.approx(5.0)


def test_velocidade_com_taxa_de_giro_esquece_a_proa_pedida():
    adapter, vehicle, ctx = flying()
    Drone(ctx).girar(direita_graus=90)
    vehicle.velocity(0.0, 0.0, 0.0, yaw_rate_deg=10.0)
    assert vehicle.heading() == pytest.approx(adapter.t.heading)


def profile_with(tmp_path, text):
    path = tmp_path / "p.yaml"
    shutil.copy(PROFILE, path)
    path.write_text(path.read_text() + text)
    return str(path)


def test_tempo_do_rtl_vem_do_perfil(tmp_path):
    assert load_profile(PROFILE).rtl_timeout_s == 230.0
    assert load_profile(profile_with(tmp_path, "rtl: {tempo_limite_s: 600}\n")).rtl_timeout_s == 600
    for bad in ("rtl: {tempo_limite_s: 5}\n", "rtl: {tempo: 100}\n"):
        with pytest.raises(ProfileError):
            load_profile(profile_with(tmp_path, bad))


@pytest.mark.parametrize("seconds", [60.0, 600.0])
def test_o_bloco_rtl_espera_o_tempo_pedido(seconds):
    _, _, ctx = flying()
    ctx.rtl_timeout_s = seconds
    ctx.block_deadline = time.monotonic() + 240.0
    Drone(ctx).rtl()
    assert ctx.waited == seconds
