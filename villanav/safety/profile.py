# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Perfil de veiculo (YAML). Os numeros dos exemplos sao ilustrativos, nao validados."""

from dataclasses import dataclass, field

import yaml

from villanav.gpio import validate_config

ACTIONS = ("pousar", "rtl", "pairar")

# condicao vigiada em voo -> acao padrao (None = usar em_falha da rotina)
DEFAULT_WATCH = {
    "bateria": "pousar",
    "gps": "pousar",
    "geofence": None,
    "telemetria": "pousar",
    "temperatura": None,
    "duracao": None,
}


# folgas alem dos limites da rotina e tempo que cada condicao precisa durar antes de agir
DEFAULT_TUNING = {
    "folga_altura_m": 1.5,
    "folga_distancia_m": 3.0,
    "bateria_s": 5.0,
    "gps_s": 3.0,
    "geofence_s": 0.5,
    "temperatura_s": 10.0,
}


# quando um movimento conta como "chegou", e quanto tempo ele tem para chegar:
# tempo_base_s + fator_tempo * distancia / velocidade (contando no maximo 2 m/s)
DEFAULT_ARRIVAL = {
    "raio_m": 0.7,
    "altura_m": 0.6,
    "velocidade_ms": 0.4,
    "tempo_base_s": 20.0,
    "fator_tempo": 2.5,
}


# quanto o bloco 'rtl' espera o drone voltar e pousar
DEFAULT_RTL_TIMEOUT_S = 230.0


# chaves aceitas em cada secao. Nome desconhecido e recusado: um erro de digitacao nao pode ser
# ignorado sem aviso, deixando valer o valor padrao
SECTION_KEYS = {
    "connection": {"device", "baud"},
    "limits": {"max_alt_m", "max_dist_m", "max_speed_ms"},
    "battery": {"cells", "min_cell_v", "min_remaining_pct", "min_cell_flight_v",
                "min_remaining_flight_pct"},
    "gps": {"min_fix", "min_sats", "max_hdop"},
    "board": {"max_temp_c"},
    "camera": {"fonte", "hfov_graus", "atraso_s", "rotacao_graus"},
    "permitir": {"armamento_sem_checagens"},
    "ajustes_vigilancia": set(DEFAULT_TUNING),
    "chegada": set(DEFAULT_ARRIVAL),
    "rtl": {"tempo_limite_s"},
}


class ProfileError(ValueError):
    pass


@dataclass
class Profile:
    name: str
    device: str
    baud: int
    max_alt_m: float
    max_dist_m: float
    max_speed_ms: float
    cells: int
    min_cell_v: float
    min_remaining_pct: float
    min_fix: int
    min_sats: int
    max_hdop: float
    max_board_temp_c: float = 80.0
    # limiares em voo (nao calibrados): a tensao cai sob carga, por isso sao menores
    min_cell_flight_v: float = 3.5
    min_remaining_flight_pct: float = 25.0
    required_failsafes: dict = field(default_factory=lambda: {
        "bateria": True, "radio": True, "gcs": True, "geofence": True})
    watch: dict = field(default_factory=lambda: dict(DEFAULT_WATCH))
    camera: dict = field(default_factory=dict)
    gpio: dict = field(default_factory=dict)
    colors: dict = field(default_factory=dict)     # faixas HSV do dono (somam as padrao)
    allow_skipped_arming_checks: bool = False
    watch_tuning: dict = field(default_factory=lambda: dict(DEFAULT_TUNING))
    arrival: dict = field(default_factory=lambda: dict(DEFAULT_ARRIVAL))
    rtl_timeout_s: float = DEFAULT_RTL_TIMEOUT_S
    path: str = None


def _number(section, key, where, minimum=None, maximum=None, integer=False):
    if key not in section:
        raise ProfileError(f"perfil: falta '{where}.{key}'")
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProfileError(f"perfil: '{where}.{key}' deve ser numero")
    if minimum is not None and value < minimum:
        raise ProfileError(f"perfil: '{where}.{key}' menor que {minimum}")
    if maximum is not None and value > maximum:
        raise ProfileError(f"perfil: '{where}.{key}' maior que {maximum}")
    return int(value) if integer else float(value)


def _colors(section):
    """cores: {nome: [[[h, s, v], [h, s, v]], ...]} — uma ou mais faixas (minimo, maximo)."""
    if not isinstance(section, dict):
        raise ProfileError("perfil: 'cores' deve ser um grupo de nomes")
    limits = (179, 255, 255)           # escala HSV do OpenCV
    result = {}
    for name, ranges in section.items():
        def valid(point):
            return isinstance(point, list) and len(point) == 3 and all(
                isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= top
                for v, top in zip(point, limits))
        if not isinstance(ranges, list) or not ranges or not all(
                isinstance(r, list) and len(r) == 2 and valid(r[0]) and valid(r[1])
                and all(low <= high for low, high in zip(*r)) for r in ranges):
            raise ProfileError(f"perfil: 'cores.{name}' deve ser uma lista de faixas "
                               "[[h, s, v], [h, s, v]] (h de 0 a 179; s e v de 0 a 255; "
                               "minimo <= maximo)")
        result[str(name)] = tuple((tuple(low), tuple(high)) for low, high in ranges)
    return result


