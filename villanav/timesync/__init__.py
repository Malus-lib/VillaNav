# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Alinhamento entre o relogio do computador de bordo e o da Pixhawk (RF24).

Cada mensagem traz time_boot_ms (relogio da Pixhawk) e chega num instante monotonico local.
A diferenca observada e (deslocamento + atraso do enlace); a menor diferenca recente e a
melhor estimativa. O atraso minimo do enlace permanece como erro: nao e eliminado.
"""

from collections import deque


class ClockSync:
    def __init__(self, window=200):
        self._samples = deque(maxlen=window)

    def add(self, boot_ms, local_t):
        sample = local_t - boot_ms / 1000.0
        if self._samples and abs(sample - min(self._samples)) > 30.0:
            self._samples.clear()          # a Pixhawk reiniciou
        self._samples.append(sample)

    @property
    def ready(self):
        return len(self._samples) >= 5

    def to_local(self, boot_ms):
        return boot_ms / 1000.0 + min(self._samples)

    def to_boot_s(self, local_t):
        return local_t - min(self._samples)
