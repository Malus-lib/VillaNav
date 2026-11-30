# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""check e run nao abrem a porta com missao ou captura em andamento (sem voo)."""

import os
import time

import pytest

from villanav import cli
from villanav.core import launch, port, session
from villanav.flight import pymavlink_adapter

PROFILE = "profiles/vehicles/sitl_quad.yaml"
CHECK = ["check", "--perfil", PROFILE]
RUN = ["run", "rotinas/quadrado.py", "--perfil", PROFILE]


@pytest.fixture(autouse=True)
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path))
    monkeypatch.setattr(port, "service", lambda question: "")
    monkeypatch.setattr(pymavlink_adapter, "PymavlinkAdapter",
                        lambda *a, **k: pytest.fail("abriu a porta"))
    return tmp_path


def capture(runs, **change):
    state = {"updated": time.time(), "pid": os.getpid(), "status": "pronta", **change}
    session.write_json(str(runs / "capture.json"), state)


@pytest.mark.parametrize("command", [CHECK, RUN], ids=["check", "run"])
def test_recusa_com_missao_em_andamento(runs, capsys, command):
    lock = session.Lock(str(runs / "mission.lock"), "missao")
    assert lock.acquire()
    try:
        assert cli.main(command) == 1
        assert "Ja ha uma missao em andamento" in capsys.readouterr().out
    finally:
        lock.release()


@pytest.mark.parametrize("command", [CHECK, RUN], ids=["check", "run"])
def test_recusa_com_a_captura_rodando(runs, capsys, command):
    capture(runs)
    assert cli.main(command) == 1
    assert "a captura esta rodando" in capsys.readouterr().out


def test_servico_ativo_em_outra_pasta_tambem_conta(monkeypatch):
    monkeypatch.setattr(port, "service", lambda question: "active")
    with pytest.raises(launch.Refused, match="captura"):
        launch.ensure_port_free()


@pytest.mark.parametrize("change", [{"status": "encerrada"}, {"updated": 0},
                                    {"pid": 2 ** 22 + 1}])
def test_captura_que_ja_parou_nao_bloqueia(runs, change):
    capture(runs, **change)
    launch.ensure_port_free()


def test_a_captura_nao_abre_a_porta_nem_cria_pasta_durante_um_voo(runs, tmp_path_factory, capsys):
    folder = tmp_path_factory.mktemp("camera")
    profile = folder / "perfil.yaml"
    profile.write_text(open(PROFILE).read() + f'camera: {{fonte: "{folder}"}}\n')
    lock = session.Lock(str(runs / "mission.lock"), "missao")
    assert lock.acquire()
    try:
        assert cli.main(["captura", "--perfil", str(profile)]) == 1
        assert "captura nao iniciada" in capsys.readouterr().out
        assert [p.name for p in runs.iterdir()] == ["mission.lock"]
    finally:
        lock.release()
