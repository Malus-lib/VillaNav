# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Preflight para a TUI, em processo separado: mesmas funcoes da linha de comando, saida JSON.

    python -m villanav.tui.auxiliar preflight PERFIL ROTINA PASTA_DE_PLUGINS
"""

import json
import sys

from villanav.core import launch
from villanav.core.plugins import load_plugins
from villanav.core.routine import file_digest, load_routine
from villanav.safety.profile import load_profile
from villanav.tui import mapa

MARK = "VILLANAV-JSON "


def preflight(profile_path, routine_path, plugins):
    load_plugins(plugins)
    profile = load_profile(profile_path)
    loaded = load_routine(routine_path)
    header = loaded.header
    limits = header.limites
    result = {
        "routine": {"path": loaded.path, "digest": loaded.digest, "nome": header.nome,
                    "alt": limits.altura_max_m, "dist": limits.distancia_max_m,
                    "vel": limits.velocidade_max_ms, "dur": limits.duracao_max_s,
                    "em_falha": header.em_falha, "ao_perder_ssh": header.ao_perder_ssh},
        "profile_digest": file_digest(profile_path), "refused": None, "items": [],
        "read_at": None}
    try:
        launch.precheck(profile, header)
        launch.ensure_no_mission()
        busy = mapa.capture_holds_port()
        if busy:
            raise launch.Refused(busy)
        report, result["read_at"] = launch.preflight(profile, header)
    except launch.Refused as refused:
        result["refused"] = str(refused).strip()
        report = refused.report
    if report is not None:
        result["items"] = [item.as_dict() for item in report.items]
    return result


def main(argv):
    try:
        if argv[0] != "preflight":
            raise ValueError("comando desconhecido")
        result = preflight(*argv[1:4])
    except Exception as exc:        # perfil, rotina, plugin ou conexao: vira texto na tela
        result = {"refused": f"{type(exc).__name__}: {exc}", "items": []}
    print(MARK + json.dumps(result, default=str))
    return 0


def parse(output):
    for line in reversed((output or "").splitlines()):
        if line.startswith(MARK):
            return json.loads(line[len(MARK):])
    return {"refused": "o preflight nao respondeu: " + (output or "")[-300:], "items": []}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
