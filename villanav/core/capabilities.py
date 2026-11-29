# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Monta o que a rotina declara em 'exige' (camera, detector...) e as checagens disso.

Cada capacidade tem uma fabrica registrada: f(profile, header, log, run_dir) ->
(objeto, checagem(report) ou None). 'position' vem do proprio autopiloto.
"""

BUILTIN = {"position"}
FACTORIES = {}


def capability(name):
    def decorator(factory):
        FACTORIES[name] = factory
        return factory
    return decorator


class Services:
    def __init__(self):
        self.objects = {}
        self.checks = []

    def close(self):
        for obj in self.objects.values():
            close = getattr(obj, "close", None)
            if close:
                try:
                    close()
                except Exception:
                    pass


def _load_factories():
    for module in ("villanav.vision.services", "villanav.gpio"):
        try:
            __import__(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise


def _failed(name, text):
    def check(report):
        report.add("Capacidades", name, False, text)
    return check


def build_services(profile, header, log, run_dir):
    """Nunca levanta por falta de dependencia: vira FALHA no preflight."""
    _load_factories()
    services = Services()
    for name in sorted(header.exige - BUILTIN):
        factory = FACTORIES.get(name)
        if factory is None:
            services.checks.append(_failed(name, "capacidade desconhecida ou nao instalada"))
            continue
        try:
            obj, check = factory(profile, header, log, run_dir)
        except Exception as exc:
            services.checks.append(_failed(name, f"{type(exc).__name__}: {exc}"))
            continue
        services.objects[name] = obj
        if check:
            services.checks.append(check)
    return services
