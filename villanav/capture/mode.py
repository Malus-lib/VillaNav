# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Modo captura (RF20-RF22): a missao e voada em AUTO; o VillaNav so fotografa.

NAO envia nenhum comando de voo, modo, armamento ou parametro. Avisa a estacao de solo por
STATUSTEXT (so neste modo). Roda sem terminal; encerra com SIGINT/SIGTERM.
"""

import queue
import signal
import time

from villanav.camera.sources import Camera, CameraError
from villanav.capture.recorder import PhotoRecorder, PoseTracker
from villanav.safety.preflight import check_disk, Report

CAMERA_COMPID = 100                  # MAV_COMP_ID_CAMERA
DIGICAM_CONTROL = 203                # MAV_CMD_DO_DIGICAM_CONTROL
SUMMARY_EVERY_S = 30.0
ERROR_REPEATS, ERROR_REPEAT_S = 3, 4.0
SEVERITY_ERROR, SEVERITY_INFO = 3, 6


class CaptureMode:
    def __init__(self, adapter, camera_spec, directory, log, delay_s=0.0,
                 summary_every=SUMMARY_EVERY_S):
        self.adapter = adapter
        self.log = log
        self.directory = directory
        self.camera_spec = camera_spec
        self.delay_s = delay_s
        self.summary_every = summary_every
        self.tracker = PoseTracker()
        self.triggers = queue.Queue()
        self.recorder = None
        self.stopped = False
        self._last_error = (None, 0.0)

    def on_message(self, msg, local_t):
        self.tracker.on_message(msg, local_t)
        if msg.get_type() == "COMMAND_LONG" and msg.command == DIGICAM_CONTROL \
                and int(msg.param5) == 1:
            self.triggers.put(local_t)

    def say(self, text, severity=SEVERITY_INFO):
        self.log.event(text)
        try:
            self.adapter.send_statustext(text, severity)
        except Exception as exc:            # um aviso nunca derruba a captura
            self.log.event(f"aviso nao enviado: {exc}")

    def error(self, text):
        message, when = self._last_error
        if text != message or time.monotonic() - when > 10.0:     # poucas mensagens
            self._last_error = (text, time.monotonic())
            self.say(f"VN ERRO: {text}", SEVERITY_ERROR)

    def fail(self, text):
        """Impedimento na partida: repete o aviso, pois a estacao pode nao estar ouvindo."""
        for attempt in range(ERROR_REPEATS):
            if attempt and not self.stopped:
                time.sleep(ERROR_REPEAT_S)
            self.say(f"VN ERRO: {text}", SEVERITY_ERROR)
        return False

    def summary(self):
        self.say(f"VN fotos pedidas {self.recorder.requested} salvas {self.recorder.saved}")

    def start(self):
        """Verifica camera, disco, enlace e relogio. Devolve False se algo impede."""
        self.adapter.add_listener(self.on_message)
        report = Report()
        check_disk(report)
        if not report.ok:
            return self.fail("pouco espaco em disco")
        try:
            camera = Camera(self.camera_spec, "foto", owner="captura")
            camera.read()
        except (CameraError, OSError) as exc:
            return self.fail(f"camera: {exc}")
        self.recorder = PhotoRecorder(camera, self.tracker, self.directory, self.delay_s)
        # o GPS pode levar minutos: espera, avisando de tempos em tempos
        warn_at = time.monotonic() + 20
        while self.tracker.pose_at(time.monotonic() - 0.3) is None:
            if self.stopped:
                camera.close()
                return False
            if time.monotonic() > warn_at:
                warn_at = time.monotonic() + self.summary_every
                self.say("VN ERRO: sem posicao/atitude ainda", SEVERITY_ERROR)
            time.sleep(0.2)
        self.say("VN captura pronta")
        return True

    def stop(self, *_args):
        self.stopped = True

    def run(self):
        last_summary = time.monotonic()
        last_ready = time.monotonic()
        was_armed = False
        while not self.stopped:
            try:
                self.triggers.get(timeout=0.2)
            except queue.Empty:
                pass
            else:
                try:
                    self.recorder.take()
                except Exception as exc:     # falha nunca altera o voo
                    self.error(str(exc))
            armed = bool(self.adapter.armed)
            now = time.monotonic()
            # resumo periodico: o silencio tambem indica problema
            if (armed and now - last_summary >= self.summary_every) or (was_armed and not armed):
                self.summary()
                last_summary = now
            was_armed = armed
            # em solo, repete o 'pronto': quem conectar a estacao depois tambem ve
            if armed:
                last_ready = now
            elif now - last_ready >= self.summary_every:
                self.say("VN captura pronta")
                last_ready = now
        self.recorder.camera.close()
        self.log.event(f"captura encerrada: pedidas {self.recorder.requested}, "
                       f"salvas {self.recorder.saved}, em {self.directory}")

    def install_signals(self):
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
