# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Contrato de um bloco e registro dos blocos disponiveis.

Um bloco recebe um contexto (ctx) com ctx.vehicle, uma fachada restrita que impoe os limites
da rotina. Blocos nao recebem acesso a armar nem a conexao MAVLink.
"""

from dataclasses import dataclass


class BlockError(RuntimeError):
    """Falha de um bloco (parametro invalido, tempo esgotado, condicao nao atendida)."""


class LimitExceeded(BlockError):
    """O comando passaria dos limites declarados pela rotina."""


class Aborted(BaseException):
    """A rotina foi abortada. Deriva de BaseException para um 'except Exception' nao engolir."""


@dataclass
class NoParams:
    pass


class Block:
    name = None
    Params = NoParams
    requires = frozenset()
    timeout_s = 60.0           # tempo limite imposto pelo supervisor

    def timeout(self, params):
        return self.timeout_s

    def plan(self, params, ctx):
        """Sem conectar: devolve {'altura_m': ..., 'deslocamento_m': ...} previstos."""
        return {}

    def run(self, params, ctx):
        """A acao do bloco. Para esperar, use ctx.sleep ou ctx.wait_for: assim uma abortagem
        consegue interromper o bloco."""
        raise NotImplementedError

    def cancel(self, ctx):
        """Deixa o veiculo parado."""
        ctx.vehicle.hold()


REGISTRY = {}


def register(cls):
    """Decorador: torna o bloco disponivel como drone.<name>(...)."""
    if not (isinstance(cls, type) and issubclass(cls, Block)) or not cls.name:
        raise BlockError("register() espera uma subclasse de Block com 'name'")
    if not cls.name.isidentifier() or cls.name.startswith("_"):
        raise BlockError(f"nome de bloco invalido: {cls.name!r}")
    current = REGISTRY.get(cls.name)
    if current is not None and current.__qualname__ != cls.__qualname__:
        raise BlockError(f"ja existe um bloco chamado '{cls.name}'")
    REGISTRY[cls.name] = cls
    return cls
