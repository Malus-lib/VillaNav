# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""'Pronto para mapear?': conferencias de SOMENTE LEITURA, em processo separado.

    python -m villanav.tui.mapa PERFIL PASTA_DE_PLUGINS

Com o servico de captura rodando, a camera e a porta serial sao dele e nao sao abertas.
"""

import subprocess
import sys

from villanav.core import launch
from villanav.tui import dados

SERVICE = "villanav-captura"
CAMERA_MAVLINK = 5


def line(ok, text):
    return f"[{' OK  ' if ok else 'FALHA'}] {text}"


def service(question):
    """'is-active' ou 'is-enabled' do servico (so leitura, sem privilegio)."""
    try:
        return subprocess.run(["systemctl", question, SERVICE], capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def check_camera(profile):
    from villanav.camera.sources import Camera
    from villanav.vision.services import camera_source

    try:
        camera = Camera(camera_source(profile), "foto", owner="conferencia")
        try:
            camera.read()
        finally:
            camera.close()
    except Exception as exc:
        return line(False, f"camera: {exc}")
    return line(True, "o perfil tem camera e ela abre")


def check_trigger(profile):
    from villanav.flight.pymavlink_adapter import PymavlinkAdapter

    vehicle = PymavlinkAdapter(profile.device, profile.baud)
    try:
        vehicle.connect(timeout=10)
        value = vehicle.get_param("CAM1_TYPE")
    except Exception as exc:
        return line(False, f"Pixhawk: {exc}")
    finally:
        vehicle.close()
    if value == CAMERA_MAVLINK:
        return line(True, "CAM1_TYPE na Pixhawk e 5")
    shown = "sem resposta" if value is None else f"{value:g}"
    return line(False, f"CAM1_TYPE na Pixhawk: {shown}; precisa ser 5 (e reiniciar a Pixhawk)")


def capture_holds_port():
    """Motivo, se a captura (comando ou servico) esta com a porta da Pixhawk."""
    state = dados.capture_state()
    if (state and state["running"]) or service("is-active") == "active":
        return "a captura esta rodando e a porta da Pixhawk e dela. Pare a captura antes."
    return None


def mission_running():
    try:
        launch.ensure_no_mission()
    except launch.Refused as refused:
        return str(refused)
    return None


def from_capture(state):
    """Com a captura rodando, o que ela mesma leu."""
    if not state or not state["running"]:
        return [line(True, "servico rodando: a camera e a porta sao dele (nao conferidas)")]
    ready = state.get("status") == "pronta"
    lines = [line(ready, "captura rodando: " + ("pronta" if ready
                                                else str(state.get("status"))))]
    value = state.get("cam1_type")
    if ready:
        shown = "sem resposta" if value is None else f"{value:g}"
        lines.append(line(value == CAMERA_MAVLINK, "CAM1_TYPE na Pixhawk e 5"
                          if value == CAMERA_MAVLINK
                          else f"CAM1_TYPE na Pixhawk: {shown}; precisa ser 5"))
    return lines


def checks(profile, active, enabled, state=None):
    flying = mission_running()
    if flying:                          # um segundo leitor da porta atrapalharia o voo
        lines = [line(False, flying)]
    elif active or (state and state["running"]):
        lines = from_capture(state)
    else:
        lines = [check_camera(profile), check_trigger(profile)]
    lines.append(line(enabled, "inicio automatico instalado" if enabled
                      else "inicio automatico nao instalado          [V] como instalar"))
    return lines


def main(argv):
    from villanav.core.plugins import load_plugins
    from villanav.safety.profile import load_profile

    try:
        load_plugins(argv[1])
        profile = load_profile(argv[0])
        for text in checks(profile, service("is-active") == "active",
                           service("is-enabled") == "enabled", dados.capture_state()):
            print(text)
    except Exception as exc:
        print(line(False, f"{type(exc).__name__}: {exc}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
