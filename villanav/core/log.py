# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Registro de execucao em JSON Lines, gravado linha a linha (sobrevive a quedas)."""

import json
import os
import threading
import time


class EventLog:
    def __init__(self, path=None):
        self._lock = threading.Lock()
        self._fh = None
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            self._fh = open(path, "a", encoding="utf-8", buffering=1)

    def write(self, kind, **data):
        record = {"t": round(time.time(), 3), "kind": kind, **data}
        with self._lock:
            if self._fh and not self._fh.closed:
                self._fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        return record

    def event(self, message, **data):
        """Mensagem destinada ao operador (aparece no acompanhamento)."""
        return self.write("event", message=message, **data)

    def close(self):
        with self._lock:
            if self._fh:
                self._fh.close()
