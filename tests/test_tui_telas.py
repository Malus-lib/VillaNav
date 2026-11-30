# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""As telas como objetos: teclas entram, texto sai (sem Textual, sem voo, nada e conectado)."""

import json
import os
import shutil
import time

import pytest

from villanav.core import launch, session
from villanav.safety.preflight import Report
from villanav.tui import abertura, auxiliar, projeto, vistas


class App:
    def __init__(self, root):
        self.root = str(root)
        self.stack = []
        self.exit = None
        self.flown = None

    view = property(lambda self: self.stack[-1])

    def go(self, view):
        self.stack.append(view)

    def replace(self, view):
        self.stack[-1] = view

    def back(self):
        if len(self.stack) > 1:
            self.stack.pop().close()

    def quit(self, code=0, message=None):
        self.exit = code

    def bell(self):
        pass

    def fly(self, monitor):
        self.flown = monitor

    def press(self, *keys):
        for key in keys:
            self.view.key(key)

    def text(self, width=80, height=24):
        self.view.tick()
        text = self.view.render(width, height)
        lines = text.split("\n")
        assert len(lines) == height and all(len(line) == width for line in lines), \
            [line for line in lines if len(line) != width]
        assert text.isascii()
        return text


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(vistas, "ARM_DELAY_S", 0.0)


@pytest.fixture
def project(tmp_path, monkeypatch):
    for folder in ("rotinas", "profiles", "plugins"):
        (tmp_path / folder).mkdir()
    shutil.copy("rotinas/quadrado.py", tmp_path / "rotinas")
    shutil.copy("rotinas/condicao.py", tmp_path / "rotinas")
    shutil.copy("profiles/vehicles/sitl_quad.yaml", tmp_path / "profiles")
    shutil.copy("plugins/exemplos/panorama.py", tmp_path / "plugins")
    monkeypatch.setenv("VILLANAV_RUNS", str(tmp_path / "runs"))
    app = App(tmp_path)
    app.stack.append(vistas.Home(app))
    return app


def choose(app):
    app.press("enter", "down", "down", "enter")          # condicao.py e o perfil


def test_inicio_setas_atravessam_rotinas_e_perfis_e_a_escolha_fica(project):
    app = project
    text = app.text()
    for piece in ("condicao.py", "quadrado.py", "sitl_quad.yaml", "panorama.py",
                  "(rotina?)  +  (perfil?)", "Projeto: ", "PLUGINS CARREGADOS",
                  "ULTIMAS EXECUCOES", "[P] preparar o voo", "[Q] Sair"):
        assert piece in text, piece
    app.press("p")
    assert "Escolha uma rotina e um perfil" in app.text() and len(app.stack) == 1
    choose(app)
    assert "condicao.py  +  sitl_quad.yaml" in app.text()
    again = vistas.Home(app)                              # a escolha e lembrada
    assert [os.path.basename(p) for p in again.selected()] == ["condicao.py", "sitl_quad.yaml"]
    app.press("q")
    assert app.exit == 0


def report_items(extra_veiculo=False, failure=False):
    report = Report()
    report.add("Veiculo", "autopiloto", True, "ArduPilot multirrotor")
    if extra_veiculo:
        report.add("Veiculo", "checagens de armamento", False, "DESATIVADAS", warn_only=True)
    report.add("GPS", "satelites", not failure, "3" if failure else "10", ">= 8")
    report.add("Bateria", "tensao total", True, "12.4 V")
    for name in ("bateria baixa", "radio", "GCS", "geofence ligada", "teto", "raio"):
        report.add("Failsafes", name, True, "ok")
    report.add("Radio", "LAND acessivel", True, "chave de modos")
    for name in ("altura", "distancia", "velocidade", "duracao", "em caso de falha"):
        report.add("Rotina", name, True, "x")
    report.add("Capacidades", "disco livre", True, "28 GB")
    return [i.as_dict() for i in report.items]


class FakeJob:
    result = {}

    def __init__(self, args, module="villanav.cli", cwd=None):
        self.output = None

    def poll(self):
        self.output = auxiliar.MARK + json.dumps(FakeJob.result)
        return True

    def kill(self):
        pass


def prepare(app, monkeypatch, read_at=None, **kwargs):
    from villanav.core.routine import file_digest

    choose(app)
    routine, profile = app.view.selected()
    FakeJob.result = {
        "items": report_items(**kwargs), "refused": None,
        "read_at": time.monotonic() if read_at is None else read_at,
        "profile_digest": file_digest(profile),
        "routine": {"path": routine, "digest": file_digest(routine), "nome": "condicao"}}
    monkeypatch.setattr(vistas, "Job", FakeJob)
    started = []
    monkeypatch.setattr(launch, "start",
                        lambda *a, **k: started.append((a, k)) or "monitor")
    app.press("p")
    return started


