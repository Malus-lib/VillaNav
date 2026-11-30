# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Tela de voo: acompanha a missao pelo Monitor. So mostra e repassa o Ctrl+C.

O Monitor ja chega aqui guardando os Ctrl+C (launch.start ou capture_ctrl_c).
"""

from villanav.core.executor import LAND_OK, MSG_LAND_OK, RTL_OK, WAIT_LAND, WAIT_RTL
from villanav.core.monitor import ALERT
from villanav.tui import dados, desenho
from villanav.tui.vistas import View

NOTICES = {
    WAIT_LAND: ("POUSANDO", ["##  LAND ENVIADO, AGUARDANDO CONFIRMACAO  ##", "",
                             "NAO FECHE. Use o radio se necessario."],
                "[CTRL+C] reenvia; so fecha depois do LAND confirmado"),
    LAND_OK: ("POUSANDO", ["##  LAND CONFIRMADO  ##", "", MSG_LAND_OK],
              "[CTRL+C] Fechar"),
    WAIT_RTL: ("RETORNANDO", ["##  RTL ENVIADO, AGUARDANDO CONFIRMACAO  ##"],
               "[CTRL+C] POUSAR"),
    RTL_OK: ("RETORNANDO", ["##  RTL CONFIRMADO  ##"], "[CTRL+C] trocar para LAND"),
}


class Flight(View):
    def __init__(self, app, monitor):
        self.app = app
        self.monitor = monitor
        self.flying = True
        self.state = {}
        self.events = []
        self.alert = None
        self.finished = None          # codigo do fim da missao
        self.scroll = 0

    def close(self):
        self.monitor.release()

    def key(self, key):
        if key == "up":
            self.scroll = min(max(0, len(self.events) - 1), self.scroll + 1)
        elif key == "down":
            self.scroll = max(0, self.scroll - 1)
        elif key in ("q", "escape") and not self.flying:     # durante o voo, nao sai
            self.app.back()

    def tick(self):
        if not self.flying:
            return
        step = self.monitor.step()
        self.state = step.state or self.state
        for line in step.lines:
            line = line.lstrip("\a")
            if not line.startswith("  ["):          # o resumo periodico ja esta nas barras
                self.events.append(line.encode("ascii", "replace").decode())
        if step.alert and not self.alert:
            self.app.bell()
        self.alert = step.alert
        if step.code is None:
            return
        self.flying = False
        if step.alert is None and not self.state.get("final"):    # fechado apos o LAND
            self.app.quit(step.code, "acompanhamento encerrado; o LAND segue no autopiloto.")
            return
        self.finished = step.code
        self.monitor.release()

    def render(self, width, height):
        if self.alert:
            return desenho.alert_screen(
                ALERT, self.events[-6:], "[CTRL+C] POUSAR" if self.flying else "[Q] Fechar",
                width, height)
        notice = NOTICES.get(self.state.get("phase"))
        if self.finished is not None:
            notice = ("FIM", [f"Missao {self.state.get('phase')}",
                              str(self.state.get("reason") or "")], "[Q] Voltar ao inicio")
        return desenho.flight_screen(
            self.state, self.state.get("info"), dados.last_gps(self.monitor.run_dir),
            self.events[:len(self.events) - self.scroll], notice, width, height)
