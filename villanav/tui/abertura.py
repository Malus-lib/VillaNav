# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Tela de abertura (aprovada pelo autor: versao N2). Pulada quando ha um voo em andamento."""

from villanav.tui import desenho
from villanav.tui.vistas import View

TITLE = r'''
888   888 d8b 888 888          888b  888
888   888 Y8P 888 888          8888b 888
888   888     888 888          88888b888
888   888 888 888 888  8888b.  888Y88888  8888b.  888  888
Y88b d88P 888 888 888     "88b 888 Y8888     "88b 888  888
 Y88o88P  888 888 888 .d888888 888  Y888 .d888888 Y88  88P
  Y888P   888 888 888 888  888 888   Y88 888  888  Y8bd8P
   Y8P    888 888 888 "Y888888 888    Y8 "Y888888   Y88P
'''.strip("\n").split("\n")
RULE = "-" * 30 + "--=o=" + "-" * 33
GO = "Aperte uma tecla para continuar"
CREDIT = "Copyright (C) 2026 Malus-lib  -  AGPL-3.0-or-later"

# degrade em ambar: uma cor por linha do letreiro, de cima para baixo
FADE = ("#ffeeaa", "#ffde78", "#ffce50", "#ffbe28", "#ffb000", "#ec9c00", "#d68a00", "#c07a00")
FRAME, PROMPT, DIM = "#c88a00", "#ffb000", "#966800"


class Splash(View):
    def __init__(self, app):
        self.app = app

    def key(self, key):
        """Qualquer tecla continua, e ela nao vale para a tela seguinte; Q sai."""
        if key == "q":
            self.app.quit(0)
        else:
            self.app.back()

    def _body(self, width):
        inner = width - 4
        size = max(len(line) for line in TITLE)
        title = [" " * ((inner - size) // 2) + line for line in TITLE]
        rule = RULE.center(inner).rstrip()
        body = [("", None)] * 3 + [(rule, FRAME), ("", None)]
        body += list(zip(title, FADE))
        body += [("", None), (rule, FRAME)] + [("", None)] * 4
        body += [(GO.center(inner).rstrip(), PROMPT), (CREDIT.center(inner).rstrip(), DIM)]
        return body

    def render(self, width, height):
        return desenho.frame("VILLANAV", "", [text for text, _ in self._body(width)],
                             "[tecla] Continuar  [Q] Sair", width, height)

    def colored(self, text, width):
        """O mesmo texto de render(), com as cores. So muda a aparencia."""
        from rich.text import Text                  # vem com o Textual

        colors = [color for _, color in self._body(width)]
        lines = text.split("\n")
        result = Text()
        for number, line in enumerate(lines):
            if number in (0, len(lines) - 1):
                result.append(line, FRAME)
            else:
                color = colors[number - 1] if number <= len(colors) else None
                result.append(line[:2], FRAME)
                result.append(line[2:-2], color or PROMPT)
                result.append(line[-2:], FRAME)
            if number < len(lines) - 1:
                result.append("\n")
        return result
