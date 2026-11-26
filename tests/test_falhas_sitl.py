# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Testes de falha obrigatorios (07), no SITL, com o processo real da missao."""

import os
import signal
import threading
import time

import pytest
from pymavlink import mavutil
from pymavlink.dialects.v20 import ardupilotmega as mav

from tests.missions import HOVER, Flight
from villanav.core.executor import MSG_LAND_OK, MSG_LAND_SENT
from villanav.core.monitor import ALERT, Monitor

pytestmark = pytest.mark.sitl
LAND, RTL, LOITER, GUIDED = 9, 6, 5, 4


def asks_land(msg):
    return (msg.get_type() == "COMMAND_LONG"
            and msg.command == mav.MAV_CMD_DO_SET_MODE and int(msg.param2) == LAND)


def mode_requests_after(proxy, index):
    """Comandos de modo ou movimento enviados pelo VillaNav a partir de 'index'."""
    out = []
    for m in proxy.seen[index:]:
        kind = m.get_type()
        if kind.startswith("SET_POSITION_TARGET"):
            out.append(kind)
        elif kind == "COMMAND_LONG" and m.command in (
                mav.MAV_CMD_DO_SET_MODE, mav.MAV_CMD_COMPONENT_ARM_DISARM,
                mav.MAV_CMD_NAV_TAKEOFF, mav.MAV_CMD_NAV_LAND):
            out.append(m.command)
    return out


def test_ctrl_c_forca_land(tmp_path):
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        f.ctrl_c()
        f.wait_pilot(lambda p: p.mode_number == LAND, 15, "LAND")
        state = f.finish()
        assert state["phase"] == "abortado" and state["reason"] == "Ctrl+C"
        f.wait_on_ground()
        assert MSG_LAND_SENT in f.messages() and MSG_LAND_OK in f.messages()


def test_ctrl_c_repetido_sem_confirmacao_nao_encerra(tmp_path):
    with Flight(tmp_path, proxy=True) as f:
        f.start()
        f.wait_airborne()
        f.proxy.swallow = asks_land           # o pedido de LAND nunca chega
        for _ in range(3):
            f.ctrl_c()
            time.sleep(2.0)
        time.sleep(6.0)
        assert f.process.poll() is None, "a missao nao pode fechar sem LAND confirmado"
        assert f.state()["phase"] == "aguardando_land" and f.pilot.mode_number == GUIDED
        assert "reenviando" in f.messages()
        f.proxy.swallow = None                # o enlace volta
        f.wait_pilot(lambda p: p.mode_number == LAND, 20, "LAND")
        assert f.finish()["phase"] == "abortado"


def test_comando_rejeitado_ack_negativo(tmp_path):
    with Flight(tmp_path, proxy=True) as f:
        f.proxy.reject = lambda m: (m.get_type() == "COMMAND_LONG"
                                    and m.command == mav.MAV_CMD_NAV_TAKEOFF)
        f.start(HOVER)
        f.wait(lambda: f.state().get("final"), 90, "fim")
        assert "decolar: recusado" in f.state()["reason"] + f.messages()
        f.wait_on_ground()
        assert f.finish()["phase"] in ("abortado", "falhou", "desarme_inesperado")


@pytest.mark.parametrize("mode", [LOITER, LAND])
def test_piloto_muda_de_modo(tmp_path, mode):
    body = "drone.decolar(altura_m=4)\nwhile True:\n    drone.mover(frente_m=6)\n    " \
           "drone.mover(frente_m=-6)"
    with Flight(tmp_path, proxy=True) as f:
        f.start(body)
        f.wait_airborne()
        f.wait_block("mover")
        mark = len(f.proxy.seen)
        f.pilot.set_mode(mode)
        f.wait_phase("piloto_assumiu", 15)
        f.finish(20)
        after = mode_requests_after(f.proxy, mark)
        # no maximo um alvo ja em transito; nenhum comando de modo ou de armar
        assert all(a == "SET_POSITION_TARGET_GLOBAL_INT" for a in after) and len(after) <= 1, after
        time.sleep(3)
        assert f.pilot.mode_number == mode, "o VillaNav nao pode mudar o modo do piloto"


def test_desarme_inesperado_nao_rearma(tmp_path):
    with Flight(tmp_path, proxy=True) as f:
        f.start()
        f.wait_airborne()
        mark = len(f.proxy.seen)
        # SOMENTE SIMULACAO: o 'piloto' corta os motores no ar
        f.pilot.command(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 0, 21196)
        f.wait_phase("desarme_inesperado", 15)
        f.finish(20)
        assert mode_requests_after(f.proxy, mark) == []
        assert not f.pilot.armed


def test_gps_degradado(tmp_path):
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        f.pilot.set_param("SIM_GPS1_ENABLE", 0)
        # quem agir primeiro: a vigilancia do VillaNav ou o failsafe de EKF do ArduPilot
        f.wait(lambda: "vigilancia (gps)" in f.messages()
               or f.state().get("phase") == "piloto_assumiu", 45, "reacao ao GPS")
        f.wait_pilot(lambda p: p.mode_number == LAND, 20, "LAND")
        print("quem agiu:", "VillaNav" if "vigilancia (gps)" in f.messages() else "ArduPilot")


