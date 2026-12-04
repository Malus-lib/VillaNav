# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Medicoes de desempenho. O benchmark NAO prova que a placa e segura para voar."""

import hashlib
import os
import statistics
import tempfile
import time

from villanav.safety.watch import board_temperature_c

SYNTHETIC_MODEL = os.path.join(os.path.dirname(__file__), "synthetic.onnx")


def _timed(function, seconds, minimum=5):
    times, end = [], time.perf_counter() + seconds
    while len(times) < minimum or time.perf_counter() < end:
        start = time.perf_counter()
        function()
        times.append((time.perf_counter() - start) * 1000.0)
    times.sort()
    return {"mean_ms": round(statistics.fmean(times), 2),
            "p95_ms": round(times[min(len(times) - 1, int(0.95 * len(times)))], 2),
            "samples": len(times)}


def cpu_score(seconds=1.0):
    """MB/s de SHA-256 em um nucleo."""
    block = bytes(1 << 20)
    count, start = 0, time.perf_counter()
    while time.perf_counter() - start < seconds:
        hashlib.sha256(block).digest()
        count += 1
    return round(count / (time.perf_counter() - start), 1)


def opencv_tests(seconds=1.0):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    frame = np.random.default_rng(0).integers(0, 255, (480, 640, 3), np.uint8)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    frame[100:260, 200:360] = 255
    frame[120:240, 220:340] = cv2.cvtColor(
        cv2.aruco.generateImageMarker(dictionary, 7, 120), cv2.COLOR_GRAY2BGR)
    detector = cv2.aruco.ArucoDetector(dictionary)
    assert detector.detectMarkers(frame)[1] is not None
    return {"version": cv2.__version__,
            "resize": _timed(lambda: cv2.resize(frame, (320, 240)), seconds / 2),
            "aruco_640x480": _timed(lambda: detector.detectMarkers(frame), seconds)}


def inference_test(model=None, seconds=2.0):
    try:
        import numpy as np
        import onnxruntime as ort
    except ImportError:
        return None
    path = model or SYNTHETIC_MODEL
    options = ort.SessionOptions()
    options.log_severity_level = 3
    session = ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])
    inputs = {}
    for item in session.get_inputs():
        shape = [d if isinstance(d, int) and d > 0 else (1 if i == 0 else 320)
                 for i, d in enumerate(item.shape)]
        inputs[item.name] = np.zeros(shape, np.float32)
    result = _timed(lambda: session.run(None, inputs), seconds)
    result.update(backend="onnxruntime-cpu", synthetic=model is None,
                  model=os.path.basename(path))
    return result


def disk_write(path=".", megabytes=64):
    block = os.urandom(1 << 20)
    with tempfile.NamedTemporaryFile(dir=path) as fh:
        start = time.perf_counter()
        for _ in range(megabytes):
            fh.write(block)
        fh.flush()
        os.fsync(fh.fileno())
        return round(megabytes / (time.perf_counter() - start), 1)


def camera_capture(source, seconds=2.0):
    from villanav.camera.sources import open_source
    camera = open_source(source)
    try:
        return _timed(camera.read, seconds)
    finally:
        camera.close()


def thermal_stress(seconds):
    """Compara a velocidade antes e depois de carregar todos os nucleos."""
    import multiprocessing

    before = cpu_score()
    start_temp = board_temperature_c()
    context = multiprocessing.get_context("spawn")
    workers = [context.Process(target=cpu_score, args=(seconds,), daemon=True)
               for _ in range(os.cpu_count())]
    for worker in workers:
        worker.start()
    hottest = start_temp
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(min(1.0, max(0.0, end - time.monotonic())))
        now = board_temperature_c()
        if now is not None:
            hottest = max(hottest or now, now)
    after = cpu_score()
    for worker in workers:
        worker.join(seconds + 5)
    return {"seconds": seconds, "temp_start_c": start_temp, "temp_max_c": hottest,
            "cpu_before_mbs": before, "cpu_after_mbs": after,
            "drop_pct": round(100 * (1 - after / before), 1)}


# limiares nao calibrados em placas reais
ARUCO_MAX_MS = 100.0
SLOW_MAX_MS = 1000.0
REALTIME_MAX_MS = 100.0


def classify(opencv, inference):
    """A (+ neural quase em tempo real), B (+ neural lenta), C (+ visao classica), D (so
    movimento). A e a melhor."""
    if not opencv or opencv["aruco_640x480"]["p95_ms"] > ARUCO_MAX_MS:
        return "D"
    if not inference or inference["p95_ms"] > SLOW_MAX_MS:
        return "C"
    return "A" if inference["p95_ms"] <= REALTIME_MAX_MS else "B"
