# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Desenho das telas em texto ASCII (sem Textual). O texto montado aqui e
exatamente o que aparece no terminal.
"""

MIN_WIDTH, MIN_HEIGHT = 80, 24
BAR = 20


def top(title, right="", width=MIN_WIDTH):
    left = f"+== {title} "
    tail = f" {right} ==+" if right else "==+"
    return (left + "=" * max(0, width - len(left) - len(tail)) + tail)[:width]


def section(label="", width=MIN_WIDTH):
    if not label:
        return "|" + "-" * (width - 2) + "|"
    return f"|-- {label} ".ljust(width - 1, "-")[:width - 1] + "|"


def row(text="", width=MIN_WIDTH):
    return "| " + text[:width - 4].ljust(width - 4) + " |"


def frame(title, right, body, foot, width=MIN_WIDTH, height=MIN_HEIGHT):
    """body: textos; os que comecam com '~' viram divisorias com titulo."""
    inner = [section(t[1:], width) if t.startswith("~") else row(t, width) for t in body]
    inner = inner[:height - 2]
    inner += [row("", width)] * (height - 2 - len(inner))
    return "\n".join([top(title, right, width), *inner, top(foot, width=width)])


def bar(value, maximum, mark=None, size=BAR):
    """[#####.....] ; mark (mesma unidade) vira um '|' na posicao do limite minimo."""
    if value is None or not maximum:
        return "[" + "?" * size + "]"
    filled = max(0, min(size, round(size * value / maximum)))
    cells = list("#" * filled + "." * (size - filled))
    if mark is not None and 0 <= mark <= maximum:
        cells[min(size - 1, int(size * mark / maximum))] = "|"
    return "[" + "".join(cells) + "]"


def _number(value, fmt="{:.1f}"):
    return "?" if value is None else fmt.format(value)


def _clock(seconds):
    return "--:--" if seconds is None else f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"


def flight_rows(state, info, gps):
    """Linhas de telemetria. info: o que a missao publica sobre a rotina; gps: (fix, sats)."""
    state, info = state or {}, info or {}
    alt, dist, volt = state.get("alt_m"), state.get("dist_m"), state.get("voltage")
    max_alt, max_dist = info.get("max_alt_m"), info.get("max_dist_m")
    min_volt = info.get("min_voltage")
    time_text = _clock(state.get("elapsed_s"))
    if info.get("max_s"):
        time_text += "/" + _clock(info["max_s"])
    rows = [
        f"Rotina {info.get('routine', '?'):<16}FASE {state.get('phase') or '?':<16}"
        f"MODO {state.get('mode') or '?':<10}{time_text}",
        f"BLOCO {state.get('block') or '-'}",
        "~",
        f"ALT   {bar(alt, max_alt)}  {_number(alt):>5} m"
        + (f"  de {max_alt:g} m" if max_alt else ""),
        f"DIST  {bar(dist, max_dist)}  {_number(dist):>5} m"
        + (f"  de {max_dist:g} m" if max_dist else ""),
        # cheia = 4,2 V por celula; a marca e o minimo em voo
        f"BAT   {bar(volt, info.get('full_voltage'), min_volt)}  {_number(volt):>5} V"
        + (f"      minimo em voo {min_volt:g} V" if min_volt else ""),
        f"GPS   fix {_number(gps[0], '{}')}, {_number(gps[1], '{}')} satelites"
        if gps else "GPS   sem dado",
    ]
    return rows


def flight_screen(state, info, gps, events, notice=None, width=MIN_WIDTH, height=MIN_HEIGHT):
    """Tela de voo; notice: (titulo, [linhas]) do pouso em andamento ou do fim."""
    rows = flight_rows(state, info, gps)
    title, foot = "VOO", "[CTRL+C] POUSAR  [SETAS] Rolar eventos"
    if notice:
        title, lines, foot = notice
        rows = rows[:1] + ["~", ""] + [f"     {line}" for line in lines] + ["", "~"] + rows[3:]
    rows.append("~EVENTOS")
    room = max(0, height - 2 - len(rows))
    rows += events[-room:] if room else []
    return frame("VILLANAV", title, rows, foot, width, height)


def alert_screen(alert, lines, foot, width=MIN_WIDTH, height=MIN_HEIGHT):
    edge = "#" * 68
    body = ["", "", "", edge, "##" + " " * 64 + "##", "##" + alert.center(64) + "##",
            "##" + " " * 64 + "##", edge, ""] + lines
    return frame("VILLANAV", "!! ALERTA !!", body, foot, width, height)


def small_screen(width, height, state=None, alert=None, flying=False, flight=False):
    """Terminal menor que o minimo: o essencial, sem moldura."""
    lines = [f"Terminal pequeno: {width} x {height}. Minimo {MIN_WIDTH} x {MIN_HEIGHT}."]
    if alert:
        lines.insert(0, alert)
    if flying:
        state = state or {}
        lines += [f"FASE {state.get('phase')}  ALT {_number(state.get('alt_m'))} m",
                  "CTRL+C: POUSAR"]
    else:
        lines += ["Aumente a janela ou diminua a fonte."]
        if not flight:
            lines.append("Nada foi armado.")
        lines.append("[Q] Sair")
    return "\n".join(line[:width] for line in lines[:height])


def idle_screen(lines, width=MIN_WIDTH, height=MIN_HEIGHT):
    return frame("VILLANAV", "INICIO", lines, "[Q] Sair", width, height)
