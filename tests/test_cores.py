# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Cores ajustaveis pelo dono no perfil (imagens geradas; nenhuma camera real)."""

import shutil
import textwrap

import pytest

from villanav.safety.profile import ProfileError, load_profile

PROFILE = "profiles/vehicles/sitl_quad.yaml"
ORANGE = "cores: {laranja: [[[11, 150, 100], [19, 255, 255]]]}"


def profile_with(tmp_path, text):
    path = tmp_path / "p.yaml"
    shutil.copy(PROFILE, path)
    with open(path, "a") as fh:
        fh.write(text + "\n")
    return str(path)


@pytest.mark.parametrize("text", [
    "cores: [vermelho]", "cores: {x: []}", "cores: {x: [[0, 0, 0]]}",
    "cores: {x: [[[0, 0, 0], [180, 255, 255]]]}", "cores: {x: [[[9, 0, 0], [5, 255, 255]]]}",
    "cores: {x: [[[0, 0, 0], [10, 255.5, 255]]]}",
])
def test_faixa_errada_recusa_o_perfil(tmp_path, text):
    with pytest.raises(ProfileError, match="cores"):
        load_profile(profile_with(tmp_path, text))


def test_cor_nova_do_perfil_chega_ao_bloco(tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from villanav.blocks.vision import FindColor
    from villanav.core.capabilities import build_services
    from villanav.core.log import EventLog
    from villanav.core.routine import load_routine
    from villanav.vision.classic import find_color

    image = np.full((480, 640, 3), 128, np.uint8)
    image[200:300, 300:400] = (0, 120, 255)                    # laranja (BGR)
    cv2.imwrite(str(tmp_path / "q.png"), image)
    path = profile_with(tmp_path, ORANGE + "\ncamera: {fonte: q.png}")
    with pytest.raises(ValueError, match="desconhecida"):
        find_color(image, "laranja")                            # nao e padrao
    routine = tmp_path / "r.py"
    routine.write_text(textwrap.dedent("""
        from villanav.core.routine import Limites, Rotina
        ROTINA = Rotina("c", Limites(8, 10, 1, 60), exige={"camera"})
        def executar(drone):
            pass
    """))
    services = build_services(load_profile(path), load_routine(str(routine)).header,
                              EventLog(), str(tmp_path))

    class Context:
        vehicle, log = None, EventLog()

        def __init__(self):
            self.services = services.objects

        def check(self):
            pass

        def sleep(self, seconds):
            pass

    block = FindColor()
    found = block.run(block.Params(cor="laranja", tempo_limite_s=1.0), Context())
    services.close()
    assert found is not None and found.cls == "laranja"
    assert found.box[0] == pytest.approx(300, abs=3)
