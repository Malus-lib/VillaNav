# Como o VillaNav funciona por dentro

Para quem quer construir em cima do VillaNav: escrever um bloco, mudar o comportamento de um
que já existe ou trocar uma peça. Cada seção diz em que arquivo olhar; o código tem comentários
em português.

> Tudo aqui descreve o comportamento testado **somente em simulação (SITL)**.

## As peças
```text
terminal (villanav run ou tui)            processo da missão (continua se o terminal fechar)
  precheck: rotina, limites, porta          thread de leitura MAVLink (adaptador)
  preflight: conecta só para ler            thread da rotina: executar(drone)
  confirmação do operador                     drone.<bloco>() -> bloco -> ctx.vehicle -> adaptador
  start ------------------------------->    supervisor: um laço a cada 50 ms
  acompanhar  <-- state.json, events.jsonl
              --> Ctrl+C (sinal SIGINT)
```

| Peça | Arquivo | Faz |
|---|---|---|
| Linha de comando | `villanav/cli.py` | lê os argumentos e chama o resto |
| Início do voo | `villanav/core/launch.py` | o único caminho para iniciar um voo, usado pela linha de comando e pela TUI |
| Processo da missão | `villanav/core/mission.py` | carrega tudo de novo, confere, conecta e roda o supervisor |
| Supervisor | `villanav/core/executor.py` | decide quando a rotina perde o direito de comandar e leva o drone a uma ação segura |
| API da rotina | `villanav/core/drone.py` | o objeto `drone`: um método por bloco, mais leituras |
| Contexto e fachada | `villanav/core/context.py` | `ctx` e `ctx.vehicle`: **o único lugar onde os limites da rotina são conferidos** |
| Blocos | `villanav/blocks/` | movimento, visão, câmera, saídas |
| Adaptador de voo | `villanav/flight/` | a interface `FlightAdapter` e a única implementação, com pymavlink |
| Segurança | `villanav/safety/` | perfil, preflight, confirmação, vigilância em voo |
| Capacidades | `villanav/core/capabilities.py` | monta o que a rotina declara em `exige` (câmera, detector, sensores, `gpio`) |
| Acompanhamento | `villanav/core/monitor.py` | mostra o andamento e repassa o Ctrl+C; não controla o voo |

## Um voo, passo a passo
1. **Sem conectar** (`launch.precheck`): carrega o perfil e a rotina, confere os limites da
   rotina contra os do perfil, a porta serial e se já há outra missão ou o modo captura.
2. **Preflight** (`launch.preflight`): conecta, lê o veículo e fecha. Nada é armado.
3. **Confirmação**: o operador valida cada grupo com uma tecla (`safety/confirm.py`). Vale 60 s.
4. **Início** (`launch.start`): grava `job.json`, com o resumo SHA-256 da rotina e do perfil, e
   inicia `villanav.core.mission` em outro processo.
5. **Processo da missão** (`mission.run_mission`): carrega plugins, perfil e rotina **de novo** e
   recusa se algum arquivo mudou depois da confirmação. Monta as capacidades, conecta, repete o
   preflight e cria o `Executor`.
6. **Supervisor** (`Executor.run`): roda `executar(drone)` numa thread e, a cada 50 ms, olha
   Ctrl+C, troca de modo por fora, desarme, fim da rotina, prazo do bloco e vigilância.
7. **Antes de armar**, dentro do `decolar`: o preflight é relido e a validade da confirmação,
   conferida. O VillaNav arma **uma única vez** por execução e nunca rearma.
8. **Fim**: a fase final vai para `state.json`. As saídas `gpio` com `ao_terminar` só são
   aplicadas se a rotina concluiu. As capacidades são fechadas.

O terminal só mostra e repassa o Ctrl+C. Fechar o terminal não encerra a missão.

## O outro caminho: o modo captura
`villanav captura` (`villanav/capture/mode.py`) é um programa à parte, para mapeamento. A missão
é voada em AUTO pela Pixhawk; o VillaNav se apresenta como uma câmera MAVLink e fotografa a cada
pedido de disparo da missão. **Não envia comando de voo, modo, armamento nem parâmetro**, não usa
rotina nem blocos e avisa a estação de solo por mensagens de texto, o que só acontece neste modo.
As fotos são georreferenciadas por `villanav/capture/recorder.py`, o mesmo código do bloco
`capturar_foto`. Captura e missão nunca usam a porta da Pixhawk ao mesmo tempo
(`villanav/core/port.py`). Uso: `modo_captura.md`.

## Quem pode comandar o quê
- **A rotina** só tem o objeto `drone`: os blocos registrados e algumas leituras.
- **Um bloco** recebe `ctx`. Com `ctx.vehicle` ele pede movimentos; a fachada confere altura
  máxima, altura mínima de 0,8 m, distância ao ponto de decolagem e velocidade **antes** de enviar.
  Não há acesso a armar, desarmar, parâmetros nem à conexão MAVLink.
- **O adaptador** é o único que fala MAVLink. Ele recusa movimento fora do modo GUIDED pedido pelo
  VillaNav, depois de o piloto assumir, depois de um desarme não pedido e depois de uma abortagem.

Essas camadas evitam erros; **não isolam código malicioso**. Rotina e plugin são Python com acesso
total ao computador de bordo.

