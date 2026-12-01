# Instalação e diagnóstico

> Testado apenas em um notebook x86-64 com Ubuntu. **Nenhuma placa foi testada.**

O VillaNav **não altera o sistema da placa**: sem `sudo`, sem editar boot, permissões ou
serviços. O que for do sistema, você faz; o `check` diz o que está impedindo.

## Passos
```bash
git clone https://github.com/Malus-lib/VillaNav.git villanav && cd villanav
python3 -m venv .venv                       # suporte oficial: Python 3.10 e 3.13
.venv/bin/pip install -e .                  # so o nucleo
.venv/bin/pip install -e '.[visao]'         # cameras, ArUco, cor
.venv/bin/pip install -e '.[tui]'           # interface de terminal (ver tui.md)
.venv/bin/pip install -e '.[onnx]'          # modelos ONNX
.venv/bin/pip install -e '.[yolo]'          # Ultralytics (grande)
.venv/bin/pip install -e '.[gpiozero]'      # driver de exemplo para Raspberry Pi (e o lgpio
                                            # do sistema: ver teste_raspberry.md)
.venv/bin/pip install -e '.[gpiod]'         # driver de exemplo com libgpiod
.venv/bin/villanav check --perfil profiles/vehicles/exemplo.yaml
```
Instalar exige internet: faça antes de ir ao campo. Atualize só manualmente, nunca armado.

## UART
A porta e a forma de habilitá-la mudam de placa para placa. Para o Raspberry Pi, segundo a
[documentação oficial](https://www.raspberrypi.com/documentation/computers/configuration.html)
(consultada em 29/11/2026; **não testado numa placa**):
- em qualquer modelo: em `raspi-config`, *Interface Options > Serial Port*: **não** ao console de
  login e **sim** à porta serial;
- Pi 4: nos pinos 14/15 a porta principal é a *mini UART* (`/dev/ttyS0`), menos confiável em
  velocidades altas. A UART completa (`/dev/ttyAMA0`) vem ligada ao Bluetooth; movê-la para os
  pinos exige ajuste no `config.txt` (consulte a documentação oficial);
- Pi 5: por padrão a porta principal é o conector `UART` de depuração. A dos pinos 14/15 é a
  `UART0` (`/dev/ttyAMA0`), que vem desligada (como ligar: consulte a documentação oficial).

Ajuste `connection.device` no perfil conforme o seu caso.

## Permissões
A porta serial e a câmera costumam exigir que o usuário esteja nos grupos `dialout` e `video`.

## Montagem recomendada
Estação de solo na TELEM1 (rádio) e computador de bordo na TELEM2 (cabo). Assim a telemetria no
solo continua se o computador de bordo travar. Alternativa sem rádio: `mavlink-router` no
computador de bordo (se ele travar, o solo perde a telemetria).

## SITL (para treinar sem veículo)
```bash
cd ~/ardupilot && ./waf configure --board sitl && ./waf copter
./build/sitl/bin/arducopter --model quad --home -22.0,-47.9,800,0 \
    --defaults Tools/autotest/default_params/copter.parm,CAMINHO/villanav/tests/sitl_params.parm
# em outro terminal
villanav run rotinas/quadrado.py --perfil profiles/vehicles/sitl_quad.yaml
```
