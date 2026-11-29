# Segurança

> O VillaNav não substitui o piloto de segurança com rádio, os failsafes do ArduPilot nem as
> regras locais de voo. **Testado somente em simulação (SITL).**

## Camadas
1. **Rádio controle do piloto.** O preflight exige rádio ligado e LAND acessível pela chave de
   modos ou por chave auxiliar.
2. **Failsafes do ArduPilot** (bateria, rádio, GCS, geofence), configurados no Mission Planner
   ou QGroundControl. O preflight confere; o VillaNav não grava parâmetros.
3. **Ctrl+C** no terminal comanda LAND, reenvia até confirmar e só então permite fechar.

A detecção de presença do operador (agir sozinho quando o SSH cai) **ainda não existe**: o teste
que a decide está pendente. **Se o terminal fechar ou a conexão cair, a missão continua.**

## O piloto manda
Se o modo mudar sem pedido do VillaNav (rádio, estação de solo ou failsafe), ele não envia mais
nenhum comando. Um desarme não pedido encerra a execução, sem rearmar.

## Limitações que você precisa saber
- **Comandos da estação de solo que não trocam o modo não são percebidos.** Um "fly to here" em
  GUIDED move o drone sem o VillaNav saber, e o próximo comando da rotina passa por cima. Para
  assumir o drone, **troque de modo**.
- **Se o VillaNav cair**, o drone pode seguir até o último alvo enviado antes de parar. O
  acompanhamento mostra `VILLANAV PAROU — ASSUMA PELO RADIO (LAND)`; com a conexão do operador
  perdida não há alerta nenhum.
- Missão autônoma exige piloto com rádio ligado e drone à vista.
- A geofence de software tem folga (1,5 m em altura, 3 m em distância) e depende da posição
  estimada. Configure a geofence do ArduPilot.
- Com `em_falha="pairar"`, o drone fica parado no ar até o piloto agir ou um Ctrl+C.
- Relés e servos (`gpio`) não são acionados nem desfeitos ao abortar.
- As folgas e os tempos abaixo são os padrões; o perfil pode mudá-los (`ajustes_vigilancia`).
- RTL sobe até `RTL_ALT`, que pode ser maior que a altura máxima da rotina.

## Vigilância em voo
| Condição | Dispara quando | Ação padrão |
|---|---|---|
| bateria | abaixo do mínimo de voo por 5 s | `pousar` |
| gps | sem fix ou EKF sem posição por 3 s | `pousar` |
| geofence | além dos limites da rotina por 0,5 s | `em_falha` |
| telemetria | posição ou heartbeat parados por 3 s | `pousar` |
| temperatura | computador de bordo acima do máximo por 10 s | `em_falha` |
| duracao | passou de `duracao_max_s` no ar | `em_falha` |
| tempo do bloco | um bloco passou do tempo limite | `em_falha` |

Ctrl+C sempre troca qualquer ação por LAND.
