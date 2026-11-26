# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Diz o que impede o VillaNav de funcionar. Nunca altera o sistema (sem sudo)."""

import os


def serial_problem(device):
    """Mensagem sobre a porta serial, ou None se nao houver o que apontar."""
    if not device.startswith("/dev/"):
        return None
    if not os.path.exists(device):
        return (f"SERIAL: {device} nao existe — voo e captura indisponiveis — "
                "ver docs/instalacao.md (UART)")
    if not os.access(device, os.R_OK | os.W_OK):
        return (f"SERIAL: sem permissao em {device} — voo e captura indisponiveis — "
                "ver docs/instalacao.md (permissoes)")
    return None
