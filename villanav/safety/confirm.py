# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Confirmacao do operador: ele valida os valores exibidos, sem digita-los (RF10).

Um 's' por grupo (padrao: Nao) e uma segunda pergunta, com outra tecla, para armar.
Teclas apertadas antes da pergunta sao descartadas.
"""

import sys
import termios
import time

from villanav.safety.preflight import ARMING_CHECKS_ITEM, OK

CONFIRM_GROUPS = ("GPS", "Bateria", "Failsafes", "Radio", "Rotina")
VALID_S = 60.0


def required_groups(report):
    """Grupos que o operador precisa confirmar, na ordem. Comum a todas as telas."""
    groups = tuple(g for g in CONFIRM_GROUPS if any(i.group == g for i in report.items))
    if any(i.name == ARMING_CHECKS_ITEM and i.status != OK for i in report.items):
        groups = ("Veiculo",) + groups      # voar sem as checagens exige confirmar a parte
    return groups


def _ask(prompt):
    try:
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except (termios.error, ValueError, OSError):
        pass
    try:
        return input(prompt).strip().lower()
    except EOFError:
        return ""


def confirm(report, routine_name, read_at):
    """True se o operador confirmou tudo dentro da validade. Exige um terminal."""
    if not sys.stdin.isatty():
        print("A confirmacao exige um terminal interativo. Nada foi armado.")
        return False
    for group in required_groups(report):
        items = [i for i in report.items if i.group == group]
        print(f"\n--- {group} ---")
        for item in items:
            limit = f"   (limite: {item.limit})" if item.limit else ""
            print(f"  [{item.status:^5}] {item.name}: {item.value}{limit}")
        if _ask(f"Confirma o grupo {group}? (s/N) ") != "s":
            print("Nao confirmado. Nada foi armado.")
            return False
    print(f"\nA rotina '{routine_name}' vai ARMAR e VOAR. Piloto com o radio na mao?")
    if _ask("Para voar agora digite v (qualquer outra resposta cancela): ") != "v":
        print("Cancelado. Nada foi armado.")
        return False
    if time.monotonic() - read_at > VALID_S:
        print(f"Os valores foram lidos ha mais de {VALID_S:.0f} s. Rode de novo.")
        return False
    return True
