# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Carrega blocos do usuario: arquivos .py da pasta plugins/ e entry points
'villanav.blocks'. Nenhuma mudanca no nucleo e necessaria.

ATENCAO: um plugin e codigo Python com acesso total ao sistema. So instale o que confia.
"""

import glob
import hashlib
import importlib.util
import os
import sys
from importlib import metadata


class PluginError(ValueError):
    pass


def load_plugins(directory=None):
    """Importa os plugins. directory: pasta com .py (padrao: ./plugins, se existir)."""
    directory = os.path.abspath(directory or "plugins")
    loaded = []
    for path in sorted(glob.glob(os.path.join(directory, "*.py"))):
        if os.path.basename(path).startswith("_"):
            continue
        digest = hashlib.sha256(path.encode()).hexdigest()[:12]
        name = f"villanav_plugin_{digest}"
        if name in sys.modules:
            continue
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            del sys.modules[name]
            raise PluginError(f"plugin {os.path.basename(path)}: "
                              f"{type(exc).__name__}: {exc}") from exc
        loaded.append(path)
    for entry in metadata.entry_points(group="villanav.blocks"):
        try:
            entry.load()
        except Exception as exc:
            raise PluginError(f"plugin {entry.name}: {type(exc).__name__}: {exc}") from exc
        loaded.append(entry.name)
    return loaded
