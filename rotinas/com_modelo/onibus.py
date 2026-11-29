# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Exemplo curto com modelo publico pre-treinado: se a camera vir um onibus, fotografa.

Preparar:  pip install -e '.[visao,yolo]'
           python tools/baixar_modelos.py
Rodar:     villanav run rotinas/com_modelo/onibus.py --perfil PERFIL_COM_CAMERA
O modelo (YOLO11 nano, AGPL-3.0) vem de fora do nucleo; troque pelo seu. Para um formato sem
adaptador pronto, veja plugins/exemplos/adaptador_yolox.py.
"""

from villanav.core.routine import Limites, Rotina

MODELO = "../../modelos/yolo11n.pt"      # relativo a pasta desta rotina

ROTINA = Rotina(
    nome="onibus",
    limites=Limites(altura_max_m=8, distancia_max_m=15, velocidade_max_ms=1.0,
                    duracao_max_s=120),
    exige={"camera", "detector"},
    modelos={MODELO: ["bus"]},
)


def executar(drone):
    drone.decolar(altura_m=4)
    alvo = drone.procurar(modelo=MODELO, classe="bus", tempo_limite_s=10)
    if alvo:
        drone.registrar(f"onibus visto com confianca {alvo.confidence:.2f}")
        drone.capturar_foto()
    else:
        drone.registrar("nenhum onibus")
    drone.pousar()
