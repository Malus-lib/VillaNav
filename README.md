# VillaNav

**Tudo o que envolve uma missão autônoma com ArduPilot.**

VillaNav é um orquestrador de missões autônomas para multirrotores ArduPilot. No computador de
bordo, ele rege a missão, a visão, as câmeras e os sensores a partir de uma única rotina em
Python, com preflight validado pelo operador antes de cada decolagem. No mapeamento, as fotos saem
georreferenciadas com a posição e a atitude do drone no instante exato da imagem.

O voo continua sendo do ArduPilot; o VillaNav diz a ele o que fazer em cada etapa da missão. As rotinas são arquivos Python curtos, que se leem quase como um roteiro: decolar, mover, girar, pousar. Por trás de cada linha dessas está a pymavlink.

E a missão não fica presa ao que o ArduPilot e a pymavlink já sabem fazer. Centralizar o drone sobre um alvo visto pela câmera, por exemplo, não vem pronto em nenhum dos dois, mas no VillaNav é um bloco como os outros. Do mesmo jeito, você pode escrever a sua própria ação num arquivo separado e chamá-la na rotina, sem mudar o VillaNav.

O nome homenageia o compositor e maestro Heitor Villa-Lobos.

> **Testado somente em simulação (ArduPilot SITL).** Nada foi testado em hardware ainda.

## O que você encontra ao baixar
Depois do `git clone` (e da limpeza sugerida logo abaixo) no computador de bordo:

```text
villanav/
├── rotinas/              rotinas de exemplo: comece por quadrado.py
├── profiles/vehicles/    perfis de veículo (YAML): copie exemplo.yaml para o seu drone
├── plugins/exemplos/     blocos, câmeras, drivers de relé e servo e adaptadores de modelo
├── docs/                 manuais: uso, segurança, como funciona, plugins, TUI, captura, instalação
├── villanav/             o programa
│   ├── blocks/           os blocos da rotina: decolar, mover, girar, procurar, capturar_foto...
│   ├── flight/           comunicação com a Pixhawk por MAVLink (pymavlink)
│   ├── safety/           perfil, preflight, confirmação do operador e vigilância em voo
│   ├── core/             execução da missão, acompanhamento, Ctrl+C e registro do voo
│   ├── vision/           detectores, marcadores ArUco e cores
│   ├── camera/           câmeras: arquivo, USB e as registradas por plugin
│   ├── capture/          modo captura, para mapeamento
│   ├── geo/              coordenadas, EXIF das fotos e planejamento de levantamento
│   ├── gpio/             interface de relé e servo (o driver vem de um plugin)
│   ├── sensors/          interface de sensores do computador de bordo
│   ├── timesync/         alinhamento do relógio com o da Pixhawk
│   ├── bench/            benchmark do computador de bordo
│   └── tui/              interface de terminal, para usar por SSH
├── tools/                gerar imagens de teste e baixar modelos públicos
├── tests/                testes, com e sem o simulador
├── pyproject.toml        dependências e extras opcionais
├── LICENSE               AGPL-3.0
└── CITATION.cff          como citar
```

Criadas pelo uso, na mesma pasta: `.venv/` (ambiente Python), `runs/` (um registro por voo, com
eventos, telemetria e fotos), `profiles/boards/` (resultado do `bench`) e `modelos/` (modelos
de visão baixados).

## Uma rotina
A missão é um arquivo Python com duas partes:
- `ROTINA`: o nome e os limites que a missão não pode passar (altura, distância do ponto de
  decolagem, velocidade e duração). Um movimento fora deles é recusado antes de ser enviado,
  passar da duração aciona o `em_falha`, e os limites não podem passar dos tetos do perfil do
  drone. Aqui também se declara o que a missão
  usa (câmera, modelo de visão, sensores) e o que fazer se algo falhar (`em_falha`);
- `executar(drone)`: o que o drone faz, em ordem. Cada `drone.<bloco>()` só volta quando a ação
  termina, e entre um bloco e outro vale qualquer Python: `if`, laços, funções, contas.

