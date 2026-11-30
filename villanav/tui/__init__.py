# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Interface de terminal (TUI), vista por SSH. Extra opcional: pip install villanav[tui].

E uma tela sobre o que ja existe (villanav.core.launch e o Monitor); nao e um segundo caminho
para voar. O resto do pacote nao importa este modulo, e este modulo so importa o Textual
quando a tela e aberta.
"""

import os
import signal
import sys

MSG_NO_TEXTUAL = "a TUI precisa do Textual: pip install villanav[tui]"
MSG_STILL_FLYING = ("\nA TUI fechou, mas a MISSAO CONTINUA. Use 'villanav acompanhar' "
                    "(Ctrl+C comanda LAND) ou o radio.")


def run(project=None):
    """Abre a TUI na pasta do projeto. Devolve o codigo de saida."""
    if project:
        if not os.path.isdir(project):
            print(f"pasta de projeto nao encontrada: {project}")
            return 2
        os.chdir(project)               # runs/ e caminhos relativos, como na linha de comando
    # Ctrl+C como sinal de verdade, o mesmo caminho da linha de comando (ver PLANO_TUI)
    os.environ["TEXTUAL_ALLOW_SIGNALS"] = "1"
    try:
        from villanav.tui.app import VillaNavApp
    except ImportError as exc:
        if (exc.name or "").split(".")[0] != "textual":
            raise
        print(MSG_NO_TEXTUAL)
        return 1
    from villanav.core import launch

    monitor, running = launch.attach(out=lambda _line: None)
    app = VillaNavApp(os.getcwd(), monitor, running)
    # Ctrl+Z e Ctrl+\ parariam ou matariam a tela no meio de um voo (o Textual repoe o do
    # Ctrl+Z ao abrir; ele e bloqueado de novo em app.on_mount)
    previous = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGTSTP, signal.SIGQUIT)}
    previous[signal.SIGINT] = signal.getsignal(signal.SIGINT)
    # ANTES de abrir a tela: nenhum Ctrl+C se perde nem derruba o terminal. O tratador da tela
    # vem primeiro; o do Monitor (voo) o substitui e depois o devolve.
    signal.signal(signal.SIGINT, lambda _sig, _frame: app.operator_interrupt())
    if running:
        monitor.capture_ctrl_c()
    try:
        app.run()
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
        if app.mission_running():
            print(MSG_STILL_FLYING, file=sys.stderr)
    return app.return_code or 0
