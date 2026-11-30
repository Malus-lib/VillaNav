# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""O UNICO caminho para iniciar um voo, comum a linha de comando e as outras telas.

    precheck()  sem conectar: limites, porta serial, outra missao ou captura
    preflight() conecta so para ler; nada e armado
    (a tela mostra o relatorio e colhe a confirmacao do operador)
    start()     grava o pedido e inicia a missao em processo separado
    attach()    reconecta ao acompanhamento de uma missao

Este modulo nao imprime nada e nao conhece nenhuma tela.
"""

import os
import subprocess
import sys
import time

from villanav.core import port, session
from villanav.core.capabilities import build_services
from villanav.core.log import EventLog
from villanav.core.monitor import Monitor, pid_alive
from villanav.core.routine import file_digest
from villanav.safety.confirm import VALID_S
from villanav.safety.diagnose import serial_problem
from villanav.safety.preflight import offline_report, run_preflight


class Refused(Exception):
    """O voo nao pode seguir. report: o relatorio, quando ha um para mostrar."""

    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report


def precheck(profile, header):
    """Recusas que nao precisam do veiculo."""
    report = offline_report(profile, header)
    if not report.ok:
        raise Refused("\nA rotina passa dos limites do perfil. Nada foi conectado.", report)
    problem = serial_problem(profile.device)
    if problem:
        raise Refused(problem)


def ensure_no_mission():
    lock = session.Lock(os.path.join(session.runs_root(), "mission.lock"), "run")
    if not lock.acquire():
        raise Refused(f"Ja ha uma missao em andamento: {lock.holder}. Use 'villanav acompanhar'.")
    lock.release()


def ensure_port_free():
    """Recusa abrir a porta da Pixhawk com missao ou captura em andamento (decisao do autor)."""
    ensure_no_mission()
    reason = port.capture_holds_port()
    if reason:
        raise Refused(reason)


def preflight(profile, header):
    """(relatorio, instante da leitura). Conecta, le e fecha."""
    from villanav.flight.pymavlink_adapter import PymavlinkAdapter

    services = build_services(profile, header, EventLog(), None)
    vehicle = PymavlinkAdapter(profile.device, profile.baud)
    try:
        vehicle.connect()
        report = run_preflight(vehicle, profile, header, services.checks)
        read_at = time.monotonic()
    finally:
        vehicle.close()
        services.close()
    return report, read_at


def start(loaded, profile_path, plugins, report, read_at, out=print):
    """Inicia a missao CONFIRMADA pelo operador e devolve o Monitor dela.

    Quem chama e responsavel por ter colhido a confirmacao. Aqui se recusa relatorio reprovado
    ou lido ha mais de VALID_S segundos. O Monitor ja volta guardando os Ctrl+C: isso e feito
    ANTES de a missao ser iniciada, para nenhum se perder nem encerrar a tela com o drone no ar.
    """
    if not report.ok:
        raise Refused(f"\nPreflight reprovado ({len(report.failures())}). Nada foi armado.",
                      report)
    if time.monotonic() - read_at > VALID_S:
        raise Refused(f"Os valores foram lidos ha mais de {VALID_S:.0f} s. Rode de novo.")
    ensure_port_free()          # a captura pode ter comecado durante a confirmacao
    run_dir = session.new_run_dir(loaded.header.nome)
    session.write_json(os.path.join(run_dir, "job.json"), {
        "routine": loaded.path, "routine_digest": loaded.digest,
        "profile": os.path.abspath(profile_path), "profile_digest": file_digest(profile_path),
        "plugins": os.path.abspath(plugins) if plugins else None,
        "confirmed_at": time.time()})
    monitor = Monitor(run_dir, out=out)
    monitor.capture_ctrl_c()                       # ANTES do Popen
    try:
        with open(os.path.join(run_dir, "mission.log"), "w") as output:
            monitor.process = subprocess.Popen(
                [sys.executable, "-m", "villanav.core.mission", run_dir],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                start_new_session=True)
        session.set_latest(run_dir)
    except BaseException:
        if monitor.process is None:                # sem missao, devolve o Ctrl+C
            monitor.release()
        raise
    return monitor


def attach(run_dir=None, out=print):
    """(Monitor, em_andamento) da missao pedida ou da ultima; (None, False) se nao ha."""
    run_dir = run_dir or session.latest()
    if not run_dir:
        return None, False
    state = session.read_json(os.path.join(run_dir, "state.json"))
    running = bool(state and not state.get("final") and pid_alive(state.get("pid")))
    return Monitor(run_dir, out=out), running
