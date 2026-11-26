# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
import math

import pytest

from villanav import geo
from villanav.safety.diagnose import serial_problem
from villanav.safety.profile import ProfileError, load_profile

BASE = "profiles/vehicles/sitl_quad.yaml"


def test_perfis_do_projeto_carregam():
    assert load_profile(BASE).cells == 3
    assert load_profile("profiles/vehicles/exemplo.yaml").name == "meu_quad"


@pytest.mark.parametrize("old,new", [
    ("max_alt_m: 15", "max_alt_m: -1"), ("cells: 3", "cells: tres"),
    ("gps:", "gpss:"), ("name: sitl_quad", "name: x\nfailsafes: {outro: true}"),
])
def test_perfil_invalido_e_recusado(tmp_path, old, new):
    path = tmp_path / "p.yaml"
    path.write_text(open(BASE).read().replace(old, new))
    with pytest.raises(ProfileError):
        load_profile(str(path))


def test_geo_ida_e_volta():
    lat, lon = geo.offset_latlon(-22.0, -47.9, 12.0, -7.0)
    north, east = geo.north_east_m(-22.0, -47.9, lat, lon)
    assert math.isclose(north, 12.0, abs_tol=0.01) and math.isclose(east, -7.0, abs_tol=0.01)


def test_frente_do_drone_para_leste():
    north, east = geo.body_to_north_east(5.0, 0.0, 90.0)
    assert math.isclose(north, 0.0, abs_tol=1e-9) and math.isclose(east, 5.0)


def test_diagnostico_de_serial_inexistente():
    assert "nao existe" in serial_problem("/dev/ttyVILLANAV99")
    assert serial_problem("tcp:127.0.0.1:5760") is None
