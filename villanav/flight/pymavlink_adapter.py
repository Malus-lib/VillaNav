# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Adaptador de voo com pymavlink.

Regras de projeto:
- uma unica thread le a conexao e envia o HEARTBEAT a 1 Hz;
- identidade: sysid do veiculo e compid de computador de bordo (nunca o id da estacao);
- so o HEARTBEAT do autopiloto conta (nao usamos o estado de conveniencia do pymavlink);
- travas no caminho de envio: se o piloto (ou um failsafe) mudar o modo, ou houver desarme
  nao pedido, nenhum comando de movimento ou de modo sai mais.
"""

import contextlib
import math
import threading
import time
from collections import deque
from dataclasses import dataclass

from pymavlink import mavutil

from villanav.core.log import EventLog
from villanav.flight.adapter import (CommandRejected, FlightAdapter, FlightError,
                                     MotionInhibited, PilotTookOver, UnexpectedDisarm)
from villanav.flight.modes import MODE_NUMBERS, MULTIROTOR_TYPES, mode_name

mavlink = mavutil.mavlink

COMPANION_COMPID = mavlink.MAV_COMP_ID_ONBOARD_COMPUTER
PREARM_BIT = mavlink.MAV_SYS_STATUS_PREARM_CHECK
RC_BIT = mavlink.MAV_SYS_STATUS_SENSOR_RC_RECEIVER
LANDED_ON_GROUND = mavlink.MAV_LANDED_STATE_ON_GROUND

# mensagem -> taxa pedida (Hz). Pedidas uma a uma, sem depender de SRn_*/MAVn_*.
STREAMS = {
    "GLOBAL_POSITION_INT": 10, "ATTITUDE": 10, "SYS_STATUS": 2, "GPS_RAW_INT": 2,
    "BATTERY_STATUS": 1, "EKF_STATUS_REPORT": 2, "EXTENDED_SYS_STATE": 4,
    "RC_CHANNELS": 2, "HOME_POSITION": 0.5,
}


@contextlib.contextmanager
def _link_errors():
    """Erro de porta ou socket ao enviar vira FlightError, que quem chama sabe tratar."""
    try:
        yield
    except OSError as exc:
        raise FlightError(f"falha de envio no enlace: {exc}") from exc


@dataclass
class Telemetry:
    """Fotografia da telemetria. Campos None = nunca recebido ou velho demais."""
    mode: str = None
    armed: bool = None
    lat: float = None
    lon: float = None
    alt_rel: float = None
    vn: float = None
    ve: float = None
    vd: float = None
    heading: float = None
    roll: float = None
    pitch: float = None
    yaw: float = None
    fix_type: int = None
    satellites: int = None
    hdop: float = None
    voltage: float = None
    current: float = None
    remaining_pct: int = None
    ekf_flags: int = None
    prearm_ok: bool = None
    rc_healthy: bool = None
    rc_channels: int = None
    rc_values: tuple = ()
    landed_state: int = None
    home: tuple = None
    board_load_pct: float = None


class PymavlinkAdapter(FlightAdapter):
    def __init__(self, device, baud=115200, log=None, stale_after=2.5,
                 compid=COMPANION_COMPID):
        self.device = device
        self.baud = baud
        self.log = log or EventLog()
        self.stale_after = stale_after
        self.conn = None
        self.sysid = None          # sysid do veiculo
        self.compid = compid
        self._streams_due = False
        self._listeners = []
        self.autopilot_compid = None
        self.vehicle_type = None
        self.autopilot_type = None

        self._cond = threading.Condition()
        self._send_lock = threading.RLock()
        self._latest = {}          # tipo -> (msg, t_monotonic)
        self._params = {}
        self._acks = {}            # comando -> deque de resultados
        self.statustext = deque(maxlen=100)   # (t_monotonic, severidade, texto)
        self._stop = threading.Event()
        self._thread = None

        self._mode_number = None
        self._armed = None
        # modos aceitos: o confirmado e os pedidos ainda sem confirmacao. None = o VillaNav
        # ainda nao pediu modo algum (so observa).
        self._allowed_modes = None
        self._mode_lock = threading.Lock()
        self._armed_by_us = False
        self._disarm_expected = False
        self.takeover_reason = None
        self.disarm_reason = None
        self.motion_inhibited = False
        self.link_error = None
        self.on_mode_change = None     # callback(nome_antigo, nome_novo)

    # -- conexao e leitura --------------------------------------------------------

    def connect(self, timeout=30.0):
        try:
            self.conn = self._open()
        except Exception as exc:  # porta inexistente, recusada, sem permissao
            raise FlightError(f"nao foi possivel abrir {self.device}: {exc}") from exc
        self._thread = threading.Thread(target=self._io_loop, name="mavlink-io", daemon=True)
        self._thread.start()
        with self._cond:
            ok = self._cond.wait_for(lambda: self.sysid is not None, timeout)
        if not ok:
            self.close()
            raise FlightError(f"sem HEARTBEAT de autopiloto em {timeout:.0f} s em {self.device}")
        if self.autopilot_type != mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA:
            self.close()
            raise FlightError("autopiloto nao e ArduPilot: recusado")
        if self.vehicle_type not in MULTIROTOR_TYPES:
            self.close()
            raise FlightError(f"veiculo nao e multirrotor (MAV_TYPE={self.vehicle_type}): recusado")
        self.request_streams()
        self.log.write("connected", device=self.device, sysid=self.sysid,
                       vehicle_type=self.vehicle_type)

    def _open(self):
        conn = mavutil.mavlink_connection(
            self.device, baud=self.baud, source_system=self.sysid or 1,
            source_component=self.compid, autoreconnect=False, retries=0)
        if hasattr(conn, "handle_eof"):
            # Em TCP o pymavlink so imprime "EOF" e gira sem pausa quando a conexao cai.
            def closed():
                raise ConnectionError("conexao fechada pelo outro lado")
            conn.handle_eof = conn.handle_disconnect = closed
        return conn

    def _reconnect(self):
        """Reabre a conexao, para os comandos voltarem a sair se o enlace voltar."""
        if self._stop.wait(1.0):
            return
        with self._send_lock:
            try:
                self.conn.close()
            except Exception:
                pass
            try:
                self.conn = self._open()
            except Exception:
                return              # tenta de novo na proxima volta
        self.log.write("reconnected")
        self.link_error = None
        self._streams_due = True

    def request_streams(self):
        for name, hz in STREAMS.items():
            msg_id = getattr(mavlink, "MAVLINK_MSG_ID_" + name)
            self._send_command_long(mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
                                    [msg_id, int(1e6 / hz)])

    def _io_loop(self):
        last_beat = 0.0
        broken = False
        while not self._stop.is_set():
            try:
                if broken:
                    self._reconnect()
                    broken = self.link_error is not None
                    continue
                now = time.monotonic()
                if self.sysid is not None and now - last_beat >= 1.0:
                    last_beat = now
                    with self._send_lock:
                        self.conn.mav.heartbeat_send(
                            mavlink.MAV_TYPE_ONBOARD_CONTROLLER,
                            mavlink.MAV_AUTOPILOT_INVALID, 0, 0, mavlink.MAV_STATE_ACTIVE)
                    if self._streams_due:
                        self._streams_due = False
                        self.request_streams()
                msg = self.conn.recv_match(blocking=True, timeout=0.1)
                if msg is not None:
                    self._handle(msg)
            except Exception as exc:  # a thread nao pode morrer em silencio
                if self._stop.is_set():
                    break
                if self.link_error is None:
                    self.link_error = str(exc)
                    self.log.write("link_error", error=str(exc))
                broken = isinstance(exc, OSError)     # porta ou socket: reabrir
                self._stop.wait(0.1)

    def _handle(self, msg):
        mtype = msg.get_type()
        if mtype == "BAD_DATA":
            return
        src = (msg.get_srcSystem(), msg.get_srcComponent())
        if self.sysid is None:
            if (mtype == "HEARTBEAT" and src[1] == mavlink.MAV_COMP_ID_AUTOPILOT1
                    and msg.type != mavlink.MAV_TYPE_GCS):
                with self._cond:
                    self.autopilot_compid = src[1]
                    self.vehicle_type = msg.type
                    self.autopilot_type = msg.autopilot
                    self.conn.mav.srcSystem = src[0]
                    self.sysid = src[0]
                    self._cond.notify_all()
            else:
                return
        if src != (self.sysid, self.autopilot_compid):
            return
        for listener in self._listeners:
            try:
                listener(msg, time.monotonic())
            except Exception as exc:        # um ouvinte nao derruba a leitura
                self.log.write("listener_error", error=str(exc))
        mode_change = None
        with self._cond:
            self._latest[mtype] = (msg, time.monotonic())
            if mtype == "HEARTBEAT":
                mode_change = self._on_heartbeat(msg)
            elif mtype == "COMMAND_ACK":
                if getattr(msg, "target_component", 0) in (0, self.compid):
                    self._acks.setdefault(msg.command, deque(maxlen=5)).append(msg.result)
            elif mtype == "PARAM_VALUE":
                self._params[msg.param_id] = msg.param_value
            elif mtype == "STATUSTEXT":
                self.statustext.append((time.monotonic(), msg.severity, msg.text))
                self.log.write("statustext", severity=msg.severity, text=msg.text)
            self._cond.notify_all()
        if mode_change and self.on_mode_change:
            self.on_mode_change(*mode_change)

    def _on_heartbeat(self, msg):
        mode = msg.custom_mode
        armed = bool(msg.base_mode & mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
        change = None
        if mode != self._mode_number:
            old, self._mode_number = self._mode_number, mode
            if old is not None:
                change = (mode_name(old), mode_name(mode))
                self.log.write("mode", old=change[0], new=change[1])
        # troca de modo nao pedida
        if self._allowed_modes is not None and self.takeover_reason is None:
            if mode not in self._allowed_modes:
                self.takeover_reason = (f"modo mudou para {mode_name(mode)} sem pedido do "
                                        "VillaNav (piloto ou failsafe)")
                self.log.write("takeover", reason=self.takeover_reason)
        # desarme nao pedido
        if self._armed and not armed and self._armed_by_us:
            self._armed_by_us = False
            if not self._disarm_expected:
                self.disarm_reason = "desarme que o VillaNav nao pediu"
                self.log.write("unexpected_disarm")
        self._armed = armed
        return change

    def add_listener(self, callback):
        """callback(msg, t_monotonico) para cada mensagem do autopiloto."""
        self._listeners.append(callback)

    # -- leitura ------------------------------------------------------------------

    def _get(self, mtype, max_age):
        item = self._latest.get(mtype)
        if item is None or (max_age and time.monotonic() - item[1] > max_age):
            return None
        return item[0]

    def age(self, mtype):
        item = self._latest.get(mtype)
        return math.inf if item is None else time.monotonic() - item[1]

    def telemetry(self):
        s = self.stale_after
        t = Telemetry()
        with self._cond:
            if self._get("HEARTBEAT", s):
                t.mode = mode_name(self._mode_number)
                t.armed = self._armed
            m = self._get("GLOBAL_POSITION_INT", s)
            if m and (m.lat or m.lon):
                t.lat, t.lon = m.lat / 1e7, m.lon / 1e7
                t.alt_rel = m.relative_alt / 1000.0
                t.vn, t.ve, t.vd = m.vx / 100.0, m.vy / 100.0, m.vz / 100.0
                if m.hdg != 65535:
                    t.heading = m.hdg / 100.0
            m = self._get("ATTITUDE", s)
            if m:
                t.roll, t.pitch, t.yaw = (math.degrees(v) for v in (m.roll, m.pitch, m.yaw))
            m = self._get("GPS_RAW_INT", s)
            if m:
                t.fix_type, t.satellites = m.fix_type, m.satellites_visible
                t.hdop = None if m.eph == 65535 else m.eph / 100.0
            m = self._get("SYS_STATUS", s)
            if m:
                if m.voltage_battery != 65535:
                    t.voltage = m.voltage_battery / 1000.0
                t.current = None if m.current_battery < 0 else m.current_battery / 100.0
                t.remaining_pct = None if m.battery_remaining < 0 else m.battery_remaining
                present = m.onboard_control_sensors_present
                health = m.onboard_control_sensors_health
                t.prearm_ok = bool(present & PREARM_BIT and health & PREARM_BIT)
                t.rc_healthy = bool(present & RC_BIT and health & RC_BIT)
                t.board_load_pct = m.load / 10.0
            m = self._get("RC_CHANNELS", s)
            if m:
                t.rc_channels = m.chancount
                t.rc_values = tuple(getattr(m, f"chan{i}_raw") for i in range(1, 17))
            m = self._get("EKF_STATUS_REPORT", s)
            if m:
                t.ekf_flags = m.flags
            m = self._get("EXTENDED_SYS_STATE", s)
            if m:
                t.landed_state = m.landed_state
            m = self._get("HOME_POSITION", 10.0)
            if m and (m.latitude or m.longitude):
                t.home = (m.latitude / 1e7, m.longitude / 1e7)
        return t

    def wait_for(self, predicate, timeout, poll=0.1, cancelled=None):
        """Espera predicate(telemetria) ser verdadeiro. Devolve False no tempo limite."""
        deadline = time.monotonic() + timeout
        while True:
            if predicate(self.telemetry()):
                return True
            if time.monotonic() >= deadline or (cancelled and cancelled()):
                return False
            time.sleep(poll)

    def recent_statustext(self, seconds=3.0):
        now = time.monotonic()
        with self._cond:
            return [text for t, _sev, text in self.statustext if now - t <= seconds]

    def get_param(self, name, timeout=3.0):
        """Le um parametro. O VillaNav nunca grava parametros."""
        deadline = time.monotonic() + timeout
        with self._cond:
            self._params.pop(name, None)
        while time.monotonic() < deadline:
            with self._send_lock, _link_errors():
                self.conn.mav.param_request_read_send(
                    self.sysid, self.autopilot_compid, name.encode(), -1)
            with self._cond:
                if self._cond.wait_for(lambda: name in self._params,
                                       min(1.0, max(0.05, deadline - time.monotonic()))):
                    return self._params[name]
        return None

    # -- envio ----------------------------------------------------------------------

    def _send_command_long(self, command, params, confirmation=0):
        p = list(params) + [0.0] * (7 - len(params))
        with self._send_lock, _link_errors():
            self.conn.mav.command_long_send(
                self.sysid, self.autopilot_compid, command, confirmation, *p)

    def check_authority(self):
        """Levanta se o VillaNav nao pode mais comandar o veiculo."""
        if self.disarm_reason:
            raise UnexpectedDisarm(self.disarm_reason)
        if self.takeover_reason:
            raise PilotTookOver(self.takeover_reason)

    def _guard_motion(self):
        self.check_authority()
        if self.motion_inhibited:
            raise MotionInhibited("rotina abortada: comandos de movimento bloqueados")
        if not self._guided_by_us():
            raise FlightError("comando de movimento fora do modo GUIDED")

    def command(self, command, params=(), what=None, timeout=3.0, retries=0, guard=None):
        """COMMAND_LONG com espera do ACK. Levanta CommandRejected se nao for aceito."""
        what = what or f"comando {command}"
        for attempt in range(retries + 1):
            sent_at = time.monotonic()
            with self._send_lock:
                if guard:
                    guard()
                with self._cond:
                    self._acks.pop(command, None)
                self._send_command_long(command, params, confirmation=attempt)
            deadline = sent_at + timeout
            with self._cond:
                while time.monotonic() < deadline:
                    queue = self._acks.get(command)
                    if queue:
                        result = queue.popleft()
                        if result == mavlink.MAV_RESULT_IN_PROGRESS:
                            deadline = time.monotonic() + timeout
                            continue
                        self.log.write("ack", what=what, result=result)
                        if result != mavlink.MAV_RESULT_ACCEPTED:
                            notes = [t for ts, _s, t in self.statustext if ts >= sent_at]
                            raise CommandRejected(what, result, notes)
                        return
                    self._cond.wait(0.05)
        self.log.write("ack", what=what, result=None)
        raise CommandRejected(what, None)

    def _guided_by_us(self):
        guided = MODE_NUMBERS["GUIDED"]
        return self._mode_number == guided and self._allowed_modes == {guided}

    def set_mode(self, name, timeout=5.0):
        """Pede um modo e confirma pelo ACK e pelo HEARTBEAT."""
        number = MODE_NUMBERS[name]
        with self._mode_lock:
            self.check_authority()
            with self._cond:
                # mesmo sem resposta, a Pixhawk pode trocar de modo mais tarde; essa troca foi
                # pedida por nos e nao conta como o piloto assumindo
                base = self._allowed_modes or {self._mode_number}
                self._allowed_modes = base | {number}
            self.command(mavlink.MAV_CMD_DO_SET_MODE,
                         [mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, number],
                         what=f"modo {name}", timeout=min(2.0, timeout), retries=1,
                         guard=self.check_authority)
            with self._cond:
                if not self._cond.wait_for(lambda: self._mode_number == number, timeout):
                    raise FlightError(f"modo {name} aceito mas nao confirmado no HEARTBEAT")
                self._allowed_modes = {number}

    def arm(self):
        """Arma sem forcar (param2 = 0). Uma tentativa; sem insistencia."""
        def guard():
            self.check_authority()
            if self.motion_inhibited:
                raise MotionInhibited("abortado antes de armar")
        self._disarm_expected = False
        self.command(mavlink.MAV_CMD_COMPONENT_ARM_DISARM, [1, 0], what="armar",
                     timeout=5.0, guard=guard)
        with self._cond:
            if not self._cond.wait_for(lambda: self._armed, 5.0):
                raise FlightError("armamento aceito mas nao confirmado")
            self._armed_by_us = True
        self.log.write("armed")

    def takeoff(self, alt_m):
        self.command(mavlink.MAV_CMD_NAV_TAKEOFF, [0, 0, 0, 0, 0, 0, float(alt_m)],
                     what="decolar", guard=self._guard_motion)

    def goto_global(self, lat, lon, alt_rel_m, heading_deg):
        # posicao e proa; sem a proa o ArduPilot vira o nariz para o destino
        mask = 0b0000100111111000
        with self._send_lock, _link_errors():
            self._guard_motion()
            self.conn.mav.set_position_target_global_int_send(
                0, self.sysid, self.autopilot_compid,
                mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT, mask,
                int(round(lat * 1e7)), int(round(lon * 1e7)), float(alt_rel_m),
                0, 0, 0, 0, 0, 0, math.radians(heading_deg), 0)
        self.log.write("goto", lat=lat, lon=lon, alt=alt_rel_m, heading=heading_deg)

    def velocity_body(self, forward, right, down, yaw_rate_deg=0.0):
        """Velocidade no referencial do drone. Reenviar a cada 1 s (GUID_TIMEOUT)."""
        mask = 0b0000010111000111  # so velocidade e taxa de guinada
        with self._send_lock, _link_errors():
            self._guard_motion()
            self.conn.mav.set_position_target_local_ned_send(
                0, self.sysid, self.autopilot_compid, mavlink.MAV_FRAME_BODY_NED, mask,
                0, 0, 0, float(forward), float(right), float(down), 0, 0, 0,
                0, math.radians(yaw_rate_deg))

    def set_yaw(self, heading_deg, relative=False, clockwise=True):
        angle = abs(heading_deg) if relative else heading_deg % 360
        self.command(mavlink.MAV_CMD_CONDITION_YAW,
                     [angle, 0, 1 if clockwise else -1, 1 if relative else 0],
                     what="girar", retries=1, guard=self._guard_motion)

    def set_speed(self, speed_ms):
        self.command(mavlink.MAV_CMD_DO_CHANGE_SPEED, [1, float(speed_ms), -1],
                     what="velocidade", retries=1, guard=self._guard_motion)

    def land(self, timeout=5.0):
        self._disarm_expected = True
        self.set_mode("LAND", timeout=timeout)

    def rtl(self, timeout=5.0):
        self._disarm_expected = True
        self.set_mode("RTL", timeout=timeout)

    def hold(self):
        """Para o veiculo em GUIDED (velocidade zero). Permitido mesmo com rotina abortada."""
        mask = 0b0000110111000111
        with self._send_lock, _link_errors():
            self.check_authority()
            if not self._guided_by_us():
                return
            self.conn.mav.set_position_target_local_ned_send(
                0, self.sysid, self.autopilot_compid, mavlink.MAV_FRAME_BODY_NED, mask,
                0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        self.log.write("hold")

    def send_statustext(self, text, severity=mavlink.MAV_SEVERITY_INFO):
        """Somente para o modo captura (nunca quando o VillaNav controla o voo)."""
        if self._allowed_modes is not None or self._armed_by_us:
            raise FlightError("avisos de texto so no modo captura")
        with self._send_lock:
            self.conn.mav.statustext_send(severity, text[:50].encode("ascii", "replace"))

    # -- estado -----------------------------------------------------------------------

    @property
    def armed(self):
        return self._armed

    @property
    def mode(self):
        return None if self._mode_number is None else mode_name(self._mode_number)

    def close(self):
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