def mark_all(app):
    for _ in range(4):
        app.press("s", "down")
    app.press("s")


def test_s_repetido_nao_passa_do_item_aberto(project, monkeypatch):
    app = project
    prepare(app, monkeypatch)
    app.text()
    for _ in range(9):                                    # tecla presa ou acumulada no SSH
        app.press("s")
        assert app.view.checklist.marked <= {"GPS"} and "> [" in app.text()
        assert app.view.checklist.cursor == 0
    app.press("c")
    assert isinstance(app.view, vistas.Prepare)


def test_checklist_so_arma_com_tudo_marcado_conferido_e_v(project, monkeypatch):
    app = project
    started = prepare(app, monkeypatch)
    text = app.text()
    assert "CHECKLIST PRE VOO" in text and "JA CONFERIDO PELO VILLANAV" in text
    assert "Faltam 5 itens" in text
    app.press("enter", "v", "c", "enter")                 # nada disso confirma
    assert isinstance(app.view, vistas.Prepare) and not app.view.checklist.marked
    for opened in ("GPS", "Bateria", "Failsafes", "Radio"):
        assert f"> [ ] {opened}" in app.text()
        app.press("s")
        assert f"> [x] {opened}" in app.text()           # fica no item marcado
        app.press("down")
    app.press("c")
    assert isinstance(app.view, vistas.Prepare)           # falta um
    assert "> [ ] Rotina" in app.text()
    app.press("s")
    assert "CHECKLIST COMPLETO" in app.text()
    app.press("enter", "v")
    assert isinstance(app.view, vistas.Prepare) and started == []
    app.press("c")
    assert isinstance(app.view, vistas.Confirm) and "vai ARMAR e VOAR" in app.text()
    app.press("v")
    assert app.flown == "monitor" and len(started) == 1


def test_desmarcar_desfaz_e_outra_tecla_cancela(project, monkeypatch):
    app = project
    started = prepare(app, monkeypatch)
    app.text()
    mark_all(app)
    app.press("s")                                        # de novo: desmarca o ultimo
    assert "Faltam 1 itens" in app.text()
    app.press("s", "c")
    for key in ("enter", "s", "escape", "y"):
        app.press(key)
        assert isinstance(app.view, vistas.Prepare) and started == []
        app.press("c")
    assert isinstance(app.view, vistas.Confirm)


def test_o_item_aberto_aparece_inteiro_antes_de_poder_marcar(project, monkeypatch):
    app = project
    prepare(app, monkeypatch)
    app.text()
    app.press("down", "down")                             # Failsafes, o maior
    text = app.text()
    assert all(name in text for name in ("bateria baixa", "geofence ligada", "teto", "raio"))


def test_checagens_desligadas_viram_um_item_a_mais(project, monkeypatch):
    app = project
    prepare(app, monkeypatch, extra_veiculo=True)
    text = app.text()
    assert "> [ ] Veiculo      AVISO" in text and "DESATIVADAS" in text
    assert "Faltam 6 itens" in text


def test_falha_bloqueia_e_vencido_nao_confirma(project, monkeypatch):
    app = project
    started = prepare(app, monkeypatch, failure=True)
    assert "O VOO ESTA BLOQUEADO" in app.text() and "satelites: 3" in app.text()
    app.press("s", "c", "v")
    assert not app.view.checklist.marked and started == []
    app.press("escape")
    prepare(app, monkeypatch, read_at=time.monotonic() - 61)
    assert "venceram" in app.text()
    app.press("s", "c")
    assert isinstance(app.view, vistas.Prepare) and started == []


def test_arquivo_mudado_depois_da_leitura_nao_arma(project, monkeypatch):
    app = project
    started = prepare(app, monkeypatch)
    app.text()
    mark_all(app)
    app.press("c")
    with open(app.stack[-2].profile_path, "a") as fh:
        fh.write("\n# mudou\n")
    app.press("v")
    assert started == [] and "mudaram depois da leitura" in app.text()


def test_teclas_antes_do_painel_nao_contam(project, monkeypatch):
    app = project
    monkeypatch.setattr(vistas, "ARM_DELAY_S", 30.0)
    prepare(app, monkeypatch)
    app.text()
    app.press("s", "s")
    assert not app.view.checklist.marked


def wait_job(app, seconds=60):
    end = time.monotonic() + seconds
    def busy():
        return app.view.job is not None or getattr(app.view, "blocks_job", None) is not None

    while busy() and time.monotonic() < end:
        app.view.tick()
        time.sleep(0.1)
    assert not busy()


