# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""RF3: recusar outro autopiloto ou tipo de veiculo (HEARTBEAT falso por UDP)."""

import threading
from contextlib import contextmanager

import pytest
from pymavlink import mavutil

from villanav.flight.adapter import FlightError
from villanav.flight.pymavlink_adapter import PymavlinkAdapter


ARDUPILOT = mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA
MULTIRROTORES = ["TRICOPTER", "QUADROTOR", "COAXIAL", "HEXAROTOR", "OCTOROTOR", "DECAROTOR",
                 "DODECAROTOR"]
OUTROS = ["FIXED_WING", "HELICOPTER", "GROUND_ROVER", "SUBMARINE", "VTOL_TILTROTOR"]


def mav_type(name):
    return getattr(mavutil.mavlink, "MAV_TYPE_" + name)


@contextmanager
def veiculo_falso(vehicle_type, autopilot, port):
    stop = threading.Event()
    fake = mavutil.mavlink_connection(f"udpout:127.0.0.1:{port}", source_system=1,
                                      source_component=1)

    def beat():
        while not stop.is_set():
            fake.mav.heartbeat_send(vehicle_type, autopilot, 0, 0, 0)
            stop.wait(0.2)

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield PymavlinkAdapter(f"udpin:127.0.0.1:{port}")
    finally:
        stop.set()
        thread.join(2)
        fake.close()


@pytest.mark.parametrize("vehicle_type,autopilot,texto", [
    (mav_type("QUADROTOR"), mavutil.mavlink.MAV_AUTOPILOT_PX4, "ArduPilot"),
    *[(mav_type(name), ARDUPILOT, "multirrotor") for name in OUTROS],
])
def test_recusa(vehicle_type, autopilot, texto):
    with veiculo_falso(vehicle_type, autopilot, 14661) as vehicle:
        with pytest.raises(FlightError, match=texto):
            vehicle.connect(timeout=10)


@pytest.mark.parametrize("name", MULTIRROTORES)
def test_multirrotor_aceito(name):
    with veiculo_falso(mav_type(name), ARDUPILOT, 14663) as vehicle:
        try:
            vehicle.connect(timeout=10)
            assert vehicle.vehicle_type == mav_type(name)
        finally:
            vehicle.close()


def test_conexao_tcp_fechada_nao_gira_em_falso_e_reconecta(capfd):
    """Regressao: um EOF fazia o laco usar 100% da CPU e imprimir sem parar."""
    import socket
    import time

    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 14662))
    server.listen(1)
    encoder = mavutil.mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
    clients, stop = [], threading.Event()

    def serve():
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                client, _ = server.accept()
            except OSError:
                continue
            clients.append(client)
            while not stop.is_set() and client.fileno() >= 0:
                message = encoder.heartbeat_encode(mavutil.mavlink.MAV_TYPE_QUADROTOR, 3,
                                                   0, 0, 0)
                try:
                    client.sendall(message.pack(encoder))
                except OSError:
                    break
                stop.wait(0.2)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    vehicle = PymavlinkAdapter("tcp:127.0.0.1:14662")
    try:
        vehicle.connect(timeout=10)
        clients[0].shutdown(socket.SHUT_RDWR)
        clients[0].close()
        started = time.process_time()
        time.sleep(3.0)
        assert time.process_time() - started < 0.8
        deadline = time.monotonic() + 5
        while (len(clients) < 2 or vehicle.age("HEARTBEAT") > 1) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert len(clients) >= 2 and vehicle.age("HEARTBEAT") < 1, "nao reconectou"
        assert len(capfd.readouterr().out) < 2000
    finally:
        stop.set()
        vehicle.close()
        thread.join(2)
        server.close()
