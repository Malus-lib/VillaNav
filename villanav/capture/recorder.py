# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Grava fotos georreferenciadas. Usado pelo modo captura e pelos blocos de uma missao."""

import json
import os
import threading
import time

from villanav.geo.exif import GEO_HEADER, geo_line, write_gps_exif
from villanav.geo.history import PoseHistory
from villanav.timesync import ClockSync


class PoseTracker:
    """Alimentado pelas mensagens do autopiloto; responde a pose num instante local."""

    def __init__(self):
        self.history = PoseHistory()
        self.clock = ClockSync()

    def on_message(self, msg, local_t):
        kind = msg.get_type()
        if kind not in ("GLOBAL_POSITION_INT", "ATTITUDE"):
            return
        self.clock.add(msg.time_boot_ms, local_t)
        boot = msg.time_boot_ms / 1000.0
        if kind == "ATTITUDE":
            degrees = 57.29577951308232
            self.history.attitude.add(boot, roll=msg.roll * degrees, pitch=msg.pitch * degrees,
                                      yaw=msg.yaw * degrees)
        elif msg.lat or msg.lon:
            self.history.position.add(boot, lat=msg.lat / 1e7, lon=msg.lon / 1e7,
                                      alt=msg.alt / 1000.0, alt_rel=msg.relative_alt / 1000.0)

    def pose_at(self, local_t):
        """Pose no instante local (relogio monotonico), ou None."""
        if not self.clock.ready:
            return None
        return self.history.at(self.clock.to_boot_s(local_t))


class PhotoRecorder:
    def __init__(self, camera, tracker, directory, delay_s=0.0):
        self.camera = camera
        self.tracker = tracker
        self.directory = directory
        self.delay_s = delay_s          # atraso da camera (do instante real ate a leitura)
        self.requested = 0
        self.saved = 0
        self._lock = threading.Lock()

    def _prepare(self):
        images = os.path.join(self.directory, "images")
        os.makedirs(images, exist_ok=True)
        geo = os.path.join(self.directory, "geo.txt")
        if not os.path.exists(geo):
            with open(geo, "w") as fh:
                fh.write(GEO_HEADER + "\n")
        return images, geo

    def take(self, wait_pose_s=1.5):
        """Fotografa, georreferencia e grava. Levanta em caso de falha."""
        import cv2

        with self._lock:
            self.requested += 1
            frame = self.camera.read("foto")
            instant = frame.t - self.delay_s
            deadline = time.monotonic() + wait_pose_s
            while True:     # espera a amostra posterior para interpolar
                pose = self.tracker.pose_at(instant)
                if pose is not None and self.tracker.history.position._data[-1][0] \
                        >= self.tracker.clock.to_boot_s(instant):
                    break
                if time.monotonic() > deadline:
                    break
                time.sleep(0.05)
            if pose is None:
                raise RuntimeError("sem posicao e atitude no instante da foto")
            images, geo = self._prepare()
            name = f"foto_{self.saved + 1:04d}.jpg"
            path = os.path.join(images, name)
            if not cv2.imwrite(path, frame.image, [cv2.IMWRITE_JPEG_QUALITY, 95]):
                raise RuntimeError("nao foi possivel gravar a foto (disco?)")
            write_gps_exif(path, pose["lat"], pose["lon"], pose["alt"], pose["yaw"])
            with open(geo, "a") as fh:
                fh.write(geo_line(name, pose) + "\n")
            with open(os.path.join(self.directory, "fotos.jsonl"), "a") as fh:
                fh.write(json.dumps({"foto": name, "t": time.time(), **pose}) + "\n")
            self.saved += 1
            return path, pose
