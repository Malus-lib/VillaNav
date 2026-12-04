# Como criar um bloco

Um bloco é uma ação que a rotina chama como `drone.<nome>(...)`. Você cria um arquivo `.py` numa
pasta de plugins; o núcleo do VillaNav não muda. Visão geral de todos os tipos de plugin:
`plugins.md`.

**Atenção:** plugin é código Python com acesso total ao computador de bordo. Só use o que você confia.

## Onde colocar
- pasta `plugins/` do diretório de onde você roda o `villanav` (carregada sozinha);
- outra pasta, com `--plugins CAMINHO`;
- um pacote instalado, com entry point no grupo `villanav.blocks`.

## O mínimo
```python
from dataclasses import dataclass
from villanav.blocks.base import Block, BlockError, register

@dataclass
class SubirParams:
    metros: float = 1.0

@register
class Subir(Block):
    name = "subir"              # drone.subir(metros=2)
    Params = SubirParams
    timeout_s = 30.0            # passou disso, o supervisor aborta a rotina

    def run(self, p, ctx):
        t = ctx.vehicle.telemetry()
        if t.lat is None or t.alt_rel is None:
            raise BlockError("sem posicao")       # a rotina falha e vale o em_falha
        alvo = t.alt_rel + p.metros
        ctx.vehicle.goto(t.lat, t.lon, alvo)        # os limites da rotina são conferidos aqui
        ctx.wait_for(lambda t: abs(t.alt_rel - alvo) < 0.5, 25, "subir")
```
Exemplo completo e testado: `plugins/exemplos/panorama.py`.

## O contrato
| Item | Para quê |
|---|---|
| `name` | nome do método em `drone` (único; não começa com `_`) |
| `Params` | `dataclass` com os parâmetros; ponha a unidade no nome (`_m`, `_s`, `_ms`) |
| `requires` | capacidades que a rotina precisa declarar em `exige` (ex.: `{"camera"}`) |
| `timeout_s` ou `timeout(p)` | tempo limite |
| `plan(p, ctx)` | previsão sem conectar (opcional) |
| `run(p, ctx)` | a ação; devolva o que a rotina precisar |
| `cancel(ctx)` | parar o veículo (opcional) |

## O que o `ctx` oferece
Como as peças se encaixam (processo da missão, supervisor, o que acontece quando um bloco falha):
`como_funciona.md`. Código: `villanav/core/context.py`.

### Comandar: `ctx.vehicle`
| Chamada | Faz | Saiba |
|---|---|---|
| `telemetry()` | uma fotografia da telemetria (abaixo) | não espera; cada chamada lê o valor mais recente |
| `goto(lat, lon, alt_m)` | envia um alvo de posição; `alt_m` em metros acima do ponto de decolagem | volta **na hora**, sem esperar chegar. O nariz fica na proa de `heading()`. Uma nova chamada substitui o alvo anterior. Alvo de posição não precisa ser reenviado. Cada chamada confere os limites e grava uma linha `goto` no `events.jsonl` |
| `velocity(frente, direita, baixo, yaw_rate_deg=0)` | velocidade em m/s no referencial do drone | reenviar a cada menos de 1 s. Recusa velocidade acima do limite e empurrar o drone para fora da altura ou da distância da rotina |
| `set_yaw(graus, relative=True, clockwise=True)` | gira o nariz | com `relative=False`, `graus` é a proa absoluta (0 = norte) |
| `set_speed(ms)` | velocidade de deslocamento dos próximos `goto` | até `velocidade_max_ms` da rotina |
| `hold()` | para no lugar | |
| `land()`, `rtl()` | LAND e RTL | |
| `takeoff(alt_m)` | arma e decola | uma vez por execução; prefira o bloco `decolar` |
| `heading()` | a proa que movimentos e giros usam como base | ver "Memória de proa e de alvo" |
| `start_point()` | `(lat, lon, alt)` de onde um movimento relativo parte | idem |
| `check_target(lat, lon, alt_m)`, `check_speed(ms)` | levantam `LimitExceeded` se passar dos limites, sem enviar nada | para conferir uma sequência antes de começar |
| `limits` | os `Limites` da rotina | `altura_max_m`, `distancia_max_m`, `velocidade_max_ms`, `duracao_max_s` |
| `home` | `(lat, lon)` do ponto de decolagem | `None` antes de decolar |
| `offset_from_home(lat, lon)` | `(norte, leste)` em metros desde o ponto de decolagem | sem argumentos, da posição atual |

