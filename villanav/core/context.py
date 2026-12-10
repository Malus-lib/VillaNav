# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Contexto dos blocos e fachada restrita do veiculo, onde os limites sao impostos."""

import math
import threading
import time

from villanav import geo
from villanav.blocks.base import Aborted, BlockError, LimitExceeded
from villanav.flight.adapter import MotionInhibited
from villanav.safety.profile import DEFAULT_ARRIVAL, DEFAULT_RTL_TIMEOUT_S

# Ate 15 graus entre o rumo pedido e o medido, o drone ainda esta terminando o giro: os calculos
# usam o pedido. Acima disso, algo mais girou o drone, e vale o medido.
HEADING_KEEP_DEG = 15.0
# Mesma ideia para a posicao. O drone nunca para exatamente no alvo; se esta perto, o proximo
# movimento conta a partir do alvo, para o erro nao se acumular. Se esta longe, algo o tirou do
# lugar, e conta a partir de onde esta.
TARGET_KEEP_M = 2.0
TARGET_KEEP_ALT_M = 1.5


class VehicleFacade:
    """O que um bloco pode pedir ao veiculo. Cada chamada confere os limites."""

    def __init__(self, adapter, limits, abort_event, log):
        self._adapter = adapter
        self.limits = limits
        self._abort = abort_event
        self._log = log
        self.lock = threading.RLock()   # o supervisor usa para encerrar a rotina
        self.home = None
        self.arm_attempted = False
        self.airborne_since = None
        self.pre_arm = None             # funcao que repete o preflight logo antes de armar
        self._asked_heading = None      # proa pedida pelo ultimo giro ou movimento
        self._last_target = None        # (lat, lon, alt) do ultimo goto

    def telemetry(self):
        return self._adapter.telemetry()

    def _check_abort(self):
        if self._abort.is_set():
            raise Aborted()

    def _call(self, method, *args):
        with self.lock:
            self._check_abort()
            try:
                return method(*args)
            except MotionInhibited:
                raise Aborted() from None

    def offset_from_home(self, lat=None, lon=None):
        """(norte, leste) em metros a partir do home."""
        if lat is None:
            t = self.telemetry()
            lat, lon = t.lat, t.lon
        if lat is None or self.home is None:
            raise BlockError("sem posicao")
        return geo.north_east_m(self.home[0], self.home[1], lat, lon)

    def check_target(self, lat, lon, alt_m):
        """Levanta se o alvo passa dos limites da rotina."""
        if not all(math.isfinite(v) for v in (lat, lon, alt_m)):
            raise BlockError("alvo invalido")
        if alt_m > self.limits.altura_max_m + 0.01:
            raise LimitExceeded(f"altura {alt_m:.1f} m acima do limite "
                                f"{self.limits.altura_max_m:g} m")
        if alt_m < 0.8:
            raise LimitExceeded(f"altura alvo {alt_m:.1f} m abaixo de 0,8 m; use pousar()")
        distance = math.hypot(*self.offset_from_home(lat, lon))
        if distance > self.limits.distancia_max_m + 0.01:
            raise LimitExceeded(f"alvo a {distance:.1f} m do ponto de partida; limite "
                                f"{self.limits.distancia_max_m:g} m")

    def check_speed(self, speed_ms):
        if not math.isfinite(speed_ms) or speed_ms <= 0 \
                or speed_ms > self.limits.velocidade_max_ms + 0.01:
            raise LimitExceeded(f"velocidade {speed_ms} m/s fora do limite "
                                f"(0, {self.limits.velocidade_max_ms:g}]")

    def takeoff(self, alt_m):
        """Arma (uma unica vez por execucao) e decola em seguida."""
        if not 0.8 <= alt_m <= self.limits.altura_max_m + 0.01:
            raise LimitExceeded(f"altura de decolagem {alt_m} m fora de 0,8 a "
                                f"{self.limits.altura_max_m:g} m")
        if self.arm_attempted:
            raise BlockError("so uma decolagem por execucao (o VillaNav nunca rearma)")
        self._call(self._adapter.set_mode, "GUIDED")
        t = self.telemetry()
        if t.lat is None or t.armed is not False:
            raise BlockError("veiculo sem posicao ou nao desarmado antes da decolagem")
        self.home = (t.lat, t.lon)
        if self.pre_arm:
            self.pre_arm()
        with self.lock:
            self._check_abort()
            self.arm_attempted = True
        self._call(self._adapter.arm)
        self.airborne_since = time.monotonic()
        self._asked_heading = None
        self._last_target = None
        self._call(self._adapter.takeoff, alt_m)

    def heading(self):
        """Proa a usar em movimentos e giros: a pedida, e nao a lida, enquanto as duas forem
        proximas. O giro e dado por concluido antes de assentar; usar a leitura somaria o que
        faltou a cada giro. None sem telemetria."""
        actual = self.telemetry().heading
        if actual is None:
            return None
        asked = self._asked_heading
        if asked is None or abs(geo.wrap_deg(asked - actual)) > HEADING_KEEP_DEG:
            return actual
        return asked

    def start_point(self):
        """(lat, lon, alt) de onde um movimento relativo parte: o ultimo alvo, enquanto o drone
        estiver perto dele, ou a posicao lida. None sem telemetria."""
        t = self.telemetry()
        if t.lat is None or t.alt_rel is None:
            return None
        target = self._last_target
        if target is not None \
                and geo.distance_m(t.lat, t.lon, target[0], target[1]) <= TARGET_KEEP_M \
                and abs(t.alt_rel - target[2]) <= TARGET_KEEP_ALT_M:
            return target
        return (t.lat, t.lon, t.alt_rel)

    def goto(self, lat, lon, alt_m):
        """Vai ao ponto mantendo o nariz onde esta; so set_yaw (girar) muda a proa."""
        self.check_target(lat, lon, alt_m)
        heading = self.heading()
        if heading is None:
            raise BlockError("sem proa")
        self._call(self._adapter.goto_global, lat, lon, alt_m, heading)
        self._asked_heading = heading
        self._last_target = (lat, lon, alt_m)

    def velocity(self, forward=0.0, right=0.0, down=0.0, yaw_rate_deg=0.0):
        """Velocidade no referencial do drone; reenviar a cada menos de 1 s."""
        speed = math.sqrt(forward ** 2 + right ** 2 + down ** 2)
        if speed > 0:
            self.check_speed(speed)
        t = self.telemetry()
        if t.alt_rel is None or t.heading is None:
            raise BlockError("sem telemetria para comandar velocidade")
        # nao empurrar para fora dos limites
        if down < 0 and t.alt_rel >= self.limits.altura_max_m:
            raise LimitExceeded("no teto de altura da rotina")
        if down > 0 and t.alt_rel <= 0.8:
            raise LimitExceeded("altura minima de 0,8 m; use pousar()")
        north, east = self.offset_from_home(t.lat, t.lon)
        v_north, v_east = geo.body_to_north_east(forward, right, t.heading)
        if math.hypot(north, east) >= self.limits.distancia_max_m \
                and north * v_north + east * v_east > 0:
            raise LimitExceeded("no limite de distancia da rotina")
        self._call(self._adapter.velocity_body, forward, right, down, yaw_rate_deg)
        self._last_target = None            # andou por velocidade: o alvo antigo nao vale
        if yaw_rate_deg:
            self._asked_heading = None

    def set_speed(self, speed_ms):
        self.check_speed(speed_ms)
        self._call(self._adapter.set_speed, speed_ms)

    def set_yaw(self, degrees, relative=True, clockwise=True):
        actual = self.telemetry().heading
        self._call(self._adapter.set_yaw, degrees, relative, clockwise)
        if not relative:
            self._asked_heading = degrees % 360
        elif actual is not None:
            self._asked_heading = (actual + (degrees if clockwise else -degrees)) % 360

    def hold(self):
        self._last_target = None
        self._call(self._adapter.hold)

    def land(self):
        self._asked_heading = self._last_target = None
        self._call(self._adapter.land)

    def rtl(self):
        self._asked_heading = self._last_target = None
        self._call(self._adapter.rtl)

    def recent_statustext(self, seconds=3.0):
        return self._adapter.recent_statustext(seconds)


