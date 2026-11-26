# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Numeros dos modos do ArduCopter (ArduCopter/mode.h)."""

COPTER_MODES = {
    0: "STABILIZE", 1: "ACRO", 2: "ALT_HOLD", 3: "AUTO", 4: "GUIDED", 5: "LOITER",
    6: "RTL", 7: "CIRCLE", 9: "LAND", 11: "DRIFT", 13: "SPORT", 14: "FLIP",
    15: "AUTOTUNE", 16: "POSHOLD", 17: "BRAKE", 18: "THROW", 19: "AVOID_ADSB",
    20: "GUIDED_NOGPS", 21: "SMART_RTL", 22: "FLOWHOLD", 23: "FOLLOW", 24: "ZIGZAG",
    25: "SYSTEMID", 26: "AUTOROTATE", 27: "AUTO_RTL", 28: "TURTLE",
}
MODE_NUMBERS = {name: number for number, name in COPTER_MODES.items()}

# MAV_TYPE aceitos como multirrotor: tri, quad, coax, hexa, octa, deca, dodeca.
MULTIROTOR_TYPES = {2, 3, 13, 14, 15, 29, 35}


def mode_name(number):
    return COPTER_MODES.get(number, f"MODO_{number}")
