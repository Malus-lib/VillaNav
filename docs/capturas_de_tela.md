# Como abrir as janelas e capturar imagens para o repositório

Os testes rodam sem janelas. Para ilustrar o projeto, abra uma estação de solo sobre o SITL.

## 1. Subir o SITL (terminal 1)
```bash
mkdir -p /tmp/vn-sitl && cd /tmp/vn-sitl
~/src/ardupilot/build/sitl/bin/arducopter --model quad --speedup 1 -I0 \
  --home -22.0,-47.9,800,0 \
  --defaults ~/src/ardupilot/Tools/autotest/default_params/copter.parm,$HOME/Documents/VillaNav/tests/sitl_params.parm
```
Portas: 5760 (VillaNav), 5762 e 5763 (livres para a estação de solo).

## 2. Abrir o QGroundControl (terminal 2)
```bash
chmod +x ~/Downloads/QGroundControl-x86_64.AppImage
~/Downloads/QGroundControl-x86_64.AppImage
```
Em *Application Settings → Comm Links*, crie um link **TCP**, `127.0.0.1`, porta **5762**, e
conecte. Espere o mapa mostrar o veículo.
*(Estes passos não foram executados na montagem deste documento: VERIFICAR os nomes de menu.)*

## 3. Voar (terminal 3)
```bash
cd ~/Documents/VillaNav
.venv/bin/villanav run rotinas/quadrado.py --perfil profiles/vehicles/sitl_quad.yaml
```

## Capturas sugeridas
| Imagem | Quando |
|---|---|
| Painel do preflight e perguntas de confirmação | terminal 3, antes de responder |
| Trajeto quadrado no mapa | QGC, durante o voo |
| Ctrl+C: "LAND enviado" e "LAND confirmado" | terminal 3 |
| `villanav check` com uma falha | `param set SIM_BATT_VOLTAGE 10` no QGC e rodar o check |
| `villanav bench` | terminal 3 |
| Mensagens `VN ...` do modo captura | QGC, com `villanav captura` e uma missão AUTO |

## Como capturar no Ubuntu (GNOME)
`PrtSc` abre a ferramenta de captura (área, janela ou tela). Para terminal, um tema claro e
fonte grande leem melhor no GitHub. Salve em `docs/img/`.

Antes de publicar, confira que as imagens não mostram nome de usuário, caminhos pessoais,
IPs ou coordenadas de lugares reais.
