# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""A TUI num pseudo-terminal de verdade, com uma missao de mentira em outro processo (sem voo).

Percorre o caminho real do Ctrl+C: tecla no terminal -> sinal -> TUI -> missao.
"""

import fcntl
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import textwrap
import time

import pytest

pytest.importorskip("textual")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# anota cada SIGINT; no primeiro "pousa" e confirma, como a missao de verdade
FAKE_MISSION = textwrap.dedent("""
    import os, signal, sys, time
    from villanav.core import session
    run_dir = sys.argv[1]
    received = []
    signal.signal(signal.SIGINT, lambda *a: received.append(time.time()))
    phase = "executando"
    while True:
        if received:
            phase = "land_confirmado"
        session.write_json(os.path.join(run_dir, "state.json"), {
            "updated": time.time(), "pid": os.getpid(), "final": False, "phase": phase,
            "mode": "GUIDED", "alt_m": 4.0, "dist_m": 5.0, "voltage": 12.4, "block": "mover"})
        open(os.path.join(run_dir, "recebidos"), "w").write(str(len(received)))
        time.sleep(0.1)
""")


class Terminal:
    def __init__(self, argv, env):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(ROOT)
            os.execve(sys.executable, [sys.executable, *argv], env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.output = b""
        self.status = None

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ready, _, _ = select.select([self.fd], [], [], 0.05)
            if ready:
                try:
                    self.output += os.read(self.fd, 65536)
                except OSError:
                    time.sleep(0.05)
            if self.status is None:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
                if pid:
                    self.status = os.waitstatus_to_exitcode(status)

    def wait(self, condition, seconds, what):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.pump(0.2)
            if condition():
                return
        raise AssertionError(f"esperando {what}: {self.text()[-1500:]}")

    def text(self):
        clean = re.sub(rb"\x1b\[[0-9;?<>=]*[a-zA-Z]|\x1b[()][0-9A-B]|\x1b[=>]", b" ", self.output)
        return clean.decode("utf-8", "replace")

    def type(self, data):
        os.write(self.fd, data)

    def close(self):
        if self.status is None:
            try:
                os.kill(self.pid, signal.SIGKILL)
                os.waitpid(self.pid, 0)
            except OSError:
                pass
        os.close(self.fd)


@pytest.fixture
def flight(tmp_path):
    run_dir = tmp_path / "20260101-000000_t"
    run_dir.mkdir()
    (tmp_path / "latest.txt").write_text(str(run_dir))
    env = dict(os.environ, VILLANAV_RUNS=str(tmp_path), TERM="xterm-256color",
               PYTHONPATH=ROOT)
    mission = subprocess.Popen([sys.executable, "-c", FAKE_MISSION, str(run_dir)], env=env,
                               cwd=ROOT, start_new_session=True)
    end = time.monotonic() + 15
    while not (run_dir / "state.json").exists() and time.monotonic() < end:
        time.sleep(0.05)
    terminal = Terminal(["-m", "villanav.tui"], env)
    count = lambda: int((run_dir / "recebidos").read_text() or 0)
    try:
        yield terminal, mission, count
    finally:
        terminal.close()
        mission.kill()
        mission.wait(5)


def test_ctrl_c_do_terminal_chega_a_missao_e_depois_fecha(flight):
    terminal, mission, count = flight
    terminal.wait(lambda: "executando" in terminal.text(), 30, "a tela de voo")
    terminal.type(b"q\x1a\x1c\x11")                  # q, Ctrl+Z, Ctrl+\, Ctrl+Q: nada acontece
    terminal.pump(1.5)
    assert terminal.status is None and count() == 0
    with open(f"/proc/{terminal.pid}/stat") as fh:
        assert fh.read().rsplit(")", 1)[1].split()[0] != "T"          # nao foi suspensa
    terminal.type(b"\x03")
    terminal.wait(lambda: count() == 1, 10, "o SIGINT na missao")
    terminal.wait(lambda: "LAND CONFIRMADO" in terminal.text(), 10, "a confirmacao")
    assert terminal.status is None
    terminal.type(b"\x03")
    terminal.wait(lambda: terminal.status is not None, 15, "a TUI fechar")
    assert terminal.status == 1 and count() == 1 and mission.poll() is None
    assert "MISSAO CONTINUA" not in terminal.text()


def test_ctrl_c_antes_de_a_tela_aparecer_nao_se_perde(flight):
    terminal, mission, count = flight
    # o tratador ja esta instalado quando o Textual comeca a desenhar
    terminal.wait(lambda: len(terminal.output) > 0, 30, "a primeira saida")
    terminal.type(b"\x03")
    terminal.wait(lambda: count() == 1, 15, "o SIGINT na missao")
    assert terminal.status is None


def test_terminal_fechado_nao_derruba_a_missao(flight):
    terminal, mission, count = flight
    terminal.wait(lambda: "executando" in terminal.text(), 30, "a tela de voo")
    os.kill(terminal.pid, signal.SIGHUP)
    terminal.wait(lambda: terminal.status is not None, 15, "a TUI encerrar")
    time.sleep(0.5)
    assert mission.poll() is None and count() == 0