def test_treino_pede_as_helices_e_roda_o_simular_de_verdade(project):
    app = project
    choose(app)
    app.press("t")
    assert "RETIRE AS HELICES" in app.text()
    app.press("enter", "t", "s")
    assert isinstance(app.view, vistas.PropGate)
    app.press("h")
    assert isinstance(app.view, vistas.Training) and "(*) nao acha o alvo" in app.text()
    app.press("s")
    wait_job(app)
    first = "\n".join(app.view.lines)
    assert "armar" in first and "LAND" in first, first
    text = app.text()
    assert "BLOCOS CARREGADOS" in text and "panorama" in text    # o plugin do projeto
    assert text.index("armar") < text.index("COM O DRONE")
    app.press("a")
    assert "(*) acha o alvo" in app.text()
    app.press("escape")
    assert isinstance(app.view, vistas.Home)


def test_mapeamento_so_confere(project, monkeypatch):
    app = project
    choose(app)
    app.press("m")
    wait_job(app)
    text = app.text()
    assert "PRONTO PARA MAPEAR?" in text and "nao tem 'camera.fonte'" in text
    assert "Iniciar" not in text and "Parar" not in text
    app.press("v")
    assert "COMO INSTALAR" in app.text() and "sudo systemctl enable" in app.text()


def test_historico_e_eventos(project):
    app = project
    run = session.new_run_dir("quadrado")
    session.write_json(os.path.join(run, "state.json"), {"phase": "concluido", "final": True})
    with open(os.path.join(run, "events.jsonl"), "w") as fh:
        fh.write(json.dumps({"t": 100.0, "kind": "event", "message": "missao iniciada"}) + "\n")
        fh.write(json.dumps({"t": 172.0, "kind": "event", "message": "rotina concluida"}) + "\n")
    app.press("h")
    text = app.text()
    assert "quadrado" in text and "concluido" in text and "01:12" in text
    app.press("enter")
    assert "rotina concluida" in app.text()
    app.press("escape", "escape")
    assert isinstance(app.view, vistas.Home)
    assert projeto.runs()[0].phase == "concluido"


def test_bench_nao_roda_sozinho(project):
    app = project
    app.press("b")
    assert "Aperte M para medir" in app.text() and app.view.job is None


PLUGIN = """
from dataclasses import dataclass

from villanav.blocks.base import Block, register


@dataclass
class Params:
    pass


@register
class Aviso(Block):
    name = "{name}"
    Params = Params

    def run(self, p, ctx):
        ctx.log.event("{message}")
"""


def test_plugin_alterado_e_recarregado_sem_reabrir(project):
    app = project
    plugin = os.path.join(app.root, "plugins", "meu.py")
    with open(os.path.join(app.root, "rotinas", "usa.py"), "w") as fh:
        with open("rotinas/condicao.py") as base:
            fh.write(base.read().split("def executar")[0].replace('"condicao"', '"usa"')
                     + "def executar(drone):\n    drone.decolar(altura_m=3)\n"
                       "    drone.meu_bloco()\n    drone.pousar()\n")
    with open(plugin, "w") as fh:
        fh.write(PLUGIN.format(name="meu_bloco", message="versao um"))
    app.view.refresh()
    app.press("down", "down", "enter", "down", "enter")      # usa.py e o perfil
    assert [os.path.basename(p) for p in app.view.selected()] == ["usa.py", "sitl_quad.yaml"]
    app.press("t", "h", "s")
    wait_job(app)
    assert "versao um" in "\n".join(app.view.lines)
    with open(plugin, "w") as fh:
        fh.write(PLUGIN.format(name="meu_bloco", message="versao dois")
                 + PLUGIN.format(name="outro_bloco", message="x").replace("class Aviso",
                                                                          "class Outro"))
    app.press("s")
    wait_job(app)
    assert "versao dois" in "\n".join(app.view.lines)
    assert "outro_bloco" in app.text()


def test_plugin_com_erro_aparece_no_treino(project):
    app = project
    choose(app)
    with open(os.path.join(app.root, "plugins", "quebrado.py"), "w") as fh:
        fh.write("isto nao e python(\n")
    app.press("t", "h")
    wait_job(app)
    text = app.text()
    assert "nao foi possivel listar" in text and "quebrado" in text


def test_ao_perder_ssh_aparece_na_preparacao(project, monkeypatch):
    app = project
    prepare(app, monkeypatch)
    app.text()
    app.view.result["routine"]["ao_perder_ssh"] = "pousar"
    app.press("down", "down")                               # o maior grupo aberto
    text = app.text()
    assert "ainda NAO tem efeito" in text and "geofence ligada" in text and "raio" in text


