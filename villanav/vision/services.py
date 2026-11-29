# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Fabricas das capacidades 'camera' e 'detector' que uma rotina declara em 'exige'."""

import os

from villanav.camera.sources import Camera, is_registered
from villanav.capture.recorder import PhotoRecorder, PoseTracker
from villanav.core.capabilities import capability


class CameraService:
    def __init__(self, camera, directory, settings):
        self.camera = camera
        self.tracker = PoseTracker()
        self.recorder = PhotoRecorder(camera, self.tracker, directory,
                                      float(settings.get("atraso_s", 0.0)))
        self.rotation_deg = float(settings.get("rotacao_graus", 0.0))
        hfov = settings.get("hfov_graus")
        self.hfov_deg = None if hfov is None else float(hfov)

    def attach(self, adapter):
        adapter.add_listener(self.tracker.on_message)

    def read(self, profile="video"):
        return self.camera.read(profile)

    def take(self):
        return self.recorder.take()

    def close(self):
        self.camera.close()


def camera_source(profile):
    """Caminhos relativos valem a partir da pasta do perfil."""
    source = profile.camera.get("fonte")
    if source is None:
        raise ValueError("o perfil nao tem 'camera.fonte'")
    text = str(source)
    if text.isdigit() or text.startswith("/dev/") or is_registered(text):
        return text
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(profile.path)), text))


@capability("camera")
def make_camera(profile, header, log, run_dir):
    camera = Camera(camera_source(profile), "video", owner="missao")
    service = CameraService(camera, os.path.join(run_dir or ".", "fotos"), profile.camera)
    service.colors = profile.colors

    def check(report):
        try:
            frame = camera.read("video")
        except Exception as exc:
            report.add("Capacidades", "camera", False, str(exc))
            return
        height, width = frame.image.shape[:2]
        report.add("Capacidades", "camera", True, f"quadro de {width}x{height}")

    return service, check


@capability("detector")
def make_detector(profile, header, log, run_dir):
    import numpy as np

    from villanav.vision.registry import create_detector

    if not header.modelos:
        raise ValueError("declare os modelos em ROTINA.modelos")
    base = header.pasta or os.getcwd()
    models = {}
    for name, classes in header.modelos.items():
        detector = create_detector(os.path.normpath(os.path.join(base, name)), classes)
        detector.infer(np.zeros((480, 640, 3), np.uint8))     # aquece antes do voo
        models[name] = detector

    def check(report):
        report.add("Capacidades", "detector", True, "modelos carregados: " + ", ".join(models))

    return models, check
