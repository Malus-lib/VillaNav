# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Servicos de visao falsos para 'run --simular'."""


def simulated_services(header, result, profile=None):
    services = {name: result for name in header.exige if name != "position"}
    services["simulacao"] = result
    if profile is not None:
        services["saidas"] = profile.gpio       # para validar nomes de rele e servo
    return services
