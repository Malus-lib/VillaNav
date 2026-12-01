# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Vigilancia em voo. Cada condicao precisa persistir um tempo antes de disparar.

Os limiares nao foram calibrados. Os failsafes do ArduPilot continuam sendo a protecao principal.
"""

import glob
import time

from villanav import geo
from villanav.safety import preflight as pf

def board_temperature_c():
    """Maior temperatura das zonas termicas do computador de bordo, ou None."""
    values = []
    for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try:
            with open(path) as fh:
                value = int(fh.read()) / 1000.0
        except (OSError, ValueError):
            continue
        if 0 < value < 150:
            values.append(value)
    return max(values) if values else None


class Watch:
    def __init__(self, adapter, profile, limits, temperature=board_temperature_c):
        self.adapter = adapter
        self.profile = profile
        self.limits = limits
        self.temperature = temperature
        self.tuning = profile.watch_tuning
        # condicao -> segundos de persistencia
        self.hold_s = {name: self.tuning[f"{name}_s"]
                       for name in ("bateria", "gps", "geofence", "temperatura")}
        self.hold_s.update(telemetria=0.0, duracao=0.0)
        self._since = {}
        self._temp = (0.0, None)

    def _conditions(self, t, vehicle):
        found = {}
        profile = self.profile
        if self.adapter.age("GLOBAL_POSITION_INT") > 3.0 or self.adapter.age("HEARTBEAT") > 3.0:
            found["telemetria"] = "telemetria parada"
        minimum = profile.min_cell_flight_v * profile.cells
        if t.voltage is not None and t.voltage < minimum:
            found["bateria"] = f"tensao {t.voltage:.2f} V abaixo de {minimum:.2f} V"
        elif t.remaining_pct is not None and t.remaining_pct < profile.min_remaining_flight_pct:
            found["bateria"] = f"carga restante {t.remaining_pct}%"
        flags = t.ekf_flags
        if t.fix_type is not None and t.fix_type < profile.min_fix:
            found["gps"] = f"GPS sem fix suficiente (tipo {t.fix_type})"
        elif flags is not None and (not flags & pf.EKF_POS_HORIZ_ABS or flags & pf.EKF_CONST_POS):
            found["gps"] = f"EKF sem posicao (flags={flags})"
        if t.alt_rel is not None and t.alt_rel > self.limits.altura_max_m + self.tuning["folga_altura_m"]:
            found["geofence"] = f"altura {t.alt_rel:.1f} m acima do limite"
        if t.lat is not None and vehicle.home is not None:
            distance = geo.distance_m(*vehicle.home, t.lat, t.lon)
            if distance > self.limits.distancia_max_m + self.tuning["folga_distancia_m"]:
                found["geofence"] = f"a {distance:.1f} m do ponto de partida"
        now = time.monotonic()
        if now - self._temp[0] > 2.0:
            self._temp = (now, self.temperature())
        if self._temp[1] is not None and self._temp[1] > profile.max_board_temp_c:
            found["temperatura"] = f"computador de bordo a {self._temp[1]:.0f} C"
        if vehicle.airborne_since is not None \
                and now - vehicle.airborne_since > self.limits.duracao_max_s:
            found["duracao"] = f"duracao maxima de {self.limits.duracao_max_s:g} s"
        return found

    def check(self, vehicle, em_falha):
        """(condicao, descricao, acao) da primeira condicao que persistiu, ou None."""
        now = time.monotonic()
        found = self._conditions(vehicle.telemetry(), vehicle)
        for name in list(self._since):
            if name not in found:
                del self._since[name]
        for name, text in found.items():
            since = self._since.setdefault(name, now)
            if now - since >= self.hold_s[name]:
                return name, text, self.profile.watch.get(name) or em_falha
        return None

