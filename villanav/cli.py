# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Entrada unica do VillaNav."""

import argparse
import sys

from villanav import __version__
from villanav.flight.adapter import FlightError
from villanav.safety.profile import ProfileError, load_profile


def cmd_check(args):
    from villanav.flight.pymavlink_adapter import PymavlinkAdapter
    from villanav.safety.diagnose import serial_problem
    from villanav.safety.preflight import run_preflight

    profile = load_profile(args.perfil)
    problem = serial_problem(profile.device)
    if problem:
        print(problem)
        return 1
    routine = services = None
    if args.rotina:
        from villanav.core.capabilities import build_services
        from villanav.core.log import EventLog
        from villanav.core.plugins import load_plugins
        from villanav.core.routine import load_routine
        load_plugins(args.plugins)
        routine = load_routine(args.rotina).header
        # as mesmas conferencias que o 'run' faz do que a rotina declara em 'exige'
        services = build_services(profile, routine, EventLog(), None)
    vehicle = PymavlinkAdapter(profile.device, profile.baud)
    try:
        try:
            vehicle.connect()
        except FlightError as exc:
            print(f"CONEXAO: {exc} — voo e captura indisponiveis — ver docs/instalacao.md")
            return 1
        report = run_preflight(vehicle, profile, routine,
                               services.checks if services else ())
    finally:
        vehicle.close()
        if services:
            services.close()
    print(report.render())
    if report.ok:
        print("\ncheck: nenhum impedimento encontrado (nada foi armado nem alterado)")
        return 0
    print(f"\ncheck: {len(report.failures())} impedimento(s); o voo esta bloqueado")
    return 1


def _load(args):
    from villanav.core.plugins import load_plugins
    from villanav.core.routine import load_routine
    load_plugins(args.plugins)
    return load_profile(args.perfil), load_routine(args.rotina)


def _dry_run(args, profile, loaded):
    from villanav.core.capabilities import build_services
    from villanav.core.log import EventLog
    from villanav.core.sim import simulate
    from villanav.safety.preflight import offline_report

    report = offline_report(profile, loaded.header)
    print(report.render())
    if not report.ok:
        print("\ndry-run: a rotina passa dos limites do perfil")
        return 1
    if not args.simular:
        services = build_services(profile, loaded.header, EventLog(), None)
        shown = len(report.items)
        for check in services.checks:
            check(report)
        services.close()
        for item in report.items[shown:]:
            print(f"  [{item.status:^5}] {item.name}: {item.value}")
        print("\ndry-run: " + ("rotina valida" if report.ok else "ha capacidades faltando"))
        return 0 if report.ok else 1
    from villanav.vision.simulated import simulated_services
    log = EventLog()
    try:
        trace = simulate(loaded, log, simulated_services(loaded.header, args.visao, profile))
    except Exception as exc:
        print(f"\ndry-run: a rotina falhou no simulador: {type(exc).__name__}: {exc}")
        return 1
    print("\nacoes e mensagens no drone simulado:")
    for line in trace:
        print(f"  - {line}")
    return 0


