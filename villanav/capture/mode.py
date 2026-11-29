# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Modo captura (RF20-RF22): a missao e voada em AUTO; o VillaNav so fotografa.

NAO envia nenhum comando de voo, modo, armamento ou parametro (le o CAM1_TYPE). Avisa a
estacao de solo por STATUSTEXT (so neste modo). Roda sem terminal; encerra com SIGINT/SIGTERM.
O andamento fica em um arquivo de estado, para a TUI mostrar sem abrir a porta.
"""

import os
import queue
import signal
import time

from villanav.camera.sources import Camera, CameraError
from villanav.capture.recorder import PhotoRecorder, PoseTracker
from villanav.core import session
from villanav.safety.preflight import check_disk, Report

CAMERA_COMPID = 100                  # MAV_COMP_ID_CAMERA
DIGICAM_CONTROL = 203                # MAV_CMD_DO_DIGICAM_CONTROL
SUMMARY_EVERY_S = 30.0
ERROR_REPEATS, ERROR_REPEAT_S = 3, 4.0
SEVERITY_ERROR, SEVERITY_WARNING, SEVERITY_INFO = 3, 4, 6
CAMERA_MAVLINK = 5                   # valor de CAM1_TYPE que entrega os disparos aqui
STATE_EVERY_S = 1.0


class CaptureMode:
    def __init__(self, adapter, camera_spec, directory, log, delay_s=0.0,
                 summary_every=SUMMARY_EVERY_S, state_path=None):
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
        self.state_path = state_path
        self.status = "partida"
        self.cam1_type = None
        self.errors = 0
        self.messages = []
        self._state_at = 0.0

    def write_state(self, force=True):
        """Andamento para quem quiser ler (a TUI). Nunca derruba a captura."""
        if not self.state_path or (not force and time.monotonic() - self._state_at
                                   < STATE_EVERY_S):
            return
        self._state_at = time.monotonic()
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            session.write_json(self.state_path, {
                "updated": time.time(), "pid": os.getpid(), "status": self.status,
                "directory": os.path.abspath(self.directory), "cam1_type": self.cam1_type,
                "requested": self.recorder.requested if self.recorder else 0,
                "saved": self.recorder.saved if self.recorder else 0,
                "errors": self.errors, "messages": self.messages[-5:]})
        except OSError:
            pass

    def check_trigger(self):
        """Le o CAM1_TYPE (so leitura). Sem 5, os disparos da missao nao chegam aqui."""
        try:
            self.cam1_type = self.adapter.get_param("CAM1_TYPE")
        except Exception as exc:
            self.log.event(f"CAM1_TYPE nao lido: {exc}")
            self.cam1_type = None

    def warn_trigger(self):
        """Aviso apenas: a captura continua funcionando."""
        if self.cam1_type == CAMERA_MAVLINK:
            return
        if self.cam1_type is None:
            self.say("VN AVISO: CAM1_TYPE sem resposta", SEVERITY_WARNING)
        else:
            self.say(f"VN AVISO: CAM1_TYPE={self.cam1_type:g}, precisa ser 5",
                     SEVERITY_WARNING)

    def on_message(self, msg, local_t):
        self.tracker.on_message(msg, local_t)
        if msg.get_type() == "COMMAND_LONG" and msg.command == DIGICAM_CONTROL \
                and int(msg.param5) == 1:
            self.triggers.put(local_t)

    def say(self, text, severity=SEVERITY_INFO):
        self.log.event(text)
        self.messages = (self.messages + [f"{time.strftime('%H:%M:%S')} {text}"])[-5:]
        try:
            self.adapter.send_statustext(text, severity)
        except Exception as exc:            # um aviso nunca derruba a captura
            self.log.event(f"aviso nao enviado: {exc}")
        self.write_state()

    def error(self, text):
        self.errors += 1
        message, when = self._last_error
        if text != message or time.monotonic() - when > 10.0:     # poucas mensagens
            self._last_error = (text, time.monotonic())
            self.say(f"VN ERRO: {text}", SEVERITY_ERROR)

    def fail(self, text):
        """Impedimento na partida: repete o aviso, pois a estacao pode nao estar ouvindo."""
        self.status = "falhou"
        self.errors += 1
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
        self.status = "esperando posicao"
        warn_at = time.monotonic() + 20
        while self.tracker.pose_at(time.monotonic() - 0.3) is None:
            if self.stopped:
                camera.close()
                self.status = "encerrada"
                self.write_state()
                return False
            self.write_state(force=False)
            if time.monotonic() > warn_at:
                warn_at = time.monotonic() + self.summary_every
                self.say("VN ERRO: sem posicao/atitude ainda", SEVERITY_ERROR)
            time.sleep(0.2)
        self.check_trigger()
        self.status = "pronta"
        self.say("VN captura pronta")
        self.warn_trigger()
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
                if self.cam1_type != CAMERA_MAVLINK:
                    self.check_trigger()          # so em solo: pode ter sido corrigido
                    self.warn_trigger()
                last_ready = now
            self.write_state(force=False)
        self.recorder.camera.close()
        self.status = "encerrada"
        self.write_state()
        self.log.event(f"captura encerrada: pedidas {self.recorder.requested}, "
                       f"salvas {self.recorder.saved}, em {self.directory}")

    def install_signals(self):
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