## Quando algo dá errado
| Acontece | Quem percebe | Resultado |
|---|---|---|
| um bloco levanta `BlockError` (parâmetro inválido, tempo de espera esgotado) | a rotina | se a rotina não tratar, ela termina com erro e o supervisor aplica o `em_falha` |
| `LimitExceeded` (um tipo de `BlockError`) | a fachada, antes de enviar | o comando **não sai**; o resto é igual ao `BlockError` |
| um bloco passa do prazo dele | supervisor | aborta com o `em_falha`, mesmo que a rotina esteja travada |
| vigilância: bateria, GPS, geofence, telemetria, temperatura, duração | supervisor | a ação da tabela em `seguranca.md` |
| Ctrl+C | supervisor | LAND, reenviado até confirmar |
| modo trocado por fora (rádio, estação de solo, failsafe) | adaptador | nada mais é enviado |
| desarme não pedido | adaptador | a execução acaba; nunca rearma |
| a rotina termina com o drone armado | supervisor | LAND |
| erro no próprio supervisor | supervisor | insiste no LAND |

**Como a abortagem chega à rotina:** o supervisor liga um sinal interno e bloqueia os comandos de
movimento no adaptador. A próxima chamada a `ctx.check`, `ctx.sleep` ou `ctx.wait_for` levanta
`Aborted`, que deriva de `BaseException` para que um `except Exception` não a engula.

**A rotina pode tratar `BlockError`** com `try`/`except` e seguir. O que o drone faz depois
depende de onde o erro aconteceu:
- **limite da rotina ou parâmetro inválido:** o comando não foi enviado; o drone continua com o
  que fazia antes;
- **tempo esgotado esperando a chegada** (`mover`, `ir_para_gps`, `levantamento`): o alvo **já
  foi enviado e continua ativo** no ArduPilot. O drone segue para ele até o próximo comando.

O prazo do bloco, a vigilância e a `duracao_max_s` continuam valendo. Nunca capture
`BaseException` nem `Aborted`.

## O prazo de cada bloco
Cada bloco declara um tempo limite (`timeout_s` ou `timeout(p)`). Passou dele, o supervisor
aborta. Blocos cujo tempo depende da distância chamam `ctx.allow(segundos)` para ganhar mais
prazo; o `mover` faz isso a partir da distância e da `chegada` do perfil. Um bloco chamado de
dentro de outro nunca ganha mais prazo que o bloco que o chamou.

## O `--simular`
`villanav/core/sim.py`: um drone de mentira que chega a qualquer alvo **na hora**, com o tempo
também instantâneo. Serve para conferir a lógica da rotina, os limites e os parâmetros dos
blocos. **Não simula física**: tolerâncias de chegada, tempos e precisão só se ajustam no SITL.
As capacidades também são de mentira, e `ctx.services["simulacao"]` existe; um bloco que lê
hardware deve tratar esse caso.

## O que fica gravado
Em `runs/<data>_<nome>/`:
- `job.json`: o pedido confirmado;
- `events.jsonl`: rotina e perfil usados, preflight, início e fim de cada bloco com os
  parâmetros e o resultado, cada alvo enviado (`goto`, com latitude, longitude, altura e proa),
  modos, respostas do autopiloto e mensagens;
- `telemetry.jsonl`: posição, velocidade, bateria e GPS, 2 vezes por segundo;
- `state.json`: o estado atual, lido pelo acompanhamento;
- `mission.log`: a saída do processo da missão (erros de Python aparecem aqui).

Para comparar o que a rotina pediu com o que o drone fez, cruze os `goto` do `events.jsonl` com o
`telemetry.jsonl`.

## Mudar ou trocar uma peça
| Quero | Como |
|---|---|
| mudar como um bloco do núcleo se move | um bloco seu, com outro nome, herdando do original ou do zero (`como_criar_um_bloco.md`) |
| câmera, sensor, detector, relé ou servo, um recurso novo | plugin (`plugins.md`) |
| tolerâncias e tempos de chegada | `chegada` no perfil (`uso.md`), ou um critério próprio num bloco seu |
| outra biblioteca de comunicação com a Pixhawk | implementar `FlightAdapter` (`villanav/flight/adapter.py`). Não há registro de adaptadores: o processo da missão cria o de pymavlink diretamente, então trocar exige alterar o núcleo |
| alterar o núcleo | uma cópia própria do repositório. Se distribuir a versão alterada, confira as obrigações da licença AGPL-3.0 (`LICENSE`) |

Os blocos do núcleo podem mudar entre versões. Um bloco seu que herda de um deles, ou que copia
uma função interna (nome começado por `_`), precisa ser testado de novo a cada atualização.

## Rodar os testes
```bash
.venv/bin/pip install -e '.[dev]'               # pytest
.venv/bin/python -m pytest -m "not sitl"        # sem simulador, cerca de 1 minuto
```
- Testes de visão, modelos e captura precisam do extra `visao` e, antes,
  `python tools/gerar_imagens.py` e `python tools/baixar_modelos.py`; sem isso são pulados.
- Testes da TUI precisam do extra `tui`.
- Testes marcados `sitl` sobem o ArduPilot SITL sozinhos e levam minutos. Eles procuram o
  ArduPilot em `~/src/ardupilot`; outra pasta: variável `ARDUPILOT`. Para rodar duas suítes ao
  mesmo tempo, use `VILLANAV_SITL_INSTANCE=1` na segunda (outras portas);
  `tests/test_check_sitl.py` usa `profiles/vehicles/sitl_quad.yaml`, que aponta para a
  instância 0: rode-o só nela.
- `tests/test_guia_plugins.py` executa cada exemplo de `plugins.md`; um exemplo novo lá precisa
  da marca `<!-- teste: nome -->`.
