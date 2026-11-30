# Interface de terminal (TUI)

> Testada **somente em simulação**. Nunca foi usada por SSH numa placa.

Uma tela sobre os mesmos comandos de `uso.md`. **Não é um segundo caminho para voar:** o
preflight, a confirmação, a validade de 60 s e o processo da missão são os mesmos.

## Instalar e abrir
    pip install 'villanav[tui]'      # a partir da pasta do código: pip install -e '.[tui]'
    villanav tui [PASTA]             # PASTA do projeto; sem ela, a pasta atual

A pasta do projeto tem `rotinas/`, `profiles/` (ou `profiles/vehicles/`), `plugins/` e `runs/`.
Rotinas, blocos e plugins são escritos no seu computador e copiados para a placa (`scp`, `git`);
a TUI mostra a data e um código curto de cada arquivo para você conferir a versão. Ela não edita
nada, e um arquivo alterado vale na próxima ação, sem reabrir a tela.

Tamanho mínimo: **80 colunas por 24 linhas**. Menor que isso, nada se marca nem se confirma; num
voo, a tela mostra o essencial e o `Ctrl+C` continua valendo.

Ao abrir aparece a tela com o nome: qualquer tecla continua (ela não vale para a tela seguinte) e
`Q` sai. **Com um voo em andamento essa tela é pulada** e a TUI vai direto para o voo.

## Ctrl+C
**Durante um voo, `Ctrl+C` manda LAND**, em qualquer tela. A TUI não fecha antes de o LAND ser
confirmado; confirmado, outro `Ctrl+C` fecha. `q`, `Ctrl+Z`, `Ctrl+\` e `Ctrl+Q` não saem nem
suspendem a tela durante o voo. Fora de um voo, `Ctrl+C` apenas sai.

**Se o SSH cair ou o terminal fechar, a missão continua** (como na linha de comando). Ao abrir a
TUI de novo, ela vai direto para o voo em andamento. `VILLANAV PAROU -- ASSUMA PELO RADIO (LAND)`
toma a tela se o processo da missão parar. O rádio continua sendo a proteção.

## Teclas
| Tela | Teclas |
|---|---|
| Início | setas movem · `ENTER` escolhe rotina e perfil · `P` preparar o voo · `T` treino sem voo · `M` mapeamento · `B` bench · `H` histórico · `Q` sair |
| Preparar o voo | setas mudam de item · `S` marca ou desmarca o item aberto · `C` "conferi todo o checklist" · `R` ler de novo · `ESC` voltar |
| Confirmar | `V` arma e voa · **qualquer outra tecla cancela** |
| Voo | `Ctrl+C` pousar · setas rolam os eventos · `Q` volta ao início só depois do fim |
| Treino sem voo | `H` hélices retiradas · `S` treinar · `A` câmera de mentira acha / não acha · `K` testar o drone (não arma) · setas rolam · `ESC` voltar |
| Mapeamento | `R` conferir de novo · `V` como instalar o início automático · `ESC` voltar |
| Bench | `M` medir · `G` gravar o relatório · `ESC` voltar |
| Histórico | setas escolhem · `ENTER` eventos · `ESC` voltar |

`ENTER` **nunca** confirma nada de voo.

## Preparar e voar
1. Escolha rotina e perfil no Início e aperte `P`.
2. O VillaNav lê o drone (nada é armado). Com uma falha, o voo fica bloqueado.
3. No **CHECKLIST PRE VOO**, leia o item aberto, aperte `S` e vá ao próximo com a seta. Só o item\n   aberto pode ser marcado; a seleção não desce sozinha, para uma tecla presa ou acumulada no SSH\n   não marcar o que você não abriu.
4. Com todos marcados, `C`.
5. Na pergunta final, `V`.

Os valores lidos **vencem em 60 s**; vencidos, aperte `R` e confira de novo. Se a rotina ou o
perfil mudarem depois da leitura, o voo é recusado.

## O que a TUI se recusa a fazer
- Com uma missão em andamento (mesmo iniciada em outro terminal): não abre a porta da Pixhawk
  (preparar, testar o drone, conferência do mapeamento) nem roda o bench.
- Com a captura rodando: não prepara voo nem testa o drone, porque a porta é dela.
- Com o item aberto do checklist sem caber na tela: não deixa marcar. Aumente o terminal.

`villanav check` e `villanav run` na linha de comando recusam da mesma forma.

## Mapeamento
Só prepara e confere: quem inicia a captura é o serviço, quando a placa liga (ver
`modo_captura.md`). A tela não instala o serviço nem muda nada na placa. Com a captura rodando,
ela mostra o que o modo captura grava em `runs/capture.json`, sem abrir a porta; para isso, a TUI e
o serviço precisam usar a mesma pasta de projeto.

## Por SSH
Se quiser que a tela sobreviva a uma queda da conexão, abra dentro do `tmux`:

    tmux new -s villanav
    villanav tui ~/projeto

Isso mantém a **tela**; a missão já continua sozinha sem ele.
