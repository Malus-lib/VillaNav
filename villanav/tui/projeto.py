# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""A pasta de projeto que a TUI mostra: rotinas, perfis, plugins e execucoes (so leitura)."""

import glob
import hashlib
import os
import re
import time
from dataclasses import dataclass

from villanav.core import session


@dataclass
class Item:
    path: str
    name: str
    when: str
    code: str       # comeco do sha256: confere se a versao copiada e a nova


def _item(path):
    with open(path, "rb") as fh:
        code = hashlib.sha256(fh.read()).hexdigest()[:6]
    when = time.strftime("%d/%m %H:%M", time.localtime(os.path.getmtime(path)))
    return Item(os.path.abspath(path), os.path.basename(path), when, code)


def _items(root, *patterns):
    found = []
    for pattern in patterns:
        found += [p for p in sorted(glob.glob(os.path.join(root, pattern)))
                  if not os.path.basename(p).startswith("_")]
    return [_item(p) for p in found]


def routines(root):
    return _items(root, "rotinas/*.py", "rotinas/*/*.py")


def profiles(root):
    return _items(root, "profiles/*.yaml", "profiles/vehicles/*.yaml")


def plugins(root):
    """Os mesmos que o villanav carrega sozinho: so os .py direto em plugins/."""
    return _items(root, "plugins/*.py")


def plugins_dir(root):
    return os.path.join(os.path.abspath(root), "plugins")


@dataclass
class Run:
    path: str
    when: str
    name: str
    phase: str
    duration: str
    photos: int


def _events(path):
    try:
        with open(os.path.join(path, "events.jsonl"), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return []
    import json

    records = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except ValueError:
            continue
    return records


def run_events(path, limit=500):
    lines = []
    for record in _events(path)[-limit:]:
        if record.get("kind") == "event":
            stamp = time.strftime("%H:%M:%S", time.localtime(record.get("t", 0)))
            lines.append(f"{stamp} {record.get('message')}")
    return lines


def runs(limit=50):
    """Execucoes de VILLANAV_RUNS, da mais nova para a mais antiga."""
    result = []
    for path in sorted(glob.glob(os.path.join(session.runs_root(), "*")), reverse=True):
        match = re.match(r"(\d{8}-\d{6})_(.+)$", os.path.basename(path))
        if not match or not os.path.isdir(path):
            continue
        state = session.read_json(os.path.join(path, "state.json")) or {}
        records = _events(path)
        stamps = [r["t"] for r in records if "t" in r]
        seconds = int(stamps[-1] - stamps[0]) if len(stamps) > 1 else 0
        moment = time.strptime(match.group(1), "%Y%m%d-%H%M%S")
        photos = len(glob.glob(os.path.join(path, "images", "*.jpg"))) \
            + len(glob.glob(os.path.join(path, "fotos", "images", "*.jpg")))
        name = match.group(2)
        phase = state.get("phase") or ("mapeamento" if name.startswith("captura") else "?")
        result.append(Run(path, time.strftime("%d/%m %H:%M", moment), name, phase,
                          f"{seconds // 60:02d}:{seconds % 60:02d}", photos))
        if len(result) >= limit:
            break
    return result
