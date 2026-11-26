# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Intermediario TCP entre o VillaNav (porta 5990) e o SITL (5760), para injetar falhas."""

import socket
import threading

from pymavlink.dialects.v20 import ardupilotmega as mav

from tests.sitl import INSTANCE, VEHICLE_PORT

PROXY_PORT = 5990 + INSTANCE
PROXY_URL = f"tcp:127.0.0.1:{PROXY_PORT}"


class Proxy:
    def __init__(self, upstream=VEHICLE_PORT):
        self.upstream_port = upstream
        self.drop_down = False          # autopiloto -> VillaNav
        self.drop_up = False            # VillaNav -> autopiloto
        self.swallow = None             # f(msg) -> True: nao entrega ao autopiloto
        self.reject = None              # f(msg) -> True: responde ACK de recusa
        self.seen = []                  # mensagens do VillaNav
        self._halt = threading.Event()
        self._server = socket.socket()
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", PROXY_PORT))
        self._server.listen(1)
        self._server.settimeout(0.2)
        self._threads = [threading.Thread(target=self._accept, daemon=True)]
        self._threads[0].start()

    def _accept(self):
        while not self._halt.is_set():
            try:
                client, _ = self._server.accept()
            except OSError:
                continue
            server = socket.create_connection(("127.0.0.1", self.upstream_port))
            self._links = (client, server)
            for target in (self._up, self._down):
                thread = threading.Thread(target=target, args=(client, server), daemon=True)
                thread.start()

    def _pump(self, source, handle, *close):
        source.settimeout(0.2)
        while not self._halt.is_set():
            try:
                data = source.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            try:
                handle(data)
            except OSError:
                break
        for sock in close:
            sock.close()

    def _up(self, client, server):
        parser = mav.MAVLink(None)
        parser.robust_parsing = True
        replier = mav.MAVLink(None, srcSystem=1, srcComponent=1)

        def handle(data):
            for msg in parser.parse_buffer(data) or []:
                if msg.get_type() == "BAD_DATA":
                    continue
                self.seen.append(msg)
                if self.drop_up or (self.swallow and self.swallow(msg)):
                    continue
                if self.reject and self.reject(msg):
                    ack = mav.MAVLink_command_ack_message(
                        msg.command, mav.MAV_RESULT_DENIED, 0, 0,
                        msg.get_srcSystem(), msg.get_srcComponent())
                    client.sendall(ack.pack(replier))
                    continue
                server.sendall(bytes(msg.get_msgbuf()))

        self._pump(client, handle, client, server)

    def _down(self, client, server):
        def handle(data):
            if not self.drop_down:
                client.sendall(data)

        self._pump(server, handle, client, server)

    def kick(self):
        """Fecha a conexao atual (o VillaNav pode conectar de novo)."""
        for sock in self._links:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self):
        self._halt.set()
        self._threads[0].join(2)
        self._server.close()