def load_profile(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except OSError as exc:
        raise ProfileError(f"nao foi possivel ler o perfil: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ProfileError(f"perfil com YAML invalido: {exc}") from exc
    if not isinstance(data, dict):
        raise ProfileError("perfil vazio ou mal formado")
    known = {"name", "connection", "limits", "battery", "gps", "board", "failsafes",
             "vigilancia", "camera", "gpio", "permitir",
             "ajustes_vigilancia", "cores", "chegada", "rtl"}
    unknown = set(data) - known
    if unknown:
        raise ProfileError(f"perfil: chaves desconhecidas: {', '.join(sorted(unknown))}")
    for key in ("name", "connection", "limits", "battery", "gps"):
        if key not in data:
            raise ProfileError(f"perfil: falta a secao '{key}'")
    for section, allowed in SECTION_KEYS.items():
        content = data.get(section)
        if content is None:
            continue
        if not isinstance(content, dict):
            raise ProfileError(f"perfil: '{section}' deve ser um grupo de chaves")
        extra = set(content) - allowed
        if extra:
            raise ProfileError(f"perfil: chaves desconhecidas em '{section}': "
                               f"{', '.join(sorted(map(str, extra)))}")
    for key in ("hfov_graus", "atraso_s", "rotacao_graus"):
        if key in (data.get("camera") or {}):
            _number(data["camera"], key, "camera")
    conn, limits = data["connection"], data["limits"]
    battery, gps = data["battery"], data["gps"]
    if not conn.get("device"):
        raise ProfileError("perfil: falta 'connection.device'")
    profile = Profile(
        name=str(data["name"]),
        device=str(conn["device"]),
        baud=int(conn.get("baud", 115200)),
        max_alt_m=_number(limits, "max_alt_m", "limits", 1),
        max_dist_m=_number(limits, "max_dist_m", "limits", 1),
        max_speed_ms=_number(limits, "max_speed_ms", "limits", 0.1),
        cells=_number(battery, "cells", "battery", 1, 24, integer=True),
        min_cell_v=_number(battery, "min_cell_v", "battery", 2.5, 4.4),
        min_remaining_pct=_number(battery, "min_remaining_pct", "battery", 0, 100),
        min_fix=_number(gps, "min_fix", "gps", 3, integer=True),
        min_sats=_number(gps, "min_sats", "gps", 0, integer=True),
        max_hdop=_number(gps, "max_hdop", "gps", 0.1),
        camera=data.get("camera") or {},
        path=path,
    )
    if "min_cell_flight_v" in battery:
        profile.min_cell_flight_v = _number(battery, "min_cell_flight_v", "battery", 2.5, 4.4)
    if "min_remaining_flight_pct" in battery:
        profile.min_remaining_flight_pct = _number(battery, "min_remaining_flight_pct",
                                                   "battery", 0, 100)
    if "board" in data and "max_temp_c" in data["board"]:
        profile.max_board_temp_c = _number(data["board"], "max_temp_c", "board", 20, 120)
    for key, value in (data.get("failsafes") or {}).items():
        if key not in profile.required_failsafes or not isinstance(value, bool):
            raise ProfileError(f"perfil: 'failsafes.{key}' invalido")
        profile.required_failsafes[key] = value
    for key, value in (data.get("vigilancia") or {}).items():
        if key not in profile.watch or value not in ACTIONS:
            raise ProfileError(f"perfil: 'vigilancia.{key}' invalido (use {', '.join(ACTIONS)})")
        profile.watch[key] = value
    allowed = (data.get("permitir") or {}).get("armamento_sem_checagens", False)
    if not isinstance(allowed, bool):
        raise ProfileError("perfil: 'permitir.armamento_sem_checagens' e true ou false")
    profile.allow_skipped_arming_checks = allowed
    tuning = data.get("ajustes_vigilancia") or {}
    for key in tuning:
        profile.watch_tuning[key] = _number(tuning, key, "ajustes_vigilancia", 0, 600)
    arrival = data.get("chegada") or {}
    # minimos: tolerancia zero nunca e atingida; fator abaixo de 1 nao da tempo de chegar
    minimum = {"raio_m": 0.1, "altura_m": 0.1, "velocidade_ms": 0.05, "tempo_base_s": 0.0,
               "fator_tempo": 1.0}
    for key in arrival:
        profile.arrival[key] = _number(arrival, key, "chegada", minimum[key], 600)
    if "tempo_limite_s" in (data.get("rtl") or {}):
        profile.rtl_timeout_s = _number(data["rtl"], "tempo_limite_s", "rtl", 10, 1800)
    if data.get("cores") is not None:
        profile.colors = _colors(data["cores"])
    if data.get("gpio") is not None:
        try:
            profile.gpio = validate_config(data["gpio"])
        except ValueError as exc:
            raise ProfileError(f"perfil: {exc}") from exc
    return profile
