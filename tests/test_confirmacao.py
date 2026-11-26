# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Confirmacao do operador num terminal de verdade (pty), com 'villanav run' no SITL."""

import fcntl
import os
import pty
import select
import subprocess
import sys
import termios
import time

import pytest

from tests.missions import ROOT, Flight

pytestmark = pytest.mark.sitl


def _controlling_terminal():
    """Sem isto o Ctrl+C digitado no pty nao vira SIGINT."""
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


class Terminal:
    def __init__(self, args, env):
        master, slave = pty.openpty()
        self.fd = master
        self.text = ""
        self.process = subprocess.Popen(
            [sys.executable, "-m", "villanav.cli", *args], cwd=ROOT, env=env,
            stdin=slave, stdout=slave, stderr=slave, preexec_fn=_controlling_terminal)
        os.close(slave)

    def read(self, seconds=0.2):
        if select.select([self.fd], [], [], seconds)[0]:
            try:
                self.text += os.read(self.fd, 4096).decode("utf-8", "replace")
            except OSError:
                time.sleep(seconds)

    def expect(self, fragment, timeout=60, after=0):
        end = time.monotonic() + timeout
        while fragment not in self.text[after:]:
            assert time.monotonic() < end, f"esperando {fragment!r}:\n{self.text[-3000:]}"
            self.read()

    def type(self, text):
        os.write(self.fd, text.encode())

    def answer(self, replies):
        mark = 0
        for reply in replies:
            self.expect("(s/N) " if reply != "v" else "qualquer outra", after=mark)
            mark = len(self.text)
            time.sleep(0.3)
            self.type(reply + "\n")
        return mark

    def wait(self, timeout=60):
        end = time.monotonic() + timeout
        while self.process.poll() is None and time.monotonic() < end:
            self.read()
        self.read()
        return self.process.poll()


def terminal(flight, routine):
    env = dict(os.environ)
    return Terminal(["run", str(routine), "--perfil", str(flight.profile)], env)


GROUPS = 5     # GPS, Bateria, Failsafes, Radio, Rotina


def test_negar_um_grupo_nao_arma(tmp_path):
    with Flight(tmp_path) as f:
        t = terminal(f, f.write_routine("drone.decolar(altura_m=4)\ndrone.pousar()"))
        t.expect("(s/N) ")
        t.type("\n")                      # ENTER = Nao
        assert t.wait() == 1 and "Nada foi armado" in t.text


def test_enter_repetido_nao_confirma_o_voo(tmp_path):
    with Flight(tmp_path) as f:
        t = terminal(f, f.write_routine("drone.decolar(altura_m=4)\ndrone.pousar()"))
        t.answer(["s"] * GROUPS)
        t.expect("qualquer outra")
        time.sleep(0.3)
        t.type("s\n")                     # a mesma tecla dos grupos nao basta
        assert t.wait() == 1 and "Cancelado" in t.text


def test_fluxo_completo_com_ctrl_c_no_terminal(tmp_path):
    with Flight(tmp_path) as f:
        t = terminal(f, f.write_routine(
            "drone.decolar(altura_m=4)\ndrone.esperar(segundos=90)\ndrone.pousar()"))
        t.answer(["s"] * GROUPS + ["v"])
        t.expect("bloco esperar", 90)
        pilot = f.sitl.open_pilot()
        assert pilot.armed
        t.type("\x03")                    # Ctrl+C de verdade, pelo terminal
        t.expect("LAND enviado, aguardando confirmacao", 15)
        t.expect("LAND confirmado. Ctrl+C novamente para sair.", 20)
        time.sleep(0.5)
        t.type("\x03")
        assert t.wait(20) == 1 and "acompanhamento encerrado" in t.text
        end = time.monotonic() + 60
        while pilot.armed and time.monotonic() < end:
            time.sleep(0.2)
        assert not pilot.armed and pilot.mode_number == 9


def test_ctrl_c_imediato_apos_confirmar_nao_se_perde(tmp_path):
    with Flight(tmp_path) as f:
        t = terminal(f, f.write_routine(
            "drone.decolar(altura_m=4)\ndrone.esperar(segundos=90)\ndrone.pousar()"))
        t.answer(["s"] * GROUPS + ["v"])
        t.expect("missao iniciada", 30)
        t.type("\x03")
        t.expect("fim:", 90)
        assert t.wait(20) == 1 and ("abortado" in t.text or "bloqueado" in t.text), \
            t.text[-2000:]
        pilot = f.sitl.open_pilot()
        time.sleep(3)
        assert not pilot.armed or pilot.mode_number == 9


def test_sem_terminal_nao_arma(tmp_path):
    with Flight(tmp_path) as f:
        path = f.write_routine("drone.decolar(altura_m=4)")
        result = subprocess.run(
            [sys.executable, "-m", "villanav.cli", "run", str(path), "--perfil",
             str(f.profile)], cwd=ROOT, input="s\ns\ns\ns\ns\nv\n", capture_output=True,
            text=True, timeout=90)
        assert result.returncode == 1 and "terminal interativo" in result.stdout