def test_bench_so_grava_com_g(project, monkeypatch):
    class Bench(FakeJob):
        def __init__(self, args, module="villanav.cli", cwd=None):
            self.out = args[args.index("--saida") + 1]
            self.code = 0

        def poll(self):
            with open(os.path.join(self.out, "placa.json"), "w") as fh:
                fh.write("{}")
            self.output = f"Classe C\nrelatorio gravado em {self.out}/placa.json"
            return True

    app = project
    monkeypatch.setattr(vistas, "Job", Bench)
    saved = os.path.join(app.root, "profiles", "boards", "placa.json")
    app.press("b", "g", "m")
    text = app.text()
    assert "Classe C" in text and "AINDA NAO gravado" in text and "villanav-bench-" not in text
    assert not os.path.exists(saved)
    app.press("g")
    assert os.path.exists(saved) and "Gravado em profiles/boards/placa.json" in app.text()


def test_mapeamento_mostra_a_captura_que_esta_rodando(project, monkeypatch):
    app = project
    path = os.path.join(session.runs_root(), "capture.json")
    os.makedirs(session.runs_root(), exist_ok=True)
    state = {"updated": time.time(), "pid": os.getpid(), "status": "pronta", "cam1_type": 0,
             "directory": "/x/20260101-000000_captura", "requested": 12, "saved": 11,
             "errors": 1, "messages": ["15:03:35 VN fotos pedidas 12 salvas 11"]}
    session.write_json(path, state)
    choose(app)
    app.press("m")
    wait_job(app)
    text = app.text()
    for piece in ("captura rodando: pronta", "CAM1_TYPE na Pixhawk: 0; precisa ser 5",
                  "Pedidas 12  Salvas 11  Erros 1", "20260101-000000_captura", "COMO VOAR"):
        assert piece in text, piece
    session.write_json(path, dict(state, updated=time.time() - 120))    # parou de gravar
    assert "Captura: parada" in app.text()


def test_vencido_depois_de_conferido_nao_volta_a_pergunta(project, monkeypatch):
    app = project
    started = prepare(app, monkeypatch)
    app.text()
    mark_all(app)
    app.press("c")
    assert isinstance(app.view, vistas.Confirm)
    app.press("escape")
    app.view.checklist.read_at -= 61
    app.press("c")
    assert isinstance(app.view, vistas.Prepare) and "venceram" in app.text()
    app.press("c", "v")
    assert isinstance(app.view, vistas.Prepare) and started == []


def test_item_que_nao_cabe_nao_se_marca(project, monkeypatch):
    app = project
    prepare(app, monkeypatch, extra_veiculo=True)
    report = app.view
    report.tick()
    for number in range(14):                    # um grupo maior que a tela
        report.checklist.report.add("Veiculo", f"item {number}", True, "ok")
    assert "Aumente o terminal" in app.text()
    app.press("s", "c")
    assert not report.checklist.marked and app.view is report
    assert "item 13" in app.text(80, 40)        # num terminal mais alto, cabe e pode marcar
    app.press("s")
    assert report.checklist.marked == {"Veiculo"}


def test_texto_longo_do_item_nao_e_cortado(project, monkeypatch):
    app = project
    prepare(app, monkeypatch)
    app.text()
    long = "palavra " * 20 + "FIM-DO-VALOR"
    app.view.checklist.report.add("GPS", "detalhe", True, long, "limite-visivel")
    text = app.text()
    assert "FIM-DO-VALOR" in text and "(limite-visivel)" in text


def test_com_missao_em_andamento_nada_abre_a_porta(project, monkeypatch):
    app = project
    choose(app)
    lock = session.Lock(os.path.join(session.runs_root(), "mission.lock"), "missao")
    assert lock.acquire()
    try:
        app.press("t", "h")
        wait_job(app)
        app.press("k")
        assert app.view.job is None and "Ja ha uma missao" in app.text()
        app.press("escape", "m")
        wait_job(app)
        text = app.text()
        assert "Ja ha uma missao" in text and "camera" not in "".join(app.view.lines)
        app.press("escape", "b", "m")
        assert app.view.job is None and "Ja ha uma missao" in app.text()
    finally:
        lock.release()


def test_com_a_captura_rodando_o_teste_do_drone_nao_abre_a_porta(project):
    app = project
    os.makedirs(session.runs_root(), exist_ok=True)
    session.write_json(os.path.join(session.runs_root(), "capture.json"),
                       {"updated": time.time(), "pid": os.getpid(), "status": "pronta"})
    choose(app)
    app.press("t", "h", "k")
    assert app.view.job is None or app.view.running == ""
    assert "captura esta rodando" in app.text()


def test_abertura_desenho_e_teclas(project):
    app = project
    app.go(abertura.Splash(app))
    text = app.text()
    for piece in ("Y888P", "Aperte uma tecla para continuar", "Malus-lib", "[Q] Sair"):
        assert piece in text, piece
    pytest.importorskip("rich")
    assert app.view.colored(text, 80).plain == text      # as cores nao mudam o texto
    app.press("p")
    assert isinstance(app.view, vistas.Home)
    app.go(abertura.Splash(app))
    app.press("q")
    assert app.exit == 0
