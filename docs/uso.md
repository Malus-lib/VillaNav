# Uso

> Tudo aqui foi testado **somente em simulação (SITL)**. Nada foi testado em hardware.

## Comandos
| Comando | O que faz |
|---|---|
| `villanav check --perfil P.yaml [--rotina R.py] [--plugins PASTA]` | preflight somente leitura; não arma. Com `--rotina`, confere também os limites e o que ela exige (câmera, modelo, sensor, relé e servo) |
| `villanav run R.py --perfil P.yaml --dry-run` | valida rotina e limites sem conectar |
| `villanav run R.py --perfil P.yaml --simular [--visao achou]` | executa num drone simulado e lista ações, mensagens e fotos |
| `villanav run R.py --perfil P.yaml` | preflight, confirmação e voo |
| `villanav acompanhar` | reconecta ao andamento da última missão |
| `villanav list [--plugins PASTA]` | blocos disponíveis |
| `villanav bench [--modelo M.onnx] [--camera F] [--carga S]` | mede o computador e sugere o que usar |
| `villanav captura --perfil P.yaml [--saida PASTA]` | fotografa numa missão AUTO (ver `modo_captura.md`) |
| `villanav tui [PASTA]` | interface de terminal sobre os mesmos comandos (ver `tui.md`; extra `tui`) |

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

Um bloco que não consegue cumprir o pedido (parâmetro inválido, limite da rotina, tempo esgotado)
levanta `BlockError`. Sem tratamento, a rotina termina e vale o `em_falha`. Para seguir por outro
caminho, use `try`/`except BlockError` (`from villanav.blocks.base import BlockError`); o tempo
limite do bloco e a vigilância continuam valendo. **Depois de um tempo esgotado no `mover` ou no
`ir_para_gps`, o alvo já foi enviado e continua ativo:** o drone segue para ele até o próximo
comando. Detalhes: `como_funciona.md`.

Importar uma rotina **executa o código dela**: não ponha ações
fora de `executar`.

## Mover e girar
A direção está no nome e os valores são sempre positivos:

| Comando | O drone |
|---|---|
| `drone.mover(frente_m=2)` / `mover(tras_m=2)` | anda 2 m para a frente / para trás |
| `drone.mover(direita_m=2)` / `mover(esquerda_m=2)` | anda 2 m de lado |
| `drone.mover(cima_m=1)` / `mover(baixo_m=1)` | sobe / desce 1 m |
| `drone.girar(direita_graus=90)` / `girar(esquerda_graus=90)` | gira o nariz (até 180) |
| `drone.ir_para_gps(lat, lon, altura_m=5)` | vai a uma coordenada |

- "Frente" é a frente da Pixhawk. Cada `mover` parte do ponto em que o anterior deveria ter
  terminado, e não de onde o drone parou: a sobra de um movimento não passa para o seguinte. Se o
  drone estiver a mais de 2 m desse ponto (ou 1,5 m em altura), ou depois de `decolar`,
  `centralizar` ou `pairar`, o `mover` parte de onde o drone está.
- **O nariz só muda com `girar`** (e no `rtl`, que segue o ajuste do ArduPilot).
- Os giros contam a partir do rumo pedido, não do lido: quatro giros de 90° voltam ao rumo
  inicial. Se algo mudar o rumo em mais de 15°, vale o rumo atual.
- Um valor negativo, ou duas direções opostas juntas, é recusado; o `--simular` mostra antes do voo.
- Pode combinar direções: `mover(frente_m=3, direita_m=2)` vai em linha reta, na diagonal.
- O drone ainda depende de bússola (ou outra fonte de proa) calibrada e de GPS.

## Relé e servo no computador de bordo (EXPERIMENTAL)
**Nunca testado numa placa.** Não faça carga ou segurança depender disto antes de testar na sua.

