# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""As telas, como objetos Python comuns: teclas entram, texto sai. Sem Textual.

Cada tela: key(tecla), tick() e render(largura, altura). 'app' oferece: go(tela), back(),
quit(codigo), bell(), root (pasta do projeto) e fly(monitor).
"""

import glob
import os
import shutil
import tempfile
import time

from villanav.core import launch, session
from villanav.core.port import capture_holds_port
from villanav.core.routine import file_digest
from villanav.safety.confirm import VALID_S, required_groups
from villanav.safety.preflight import OK, Report
from villanav.safety.profile import load_profile
from villanav.tui import auxiliar, dados, desenho, projeto
from villanav.tui.tarefa import Job

ARM_DELAY_S = 0.4       # teclas batidas antes de o painel aparecer nao contam


def _window(lines, cursor, room):
    """Janela de 'room' linhas que mantem a linha do cursor visivel."""
    if len(lines) <= room:
        return lines
    start = max(0, min(cursor - room // 2, len(lines) - room))
    return lines[start:start + room]


def _occupied(port=True):
    """Motivo para nao mexer agora, ou None. port: a acao abre a porta da Pixhawk."""
    try:
        launch.ensure_no_mission()
    except launch.Refused as refused:
        return str(refused)
    if port:
        return capture_holds_port()
    return None


def _short(path, size=60):
    """Caminho para a tela: '~' no lugar da pasta do usuario; o fim e o que importa."""
    path = os.path.abspath(path)
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        path = "~" + path[len(home):]
    if len(path) > size:
        path = "..." + path[-(size - 3):]
    return path.encode("ascii", "replace").decode()


class View:
    app = None

    def key(self, key):
        if key == "escape":
            self.app.back()

    def tick(self):
        pass

    def close(self):
        """Chamada ao sair da tela: derruba o que ela deixou rodando."""

    def render(self, width, height):
        raise NotImplementedError


# -- inicio ----------------------------------------------------------------------

class Home(View):
    def __init__(self, app):
        self.app = app
        self.cursor = 0
        self.message = ""
        self.refresh()
        saved = session.read_json(self._memory()) or {}
        self.routine = self._match(self.routines, saved.get("routine"))
        self.profile = self._match(self.profiles, saved.get("profile"))

    def _memory(self):
        return os.path.join(session.runs_root(), "tui.json")

    @staticmethod
    def _match(items, path):
        return next((i.path for i in items if i.path == path), None)

    def refresh(self):
        self.routines = projeto.routines(self.app.root)
        self.profiles = projeto.profiles(self.app.root)
        self.plugins = projeto.plugins(self.app.root)
        self.recent = projeto.runs(3)

    def _items(self):
        return [("routine", i) for i in self.routines] + [("profile", i) for i in self.profiles]

    def _remember(self):
        os.makedirs(session.runs_root(), exist_ok=True)
        session.write_json(self._memory(), {"routine": self.routine, "profile": self.profile})

    def selected(self):
        return (self._match(self.routines, self.routine),
                self._match(self.profiles, self.profile))

    def key(self, key):
        items = self._items()
        self.message = ""
        if key == "up":
            self.cursor = max(0, self.cursor - 1)
        elif key == "down":
            self.cursor = min(max(0, len(items) - 1), self.cursor + 1)
        elif key == "enter" and items:
            kind, item = items[self.cursor]
            setattr(self, kind, item.path)
            self._remember()
        elif key == "p":
            self.refresh()
            routine, profile = self.selected()
            if not routine or not profile:
                self.message = "Escolha uma rotina e um perfil (ENTER em cada um)."
                return
            self.app.go(Prepare(self.app, routine, profile))
        elif key == "t":
            routine, profile = self.selected()
            if not routine or not profile:
                self.message = "Escolha uma rotina e um perfil antes do treino."
                return
            self.app.go(PropGate(self.app, routine, profile))
        elif key == "m":
            profile = self.selected()[1]
            if not profile:
                self.message = "Escolha um perfil antes do mapeamento."
                return
            self.app.go(Mapping(self.app, profile))
        elif key == "b":
            self.app.go(Bench(self.app))
        elif key == "h":
            self.app.go(History(self.app))
        elif key == "q":
            self.app.quit(0)

    def render(self, width, height):
        rows, position, index = [], 0, 0
        for label, items, chosen in (("ESCOLHA A ROTINA", self.routines, self.routine),
                                     ("ESCOLHA O PERFIL DO DRONE", self.profiles,
                                      self.profile)):
            rows.append("~" + label)
            if not items:
                rows.append("  (nenhum arquivo na pasta do projeto)")
            for item in items:
                if index == self.cursor:
                    position = len(rows)
                rows.append(f"{'>' if index == self.cursor else ' '} "
                            f"({'*' if item.path == chosen else ' '}) {item.name:<28}"
                            f"{item.when}   {item.code}")
                index += 1
        routine, profile = self.selected()
        pair = (f"{os.path.basename(routine) if routine else '(rotina?)'}  +  "
                f"{os.path.basename(profile) if profile else '(perfil?)'}")
        tail = ["~ESCOLHIDOS", f"  {pair[:48]:<50}[P] preparar o voo", "~PLUGINS CARREGADOS"]
        shown = self.plugins if len(self.plugins) <= 3 else self.plugins[:2]
        tail += [f"      {p.name[:28]:<28}{p.when}   {p.code}" for p in shown] or ["  nenhum"]
        if len(self.plugins) > len(shown):
            tail.append(f"      ... e mais {len(self.plugins) - len(shown)} em plugins/")
        tail.append("~ULTIMAS EXECUCOES")
        tail += [f"  {r.when}  {r.name[:20]:<22}{r.phase[:30]}" for r in self.recent[:2]] \
            or ["  nenhuma"]
        tail += [self.message or "~",
                 "[T] Treino sem voo  [M] Mapeamento  [B] Bench  [H] Historico  [Q] Sair"]
        head = [f"Projeto: {_short(self.app.root)}"]
        listing = _window(rows, position, height - 2 - len(head) - len(tail))
        return desenho.frame("VILLANAV", "INICIO", head + listing + tail,
                             "[CIMA/BAIXO] Mover  [ENTER] Escolher  [P] Preparar voo",
                             width, height)


# -- preparar e confirmar ----------------------------------------------------------

class Checklist:
    """A regra da confirmacao, sem desenho: marcar cada grupo, conferir tudo, armar."""

    def __init__(self, report, read_at):
        self.report = report
        self.read_at = read_at
        self.groups = list(required_groups(report))
        self.marked = set()
        self.cursor = 0
        self.checked_all = False

    def age(self, now=None):
        return (now or time.monotonic()) - self.read_at

    def expired(self):
        return self.age() > VALID_S

    def items(self, group):
        return [i for i in self.report.items if i.group == group]

    def move(self, step):
        self.cursor = max(0, min(len(self.groups) - 1, self.cursor + step))

    def toggle(self):
        """Marca ou desmarca o grupo ABERTO (o unico que o operador esta vendo).

        A selecao nao avanca sozinha. Assim, uma tecla repetida (presa, ou por
        atraso do SSH) nao marca itens que o operador nao leu."""
        if not self.report.ok or self.expired():
            return
        group = self.groups[self.cursor]
        if group in self.marked:
            self.marked.remove(group)
            self.checked_all = False
        else:
            self.marked.add(group)

    def complete(self):
        return bool(self.groups) and len(self.marked) == len(self.groups)

    def confirm_all(self):
        """True so se pode ir para a pergunta final AGORA (vencido nao vale, mesmo ja conferido)."""
        self.checked_all = self.complete() and self.report.ok and not self.expired()
        return self.checked_all


class Prepare(View):
    def __init__(self, app, routine_path, profile_path):
        self.app = app
        self.routine_path, self.profile_path = routine_path, profile_path
        self.job = None
        self.checklist = None
        self.result = None
        self.fits = False                 # o ultimo desenho mostrou o item aberto inteiro?
        self.reload()

    def reload(self):
        self.close()
        self.checklist = self.result = None
        self.fits = False
        self.job = Job(["preflight", self.profile_path, self.routine_path,
                        projeto.plugins_dir(self.app.root)],
                       module="villanav.tui.auxiliar", cwd=self.app.root)

    def close(self):
        if self.job:
            self.job.kill()

    def tick(self):
        if self.job and self.result is None and self.job.poll():
            self.result = auxiliar.parse(self.job.output)
            if self.result.get("items") and self.result.get("read_at"):
                report = Report()
                for item in self.result["items"]:
                    report.add(item["group"], item["name"], item["status"] == OK,
                               item["value"], item["limit"], item["status"] == "AVISO")
                self.checklist = Checklist(report, self.result["read_at"])
                self.shown_at = time.monotonic()

    def key(self, key):
        if key == "escape":
            self.app.back()
            return
        if self.result is None:
            return                                  # teclas apertadas durante a leitura sao descartadas
        if key == "r":
            self.reload()
            return
        checklist = self.checklist
        if checklist is None or time.monotonic() - self.shown_at < ARM_DELAY_S:
            return
        if key == "up":
            checklist.move(-1)
        elif key == "down":
            checklist.move(1)
        elif key == "s" and self.fits:
            checklist.toggle()
        elif key == "c" and self.fits and checklist.confirm_all():
            self.app.go(Confirm(self.app, self))

    def start(self):
        """So chamado pela tela de pergunta final."""
        routine = self.result["routine"]
        if file_digest(self.profile_path) != self.result["profile_digest"] \
                or file_digest(self.routine_path) != routine["digest"]:
            raise launch.Refused("rotina ou perfil mudaram depois da leitura. Leia de novo.")
        loaded = type("Loaded", (), {})()
        loaded.path, loaded.digest = routine["path"], routine["digest"]
        loaded.header = type("Header", (), {"nome": routine["nome"]})()
        return launch.start(loaded, self.profile_path, projeto.plugins_dir(self.app.root),
                            self.checklist.report, self.checklist.read_at, out=lambda _: None)

    def render(self, width, height):
        self.fits = False
        names = (f"{os.path.basename(self.routine_path)}  +  "
                 f"{os.path.basename(self.profile_path)}")
        foot = "[R] Ler de novo  [ESC] Voltar"
        if self.result is None:
            body = [names, "~", "", "  Lendo o drone (nada e armado)..."]
            return desenho.frame("VILLANAV", "PREPARAR O VOO", body, "[ESC] Voltar", width,
                                 height)
        checklist = self.checklist
        if checklist is None or not checklist.report.ok:
            return self._blocked(names, foot, width, height)
        if checklist.expired():
            body = [names, "~", "", "  Os valores lidos venceram (mais de "
                    f"{VALID_S:.0f} s).", "  Aperte R para ler de novo."]
            return desenho.frame("VILLANAV", "PREPARAR O VOO", body, foot, width, height)
        return self._panel(names, width, height)

    def _blocked(self, names, foot, width, height):
        body = [names, "~O VOO ESTA BLOQUEADO"]
        items = self.checklist.report.failures() if self.checklist else []
        if not self.checklist:
            items = [i for i in self.result.get("items", []) if i["status"] != OK]
            items = [f"[FALHA] {i['group']}: {i['name']}: {i['value']}" for i in items]
            body += items
            body += ["", *_wrap(self.result.get("refused") or "", width - 6)]
        else:
            for i in items:
                body += _hang(f"[FALHA] {i.group}: {i.name}: {i.value}", width - 4, 8)
        return desenho.frame("VILLANAV", "PREPARAR O VOO", body, foot, width, height)

    def _panel(self, names, width, height):
        checklist = self.checklist
        others = [i for i in checklist.report.items if i.group not in checklist.groups]
        head = [f"{names}   Lido ha {checklist.age():.0f} de {VALID_S:.0f} s"]
        if self.result["routine"].get("ao_perder_ssh"):
            head.append("[AVISO] 'ao_perder_ssh' ainda NAO tem efeito (presenca nao detectada).")
        done = [line for i in others
                for line in _hang(f"[{i.status:^5}] {i.name}: {i.value}", width - 4, 8)]
        rows = []
        for number, group in enumerate(checklist.groups):
            items = checklist.items(group)
            status = "AVISO" if any(i.status != OK for i in items) else "OK"
            mark = "x" if group in checklist.marked else " "
            opened = number == checklist.cursor
            rows.append(f"{'>' if opened else ' '} [{mark}] {group:<12} {status}")
            if opened:
                for i in items:
                    text = f"        [{i.status:^5}] {i.name}: {i.value}" \
                        + (f"  ({i.limit})" if i.limit else "")
                    rows += _hang(text, width - 4, 16)
        left = len(checklist.groups) - len(checklist.marked)
        if checklist.complete():
            tail = ["~", "  CHECKLIST COMPLETO. Voce conferiu todo o checklist?",
                    "  Aperte  C  para confirmar.   ENTER nao confirma."]
            foot = "[C] Conferi tudo  [CIMA/BAIXO] Item  [S] Desmarcar  [ESC] Voltar"
        else:
            tail = ["~", "Leia o item aberto, aperte S e va ao proximo com a seta. S desmarca.",
                    f"Faltam {left} itens."]
            foot = "[CIMA/BAIXO] Item  [S] Marcar/desmarcar  [R] Ler de novo  [ESC] Voltar"
        # o grupo aberto tem de caber inteiro; o que ja foi conferido encolhe
        room = height - 2 - len(head) - len(tail) - len(rows) - 2
        if room < 0:
            return desenho.frame("VILLANAV", "PREPARAR O VOO",
                                 ["", "  Aumente o terminal: o checklist nao cabe inteiro."],
                                 "[ESC] Voltar", width, height)
        self.fits = True
        if len(done) > room:
            done = done[:max(0, room - 1)] + ([f"  ... e mais {len(done) - room + 1} OK/AVISO"]
                                              if room else [])
        body = head + ["~JA CONFERIDO PELO VILLANAV"] + done + ["~CHECKLIST PRE VOO"] \
            + rows + tail
        return desenho.frame("VILLANAV", "PREPARAR O VOO", body, foot, width, height)


def _hang(text, size, indent):
    """Quebra sem cortar nada; as continuacoes entram recuadas. O operador confirma o que leu."""
    text = str(text).replace("\n", " ")
    lines = []
    while len(text) > size:
        cut = text.rfind(" ", indent + 1, size + 1)
        cut = cut if cut > indent else size
        lines.append(text[:cut])
        text = " " * indent + text[cut:].lstrip()
    return lines + [text]


def _wrap(text, size):
    lines = []
    for part in str(text).split("\n"):
        while len(part) > size:
            lines.append(part[:size])
            part = part[size:]
        lines.append(part)
    return lines


class Confirm(View):
    def __init__(self, app, prepare):
        self.app, self.prepare = app, prepare
        self.opened = time.monotonic()
        self.message = ""

    def key(self, key):
        if time.monotonic() - self.opened < ARM_DELAY_S:
            return
        if self.message:
            self.app.back()
            return
        if key != "v":                              # qualquer outra tecla cancela
            self.app.back()
            return
        try:
            monitor = self.prepare.start()
        except Exception as exc:
            self.message = str(exc).strip()
            return
        self.app.fly(monitor)

    def tick(self):
        if not self.message and self.prepare.checklist.expired():
            self.message = f"Os valores foram lidos ha mais de {VALID_S:.0f} s. Leia de novo."

    def render(self, width, height):
        name = self.prepare.result["routine"]["nome"]
        if self.message:
            body = ["", "", "  NADA FOI ARMADO.", ""] + _wrap("  " + self.message, width - 6)
            return desenho.frame("VILLANAV", "CONFIRMAR", body, "[tecla] Voltar", width, height)
        left = max(0, VALID_S - self.prepare.checklist.age())
        body = ["", "", "", "", f"        A rotina '{name}' vai ARMAR e VOAR.", "",
                "        Piloto com o radio na mao?",
                "        Drone a vista e area livre?", "",
                "        Para voar agora digite  v",
                "        Qualquer outra tecla cancela.", "",
                f"        Os valores vencem em {left:.0f} s."]
        return desenho.frame("VILLANAV", "CONFIRMAR", body,
                             "[V] Voar  [outra tecla] Cancelar", width, height)


# -- treino sem voo -----------------------------------------------------------------

class PropGate(View):
    def __init__(self, app, routine, profile):
        self.app, self.routine, self.profile = app, routine, profile
        self.opened = time.monotonic()

    def key(self, key):
        if key == "escape":
            self.app.back()
        elif key == "h" and time.monotonic() - self.opened >= ARM_DELAY_S:
            self.app.replace(Training(self.app, self.routine, self.profile))

    def render(self, width, height):
        edge = "#" * 58
        body = ["", "", "", "      " + edge, "      ##" + " " * 54 + "##",
                "      ##" + "RETIRE AS HELICES DO DRONE".center(54) + "##",
                "      ##" + " " * 54 + "##", "      " + edge, "",
                "      Antes de treinar ou testar o drone na bancada, retire",
                "      todas as helices.", "", "      As helices foram retiradas?", "",
                "      Aperte  H  para confirmar.   ENTER nao confirma."]
        return desenho.frame("VILLANAV", "TREINO SEM VOO", body,
                             "[H] Helices retiradas  [ESC] Voltar", width, height)


class Output(View):
    """Base das telas que rodam um comando e mostram a saida, com rolagem."""

    title = ""

    def __init__(self, app):
        self.app = app
        self.job = None
        self.lines = []
        self.scroll = 0
        self.running = ""

    def start(self, args, label, module="villanav.cli"):
        self.stop()
        self.lines, self.scroll, self.running = [], 0, label
        self.job = Job(args, module=module, cwd=self.app.root)

    def close(self):
        self.stop()

    def stop(self):
        """Derruba o comando desta tela, sem mexer no resto."""
        if self.job:
            self.job.kill()
            self.job = None

    def tick(self):
        if self.job and self.job.poll():
            self.lines = [line.encode("ascii", "replace").decode()
                          for line in (self.job.output or "").splitlines()]
            self.job, self.running = None, ""
            self.finished()

    def finished(self):
        pass

    def key(self, key):
        if key == "up":
            self.scroll = max(0, self.scroll - 5)
        elif key == "down":
            self.scroll = min(max(0, len(self.lines) - 1), self.scroll + 5)
        else:
            super().key(key)

    def output_rows(self, room):
        if self.running:
            return ["", f"  {self.running}..."]
        return self.lines[self.scroll:self.scroll + max(0, room)]


class Training(Output):
    def __init__(self, app, routine, profile):
        super().__init__(app)
        self.routine, self.profile = routine, profile
        self.found = False
        self.shown = ""                   # de quem e o resultado na tela: "s" ou "k"
        self.blocks = None
        self.blocks_job = None
        self.list_blocks()

    def list_blocks(self):
        """Em processo novo: plugin alterado aparece sem reabrir a TUI."""
        if self.blocks_job:
            self.blocks_job.kill()
        self.blocks_job = Job(["list", "--plugins", projeto.plugins_dir(self.app.root)],
                              module="villanav.cli", cwd=self.app.root)

    def tick(self):
        super().tick()
        job = self.blocks_job
        if job and job.poll():
            lines = (job.output or "").splitlines()
            names = [line.strip().split("(")[0] for line in lines if line.startswith("  ")
                     and "(" in line]
            if job.code == 0 and names:
                self.blocks = names
            else:                         # plugin com erro: o motivo, nao uma lista velha
                self.blocks = None
                self.shown = self.shown or "s"
                self.lines = [line.encode("ascii", "replace").decode() for line in lines[-12:]]
            self.blocks_job = None

    def close(self):
        super().close()
        if self.blocks_job:
            self.blocks_job.kill()
            self.blocks_job = None

    def key(self, key):
        plugins = projeto.plugins_dir(self.app.root)
        base = ["run", self.routine, "--perfil", self.profile, "--plugins", plugins]
        if key == "s":
            self.shown = "s"
            self.start(base + ["--simular", "--visao", "achou" if self.found else "nada"],
                       "Treinando a rotina")
            self.list_blocks()
        elif key == "a":
            self.found = not self.found
        elif key == "k":
            self.shown = "k"
            reason = _occupied()
            if reason:
                self.stop()
                self.running, self.scroll = "", 0
                self.lines = _wrap("[FALHA] " + reason, 74)
                return
            self.start(["check", "--perfil", self.profile, "--rotina", self.routine,
                        "--plugins", plugins], "Testando o drone (so leitura)")
        else:
            super().key(key)

    def render(self, width, height):
        camera = "( ) nao acha o alvo   (*) acha o alvo" if self.found \
            else "(*) nao acha o alvo   ( ) acha o alvo"
        before = [f"Rotina: {os.path.basename(self.routine)}   "
                  f"Perfil: {os.path.basename(self.profile)}",
                  "~SEM O DRONE: a rotina roda num drone simulado", "[S] Treinar a rotina",
                  f"[A] Camera simulada:  {camera}"]
        middle = ["~COM O DRONE: so leitura, nada e armado",
                  "[K] Testar o drone: diz o que impediria o voo"]
        names = _columns(self.blocks, width - 4) if self.blocks else \
            ["  lendo..." if self.blocks_job else "  nao foi possivel listar (veja o resultado)"]
        after = ["~BLOCOS CARREGADOS"] + names[:5]
        room = height - 2 - len(before) - len(middle) - len(after)
        output = [""] + self.output_rows(room - 1) if self.shown else []
        output += [""] * (room - len(output))
        body = before + middle + output + after if self.shown == "k" \
            else before + output + middle + after
        return desenho.frame("VILLANAV", "TREINO SEM VOO", body,
                             "[S] Treinar [A] Acha/nao [K] Testar drone [SETAS] Rolar "
                             "[ESC] Voltar", width, height)


def _columns(words, size):
    lines = [""]
    for word in words:
        if lines[-1] and len(lines[-1]) + 1 + len(word) > size:
            lines.append("")
        lines[-1] += (" " if lines[-1] else "") + word
    return lines


# -- bench, mapeamento e historico -----------------------------------------------------

class Bench(Output):
    """M mede (o relatorio vai para uma pasta temporaria); G grava no projeto."""

    def __init__(self, app):
        super().__init__(app)
        self.temp = None
        self.measured = None              # relatorio ainda nao gravado
        self.saved = ""

    def key(self, key):
        if key == "m" and not self.job:
            reason = _occupied(port=False)        # a carga disputaria a placa com o voo
            if reason:
                self.saved = ""
                self.lines = _wrap("[FALHA] " + reason, 74)
                return
            self._discard()
            self.temp = tempfile.TemporaryDirectory(prefix="villanav-bench-")
            self.start(["bench", "--saida", self.temp.name,
                        "--plugins", projeto.plugins_dir(self.app.root)],
                       "Medindo a placa (leva alguns minutos)")
        elif key == "g" and self.measured:
            target = os.path.join(self.app.root, "profiles", "boards")
            try:
                os.makedirs(target, exist_ok=True)
                shutil.copy(self.measured, target)
            except OSError as exc:
                self.saved = f"Nao gravou: {exc}"
                return
            self.saved = f"Gravado em profiles/boards/{os.path.basename(self.measured)}"
            self._discard()
        else:
            super().key(key)

    def finished(self):
        found = glob.glob(os.path.join(self.temp.name, "*.json")) if self.temp else []
        self.measured = found[0] if found else None
        # a linha do comando cita a pasta temporaria: sai da tela
        self.lines = [line for line in self.lines if not line.startswith("relatorio gravado")]
        self.saved = "Relatorio AINDA NAO gravado: aperte G." if self.measured else ""

    def _discard(self):
        if self.temp:
            self.temp.cleanup()
        self.temp = self.measured = None

    def close(self):
        super().close()
        self._discard()

    def render(self, width, height):
        body = ["Mede este computador de bordo. As classes sao indicativas.",
                self.saved.encode("ascii", "replace").decode(), "~RESULTADO"]
        body += self.output_rows(height - 2 - len(body)) or ["", "  Aperte M para medir."]
        return desenho.frame("VILLANAV", "BENCH", body,
                             "[M] Medir  [G] Gravar relatorio  [SETAS] Rolar  [ESC] Voltar",
                             width, height)


SERVICE_FILE = "docs/villanav-captura.service"
SERVICE_NAME = "villanav-captura"


def _camera_name(profile_path):
    try:
        source = (load_profile(profile_path).camera or {}).get("fonte")
    except Exception:                     # perfil invalido: a conferencia diz o motivo
        return "?"
    text = "nenhuma" if source is None else str(source)
    return text.encode("ascii", "replace").decode()


class Mapping(Output):
    """Preparo e conferencia: quem inicia a captura e o servico."""

    def __init__(self, app, profile):
        super().__init__(app)
        self.profile = profile
        self.camera = _camera_name(profile)
        self.help = False
        self.reload()

    def reload(self):
        self.start([self.profile, projeto.plugins_dir(self.app.root)], "Conferindo",
                   module="villanav.tui.mapa")

    def key(self, key):
        if key == "r":
            self.help = False
            self.reload()
        elif key == "v":
            self.help = not self.help
        else:
            super().key(key)

    def flights(self):
        found = []
        for run in projeto.runs(40):
            if not run.name.startswith("captura"):
                continue
            last = next((line for line in reversed(projeto.run_events(run.path))
                         if "pedidas" in line), None)
            summary = last.split("pedidas", 1)[1] if last else " ?"
            found.append(f"{run.when}   pedidas{summary.split(', em ')[0]}   "
                         f"({run.photos} no disco)")
        return found[:4]

    def render(self, width, height):
        body = ["A missao e feita na estacao de solo; o VillaNav so tira as fotos.",
                f"Perfil: {os.path.basename(self.profile)[:30]:<30} Camera: {self.camera}"]
        if self.help:
            body += ["~COMO INSTALAR O INICIO AUTOMATICO (uma vez, por voce)",
                     f"1. copie {SERVICE_FILE} e ajuste usuario e caminhos",
                     "2. sudo cp villanav-captura.service /etc/systemd/system/",
                     f"3. sudo systemctl enable --now {SERVICE_NAME}",
                     "", "O VillaNav nao altera o sistema: os comandos sao seus."]
        else:
            body += ["~ANTES DE MAPEAR", *(self.output_rows(6) or ["  (sem resposta)"]),
                     "~AGORA", *dados.capture_lines(dados.capture_state()),
                     "~COMO VOAR",
                     "1. ligue o drone e espere 'VN captura pronta' na estacao de solo",
                     "2. voe a missao em AUTO, com disparo de foto por distancia",
                     "~VOOS", *(self.flights() or ["  nenhum mapeamento registrado"])]
        return desenho.frame("VILLANAV", "MAPEAMENTO", body,
                             "[R] Conferir de novo  [V] Como instalar  [ESC] Voltar", width,
                             height)


class History(View):
    def __init__(self, app):
        self.app = app
        self.runs = projeto.runs()
        self.cursor = 0
        self.events = None
        self.scroll = 0

    def key(self, key):
        if self.events is not None:
            if key == "up":
                self.scroll = max(0, self.scroll - 5)
            elif key == "down":
                self.scroll = min(max(0, len(self.events) - 1), self.scroll + 5)
            elif key == "escape":
                self.events = None
            return
        if key == "up":
            self.cursor = max(0, self.cursor - 1)
        elif key == "down":
            self.cursor = min(max(0, len(self.runs) - 1), self.cursor + 1)
        elif key == "enter" and self.runs:
            self.events, self.scroll = projeto.run_events(self.runs[self.cursor].path), 0
        elif key == "escape":
            self.app.back()

    def render(self, width, height):
        if self.events is not None:
            run = self.runs[self.cursor]
            body = [f"{run.when}  {run.name}  {run.phase}", os.path.basename(run.path), "~"]
            body += self.events[self.scroll:self.scroll + height - 2 - len(body)]
            return desenho.frame("VILLANAV", "HISTORICO", body,
                                 "[CIMA/BAIXO] Rolar  [ESC] Voltar", width, height)
        head = ["  data          rotina              fim                 duracao   fotos", "~"]
        rows = [f"{'>' if n == self.cursor else ' '} {r.when}   {r.name[:18]:<20}"
                f"{r.phase[:18]:<20}{r.duration:<10}{r.photos}"
                for n, r in enumerate(self.runs)]
        rows = _window(rows, self.cursor, height - 2 - len(head)) or ["  nenhuma execucao"]
        return desenho.frame("VILLANAV", "HISTORICO", head + rows,
                             "[ENTER] Eventos  [CIMA/BAIXO] Escolher  [ESC] Voltar", width,
                             height)

