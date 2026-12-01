# Modo captura (mapeamento)

A missão é feita no Mission Planner ou QGroundControl e voada em **AUTO**. O VillaNav só
fotografa e georreferencia: **não envia comando de voo, modo, armamento ou parâmetro**.

> Testado somente no SITL, com imagens de arquivo no lugar da câmera.

## Parâmetros na Pixhawk (você configura)
| Parâmetro | Valor |
|---|---|
| `CAM1_TYPE` | 5 (MAVLink) |
| `SERIAL2_PROTOCOL` | 2 (a porta do computador de bordo; em outra porta o índice muda) |
Reinicie a Pixhawk depois. O modo captura **lê** o `CAM1_TYPE` (não grava): se não for 5, avisa
na estação de solo (`VN AVISO: CAM1_TYPE=0, precisa ser 5`), repete o aviso em solo e **continua
rodando**. Ele não confere a missão. Dispare por distância (`DO_SET_CAM_TRIGG_DIST`) ou
`DO_DIGICAM_CONTROL` na missão.

## Perfil
```yaml
camera: {fonte: 0, hfov_graus: 62, atraso_s: 0.0}   # 0 = camera USB (nunca testada)
```

## Rodar
    villanav captura --perfil perfil.yaml [--saida pasta]
Mensagens na estação de solo: `VN captura pronta` (repetida a cada 30 s em solo; espere por ela
antes de decolar), `VN ERRO:
...` na hora, e `VN fotos pedidas N salvas M` a cada 30 s armado e ao desarmar. **Silêncio
também indica problema.**

O andamento também fica em `runs/capture.json` (situação, fotos pedidas e salvas, pasta, últimos
avisos), que a tela de Mapeamento da TUI lê sem abrir a porta serial. Para isso a TUI e o serviço
precisam usar a mesma pasta de projeto.

## A porta é da captura
Enquanto a captura roda, `villanav check` e `villanav run` **se recusam** a abrir a porta: dois
programas na mesma porta serial dividiriam as mensagens. Pare a captura antes (com o serviço:
`sudo systemctl stop villanav-captura`). Uma captura iniciada à mão só é reconhecida a partir da
mesma pasta de projeto.

O contrário também: **durante um voo do VillaNav a captura não inicia** (mensagem no terminal ou no
registro do serviço; não há aviso na estação de solo, porque para isso seria preciso abrir a porta).
O serviço de exemplo tenta de novo a cada 5 s e começa quando o voo acaba. O voo só é reconhecido
na mesma pasta de projeto.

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
Para o ODM, a pasta é o projeto (o `geo.txt` fica na raiz). **A importação no ODM ainda NÃO foi
testada.**

A altitude é a do `GLOBAL_POSITION_INT` (AMSL estimada). Informe em `atraso_s` o atraso da sua
câmera; o atraso do enlace não é compensado.
