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
from villanav.blocks.base import Block, register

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
- `ctx.vehicle` (o `goto` mantém o nariz onde está; só `set_yaw` o muda): `telemetry()`, `goto(lat, lon, alt)`, `velocity(frente, direita, baixo,
  yaw_rate_deg)`, `set_yaw(...)`, `set_speed(ms)`, `hold()`, `land()`, `rtl()`, `takeoff(alt)`;
- `ctx.sleep(s)` e `ctx.wait_for(condicao, tempo_limite_s, descricao)`;
- `ctx.log.event("mensagem")`: aparece no acompanhamento;
- `ctx.services`: câmera, detector etc.

Não há acesso a armar, desarmar, parâmetros nem à conexão MAVLink.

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