def cmd_run(args):
    import os
    import subprocess
    import time

    from villanav.core import session
    from villanav.core.capabilities import build_services
    from villanav.core.log import EventLog
    from villanav.core.monitor import Monitor
    from villanav.core.routine import file_digest
    from villanav.safety.confirm import confirm
    from villanav.safety.diagnose import serial_problem
    from villanav.safety.preflight import offline_report, run_preflight

    profile, loaded = _load(args)
    if args.dry_run or args.simular:
        return _dry_run(args, profile, loaded)
    report = offline_report(profile, loaded.header)
    if not report.ok:
        print(report.render())
        print("\nA rotina passa dos limites do perfil. Nada foi conectado.")
        return 1
    problem = serial_problem(profile.device)
    if problem:
        print(problem)
        return 1
    if loaded.header.ao_perder_ssh:
        print("AVISO: 'ao_perder_ssh' ainda NAO tem efeito (deteccao de presenca pendente).")
    lock = session.Lock(os.path.join(session.runs_root(), "mission.lock"), "run")
    if not lock.acquire():
        print(f"Ja ha uma missao em andamento: {lock.holder}. Use 'villanav acompanhar'.")
        return 1
    lock.release()

    from villanav.flight.pymavlink_adapter import PymavlinkAdapter
    services = build_services(profile, loaded.header, EventLog(), None)
    vehicle = PymavlinkAdapter(profile.device, profile.baud)
    try:
        vehicle.connect()
        report = run_preflight(vehicle, profile, loaded.header, services.checks)
        read_at = time.monotonic()
    finally:
        vehicle.close()
        services.close()
    if not report.ok:
        print(report.render())
        print(f"\nPreflight reprovado ({len(report.failures())}). Nada foi armado.")
        return 1
    for item in report.items:
        if item.group not in ("GPS", "Bateria", "Failsafes", "Radio", "Rotina"):
            print(f"  [{item.status:^5}] {item.group}: {item.name}: {item.value}")
    try:
        if not confirm(report, loaded.header.nome, read_at):
            return 1
    except KeyboardInterrupt:
        print("\nCancelado. Nada foi armado.")
        return 1

    run_dir = session.new_run_dir(loaded.header.nome)
    session.write_json(os.path.join(run_dir, "job.json"), {
        "routine": loaded.path, "routine_digest": loaded.digest,
        "profile": os.path.abspath(args.perfil), "profile_digest": file_digest(args.perfil),
        "plugins": os.path.abspath(args.plugins) if args.plugins else None,
        "confirmed_at": time.time()})
    monitor = Monitor(run_dir)
    monitor.capture_ctrl_c()
    with open(os.path.join(run_dir, "mission.log"), "w") as output:
        monitor.process = subprocess.Popen(
            [sys.executable, "-m", "villanav.core.mission", run_dir],
            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            start_new_session=True)
    session.set_latest(run_dir)
    print(f"\nmissao iniciada (log: {run_dir}). Ctrl+C comanda LAND.")
    return monitor.follow()


def cmd_follow(args):
    from villanav.core import session
    from villanav.core.monitor import Monitor, pid_alive

    run_dir = args.pasta or session.latest()
    if not run_dir:
        print("Nenhuma missao registrada.")
        return 1
    state = session.read_json(f"{run_dir}/state.json")
    if state and not state.get("final") and pid_alive(state.get("pid")):
        print("Reconectado a missao em andamento. Ctrl+C comanda LAND.")
    return Monitor(run_dir).follow()


def cmd_list(args):
    from villanav.core import drone  # noqa: F401  (registra os blocos)
    from villanav.blocks.base import REGISTRY
    from villanav.core.plugins import load_plugins
    load_plugins(args.plugins)
    print("Blocos disponiveis (drone.<nome>):")
    for name in sorted(REGISTRY):
        cls = REGISTRY[name]
        params = ", ".join(cls.Params.__dataclass_fields__)
        print(f"  {name}({params})")
    return 0


def cmd_bench(args):
    from villanav.bench import report
    from villanav.core.plugins import load_plugins

    load_plugins(args.plugins)
    try:
        result = report.run_bench(args.modelo, args.camera, args.carga, args.segundos)
    except Exception as exc:
        print(f"bench: falha ao medir: {type(exc).__name__}: {exc}")
        return 1
    print(report.render(result))
    print(f"\nrelatorio gravado em {report.save(result, args.saida)} (nada foi instalado)")
    return 0


