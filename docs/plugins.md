# Adaptar e construir: o guia de plugins

Comece por aqui. Tudo abaixo se faz **sem alterar o núcleo do VillaNav**. Cada exemplo deste
guia é executado por `tests/test_guia_plugins.py`, com peças falsas no lugar do hardware.

**Atenção:** plugin é código Python com acesso total ao computador de bordo. Só use o que você confia.

Como o VillaNav funciona por dentro (processo da missão, supervisor, limites, o que acontece
quando um bloco falha): `como_funciona.md`.

## O que você quer fazer?
| Quero | Faça | Detalhe |
|---|---|---|
| juntar blocos que já existem | uma função na própria rotina | abaixo |
| variar um bloco do núcleo | um bloco novo que herda dele | abaixo |
| uma ação nova (`drone.algo()`) | um **bloco** | `como_criar_um_bloco.md` |
| usar outra câmera | um **registro de câmera** | abaixo |
| ler um sensor | um **sensor** | abaixo |
| usar outro modelo de visão | um **adaptador de detector** | `modelos_proprios.md` |
| acionar relé ou servo com a biblioteca da sua placa | um **driver de saída** | abaixo |
| oferecer outro recurso (rádio, banco de dados...) | uma **capacidade** | abaixo |

## Onde o VillaNav procura plugins
- na pasta `plugins/` do diretório de onde você o executa (carregada sozinha);
- na pasta dada em `--plugins CAMINHO` (`check`, `run`, `captura`, `bench`, `list`);
- em pacotes instalados, pelo entry point `villanav.blocks`.

`villanav list --plugins PASTA` mostra os blocos carregados.

## Adaptar o que já existe
O jeito mais simples é uma função na rotina:
<!-- teste: funcao -->
```python
from villanav.core.routine import Limites, Rotina

ROTINA = Rotina("quadrados", Limites(altura_max_m=8, distancia_max_m=20,
                                     velocidade_max_ms=2, duracao_max_s=300))

def quadrado(drone, lado_m):
    for _ in range(4):
        drone.mover(frente_m=lado_m)
        drone.girar(direita_graus=90)

def executar(drone):
    drone.decolar(altura_m=4)
    quadrado(drone, 3)
    quadrado(drone, 6)
    drone.pousar()
```

Para mudar o comportamento de um bloco, herde dele e **dê outro nome** (o nome do original não
pode ser reaproveitado):
<!-- teste: variacao -->
```python
from villanav.blocks.base import register
from villanav.blocks.movement import Move

@register
class MoverDevagar(Move):
    name = "mover_devagar"                  # drone.mover_devagar(frente_m=2)

    def run(self, p, ctx):
        if p.velocidade_ms is None:
            p.velocidade_ms = 0.3
        super().run(p, ctx)
```
Os blocos do núcleo podem mudar entre versões: uma variação por herança precisa ser testada de
novo quando você atualizar.

## Um bloco novo
<!-- teste: bloco -->
```python
from dataclasses import dataclass
from villanav.blocks.base import Block, register

@dataclass
class AvisarParams:
    texto: str

@register
class Avisar(Block):
    name = "avisar"                         # drone.avisar("cheguei")
    Params = AvisarParams
    timeout_s = 5.0

    def run(self, p, ctx):
        ctx.log.event(f"aviso: {p.texto}")
```
O contrato completo, como comandar o veículo e como os blocos de movimento funcionam por
dentro: `como_criar_um_bloco.md`.

## Uma câmera
<!-- teste: camera -->
```python
from villanav.camera.sources import register_camera

@register_camera("cinza")                   # no perfil: camera: {fonte: "cinza:640"}
class Cinza:
    def __init__(self, argumento):          # texto depois de ":", ou None
        self.largura = int(argumento or 640)

    def read(self):                         # imagem BGR mais nova, ou None se falhou
        import numpy as np
        return np.full((480, self.largura, 3), 128, np.uint8)

    def close(self):
        pass
```
Exemplos: `plugins/exemplos/camera_de_teste.py` e `camera_picamera2.py` (CSI do Raspberry Pi).

## Um sensor
<!-- teste: sensor -->
```python
from villanav.blocks.base import Block, register
from villanav.sensors import Sensor, register_sensor

class Distancia(Sensor):
    def measure(self):
        return 1.5                          # troque pela leitura do seu sensor

register_sensor("distancia", Distancia)     # a rotina declara exige={"distancia"}

@register
class LerDistancia(Block):
    name = "ler_distancia"
    requires = frozenset({"distancia"})

    def run(self, p, ctx):
        return ctx.services["distancia"].read().value
```
**Sensores no computador de bordo não são críticos para o voo.**