class Context:
    def __init__(self, vehicle, log, abort_event, services=None):
        self.vehicle = vehicle
        self.log = log
        self._abort = abort_event
        self.services = services or {}      # camera, detector etc.
        self.block_name = None
        self.block_deadline = None          # lido pelo supervisor
        self.outer_deadline = None          # prazo do bloco que chamou o atual, se houver
        self.arrival = dict(DEFAULT_ARRIVAL)
        self.rtl_timeout_s = DEFAULT_RTL_TIMEOUT_S

    def allow(self, seconds):
        """Garante ao bloco atual pelo menos 'seconds' a partir de agora (movimentos longos).
        Nunca encurta o prazo, nem passa do prazo do bloco que o chamou."""
        if self.block_deadline is None:
            return
        wanted = time.monotonic() + seconds
        if self.outer_deadline is not None:
            wanted = min(wanted, self.outer_deadline)
        self.block_deadline = max(self.block_deadline, wanted)

    @property
    def cancelled(self):
        return self._abort.is_set()

    def check(self):
        if self.cancelled:
            raise Aborted()
        if self.vehicle is not None:
            self.vehicle._adapter.check_authority()

    def sleep(self, seconds):
        end = time.monotonic() + seconds
        while True:
            self.check()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.05, left))

    def wait_for(self, predicate, timeout, what):
        """Espera predicate(telemetria); tempo esgotado vira BlockError."""
        end = time.monotonic() + timeout
        while True:
            self.check()
            if predicate(self.vehicle.telemetry()):
                return
            if time.monotonic() >= end:
                raise BlockError(f"tempo esgotado ({timeout:.0f} s): {what}")
            time.sleep(0.1)
