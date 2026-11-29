# Uso

> Tudo aqui foi testado **somente em simulação (SITL)**. Nada foi testado em hardware.

## Comandos
| Comando | O que faz |
|---|---|
| `villanav check --perfil P.yaml [--rotina R.py]` | preflight somente leitura; não arma |
| `villanav run R.py --perfil P.yaml --dry-run` | valida rotina e limites sem conectar |
| `villanav run R.py --perfil P.yaml --simular [--visao achou]` | executa num drone de mentira e lista ações, mensagens e fotos |
| `villanav run R.py --perfil P.yaml` | preflight, confirmação e voo |
| `villanav acompanhar` | reconecta ao andamento da última missão |
| `villanav list [--plugins PASTA]` | blocos disponíveis |
| `villanav bench [--modelo M.onnx] [--camera F] [--carga S]` | mede o computador e sugere o que usar |
| `villanav captura --perfil P.yaml [--saida PASTA]` | fotografa numa missão AUTO (ver `modo_captura.md`) |

## Uma rotina
```python
from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(
    nome="inspecao",
    limites=Limites(altura_max_m=8, distancia_max_m=20, velocidade_max_ms=1.0,
                    duracao_max_s=180),
    em_falha="pousar",        # pousar | rtl | pairar
)

def executar(drone):
    drone.decolar(altura_m=5)
    drone.mover(frente_m=5)
    drone.pousar()
```
Leituras: `drone.altura_m`, `drone.posicao` (norte, leste), `drone.distancia_m`,
`drone.rumo_graus`, `drone.bateria_v`; `drone.registrar("texto")`.

Importar uma rotina **executa o código dela**: só use arquivos em que confia e não ponha ações
fora de `executar`.

## Centralizar no alvo
`drone.centralizar(alvo, velocidade_max_ms=0.4, ganho=2.0, tolerancia=0.08)`, com a câmera para
baixo. O erro vai de 0 (alvo no meio) a 1 (alvo na borda); a velocidade é
`velocidade_max_ms × ganho × erro`, nunca acima de `velocidade_max_ms`. Ajuste `ganho` ao seu
drone: se ele passa do alvo e volta, diminua; se demora a chegar, aumente.

## Confirmação
Depois do preflight, responda `s` a cada grupo (GPS, bateria, failsafes, rádio, rotina) e, na
pergunta final, `v`. ENTER significa não. A confirmação vale 60 s; o preflight é relido antes de
armar. Há **uma decolagem por execução**: o VillaNav nunca rearma. Por isso a rotina deve
decolar logo no começo (esperar mais de 60 s antes de decolar faz o voo ser recusado).

## Durante o voo
A missão roda num processo separado do terminal. Cada execução grava `runs/<data>_<nome>/`
(`events.jsonl`, `state.json`, `mission.log`). A pasta `runs/` fica no diretório atual, ou em
`VILLANAV_RUNS`. Use sempre o mesmo diretório para o `acompanhar` e a trava de missão única.

## Perfil de veículo
Ver `profiles/vehicles/exemplo.yaml`. Os números são **exemplos não validados**.

| Chave | Significado | Padrão |
|---|---|---|
| `limits` | tetos que nenhuma rotina pode passar | obrigatório |
| `battery.min_cell_v` | mínimo por célula para decolar | obrigatório |
| `battery.min_cell_flight_v` | abaixo disso, em voo, o VillaNav age | 3.5 (provisório) |
| `battery.min_remaining_flight_pct` | idem, carga restante | 25 (provisório) |
| `failsafes.<bateria\|radio\|gcs\|geofence>` | `false` transforma bloqueio em aviso | `true` |
| `vigilancia.<condição>` | `pousar`, `rtl` ou `pairar` | ver `docs/seguranca.md` |
| `board.max_temp_c` | temperatura máxima do computador de bordo | 80 |
| `camera.fonte` | arquivo, pasta, vídeo, índice USB ou `picamera2` (caminho relativo à pasta do perfil) | sem câmera |
| `camera.hfov_graus` | campo de visão horizontal (necessário no `levantamento`) | nenhum |
| `camera.rotacao_graus` | giro da câmera, horário visto de cima; 90 = topo da imagem para a direita do drone (`centralizar`) | 0 |
| `camera.atraso_s` | atraso da câmera, para georreferenciar | 0 |

Chave desconhecida em qualquer seção **recusa o perfil**.

## Registro de cada voo
Em `runs/<data>_<nome>/`: `events.jsonl` (rotina e perfil usados, preflight, comandos, modos,
mensagens), `telemetry.jsonl` (posição, velocidade, bateria e GPS, 2 vezes por segundo) e
`mission.log`.
