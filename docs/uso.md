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

## Mover e girar
A direção está no nome e os valores são **sempre positivos**:

| Comando | O drone |
|---|---|
| `drone.mover(frente_m=2)` / `mover(tras_m=2)` | anda 2 m para a frente / para trás |
| `drone.mover(direita_m=2)` / `mover(esquerda_m=2)` | anda 2 m de lado |
| `drone.mover(cima_m=1)` / `mover(baixo_m=1)` | sobe / desce 1 m |
| `drone.girar(direita_graus=90)` / `girar(esquerda_graus=90)` | gira o nariz (até 180) |
| `drone.ir_para_gps(lat, lon, altura_m=5)` | vai a uma coordenada |

- "Frente" é a frente da Pixhawk. Cada `mover` parte de onde o drone está.
- **O nariz só muda com `girar`** (e no `rtl`, que segue o ajuste do ArduPilot).
- Um valor negativo, ou duas direções opostas juntas, é recusado; o `--simular` mostra antes do voo.
- Pode combinar direções: `mover(frente_m=3, direita_m=2)` vai em linha reta, na diagonal.
- O drone ainda depende de bússola (ou outra fonte de proa) calibrada e de GPS.

## Relé e servo nos pinos do computador de bordo (EXPERIMENTAL)
**Nunca testado numa placa.** Não faça carga ou segurança depender disto antes de testar na sua.
O `check` pode dizer "disponível" e o canal falhar no voo (reservado por um driver do sistema), e
um canal em uso por **outro programa** é sobrescrito (o `check` avisa quando o canal já está em
uso; depois de uma missão sua, esse aviso é esperado).

```yaml
gpio:                                   # no perfil
  reles:  {garra: {chip: /dev/gpiochip0, linha: 17, ativo_baixo: false}}
  servos: {tampa: {pwmchip: 0, canal: 0, pulso_min_us: 1000, pulso_max_us: 2000,
                   angulo_max_graus: 180}}
```
```python
# no cabecalho: exige={"gpio"}
drone.rele("garra", ligado=True)
drone.servo("tampa", angulo_graus=90)
```
- Relé usa `gpiod` (`pip install villanav[gpio]`); `linha` é o número da linha no `gpiochip`, que
  **não** é o número do pino no conector. Servo usa o PWM de hardware (`/sys/class/pwm`), que você
  habilita na placa. Permissões e ajustes do sistema são seus.
- O `check` só confere se a saída existe, tem permissão e está livre: **não aciona nada**.
- O VillaNav aciona quando a rotina manda. Opcionalmente, o perfil diz o estado final de cada saída
  (`ao_terminar: ligado` ou `desligado` no relé; `ao_terminar_graus: 0` no servo), aplicado **só
  quando a rotina conclui**. **Ao abortar, falhar ou o piloto assumir, não mexe em nada.**
- Ao fim da missão o relé é liberado, então **o estado dele depois disso depende da placa**,
  mesmo com `ao_terminar`. O PWM do servo continua ligado no último ângulo.
- A alimentação de relés e servos é por sua conta; pinos da placa
  só fornecem sinal.

### Testar no chão antes de depender
**Sem hélices.** A rotina abaixo não decola nem arma; ela passa pelo mesmo `check` e pela mesma
confirmação de um voo.
```python
from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(nome="teste_saidas", limites=Limites(2, 2, 1, 60), exige={"gpio"})

def executar(drone):
    drone.servo("tampa", angulo_graus=0)
    drone.rele("garra", ligado=True)
    drone.esperar(segundos=3)
    drone.servo("tampa", angulo_graus=90)
    drone.rele("garra", ligado=False)
```
Confira: o relé e o servo se mexem como esperado; o que acontece com eles quando o programa
termina e quando você aperta `Ctrl+C`; se o servo treme.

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
| `permitir.armamento_sem_checagens` | aceita voar com checagens de armamento do ArduPilot desativadas (por sua conta; pede confirmação à parte) | `false` |
| `ajustes_vigilancia.folga_altura_m`, `folga_distancia_m` | folga além dos limites da rotina antes de agir | 1.5, 3 |
| `ajustes_vigilancia.bateria_s`, `gps_s`, `geofence_s`, `temperatura_s` | quanto a condição precisa durar | 5, 3, 0.5, 10 |
| `vigilancia.<condição>` | `pousar`, `rtl` ou `pairar` | ver `docs/seguranca.md` |
| `board.max_temp_c` | temperatura máxima do computador de bordo | 80 |
| `camera.fonte` | arquivo, pasta, vídeo, índice USB, `picamera2` ou `nome:argumento` de um plugin (caminho relativo à pasta do perfil) | sem câmera |
| `camera.hfov_graus` | campo de visão horizontal (necessário no `levantamento`) | nenhum |
| `camera.rotacao_graus` | giro da câmera, horário visto de cima; 90 = topo da imagem para a direita do drone (`centralizar`) | 0 |
| `camera.atraso_s` | atraso da câmera, para georreferenciar | 0 |
| `gpio.reles`, `gpio.servos` | saídas nos pinos do computador de bordo (acima) | nenhuma |

Chave desconhecida em qualquer seção **recusa o perfil**.

## Registro de cada voo
Em `runs/<data>_<nome>/`: `events.jsonl` (rotina e perfil usados, preflight, comandos, modos,
mensagens), `telemetry.jsonl` (posição, velocidade, bateria e GPS, 2 vezes por segundo) e
`mission.log`.
