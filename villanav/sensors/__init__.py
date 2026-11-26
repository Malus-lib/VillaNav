# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Sensores ligados ao computador de bordo (RF13, RF15): so carga util e registro de dados.

Eles NAO sao criticos para o voo: latencia alta e sem garantia de tempo real. Nunca alimentam
estabilizacao nem failsafe. Sensores criticos (rangefinder, fluxo optico, GPS) vao na Pixhawk.
"""

import time
from dataclasses import dataclass

from villanav.core.capabilities import capability

WARNING = "sensor do computador de bordo: NAO e critico para o voo"


@dataclass
class Reading:
    value: object
    t: float               # time.monotonic() da leitura


class Sensor:
    """Herde e implemente start(), measure() e stop()."""

    def start(self):
        pass

    def measure(self):
        raise NotImplementedError

    def stop(self):
        pass

    def read(self):
        return Reading(self.measure(), time.monotonic())

    def close(self):
        self.stop()


def register_sensor(name, cls):
    """Torna o sensor uma capacidade: a rotina declara exige={name} e um bloco o le em
    ctx.services[name].read()."""
    @capability(name)
    def factory(profile, header, log, run_dir):
        sensor = cls()
        sensor.start()
        log.event(f"{name}: {WARNING}")

        def check(report):
            try:
                reading = sensor.read()
            except Exception as exc:
                report.add("Capacidades", name, False, f"{type(exc).__name__}: {exc}")
                return
            report.add("Capacidades", name, False, f"leu {reading.value!r}; {WARNING}",
                       warn_only=True)

        return sensor, check

    return cls
