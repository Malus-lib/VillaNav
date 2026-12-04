# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Monta, imprime e grava o relatorio do 'villanav bench'. Nao instala nada."""

import json
import os
import re
import time

from villanav.bench import detect, measure

CLASSES = {"A": "movimento, visao classica e deteccao neural quase em tempo real",
           "B": "movimento, visao classica e deteccao neural lenta",
           "C": "movimento e visao classica", "D": "so movimento"}


def run_bench(model=None, camera=None, stress_s=60.0, seconds=2.0, workdir="."):
    report = {"date": time.strftime("%Y-%m-%d %H:%M"), "board": detect.board_info(),
              "accelerators": detect.accelerators()}
    report["cpu_sha256_mbs"] = measure.cpu_score(seconds / 2)
    report["opencv"] = measure.opencv_tests(seconds / 2)
    report["inference"] = measure.inference_test(model, seconds)
    report["camera"] = measure.camera_capture(camera, seconds) if camera else None
    report["disk_write_mbs"] = measure.disk_write(workdir)
    report["thermal"] = measure.thermal_stress(stress_s) if stress_s > 0 else None
    report["class"] = measure.classify(report["opencv"], report["inference"])
    report["suggestions"] = detect.suggestions(report["accelerators"])
    return report


def render(r):
    b = r["board"]
    lines = [f"Placa: {b['model']} ({b['arch']}, {b['cores']} nucleos, {b['ram_gb']} GB)",
             f"Sistema: {b['os']}, Python {b['python']}, vetorial: "
             f"{', '.join(b['vector']) or 'nenhum'}",
             f"Aceleradores: {', '.join(r['accelerators']) or 'nenhum detectado'}",
             f"CPU (SHA-256, 1 nucleo): {r['cpu_sha256_mbs']} MB/s",
             f"Escrita em disco: {r['disk_write_mbs']} MB/s"]
    if r["opencv"]:
        lines.append(f"ArUco 640x480: p95 {r['opencv']['aruco_640x480']['p95_ms']} ms")
    else:
        lines.append("OpenCV nao instalado: visao nao medida")
    inference = r["inference"]
    if inference:
        note = " (modelo SINTETICO: use --modelo para medir o seu)" if inference["synthetic"] \
            else ""
        lines.append(f"Inferencia {inference['model']}: p95 {inference['p95_ms']} ms{note}")
    else:
        lines.append("ONNX Runtime nao instalado: inferencia nao medida")
    if r["camera"]:
        lines.append(f"Captura: p95 {r['camera']['p95_ms']} ms")
    else:
        lines.append("Camera nao medida (use --camera)")
    if r["thermal"]:
        t = r["thermal"]
        lines.append(f"Apos {t['seconds']:g} s de carga: queda de {t['drop_pct']}%, "
                     f"temperatura maxima {t['temp_max_c']} C")
    provisional = " — INDICATIVA (modelo sintetico)" if inference and inference["synthetic"] \
        and r["class"] in "AB" else ""
    lines.append(f"\nClasse {r['class']}: {CLASSES[r['class']]}{provisional}")
    lines += [f"  sugestao: {s}" for s in r["suggestions"]]
    lines.append("Limiares nao calibrados. O benchmark nao prova que a placa e segura para voar.")
    return "\n".join(lines)


def save(report, directory="profiles/boards"):
    os.makedirs(directory, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9]+", "_", report["board"]["model"]).strip("_").lower() or "placa"
    path = os.path.join(directory, f"{name}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    return path
