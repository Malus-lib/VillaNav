# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Interface do adaptador de voo e erros. So o adaptador concreto importa pymavlink."""

import abc


class FlightError(Exception):
    """Falha de voo: comando recusado, sem resposta, tempo esgotado."""


class PilotTookOver(FlightError):
    """O modo mudou sem pedido do VillaNav (piloto ou failsafe). Nada mais e enviado."""


class UnexpectedDisarm(FlightError):
    """Desarme que o VillaNav nao pediu. Nunca rearmar."""


class MotionInhibited(FlightError):
    """A rotina perdeu o direito de comandar (abortada pelo supervisor)."""


class CommandRejected(FlightError):
    def __init__(self, what, result, notes=()):
        self.what = what
        self.result = result
        self.notes = list(notes)
        text = f"{what}: " + ("sem resposta do autopiloto" if result is None
                              else f"recusado (MAV_RESULT={result})")
        if self.notes:
            text += " | " + " | ".join(self.notes)
        super().__init__(text)


class FlightAdapter(abc.ABC):
    """Operacoes minimas. Nao ha armamento forcado em nenhuma implementacao."""

    @abc.abstractmethod
    def connect(self, timeout=30.0): ...

    @abc.abstractmethod
    def telemetry(self): ...

    @abc.abstractmethod
    def get_param(self, name, timeout=3.0): ...

    @abc.abstractmethod
    def set_mode(self, name, timeout=5.0): ...

    @abc.abstractmethod
    def arm(self): ...

    @abc.abstractmethod
    def takeoff(self, alt_m): ...

    @abc.abstractmethod
    def goto_global(self, lat, lon, alt_rel_m, heading_deg): ...

    @abc.abstractmethod
    def velocity_body(self, forward, right, down, yaw_rate_deg=0.0): ...

    @abc.abstractmethod
    def set_yaw(self, heading_deg, relative=False, clockwise=True): ...

    @abc.abstractmethod
    def set_speed(self, speed_ms): ...

    @abc.abstractmethod
    def land(self, timeout=5.0): ...

    @abc.abstractmethod
    def rtl(self, timeout=5.0): ...

    @abc.abstractmethod
    def hold(self): ...

    @abc.abstractmethod
    def close(self): ...