A altura mínima de qualquer alvo é 0,8 m: abaixo disso, use `land()`. Não há acesso a armar,
desarmar, parâmetros nem à conexão MAVLink.

### Esperar, registrar e outros recursos
- `ctx.sleep(s)`;
- `ctx.wait_for(condicao, tempo_limite_s, descricao)`: `condicao` recebe a telemetria e é
  conferida a cada 0,1 s; tempo esgotado levanta `BlockError`;
- `ctx.check()` levanta se a rotina foi abortada ou o piloto assumiu: chame em laços próprios.
  `ctx.cancelled` diz o mesmo sem levantar;
- `ctx.allow(segundos)`: mais prazo para o bloco atual (ver "O prazo de cada bloco" em
  `como_funciona.md`);
- `ctx.arrival`: a `chegada` do perfil (`raio_m`, `altura_m`, `velocidade_ms`, `tempo_base_s`,
  `fator_tempo`). Vale para o voo inteiro; **leia, não altere**;
- `ctx.log.event("mensagem")` aparece no acompanhamento; `ctx.log.write("tipo", campo=valor)`
  só grava no `events.jsonl`;
- `ctx.services`: câmera, detector, sensores, `gpio`, conforme o `exige` da rotina.

### Telemetria
`ctx.vehicle.telemetry()` devolve um objeto com estes campos. **`None` significa nunca recebido ou
sem atualização há mais de 2,5 s**: confira antes de fazer contas.

| Campo | Unidade | Atualização |
|---|---|---|
| `lat`, `lon` | graus | 10 vezes por segundo |
| `alt_rel` | m acima do ponto de decolagem | 10 vezes por segundo |
| `vn`, `ve`, `vd` | m/s para norte, leste e **baixo** | 10 vezes por segundo |
| `heading` | proa, 0 a 360 graus (0 = norte) | 10 vezes por segundo |
| `roll`, `pitch`, `yaw` | graus | 10 vezes por segundo |
| `mode`, `armed` | texto (`"GUIDED"`), verdadeiro ou falso | a cada mensagem de heartbeat |
| `fix_type`, `satellites`, `hdop` | do GPS | 2 vezes por segundo |
| `voltage`, `current`, `remaining_pct` | V, A, % | 2 vezes por segundo |
| `landed_state` | no chão, no ar, decolando, pousando (números do MAVLink) | 4 vezes por segundo |

Estas são as taxas pedidas à Pixhawk; a que chega depende do enlace. O `telemetry.jsonl` do
registro do voo grava só 2 leituras por segundo. Código: `villanav/flight/pymavlink_adapter.py`.

### Coordenadas: `villanav.geo`
| Função | Devolve |
|---|---|
| `offset_latlon(lat, lon, norte_m, leste_m)` | `(lat, lon)` do ponto deslocado |
| `north_east_m(lat0, lon0, lat, lon)` | `(norte, leste)` em metros de um ponto a outro |
| `distance_m(lat0, lon0, lat, lon)` | distância horizontal em metros |
| `body_to_north_east(frente, direita, proa_graus)` | `(norte, leste)` de um deslocamento no referencial do drone |
| `wrap_deg(graus)` | o mesmo ângulo entre -180 e 180 |

São aproximações planas, boas para poucas centenas de metros.

