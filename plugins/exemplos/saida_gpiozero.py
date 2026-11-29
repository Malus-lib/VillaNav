# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""SUGESTAO de driver para Raspberry Pi: rele e servo com a biblioteca 'gpiozero'.

Perfil ('pino' e a numeracao BCM, a do 'GPIO17', nao a posicao no conector):
    gpio:
      reles:  {garra: {driver: gpiozero, pino: 17, ativo_baixo: false}}
      servos: {tampa: {driver: gpiozero, pino: 18, pulso_min_us: 1000, pulso_max_us: 2000}}

Instalacao: 'pip install gpiozero' (BSD-3-Clause) e o 'lgpio' pelo sistema
('sudo apt install python3-lgpio', com o venv criado com '--system-site-packages').

NUNCA TESTADO numa placa (so com os pinos de mentira do proprio gpiozero). Limites: o
'check' nao consegue conferir um pino sem aciona-lo; o PWM do servo e gerado por software e
pode tremer; ao encerrar o programa os pinos sao liberados e o servo para de receber sinal.
"""

from villanav.gpio import register_relay, register_servo, reject_unknown

NOTE = "gpiozero: o pino so e conferido quando for acionado"


def _gpiozero():
    try:
        import gpiozero
    except ImportError as exc:
        raise RuntimeError("biblioteca ausente: pip install gpiozero (e lgpio pelo sistema)") from exc
    return gpiozero


def _pin(options):
    pin = options.get("pino")
    if isinstance(pin, bool) or not isinstance(pin, int) or pin < 0:
        raise ValueError("precisa de 'pino' (numero BCM)")
    return pin


@register_relay("gpiozero")
class GpiozeroRelay:
    def __init__(self, options):
        reject_unknown(options, {"pino", "ativo_baixo"})
        self.pin = _pin(options)
        self.active_low = options.get("ativo_baixo", False)
        if not isinstance(self.active_low, bool):
            raise ValueError("'ativo_baixo' e true ou false")
        self._device = None

    def check(self):
        _gpiozero()
        return NOTE

    def set(self, on):
        if self._device is None:         # criar o objeto ja aciona: so aqui
            self._device = _gpiozero().OutputDevice(self.pin, active_high=not self.active_low,
                                                    initial_value=on)
        self._device.value = on

    def close(self):
        if self._device is not None:
            self._device.close()
            self._device = None


@register_servo("gpiozero")
class GpiozeroServo:
    def __init__(self, options):
        reject_unknown(options, {"pino", "pulso_min_us", "pulso_max_us", "angulo_max_graus"})
        self.pin = _pin(options)
        self.low = options.get("pulso_min_us", 1000)
        self.high = options.get("pulso_max_us", 2000)
        self.max_angle = options["angulo_max_graus"]
        if not all(isinstance(v, (int, float)) for v in (self.low, self.high)) \
                or not 0 < self.low < self.high < 20000:
            raise ValueError("precisa de 0 < pulso_min_us < pulso_max_us < 20000")
        self._device = None

    def check(self):
        _gpiozero()
        return NOTE

    def set(self, angle):
        if self._device is None:
            self._device = _gpiozero().AngularServo(
                self.pin, initial_angle=None, min_angle=0, max_angle=self.max_angle,
                min_pulse_width=self.low / 1e6, max_pulse_width=self.high / 1e6)
        self._device.angle = angle

    def close(self):
        if self._device is not None:
            self._device.close()
            self._device = None