def test_bateria_baixa(tmp_path):
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        f.pilot.set_param("SIM_BATT_VOLTAGE", 10.2)
        f.wait(lambda: "vigilancia (bateria)" in f.messages(), 45, "vigilancia de bateria")
        f.wait_pilot(lambda p: p.mode_number in (LAND, RTL), 20, "LAND")


def test_geofence_de_software(tmp_path):
    with Flight(tmp_path) as f:
        f.start(dist=10)
        f.wait_airborne()
        # a estacao de solo manda o drone para longe sem trocar de modo
        lat = int((-22.0 + 30 / 111320.0) * 1e7)
        with f.pilot.lock:
            f.pilot.conn.mav.set_position_target_global_int_send(
                0, 1, 1, 6, 0b0000110111111000, lat, int(-47.9 * 1e7), 4,
                0, 0, 0, 0, 0, 0, 0, 0)
        f.wait(lambda: "vigilancia (geofence)" in f.messages(), 45, "geofence")
        f.wait_pilot(lambda p: p.mode_number == LAND, 20, "LAND")
        assert f.finish()["phase"] == "abortado"


@pytest.mark.parametrize("fault", ["parada", "enlace"])
def test_telemetria_parada_e_enlace_perdido(tmp_path, fault):
    with Flight(tmp_path, proxy=True) as f:
        f.start()
        f.wait_airborne()
        f.proxy.drop_down = True
        f.proxy.drop_up = fault == "enlace"
        f.wait(lambda: "vigilancia (telemetria)" in f.messages(), 30, "telemetria")
        time.sleep(8)
        assert f.process.poll() is None and f.state()["phase"] == "aguardando_land"
        f.proxy.drop_down = f.proxy.drop_up = False
        f.wait_pilot(lambda p: p.mode_number == LAND, 30, "LAND")
        assert f.finish()["phase"] in ("abortado", "piloto_assumiu")


@pytest.mark.parametrize("body", [
    "drone.decolar(altura_m=4)\nwhile True:\n    pass",
    "drone.decolar(altura_m=4)\nimport time\ntime.sleep(1000)",
])
def test_rotina_travada_respeita_duracao(tmp_path, body):
    with Flight(tmp_path) as f:
        f.start(body, duration=15)
        f.wait(lambda: "vigilancia (duracao)" in f.messages(), 90, "duracao maxima")
        f.wait_pilot(lambda p: p.mode_number == LAND, 15, "LAND")
        assert f.finish()["phase"] == "abortado"


def test_bloco_que_trava(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "trava.py").write_text(
        "import time\nfrom villanav.blocks.base import Block, register\n\n"
        "@register\nclass Trava(Block):\n    name = 'trava'\n    timeout_s = 5.0\n\n"
        "    def run(self, params, ctx):\n        time.sleep(1000)\n")
    with Flight(tmp_path) as f:
        f.start("drone.decolar(altura_m=4)\ndrone.trava()", plugins=str(plugins))
        f.wait(lambda: "passou do tempo limite" in f.messages(), 90, "tempo do bloco")
        f.wait_pilot(lambda p: p.mode_number == LAND, 15, "LAND")
        assert f.finish()["phase"] == "abortado"


@pytest.mark.parametrize("action,mode", [("rtl", RTL), ("pairar", GUIDED)])
def test_erro_na_rotina_segue_em_falha(tmp_path, action, mode):
    body = "drone.decolar(altura_m=4)\ndrone.mover(frente_m=100)"   # fora do limite
    with Flight(tmp_path, proxy=True) as f:
        f.start(body, em_falha=action)
        f.wait_phase("rtl_confirmado" if action == "rtl" else "pairando", 90)
        assert "acima" in f.messages() or "limite" in f.messages()
        time.sleep(1)
        assert f.pilot.mode_number == mode
        assert not any(m.get_type() == "SET_POSITION_TARGET_GLOBAL_INT" for m in f.proxy.seen)
        f.ctrl_c()                                      # Ctrl+C sempre forca LAND
        f.wait_pilot(lambda p: p.mode_number == LAND, 15, "LAND")
        assert f.finish()["phase"] == "abortado"


def follow(f):
    lines = []
    monitor = Monitor(f.run_dir, f.process, out=lines.append)
    return monitor, lines


def test_processo_morto_gera_alerta(tmp_path):
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        monitor, lines = follow(f)
        threading.Timer(3.0, f.process.kill).start()
        assert monitor.follow() == 3                  # RF29
        assert any(ALERT in line for line in lines), lines


def test_processo_travado_gera_alerta(tmp_path):
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        monitor, lines = follow(f)
        threading.Timer(2.0, f.process.send_signal, [signal.SIGSTOP]).start()
        threading.Timer(10.0, f.process.send_signal, [signal.SIGCONT]).start()
        threading.Timer(14.0, f.ctrl_c).start()
        assert monitor.follow() == 1
        assert any(ALERT in line for line in lines), lines