def cmd_capture(args):
    import signal

    from villanav.capture.mode import CAMERA_COMPID, CaptureMode
    from villanav.core import session
    from villanav.core.log import EventLog
    from villanav.core.plugins import load_plugins
    from villanav.flight.pymavlink_adapter import PymavlinkAdapter
    from villanav.safety.diagnose import serial_problem
    from villanav.vision.services import camera_source

    load_plugins(args.plugins)               # antes: a camera pode vir de um plugin
    profile = load_profile(args.perfil)
    problem = serial_problem(profile.device)
    if problem:
        print(problem)
        return 1
    try:
        source = camera_source(profile)
    except ValueError as exc:
        print(f"captura indisponivel: {exc}")
        return 1
    directory = args.saida or session.new_run_dir("captura")

    class Echo(EventLog):
        def event(self, message, **data):
            print(message, flush=True)
            return super().event(message, **data)

    log = Echo(f"{directory}/events.jsonl")
    adapter = PymavlinkAdapter(profile.device, profile.baud, log=log, compid=CAMERA_COMPID)
    mode = CaptureMode(adapter, source, directory, log,
                       delay_s=float(profile.camera.get("atraso_s", 0.0)))
    mode.install_signals()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)      # segue sem sessao aberta (RF21)
    try:
        adapter.connect()
        if not mode.start():
            return 1
        mode.run()
        return 0
    finally:
        adapter.close()
        log.close()


def build_parser():
    parser = argparse.ArgumentParser(
        prog="villanav", description="Missoes para multirrotores ArduPilot no terminal.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="preflight somente leitura, sem armar")
    check.add_argument("--perfil", required=True, help="perfil de veiculo (YAML)")
    check.add_argument("--rotina",
                       help="confere tambem os limites e o que a rotina exige (camera, etc.)")
    check.add_argument("--plugins", help="pasta de plugins (padrao: ./plugins)")
    check.set_defaults(func=cmd_check)
    run = sub.add_parser("run", help="preflight, confirmacao e voo de uma rotina")
    run.add_argument("rotina", help="arquivo .py da rotina")
    run.add_argument("--perfil", required=True)
    run.add_argument("--plugins", help="pasta de blocos do usuario (padrao: ./plugins)")
    run.add_argument("--dry-run", action="store_true", help="valida sem conectar")
    run.add_argument("--simular", action="store_true",
                     help="executa contra um drone simulado em memoria, sem conectar")
    run.add_argument("--visao", choices=("achou", "nada"), default="nada",
                     help="resultado da visao no --simular")
    run.set_defaults(func=cmd_run)
    follow = sub.add_parser("acompanhar", help="reconecta ao andamento da ultima missao")
    follow.add_argument("pasta", nargs="?")
    follow.set_defaults(func=cmd_follow)
    bench = sub.add_parser("bench", help="mede o computador de bordo e sugere o que usar")
    bench.add_argument("--modelo", help="modelo ONNX para medir (padrao: carga sintetica)")
    bench.add_argument("--camera", help="fonte de camera a medir (arquivo, pasta, indice)")
    bench.add_argument("--carga", type=float, default=60.0,
                       help="segundos de carga em todos os nucleos (0 = pular)")
    bench.add_argument("--segundos", type=float, default=2.0, help="duracao de cada medida")
    bench.add_argument("--saida", default="profiles/boards")
    bench.add_argument("--plugins", help="pasta de plugins (padrao: ./plugins)")
    bench.set_defaults(func=cmd_bench)
    capture = sub.add_parser("captura", help="fotografa durante uma missao AUTO, sem comandar")
    capture.add_argument("--perfil", required=True)
    capture.add_argument("--saida", help="pasta das fotos (padrao: runs/<data>_captura)")
    capture.add_argument("--plugins", help="pasta de plugins (padrao: ./plugins)")
    capture.set_defaults(func=cmd_capture)
    listing = sub.add_parser("list", help="lista os blocos disponiveis")
    listing.add_argument("--plugins")
    listing.set_defaults(func=cmd_list)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ProfileError as exc:
        print(exc)
        return 2
    except ValueError as exc:          # rotina ou plugin invalido
        print(exc)
        return 2
    except FlightError as exc:
        print(f"FALHA: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
