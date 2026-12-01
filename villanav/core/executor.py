# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Supervisor de uma execucao.

A rotina roda em uma thread; este laco decide quando ela perde o direito de comandar e leva o
veiculo a uma acao segura. Uma rotina travada nao impede o LAND.
"""

import threading
import time
import traceback

from villanav import geo
from villanav.blocks.base import Aborted
from villanav.core.context import Context, VehicleFacade
from villanav.core.drone import Drone
from villanav.flight.adapter import FlightError, PilotTookOver, UnexpectedDisarm
from villanav.safety.watch import Watch

# fases finais
DONE, ABORTED, FAILED, PILOT, DISARMED = ("concluido", "abortado", "falhou",
                                          "piloto_assumiu", "desarme_inesperado")
# fases intermediarias
FLYING, WAIT_LAND, LAND_OK, WAIT_RTL, RTL_OK, HOVER = (
    "executando", "aguardando_land", "land_confirmado", "aguardando_rtl", "rtl_confirmado",
    "pairando")
FINAL_PHASES = (DONE, ABORTED, FAILED, PILOT, DISARMED, "bloqueado")

MSG_LAND_SENT = "LAND enviado, aguardando confirmacao... (NAO feche; use o radio se necessario)"
MSG_LAND_OK = "LAND confirmado. Ctrl+C novamente para sair."


class Executor:
    def __init__(self, adapter, profile, loaded, log, interrupts=lambda: 0, services=None,
                 pre_arm=None, watch=None):
        self.adapter = adapter
        self.profile = profile
        self.loaded = loaded
        self.log = log
        self.interrupts = interrupts          # quantos Ctrl+C ja chegaram
        self.abort_event = threading.Event()
        header = loaded.header
        self.vehicle = VehicleFacade(adapter, header.limites, self.abort_event, log)
        self.vehicle.pre_arm = pre_arm
        self.context = Context(self.vehicle, log, self.abort_event, services)
        self.context.arrival = dict(profile.arrival)
        self.context.rtl_timeout_s = profile.rtl_timeout_s
        self.watch = watch or Watch(adapter, profile, header.limites)
        self.phase = FLYING
        self.reason = ""
        self.action = None
        self.tick = time.monotonic()
        self._error = None
        self._finished = threading.Event()
        self._interrupts_seen = 0

    # -- estado para o acompanhamento -------------------------------------------

    def snapshot(self):
        t = self.adapter.telemetry()
        distance = None
        if t.lat is not None and self.vehicle.home:
            distance = round(geo.distance_m(*self.vehicle.home, t.lat, t.lon), 1)
        return {"phase": self.phase, "reason": self.reason, "mode": t.mode, "armed": t.armed,
                "arm_attempted": self.vehicle.arm_attempted,
                "alt_m": None if t.alt_rel is None else round(t.alt_rel, 1),
                "dist_m": distance, "voltage": t.voltage,
                "block": self.context.block_name, "final": self.phase in FINAL_PHASES}

    def _set_phase(self, phase, message=None):
        if phase != self.phase:
            self.phase = phase
            self.log.write("phase", phase=phase, reason=self.reason)
        if message:
            self.log.event(message)

    # -- rotina -------------------------------------------------------------------

    def _routine_thread(self):
        try:
            self.loaded.run(Drone(self.context))
        except BaseException as exc:    # inclui Aborted e SystemExit da rotina
            self._error = exc
            if not isinstance(exc, Aborted):
                self.log.write("routine_error", error=f"{type(exc).__name__}: {exc}",
                               trace=traceback.format_exc())
        finally:
            self._finished.set()

    # -- abortagem ----------------------------------------------------------------------

    def _revoke_routine(self):
        """A partir daqui a rotina nao comanda mais nada."""
        self.abort_event.set()
        acquired = self.vehicle.lock.acquire(timeout=15.0)
        self.adapter.motion_inhibited = True
        if acquired:
            self.vehicle.lock.release()

    def _abort(self, reason, action):
        self.reason = reason
        self.action = action
        self._revoke_routine()
        self.log.event(f"ABORTADO: {reason}")
        if not self.vehicle.arm_attempted or self.adapter.armed is False:
            self._set_phase(ABORTED, "nada a comandar: veiculo desarmado")
            return
        if action == "pairar":
            try:
                self.adapter.hold()
            except FlightError as exc:
                self.log.event(f"falha ao pairar: {exc}")
            self._set_phase(HOVER, "pairando. Ctrl+C comanda LAND; o radio continua valendo.")
        elif action == "rtl":
            self._set_phase(WAIT_RTL, "RTL enviado, aguardando confirmacao...")
        else:
            self._set_phase(WAIT_LAND, MSG_LAND_SENT)

    def _drive_abort(self, new_interrupt):
        if new_interrupt and self.action != "pousar":
            self.action = "pousar"
            self.reason = "Ctrl+C"
            self._set_phase(WAIT_LAND, MSG_LAND_SENT)
        elif new_interrupt and self.phase == WAIT_LAND:
            self.log.event(MSG_LAND_SENT)
        if self.phase in (WAIT_LAND, WAIT_RTL):
            landing = self.phase == WAIT_LAND
            try:
                (self.adapter.land if landing else self.adapter.rtl)(timeout=3.0)
            except (PilotTookOver, UnexpectedDisarm):
                return
            except FlightError as exc:
                self.log.event(f"sem confirmacao ({exc}); reenviando")
                time.sleep(0.5)
                return
            if landing:
                self._set_phase(LAND_OK, MSG_LAND_OK)
            else:
                self._set_phase(RTL_OK, "RTL confirmado. Ctrl+C troca para LAND.")
        elif self.adapter.armed is False:
            self._set_phase(ABORTED, "veiculo desarmado")

    # -- laco principal -----------------------------------------------------------

    def run(self):
        thread = threading.Thread(target=self._routine_thread, name="rotina", daemon=True)
        thread.start()
        self.log.write("phase", phase=self.phase, reason="")
        while self.phase not in FINAL_PHASES:
            try:
                self._step()
            except Exception as exc:        # defeito no proprio VillaNav
                self._internal_failure(exc)
            time.sleep(0.05)
        thread.join(timeout=2.0)
        return self.phase

    def _step(self):
        self.tick = time.monotonic()
        count = self.interrupts()
        new_interrupt = count > self._interrupts_seen
        self._interrupts_seen = count

        if self.adapter.takeover_reason:
            self.reason = self.adapter.takeover_reason
            self._revoke_routine()
            self._set_phase(PILOT, f"{self.reason}. Nao envio mais nenhum comando.")
        elif self.adapter.disarm_reason:
            self.reason = self.adapter.disarm_reason
            self._revoke_routine()
            self._set_phase(DISARMED, f"{self.reason}. Nao vou rearmar.")
        elif self.action is None:
            self._supervise(new_interrupt)
        else:
            self._drive_abort(new_interrupt)

    def _internal_failure(self, exc):
        """Um erro no supervisor nunca encerra a execucao com o veiculo armado: insiste no
        LAND. Usa o minimo de codigo, para nao falhar de novo no mesmo lugar."""
        text = f"erro interno do VillaNav: {type(exc).__name__}: {exc}"
        try:
            self.log.write("internal_error", error=text, trace=traceback.format_exc())
        except Exception:
            pass
        self.abort_event.set()
        self.adapter.motion_inhibited = True
        if not self.vehicle.arm_attempted or self.adapter.armed is False:
            self.reason, self.phase = text, FAILED
        elif self.phase not in (WAIT_LAND, LAND_OK):
            self.reason, self.action, self.phase = text, "pousar", WAIT_LAND
            try:
                self.log.event(f"{text}. {MSG_LAND_SENT}")
            except Exception:
                pass
        time.sleep(0.3)

    def _supervise(self, new_interrupt):
        em_falha = self.loaded.header.em_falha
        armed = self.adapter.armed
        deadline = self.context.block_deadline
        if new_interrupt:
            self._abort("Ctrl+C", "pousar")
        elif self._finished.is_set():
            error = self._error
            if error is None and not armed:
                self._set_phase(DONE, "rotina concluida")
            elif error is None:
                self._abort("a rotina terminou com o veiculo armado", "pousar")
            elif isinstance(error, (PilotTookOver, UnexpectedDisarm)):
                return      # tratado no laco pelo estado do adaptador
            else:
                text = f"erro na rotina: {type(error).__name__}: {error}"
                if not self.vehicle.arm_attempted or not armed:
                    self.reason = text
                    self._set_phase(FAILED, text)
                else:
                    self._abort(text, em_falha)
        elif deadline is not None and time.monotonic() > deadline:
            self._abort(f"bloco '{self.context.block_name}' passou do tempo limite", em_falha)
        elif self.vehicle.arm_attempted and armed and self.vehicle.airborne_since:
            hit = self.watch.check(self.vehicle, em_falha)
            if hit:
                name, text, action = hit
                self._abort(f"vigilancia ({name}): {text}", action)
