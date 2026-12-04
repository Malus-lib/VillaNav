# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""bench: deteccao com uma arvore de arquivos falsa (NAO prova nada em placa real) e
medicao curta neste computador."""

import json

import pytest

from villanav.bench import detect, measure, report


def fake(tmp_path, files):
    for path, content in files.items():
        full = tmp_path / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content)
    return str(tmp_path)


def test_placa_falsa_pi5_com_hailo(tmp_path):
    root = fake(tmp_path, {
        "proc/device-tree/model": "Raspberry Pi 5 Model B Rev 1.0\0",
        "proc/cpuinfo": "Features\t: fp asimd evtstrm\n",
        "proc/meminfo": "MemTotal:        8245000 kB\n",
        "etc/os-release": 'PRETTY_NAME="Debian GNU/Linux 12"\n',
        "sys/bus/pci/devices/0000:01:00.0/vendor": "0x1e60\n"})
    info = detect.board_info(root)
    assert info["model"].startswith("Raspberry Pi 5") and info["vector"] == ["NEON"]
    assert info["ram_gb"] == 7.9
    assert detect.accelerators(root) == ["hailo"]
    assert "ainda NAO usa" in detect.suggestions(["hailo"])[0]


@pytest.mark.parametrize("files,expected", [
    ({"proc/device-tree/compatible": "xunlong,orangepi-5\0rockchip,rk3588"}, ["rockchip_npu"]),
    ({"sys/bus/usb/devices/1-1/idVendor": "18d1\n",
      "sys/bus/usb/devices/1-1/idProduct": "9302\n"}, ["coral_usb"]),
    ({"proc/cpuinfo": "isa\t: rv64imafdcv_zicsr\n"}, []),
])
def test_aceleradores_falsos(tmp_path, files, expected):
    root = fake(tmp_path, files)
    assert detect.accelerators(root) == expected
    if "proc/cpuinfo" in files:
        assert detect.board_info(root)["vector"] == ["RVV"]


@pytest.mark.parametrize("aruco,inference,letter", [
    (None, None, "D"), (500, None, "D"), (5, None, "C"), (5, 5000, "C"), (5, 400, "B"),
    (5, 30, "A"),
])
def test_classificacao(aruco, inference, letter):
    opencv = None if aruco is None else {"aruco_640x480": {"p95_ms": aruco}}
    infer = None if inference is None else {"p95_ms": inference}
    assert measure.classify(opencv, infer) == letter


def test_relatorio_neste_computador(tmp_path):
    result = report.run_bench(stress_s=2, seconds=0.5, workdir=str(tmp_path))
    text = report.render(result)
    assert result["board"]["arch"] == "x86_64" and result["class"] in "ABCD"
    assert "nao prova que a placa e segura" in text
    path = report.save(result, str(tmp_path / "boards"))
    assert json.load(open(path))["class"] == result["class"]
