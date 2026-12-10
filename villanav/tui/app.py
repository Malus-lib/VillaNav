# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Aplicacao Textual: mostra a tela atual e entrega as teclas. Nao controla o voo."""

import signal

from textual.app import App
from textual.binding import Binding
from textual.widgets import Static

from villanav.tui import desenho, vistas
from villanav.tui.abertura import Splash
from villanav.tui.voo import SCREEN_ALERT, Flight

REFRESH_S = 0.25


class VillaNavApp(App):
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: #000000; }
    #tela { color: #ffb000; background: #000000; }
    """
    BINDINGS = [
        # reserva: se o terminal entregar o Ctrl+C como tecla em vez de sinal
        Binding("ctrl+c", "interrupt", priority=True, system=True, show=False),
        Binding("ctrl+q", "ignore", priority=True, show=False),
    ]

    def __init__(self, root=".", monitor=None, running=False):
        super().__init__()
        self.root = root
        self.text = ""
        self._leave = False           # pedido de saida vindo do sinal, fora de voo
        self._stack = []
        self._first = (monitor, running)

    def compose(self):
        yield Static(id="tela", markup=False)

    def on_mount(self):
        # o driver do Textual instala o proprio tratador de SIGTSTP ao ser criado; uma tela
        # suspensa por Ctrl+Z nao repassaria o Ctrl+C, entao se bloqueia de novo aqui
        signal.signal(signal.SIGTSTP, signal.SIG_IGN)
        monitor, running = self._first
        self._stack = [vistas.Home(self)]
        if monitor is not None and running:      # missao em andamento: vai direto para ela
            self._stack.append(Flight(self, monitor))
        else:
            self._stack.append(Splash(self))
        self.set_interval(REFRESH_S, self.tick)
        self.tick()

    def on_resize(self, _event):
        self.redraw()

    # -- navegacao, usada pelas telas ----------------------------------------------

    @property
    def view(self):
        return self._stack[-1] if self._stack else None

    def go(self, view):
        self._stack.append(view)

    def replace(self, view):
        self._stack.pop().close()
        self._stack.append(view)

    def back(self):
        if len(self._stack) > 1:
            self._stack.pop().close()
            if isinstance(self.view, vistas.Home):
                self.view.refresh()

    def quit(self, code=0, message=None):
        for view in reversed(self._stack):
            view.close()
        self.exit(return_code=code, message=message)

    def fly(self, monitor):
        """Uma missao acabou de ser iniciada: fecha as telas anteriores e abre a tela de voo."""
        while len(self._stack) > 1:
            self._stack.pop().close()
        self._stack.append(Flight(self, monitor))

    # -- Ctrl+C ------------------------------------------------------------------

    @property
    def flying(self):
        return any(isinstance(v, Flight) and v.flying for v in self._stack)

    def operator_interrupt(self):
        """Chamado pelo sinal (qualquer momento) ou pela tecla. Nao desenha nada."""
        if self.flying:
            self.view.monitor.interrupt()
        else:
            self._leave = True

    def mission_running(self):
        return self.flying

    def action_interrupt(self):
        self.operator_interrupt()
        if self._leave:
            self.quit(0)

    def action_ignore(self):
        pass

    # -- teclas e atualizacao -------------------------------------------------------

    def on_key(self, event):
        if self.view is None or event.key in ("ctrl+c", "ctrl+q"):
            return
        event.stop()
        if self.too_small() and not isinstance(self.view, Flight):
            # sem ver a tela inteira nada se marca nem se confirma
            if event.key == "q":
                self.quit(0)
            return
        self.view.key(event.key)
        self.redraw()

    def too_small(self):
        return self.size.width < desenho.MIN_WIDTH or self.size.height < desenho.MIN_HEIGHT

    def tick(self):
        if self._leave:
            self.quit(0)
            return
        if self.view is not None:
            self.view.tick()
        self.redraw()

    def redraw(self):
        if self.view is None or not self.is_running:
            return
        width, height = self.size.width, self.size.height
        shown = None
        if self.too_small():
            view = self.view
            self.text = desenho.small_screen(
                width, height, getattr(view, "state", None),
                SCREEN_ALERT if getattr(view, "alert", None) else None,
                self.flying, flight=isinstance(view, Flight))
        else:
            self.text = self.view.render(width, height)
            if isinstance(self.view, Splash):
                shown = self.view.colored(self.text, width)
        self.query_one("#tela", Static).update(self.text if shown is None else shown)
