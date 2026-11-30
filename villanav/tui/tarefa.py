# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Um comando rodando fora da TUI: processo novo a cada vez (plugin alterado e recarregado)."""

import os
import signal
import subprocess
import sys
import tempfile


class Job:
    """Nao bloqueia: a tela pergunta por poll(). Fora do grupo do terminal, para o Ctrl+C da
    tela nao derrubar o comando pela metade."""

    def __init__(self, args, module="villanav.cli", cwd=None):
        self._out = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [sys.executable, "-m", module, *args], cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=self._out, stderr=subprocess.STDOUT, start_new_session=True)
        self.output = None
        self.code = None

    def poll(self):
        """True quando terminou (output e code preenchidos)."""
        if self.code is not None:
            return True
        code = self.process.poll()
        if code is None:
            return False
        self._out.seek(0)
        self.output = self._out.read().decode("utf-8", "replace")
        self._out.close()
        self.code = code
        return True

    def kill(self):
        if self.code is None and self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except OSError:
                pass
            self.process.wait(5)