```python
from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(
    nome="primeira",
    limites=Limites(altura_max_m=8, distancia_max_m=15, velocidade_max_ms=2, duracao_max_s=120),
    em_falha="pousar",      # pousar | rtl | pairar
)

def executar(drone):
    drone.decolar(altura_m=4)
    drone.mover(frente_m=5)
    drone.girar(direita_graus=90)
    drone.mover(frente_m=5)
    drone.pousar()
```
Antes de armar, o VillaNav confere o veículo e a rotina e mostra os valores lidos. O operador
confirma cada grupo com uma tecla, sem digitar números. Durante o voo, `Ctrl+C` manda pousar.

Outros exemplos em `rotinas/`: `condicao.py` escolhe o caminho pela tensão da bateria,
`marcador.py` procura um marcador ArUco e `com_modelo/onibus.py` usa um modelo de visão. Todos os
blocos e leituras estão em [docs/uso.md](docs/uso.md).

<table>
  <tr>
    <td width="55%"><img src="docs/img/tui_voo.png"
        alt="Tela de voo da interface de terminal durante o quadrado"></td>
    <td width="45%"><img src="docs/img/trajeto_quadrado.png"
        alt="Trajeto voado comparado ao quadrado pedido"></td>
  </tr>
  <tr>
    <td><sub>A interface de terminal (TUI) durante um voo do quadrado no simulador</sub></td>
    <td><sub>rotinas/quadrado.py no simulador: trajeto pela telemetria gravada e o quadrado pedido</sub></td>
  </tr>
</table>

## Feito para ser adaptado
O VillaNav é uma base, não uma solução fechada: cada parte foi pensada para ser trocada,
estendida ou reescrita conforme a sua missão. Os blocos de movimento mostram isso bem. Eles voam
o drone de verdade e dão conta de missões simples, mas existem principalmente para mostrar como
as peças se encaixam. Funcionam bem no caso geral, e por isso mesmo não são afinados para
nenhuma tarefa em particular. Se a sua missão pede mais precisão, outro jeito de chegar ao ponto
ou um comportamento que ninguém imaginou, escreva os seus blocos usando os do VillaNav como ponto
de partida. Abra o código, experimente no simulador e faça o VillaNav voar do jeito que precisar.

- [docs/plugins.md](docs/plugins.md): blocos, câmeras, sensores, modelos e drivers por plugin,
  sem alterar o núcleo;
- [docs/como_funciona.md](docs/como_funciona.md): como as peças funcionam por dentro;
- [docs/como_criar_um_bloco.md](docs/como_criar_um_bloco.md): escrever um bloco ou mudar um que
  já existe;
- [docs/modelos_proprios.md](docs/modelos_proprios.md): modelos de visão treinados por outras
  pessoas.

**Plugins e modelos são código com acesso ao sistema.**

## Desenvolvimento em equipe
Uma missão no VillaNav se divide em arquivos independentes, o que facilita o trabalho em equipe:
- a rotina (`.py`) descreve a missão e os limites dela;
- o perfil (YAML) descreve o drone: porta, limites, bateria, GPS e câmera;
- os plugins (`.py`) trazem blocos, câmeras, sensores e modelos próprios.

Cada pessoa pode cuidar de uma parte: uma escreve a rotina, outra o bloco de visão, outra ajusta o
perfil do drone. São arquivos de texto, que cabem num repositório Git e passam por revisão. Cada
uma ensaia a rotina sem drone, com `--simular`, ou no simulador. O registro de cada voo grava o
resumo (SHA-256) da rotina e do perfil usados, para saber depois exatamente o que voou.

## O que foi testado
> **Somente em simulação (ArduPilot SITL), com um quadricóptero simulado. Nada foi testado em
> hardware:** nem controladora, nem placa, nem câmera, nem relé ou servo. Valores de bateria, GPS,
> cores e limites nos exemplos não são recomendações.

## Antes de voar, leia
- O VillaNav **não substitui o piloto de segurança** com rádio, os failsafes do ArduPilot nem as
  regras locais. Missão autônoma exige piloto com o rádio ligado e pronto para assumir a qualquer momento.
- `Ctrl+C` manda o drone pousar (LAND).
- **Se o terminal fechar ou a conexão SSH cair, a missão continua.**
- Se o VillaNav cair, o drone pode seguir até o último alvo enviado antes de parar.
- Para assumir pela estação de solo, **troque o modo** antes.

Detalhes em [docs/seguranca.md](docs/seguranca.md).