## Um adaptador de detector
<!-- teste: detector -->
```python
from villanav.vision.detector import Detection, Detector
from villanav.vision.registry import register_detector

@register_detector(".meuformato")           # extensão ou nome do arquivo do modelo
class MeuDetector(Detector):
    def load(self, path, classes=None):
        self.classes = ["coisa"]
        faltam = set(classes or ()) - set(self.classes)
        if faltam:
            raise ValueError(f"o modelo nao tem as classes: {faltam}")

    def infer(self, image):
        altura, largura = image.shape[:2]
        return [Detection("coisa", 0.9, (0, 0, 10, 10), (largura, altura))]
```
Preparo da imagem e leitura da saída: `modelos_proprios.md`.

## Um driver de relé ou servo
O VillaNav **não traz biblioteca de GPIO**: você usa a que funciona na sua placa.
<!-- teste: driver -->
```python
from villanav.gpio import register_relay, register_servo, reject_unknown

@register_relay("meu_rele")
class MeuRele:
    def __init__(self, opcoes):             # as chaves do perfil; NAO toque no hardware aqui
        reject_unknown(opcoes, {"porta"})
        self.porta = opcoes["porta"]

    def check(self):                        # NAO acione nada; levante se nao der para usar
        return None                         # ou devolva um texto de aviso

    def set(self, ligado):
        print("rele", self.porta, ligado)   # troque pela sua biblioteca

    def close(self):
        pass

@register_servo("meu_servo")
class MeuServo:
    def __init__(self, opcoes):             # inclui "angulo_max_graus"
        reject_unknown(opcoes, {"porta", "angulo_max_graus"})
        self.porta = opcoes["porta"]

    def check(self):
        return None

    def set(self, angulo_graus):
        print("servo", self.porta, angulo_graus)

    def close(self):
        pass
```
No perfil, cada saída diz o driver; as outras chaves vão para ele:
<!-- teste: perfil_gpio -->
```yaml
gpio:
  reles:  {garra: {driver: meu_rele, porta: A, ao_terminar: desligado}}
  servos: {tampa: {driver: meu_servo, porta: B, angulo_max_graus: 180}}
```
Na rotina: `exige={"gpio"}`, `drone.rele("garra", ligado=True)`,
`drone.servo("tampa", angulo_graus=90)`.

Sugestões prontas, todas **nunca testadas numa placa**, no mesmo nível (escolha, adapte ou
escreva a sua):

| Arquivo | Drivers | Para |
|---|---|---|
| `plugins/exemplos/saida_gpiozero.py` | `gpiozero` (relé e servo) | Raspberry Pi |
| `plugins/exemplos/saida_kernel.py` | `gpiod` (relé), `pwm_kernel` (servo) | Linux com `gpiochip` e PWM habilitado |

O VillaNav garante que **ele** só aciona quando a rotina manda ou no estado final que você
pediu. Que o `check` do seu driver não mexa em nada é responsabilidade do driver.

## Uma capacidade nova
Uma capacidade é um recurso que a rotina declara em `exige`. O VillaNav o monta antes do voo,
pode reprová-lo no `check` da missão e o fecha no fim.
<!-- teste: capacidade -->
```python
from villanav.blocks.base import Block, register
from villanav.core.capabilities import capability

class Contador:
    def __init__(self):
        self.valor = 0

    def close(self):                        # chamado no fim da missao
        pass

@capability("contador")                     # a rotina declara exige={"contador"}
def criar(profile, header, log, run_dir):
    contador = Contador()

    def checar(relatorio):                  # pode ser None
        relatorio.add("Capacidades", "contador", True, "pronto")

    return contador, checar

@register
class Contar(Block):
    name = "contar"
    requires = frozenset({"contador"})

    def run(self, p, ctx):
        ctx.services["contador"].valor += 1
        return ctx.services["contador"].valor
```
No `--simular`, os serviços são falsos (`ctx.services["simulacao"]` existe): trate esse caso no
bloco, como faz `plugins/exemplos/sensor_temperatura.py`.

## Distribuir como pacote
Um módulo que registra blocos, câmeras ou drivers vira pacote instalável com um entry point:
<!-- teste: pacote -->
```toml
[project]
name = "meu-pacote-villanav"
version = "0.1.0"

[project.entry-points."villanav.blocks"]
meu = "meu_pacote"
```
Depois de `pip install`, o VillaNav importa `meu_pacote` sozinho.

## Antes de voar
1. `villanav run rotina.py --perfil perfil.yaml --plugins PASTA --simular`;
2. no SITL;
3. se envolver hardware, no chão e sem hélices.
