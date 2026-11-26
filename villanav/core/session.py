# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Diretorio de uma execucao: estado atual, eventos e trava de missao unica."""

import fcntl
import json
import os
import time


def runs_root():
    return os.path.abspath(os.environ.get("VILLANAV_RUNS", "runs"))


def new_run_dir(name):
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:40]
    base = os.path.join(runs_root(), time.strftime("%Y%m%d-%H%M%S") + "_" + safe)
    path, n = base, 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}"
    os.makedirs(path)
    return path


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, default=str)
    os.replace(tmp, path)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def set_latest(run_dir):
    with open(os.path.join(runs_root(), "latest.txt"), "w") as fh:
        fh.write(run_dir)


def latest():
    try:
        with open(os.path.join(runs_root(), "latest.txt")) as fh:
            path = fh.read().strip()
    except OSError:
        return None
    return path if os.path.isdir(path) else None


class Lock:
    """Trava exclusiva entre processos, liberada sozinha se o processo morrer."""

    def __init__(self, path, owner):
        self.path = path
        self.owner = owner
        self._fh = None

    def acquire(self):
        """True se conseguiu; senao False e self.holder diz quem esta com a trava."""
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fh = open(self.path, "a+")
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.seek(0)
            self.holder = fh.read().strip() or "outro processo"
            fh.close()
            return False
        fh.seek(0)
        fh.truncate()
        fh.write(f"{self.owner} (pid {os.getpid()})")
        fh.flush()
        self._fh = fh
        return True

    def release(self):
        if self._fh:
            self._fh.close()
            self._fh = None
