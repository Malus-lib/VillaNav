# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Identifica a placa e os aceleradores. So le arquivos do sistema.

'root' permite testar com uma arvore de arquivos falsa. Deteccao em placas reais: VERIFICAR
(nao ha hardware para testar).
"""

import glob
import os
import platform


def _read(root, path):
    try:
        with open(os.path.join(root, path.lstrip("/")), "rb") as fh:
            return fh.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return None


def _glob(root, pattern):
    return glob.glob(os.path.join(root, pattern.lstrip("/")))


def board_info(root="/"):
    cpuinfo = _read(root, "/proc/cpuinfo") or ""
    flags, isa = set(), ""
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() in ("flags", "Features"):
            flags.update(value.split())
        if key.strip() == "isa":
            isa = value.strip()
    memory = None
    for line in (_read(root, "/proc/meminfo") or "").splitlines():
        if line.startswith("MemTotal:"):
            memory = round(int(line.split()[1]) / 1024 / 1024, 1)
    release = dict(line.split("=", 1) for line in
                   (_read(root, "/etc/os-release") or "").splitlines() if "=" in line)
    vector = []
    if flags & {"neon", "asimd"}:
        vector.append("NEON")
    if flags & {"avx2"}:
        vector.append("AVX2")
    if isa.startswith("rv") and "v" in isa.split("_")[0][4:]:
        vector.append("RVV")
    return {
        "arch": platform.machine(),
        "model": _read(root, "/proc/device-tree/model") or " ".join(
            filter(None, (_read(root, "/sys/class/dmi/id/sys_vendor"),
                          _read(root, "/sys/class/dmi/id/product_name")))) or "desconhecido",
        "cores": os.cpu_count(),
        "ram_gb": memory,
        "os": release.get("PRETTY_NAME", "desconhecido").strip('"'),
        "python": platform.python_version(),
        "vector": vector,
    }


PCI_VENDORS = {"0x1e60": "hailo", "0x1ac1": "coral_pcie", "0x10de": "nvidia"}
USB_IDS = {("1a6e", "089a"): "coral_usb", ("18d1", "9302"): "coral_usb"}


def accelerators(root="/"):
    found = set()
    for path in _glob(root, "/sys/bus/pci/devices/*/vendor"):
        vendor = _read("/", path)
        if vendor in PCI_VENDORS:
            found.add(PCI_VENDORS[vendor])
    for path in _glob(root, "/sys/bus/usb/devices/*/idVendor"):
        key = (_read("/", path), _read("/", os.path.join(os.path.dirname(path), "idProduct")))
        if key in USB_IDS:
            found.add(USB_IDS[key])
    if _glob(root, "/dev/hailo*"):
        found.add("hailo")
    compatible = _read(root, "/proc/device-tree/compatible") or ""
    if "rk3588" in compatible or "rk356" in compatible:
        found.add("rockchip_npu")
    if _glob(root, "/dev/nvidia0"):
        found.add("nvidia")
    return sorted(found)


# acelerador -> (como instalar, o VillaNav ja usa?)
SUGGESTIONS = {
    "hailo": ("Raspberry Pi 5 com AI Kit/AI HAT+: pacote 'hailo-all' (AI HAT+ 2: "
              "'hailo-h10-all'); modelos precisam ser compilados para o chip", False),
    "rockchip_npu": ("rknn-toolkit-lite2 (wheel da sua versao de Python); converter o modelo "
                     "num PC x86 com RKNN-Toolkit2", False),
    "coral_usb": ("LiteRT + libedgetpu (PyCoral so ate Python 3.9)", False),
    "coral_pcie": ("LiteRT + libedgetpu", False),
    "nvidia": ("TensorRT ou ONNX Runtime com CUDA (nao pesquisado)", False),
}


def suggestions(found):
    lines = []
    for name in found:
        how, used = SUGGESTIONS[name]
        note = "" if used else " — ATENCAO: o VillaNav ainda NAO usa este acelerador"
        lines.append(f"{name}: {how}{note}")
    if not found:
        lines.append("nenhum acelerador detectado: use ONNX Runtime na CPU "
                     "(pip install villanav[onnx])")
    return lines
