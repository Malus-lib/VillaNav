# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""A tela de voo sem terminal (Pilot do Textual), com uma missao de mentira (sem voo)."""

import asyncio
import os
import signal
import time

import pytest

pytest.importorskip("textual")

from villanav.core import launch, session                       # noqa: E402
from villanav.core.executor import MSG_LAND_OK                  # noqa: E402
from villanav.tui import vistas                               # noqa: E402
from villanav.tui.app import VillaNavApp                        # noqa: E402


class Mission:
    """Uma pasta de execucao que o teste vai alterando."""

    def __init__(self, tmp_path, monkeypatch):
        monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))
        self.dir = session.new_run_dir("t")
        self.sent = []
        monkeypatch.setattr(os, "kill", lambda pid, sig: self.sent.append(sig))
        self.write(phase="executando")

    def write(self, final=False, **state):
        session.write_json(os.path.join(self.dir, "state.json"), {
            "updated": time.time(), "pid": os.getpid(), "final": final, "mode": "GUIDED",
            "alt_m": 4.0, "dist_m": 5.0, "voltage": 12.4, "block": "mover", **state})

    def app(self):
        monitor, running = launch.attach(self.dir, out=lambda _: None)
        monitor.process = type("P", (), {"poll": lambda self: None})()
        return VillaNavApp(".", monitor, running)


def drive(app, script, size=(80, 24)):
    async def main():
        async with app.run_test(size=size) as pilot:
            await script(app, pilot)
    asyncio.run(main())


@pytest.fixture
def mission(tmp_path, monkeypatch):
    return Mission(tmp_path, monkeypatch)


async def settle(pilot):
    await pilot.pause(0.6)


def test_mostra_o_voo_e_q_nao_sai(mission):
    async def script(app, pilot):
        await settle(pilot)
        assert "FASE executando" in app.text and "BLOCO mover" in app.text
        await pilot.press("q", "ctrl+q")
        await settle(pilot)
        assert app.flying and app.is_running and mission.sent == []
    drive(mission.app(), script)


def test_ctrl_c_manda_land_e_so_fecha_depois_de_confirmado(mission):
    async def script(app, pilot):
        await settle(pilot)
        await pilot.press("ctrl+c")
        await settle(pilot)
        assert mission.sent == [signal.SIGINT]
        mission.write(phase="aguardando_land")
        await settle(pilot)
        assert "LAND ENVIADO, AGUARDANDO CONFIRMACAO" in app.text
        await pilot.press("ctrl+c")                     # sem confirmacao: reenvia, nao fecha
        await settle(pilot)
        assert mission.sent == [signal.SIGINT] * 2 and app.is_running and app.flying
        mission.write(phase="land_confirmado")
        await settle(pilot)
        assert MSG_LAND_OK in app.text
        await pilot.press("ctrl+c")
        await pilot.pause(0.6)
        assert not app.flying and app.return_code == 1
        assert mission.sent == [signal.SIGINT] * 2      # o ultimo so fecha a tela
    drive(mission.app(), script)


def test_ctrl_c_pelo_sinal_vai_para_a_missao(mission):
    async def script(app, pilot):
        await settle(pilot)
        app.operator_interrupt()                        # o que o tratador de sinal chama
        await settle(pilot)
        assert mission.sent == [signal.SIGINT] and app.is_running
    drive(mission.app(), script)


def test_fim_da_missao_e_sair(mission):
    async def script(app, pilot):
        await settle(pilot)
        mission.write(final=True, phase="concluido", armed=False)
        await settle(pilot)
        assert "Missao concluido" in app.text and not app.flying
        await pilot.press("q")                          # volta ao inicio
        await settle(pilot)
        assert "ESCOLHA A ROTINA" in app.text
        await pilot.press("q")
        await pilot.pause(0.2)
        assert app.return_code == 0
    drive(mission.app(), script)


