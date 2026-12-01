# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Conversoes locais de coordenadas (aproximacao plana, adequada a poucas centenas de metros)."""

import math

EARTH_RADIUS_M = 6378137.0


def offset_latlon(lat, lon, north_m, east_m):
    """Ponto deslocado de (lat, lon) em metros para norte e leste."""
    d_lat = math.degrees(north_m / EARTH_RADIUS_M)
    d_lon = math.degrees(east_m / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return lat + d_lat, lon + d_lon


def north_east_m(lat0, lon0, lat, lon):
    """Deslocamento (norte, leste) em metros de (lat0, lon0) ate (lat, lon)."""
    north = math.radians(lat - lat0) * EARTH_RADIUS_M
    east = math.radians(lon - lon0) * EARTH_RADIUS_M * math.cos(math.radians(lat0))
    return north, east


def distance_m(lat0, lon0, lat, lon):
    return math.hypot(*north_east_m(lat0, lon0, lat, lon))


def wrap_deg(degrees):
    """O mesmo angulo entre -180 e 180."""
    return (degrees + 180.0) % 360.0 - 180.0


def body_to_north_east(forward_m, right_m, heading_deg):
    """Gira (frente, direita) do referencial do drone para (norte, leste)."""
    h = math.radians(heading_deg)
    north = forward_m * math.cos(h) - right_m * math.sin(h)
    east = forward_m * math.sin(h) + right_m * math.cos(h)
    return north, east