def test_terminal_fechado_missao_continua(tmp_path):
    """Camada 3 pendente: a queda do terminal (SIGHUP) nao para nem derruba a missao."""
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        f.process.send_signal(signal.SIGHUP)
        time.sleep(4)
        assert f.process.poll() is None and f.pilot.mode_number == GUIDED
        f.ctrl_c()
        assert f.finish()["phase"] == "abortado"


@pytest.mark.parametrize("voltage,expected", [(12.6, "avanco"), (11.6, "so giro")])
def test_cada_ramo_da_condicao(tmp_path, voltage, expected):
    body = open("rotinas/condicao.py").read().split("def executar(drone):")[1]
    body = "\n".join(line[4:] for line in body.strip("\n").splitlines())
    with Flight(tmp_path, params={"SIM_BATT_VOLTAGE": voltage}) as f:
        f.start("TENSAO_MINIMA_V = 11.8\n" + body, em_falha="rtl")
        f.wait(lambda: f.state().get("final"), 150, "fim")
        assert f.finish()["phase"] == "concluido", f.messages()
        assert expected in f.messages()


def test_confirmacao_expirada_nao_arma(tmp_path):
    with Flight(tmp_path) as f:
        f.start(confirmed_at=time.time() - 120)
        assert f.finish(60)["phase"] == "bloqueado"
        assert "expirada" in f.state()["reason"] and not f.pilot.armed


def test_confirmacao_expira_antes_de_armar(tmp_path):
    with Flight(tmp_path) as f:
        f.start("drone.esperar(segundos=75)\ndrone.decolar(altura_m=4)")
        assert f.finish(150)["phase"] == "falhou"
        assert "expirada" in f.state()["reason"] and not f.pilot.armed


def test_rotina_fora_dos_limites_do_perfil(tmp_path):
    with Flight(tmp_path) as f:
        f.start(alt=40)
        assert f.finish(60)["phase"] == "bloqueado" and not f.pilot.armed


SABOTAGE_WATCH = """
from villanav.safety.watch import Watch

def broken(self, vehicle, em_falha):
    if (vehicle.telemetry().alt_rel or 0) > 3:
        raise TypeError("defeito injetado na vigilancia")

Watch.check = broken
"""

SABOTAGE_RUN = """
import threading, time
from villanav.core.executor import Executor

def broken(self):
    thread = threading.Thread(target=self._routine_thread, daemon=True)
    thread.start()
    while (self.adapter.telemetry().alt_rel or 0) < 3:
        time.sleep(0.2)
    raise RuntimeError("defeito injetado no executor")

Executor.run = broken
"""


def sabotage(tmp_path, code):
    folder = tmp_path / "sabotagem"
    folder.mkdir()
    (folder / "defeito.py").write_text(code)
    return str(folder)


def test_defeito_interno_manda_land(tmp_path):
    with Flight(tmp_path) as f:
        f.start(plugins=sabotage(tmp_path, SABOTAGE_WATCH))
        f.wait_pilot(lambda p: p.mode_number == LAND, 90, "LAND")
        assert f.finish()["phase"] == "abortado"
        assert "erro interno" in f.messages()


def test_executor_que_quebra_no_ar_gera_alerta(tmp_path):
    with Flight(tmp_path) as f:
        f.start(plugins=sabotage(tmp_path, SABOTAGE_RUN))
        monitor, lines = follow(f)
        assert monitor.follow() == 3, lines
        assert any(ALERT in line for line in lines), lines
        assert f.state()["phase"] == "falhou" and f.pilot.armed


def test_conexao_fechada_em_voo_reconecta_e_pousa(tmp_path):
    with Flight(tmp_path, proxy=True) as f:
        f.start()
        f.wait_airborne()
        f.proxy.kick()
        time.sleep(4)
        assert f.process.poll() is None
        f.ctrl_c()
        f.wait_pilot(lambda p: p.mode_number == LAND, 30, "LAND")
        assert f.finish()["phase"] == "abortado"
        assert os.path.getsize(os.path.join(f.run_dir, "mission.log")) < 20000


def test_acompanhar_reconecta_e_ctrl_c_pousa(tmp_path):
    """RF19: outro terminal (sem ser o que iniciou) mostra o estado e manda LAND."""
    with Flight(tmp_path) as f:
        f.start()
        f.wait_airborne()
        lines, seen = [], []

        def interrupt_twice():
            os.kill(os.getpid(), signal.SIGINT)
            end = time.monotonic() + 20
            while f.state().get("phase") != "land_confirmado" and time.monotonic() < end:
                time.sleep(0.1)
            seen.append(f.state().get("phase"))
            time.sleep(0.5)
            os.kill(os.getpid(), signal.SIGINT)

        threading.Timer(4.0, interrupt_twice).start()
        code = Monitor(f.run_dir, out=lines.append).follow()
        assert code == 1 and seen == ["land_confirmado"], (code, seen, lines)
        assert any("[executando]" in line for line in lines), lines
        assert any("acompanhamento encerrado" in line for line in lines), lines
        f.wait_pilot(lambda p: p.mode_number == LAND, 15, "LAND")
        assert f.finish()["phase"] == "abortado"
