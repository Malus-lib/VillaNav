# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""A TUI voando no SITL: so o fluxo completo arma; Ctrl+C no terminal pousa; reconectar."""

import asyncio
import glob
import os
import signal
import time

import pytest

pytest.importorskip("textual")

from tests.missions import Flight as Sim                        # noqa: E402
from tests.test_tui_terminal import Terminal                    # noqa: E402
from villanav.core import launch, session                       # noqa: E402
from villanav.tui import vistas                                 # noqa: E402
from villanav.tui.app import VillaNavApp                        # noqa: E402

pytestmark = pytest.mark.sitl
LAND_MODE = 9
ROUTINE = "drone.decolar(altura_m=4)\ndrone.esperar(segundos=90)\ndrone.pousar()"


def project(f, body=ROUTINE):
    """Pasta de projeto com uma rotina e um perfil, apontando para o SITL."""
    root = f.tmp / "projeto"
    (root / "rotinas").mkdir(parents=True)
    (root / "profiles").mkdir()
    (root / "rotinas" / "teste.py").write_text(f.write_routine(body).read_text())
    (root / "profiles" / "perfil.yaml").write_text(f.profile.read_text())
    return root


def missions(f):
    return glob.glob(str(f.tmp / "runs" / "*_teste*"))


def state_of(f):
    found = missions(f)
    return (session.read_json(os.path.join(found[0], "state.json")) or {}) if found else {}


def wait(condition, seconds, what):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, f"esperando {what}"
        time.sleep(0.2)


# -- o que NAO arma ------------------------------------------------------------------

async def wait_for(pilot, condition, seconds, what):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, f"esperando {what}"
        await pilot.pause(0.3)


async def press(pilot, *keys):
    for key in keys:
        await pilot.press(key)
    await pilot.pause(0.4)


def test_so_o_fluxo_completo_arma(tmp_path, monkeypatch):
    with Sim(tmp_path) as f:
        root = project(f)
        monkeypatch.chdir(root)

        async def script():
            app = VillaNavApp(str(root))
            async with app.run_test(size=(80, 24)) as pilot:
                await press(pilot, "space")                                  # abertura
                await press(pilot, "enter", "down", "enter", "p")
                await wait_for(pilot, lambda: "CHECKLIST PRE VOO" in app.text, 90, "o preflight")
                await pilot.pause(0.5)
                prepare = app.view
                await press(pilot, "enter", "enter", "enter", "v", "c")      # nada marcado
                assert app.view is prepare and not prepare.checklist.marked
                await press(pilot, "s", "s", "s", "s", "s")                  # S repetido
                assert len(prepare.checklist.marked) == 1
                for _ in range(3):
                    await press(pilot, "down", "s")
                await press(pilot, "c")                                      # falta um
                assert app.view is prepare
                await press(pilot, "down", "s", "enter", "v", "enter")       # sem o C
                assert app.view is prepare and prepare.checklist.complete()
                for other in ("s", "enter", "escape", "y"):                  # outra: cancela
                    await press(pilot, "c")
                    assert isinstance(app.view, vistas.Confirm), app.text
                    await pilot.pause(0.5)
                    await press(pilot, other)
                    assert app.view is prepare, other
                await press(pilot, "c")                                      # terminal pequeno
                await pilot.pause(0.5)
                await pilot.resize_terminal(70, 20)
                await press(pilot, "v")
                assert "Nada foi armado." in app.text and not missions(f)
                await pilot.resize_terminal(80, 24)
                await pilot.pause(0.5)
                prepare.checklist.read_at -= 61                              # venceu
                await pilot.pause(0.5)
                assert "NADA FOI ARMADO" in app.text and "ha mais de 60" in app.text
                await press(pilot, "v")
                assert app.view is prepare and "venceram" in app.text
                await press(pilot, "s", "c", "v")
                assert app.view is prepare

        asyncio.run(script())
        assert not missions(f)
        assert not f.sitl.open_pilot().armed


# -- voar, pelo terminal de verdade -----------------------------------------------------

def open_tui(f, root):
    env = dict(os.environ, VILLANAV_RUNS=str(f.tmp / "runs"), TERM="xterm-256color")
    return Terminal(["-m", "villanav.tui", str(root)], env)