O VillaNav não traz biblioteca de GPIO. Escolha um driver de exemplo ou escreva o seu
(`plugins.md`) e rode com `--plugins`.
```yaml
gpio:                                   # no perfil; cada saida diz o driver
  reles:  {garra: {driver: gpiozero, pino: 17}}
  servos: {tampa: {driver: gpiozero, pino: 18, angulo_max_graus: 180}}
```
```python
# no cabecalho: exige={"gpio"}
drone.rele("garra", ligado=True)
drone.servo("tampa", angulo_graus=90)
```
- Antes do voo, o `run` pede ao driver que confira cada saída sem acionar.
- O VillaNav aciona quando a rotina manda. Opcionalmente, o perfil diz o estado final de cada
  saída (`ao_terminar: ligado` ou `desligado` no relé; `ao_terminar_graus: 0` no servo),
  aplicado só quando a rotina conclui. **Ao abortar, falhar ou o piloto assumir, não mexe em
  nada.**
- O que acontece com o pino depois que o programa encerra depende da biblioteca e da placa.
- A alimentação de relés e servos é por sua conta; pinos da placa só fornecem sinal.

Para testar no chão antes de depender, **sem hélices**, siga `teste_raspberry.md` (passos 6 e 7).

## Quando o drone "chegou"
O `mover`, o `ir_para_gps` e o `levantamento` mandam um ponto de destino; quem acelera, freia e
segura o ponto contra o vento é o ArduPilot. O VillaNav só confere se chegou antes de seguir.
```yaml
chegada:                # no perfil; estes são os padrões
  raio_m: 0.7           # distância horizontal até o ponto
  altura_m: 0.6         # diferença de altura
  velocidade_ms: 0.4    # precisa estar andando (na horizontal) mais devagar que isto
  tempo_base_s: 20      # folga fixa para acelerar, frear e assentar
  fator_tempo: 2.5      # multiplica o tempo ideal (distância ÷ velocidade, até 2 m/s)
```
- A `chegada` vale para o voo inteiro. Outra tolerância num movimento pede um bloco seu
  (`como_criar_um_bloco.md`, "Outra tolerância de chegada").
- Tempo para chegar = `tempo_base_s + fator_tempo × distância ÷ velocidade`. Passou disso, vale o
  `em_falha` da rotina. A `duracao_max_s` da rotina continua valendo por cima.
- Tolerância apertada demais pode nunca ser atingida (ruído do GPS, vento); frouxa demais faz a
  rotina seguir antes da hora.
- A precisão real é a do seu GPS: um GPS comum erra metros.
- Se o VillaNav cair no meio do movimento, o ArduPilot leva o drone até o último ponto enviado.

## Cores
`drone.procurar_cor("vermelho")` conhece `vermelho`, `verde`, `azul` e `amarelo`. **São um ponto de
partida:** o que a câmera vê depende dela e da luz. No perfil você troca uma cor ou cria outra:
```yaml
cores:                              # faixas [[h, s, v] mínimo, [h, s, v] máximo]
  laranja: [[[11, 150, 100], [19, 255, 255]]]
  vermelho: [[[0, 150, 80], [8, 255, 255]], [[172, 150, 80], [179, 255, 255]]]
```
`h` (matiz) vai de 0 a 179; `s` (saturação) e `v` (brilho), de 0 a 255. Teste no chão antes.

## Classes do `bench`
A é a melhor.

| Classe | A placa dá conta de | Critério (95% das medidas) |
|---|---|---|
| A | movimento, visão clássica e detecção neural quase em tempo real | modelo até 100 ms |
| B | movimento, visão clássica e detecção neural lenta | modelo até 1000 ms (cerca de 1 imagem por segundo) |
| C | movimento e visão clássica (ArUco, cor) | ArUco em 640×480 até 100 ms (cerca de 10 imagens por segundo) |
| D | só movimento | sem OpenCV, ou ArUco acima de 100 ms |

São **indicativas**: números redondos escolhidos para orientar, nunca conferidos numa placa. O que
vale é o tempo medido com o seu modelo (`--modelo`) contra o que a sua missão precisa.

O mapeamento não entra nas classes: depende da câmera e da gravação das fotos, não da visão. Como
conferir: `modo_captura.md`, "A placa e a câmera dão conta".

