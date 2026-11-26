# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo de sensor + bloco: a temperatura do proprio computador de bordo.

Na rotina:  exige={"temperatura_placa"}  e  graus = drone.ler_temperatura()
Troque measure() pela leitura do seu sensor (I2C, SPI, UART, USB).
"""

from villanav.blocks.base import Block, BlockError, register
from villanav.safety.watch import board_temperature_c
from villanav.sensors import Sensor, register_sensor


class BoardTemperature(Sensor):
    def measure(self):
        value = board_temperature_c()
        if value is None:
            raise OSError("sem sensor de temperatura")
        return value


register_sensor("temperatura_placa", BoardTemperature)


@register
class ReadTemperature(Block):
    name = "ler_temperatura"
    requires = frozenset({"temperatura_placa"})

    def run(self, p, ctx):
        sensor = ctx.services.get("temperatura_placa")
        if sensor is None or "simulacao" in ctx.services:
            if "simulacao" in ctx.services:
                return 25.0
            raise BlockError("declare exige={'temperatura_placa'}")
        reading = sensor.read()
        ctx.log.event(f"temperatura da placa: {reading.value:.0f} C")
        return reading.value
