# Usar modelos de outras pessoas (ou os seus)

O VillaNav não depende de um modelo específico. A rotina pede uma **classe**; um **adaptador**
sabe rodar o arquivo do modelo e devolver `(classe, confiança, caixa)`.

**Atenção:** um arquivo `.pt` do PyTorch pode executar código ao ser carregado. Só use modelos
em que você confia e confira a **licença dos pesos**.

Exemplo curto pronto: `rotinas/com_modelo/onibus.py` (usa o `yolo26n.pt`).

## Na rotina
```python
ROTINA = Rotina(
    nome="achar_onibus",
    limites=Limites(8, 15, 1.0, 120),
    exige={"camera", "detector"},
    modelos={"../modelos/yolo26n.pt": ["bus"]},   # caminho relativo à pasta da rotina
)

def executar(drone):
    drone.decolar(altura_m=5)
    alvo = drone.procurar(modelo="../modelos/yolo26n.pt", classe="bus", tempo_limite_s=15)
    if alvo:
        drone.centralizar(alvo)
    drone.pousar()
```
Os modelos são carregados e aquecidos **antes** do voo; classe inexistente reprova o preflight.

## Ultralytics (`.pt`)
Pronto para uso: `pip install villanav[visao,yolo]`. Traz o PyTorch (grande). Para a versão só
de CPU, instale antes: `pip install torch torchvision --index-url
https://download.pytorch.org/whl/cpu`. O adaptador liga o modo sem rede da Ultralytics
(`YOLO_OFFLINE`) e desliga a instalação automática. Ultralytics segue a AGPL-3.0.

## Outros formatos: escreva um adaptador
Exemplo completo: `plugins/exemplos/adaptador_yolox.py` (YOLOX em ONNX).
```python
from villanav.vision.detector import Detection, Detector
from villanav.vision.registry import register_detector

@register_detector("meu_modelo.onnx")     # ou ".tflite", ".onnx"...
class Meu(Detector):
    def load(self, path, classes=None): ...       # abrir o modelo; conferir as classes
    def infer(self, image):                       # image: BGR do OpenCV
        return [Detection("coisa", 0.9, (x1, y1, x2, y2), (image.shape[1], image.shape[0]))]
```
Rode com `--plugins pasta_do_adaptador`.

### O que não funciona sozinho
Cada família de modelo tem **preparo da imagem** (tamanho, cores, normalização) e **formato de
saída** próprios. Um adaptador errado não dá erro: detecta nada, ou detecta lixo. Teste com
imagens conhecidas antes:
```python
import cv2
from villanav.core.plugins import load_plugins
from villanav.vision.registry import create_detector
load_plugins("plugins/exemplos")
for d in create_detector("modelos/yolox_nano.onnx").infer(cv2.imread("foto.jpg")):
    print(d.cls, d.confidence, d.box)
```

## Modelos públicos usados nos testes (não vão no repositório)
| Arquivo | Origem | Licença |
|---|---|---|
| `yolox_nano.onnx` | release 0.1.1rc0 de Megvii-BaseDetection/YOLOX | código Apache-2.0; **licença dos pesos não declarada pelos autores** (ver `06_LICENCAS.md`) |
| `yolo26n.pt` | release v8.4.0 de ultralytics/assets | AGPL-3.0 |

NCNN, Hailo e RKNN são extensões futuras: não há adaptador para eles.