## Fotos georreferenciadas
`drone.capturar_foto()` fotografa na resolução total da câmera e devolve o caminho da foto;
`drone.levantamento(...)` cobre uma área parando para fotografar. Cada foto recebe a posição e a
atitude do drone no instante da imagem, interpoladas a partir da telemetria com o relógio do
computador de bordo alinhado ao da Pixhawk:
- no EXIF do JPEG: latitude, longitude, altitude (estimada, acima do nível do mar) e direção;
- em `geo.txt`: uma linha por foto no formato do OpenDroneMap (`imagem lon lat alt yaw pitch roll`);
- em `fotos.jsonl`: a mesma informação, mais a altura acima do ponto de decolagem.

As fotos ficam em `runs/<data>_<nome>/fotos/`. Informe em `camera.atraso_s` o atraso da sua câmera.
O modo captura grava no mesmo formato (`modo_captura.md`). Até o momento, o formato de saída é o
do OpenDroneMap; a importação nele ainda não foi testada.

## Centralizar no alvo
`drone.centralizar(alvo, velocidade_max_ms=0.4, ganho=2.0, tolerancia=0.08)`, com a câmera para
baixo. O erro vai de 0 (alvo no meio) a 1 (alvo na borda); a velocidade é
`velocidade_max_ms × ganho × erro`, nunca acima de `velocidade_max_ms`. Ajuste `ganho` ao seu
drone: se ele passa do alvo e volta, diminua; se demora a chegar, aumente.

## Confirmação
Depois do preflight, responda `s` a cada grupo (GPS, bateria, failsafes, rádio, rotina) e, na
pergunta final, `v`. ENTER significa não. A confirmação vale 60 s; o preflight é relido antes de
armar. Há uma decolagem por execução: o VillaNav nunca rearma. Por isso a rotina deve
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
| `battery.min_cell_flight_v` | abaixo disso, em voo, o VillaNav age | 3.5 (não calibrado) |
| `battery.min_remaining_flight_pct` | idem, carga restante | 25 (não calibrado) |
| `failsafes.<bateria\|radio\|gcs\|geofence>` | `false` transforma bloqueio em aviso | `true` |
| `permitir.armamento_sem_checagens` | aceita voar com checagens de armamento do ArduPilot desativadas (por sua conta; pede confirmação à parte) | `false` |
| `ajustes_vigilancia.folga_altura_m`, `folga_distancia_m` | folga além dos limites da rotina antes de agir | 1.5, 3 |
| `ajustes_vigilancia.bateria_s`, `gps_s`, `geofence_s`, `temperatura_s` | quanto a condição precisa durar | 5, 3, 0.5, 10 |
| `vigilancia.<condição>` | `pousar`, `rtl` ou `pairar` | ver `docs/seguranca.md` |
| `board.max_temp_c` | temperatura máxima do computador de bordo | 80 |
| `chegada` | tolerâncias e tempo dos movimentos (acima) | 0,7 m; 0,6 m; 0,4 m/s; 20 s; 2,5 |
| `rtl.tempo_limite_s` | quanto o bloco `rtl` espera voltar e pousar (10 a 1800); a `duracao_max_s` da rotina continua valendo | 230 |
| `cores` | faixas HSV próprias (ver Cores) | as quatro padrão |
| `camera.fonte` | arquivo, pasta, vídeo, índice USB ou `nome:argumento` de um plugin, como `picamera2` (caminho relativo à pasta do perfil) | sem câmera |
| `camera.hfov_graus` | campo de visão horizontal (necessário no `levantamento`) | nenhum |
| `camera.rotacao_graus` | giro da câmera, horário visto de cima; 90 = topo da imagem para a direita do drone (`centralizar`) | 0 |
| `camera.atraso_s` | atraso da câmera, para georreferenciar | 0 |
| `gpio.reles`, `gpio.servos` | saídas nos pinos do computador de bordo (acima) | nenhuma |

Chave desconhecida em qualquer seção recusa o perfil.

## Registro de cada voo
Em `runs/<data>_<nome>/`: `events.jsonl` (rotina e perfil usados, preflight, comandos, modos,
mensagens), `telemetry.jsonl` (posição, velocidade, bateria e GPS, 2 vezes por segundo) e
`mission.log`.
