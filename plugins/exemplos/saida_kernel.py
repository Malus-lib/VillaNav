# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""SUGESTAO de driver: rele com 'gpiod' (libgpiod) e servo com o PWM do kernel.

Perfil:
    gpio:
      reles:  {garra: {driver: gpiod, chip: /dev/gpiochip0, linha: 17, ativo_baixo: false}}
      servos: {tampa: {driver: pwm_kernel, pwmchip: 0, canal: 0, pulso_min_us: 1000,
                       pulso_max_us: 2000}}

Rele: 'pip install gpiod'. 'linha' e o numero da linha no gpiochip, nao o pino do conector.
Servo: PWM de hardware em /sys/class/pwm; habilitar o PWM na placa e dar permissao sao
ajustes do sistema, feitos por voce.

NUNCA TESTADO numa placa (so com arquivos e modulos falsos). Limites conhecidos: o 'check'
pode dizer disponivel e o canal falhar (reservado por um driver do sistema); um canal em uso
por outro programa e sobrescrito; o estado do rele depois de liberado depende da placa; o
PWM do servo continua ligado no ultimo angulo.
"""

import os
import time

from villanav.gpio import register_relay, register_servo, reject_unknown

PERIOD_NS = 20_000_000           # 50 Hz, o usual em servos


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _gpiod():
    try:
        import gpiod
        import gpiod.line
    except ImportError as exc:
        raise RuntimeError("biblioteca ausente: pip install gpiod") from exc
    return gpiod


@register_relay("gpiod")
class GpiodRelay:
    def __init__(self, options):
        reject_unknown(options, {"chip", "linha", "ativo_baixo"})
        self.chip = options.get("chip", "/dev/gpiochip0")
        self.line = options.get("linha")
        self.active_low = options.get("ativo_baixo", False)
        if not _whole(self.line) or not isinstance(self.chip, str) \
                or not isinstance(self.active_low, bool):
            raise ValueError("precisa de 'linha' (inteiro); 'ativo_baixo' e true ou false")
        self._request = None

    def check(self):
        gpiod = _gpiod()
        if not os.access(self.chip, os.R_OK | os.W_OK):
            raise RuntimeError(f"{self.chip} nao existe ou sem permissao")
        with gpiod.Chip(self.chip) as chip:
            if self.line >= chip.get_info().num_lines:
                raise RuntimeError(f"linha {self.line} nao existe em {self.chip}")
            info = chip.get_line_info(self.line)
            if info.used:
                raise RuntimeError(f"linha {self.line} em uso por '{info.consumer}'")

    def set(self, on):
        gpiod = _gpiod()
        value = gpiod.line.Value.ACTIVE if on else gpiod.line.Value.INACTIVE
        if self._request is not None:
            self._request.set_value(self.line, value)
            return
        settings = gpiod.LineSettings(direction=gpiod.line.Direction.OUTPUT,
                                      active_low=self.active_low, output_value=value)
        self._request = gpiod.request_lines(self.chip, consumer="villanav",
                                            config={self.line: settings})

    def close(self):
        if self._request is not None:
            self._request.release()
            self._request = None


def _read(path):
    with open(path) as fh:
        return fh.read().strip()


def _write(path, value):
    with open(path, "w") as fh:
        fh.write(str(value))


@register_servo("pwm_kernel")
class KernelPwmServo:
    def __init__(self, options):
        reject_unknown(options, {"pwmchip", "canal", "pulso_min_us", "pulso_max_us",
                                 "angulo_max_graus", "raiz"})
        chip = options.get("pwmchip", 0)
        self.channel = options.get("canal")
        self.low = options.get("pulso_min_us", 1000)
        self.high = options.get("pulso_max_us", 2000)
        self.max_angle = options["angulo_max_graus"]
        if not _whole(self.channel) or not _whole(chip) \
                or not all(isinstance(v, (int, float)) for v in (self.low, self.high)) \
                or not 0 < self.low < self.high < PERIOD_NS / 1000:
            raise ValueError("precisa de 'canal' (inteiro) e de "
                             "0 < pulso_min_us < pulso_max_us < 20000")
        # 'raiz' so existe para testar com arquivos falsos
        self.base = os.path.join(options.get("raiz", "/sys/class/pwm"), f"pwmchip{chip}")
        self.path = os.path.join(self.base, f"pwm{self.channel}")

    def check(self):
        if not os.path.isdir(self.base):
            raise RuntimeError(f"{self.base} nao existe: PWM nao habilitado nesta placa")
        if self.channel >= int(_read(os.path.join(self.base, "npwm"))):
            raise RuntimeError(f"canal {self.channel} nao existe em {self.base}")
        exported = os.path.isdir(self.path)
        needed = os.path.join(self.path, "duty_cycle") if exported \
            else os.path.join(self.base, "export")
        if not os.access(needed, os.W_OK):
            raise RuntimeError(f"sem permissao de escrita em {needed}")
        if exported:
            return ("canal ja em uso: outro programa ou sobra de uma missao anterior; "
                    "sera sobrescrito")
        return None

    def set(self, angle):
        duty = int(round((self.low + (self.high - self.low) * angle / self.max_angle) * 1000))
        if not os.path.isdir(self.path):
            _write(os.path.join(self.base, "export"), self.channel)
        # as permissoes do canal recem-criado podem demorar a aparecer
        end = time.monotonic() + 1.0
        while not os.access(os.path.join(self.path, "duty_cycle"), os.W_OK) \
                and time.monotonic() < end:
            time.sleep(0.02)
        if _read(os.path.join(self.path, "period")) != str(PERIOD_NS):
            _write(os.path.join(self.path, "period"), PERIOD_NS)
        _write(os.path.join(self.path, "duty_cycle"), duty)
        _write(os.path.join(self.path, "enable"), 1)

    def close(self):
        pass                     # o PWM fica como esta