## Os blocos de movimento por dentro
Estes blocos são um ponto de partida: atendem bem o caso geral e mostram como comandar o veículo,
mas não foram ajustados para nenhuma missão específica. **Fique à vontade para** mudá-los, ou
escrever os seus, conforme o que a sua missão exige. **O simulador está aí para você testar sem
medo.**

Código: `villanav/blocks/movement.py` e, para `centralizar`, `villanav/blocks/vision.py`. Use-os
como exemplo.

| Bloco | Envia | Termina quando | Tempo limite |
|---|---|---|---|
| `decolar` | modo GUIDED, arma e decola | altura a no máximo 0,4 m abaixo da pedida (ou 8 % dela, o que for maior), subindo ou descendo a menos de 0,25 m/s | 40 s + 2 s por metro |
| `mover` | **um** alvo (`goto`), calculado a partir de `start_point()` e `heading()` | a `chegada` do perfil é atendida (distância, altura e velocidade) | pela distância e pela `chegada` (ver `uso.md`) |
| `ir_para_gps` | **um** alvo na coordenada pedida | idem | idem |
| `levantamento` | um alvo por ponto de foto, com a mesma espera | idem, a cada ponto | idem, a cada ponto |
| `girar` | giro relativo à proa lida, somando o que faltou do giro anterior | proa a menos de 5° da pedida | 25 s |
| `centralizar` | velocidade, a cada 0,1 s, proporcional ao erro na imagem | alvo dentro da tolerância em 5 imagens seguidas | `tempo_limite_s` |
| `esperar` | nada | passa o tempo pedido | o tempo pedido + 5 s |
| `pairar` | velocidade zero | 1 s depois | 60 s |
| `pousar` | LAND | desarmado e no chão | 140 s |
| `rtl` | RTL | desarmado e no chão | `rtl.tempo_limite_s` do perfil |

Quem acelera, freia e segura a posição é o ArduPilot. O `mover` não acompanha o caminho: ele envia
o destino e confere a chegada. Por isso o drone pode passar um pouco do ponto ao frear, e o bloco
seguinte pode começar antes de ele assentar. No SITL, um quadrado de 5 m fica a cerca de 0,2 m do
desenhado.

### Memória de proa e de alvo
A fachada guarda a última **proa pedida** e o último **alvo enviado**. `heading()` e
`start_point()` devolvem esses valores enquanto o drone estiver perto deles (15° e 2 m na
horizontal, 1,5 m na altura); longe disso, devolvem a leitura atual. É assim que a sobra de um
giro ou de uma chegada não se soma ao movimento seguinte.

| Chamada | Proa pedida | Último alvo |
|---|---|---|
| `goto` (`mover`, `ir_para_gps`, `levantamento` e **o seu bloco**) | grava a proa usada | grava o alvo |
| `set_yaw` (`girar`) | grava a proa pedida | mantém |
| `velocity` (`centralizar`) | apaga, se houver giro (`yaw_rate_deg`) | apaga |
| `hold` (`pairar`) | mantém | apaga |
| `takeoff`, `land`, `rtl` | apaga | apaga |

Um bloco seu que chama `goto` muda de onde o próximo `mover` parte.

### Outra tolerância de chegada
A `chegada` do perfil vale para o voo inteiro e é a que os blocos do núcleo usam. Para outra
tolerância num movimento, ou outro critério de "chegou", escreva um bloco seu com a sua condição
em `ctx.wait_for`. A tolerância pode ser um parâmetro do bloco. Dê prazo ao bloco (`timeout(p)`
ou `ctx.allow`).

A função `_goto_and_wait` de `movement.py` é interna (nome começado por `_`) e pode mudar entre
versões: copie o que precisar em vez de importá-la. O `--simular` chega na hora e não serve para
ajustar tolerâncias; ajuste no SITL e, depois, no drone, onde o GPS tem ruído.

