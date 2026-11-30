# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""O caminho comum de inicio de voo e o step() do acompanhamento (sem voo)."""

import os
import signal
import subprocess
import time

import pytest

from villanav.core import launch, port, session
from villanav.core.monitor import ALERT, Monitor
from villanav.core.routine import load_routine
from villanav.safety.preflight import Report

PROFILE = "profiles/vehicles/sitl_quad.yaml"
ROUTINE = "rotinas/quadrado.py"


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))
    # a consulta ao servico de captura usa o subprocess que estes testes substituem
    monkeypatch.setattr(port, "service", lambda question: "")
    previous = signal.getsignal(signal.SIGINT)
    yield tmp_path
    signal.signal(signal.SIGINT, previous)


def good_report():
    report = Report()
    report.add("GPS", "x", True, "ok")
    return report


def start(report=None, read_at=None):
    return launch.start(load_routine(ROUTINE), PROFILE, None, report or good_report(),
                        time.monotonic() if read_at is None else read_at, out=lambda _: None)


def test_ctrl_c_ja_esta_guardado_quando_a_missao_inicia(runs, monkeypatch):
    seen = {}
    previous = signal.getsignal(signal.SIGINT)

    def fake_popen(*args, **kwargs):
        seen["handler"] = signal.getsignal(signal.SIGINT)
        os.kill(os.getpid(), signal.SIGINT)               # Ctrl+C no pior instante
        time.sleep(0.05)
        return type("P", (), {"poll": lambda self: None})()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monitor = start()
    assert seen["handler"] is not previous
    assert monitor._interrupts == 1 and monitor._handled == 0      # guardado, nao perdido
    monitor.release()
    assert signal.getsignal(signal.SIGINT) is previous


def test_falha_ao_iniciar_devolve_o_ctrl_c(runs, monkeypatch):
    previous = signal.getsignal(signal.SIGINT)

    def broken(*args, **kwargs):
        raise OSError("sem memoria")

    monkeypatch.setattr(subprocess, "Popen", broken)
    with pytest.raises(OSError):
        start()
    assert signal.getsignal(signal.SIGINT) is previous


@pytest.mark.parametrize("case", ["reprovado", "vencido"])
def test_nao_inicia_sem_relatorio_bom_e_recente(runs, monkeypatch, case):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("iniciou a missao"))
    report, read_at = good_report(), time.monotonic()
    if case == "reprovado":
        report.add("GPS", "y", False, "ruim")
    else:
        read_at -= 61
    with pytest.raises(launch.Refused):
        start(report, read_at)
    assert list(runs.iterdir()) == []


def run_with_state(runs, **state):
    run_dir = session.new_run_dir("t")
    session.write_json(os.path.join(run_dir, "state.json"),
                       {"updated": time.time(), "pid": os.getpid(), "phase": "executando",
                        "final": False, **state})
    return run_dir


def test_step_nao_imprime_e_devolve_o_que_mostrar(runs, capsys):
    printed = []
    monitor, running = launch.attach(run_with_state(runs, mode="GUIDED"), out=printed.append)
    step = monitor.step()
    assert running and step.code is None and step.alert is None
    assert any("[executando]" in line for line in step.lines)
    assert printed == [] and capsys.readouterr().out == ""


def test_interrupt_repassa_o_ctrl_c_a_missao(runs, monkeypatch):
    sent = []
    monitor = Monitor(run_with_state(runs))
    monitor.process = type("P", (), {"poll": lambda self: None})()
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    monitor.step()
    assert sent == []
    monitor.interrupt()
    step = monitor.step()
    assert sent == [(os.getpid(), signal.SIGINT)] and step.code is None
    assert any("LAND enviado" in line for line in step.lines)
    monitor.step()
    assert len(sent) == 1                                    # um por Ctrl+C


def test_alerta_fica_enquanto_a_missao_nao_responde(runs):
    monitor = Monitor(run_with_state(runs, updated=time.time() - 30))
    monitor.process = type("P", (), {"poll": lambda self: None})()
    first, second = monitor.step(), monitor.step()
    assert first.alert == second.alert == ALERT
    assert any(ALERT in line for line in first.lines)        # a linha repete so a cada 2 s
    assert not any(ALERT in line for line in second.lines)


def test_attach_sem_missao(runs):
    assert launch.attach() == (None, False)


def test_grupo_veiculo_so_com_checagens_desligadas():
    from villanav.safety.confirm import required_groups

    report = good_report()
    report.add("Veiculo", "autopiloto", True, "ok")
    report.add("Veiculo", "checagens de armamento", True, "nenhuma desativada")
    assert required_groups(report) == ("GPS",)
    report.add("Veiculo", "checagens de armamento", False, "desativadas", warn_only=True)
    assert required_groups(report) == ("Veiculo", "GPS")
