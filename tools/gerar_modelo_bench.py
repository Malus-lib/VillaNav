#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Gera villanav/bench/synthetic.onnx: uma rede convolucional pequena com pesos aleatorios.

Serve so como carga de medicao repetivel; NAO detecta nada. Precisa de 'onnx' e 'numpy'.
"""

import os

import numpy as np
from onnx import TensorProto, helper, numpy_helper, save, checker

rng = np.random.default_rng(1)
nodes, weights, last, channels = [], [], "imagem", 3
# (canais, passo): as camadas de passo 1 em 160x160 dao o grosso da conta (~1 bilhao de
# multiplicacoes), da ordem de um detector "nano".
layers = ((32, 2), (32, 1), (32, 1), (32, 1), (32, 1), (48, 2), (64, 2), (64, 2))
for index, (out, stride) in enumerate(layers):
    name = f"w{index}"
    scale = 1.0 / np.sqrt(channels * 9)
    weights.append(numpy_helper.from_array(
        (rng.standard_normal((out, channels, 3, 3)) * scale).astype(np.float32), name))
    nodes.append(helper.make_node("Conv", [last, name], [f"c{index}"], kernel_shape=[3, 3],
                                  pads=[1, 1, 1, 1], strides=[stride, stride]))
    nodes.append(helper.make_node("Relu", [f"c{index}"], [f"r{index}"]))
    last, channels = f"r{index}", out
nodes.append(helper.make_node("GlobalAveragePool", [last], ["saida"]))
graph = helper.make_graph(
    nodes, "villanav_bench",
    [helper.make_tensor_value_info("imagem", TensorProto.FLOAT, [1, 3, 320, 320])],
    [helper.make_tensor_value_info("saida", TensorProto.FLOAT, [1, channels, 1, 1])],
    weights)
model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
model.ir_version = 8
checker.check_model(model)
path = os.path.join(os.path.dirname(__file__), "..", "villanav", "bench", "synthetic.onnx")
save(model, path)
print(path, os.path.getsize(path), "bytes")
