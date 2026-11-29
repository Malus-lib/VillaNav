# Roteiro: primeiro teste num Raspberry Pi 4 ou 5

**Nada deste roteiro foi executado numa placa.** Ele existe para ser seguido, corrigido e então
virar documentação. Anote cada resultado, inclusive o que der errado, com a mensagem exata.

Sem controladora, o voo continua simulado: o SITL roda no seu computador e o Raspberry Pi se
conecta a ele pela rede. Câmeras, relé e servo são os de verdade. **Nenhum motor é envolvido.**

## 0. O que anotar antes
Modelo do Pi e RAM; sistema (`cat /etc/os-release`); `python3 --version` (3.10 ou mais novo);
modelo das câmeras.

## 1. Levar o projeto para o Pi
O repositório não tem cópia remota. No seu computador:
```bash
cd ~/Documents/VillaNav && git bundle create /tmp/villanav.bundle --all
scp /tmp/villanav.bundle USUARIO@IP_DO_PI:
```
No Pi: `git clone villanav.bundle villanav && cd villanav`.

## 2. Instalar
```bash
sudo apt install python3-picamera2 python3-venv      # camera CSI
python3 -m venv --system-site-packages .venv         # para enxergar o picamera2
.venv/bin/pip install -e '.[visao,gpiozero]'
.venv/bin/villanav list --plugins plugins/exemplos
```
VERIFICAR e anotar:
- [ ] o `pip` instalou sem compilar? (em Python 3.13 o `lgpio` não tem pacote pronto)
- [ ] `.venv/bin/python -c "import picamera2, cv2, numpy"` funciona? O `numpy` do `pip` pode
      conflitar com o do sistema, usado pelo `picamera2`.
- [ ] espaço em disco e tempo de instalação.

## 3. Medir a placa
```bash
.venv/bin/villanav bench --carga 120
```
Guarde o arquivo gerado em `profiles/boards/`. Anote a temperatura máxima: o padrão do
VillaNav é 80 °C.

## 4. Webcam USB
```bash
ls /dev/video*                                        # com a webcam ligada
.venv/bin/villanav bench --camera 0 --carga 0         # troque 0 pelo indice certo
```
- [ ] abriu? taxa e resolução? No Pi, o índice 0 pode não ser a webcam (VERIFICAR).
- [ ] desligue o cabo durante o passo 7 e anote o que acontece.

## 5. Câmera CSI
```bash
rpicam-hello --list-cameras                          # o sistema ve a camera?
.venv/bin/villanav bench --plugins plugins/exemplos --camera picamera2 --carga 0
```
Confira as cores com um objeto vermelho (passo 7): se aparecer como azul, a ordem BGR do
plugin está errada.

## 6. Relé e servo, sem Pixhawk
Use um **LED com resistor** no lugar do relé primeiro. O servo precisa de **fonte própria**, com
o terra ligado ao terra do Pi; os pinos do Pi só dão sinal (3,3 V).

Crie `teste_pi.yaml` na pasta do projeto, a partir de `profiles/vehicles/sitl_quad.yaml`,
trocando `connection.device` por `tcp:IP_DO_SEU_COMPUTADOR:5760`, `board.max_temp_c` por 80 e
acrescentando:
```yaml
gpio:                                   # pino = numeracao BCM
  reles:  {led:   {driver: gpiozero, pino: 17}}
  servos: {tampa: {driver: gpiozero, pino: 18}}
```
Este script aciona as saídas sem Pixhawk e sem rotina, com uma pergunta antes de cada uma:
<!-- teste: saidas -->
```python
import sys

from villanav.core.plugins import load_plugins
from villanav.gpio import Outputs
from villanav.safety.profile import load_profile

load_plugins("plugins/exemplos")
saidas = Outputs(load_profile(sys.argv[1]).gpio)
for nome in saidas.config["reles"]:
    if input(f"acionar o rele '{nome}'? (s/N) ") == "s":
        saidas.set_relay(nome, True)
        input("ligado. Enter para desligar ")
        saidas.set_relay(nome, False)
for nome in saidas.config["servos"]:
    if input(f"mover o servo '{nome}'? (s/N) ") == "s":
        for angulo in (0, 90, 180):
            saidas.set_servo(nome, angulo)
            input(f"em {angulo} graus. Enter para continuar ")
saidas.close()
```
Salve como `testar_saidas.py` e rode `.venv/bin/python testar_saidas.py teste_pi.yaml`.
- [ ] o LED acende e apaga quando deve? Com `ativo_baixo: true`, inverte?
- [ ] o servo vai aos três ângulos? Treme?
- [ ] o que acontece com os dois quando o script termina?
- [ ] (opcional) os drivers de `saida_kernel.py`: exigem `pip install gpiod`, descobrir a linha
      com `gpioinfo` e habilitar o PWM no sistema (`dtoverlay`, VERIFICAR para Pi 4 e Pi 5).

## 7. Missão com voo simulado e hardware real
No **seu computador**, numa rede em que você confia (o simulador aceita qualquer conexão):
```bash
mkdir -p /tmp/vn-sitl && cd /tmp/vn-sitl
~/src/ardupilot/build/sitl/bin/arducopter --model quad --speedup 1 -I0 \
  --home -22.0,-47.9,800,0 \
  --defaults ~/src/ardupilot/Tools/autotest/default_params/copter.parm,$HOME/Documents/VillaNav/tests/sitl_params.parm
```
No **Pi**, acrescente `camera: {fonte: 0, hfov_graus: 62}` ao `teste_pi.yaml` (ou
`fonte: "picamera2"`) e crie `teste_pi.py`:
<!-- teste: rotina_pi -->
```python
from villanav.core.routine import Limites, Rotina

ROTINA = Rotina(nome="teste_pi", exige={"camera", "gpio"},
                limites=Limites(altura_max_m=8, distancia_max_m=15,
                                velocidade_max_ms=1, duracao_max_s=180))

def executar(drone):
    drone.decolar(altura_m=4)
    alvo = drone.procurar_cor("vermelho", tempo_limite_s=20)   # mostre um objeto vermelho
    drone.rele("led", ligado=bool(alvo))
    drone.servo("tampa", angulo_graus=90 if alvo else 0)
    drone.capturar_foto()
    drone.esperar(segundos=10)
    drone.pousar()
```
```bash
.venv/bin/villanav check --perfil teste_pi.yaml --rotina teste_pi.py
.venv/bin/villanav run teste_pi.py --perfil teste_pi.yaml --plugins plugins/exemplos --simular --visao achou
.venv/bin/villanav run teste_pi.py --perfil teste_pi.yaml --plugins plugins/exemplos
```
- [ ] o `check` e a confirmação passam? Alguma falha de rede ou de telemetria parada?
- [ ] LED e servo reagem à cor? A foto saiu em `runs/.../fotos`?
- [ ] repita e aperte `Ctrl+C` durante a espera: o voo simulado pousa? O que fazem LED e servo?
- [ ] repita e feche a sessão SSH durante a espera: anote o que acontece (hoje, a missão deve
      continuar). Isso também alimenta o teste de presença do operador.

## 8. Opcional: modelo neural
`.venv/bin/pip install -e '.[yolo]'` (grande) e `.venv/bin/python tools/baixar_modelos.py`;
depois `rotinas/com_modelo/onibus.py`. Anote o tempo de carga: se passar de 60 s, a confirmação
expira e o voo é recusado.

## Depois
Traga as anotações, o arquivo do `bench` e as mensagens de erro. Só o que funcionar na placa
passa a ser documentado como testado, com o modelo e a versão do sistema.