def confirm_up_to_v(terminal):
    terminal.wait(lambda: "Aperte uma tecla" in terminal.text(), 30, "a abertura")
    terminal.pump(0.5)
    terminal.type(b" ")
    terminal.wait(lambda: "ESCOLHA A ROTINA" in terminal.text(), 15, "o inicio")
    for key in (b"\r", b"\x1b[B", b"\r", b"p"):
        terminal.type(key)
        terminal.pump(0.4)
    terminal.wait(lambda: "CHECKLIST PRE VOO" in terminal.text(), 90, "o preflight")
    terminal.pump(1.0)
    for key in (b"s", b"\x1b[B") * 5:
        terminal.type(key)
        terminal.pump(0.4)
    terminal.type(b"c")
    terminal.wait(lambda: "vai ARMAR e VOAR" in terminal.text(), 10, "a pergunta final")
    terminal.pump(0.8)


def landed(f):
    pilot = f.sitl.open_pilot()
    wait(lambda: pilot.mode_number == LAND_MODE or not pilot.armed, 20, "modo LAND")
    wait(lambda: not pilot.armed, 90, "pouso")


def test_voa_pela_tui_reconecta_e_ctrl_c_pousa(tmp_path):
    with Sim(tmp_path) as f:
        root = project(f)
        env_runs = str(f.tmp / "runs")
        os.environ["VILLANAV_RUNS"] = env_runs
        terminal = open_tui(f, root)
        try:
            confirm_up_to_v(terminal)
            terminal.type(b"v")
            terminal.wait(lambda: state_of(f).get("block") == "esperar", 90, "o voo")
        finally:
            os.kill(terminal.pid, signal.SIGHUP)             # o SSH caiu
            terminal.pump(2.0)
            terminal.close()
        time.sleep(2.0)
        state = state_of(f)
        assert not state["final"] and state["armed"] and state["phase"] == "executando", state
        assert state["info"]["max_alt_m"] == 8 and state["elapsed_s"] >= 0, state

        again = open_tui(f, root)
        try:
            again.wait(lambda: "executando" in again.text(), 30, "reconectar")
            again.wait(lambda: "de 8 m" in again.text(), 10, "o limite na barra")
            again.type(b"q")
            again.pump(1.0)
            assert again.status is None and state_of(f)["phase"] == "executando"
            again.type(b"\x03")                              # Ctrl+C do terminal
            again.wait(lambda: state_of(f).get("phase") == "land_confirmado", 30, "LAND")
            again.wait(lambda: "LAND CONFIRMADO" in again.text(), 10, "o aviso")
            assert again.status is None
            again.type(b"\x03")
            again.wait(lambda: again.status is not None, 15, "a TUI fechar")
            assert again.status == 1
            landed(f)
        finally:
            again.close()


def test_ctrl_c_logo_depois_do_v_nao_se_perde(tmp_path):
    with Sim(tmp_path) as f:
        root = project(f)
        terminal = open_tui(f, root)
        try:
            confirm_up_to_v(terminal)
            terminal.type(b"v")
            terminal.wait(lambda: bool(missions(f)), 15, "a missao iniciar")
            terminal.type(b"\x03")
            wait(lambda: state_of(f).get("phase") in ("land_confirmado", "abortado",
                                                      "bloqueado"), 90, "a abortagem")
            assert terminal.status is None or state_of(f)["final"]
            if state_of(f)["phase"] == "land_confirmado":
                terminal.type(b"\x03")
            terminal.pump(3.0)
            time.sleep(3.0)
            pilot = f.sitl.open_pilot()
            assert not pilot.armed or pilot.mode_number == LAND_MODE
        finally:
            terminal.close()


def test_missao_morta_toma_a_tela(tmp_path):
    with Sim(tmp_path) as f:
        f.start()
        f.wait_airborne()
        monitor, running = launch.attach(f.run_dir, out=lambda _: None)
        assert running

        async def script():
            app = VillaNavApp(".", monitor, running)
            async with app.run_test(size=(80, 24)) as pilot:
                await wait_for(pilot, lambda: "FASE executando" in app.text, 15, "o voo")
                f.process.kill()
                await wait_for(pilot, lambda: "!! ALERTA !!" in app.text, 20, "o alerta")
                assert "VILLANAV PAROU -- ASSUMA PELO RADIO (LAND)" in app.text
                assert app.text.isascii()

        previous = signal.getsignal(signal.SIGINT)
        try:
            asyncio.run(script())
        finally:
            signal.signal(signal.SIGINT, previous)
