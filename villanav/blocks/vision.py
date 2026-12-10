# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Blocos de visao: procurar_aruco, procurar_cor, procurar (modelo neural) e centralizar.

'centralizar' supoe a camera apontada para baixo, com o topo da imagem para a frente do
drone. Camera montada girada: 'camera.rotacao_graus' no perfil, em graus no sentido horario
visto de cima (90 = o topo da imagem aponta para a direita do drone).
'ganho' e 'tolerancia' dependem do drone e da camera: ajuste aos seus.
"""

import math
from dataclasses import dataclass

from villanav.blocks.base import Block, BlockError, register
from villanav.vision.detector import Detection

LOST_AFTER_S = 2.0
GOOD_FRAMES = 5


@dataclass
class Target(Detection):
    """Alvo encontrado pela visao. Guarda em 'find' a busca que o achou, para o
    'centralizar' repeti-la nas imagens seguintes, com o drone em movimento."""
    find: object = None      # f(imagem) -> [Detection]


def _simulated(ctx):
    """Resultado escolhido em 'run --simular', ou None numa execucao real."""
    return ctx.services.get("simulacao")


def _camera(ctx):
    camera = ctx.services.get("camera")
    if camera is None:
        raise BlockError("a rotina precisa declarar exige={'camera'}")
    return camera


def _search(ctx, find, timeout_s, label):
    """Procura ate o tempo limite. Devolve Target ou None."""
    if _simulated(ctx) is not None:
        if _simulated(ctx) != "achou":
            ctx.log.event(f"'{label}' nao encontrado (simulado)")
            return None
        ctx.log.event(f"alvo '{label}' encontrado (simulado)")
        return Target(label, 1.0, (300, 220, 340, 260), (640, 480), find)
    camera = _camera(ctx)
    end = _now() + timeout_s
    while True:
        ctx.check()
        found = find(camera.read("video").image)
        if found:
            best = max(found, key=lambda d: (d.confidence,
                                             (d.box[2] - d.box[0]) * (d.box[3] - d.box[1])))
            ctx.log.event(f"alvo '{best.cls}' encontrado (confianca {best.confidence:.2f})")
            return Target(best.cls, best.confidence, best.box, best.size, find)
        if _now() >= end:
            ctx.log.event(f"'{label}' nao encontrado em {timeout_s:g} s")
            return None
        ctx.sleep(0.05)


def _now():
    import time
    return time.monotonic()


@dataclass
class ArucoParams:
    id: int = None
    tempo_limite_s: float = 10.0
    dicionario: str = "DICT_4X4_50"


@register
class FindAruco(Block):
    name = "procurar_aruco"
    Params = ArucoParams
    requires = frozenset({"camera"})

    def timeout(self, p):
        return p.tempo_limite_s + 10.0

    def run(self, p, ctx):
        def find(image):
            from villanav.vision.classic import find_aruco
            return [d for d in find_aruco(image, p.dicionario)
                    if p.id is None or d.cls == str(p.id)]

        return _search(ctx, find, p.tempo_limite_s, f"aruco {p.id}")


@dataclass
class ColorParams:
    cor: str
    tempo_limite_s: float = 10.0
    area_minima: float = 0.002      # fracao da imagem


@register
class FindColor(Block):
    name = "procurar_cor"
    Params = ColorParams
    requires = frozenset({"camera"})

    def timeout(self, p):
        return p.tempo_limite_s + 10.0

    def run(self, p, ctx):
        def find(image):
            from villanav.vision.classic import COLORS, find_color
            custom = getattr(ctx.services.get("camera"), "colors", {})
            return find_color(image, p.cor, p.area_minima, {**COLORS, **custom})

        return _search(ctx, find, p.tempo_limite_s, p.cor)


@dataclass
class DetectParams:
    modelo: str
    classe: str
    tempo_limite_s: float = 15.0
    confianca: float = 0.5


@register
class Detect(Block):
    """Deteccao com um modelo declarado em ROTINA.modelos."""
    name = "procurar"
    Params = DetectParams
    requires = frozenset({"camera", "detector"})

    def timeout(self, p):
        return p.tempo_limite_s + 30.0

    def run(self, p, ctx):
        if _simulated(ctx) is None:
            models = ctx.services.get("detector")
            if p.modelo not in models:
                raise BlockError(f"modelo '{p.modelo}' nao declarado em ROTINA.modelos")
            detector = models[p.modelo]

        def find(image):
            return [d for d in detector.infer(image)
                    if d.cls == p.classe and d.confidence >= p.confianca]

        return _search(ctx, find, p.tempo_limite_s, p.classe)


def image_to_body(dx, dy, rotation_deg):
    """Deslocamento na imagem -> (frente, direita) no drone, camera para baixo."""
    forward, right = -dy, dx
    a = math.radians(rotation_deg)
    return (forward * math.cos(a) - right * math.sin(a),
            forward * math.sin(a) + right * math.cos(a))


def center_velocity(dx, dy, rotation_deg, max_speed_ms, gain):
    """(frente, direita) em m/s: proporcional ao erro, nunca acima da velocidade maxima."""
    forward, right = image_to_body(dx, dy, rotation_deg)
    error = math.hypot(forward, right)
    if error == 0.0:
        return 0.0, 0.0
    scale = max_speed_ms * min(1.0, gain * error) / error
    return forward * scale, right * scale


@dataclass
class CenterParams:
    alvo: object
    velocidade_max_ms: float = 0.4
    tolerancia: float = 0.08        # erro aceito: 8% da distancia do centro ate a borda
    tempo_limite_s: float = 30.0
    # quao cedo usa a velocidade maxima: com 2, ja a usa quando o alvo esta a meio caminho
    # entre o centro e a borda da imagem
    ganho: float = 2.0


@register
class Center(Block):
    """Anda devagar ate o alvo ficar no meio da imagem. Devolve True se conseguiu."""
    name = "centralizar"
    Params = CenterParams
    requires = frozenset({"camera"})

    def timeout(self, p):
        return p.tempo_limite_s + 15.0

    def run(self, p, ctx):
        if p.alvo is None or not isinstance(p.alvo, Target):
            raise BlockError("centralizar() precisa de um alvo devolvido por procurar...()")
        if p.ganho <= 0:
            raise BlockError("centralizar(): 'ganho' deve ser maior que zero")
        if _simulated(ctx) is not None:
            ctx.log.event("centralizado (simulado)")
            return True
        ctx.vehicle.check_speed(p.velocidade_max_ms)
        camera = _camera(ctx)
        rotation = camera.rotation_deg
        previous = p.alvo.center
        end, last_seen, good = _now() + p.tempo_limite_s, _now(), 0
        try:
            while _now() < end:
                ctx.check()
                frame = camera.read("video")
                found = p.alvo.find(frame.image) if _now() - frame.t < 1.0 else []
                if not found:
                    ctx.vehicle.hold()
                    good = 0
                    if _now() - last_seen > LOST_AFTER_S:
                        ctx.log.event("alvo perdido: parado")
                        return False
                    ctx.sleep(0.1)
                    continue
                last_seen = _now()
                target = min(found, key=lambda d: math.dist(d.center, previous))
                previous = target.center
                dx, dy = target.offset
                if max(abs(dx), abs(dy)) <= p.tolerancia:
                    ctx.vehicle.hold()
                    good += 1
                    if good >= GOOD_FRAMES:
                        ctx.log.event("alvo centralizado")
                        return True
                    ctx.sleep(0.1)
                    continue
                good = 0
                forward, right = center_velocity(dx, dy, rotation, p.velocidade_max_ms, p.ganho)
                ctx.vehicle.velocity(forward, right, 0.0)
                ctx.sleep(0.1)
            ctx.log.event("tempo esgotado sem centralizar")
            return False
        finally:
            if not ctx.cancelled:
                ctx.vehicle.hold()