## Requisitos
- ArduCopter numa Pixhawk ou controladora de voo compatível (somente multirrotores; PX4 não é suportado);
- computador de bordo com Linux, ligado à controladora de voo por serial;
- Python 3.10 ou 3.13 (as versões com suporte oficial).

## Instalação
```bash
git clone https://github.com/Malus-lib/VillaNav.git villanav && cd villanav
python3 -m venv .venv
.venv/bin/pip install -e .                  # so o nucleo
.venv/bin/pip install -e '.[visao]'         # opcional: cameras, ArUco, cor
.venv/bin/pip install -e '.[tui]'           # opcional: interface de terminal
```
Outros extras (ONNX, Ultralytics, drivers de exemplo) em [docs/instalacao.md](docs/instalacao.md).

### Liberar espaço no computador de bordo (opcional)
Depois de instalar, estas partes não são usadas para voar e podem ser apagadas:
```bash
rm -rf tests .github docs/img     # testes, automação do GitHub e imagens deste README
rm -rf .git                       # histórico do projeto
```
- Sem a pasta `.git`, o `git pull` deixa de funcionar. Seus arquivos continuam onde estão; para
  atualizar o VillaNav, baixe-o numa pasta nova e traga para ela as suas rotinas, perfis, plugins
  e a pasta `runs/`.
- Mantenha o resto: `villanav/` (o programa, instalado a partir desta pasta), `rotinas/`,
  `profiles/`, `plugins/`, `tools/`, `docs/` (os manuais e o serviço do modo captura),
  `pyproject.toml`, `README.md` e `LICENSE`.

## Começar sem drone
```bash
.venv/bin/villanav run rotinas/quadrado.py --perfil profiles/vehicles/sitl_quad.yaml --simular
```
O `--simular` percorre a rotina num drone simulado, sem física, e confere os limites. Para voar no simulador,
suba o ArduPilot SITL (ver [docs/instalacao.md](docs/instalacao.md)) e tire o `--simular`.

Cada drone tem um perfil em YAML (porta, limites, bateria, GPS): copie
`profiles/vehicles/exemplo.yaml`.

## Comandos
| Comando | O que faz |
|---|---|
| `villanav check` | confere o veículo e o que a rotina exige, sem armar |
| `villanav run` | preflight, confirmação do operador e voo |
| `villanav run --simular` | ensaio sem drone |
| `villanav acompanhar` | reconecta ao andamento da missão |
| `villanav captura` | fotografa durante uma missão AUTO feita na estação de solo |
| `villanav bench` | mede o que o computador de bordo aguenta (visão, modelo, câmera) e sugere aceleração |
| `villanav list` | lista os blocos |
| `villanav tui [PASTA]` | interface de terminal, para usar por SSH (extra `tui`) |

## Benchmark do computador de bordo
Antes de planejar uma missão com visão, `villanav bench` mostra o que a placa aguenta. Ele
identifica a placa e os aceleradores (NPU, GPU), mede CPU, ArUco, inferência de um modelo, câmera,
escrita em disco e a perda de desempenho com a placa quente. No fim, dá uma classe e sugere como
acelerar:

| Classe | A placa dá conta de |
|---|---|
| A | movimento, visão clássica e detecção neural quase em tempo real (cerca de 10 imagens por segundo) |
| B | movimento, visão clássica e detecção neural lenta (cerca de 1 imagem por segundo) |
| C | movimento e visão clássica (ArUco, cor) |
| D | só movimento |

```bash
villanav bench --modelo modelos/seu_modelo.onnx --camera 0
```
O relatório fica em `profiles/boards/`. As classes são indicativas: o que vale é o tempo medido com
o seu modelo contra o que a sua missão precisa. O mapeamento não entra nas classes (ver a seção
seguinte). O benchmark não prova que a placa é segura para voar.

## Mapeamento
Numa rotina, o VillaNav controla o voo e tem dois blocos de foto:
- `levantamento(largura_m, comprimento_m, altura_m)` cobre uma área retangular à frente e à direita
  do drone. Calcula as linhas e os pontos de foto a partir da altura, do campo de visão da câmera
  (`camera.hfov_graus` no perfil) e da sobreposição pedida, voa até cada ponto, para e fotografa;
- `capturar_foto()` tira uma foto onde o drone está, no momento em que a rotina a chama. Não planeja
  nem move o drone: a rotina decide onde e quando fotografar, para mapear ou para qualquer outro
  fim, como registrar o que a visão encontrou.

