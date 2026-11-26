# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Rotinas em Python: cabecalho (ROTINA) e funcao executar(drone).

ATENCAO: carregar uma rotina executa o codigo dela. So use arquivos em que voce confia.
"""

import hashlib
import importlib.util
import os
import sys
from dataclasses import dataclass, field

EM_FALHA = ("pousar", "rtl", "pairar")


class RoutineError(ValueError):
    pass


@dataclass
class Limites:
    altura_max_m: float
    distancia_max_m: float
    velocidade_max_ms: float
    duracao_max_s: float

    def __post_init__(self):
        for name, value in vars(self).items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0 \
                    or value == float("inf"):
                raise RoutineError(f"limite '{name}' deve ser um numero positivo")


@dataclass
class Rotina:
    nome: str
    limites: Limites
    exige: set = field(default_factory=set)
    modelos: dict = field(default_factory=dict)
    em_falha: str = "pousar"
    ao_perder_ssh: str = None    # reservado: a deteccao de presenca ainda nao existe
    pasta: str = field(default=None, init=False)   # preenchida ao carregar o arquivo

    def __post_init__(self):
        if not isinstance(self.nome, str) or not self.nome.strip():
            raise RoutineError("a rotina precisa de um nome")
        if not isinstance(self.limites, Limites):
            raise RoutineError("'limites' deve ser Limites(...)")
        if self.em_falha not in EM_FALHA:
            raise RoutineError(f"'em_falha' deve ser um de: {', '.join(EM_FALHA)}")
        if self.ao_perder_ssh not in (None, "pousar", "rtl"):
            raise RoutineError("'ao_perder_ssh' deve ser 'pousar' ou 'rtl' (nao ha 'continuar')")
        self.exige = set(self.exige)


@dataclass
class LoadedRoutine:
    header: Rotina
    run: object
    path: str
    digest: str


def file_digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load_routine(path):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise RoutineError(f"rotina nao encontrada: {path}")
    digest = file_digest(path)
    name = f"villanav_rotina_{digest[:12]}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RoutineError("a rotina deve ser um arquivo .py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except RoutineError:
        raise
    except Exception as exc:
        raise RoutineError(f"a rotina nao importa: {type(exc).__name__}: {exc}") from exc
    header = getattr(module, "ROTINA", None)
    run = getattr(module, "executar", None)
    if not isinstance(header, Rotina):
        raise RoutineError("falta 'ROTINA = Rotina(...)' na rotina")
    if not callable(run):
        raise RoutineError("falta a funcao 'executar(drone)' na rotina")
    header.pasta = os.path.dirname(path)      # modelos sao relativos a ela
    return LoadedRoutine(header, run, path, digest)
