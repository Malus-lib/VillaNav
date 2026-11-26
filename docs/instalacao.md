# Instalação e diagnóstico

> Testado apenas em um notebook x86-64 com Ubuntu. **Nenhuma placa foi testada.**

O VillaNav **não altera o sistema da placa**: sem `sudo`, sem editar boot, permissões ou
serviços. O que for do sistema, você faz; o `check` diz o que está impedindo.

## Passos
```bash
git clone <repositorio> villanav && cd villanav
python3 -m venv .venv                       # Python 3.10 ou mais novo
.venv/bin/pip install -e .                  # so o nucleo
.venv/bin/pip install -e '.[visao]'         # cameras, ArUco, cor
.venv/bin/pip install -e '.[onnx]'          # modelos ONNX
.venv/bin/pip install -e '.[yolo]'          # Ultralytics (grande)
.venv/bin/villanav check --perfil profiles/vehicles/exemplo.yaml
```
Instalar exige internet: faça antes de ir ao campo. Atualize só manualmente, nunca armado.
(`instalar.sh`, `villanav instalar` e `villanav configurar`, propostos no plano, **não foram
implementados**.)

## UART
A porta e a forma de habilitá-la mudam de placa para placa. No Raspberry Pi 5 a UART dos pinos
14/15 não vem ligada: exige um overlay no `config.txt` (VERIFICAR na documentação da placa).

## Permissões
A porta serial e a câmera costumam exigir que o usuário esteja nos grupos `dialout` e `video`.

## Montagem recomendada
Estação de solo na TELEM1 (rádio) e computador de bordo na TELEM2 (cabo). Assim a telemetria no
solo continua se o computador de bordo travar. Alternativa sem rádio: `mavlink-router` no
computador de bordo (se ele travar, o solo perde a telemetria).

## Alimentação
Placa, câmera e acelerador precisam de regulador adequado; queda de energia derruba o VillaNav
em voo.

## SITL (para treinar sem veículo)
```bash
cd ~/ardupilot && ./waf configure --board sitl && ./waf copter
./build/sitl/bin/arducopter --model quad --home -22.0,-47.9,800,0 \
    --defaults Tools/autotest/default_params/copter.parm,CAMINHO/villanav/tests/sitl_params.parm
# em outro terminal
villanav run rotinas/quadrado.py --perfil profiles/vehicles/sitl_quad.yaml
```

## Regulamentação
Voar exige cumprir as regras locais (no Brasil: ANAC, DECEA, Anatel). É responsabilidade de quem
opera; este projeto não as pesquisou.