def test_missao_parada_toma_a_tela(mission):
    async def script(app, pilot):
        await settle(pilot)
        mission.write(phase="executando", updated=time.time() - 30)
        await settle(pilot)
        assert "VILLANAV PAROU" in app.text and "!! ALERTA !!" in app.text
        assert "A missao parou de responder." in app.text and "Log: runs/" in app.text
        assert "VILLANAV PAROU -- ASSUMA PELO RADIO (LAND)" in app.text
        assert app.text.isascii() and "?" not in app.text.split("Log: runs/")[1]
        assert "Ultimo estado: executando, altura 4.0 m, 5.0 m do ponto de partida." in app.text
        await pilot.press("ctrl+c")
        await settle(pilot)
        assert mission.sent == [signal.SIGINT]          # o Ctrl+C continua valendo no alerta
    drive(mission.app(), script)


def test_terminal_pequeno_mantem_o_ctrl_c(mission):
    async def script(app, pilot):
        await settle(pilot)
        assert "Terminal pequeno" in app.text and "CTRL+C: POUSAR" in app.text
        await pilot.press("ctrl+c")
        await settle(pilot)
        assert mission.sent == [signal.SIGINT]
    drive(mission.app(), script, size=(60, 15))


def test_terminal_pequeno_nao_marca_nem_confirma(tmp_path, monkeypatch):
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))
    keys = []

    class Spy(vistas.View):
        def key(self, key):
            keys.append(key)

        def render(self, width, height):
            return "tela"

    async def script(app, pilot):
        await settle(pilot)
        await pilot.press("space")                       # sai da abertura
        app.go(Spy())
        await pilot.press("s")
        assert keys == ["s"]
        await pilot.resize_terminal(60, 18)
        await settle(pilot)
        assert "Nada foi armado." in app.text and "[Q] Sair" in app.text
        await pilot.press("s", "c", "v", "h", "enter")
        assert keys == ["s"] and app.is_running
        await pilot.press("q")
        await pilot.pause(0.2)
        assert app.return_code == 0
    drive(VillaNavApp(".", *launch.attach()), script)


def test_sem_missao_abre_o_inicio(tmp_path, monkeypatch):
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))

    async def script(app, pilot):
        await settle(pilot)
        assert "Aperte uma tecla para continuar" in app.text and "Malus-lib" in app.text
        await pilot.press("h")                          # so fecha a abertura: nao vale adiante
        await settle(pilot)
        assert "ESCOLHA A ROTINA" in app.text and "HISTORICO ==+" not in app.text
        await pilot.press("ctrl+c")                     # fora de voo, apenas sai
        await pilot.pause(0.2)
    drive(VillaNavApp(".", *launch.attach()), script)


@pytest.mark.parametrize("key", ["q", "ctrl+c"])
def test_q_e_ctrl_c_fecham_na_abertura(tmp_path, monkeypatch, key):
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))

    async def script(app, pilot):
        await settle(pilot)
        await pilot.press(key)
        await pilot.pause(0.3)
        assert app.return_code == 0
    drive(VillaNavApp(".", *launch.attach()), script)


def test_abertura_em_terminal_pequeno_vira_aviso(tmp_path, monkeypatch):
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))

    async def script(app, pilot):
        await settle(pilot)
        assert "Terminal pequeno" in app.text and "888" not in app.text
        await pilot.press("space")                      # nao avanca sem a tela inteira
        await pilot.resize_terminal(80, 24)
        await settle(pilot)
        assert "Aperte uma tecla para continuar" in app.text
        await pilot.press("q")
    drive(VillaNavApp(".", *launch.attach()), script, size=(60, 15))


def test_com_voo_em_andamento_nao_ha_abertura(mission):
    async def script(app, pilot):
        await settle(pilot)
        assert "FASE executando" in app.text
        assert "Aperte uma tecla para continuar" not in app.text
    drive(mission.app(), script)
