# LittleBigPlanet no PC (port)

**[Read in English](README.md)**

Port não oficial e nativo para Windows do **LittleBigPlanet** (PS3), feito por recompilação estática com o
[ps3recomp](https://github.com/sp00nznet/ps3recomp). O código do jogo de PS3 é traduzido para C/C++ e compilado para o
seu PC; as bibliotecas do sistema do PS3 são reescritas. Não é um emulador.

> ## Estado: em desenvolvimento
> Jogável, com versões publicadas regularmente. Espere erros, recursos faltando e mudanças entre versões. Só parte do
> jogo foi testada. Veja o [CHANGELOG](CHANGELOG.md).

<p align="center">
  <img src="docs/img/pod.jpg" width="49%" alt="O Pod">
  <img src="docs/img/first_steps.jpg" width="49%" alt="First Steps">
  <img src="docs/img/planetas.jpg" width="49%" alt="Escolhendo o planeta">
  <img src="docs/img/mapa.jpg" width="49%" alt="Mapa de fases">
</p>
<p align="center"><sub>Imagens do port rodando no PC (1280x720).</sub></p>

**Este projeto não distribui nenhum arquivo do jogo.** Você precisa da sua própria cópia e da sua própria licença.

## O que você precisa

- Windows 10 ou 11, 64 bits.
- **A sua cópia digital americana do LittleBigPlanet (NPUA80472)**: o seu `.pkg` da PSN e **a sua licença** (o arquivo
  `.rap` ou o código dele). O launcher instala o PKG sozinho. Ele só usa o que você fornece; nunca baixa, cria ou
  contorna licença, e a licença não sai do seu PC.
- **Ou o seu próprio disco americano (BCUS98148)**, em ISO decifrada do seu disco: escolha o disco na configuração. O
  launcher baixa as atualizações oficiais da Sony (uns 700 MB). ISO cifrada com arquivo de chave ainda não foi testada.
- Cópias de outras regiões, em disco ou digitais, ainda não funcionam.
- O launcher atualiza o jogo para a 01.30 sozinho, pelo servidor oficial da Sony.
- Nada mais para decriptar o jogo: o launcher decripta o seu EBOOT.BIN sozinho e só fica com ele se o SHA-256 bater.
  **Não precisa de RPCS3 nem do firmware do PS3.** (Se o jogo já estiver instalado no RPCS3, o launcher também acha o
  jogo e a licença lá.)
- Internet na primeira vez: o launcher baixa as ferramentas de compilação (alguns GB) dos sites oficiais.
- Cerca de 2 GB de RAM livre para cada compilador durante a montagem. O PREPARAR mostra o espaço em disco necessário.
- Só para o online: [Radmin VPN](https://www.radmin-vpn.com).

O requisito mínimo de hardware **ainda não foi definido**. O jogo roda a 30 fps (a taxa do PS3; não há modo 60 fps),
medido num PC com RTX 5070 em 720p. Resoluções maiores pesam mais, e o 4K não chegou a 30 fps nas nossas medições.
Placa de vídeo integrada não foi testada direito.

## Como instalar

Baixe o zip da [versão mais recente](https://github.com/samuelMadureira23/lbp-port/releases/latest).

1. Extraia o zip numa pasta sua (fora do OneDrive), por exemplo `C:\Jogos\LBPPort`.
2. Abra **`LBP Launcher.exe`**. Se o Windows avisar que protegeu o computador, clique em *Mais informações* >
   *Executar assim mesmo*. Se faltar o Python, o launcher pede para instalar o oficial, só no seu usuário.
3. Clique em **PREPARAR**. Ele acha o jogo e a licença, baixa as ferramentas e monta o jogo no seu PC. É uma vez só e
   pode levar de alguns minutos a mais de meia hora. Se o aviso do runtime C++ da Microsoft só piscar na barra de
   tarefas, clique nele.
4. Clique em **JOGAR**.

A sua pasta do jogo não é alterada. Os saves ficam em `user\`, dentro da pasta do port. **Saia pelo menu do jogo**, não
pelo X da janela.

## Controles

Controles Xbox, DualShock e DualSense funcionam e podem ser remapeados no launcher. Teclado padrão:

| PS3 | Teclado | PS3 | Teclado |
|---|---|---|---|
| Andar | W A S D | Analógico direito | Setas |
| ✕ | K ou Espaço | ○ | L ou Esc |
| □ | J | △ | I |
| R1 (agarrar) | O | L1 | U |
| R2 | P | L2 | Y |
| Start | Enter | Select | Backspace |

No jogo: **F2** salas (online), **F3** menu, **F9** contador de fps, segurar **Esc** para sair.

## Online (experimental)

O online é um experimento inicial, pelo Radmin VPN, entre duas pessoas.

**Hospedar exige servidores de sala que não vêm no pacote**, então por enquanto não dá para hospedar só com o download.

1. Os dois instalam o **mesmo** pacote, rodam o PREPARAR e jogam sozinhos uma vez até chegar ao Pod.
2. Os dois entram na mesma rede do Radmin VPN.
3. O anfitrião clica em JOGAR e espera no Pod.
4. O amigo clica em JOGAR e, no Pod, aperta **F2** > **Procurar salas**, escolhe a sala e clica em **Entrar**. O jogo
   fecha e abre de novo, entrando no jogo do anfitrião.
5. Permita o jogo no Firewall do Windows nos dois PCs (o aviso pode abrir atrás do jogo: Alt+Tab).
6. O anfitrião aperta ✕ para aceitar o pedido de entrada.

Testado até agora: entrar por IP entre um PC e uma máquina virtual, e achar e pedir entrada numa sala pelo F2. Entrar
pelo F2 até os dois no Pod, dois PCs físicos e mais de duas pessoas **não** foram testados.

Guia completo: [docs/COMO_JOGAR_ONLINE.txt](docs/COMO_JOGAR_ONLINE.txt). Passe o IP e a senha da rede do Radmin só para
quem você conhece.

## O que foi testado

O início e a introdução, o Pod, o mapa de fases e a primeira fase (*First Steps*). Terminar uma fase, o placar, a volta
ao Pod e a abertura da seguinte foram conferidos numa fase curta de teste. **As outras fases não foram conferidas.**

Fora desta versão: DLC, mods e tela de troféus.
Idiomas do jogo: inglês, espanhol, francês e português de Portugal (não há português do Brasil).

## Atualizações

A partir da v0.1.1, o launcher procura versão nova neste repositório toda vez que abre, e também quando você pede em
*Avançado* > *Procurar atualizações*. Ele sempre pergunta antes de atualizar; baixa o zip, confere o SHA-256, mantém
saves e configurações e reabre. Depois o jogo é montado de novo uma vez no PREPARAR. A v0.1.0 não se atualiza sozinha:
baixe a versão mais recente à mão.

## Problemas conhecidos

- Fechar a janela no Pod pode perder o progresso da introdução.
- Quedas pontuais de fps; uma queda longa perto da segunda fase da história ainda não tem explicação.
- Às vezes (cerca de 1 em 10 execuções no nosso teste) o rosto do Rei, a casa e uma placa de *First Steps* aparecem sem
  pintura.
- O brilho ao pegar bolhas de pontos sai mais claro e mais azul que no PS3.
- Adesivos trocam por alguns quadros no placar.
- Pequenas diferenças visuais, como o vidro do Pod mais escuro.
- Os avisos do Firewall e do runtime da Microsoft podem ficar atrás de outras janelas e parecer travamento.

## Relatar problemas

No launcher: *Avançado* > *Relatar um problema*. Ele gera um `.zip` com os registros, sem arquivos do jogo nem a sua
licença. Anexe numa [Issue](https://github.com/samuelMadureira23/lbp-port/issues). Veja [CONTRIBUTING.md](CONTRIBUTING.md).

## Sobre este repositório

Aqui ficam o launcher e a receita de montagem. O fonte do runtime e do projeto do jogo
vai dentro do pacote de cada release (`src\`), com as licenças próprias.

## Créditos e licença

- [ps3recomp](https://github.com/sp00nznet/ps3recomp), de sp00nznet (MIT), base do runtime e do recompilador.
- [benjidotsh](https://github.com/benjidotsh), por correções e anotações sobre o LittleBigPlanet (fork do `ps3recomp` e
  `LittleBigRecomp`).

O código deste repositório está sob a [licença MIT](LICENSE). Partes de terceiros mantêm as próprias licenças.

## Aviso legal

Projeto de fã, não oficial, sem vínculo, aprovação ou patrocínio da Sony Interactive Entertainment ou da Media Molecule.
*LittleBigPlanet* e *PlayStation* são marcas dos seus donos. Nenhum arquivo do jogo, firmware ou licença é distribuído
aqui. Você precisa de uma cópia do jogo que seja sua; a montagem acontece no seu PC, a partir dos seus arquivos, para o
seu uso. Não compartilhe os arquivos gerados pela montagem.
