# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Drone simulado em memoria para 'run --dry-run --simular': os alvos sao alcancados na hora.

Serve para exercitar a logica e os limites da rotina. Nao simula fisica.
"""

import threading

from villanav import geo
from villanav.blocks.base import BlockError
from villanav.core.context import Context, VehicleFacade
from villanav.core.drone import Drone
from villanav.core.log import EventLog
from villanav.flight.pymavlink_adapter import LANDED_ON_GROUND, Telemetry

HOME = (-22.0, -47.9)


class SimAdapter:
    def __init__(self):
        self.t = Telemetry(mode="STABILIZE", armed=False, lat=HOME[0], lon=HOME[1],
                           alt_rel=0.0, vn=0.0, ve=0.0, vd=0.0, heading=0.0, yaw=0.0,
                           roll=0.0, pitch=0.0, voltage=12.6, landed_state=LANDED_ON_GROUND)
        self.motion_inhibited = False
        self.trace = []

    def telemetry(self):
        return Telemetry(**vars(self.t))

    def check_authority(self):
        pass

    def recent_statustext(self, seconds=3.0):
        return []

    def set_mode(self, name, timeout=5.0):
        self.t.mode = name

    def arm(self):
        self.t.armed = True
        self.trace.append("armar")

    def takeoff(self, alt):
        self.t.alt_rel, self.t.landed_state = alt, 2
        self.trace.append(f"decolar {alt:g} m")

    def goto_global(self, lat, lon, alt, heading):
        self.t.lat, self.t.lon, self.t.alt_rel = lat, lon, alt
        north, east = geo.north_east_m(*HOME, lat, lon)
        self.trace.append(f"ir para norte={north:.1f} leste={east:.1f} altura={alt:.1f}")

    def velocity_body(self, forward, right, down, yaw_rate_deg=0.0):
        north, east = geo.body_to_north_east(forward, right, self.t.heading)
        self.t.lat, self.t.lon = geo.offset_latlon(self.t.lat, self.t.lon, north * 0.2,
                                                   east * 0.2)
        self.t.alt_rel -= down * 0.2

    def set_yaw(self, degrees, relative=False, clockwise=True):
        delta = degrees if clockwise else -degrees
        self.t.heading = (self.t.heading + delta if relative else degrees) % 360
        self.trace.append(f"girar para {self.t.heading:.0f}")

    def set_speed(self, speed):
        pass

    def hold(self):
        self.trace.append("pairar")

    def _down(self, mode):
        self.t.mode, self.t.alt_rel, self.t.armed = mode, 0.0, False
        self.t.landed_state = LANDED_ON_GROUND
        self.trace.append(mode)

    def land(self, timeout=5.0):
        self._down("LAND")

    def rtl(self, timeout=5.0):
        self.t.lat, self.t.lon = HOME
        self._down("RTL")


class SimContext(Context):
    """Nao espera de verdade: o tempo e instantaneo."""

    def sleep(self, seconds):
        self.check()

    def wait_for(self, predicate, timeout, what):
        self.check()
        if not predicate(self.vehicle.telemetry()):
            raise BlockError(f"no simulador a condicao nao foi atendida: {what}")


class _TraceLog(EventLog):
    """Poe as mensagens ao operador na lista de acoes, na ordem em que acontecem."""

    def __init__(self, log, trace):
        super().__init__()
        self._log, self._trace = log, trace

    def write(self, kind, **data):
        if kind == "event":
            self._trace.append(f"msg: {data['message']}")
        return self._log.write(kind, **data)


def simulate(loaded, log, services=None):
    """Executa a rotina no drone simulado; devolve a lista de acoes e mensagens."""
    adapter = SimAdapter()
    log = _TraceLog(log, adapter.trace)
    event = threading.Event()
    vehicle = VehicleFacade(adapter, loaded.header.limites, event, log)
    context = SimContext(vehicle, log, event, services)
    loaded.run(Drone(context))
    if adapter.t.armed:
        adapter.trace.append("(a rotina terminou no ar: o executor pousaria)")
    return adapter.trace