## Câmera e detector num bloco seu
Código: `villanav/vision/services.py` e `villanav/blocks/vision.py`.
- `ctx.services["camera"]`, com `exige={"camera"}` na rotina:
  - `read("video")` devolve um quadro com `image` (BGR do OpenCV, até 640 px de largura), `t`
    (instante da captura, em `time.monotonic()`) e `index`; `read("foto")`, na resolução total;
  - `take()` fotografa, grava a posição e a atitude do instante e devolve `(caminho, pose)`;
  - `rotation_deg` e `hfov_deg`: `camera.rotacao_graus` e `camera.hfov_graus` do perfil.
- `ctx.services["detector"]`, com `exige={"detector"}`: um dicionário com um detector por modelo
  declarado em `ROTINA.modelos`. `infer(imagem)` devolve detecções com `cls`, `confidence`, `box`
  (`x1, y1, x2, y2` em pixels) e `size`, mais `center` e `offset` (de -1 a 1 a partir do meio da
  imagem, `dy` para baixo).
- Os blocos `procurar_*` devolvem um alvo: uma detecção com `find(imagem)`, que procura de novo o
  mesmo tipo de alvo numa imagem nova.
- `image_to_body(dx, dy, rotacao_graus)` (`villanav/blocks/vision.py`) converte o `offset` em
  `(frente, direita)` do drone, com a câmera para baixo.
- No `--simular`, câmera e detector não são reais: trate `ctx.services.get("simulacao")`, como
  fazem os blocos de visão.

## Regras para o bloco se comportar
- Use `ctx.sleep` e `ctx.wait_for`, nunca `time.sleep` em laços longos: assim o cancelamento
  funciona. Mesmo um bloco travado não impede o LAND, mas ele continuará ocupando o processo.
- Comando de **velocidade** precisa ser reenviado a cada menos de 1 s; sem reenvio o drone para
  em cerca de 3 s (`GUID_TIMEOUT`). Alvo de **posição** não tem esse limite.
- Não capture `BaseException`: é assim que a abortagem chega à sua função.

## Testar sem voar
    villanav run minha_rotina.py --perfil perfil.yaml --plugins minha_pasta --simular
Depois, no SITL. Nunca teste um bloco novo direto no veículo.

## A sua câmera
O núcleo abre arquivos e câmeras USB (`fonte: 0`). Qualquer outra entra por registro, sem
alterar o núcleo:
```python
from villanav.camera.sources import register_camera

@register_camera("minha")             # no perfil: camera: {fonte: "minha:argumento"}
class Minha:
    def __init__(self, argumento):    # texto depois de ":", ou None
        ...                           # abrir o dispositivo
    def read(self):                   # imagem BGR (matriz NumPy) mais nova, ou None se falhou
        ...
    def close(self):
        ...
```
O VillaNav lê numa thread própria, entrega sempre o quadro mais recente, trata câmera parada há
2 s como falha e não deixa dois modos usarem a mesma fonte. Se `read()` travar para sempre, a
falha é detectada, mas a thread só termina com o processo.

Exemplos: `plugins/exemplos/camera_de_teste.py` (gera imagens, sem hardware) e
`camera_picamera2.py` (CSI do Raspberry Pi). Vale em
`run`, `captura` e `bench` (`--camera minha:argumento`), com `--plugins PASTA`.

## Sensores no computador de bordo
Herde de `villanav.sensors.Sensor`, implemente `measure()` (e `start`/`stop`) e chame
`register_sensor("nome", Classe)`. A rotina declara `exige={"nome"}` e o bloco lê com
`ctx.services["nome"].read()`. Exemplo: `plugins/exemplos/sensor_temperatura.py`.

**Sensores do computador de bordo não são críticos para o voo**: latência alta e sem garantia de
tempo real. Nunca os use para estabilizar ou proteger o veículo; sensores críticos vão na
Pixhawk. Só o exemplo de temperatura foi testado; nenhum sensor I²C, SPI, UART ou USB.
