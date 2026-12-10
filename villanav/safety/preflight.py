# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Preflight somente leitura. Qualquer FALHA bloqueia o voo.

Nao arma, nao muda modo, nao grava parametro e nao desativa checagem alguma.
"""

import math
import shutil
from dataclasses import asdict, dataclass

OK, FAIL, WARN = "OK", "FALHA", "AVISO"

GROUPS = ("Veiculo", "GPS", "Bateria", "Failsafes", "Radio", "Telemetria", "Rotina",
          "Capacidades")

# EKF_STATUS_FLAGS
EKF_ATTITUDE, EKF_VEL_HORIZ = 1, 2
EKF_POS_HORIZ_ABS, EKF_POS_VERT_ABS, EKF_CONST_POS = 16, 32, 128

MODE_LAND = 9
AUX_LAND = 18          # RCx_OPTION (libraries/RC_Channel/RC_Channel.h)
# faixas de PWM da chave de modos do ArduCopter (posicoes 1 a 6)
MODE_SWITCH_RANGES = ("<=1230", "1231-1360", "1361-1490", "1491-1620", "1621-1749", ">=1750")


@dataclass
class Item:
    group: str
    name: str
    status: str
    value: str
    limit: str = ""

    def as_dict(self):
        return asdict(self)


class Report:
    def __init__(self):
        self.items = []

    def add(self, group, name, passed, value, limit="", warn_only=False):
        status = OK if passed else (WARN if warn_only else FAIL)
        self.items.append(Item(group, name, status, str(value), str(limit)))
        return passed

    @property
    def ok(self):
        return bool(self.items) and not any(i.status == FAIL for i in self.items)

    def failures(self):
        return [i for i in self.items if i.status == FAIL]

    def render(self):
        lines = []
        for group in GROUPS:
            items = [i for i in self.items if i.group == group]
            if not items:
                continue
            lines.append(f"--- {group} ---")
            for i in items:
                limit = f"   (limite: {i.limit})" if i.limit else ""
                lines.append(f"  [{i.status:^5}] {i.name}: {i.value}{limit}")
        return "\n".join(lines)


def _show(value, fmt="{}"):
    return "sem dado" if value is None else fmt.format(value)


ARMING_CHECKS_ITEM = "checagens de armamento"


def check_vehicle(adapter, report, allow_skipped=False):
    t = adapter.telemetry()
    report.add("Veiculo", "autopiloto", True, "ArduPilot multirrotor "
               f"(sysid {adapter.sysid}, MAV_TYPE {adapter.vehicle_type})")
    report.add("Veiculo", "desarmado", t.armed is False,
               "desarmado" if t.armed is False else "ARMADO ou sem dado")
    report.add("Veiculo", "pre-armamento do ArduPilot", t.prearm_ok is True,
               "aprovado" if t.prearm_ok else "REPROVADO ou sem dado")
    if not t.prearm_ok:
        for text in sorted({s for s in adapter.recent_statustext(40.0)
                            if s.startswith(("PreArm", "Arm"))}):
            report.add("Veiculo", "mensagem do ArduPilot", False, text)
    skip = adapter.get_param("ARMING_SKIPCHK")
    if skip is not None:
        complete = skip == 0
        value = "nenhuma desativada" if complete else f"ARMING_SKIPCHK={skip:g}"
        limit = ""
    else:
        check = adapter.get_param("ARMING_CHECK")
        complete, value, limit = check == 1, _show(check, "ARMING_CHECK={:g}"), "1 (todas)"
    # voar com checagens desativadas so se o perfil permitir; se o parametro nao puder ser lido,
    # o voo continua bloqueado
    accepted = allow_skipped and not complete and value != _show(None)
    if accepted:
        value += " — CHECAGENS DESATIVADAS, aceitas pelo perfil"
    report.add("Veiculo", ARMING_CHECKS_ITEM, complete, value, limit, warn_only=accepted)


def check_gps(adapter, profile, report):
    t = adapter.telemetry()
    report.add("GPS", "tipo de fix", t.fix_type is not None and t.fix_type >= profile.min_fix,
               _show(t.fix_type), f">= {profile.min_fix}")
    report.add("GPS", "satelites", t.satellites is not None and profile.min_sats <= t.satellites
               < 255, _show(t.satellites), f">= {profile.min_sats}")
    report.add("GPS", "HDOP", t.hdop is not None and t.hdop <= profile.max_hdop,
               _show(t.hdop, "{:.2f}"), f"<= {profile.max_hdop}")
    flags = t.ekf_flags
    need = EKF_ATTITUDE | EKF_VEL_HORIZ | EKF_POS_HORIZ_ABS | EKF_POS_VERT_ABS
    healthy = flags is not None and flags & need == need and not flags & EKF_CONST_POS
    report.add("GPS", "EKF", healthy, _show(flags, "flags={}"))
    report.add("GPS", "home definido", t.home is not None,
               "sim" if t.home else "nao")


def check_battery(adapter, profile, report):
    t = adapter.telemetry()
    minimum = profile.min_cell_v * profile.cells
    report.add("Bateria", "tensao total", t.voltage is not None and t.voltage >= minimum,
               _show(t.voltage, "{:.2f} V"), f">= {minimum:.2f} V")
    cell = None if t.voltage is None else t.voltage / profile.cells
    report.add("Bateria", f"por celula (media de {profile.cells})",
               cell is not None and profile.min_cell_v <= cell <= 4.4,
               _show(cell, "{:.2f} V"), f"{profile.min_cell_v} a 4.40 V")
    report.add("Bateria", "corrente", t.current is not None,
               _show(t.current, "{:.1f} A"), "sensor de corrente", warn_only=True)
    capacity = adapter.get_param("BATT_CAPACITY")
    if capacity and capacity > 0:
        report.add("Bateria", "carga restante",
                   t.remaining_pct is not None and t.remaining_pct >= profile.min_remaining_pct,
                   _show(t.remaining_pct, "{}%"), f">= {profile.min_remaining_pct:g}%")
        report.add("Bateria", "capacidade configurada", True, f"{capacity:g} mAh "
                   "(a carga restante supoe bateria cheia ao ligar)")
    else:
        report.add("Bateria", "carga restante", False,
                   "capacidade nao configurada: carga restante nao confiavel", warn_only=True)


def check_failsafes(adapter, profile, report, limits=None):
    required = profile.required_failsafes

    action = adapter.get_param("BATT_FS_LOW_ACT")
    low_v, low_mah = adapter.get_param("BATT_LOW_VOLT"), adapter.get_param("BATT_LOW_MAH")
    report.add("Failsafes", "bateria baixa", bool(action) and bool(low_v or low_mah),
               f"BATT_FS_LOW_ACT={_show(action, '{:g}')}, BATT_LOW_VOLT="
               f"{_show(low_v, '{:g}')}", "acao e limiar diferentes de zero",
               warn_only=not required["bateria"])
    radio = adapter.get_param("FS_THR_ENABLE")
    report.add("Failsafes", "radio", bool(radio), _show(radio, "FS_THR_ENABLE={:g}"),
               "diferente de 0", warn_only=not required["radio"])
    gcs = adapter.get_param("FS_GCS_ENABLE")
    gcs_id = adapter.get_param("MAV_GCS_SYSID")
    if gcs_id is None:
        gcs_id = adapter.get_param("SYSID_MYGCS")
    distinct = gcs_id is None or int(gcs_id) != adapter.sysid
    report.add("Failsafes", "estacao de solo (GCS)", bool(gcs) and distinct,
               f"FS_GCS_ENABLE={_show(gcs, '{:g}')}, id da estacao={_show(gcs_id, '{:g}')}",
               "ligado e id diferente do veiculo", warn_only=not required["gcs"])

    fence = adapter.get_param("FENCE_ENABLE")
    kind = adapter.get_param("FENCE_TYPE")
    alt, radius = adapter.get_param("FENCE_ALT_MAX"), adapter.get_param("FENCE_RADIUS")
    want_alt = limits.altura_max_m if limits else profile.max_alt_m
    want_dist = limits.distancia_max_m if limits else profile.max_dist_m
    optional = not required["geofence"]
    report.add("Failsafes", "geofence ligada", fence == 1, _show(fence, "FENCE_ENABLE={:g}"),
               "1", warn_only=optional)
    kind = int(kind or 0)
    report.add("Failsafes", "geofence: teto", bool(kind & 1) and alt is not None
               and alt >= want_alt, _show(alt, "{:g} m"), f">= {want_alt:g} m (rotina)",
               warn_only=optional)
    report.add("Failsafes", "geofence: raio", bool(kind & 2) and radius is not None
               and radius >= want_dist, _show(radius, "{:g} m"),
               f">= {want_dist:g} m (rotina)", warn_only=optional)


def check_radio(adapter, report):
    """Radio ligado e LAND acessivel pelo radio. Somente leitura."""
    t = adapter.telemetry()
    signal = bool(t.rc_healthy) and bool(t.rc_channels) and any(
        800 <= v <= 2200 for v in t.rc_values[:4])
    report.add("Radio", "radio ligado, com sinal recente", signal,
               f"{t.rc_channels or 0} canais, receptor "
               f"{'saudavel' if t.rc_healthy else 'sem sinal'}")
    found = []
    channel = adapter.get_param("FLTMODE_CH")
    if channel:
        for slot in range(1, 7):
            if adapter.get_param(f"FLTMODE{slot}") == MODE_LAND:
                found.append(f"chave de modos (canal {int(channel)}), posicao {slot} "
                             f"[PWM {MODE_SWITCH_RANGES[slot - 1]}]")
    if not found:
        for ch in range(5, 17):
            if adapter.get_param(f"RC{ch}_OPTION") == AUX_LAND:
                found.append(f"chave auxiliar no canal {ch}")
    report.add("Radio", "LAND acessivel pelo radio", bool(found),
               "; ".join(found) if found else "LAND nao esta na chave de modos nem em "
               "chave auxiliar", "confira que o piloto sabe qual e a chave")


def check_telemetry(adapter, report):
    for name, minimum in (("GLOBAL_POSITION_INT", 4.0), ("SYS_STATUS", 1.0),
                          ("HEARTBEAT", 0.5)):
        age = adapter.age(name)
        limit = 2.0 / minimum
        report.add("Telemetria", f"idade de {name}", age <= limit,
                   "nunca recebido" if math.isinf(age) else f"{age:.2f} s", f"<= {limit:.1f} s")


def check_routine(routine, profile, report):
    limits = routine.limites
    for label, value, maximum, unit in (
            ("altura maxima", limits.altura_max_m, profile.max_alt_m, "m"),
            ("distancia maxima", limits.distancia_max_m, profile.max_dist_m, "m"),
            ("velocidade maxima", limits.velocidade_max_ms, profile.max_speed_ms, "m/s")):
        report.add("Rotina", label, value <= maximum, f"{value:g} {unit}",
                   f"<= {maximum:g} {unit} (perfil)")
    report.add("Rotina", "duracao maxima", True, f"{limits.duracao_max_s:g} s")
    report.add("Rotina", "em caso de falha", True, routine.em_falha)


def check_disk(report, path=".", minimum_mb=200):
    free = shutil.disk_usage(path).free / 1e6
    report.add("Capacidades", "disco livre", free >= minimum_mb, f"{free:.0f} MB",
               f">= {minimum_mb} MB")


def check_temperature(profile, report):
    from villanav.safety.watch import board_temperature_c

    value = board_temperature_c()
    report.add("Capacidades", "temperatura do computador de bordo",
               value is not None and value <= profile.max_board_temp_c,
               "sem sensor" if value is None else f"{value:.0f} C",
               f"<= {profile.max_board_temp_c:g} C", warn_only=value is None)


def offline_report(profile, routine):
    """Passo 1: sem conectar."""
    report = Report()
    check_routine(routine, profile, report)
    return report


def wait_for_data(adapter, timeout=15.0):
    """Aguarda chegarem as mensagens que o preflight le."""
    adapter.wait_for(lambda t: None not in (t.mode, t.lat, t.fix_type, t.voltage, t.ekf_flags,
                                            t.rc_channels, t.prearm_ok), timeout)
    adapter.wait_for(lambda t: t.home is not None, 4.0)


def run_preflight(adapter, profile, routine=None, capabilities=()):
    """Roda todas as checagens. capabilities: funcoes f(report) das capacidades exigidas."""
    wait_for_data(adapter)
    report = Report()
    check_vehicle(adapter, report, profile.allow_skipped_arming_checks)
    check_gps(adapter, profile, report)
    check_battery(adapter, profile, report)
    check_failsafes(adapter, profile, report, routine.limites if routine else None)
    check_radio(adapter, report)
    check_telemetry(adapter, report)
    if routine is not None:
        check_routine(routine, profile, report)
    check_disk(report)
    check_temperature(profile, report)
    for capability in capabilities:
        capability(report)
    adapter.log.write("preflight", ok=report.ok, items=[i.as_dict() for i in report.items])
    return report
