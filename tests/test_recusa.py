# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""RF3: recusar outro autopiloto ou tipo de veiculo (HEARTBEAT falso por UDP)."""

import threading

import pytest
from pymavlink import mavutil

from villanav.flight.adapter import FlightError
from villanav.flight.pymavlink_adapter import PymavlinkAdapter


@pytest.mark.parametrize("vehicle_type,autopilot,texto", [
    (mavutil.mavlink.MAV_TYPE_QUADROTOR, mavutil.mavlink.MAV_AUTOPILOT_PX4, "ArduPilot"),
    (mavutil.mavlink.MAV_TYPE_FIXED_WING, mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
     "multirrotor"),
])
def test_recusa(vehicle_type, autopilot, texto):
    stop = threading.Event()
    fake = mavutil.mavlink_connection("udpout:127.0.0.1:14661", source_system=1,
                                      source_component=1)

    def beat():
        while not stop.is_set():
            fake.mav.heartbeat_send(vehicle_type, autopilot, 0, 0, 0)
            stop.wait(0.2)

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        with pytest.raises(FlightError, match=texto):
            PymavlinkAdapter("udpin:127.0.0.1:14661").connect(timeout=10)
    finally:
        stop.set()
        thread.join(2)
        fake.close()
