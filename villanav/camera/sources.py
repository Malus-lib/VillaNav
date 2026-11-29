# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Camada unica de camera. So este modulo abre dispositivos (RF23, RF25).

Fontes: arquivo de imagem, pasta de imagens, arquivo de video, camera USB (V4L2),
picamera2 e as registradas por plugins (register_camera). USB e CSI estao NAO TESTADAS.
"""

import glob
import hashlib
import os
import tempfile
import threading
import time
from dataclasses import dataclass

from villanav.core.session import Lock

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp")
PROFILES = {"foto": None, "video": 640}      # largura maxima (None = resolucao total)


class CameraError(RuntimeError):
    pass


@dataclass
class Frame:
    image: object          # matriz BGR do OpenCV
    t: float               # time.monotonic() da captura
    index: int


def _cv2():
    try:
        import cv2
    except ImportError as exc:
        raise CameraError("OpenCV nao instalado: pip install villanav[visao]") from exc
    return cv2


CAMERAS = {}                 # nome -> classe registrada por um plugin
MIN_PERIOD_S = 1.0 / 60      # um read() que nao bloqueia nao pode ocupar um nucleo


def register_camera(name):
    """Registra uma camera de fora do nucleo. No perfil: fonte: "nome" ou "nome:argumento".

    A classe recebe o argumento (texto ou None) e oferece read(), que devolve a imagem BGR
    mais nova (ou None se a camera falhou), e close().
    """
    def decorator(cls):
        if not name or ":" in name or name.isdigit() or name == "picamera2":
            raise ValueError(f"nome de camera invalido: {name!r}")
        if name in CAMERAS and CAMERAS[name].__qualname__ != cls.__qualname__:
            raise ValueError(f"camera '{name}' ja registrada")
        CAMERAS[name] = cls
        return cls
    return decorator


def is_registered(spec):
    return str(spec).partition(":")[0] in CAMERAS


class ImagesSource:
    """Uma imagem (repetida) ou uma pasta, em ordem alfabetica e em ciclo."""

    def __init__(self, path, fps=10.0):
        self.cv2 = _cv2()
        if os.path.isdir(path):
            self.paths = sorted(p for p in glob.glob(os.path.join(path, "*"))
                                if p.lower().endswith(IMAGE_EXTENSIONS))
        else:
            self.paths = [path]
        if not self.paths:
            raise CameraError(f"nenhuma imagem em {path}")
        self.period = 1.0 / fps
        self.position = 0
        self._last = 0.0

    def grab(self):
        time.sleep(max(0.0, self._last + self.period - time.monotonic()))
        self._last = time.monotonic()
        path = self.paths[self.position % len(self.paths)]
        self.position += 1
        image = self.cv2.imread(path)
        if image is None:
            raise CameraError(f"imagem ilegivel ou removida: {path}")
        return image, self._last

    def close(self):
        pass


class VideoSource:
    """Arquivo de video, na velocidade original, em ciclo."""

    def __init__(self, path):
        self.cv2 = _cv2()
        self.capture = self.cv2.VideoCapture(path)
        if not self.capture.isOpened():
            raise CameraError(f"video ilegivel: {path}")
        self.period = 1.0 / (self.capture.get(self.cv2.CAP_PROP_FPS) or 15.0)
        self._last = 0.0

    def grab(self):
        time.sleep(max(0.0, self._last + self.period - time.monotonic()))
        self._last = time.monotonic()
        ok, image = self.capture.read()
        if not ok:
            self.capture.set(self.cv2.CAP_PROP_POS_FRAMES, 0)
            ok, image = self.capture.read()
        if not ok:
            raise CameraError("fim do video")
        return image, self._last

    def close(self):
        self.capture.release()


class LiveSource:
    """Camera ao vivo: uma thread le sem parar e so o quadro mais recente e entregue."""

    def __init__(self, read, release):
        self._read, self._release = read, release
        self._latest = None
        self._error = None
        self._cond = threading.Condition()
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._seen = 0.0

    def _loop(self):
        while not self._halt.is_set():
            image = self._read()
            with self._cond:
                if image is None:
                    self._error = "camera desconectada ou sem imagem"
                else:
                    self._latest, self._error = (image, time.monotonic()), None
                self._cond.notify_all()
            if image is None:
                time.sleep(0.1)

    def grab(self):
        with self._cond:
            ok = self._cond.wait_for(
                lambda: self._latest is not None and self._latest[1] > self._seen, 2.0)
            if not ok:
                raise CameraError(self._error or "camera sem quadros novos ha 2 s")
            image, stamp = self._latest
            self._seen = stamp
            return image, stamp

    def close(self):
        self._halt.set()
        self._thread.join(2.0)
        self._release()


def _usb(index):
    cv2 = _cv2()
    capture = cv2.VideoCapture(index, cv2.CAP_V4L2)
    if not capture.isOpened():
        raise CameraError(f"nao foi possivel abrir a camera USB {index}")
    return LiveSource(lambda: (lambda ok, img: img if ok else None)(*capture.read()),
                      capture.release)


def _picamera():
    try:
        from picamera2 import Picamera2
    except ImportError as exc:
        raise CameraError("picamera2 nao instalado (Raspberry Pi OS)") from exc
    camera = Picamera2()
    camera.configure(camera.create_video_configuration(main={"format": "RGB888"}))
    camera.start()
    return LiveSource(camera.capture_array, camera.stop)


def _plugin(text):
    name, _, argument = text.partition(":")
    try:
        device = CAMERAS[name](argument or None)
    except CameraError:
        raise
    except Exception as exc:
        raise CameraError(f"camera '{name}': {type(exc).__name__}: {exc}") from exc
    last = [0.0]

    def read():
        time.sleep(max(0.0, last[0] + MIN_PERIOD_S - time.monotonic()))
        last[0] = time.monotonic()
        try:
            return device.read()
        except Exception:        # vira "camera sem imagem"; a thread continua
            return None

    return LiveSource(read, device.close)


def _make(spec, fps):
    text = str(spec)
    if is_registered(text):
        return _plugin(text)
    if text == "picamera2":
        return _picamera()
    if text.isdigit() or text.startswith("/dev/video"):
        return _usb(int(text.replace("/dev/video", "")))
    if not os.path.exists(text):
        raise CameraError(f"fonte de camera nao encontrada: {text} (camera de plugin? use "
                          "--plugins)")
    if os.path.isdir(text) or text.lower().endswith(IMAGE_EXTENSIONS):
        return ImagesSource(text, fps)
    return VideoSource(text)


class Camera:
    """Dona exclusiva de uma camera entre processos. A trava cai se o processo morrer."""

    def __init__(self, spec, profile="video", owner="missao", fps=10.0):
        if profile not in PROFILES:
            raise CameraError(f"perfil de camera desconhecido: {profile}")
        self.profile = profile
        key = str(spec)
        if os.path.exists(key):
            key = os.path.realpath(key)
        digest = hashlib.sha256(key.encode()).hexdigest()[:12]
        self._lock = Lock(os.path.join(tempfile.gettempdir(), f"villanav-camera-{digest}.lock"),
                          owner)
        if not self._lock.acquire():
            raise CameraError(f"camera em uso pelo modo '{self._lock.holder}'")
        try:
            self._source = _make(spec, fps)
        except BaseException:
            self._lock.release()
            raise
        self._index = 0
        self._guard = threading.Lock()

    def read(self, profile=None):
        profile = profile or self.profile
        with self._guard:
            image, stamp = self._source.grab()
            self._index += 1
            index = self._index
        width = PROFILES[profile]
        if width and image.shape[1] > width:
            cv2 = _cv2()
            image = cv2.resize(image, (width, round(image.shape[0] * width / image.shape[1])))
        return Frame(image, stamp, index)

    def close(self):
        if self._source:
            self._source.close()
            self._source = None
        self._lock.release()


def open_source(spec, profile="video", owner="bench"):
    return Camera(spec, profile, owner)
