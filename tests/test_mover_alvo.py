# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""O 'mover' parte do alvo anterior, e nao de onde o drone parou (sem voo)."""

import pytest

from tests.test_giro import Lagging, flying
from villanav import geo
from villanav.core.drone import Drone
from villanav.core.sim import HOME

SHORT_M = 0.3                     # o drone "chega" um pouco antes do alvo


class Short(Lagging):
    """Para 'SHORT_M' antes de cada alvo de posicao; os giros param 4 graus antes."""

    def goto_global(self, lat, lon, alt, heading):
        here = geo.north_east_m(*HOME, self.t.lat, self.t.lon)
        there = geo.north_east_m(*HOME, lat, lon)
        dn, de = there[0] - here[0], there[1] - here[1]
        scale = max(0.0, 1 - SHORT_M / max(1e-9, (dn ** 2 + de ** 2) ** 0.5))
        super().goto_global(lat, lon, alt, heading)
        self.t.lat, self.t.lon = geo.offset_latlon(*HOME, here[0] + dn * scale,
                                                   here[1] + de * scale)


def short_flying():
    adapter, vehicle, ctx = flying()
    short = Short()
    short.t = adapter.t
    vehicle._adapter = short
    return short, vehicle, ctx


def test_quadrado_fecha_mesmo_parando_antes_de_cada_alvo():
    adapter, _, ctx = short_flying()
    drone = Drone(ctx)
    for _ in range(4):
        drone.mover(frente_m=5)
        drone.girar(direita_graus=90)
    corners = [(round(n, 2), round(e, 2)) for n, e, _ in adapter.sent]
    assert corners == [(5.0, 0.0), (5.0, 5.0), (0.0, 5.0), (0.0, 0.0)]


def test_longe_do_alvo_parte_da_posicao_atual():
    adapter, vehicle, ctx = short_flying()
    drone = Drone(ctx)
    drone.mover(frente_m=5)
    adapter.t.lat, adapter.t.lon = geo.offset_latlon(*HOME, 5.0, 3.0)    # empurrado 3 m
    drone.mover(frente_m=5)
    north, east, _ = adapter.sent[-1]
    assert (north, east) == pytest.approx((10.0, 3.0), abs=0.01)


def test_altura_tambem_parte_do_alvo_anterior():
    adapter, vehicle, ctx = short_flying()
    drone = Drone(ctx)
    drone.mover(cima_m=1)
    adapter.t.alt_rel -= 0.3                                             # chegou 0,3 m abaixo
    drone.mover(cima_m=1)
    assert vehicle._last_target[2] == pytest.approx(7.0)


@pytest.mark.parametrize("reset", ["velocidade", "pairar"])
def test_velocidade_e_pairar_esquecem_o_alvo(reset):
    adapter, vehicle, ctx = short_flying()
    drone = Drone(ctx)
    drone.mover(frente_m=5)
    if reset == "velocidade":
        vehicle.velocity(0.1, 0.0, 0.0)
    else:
        drone.pairar()
    here = geo.north_east_m(*HOME, adapter.t.lat, adapter.t.lon)
    drone.mover(frente_m=5)
    north, _, _ = adapter.sent[-1]
    assert north == pytest.approx(here[0] + 5.0, abs=0.01)
