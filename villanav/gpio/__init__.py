# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rele e servo ligados ao computador de bordo (capacidade 'gpio'): so a interface.

O VillaNav nao traz biblioteca de GPIO. Cada placa tem a sua: um plugin registra um driver com
register_relay() ou register_servo(), e cada saida do perfil diz qual usar. Sugestoes em
plugins/exemplos/saida_gpiozero.py e saida_kernel.py. Ver docs/plugins.md.

Contrato de um driver:
    __init__(opcoes)  so confere as opcoes do perfil (ValueError); NAO toca no hardware
    check()           NAO aciona nada; levanta se nao der para usar; devolve um aviso ou None
    set(valor)        rele: True/False; servo: angulo em graus
    close()           libera o que abriu
O servo recebe tambem opcoes["angulo_max_graus"].

Nada e acionado antes de a rotina mandar. Se o perfil declarar um estado final
('ao_terminar'), ele e aplicado quando a rotina CONCLUI; ao abortar, falhar ou o piloto
assumir, o VillaNav nao aciona nada. A alimentacao de reles e servos e de quem monta.
"""

from villanav.core.capabilities import capability

WARNING = "saida do computador de bordo: NAO e critica para o voo"
RELAY, SERVO = "reles", "servos"
DRIVERS = {RELAY: {}, SERVO: {}}       # tipo -> nome -> classe registrada por um plugin
CORE_KEYS = {"driver", "ao_terminar", "ao_terminar_graus"}


class GpioError(RuntimeError):
    pass


def _register(kind, name):
    def decorator(cls):
        current = DRIVERS[kind].get(name)
        if current is not None and current.__qualname__ != cls.__qualname__:
            raise ValueError(f"ja existe um driver de {kind} chamado '{name}'")
        DRIVERS[kind][name] = cls
        return cls
    return decorator


def register_relay(name):
    return _register(RELAY, name)


def register_servo(name):
    return _register(SERVO, name)


def reject_unknown(options, allowed):
    """Para os drivers: recusa opcoes desconhecidas. Um erro de digitacao nao pode ser
    ignorado sem aviso, deixando valer o valor padrao."""
    unknown = set(options) - set(allowed)
    if unknown:
        raise ValueError(f"opcoes desconhecidas: {', '.join(sorted(map(str, unknown)))}")


def _is_number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float))


def validate_config(section):
    """Confere o que e do VillaNav na secao 'gpio'; o resto e conferido pelo driver."""
    if not isinstance(section, dict) or set(section) - {RELAY, SERVO}:
        raise ValueError("'gpio' aceita apenas 'reles' e 'servos'")
    result = {RELAY: {}, SERVO: {}}
    for kind in (RELAY, SERVO):
        outputs = section.get(kind) or {}
        if not isinstance(outputs, dict):
            raise ValueError(f"'gpio.{kind}' deve ser um grupo de nomes")
        for name, item in outputs.items():
            where = f"gpio.{kind}.{name}"
            if not isinstance(item, dict) or not isinstance(item.get("driver"), str):
                raise ValueError(f"'{where}' precisa dizer o 'driver'")
            result[kind][str(name)] = dict(item)
    for name, item in result[RELAY].items():
        if item.get("ao_terminar") not in (None, "ligado", "desligado") \
                or "ao_terminar_graus" in item:
            raise ValueError(f"'gpio.reles.{name}.ao_terminar' e 'ligado' ou 'desligado'")
    for name, item in result[SERVO].items():
        maximum = item.setdefault("angulo_max_graus", 180)
        if not _is_number(maximum) or not maximum > 0 or "ao_terminar" in item:
            raise ValueError(f"'gpio.servos.{name}': 'angulo_max_graus' positivo; o estado "
                             "final de servo e 'ao_terminar_graus'")
        final = item.get("ao_terminar_graus")
        if final is not None and (not _is_number(final) or not 0 <= final <= maximum):
            raise ValueError(f"'gpio.servos.{name}.ao_terminar_graus' fora de 0 a "
                             "angulo_max_graus")
    return result


def find(config, kind, name):
    """Saida declarada no perfil, ou erro com os nomes que existem."""
    outputs = (config or {}).get(kind) or {}
    if name not in outputs:
        raise GpioError(f"'{name}' nao esta em 'gpio.{kind}' no perfil "
                        f"(ha: {', '.join(sorted(outputs)) or 'nenhum'})")
    return outputs[name]


def check_angle(item, angle):
    if not 0 <= angle <= item["angulo_max_graus"]:
        raise GpioError(f"angulo {angle:g} fora de 0 a {item['angulo_max_graus']:g} graus")


def create_driver(kind, name, item):
    """Monta o driver da saida (sem tocar no hardware)."""
    cls = DRIVERS[kind].get(item["driver"])
    if cls is None:
        known = ", ".join(sorted(DRIVERS[kind])) or "nenhum"
        raise GpioError(f"driver '{item['driver']}' nao registrado (ha: {known}). Falta "
                        "--plugins? Ver docs/plugins.md")
    options = {k: v for k, v in item.items() if k not in CORE_KEYS}
    try:
        return cls(options)
    except Exception as exc:
        raise GpioError(f"'{name}' ({item['driver']}): {exc}") from exc


class Outputs:
    def __init__(self, config):
        self.config = config
        self._devices = {}               # (tipo, nome) -> driver

    def _device(self, kind, name):
        key = (kind, name)
        if key not in self._devices:
            self._devices[key] = create_driver(kind, name, find(self.config, kind, name))
        return self._devices[key]

    def _call(self, kind, name, method, *args):
        device = self._device(kind, name)
        try:
            return getattr(device, method)(*args)
        except Exception as exc:         # codigo de plugin: qualquer erro vira o nosso
            raise GpioError(f"'{name}': {type(exc).__name__}: {exc}") from exc

    def check(self, kind, name):
        """So leitura. Devolve o aviso do driver, ou None."""
        return self._call(kind, name, "check")

    def set_relay(self, name, on):
        self._call(RELAY, name, "set", bool(on))

    def set_servo(self, name, angle):
        check_angle(find(self.config, SERVO, name), angle)
        self._call(SERVO, name, "set", angle)

    def finish(self, log):
        """Estados finais do perfil. So para rotina concluida; uma falha vira aviso no log."""
        actions = [(f"rele '{n}' {i['ao_terminar']}", self.set_relay, n,
                    i["ao_terminar"] == "ligado")
                   for n, i in self.config.get(RELAY, {}).items() if i.get("ao_terminar")]
        actions += [(f"servo '{n}' em {i['ao_terminar_graus']:g} graus", self.set_servo, n,
                     i["ao_terminar_graus"])
                    for n, i in self.config.get(SERVO, {}).items()
                    if i.get("ao_terminar_graus") is not None]
        for text, act, name, value in actions:
            try:
                act(name, value)
            except GpioError as exc:
                log.event(f"ao terminar: FALHOU {text}: {exc}")
            else:
                log.event(f"ao terminar: {text}")

    def close(self):
        for device in self._devices.values():
            try:
                device.close()
            except Exception:
                pass
        self._devices.clear()


@capability("gpio")
def _factory(profile, header, log, run_dir):
    outputs = Outputs(profile.gpio)
    log.event(f"gpio: {WARNING}")

    def check(report):
        names = [(kind, name) for kind in (RELAY, SERVO) for name in profile.gpio.get(kind, {})]
        if not names:
            report.add("Capacidades", "gpio", False, "o perfil nao declara saidas em 'gpio'")
        for kind, name in names:
            label = f"{'rele' if kind == RELAY else 'servo'} {name}"
            try:
                warning = outputs.check(kind, name)
            except GpioError as exc:
                report.add("Capacidades", label, False, str(exc))
                continue
            if warning:
                report.add("Capacidades", label, False, warning, warn_only=True)
            else:
                report.add("Capacidades", label, True, "disponivel (nao acionado)")

    return outputs, check
