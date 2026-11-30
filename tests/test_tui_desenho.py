# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Desenho das telas (texto puro; nao precisa do Textual)."""

import pytest

from villanav.tui import desenho

STATE = {"phase": "executando", "mode": "GUIDED", "alt_m": 4.0, "dist_m": 5.1,
         "voltage": 12.4, "block": "mover", "elapsed_s": 42}
INFO = {"routine": "quadrado", "max_alt_m": 8, "max_dist_m": 15, "max_s": 200,
        "min_voltage": 10.5, "full_voltage": 12.6}


def exact(text, width=80, height=24):
    lines = text.split("\n")
    assert len(lines) == height and all(len(line) == width for line in lines), \
        [(len(line), line) for line in lines]
    assert text.isascii()


def test_tela_de_voo():
    text = desenho.flight_screen(STATE, INFO, (3, 10), [f"evento {n}" for n in range(40)])
    exact(text)
    for piece in ("VOO ==+", "Rotina quadrado", "FASE executando", "MODO GUIDED", "00:42/03:20",
                  "BLOCO mover", "[##########..........]    4.0 m  de 8 m", "de 15 m",
                  "minimo em voo 10.5 V", "fix 3, 10 satelites", "evento 39",
                  "[CTRL+C] POUSAR"):
        assert piece in text, piece
    assert "evento 0 " not in text                       # so os mais novos


def test_sem_dados_a_tela_continua_inteira():
    exact(desenho.flight_screen(None, None, None, []))


@pytest.mark.parametrize("value,maximum,mark,expected", [
    (4, 8, None, "[##########..........]"), (99, 8, None, "[####################]"),
    (-1, 8, None, "[....................]"), (None, 8, None, "[????????????????????]"),
    (12.4, 12.6, 10.5, "[################|###]"), (1, None, None, "[????????????????????]"),
])
def test_barra(value, maximum, mark, expected):
    assert desenho.bar(value, maximum, mark) == expected


def test_aviso_de_pouso_substitui_o_bloco():
    notice = ("POUSANDO", ["##  LAND ENVIADO, AGUARDANDO CONFIRMACAO  ##"], "[CTRL+C] reenvia")
    text = desenho.flight_screen(STATE, INFO, (3, 10), ["x"], notice)
    exact(text)
    assert "POUSANDO ==+" in text and "LAND ENVIADO" in text and "ALT " in text


def test_alerta_e_terminal_pequeno():
    text = desenho.alert_screen("VILLANAV PAROU -- ASSUMA PELO RADIO (LAND)", ["log: x"], "[Q]")
    exact(text)
    assert "ASSUMA PELO RADIO" in text
    small = desenho.small_screen(40, 6, STATE, "ASSUMA PELO RADIO", flying=True)
    assert all(len(line) <= 40 for line in small.split("\n")) and len(small.split("\n")) <= 6
    assert "ASSUMA PELO RADIO" in small and "CTRL+C: POUSAR" in small