As fotos de uma rotina ficam em `runs/<data>_<nome>/fotos/`.

No modo captura, a missão é planejada e voada em AUTO pela estação de solo, e o VillaNav só
fotografa a cada disparo da missão ([docs/modo_captura.md](docs/modo_captura.md)).

Em todos os casos, cada foto é georreferenciada: recebe a posição e a atitude do drone no instante
exato em que foi feita. Para isso, o VillaNav alinha o relógio do computador de bordo ao da
Pixhawk, interpola a telemetria entre duas leituras e desconta o atraso da câmera
(`camera.atraso_s` no perfil). O resultado:
- latitude, longitude, altitude e direção no EXIF de cada JPEG;
- `geo.txt`, com a posição e a atitude de cada foto, no formato do OpenDroneMap;
- `fotos.jsonl`, com o mesmo conteúdo em JSON e a altura acima do ponto de decolagem.

As imagens que a visão analisa durante o voo (`procurar`, `centralizar`) não são gravadas nem
georreferenciadas.

Até o momento, o formato de saída é o do OpenDroneMap: a pasta das fotos já é um projeto dele.
Outros programas de fotogrametria costumam ler as coordenadas do EXIF. A importação no
OpenDroneMap ou em outros programas ainda não foi testada.

Antes de depender de uma placa para mapear, confira se ela e a câmera acompanham o ritmo dos
disparos; o benchmark não mede isso. Como fazer: "A placa e a câmera dão conta", em
[docs/modo_captura.md](docs/modo_captura.md).

No modo captura, o VillaNav avisa a estação de solo com mensagens de texto começadas por `VN`, que
chegam ao QGroundControl ou ao Mission Planner pela própria Pixhawk, sem instalar nada neles:
`VN captura pronta`, `VN fotos pedidas 120 salvas 120`, `VN ERRO: ...`. Quando o VillaNav controla
o voo, não envia nenhuma mensagem de texto. Conferido no simulador, por uma conexão de estação de
solo; a exibição no QGroundControl e no Mission Planner ainda não foi vista.

## Interface de terminal (TUI)
`villanav tui` mostra os mesmos passos em telas de 80 x 24: não é um segundo caminho para voar.
Em voo, **`Ctrl+C` manda LAND**; se a conexão cair, a missão continua.

| Tela | Teclas |
|---|---|
| Abertura | qualquer tecla continua · `Q` sair |
| Início | setas movem · `ENTER` escolhe · `P` preparar o voo · `T` treino sem voo · `M` mapeamento · `B` bench · `H` histórico · `Q` sair |
| Preparar o voo | setas · `S` marca ou desmarca o item aberto · `C` conferi todo o checklist · `R` ler de novo · `ESC` voltar |
| Confirmar | `V` arma e voa · qualquer outra tecla cancela |
| Voo | `Ctrl+C` pousar · setas rolam os eventos · `Q` só depois do fim |
| Treino sem voo | `H` hélices retiradas · `S` treinar · `A` câmera simulada · `K` testar o drone · `ESC` voltar |
| Mapeamento | `R` conferir de novo · `V` como instalar o início automático · `ESC` voltar |
| Bench | `M` medir · `G` gravar o relatório · `ESC` voltar |
| Histórico | setas · `ENTER` eventos · `ESC` voltar |

Detalhes em [docs/tui.md](docs/tui.md).

## Blocos
| Para | Blocos |
|---|---|
| Voo | `decolar`, `mover`, `girar`, `ir_para_gps`, `esperar`, `pairar`, `pousar`, `rtl` |
| Visão | `procurar_aruco`, `procurar_cor`, `procurar` (modelo neural), `centralizar` |
| Câmera | `capturar_foto`, `levantamento` |
| Saídas | `rele`, `servo` (experimentais; exigem um driver) |

## Outras informações
- O VillaNav usa pymavlink. Não há suporte oficial ao DroneKit por enquanto.
- Cumprir as regras locais de voo é responsabilidade de quem usa o VillaNav.

## Licença
Copyright (C) 2026 Mateus Correia.
[AGPL-3.0-or-later](LICENSE). Modelos não são distribuídos com o projeto:
confira a licença dos pesos que você usar.

Para citar: [CITATION.cff](CITATION.cff).
