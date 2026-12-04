# Modo captura (mapeamento)

A missão é feita no Mission Planner ou QGroundControl e voada em AUTO. O VillaNav só
fotografa e georreferencia: **não envia comando de voo, modo, armamento ou parâmetro**.

> Testado somente no SITL, com imagens de arquivo no lugar da câmera.

## Parâmetros na Pixhawk (você configura)
| Parâmetro | Valor |
|---|---|
| `CAM1_TYPE` | 5 (MAVLink) |
| `SERIAL2_PROTOCOL` | 2 (a porta do computador de bordo; em outra porta o índice muda) |
Reinicie a Pixhawk depois. O modo captura lê o `CAM1_TYPE` (não grava): se não for 5, avisa
na estação de solo (`VN AVISO: CAM1_TYPE=0, precisa ser 5`), repete o aviso em solo e **continua
rodando**. Ele não confere a missão. Dispare por distância (`DO_SET_CAM_TRIGG_DIST`) ou
`DO_DIGICAM_CONTROL` na missão.

## Perfil
```yaml
camera: {fonte: 0, hfov_graus: 62, atraso_s: 0.0}   # 0 = camera USB (nunca testada)
```

## Rodar
    villanav captura --perfil perfil.yaml [--saida pasta]
O VillaNav avisa a estação de solo com mensagens de texto do MAVLink (STATUSTEXT) começadas por
`VN`. Elas vão pela porta do computador de bordo, a Pixhawk as repassa ao rádio de telemetria e
chegam ao QGroundControl ou ao Mission Planner sem instalar nada neles. Cada mensagem tem até 50
caracteres, sem acentos. Conferido no simulador, por uma conexão de estação de solo; a exibição no
QGroundControl e no Mission Planner ainda não foi vista. Só este modo envia mensagens de texto.

Mensagens: `VN captura pronta` (repetida a cada 30 s em solo; espere por ela antes de decolar),
`VN ERRO: ...` na hora, e `VN fotos pedidas N salvas M` a cada 30 s armado e ao desarmar. **Silêncio
também indica problema.**

O andamento também fica em `runs/capture.json` (situação, fotos pedidas e salvas, pasta, últimos
avisos), que a tela de Mapeamento da TUI lê sem abrir a porta serial. Para isso a TUI e o serviço
precisam usar a mesma pasta de projeto.

## A porta é da captura
Enquanto a captura roda, `villanav check` e `villanav run` se recusam a abrir a porta: dois
programas na mesma porta serial dividiriam as mensagens. Pare a captura antes (com o serviço:
`sudo systemctl stop villanav-captura`). Uma captura iniciada à mão só é reconhecida a partir da
mesma pasta de projeto.

O contrário também: **durante um voo do VillaNav a captura não inicia** (mensagem no terminal ou no
registro do serviço; não há aviso na estação de solo, porque para isso seria preciso abrir a porta).
O serviço de exemplo tenta de novo a cada 5 s e começa quando o voo acaba. O voo só é reconhecido
na mesma pasta de projeto.

## A placa e a câmera dão conta
No mapeamento quem voa é o ArduPilot, em AUTO, na velocidade da missão. A cada disparo, o VillaNav
lê a câmera na resolução total, espera a posição daquele instante, grava o JPEG e escreve o EXIF.
Esse ciclo precisa caber no intervalo entre dois disparos:

    intervalo entre fotos (s) = distância entre fotos (m) ÷ velocidade da missão (m/s)

Por exemplo, fotos a cada 10 m a 5 m/s dão 2 s por foto. O `villanav bench` não mede esse ciclo: a
câmera dele é lida em 640 px de largura, sem gravar.

Os disparos não são descartados. Se a placa for mais lenta que o intervalo, eles entram numa fila e
as fotos saem atrasadas: a posição gravada é a do instante em que a foto foi tirada, mas o
espaçamento fica irregular e a sobreposição pode faltar.

Para conferir antes de depender, sem voar: rode o ArduPilot SITL num computador e o `villanav
captura` na placa, com a câmera de verdade, como em `teste_raspberry.md`. Planeje na estação de solo
um levantamento com a velocidade e a distância entre fotos reais e voe-o em AUTO no simulador.
Depois:
- `VN fotos pedidas N salvas M`: N e M devem ser iguais;
- em `fotos.jsonl`, o campo `t` de fotos seguidas deve variar perto do intervalo calculado. Fotos
  saindo depois do fim do levantamento indicam fila;
- espaço em disco: número de fotos × tamanho de uma foto, com folga.

Se não couber, aumente a distância entre fotos ou diminua a velocidade da missão. O perfil não
escolhe a resolução: a câmera USB usa a padrão do dispositivo; para outra, use uma câmera por plugin
(`plugins.md`).

## Iniciar sozinho no boot (você instala; o VillaNav não mexe no sistema)
Arquivo de exemplo: `docs/villanav-captura.service`.

Se o programa falhar, o serviço o inicia de novo, e **cada início grava numa pasta nova** em
`runs/`: depois de um voo, confira se as fotos ficaram em mais de uma. (Reinício e parada
conferidos como unidade temporária contra o SITL; nunca no boot de uma placa.)

## Resultado
    pasta/
      geo.txt        EPSG:4326, depois: imagem lon lat alt yaw pitch roll
      images/        JPEG com GPS no EXIF
      fotos.jsonl    mesma informação, uma foto por linha
Até o momento, o formato de saída é o do OpenDroneMap (ODM): a pasta é um projeto dele, com o
`geo.txt` na raiz. **A importação no ODM ainda NÃO foi testada.**

A altitude é a do `GLOBAL_POSITION_INT` (AMSL estimada). Informe em `atraso_s` o atraso da sua
câmera; o atraso do enlace não é compensado.
