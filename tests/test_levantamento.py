# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
import math

import pytest

from villanav.geo.survey import footprint, plan_survey


def test_cobertura_respeita_a_sobreposicao():
    width, length = footprint(10, 62.0, 0.75)
    assert width == pytest.approx(2 * 10 * math.tan(math.radians(31)))
    points = plan_survey(20, 30, 10, 62.0, 0.75, 0.75, 0.65)
    lanes = sorted({p[1] for p in points})
    along = sorted({p[0] for p in points})
    assert lanes[0] == 0 and lanes[-1] == pytest.approx(20)
    assert along[0] == 0 and along[-1] == pytest.approx(30)
    assert max(b - a for a, b in zip(lanes, lanes[1:])) <= width * 0.35 + 1e-9
    assert max(b - a for a, b in zip(along, along[1:])) <= length * 0.25 + 1e-9
    assert len(points) == len(lanes) * len(along)
    # zigue-zague: a segunda faixa comeca onde a primeira terminou
    assert points[len(along) - 1][0] == points[len(along)][0]


@pytest.mark.parametrize("args", [(0, 10, 10, 62, .75), (10, 10, 10, 200, .75),
                                  (500, 500, 2, 62, .75)])
def test_pedidos_invalidos(args):
    with pytest.raises(ValueError):
        plan_survey(*args)
