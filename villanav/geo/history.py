# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Historico de posicao e atitude, interpolado no instante da imagem (RF24)."""

import bisect
from collections import deque


def _angle(a, b, f):
    return (a + ((b - a + 180.0) % 360.0 - 180.0) * f) % 360.0


class Series:
    def __init__(self, angles=(), maxlen=3000):
        self.angles = set(angles)
        self._data = deque(maxlen=maxlen)

    def add(self, t, **values):
        if self._data and t <= self._data[-1][0]:
            return
        self._data.append((t, values))

    def at(self, t, max_gap=0.5):
        """Valores no instante t, ou None se nao houver amostras proximas o bastante."""
        data = list(self._data)
        if not data:
            return None
        i = bisect.bisect_left([d[0] for d in data], t)
        if i == 0 or i == len(data):
            edge = data[0] if i == 0 else data[-1]
            return dict(edge[1]) if abs(edge[0] - t) <= max_gap else None
        (t0, a), (t1, b) = data[i - 1], data[i]
        if t1 - t0 > 2 * max_gap:
            return None
        f = (t - t0) / (t1 - t0)
        return {k: _angle(a[k], b[k], f) if k in self.angles else a[k] + (b[k] - a[k]) * f
                for k in a}


class PoseHistory:
    def __init__(self):
        self.position = Series()
        self.attitude = Series(angles=("roll", "pitch", "yaw"))

    def at(self, t, max_gap=0.5):
        position = self.position.at(t, max_gap)
        attitude = self.attitude.at(t, max_gap)
        if position is None or attitude is None:
            return None
        attitude = {k: (v + 180.0) % 360.0 - 180.0 if k != "yaw" else v
                    for k, v in attitude.items()}
        return {**position, **attitude}
