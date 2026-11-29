# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rele e servo ligados aos pinos do computador de bordo (capacidade 'gpio').

Rele: libgpiod (pacote 'gpiod'), em qualquer Linux com /dev/gpiochipN.
Servo: PWM de hardware do kernel, em /sys/class/pwm. Habilitar o PWM na placa e dar
permissao sao ajustes do sistema, feitos por voce.

A checagem so le: nada e acionado antes de a rotina mandar. Se o perfil declarar um estado
final ('ao_terminar'), ele e aplicado quando a rotina CONCLUI; ao abortar, falhar ou o piloto
assumir, o VillaNav nao aciona nada. NAO TESTADO em hardware: nenhum sinal eletrico foi
medido; o estado dos pinos depois que o programa encerra depende da placa (VERIFICAR).
A alimentacao de reles e servos e responsabilidade de quem monta.
"""

import os
import time

from villanav.core.capabilities import capability

PWM_ROOT = "/sys/class/pwm"
PERIOD_NS = 20_000_000           # 50 Hz, o usual em servos
WARNING = "saida do computador de bordo: NAO e critica para o voo"

RELAY_KEYS = {"chip", "linha", "ativo_baixo", "ao_terminar"}
SERVO_KEYS = {"pwmchip", "canal", "pulso_min_us", "pulso_max_us", "angulo_max_graus",
              "ao_terminar_graus"}


class GpioError(RuntimeError):
    pass


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def validate_config(section):
    """Confere a secao 'gpio' do perfil e preenche os padroes."""
    if not isinstance(section, dict) or set(section) - {"reles", "servos"}:
        raise ValueError("'gpio' aceita apenas 'reles' e 'servos'")
    result = {"reles": {}, "servos": {}}
    for kind, allowed in (("reles", RELAY_KEYS), ("servos", SERVO_KEYS)):
        outputs = section.get(kind) or {}
        if not isinstance(outputs, dict):
            raise ValueError(f"'gpio.{kind}' deve ser um grupo de nomes")
        for name, item in outputs.items():
            where = f"gpio.{kind}.{name}"
            if not isinstance(item, dict) or set(item) - allowed:
                raise ValueError(f"'{where}' aceita apenas: {', '.join(sorted(allowed))}")
            result[kind][str(name)] = dict(item)
    for name, item in result["reles"].items():
        item.setdefault("chip", "/dev/gpiochip0")
        item.setdefault("ativo_baixo", False)
        if not _whole(item.get("linha")) or not isinstance(item["chip"], str) \
                or not isinstance(item["ativo_baixo"], bool):
            raise ValueError(f"'gpio.reles.{name}' precisa de 'linha' (inteiro); 'ativo_baixo' "
                             "e true ou false")
        if item.get("ao_terminar") not in (None, "ligado", "desligado"):
            raise ValueError(f"'gpio.reles.{name}.ao_terminar' e 'ligado' ou 'desligado'")
    for name, item in result["servos"].items():
        item.setdefault("pwmchip", 0)
        item.setdefault("pulso_min_us", 1000)
        item.setdefault("pulso_max_us", 2000)
        item.setdefault("angulo_max_graus", 180)
        numbers = [item["pulso_min_us"], item["pulso_max_us"], item["angulo_max_graus"]]
        if not _whole(item.get("canal")) or not _whole(item["pwmchip"]) \
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in numbers) \
                or not 0 < item["pulso_min_us"] < item["pulso_max_us"] < PERIOD_NS / 1000 \
                or not item["angulo_max_graus"] > 0:
            raise ValueError(f"'gpio.servos.{name}' precisa de 'canal' (inteiro) e de "
                             "0 < pulso_min_us < pulso_max_us < 20000")
        final = item.get("ao_terminar_graus")
        if final is not None and (isinstance(final, bool) or not isinstance(final, (int, float))
                                  or not 0 <= final <= item["angulo_max_graus"]):
            raise ValueError(f"'gpio.servos.{name}.ao_terminar_graus' fora de 0 a "
                             "angulo_max_graus")
    return result


def pulse_ns(item, angle):
    if not 0 <= angle <= item["angulo_max_graus"]:
        raise GpioError(f"angulo {angle:g} fora de 0 a {item['angulo_max_graus']:g} graus")
    span = item["pulso_max_us"] - item["pulso_min_us"]
    return int(round((item["pulso_min_us"] + span * angle / item["angulo_max_graus"]) * 1000))


def find(config, kind, name):
    """Saida declarada no perfil, ou erro com os nomes que existem."""
    outputs = (config or {}).get(kind) or {}
    if name not in outputs:
        raise GpioError(f"'{name}' nao esta em 'gpio.{kind}' no perfil "
                        f"(ha: {', '.join(sorted(outputs)) or 'nenhum'})")
    return outputs[name]


def _gpiod():
    try:
        import gpiod
        import gpiod.line
    except ImportError as exc:
        raise GpioError("biblioteca gpiod ausente: pip install villanav[gpio]") from exc
    return gpiod


def _read(path):
    with open(path) as fh:
        return fh.read().strip()


def _write(path, value):
    with open(path, "w") as fh:
        fh.write(str(value))


class Outputs:
    def __init__(self, config):
        self.config = config
        self._relays = {}                # nome -> (pedido ao gpiod, linha)

    # -- checagem: so leitura ------------------------------------------------------

    def check_relay(self, name):
        item = find(self.config, "reles", name)
        gpiod = _gpiod()
        if not os.access(item["chip"], os.R_OK | os.W_OK):
            raise GpioError(f"{item['chip']} nao existe ou sem permissao")
        with gpiod.Chip(item["chip"]) as chip:
            if item["linha"] >= chip.get_info().num_lines:
                raise GpioError(f"linha {item['linha']} nao existe em {item['chip']}")
            info = chip.get_line_info(item["linha"])
            if info.used:
                raise GpioError(f"linha {item['linha']} em uso por '{info.consumer}'")

    def check_servo(self, name):
        """Devolve um aviso (texto) se o canal ja estiver exportado, senao None."""
        item = find(self.config, "servos", name)
        base = os.path.join(PWM_ROOT, f"pwmchip{item['pwmchip']}")
        if not os.path.isdir(base):
            raise GpioError(f"{base} nao existe: PWM nao habilitado nesta placa")
        if item["canal"] >= int(_read(os.path.join(base, "npwm"))):
            raise GpioError(f"canal {item['canal']} nao existe em {base}")
        channel = os.path.join(base, f"pwm{item['canal']}")
        needed = os.path.join(channel, "duty_cycle") if os.path.isdir(channel) \
            else os.path.join(base, "export")
        if not os.access(needed, os.W_OK):
            raise GpioError(f"sem permissao de escrita em {needed}")
        if os.path.isdir(channel):
            return ("canal ja em uso: outro programa ou sobra de uma missao anterior; "
                    "sera sobrescrito")
        return None

    # -- acionamento ---------------------------------------------------------------

    def set_relay(self, name, on):
        item = find(self.config, "reles", name)
        gpiod = _gpiod()
        value = gpiod.line.Value.ACTIVE if on else gpiod.line.Value.INACTIVE
        try:
            if name in self._relays:
                self._relays[name].set_value(item["linha"], value)
                return
            settings = gpiod.LineSettings(direction=gpiod.line.Direction.OUTPUT,
                                          active_low=item["ativo_baixo"], output_value=value)
            self._relays[name] = gpiod.request_lines(
                item["chip"], consumer="villanav", config={item["linha"]: settings})
        except OSError as exc:
            raise GpioError(f"rele '{name}': {exc}") from exc

    def set_servo(self, name, angle):
        item = find(self.config, "servos", name)
        duty = pulse_ns(item, angle)
        base = os.path.join(PWM_ROOT, f"pwmchip{item['pwmchip']}")
        channel = os.path.join(base, f"pwm{item['canal']}")
        try:
            if not os.path.isdir(channel):
                _write(os.path.join(base, "export"), item["canal"])
            # as permissoes do canal recem-criado podem demorar a aparecer
            end = time.monotonic() + 1.0
            while not os.access(os.path.join(channel, "duty_cycle"), os.W_OK) \
                    and time.monotonic() < end:
                time.sleep(0.02)
            if _read(os.path.join(channel, "period")) != str(PERIOD_NS):
                _write(os.path.join(channel, "period"), PERIOD_NS)
            _write(os.path.join(channel, "duty_cycle"), duty)
            _write(os.path.join(channel, "enable"), 1)
        except OSError as exc:
            raise GpioError(f"servo '{name}': {exc}") from exc

    def finish(self, log):
        """Estados finais do perfil. So para rotina concluida; uma falha vira aviso no log."""
        actions = [(f"rele '{n}' {i['ao_terminar']}", self.set_relay, n,
                    i["ao_terminar"] == "ligado")
                   for n, i in self.config.get("reles", {}).items() if i.get("ao_terminar")]
        actions += [(f"servo '{n}' em {i['ao_terminar_graus']:g} graus", self.set_servo, n,
                     i["ao_terminar_graus"])
                    for n, i in self.config.get("servos", {}).items()
                    if i.get("ao_terminar_graus") is not None]
        for text, act, name, value in actions:
            try:
                act(name, value)
            except GpioError as exc:
                log.event(f"ao terminar: FALHOU {text}: {exc}")
            else:
                log.event(f"ao terminar: {text}")

    def close(self):
        """Libera as linhas. O PWM do servo e deixado como esta."""
        for request in self._relays.values():
            request.release()
        self._relays.clear()


@capability("gpio")
def _factory(profile, header, log, run_dir):
    outputs = Outputs(profile.gpio)
    log.event(f"gpio: {WARNING}")

    def check(report):
        names = [("rele", n, outputs.check_relay) for n in profile.gpio.get("reles", {})] \
            + [("servo", n, outputs.check_servo) for n in profile.gpio.get("servos", {})]
        if not names:
            report.add("Capacidades", "gpio", False, "o perfil nao declara saidas em 'gpio'")
        for kind, name, verify in names:
            try:
                warning = verify(name)
            except Exception as exc:
                report.add("Capacidades", f"{kind} {name}", False, str(exc))
                continue
            if warning:
                report.add("Capacidades", f"{kind} {name}", False, warning, warn_only=True)
            else:
                report.add("Capacidades", f"{kind} {name}", True, "disponivel (nao acionado)")

    return outputs, check
