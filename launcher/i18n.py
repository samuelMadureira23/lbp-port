"""Idioma do proprio launcher (19/10, #4535): ingles (padrao desde 02/11, Jogador1) e portugues.

Os textos do launcher sao escritos em portugues e passam por t(); em ingles, t() devolve a traducao desta tabela
(o que faltar aqui continua em portugues). As linhas de log que vem do core.py (conferencias do jogo, do ELF, do exe)
ficam em portugues nesta versao.

DS-3 (21/10): em ingles nao sobra texto da interface sem traducao — nem os que chegam a t() por tabela (rotulo de
opcao, estado 'ativo'/'em breve', nome de botao do controle, nome das abas). O teste (launcher/test_launcher.py,
I18nTests) cobra isso sozinho: texto novo em t() ou em core.SETTINGS/controls reprova ate entrar aqui. O que nao
precisa entrar e' o que se escreve igual em ingles (marca, simbolo, nome impresso no controle): esta em SAME, com o
porque. needs_translation() e' a regra que o teste usa.
"""

LANGS = {"English": "en", "Português": "pt"}

_lang = "en"


def set_lang(code):
    global _lang
    _lang = code if code in LANGS.values() else "en"


def lang():
    return _lang


def t(text):
    if _lang == "en":
        return EN.get(text, text)
    return text


# Textos da interface que ja sao ingles (DS-3): marca, valor tecnico e nome impresso no proprio controle. Sem isto
# o teste cobraria traducao de 'DualShock 4' e de 'LB'. So entra aqui o que se escreve IGUAL nos dois idiomas.
SAME = {
    "Volume",                                                     # T-936: igual em ingles
    "DualShock 4", "DualSense (PS5)", "Xbox / XInput",          # marca
    "720p (1x)", "1440p (2x)", "4K (3x)", "4x", "8x", "16x", "FXAA",   # valor tecnico (a mesma grafia em ingles)
    "A", "B", "X", "Y", "LB", "RB", "LT", "RT", "LS", "RS",     # letras/botoes impressos no controle
    "Menu", "OPTIONS", "SHARE", "CREATE",
    "Vulkan (experimental)",                                    # T-752: nome da API (igual em ingles)
    "L1", "R1", "L2", "R2", "L3", "R3", "START", "SELECT",      # nomes dos botoes do PS3 (iguais em ingles)
}


def needs_translation(text):
    """True se o texto da interface deveria ter traducao: tem letra e nao e' igual em ingles. Regra do teste."""
    return bool(text) and any(c.isalpha() for c in text) and text not in SAME


EN = {
    # T-936 (revisao T-933)
    'Jogo': 'Game',
    'Com o IP do amigo preenchido (Avançado), este PC joga com a Taxa em 60.': "With the friend's IP filled in (Advanced), this PC plays with the Game rate at 60.",
    '0 (mudo)': '0 (muted)',
    'Mais alto = mais nítido, exige uma placa de vídeo mais forte.': 'Higher = sharper, needs a stronger graphics card.',
    '60 é o normal. O jogo roda a lógica pelo quadro, então 30 deixa a luta em câmera lenta (no online, a dos dois). Para passar de 60, use a Taxa de atualização; com a Taxa em 120, o limite fica desligado e vale a Taxa.': '60 is normal. The game runs its logic per frame, so 30 puts the fight in slow motion (online, for both players). To go above 60, use the Game rate; with the Game rate at 120 this limit is off and the rate applies.',
    'O jogo passa a calcular e desenhar 120 vezes por segundo em vez de 60. Não é geração de quadro: cada quadro é real e o controle responde mais rápido. Se o seu PC não sustentar 120 quadros por segundo, o jogo inteiro roda em câmera lenta (não é defeito); nesse caso volte para 60. No online, os dois jogadores devem usar a mesma Taxa: misturado funciona, mas câmera, poses e o chefe do cenário podem diferir; e se um dos PCs não sustentar 120, a luta dos dois fica em câmera lenta. Com o IP do amigo preenchido (Avançado), este PC joga com a Taxa em 60.': "The game computes and draws 120 times per second instead of 60. It is not frame generation: every frame is real and the controls respond faster. If your PC cannot hold 120 frames per second, the whole game runs in slow motion (not a bug); if that happens, go back to 60. Online, both players should use the same Game rate: mixed rates work, but the camera, poses and the stage boss may differ; and if one of the PCs cannot hold 120, the fight slows down for both. With the friend's IP filled in (Advanced), this PC plays with the Game rate at 60.",
    'Mods (em breve)': 'Mods (coming soon)',
    'Escolha a pasta do seu jogo para ver os troféus.': 'Choose your game folder to see the trophies.',
    'Escolher a pasta do jogo': 'Choose the game folder',
    'Testar a conexão das atualizações': 'Test the update connection',
    'Deixe vazio: o jogo procura a sala sozinho. Use só se a sala não aparecer em Procurar salas (F3 no jogo). IP do amigo = o IP, na rede local ou na VPN de jogos, do PC que criou a sala.': "Leave empty: the game finds the room by itself. Use it only if the room does not show up in Find rooms (F3 in game). Friend's IP = the IP, on the local network or the gaming VPN, of the PC that created the room.",
    'Limpar o cache do jogo (user\\cache): o jogo refaz na próxima vez que jogar': 'Clear the game cache (user\\cache): the game rebuilds it the next time you play',
    'Limpar cache de shaders: compila de novo da próxima vez que jogar (alguns minutos)': 'Clear the shader cache: they are compiled again the next time you play (a few minutes)',
    'Recompilar shaders agora: compila todos antes de jogar': 'Recompile shaders now: compiles them all before playing',
    'Relatar problema (junta os logs, sem dados pessoais)': 'Report a problem (collects the logs, no personal data)',
    'Vou preparar o jogo com a SUA cópia. Só na primeira vez: eu faço tudo em ordem e só paro se precisar de você.': 'I will prepare the game with YOUR copy. Only the first time: I do everything in order and only stop if I need you.',
    "Não foi possível concluir a recuperação automática. Feche o jogo e restaure este backup conferido: {p}": "Automatic recovery could not be completed. Close the game and restore this verified backup: {p}",
    "Nenhum save anterior existia.": "There was no previous save.",
    "Este backup contém apenas arquivos de recuperação; escolha um backup completo.": "This backup only contains recovery files; choose a complete backup.",
    "Ainda não há backup conferido para este perfil.": "There is no verified backup for this profile yet.",
    "A pasta do save ou do backup contém um link. Use uma pasta normal.": "The save or backup folder contains a link. Use a regular folder.",
    "Ainda não há save neste perfil. Abra e feche o jogo primeiro.": "This profile has no save yet. Open and close the game first.",
    "O save contém um arquivo não reconhecido.": "The save contains an unrecognized file.",
    "Não encontrei DATA.BIN neste perfil.": "DATA.BIN was not found in this profile.",
    "A pasta de backup precisa ficar separada do save.": "The backup folder must be separate from the save.",
    "Feche o jogo antes de alterar ou restaurar o save.": "Close the game before changing or restoring the save.",
    "O save mudou durante a cópia. Nada foi alterado; tente novamente.": "The save changed during copying. Nothing was changed; try again.",
    "Escolha um backup deste perfil.": "Choose a backup for this profile.",
    "O backup não passou na conferência. O save atual foi preservado.": "The backup failed verification. Your current save was preserved.",
    "O save restaurado não passou na conferência.": "The restored save failed verification.",
    # T-848: gerenciador de mods na tela inicial
    "Mods": "Mods", "Ligado": "Enabled", "Nome": "Name", "Pasta": "Folder",
    "Sim": "Yes", "Não": "No",
    "Estado": "Status", "Desligado": "Disabled", "Ligar": "Enable", "Desligar": "Disable",
    "Voltar ao original": "Restore original game",
    "Instalar pasta...": "Install folder...", "Instalar .zip...": "Install .zip...",
    "Atualizar lista": "Refresh list", "Nenhum mod instalado": "No mods installed",
    "Ligar / desligar": "Enable / disable", "Subir": "Move up", "Descer": "Move down",
    "Remover...": "Remove...", "Automático": "Automatic",
    "Prioridade: o primeiro mod ligado ganha quando há arquivos repetidos.":
        "Priority: the first enabled mod wins when files overlap.",
    "Estamos trabalhando na criação e instalação de mods. Aguarde novidades!":
        "We're working on creating and installing mods. Stay tuned!",
    "Prepare o jogo para instalar mods.": "Prepare the game to install mods.",
    "Feche o jogo antes de alterar os mods.": "Close the game before changing mods.",
    "Este mod é gerado automaticamente ao juntar os personagens extras.":
        "This mod is generated automatically when combining extra characters.",
    "Remover mod": "Remove mod", "Enviar para a Lixeira": "Send to Recycle Bin",
    "Enviar '{nome}' para a Lixeira?": "Send '{nome}' to the Recycle Bin?",
    "Escolha a pasta do mod": "Choose the mod folder", "Escolha o arquivo .zip do mod": "Choose the mod .zip file",
    "Atualizando mods...": "Updating mods...", "Mods atualizados.": "Mods updated.",
    "Substituir mod": "Replace mod", "Substituir": "Replace", "Instalação cancelada.": "Installation cancelled.",
    "'{nome}' já está instalado. Enviar a cópia anterior para a Lixeira e instalar esta?":
        "'{nome}' is already installed. Send the previous copy to the Recycle Bin and install this one?",
    "O arquivo .zip está danificado ou não é compatível.": "The .zip file is damaged or unsupported.",
    "Caminho inválido no mod.": "Invalid path in the mod.",
    "Nome de pasta reservado. Escolha outro nome para o mod.": "Reserved folder name. Choose another name for the mod.",
    "A Lixeira do Windows não está disponível.": "The Windows Recycle Bin is unavailable.",
    "Não foi possível enviar o mod para a Lixeira.": "Could not send the mod to the Recycle Bin.",
    "A pasta de mods contém um link. Use uma pasta normal.": "The mods folder contains a link. Use a regular folder.",
    "O mod não foi encontrado. Atualize a lista.": "Mod not found. Refresh the list.",
    "Escolha uma pasta de mod fora da instalação do jogo.": "Choose a mod folder outside the game installation.",
    "O mod contém um link. Use arquivos e pastas normais.": "The mod contains a link. Use regular files and folders.",
    "Escolha uma pasta ou um arquivo .zip.": "Choose a folder or a .zip file.",
    "O arquivo .zip contém caminhos repetidos.": "The .zip file contains duplicate paths.",
    "O arquivo .zip está vazio.": "The .zip file is empty.",
    "Os mods foram alterados, mas não foi possível juntar os personagens extras.":
        "Mods were changed, but the extra characters could not be combined.",
    "A ferramenta de junção não está neste pacote. Use o Mod Studio para juntar os personagens extras antes de jogar.":
        "The combining tool is not included in this package. Use Mod Studio to combine extra characters before playing.",
    # janela e paginas
    "LittleBigPlanet — port para PC": "LittleBigPlanet — PC port",
    "Início": "Home", "Preparar": "Prepare", "Gráficos": "Graphics", "Controles": "Controls",
    "LAN": "LAN", "Avançado": "Advanced", "Idioma": "Language",
    "Salvar": "Save", "Salvo.": "Saved.", "Há mudanças não salvas.": "There are unsaved changes.",
    # Inicio
    "Port para PC (NPUA80472, versão 01.30). Use a SUA cópia do jogo.":
        "PC port (NPUA80472, version 01.30). Use YOUR copy of the game.",
    "Pasta do jogo:": "Game folder:", "Escolher...": "Browse...",
    "JOGAR": "PLAY", "JOGAR LAN": "PLAY LAN", "ONLINE (LAN)": "ONLINE (LAN)", "OPÇÕES": "OPTIONS", "PASTA DO JOGO": "GAME FOLDER", "‹ VOLTAR": "‹ BACK",
    "1ª vez? Vá à página 'Preparar'. Depois, o 'Open Launcher.exe' abre direto com o que está salvo.":
        "First time? Go to the 'Prepare' page. After that, 'Open Launcher.exe' starts the game directly with your saved settings.",
    "Pasta do jogo digital (NPUA80472, com USRDIR dentro)": "Digital game folder (NPUA80472, with USRDIR inside)",
    "Pronto para jogar.": "Ready to play.", "Falta:": "Missing:",
    "escolher a pasta do jogo": "choose the game folder",
    "decriptar e conferir o EBOOT (aba Preparar)": "decrypt and check the EBOOT (Prepare page)",
    "gerar e compilar o port (aba Preparar)": "generate and build the port (Prepare page)",
    # Preparar
    "Montar o port com o SEU jogo (só na 1ª vez). Siga os botões em ordem.":
        "Build the port from YOUR game (first time only). Follow the buttons in order.",
    "1) Conferir o jogo": "1) Check the game", "2) Como decriptar": "2) How to decrypt",
    "3) Conferir ELF": "3) Check the ELF", "4) Ferramentas": "4) Tools",
    "5) Gerar e compilar": "5) Generate and build", "6) Conferir o exe": "6) Check the exe",
    "7) Versão 01.30": "7) Version 01.30", "8) Conferir ELF 01.30": "8) Check 01.30 ELF",
    # T-666 (item 12): os botoes do Avancado do Preparar, sem numero e sem jargao
    "Reparar (só se pedirem): cada botão refaz uma parte só.": "Repair (only if asked): each button redoes one part only.",
    "Conferir o jogo": "Check the game", "Reler o jogo": "Re-read the game",
    "Conferir os programas": "Check the programs", "Montar de novo": "Build again",
    "Conferir o jogo montado": "Check the built game", "Escolher a 01.30": "Choose the 01.30 version",
    "Reler a 01.30": "Re-read the 01.30 version", "Ajuda: decriptar com o RPCS3": "Help: decrypting with RPCS3",
    "Opcional: com a versão 01.30, faça 7 e 8 antes do 5 (o 5 gera o 01.30 e o 01.30).":
        "Optional: with the 01.30 version, do 7 and 8 before 5 (step 5 builds both 01.30 and 01.30).",
    "Pasta da versão 01.30 (no RPCS3: dev_hdd0/game/NPUA80472)": "01.30 version folder (in RPCS3: dev_hdd0/game/NPUA80472)",
    "  Update salvo. Clique em PREPARAR O JOGO: o launcher decripta o EBOOT do update sozinho (o botão Reler a 01.30 só serve se você já tem o .elf).":
        "  Update saved. Click PREPARE THE GAME: the launcher decrypts the update's EBOOT by itself (the Re-read the 01.30 version button is only for when you already have the .elf).",
    "  Escolha antes a pasta da versão 01.30 (botão Escolher a 01.30).": "  Choose the 01.30 version folder first (Choose the 01.30 button).",
    "EBOOT do update decriptado (.elf)": "Decrypted update EBOOT (.elf)",
    "  Pronto: clique em PREPARAR O JOGO para montar o exe da 01.30.":
        "  Done: click PREPARE THE GAME to build the 01.30 exe.",
    "conferir o ELF da versão 01.30 (aba Preparar)": "check the 01.30 version ELF (Prepare page)",
    "Nada é baixado nem instalado automaticamente. A pasta do jogo é a escolhida na página Início.":
        "Nothing is downloaded or installed automatically. The game folder is the one chosen on the Home page.",
    "Conferindo o jogo (lê o EBOOT.BIN, pode levar alguns segundos)...":
        "Checking the game (reads EBOOT.BIN, may take a few seconds)...",
    "EBOOT decriptado (.elf)": "Decrypted EBOOT (.elf)", "Todos": "All files",
    "  Tudo pronto para compilar.": "  Everything is ready to build.",
    # Instalar o que falta (T-366)
    "Instalar o que falta": "Install missing programs",
    "  Nada falta: todas as ferramentas já estão no PC.": "  Nothing is missing: all the tools are already on this PC.",
    "  Vai instalar (só fontes oficiais):": "  Will install (official sources only):",
    "  O winget não foi encontrado neste PC (precisa do Windows 10 atualizado). Faltam estes; baixe só dos sites oficiais:":
        "  winget was not found on this PC (it needs an up-to-date Windows 10). These are missing; download them only from the official sites:",
    "  - {nome}: {id}  [origem: {origem}; tamanho: {tamanho}]": "  - {nome}: {id}  [source: {origem}; size: {tamanho}]",
    "  Modo --simular: nada será instalado; só os comandos aparecem.":
        "  --simular mode: nothing will be installed; only the commands are shown.",
    "Instalar agora?": "Install now?",
    "Isto baixa e instala programas e aceita os termos de licença de cada um (o instalador pode pedir permissão de administrador).":
        "This downloads and installs programs and accepts each one's license terms (the installer may ask for administrator permission).",
    "  Instalação cancelada.": "  Installation cancelled.",
    "  {nome}: sem winget; baixe do site oficial: {url}": "  {nome}: no winget; download from the official site: {url}",
    "  SIMULAR ({i}/{n}) {cmd}": "  SIMULATE ({i}/{n}) {cmd}",
    "     erro ao rodar o winget: {erro}": "     error running winget: {erro}",
    "(se o LLVM portátil falhar: o pacote completo do LLVM pelo winget, ~4 GB)":
        "(if the portable LLVM fails: the full LLVM package from winget, ~4 GB)",
    "     O LLVM portátil não deu certo; tentando o pacote completo do LLVM pelo winget.":
        "     The portable LLVM did not work; trying the full LLVM package from winget.",
    "LLVM portátil {versao}": "Portable LLVM {versao}",
    "MSVC/SDK portáteis": "Portable MSVC/SDK",
    "~0,4 GB no disco (baixa ~0,1 GB)": "~0.4 GB on disk (downloads ~0.1 GB)",
    "Microsoft (servidor do Visual Studio)": "Microsoft (Visual Studio server)",
    "licença (aceita ao instalar): {url}": "license (accepted when installing): {url}",
    "(se as peças portáteis falharem: o Visual Studio Build Tools pelo winget, ~3 GB)":
        "(if the portable parts fail: Visual Studio Build Tools from winget, ~3 GB)",
    "     As peças portáteis do MSVC não deram certo; tentando o Visual Studio Build Tools pelo winget.":
        "     The portable MSVC parts did not work; trying Visual Studio Build Tools from winget.",
    "~0,25 GB no disco (baixa ~1 GB)": "~0.25 GB on disk (downloads ~1 GB)",
    "LLVM Project (release oficial no GitHub)": "LLVM Project (official GitHub release)",
    "  Ainda falta: {lista}. Feche e abra o launcher (o PATH muda) e clique em Conferir os programas de novo.":
        "  Still missing: {lista}. Close and reopen the launcher (PATH changes) and click Check the programs again.",
    "  Pouco espaço livre em {disco}: instalar tudo precisa de ~{precisa} GB e há só {livre} GB "
    "(faltam ~{falta} GB). Libere espaço e clique de novo; nada foi instalado.":
        "  Low free space on {disco}: installing everything needs ~{precisa} GB and only {livre} GB are free "
        "(~{falta} GB short). Free up space and click again; nothing was installed.",
    "  Pouco espaço livre em {disco}: {nome} precisa de ~{precisa} GB e há só {livre} GB "
    "(faltam ~{falta} GB). Libere espaço e clique de novo; o resto não foi instalado.":
        "  Low free space on {disco}: {nome} needs ~{precisa} GB and only {livre} GB are free "
        "(~{falta} GB short). Free up space and click again; the rest was not installed.",
    "  Passos com comando concluídos.": "  All steps with a command finished.",
    # Opcoes
    "'em breve' = guardado, mas o jogo ainda não lê; 'próximo build' = já existe no port, mas não no exe "
    "instalado. Clique em Salvar (embaixo) para guardar.":
        "'coming soon' = saved, but the game does not read it yet; 'next build' = the port has it, but the installed "
        "exe does not. Click Save (bottom) to keep your changes.",
    "ativo": "active", "em breve": "coming soon", "próximo build": "next build",
    # T-666 (item 15): a coluna de estado em palavras de quem joga
    "depois de Montar de novo": "after Build again", "ainda não": "not yet",
    "'depois de Montar de novo' = o port já tem a opção, mas o jogo montado no seu PC ainda não; 'ainda não' = fica guardada, o jogo ainda não usa.":
        "'after Build again' = the port already has the option, but the game built on your PC does not yet; 'not yet' = it is saved, the game does not use it yet.",
    "Resolução interna e filtro: mais alto = mais nítido, exige uma placa de vídeo mais forte.":
        "Internal resolution and filter: higher = sharper, needs a stronger GPU.",
    "'próximo build' = já existe no port, mas não no exe instalado; 'em breve' = guardado, mas o jogo ainda não lê.":
        "'next build' = the port has it, but the installed exe does not; 'coming soon' = saved, but the game does not read it yet.",
    "Online": "Online", "Nick (seu nome no online)": "Nick (your online name)",
    # Online pelo launcher (T-411)
    "Seu apelido": "Your nickname", "IP do amigo": "Friend's IP", "Meu IP": "My IP", "Detectar": "Detect", "Log de diagnóstico do online": "Online diagnostic log",
    "Ligue só se achar um erro no online: o jogo grava mais detalhes da rede no user\\logs\\last_run.log da próxima vez que jogar (o arquivo fica maior). Depois mande esse arquivo e desligue.":
        "Turn on only if you find an online bug: the game writes more network details to user\\logs\\last_run.log the next time you play (the file gets bigger). Then send that file and turn it off.",
    # T-246: botao Abrir/Fechar servidor (so no PC do anfitriao)
    "Não achei o Radmin VPN neste PC (nenhum IP 26.x.x.x): abra o Radmin VPN e entre na rede.": "I could not find Radmin VPN on this PC (no 26.x.x.x IP): open Radmin VPN and join the network.",
    "A porta {porta} já está em uso por outro programa ({onde}). Feche-o e tente de novo.": "Port {porta} is already used by another program ({onde}). Close it and try again.",
    "O servidor está escutando fora do Radmin ({onde}, porta {porta}). Fechei o servidor por segurança.": "The server is listening outside Radmin ({onde}, port {porta}). I closed the server to be safe.",
    "O servidor não abriu a tempo. Os registros ficam em work\\ext\\psnr e work\\ext\\refresh-v2.22.0\\srv.": "The server did not open in time. The logs are in work\\ext\\psnr and work\\ext\\refresh-v2.22.0\\srv.",
    "Não consegui abrir o servidor: {erro}": "I could not open the server: {erro}",
    "O host '{apelido}' ainda não entrou no jogo (o servidor dele não o vê). Peça para ele abrir o jogo e chegar ao Pod, e tente de novo.":
        "The host '{apelido}' has not entered the game yet (their server does not see them). Ask them to open the game and reach the Pod, then try again.",
    "No jogo agora, como o servidor vê (o amigo digita o seu apelido exatamente assim): {nomes}":
        "In the game now, as the server sees it (your friend types your nickname exactly like this): {nomes}",
    "No jogo agora: ninguém ainda. Abra o jogo e chegue ao Pod; o seu apelido aparece aqui.":
        "In the game now: nobody yet. Open the game and reach the Pod; your nickname shows up here.",
    "Não consegui abrir o servidor do anfitrião: {motivo}": "Could not open the host's server: {motivo}",
    "O servidor ainda está abrindo (falta: {falta}). Confiro de novo sozinho.":
        "The server is still starting (missing: {falta}). I will check again on my own.",
    "O servidor ainda está abrindo. Espere alguns segundos e clique em jogar de novo.":
        "The server is still starting. Wait a few seconds and click play again.",
    "O servidor está fechado. Como anfitrião, clique em Abrir servidor antes de jogar: o amigo só entra com ele no ar.": "The server is closed. As the host, click Open server before playing: your friend can only join while it is up.",
    "Se o Windows perguntar sobre o firewall, não clique em Permitir ainda: isso liberaria o programa para qualquer origem, não só para o Radmin. Como liberar só o Radmin ainda está sendo decidido.": "If Windows asks about the firewall, do not click Allow yet: that would open the program to any source, not only to Radmin. How to allow only Radmin is still being decided.",
    "Servidor: fechado": "Server: closed",
    "Servidor: aberto em {ip}": "Server: open on {ip}",
    "Servidor: erro — {motivo}": "Server: error — {motivo}",
    "Abrir servidor": "Open server",
    "Fechar servidor": "Close server",
    "Abrindo o servidor...": "Opening the server...",
    "Jogar online": "Play online",
    "Jogar online (Radmin VPN)": "Play online (Radmin VPN)",
    "IP do host no Radmin (26.x.x.x)": "Host's Radmin IP (26.x.x.x)",
    "IP do host": "Host IP",
    "Conferindo o servidor do host...": "Checking the host's server...",
    "Os dois PCs no mesmo grupo do Radmin VPN. O host liga o servidor no PC dele; aqui, digite o IP do host no Radmin (26.x.x.x) e o seu apelido. Os dois precisam do mesmo jogo (01.30) e da mesma versão deste launcher.": "Both PCs in the same Radmin VPN network. The host turns on the server on their PC; here, type the host's Radmin IP (26.x.x.x) and your nickname. Both need the same game (01.30) and the same version of this launcher.",
    "Apelido inválido: use de 3 a 16 letras, números, - ou _, começando por letra.": "Invalid nickname: use 3 to 16 letters, digits, - or _, starting with a letter.",
    "O servidor do host está limitando os pedidos de conta. Espere alguns minutos e tente de novo.":
        "The host's server is limiting account requests. Wait a few minutes and try again.",
    "Este PC não está na rede do host: abra o Radmin VPN, entre na mesma rede e tente de novo.":
        "This PC is not on the host's network: open Radmin VPN, join the same network and try again.",
    "IP do host inválido: use o IP do host no Radmin (26.x.x.x), também no PC do próprio host.": "Invalid host IP: use the host's Radmin IP (26.x.x.x), also on the host's own PC.",
    "Como anfitrião, use o seu IP do Radmin (26.x.x.x) e não 127.0.0.1: com 127.0.0.1 o amigo não consegue entrar.":
        "As the host, use your Radmin IP (26.x.x.x), not 127.0.0.1: with 127.0.0.1 your friend cannot join.",
    "Um cria a sala no F3; os outros abrem Procurar salas.":
        "One player creates the room in F3; the others open Search rooms.",
    "Avançado (só se a sala não aparecer)": "Advanced (only if the room does not show up)",
    # Online sem F3 (T-530)
    "Criar sala": "Create room", "Salas na rede": "Rooms on the network", "Entrar": "Join", "Cheia": "Full",
    # Servidor de salas (T-621)
    "Servidor de salas": "Rooms server", "Salas do servidor": "Rooms on the server",
    "Vazio = salas da rede local (ou da LAN virtual). Preenchido (host:porta) = a lista e as salas vêm desse servidor.":
        "Empty = rooms on the local network (or the virtual LAN). Filled in (host:port) = the list and the rooms come from this server.",
    "Mesma rede: é só Criar sala / Entrar. Pela internet: os dois PCs precisam do mesmo programa de LAN virtual (uma VPN de jogos) ligado. Partida pela internet sem ele ainda não existe.":
        "Same network: just Create room / Join. Over the internet: both PCs need the same virtual LAN app (a gaming VPN) turned on. Internet matchmaking without it is not available yet.",
    "JOGAR COM AMIGOS": "PLAY WITH FRIENDS",
    "Servidor de salas inválido (use host:porta, ex.: 127.0.0.1:8795).":
        "Invalid rooms server (use host:port, e.g. 127.0.0.1:8795).",
    "O servidor de salas {s} não respondeu ({e}).": "The rooms server {s} did not answer ({e}).",
    "Nenhuma sala no servidor ainda. Peça ao amigo para clicar em Criar sala.":
        "No rooms on the server yet. Ask your friend to click Create room.",
    "Nome de sala inválido.": "Invalid room name.",
    "Abrir sem sala (F3 no jogo)": "Open without a room (F3 in game)",
    "Jogo aberto: a lista de salas volta quando ele fechar.": "Game open: the room list comes back when it closes.",
    "Não deu para procurar salas ({e}). Feche o jogo, se estiver aberto.":
        "Could not search for rooms ({e}). Close the game if it is open.",
    "Nenhuma sala ainda. Peça ao amigo para clicar em Criar sala. Os dois PCs precisam estar na mesma rede "
    "ou ligados no mesmo programa de LAN virtual. Se a sala dele não aparecer, o Firewall do Windows pode estar bloqueando o jogo: na "
    "1ª vez que o jogo abrir, permita o acesso (redes privadas e públicas).":
        "No rooms yet. Ask your friend to click Create room. Both PCs must be on the same network or on the same virtual LAN app. If the room still does not show up, Windows Firewall may be blocking the game: the first time the game opens, allow access (private and public networks).",
    "Jogo aberto: a sala é criada sozinha quando o jogo chegar ao menu.":
        "Game open: the room is created by itself when the game reaches the menu.",
    "Jogo aberto: ele entra na sala sozinho quando chegar ao menu.":
        "Game open: it joins the room by itself when it reaches the menu.",
    # Atualizacao e versao dentro do launcher (T-411)
    "Normal": "Normal", "Estável": "Stable", "Experimental": "Experimental",
    "Procurar atualizações": "Check for updates", "Atualizar": "Update", "Baixando": "Downloading",
    "Feche o jogo antes de atualizar.": "Close the game before updating.",
    "Já estava tudo atualizado.": "Everything was already up to date.",
    "Você está na versão mais recente.": "You are on the latest version.",
    "Você está na versão mais recente": "You are on the latest version",
    "{v} disponível": "{v} available",
    "Atualizar · {v} disponível": "Update · {v} available",
    "Procurando versão nova...": "Checking for a new version...",
    "Não deu para ver se há versão nova (sem internet?).": "Could not check for a new version (no internet?).",
    "Atualização disponível": "Update available",
    "Há uma versão nova do port: {new} (você tem {cur}).": "A new version of the port is out: {new} (you have {cur}).",
    "Novidades:": "What's new:",
    "Quer atualizar agora? O launcher baixa, confere o download e reabre sozinho. Seus saves e configurações ficam. Depois o jogo é montado de novo uma vez (os programas são reaproveitados).":
        "Update now? The launcher downloads it, checks the download and restarts by itself. Your saves and settings stay. Then the game is built again once (the programs are reused).",
    "Agora não": "Not now",
    "Pronto: {n} atualização(ões) aplicada(s).": "Done: {n} update(s) applied.",
    "Feche e abra o launcher de novo para usar o que mudou.": "Close and reopen the launcher to use what changed.",
    "Reiniciando o launcher...": "Restarting the launcher...",
    "Versão instalada: {v}": "Installed version: {v}",
    "O código do port mudou: quando o launcher reabrir, clique em PREPARAR O JOGO para montar o jogo de novo.":
        "The port's code changed: when the launcher reopens, click PREPARE THE GAME to build the game again.",
    "Esta é a pasta de desenvolvimento (git): atualize pelo git, não pelo launcher.":
        "This is the development folder (git): update it with git, not with the launcher.",
    "Não atualizou:": "Update failed:",
    "Atalhos .bat antigos guardados em user\\bat_antigos (agora é tudo pelo launcher).":
        "Old .bat shortcuts moved to user\\bat_antigos (everything is in the launcher now).",
    "Versão do jogo": "Game version", "01.30 (recomendado)": "01.30 (recommended)",
    "01.30 (sem update)": "01.30 (no update)",
    "Ver o log do online (user\\logs\\online.log)": "Open the online log (user\\logs\\online.log)",
    "Deixe vazio: o jogo procura a sala sozinho. Use só se a sala não aparecer em Procurar salas "
    "(IP do amigo = o IP, na rede local ou na VPN de jogos, do PC que criou a sala). "
    "Com o IP do amigo preenchido, este PC joga com a Taxa em 60.":
        "Leave empty: the game finds the room by itself. Use only if the room does not show up in Search rooms "
        "(Friend's IP = the IP, on the local network or the gaming VPN, of the PC that created the room). "
        "With the friend's IP filled in, this PC plays with the Game rate at 60.",
    # T-702: botao unico (o online e o JOGAR normal + F3 no jogo)
    "Para jogar com um amigo: clique em JOGAR. No jogo, aperte F3 e vá na aba Online: um cria a sala (Criar sala) e o "
    "outro entra (Procurar salas, ou Entrar por IP). Os dois PCs precisam estar na mesma rede ou no mesmo programa de LAN "
    "virtual (uma VPN de jogos).":
        "To play with a friend: click PLAY. In the game, press F3 and go to the Online tab: one creates the room (Create room) "
        "and the other joins (Search rooms, or Join by IP). Both PCs must be on the same network or the same virtual LAN "
        "program (a gaming VPN).",
    "No online, os dois jogadores devem usar a mesma Taxa: misturado funciona, mas câmera, poses e o chefe do cenário "
    "podem diferir.":
        "Online, both players should use the same Game rate: mixed rates work, but the camera, poses and the stage boss "
        "may differ.",
    "Apelido inválido: 3 a 16 letras, números, - ou _, começando por letra.":
        "Invalid nickname: 3 to 16 letters, digits, - or _, starting with a letter.",
    "Meu IP inválido (o seu na rede local ou na VPN de jogos).": "My IP is invalid (yours on the local network or the gaming VPN).",
    "IP do amigo inválido (o dele na rede local ou na VPN de jogos).": "Friend's IP is invalid (theirs on the local network or the gaming VPN).",
    "O IP do amigo é igual ao seu: use o IP do OUTRO PC.":
        "Friend's IP is the same as yours: use the OTHER PC's IP.",
    "Não achei o IP da rede local nem de uma VPN de jogos (LAN virtual). Ligue a VPN e digite o seu IP.":
        "Could not find a local network or gaming VPN (virtual LAN) IP. Turn the VPN on and type your IP.",
    "Jogo aberto (online): no jogo, F3 → Criar sala ou Procurar salas.":
        "Game started (online): in the game, F3 → Create room or Search rooms.",
    "Preparando os shaders": "Preparing shaders", "Preparando os shaders...": "Preparing shaders...", "de": "of",
    "Falta cerca de": "About", "Pronto.": "Done.", "Jogar mesmo assim": "Play anyway", "Cancelar": "Cancel",
    "Os shaders necessários para jogar estão prontos. Você já pode jogar; o resto continua carregando em segundo plano.":
        "The shaders needed to play are ready. You can play now; the rest keeps loading in the background.",
    "Jogar agora": "Play now",
    "Pode jogar em cerca de": "You can play in about", "Pode jogar em menos de 1 min": "You can play in under 1 min",
    "Quase pronto para jogar...": "Almost ready to play...", "Calculando o tempo...": "Estimating the time...",
    "O resto termina em cerca de": "The rest finishes in about",
    "Abrindo o jogo... Os shaders restantes continuam sendo preparados em segundo plano.":
        "Opening the game... the remaining shaders keep preparing in the background.",
    "Os shaders restantes continuam em segundo plano.": "The remaining shaders keep preparing in the background.",
    "Só na 1ª vez (ou depois de atualizar o port ou o driver). Assim a partida não trava compilando.\nSe parar no meio, "
    "na próxima vez continua de onde parou.":
        "Only the first time (or after updating the port or the driver), so matches don't stutter compiling.\n"
        "If you stop halfway, next time it continues where it left off.",
    "Cancelado. Na próxima vez os shaders continuam de onde pararam.":
        "Cancelled. Next time the shaders continue where they left off.",
    "O jogo anterior ainda está aberto. Fechar e abrir de novo?": "The previous game is still open. Close it and open again?",
    "Fechando o jogo anterior...": "Closing the previous game...",
    "Não consegui fechar o jogo anterior. Feche-o e tente de novo.": "Could not close the previous game. Close it and try again.",
    "Nick inválido: 3 a 16 letras, números, - ou _, começando por letra.":
        "Invalid nick: 3 to 16 letters, digits, - or _, starting with a letter.",
    "Sala e IP do amigo: no jogo, tecla F3. Seu nick é o nome da sua sala: quem entra digita o nick de quem criou.": "Room and friend's IP: in the game, F3 key. Your nick is your room's name: whoever joins types the creator's nick.",
    "No jogo · F3 menu · F9 fps":
        "In game · F3 menu · F9 fps",
    # T-709 (14/11): sem aba Online; apelido no Inicio, IPs no Avancado
    "Apelido": "Nickname", "Sem apelido": "No nickname", "Mudar apelido": "Change nickname", "Definir apelido": "Set nickname",
    "Seu apelido no online (o nome que os outros jogadores veem):": "Your online nickname (the name other players see):",
    "Online (só se a sala não aparecer)": "Online (only if the room does not show up)",

    "Avisos de troféu": "Trophy notifications", "Pular a abertura (direto ao PRESS START)": "Skip the intro (straight to PRESS START)",
    "Carregamento": "Loading", "Abertura e carregamento": "Startup and loading",
    "Carregamento rápido": "Fast loading", "Guardar cache entre partidas": "Keep cache between sessions",
    "Ligado: abre direto na tela PRESS START, sem aviso de saúde, logos nem filme (a tela fica preta uns 12 segundos enquanto o jogo carrega). Desligado: abertura como no PS3, com avisos, logos e o filme. Com o título parado, o filme ainda passa.":
        "On: opens straight on the PRESS START screen, with no health warning, logos or movie (the screen stays black for about 12 seconds while the game loads). Off: the intro plays as on the PS3, with warnings, logos and the movie. If the title screen sits idle, the movie still plays.",
    "Encurta as telas de carregamento antes da fase e nos menus. Dentro da fase nada muda, nem no online.":
        "Shortens the loading screens before a level and in the menus. Nothing changes inside the level, online included.",
    "O jogo monta um cache no disco a cada vez que você joga. Ligado, ele fica guardado para a próxima vez se o jogo for fechado normalmente; se o jogo travar ou for fechado à força, o cache é apagado e refeito como antes.":
        "The game builds a cache on disk every session. When on, it is kept for next time if the game was closed normally; if the game crashes or is force-closed, the cache is deleted and rebuilt as before.", "Troféus": "Trophies", "Bronze": "Bronze", "Platina": "Platinum", "Ouro": "Gold", "Prata": "Silver",
    "{n} de {m} troféus ({p}%)": "{n} of {m} trophies ({p}%)", "Troféu oculto": "Hidden trophy", "Troféu {n}": "Trophy {n}",
    "A descrição aparece quando você pega este troféu.": "The description shows up when you earn this trophy.",
    "Bloqueado": "Locked",
    "Escolha a pasta do seu jogo (botão PASTA DO JOGO na tela inicial) para ver os troféus.": "Choose your game folder (the GAME FOLDER button on the home screen) to see the trophies.",
    "Não achei os troféus do seu jogo. Clique em PREPARAR O JOGO na tela inicial: a lista vem do próprio jogo, que você mesmo escolheu.": "I could not find your game's trophies. Click PREPARE THE GAME on the home screen: the list comes from your own game files.",
    "Não consegui ler o arquivo de troféus do seu jogo (TROPHY.TRP). Confira se a pasta do jogo está completa.": "I could not read your game's trophy file (TROPHY.TRP). Check that the game folder is complete.",
    "Mostrar rede (ping e conexão)": "Show network (ping and connection)", "Canto da rede na tela": "On-screen network corner",
    "Canto do fps na tela": "On-screen fps corner", "Só no título da janela": "Window title only",
    "Na tela: só fps": "On screen: fps only", "Na tela: fps + gráfico": "On screen: fps + graph",
    "Na tela: completo": "On screen: full", "Superior esquerdo": "Top left", "Superior direito": "Top right",
    "Inferior esquerdo": "Bottom left", "Inferior direito": "Bottom right",
    "Controles": "Controls", "Áudio": "Audio", "Tipo de controle": "Controller type", "Automático": "Automatic",
    "TECLADO": "KEYBOARD", "CONTROLE": "CONTROLLER", "Padrão": "Default", "aperte a tecla…": "press a key…",
    "Clique na tecla de um botão e aperte a tecla nova. O teclado vale quando não há controle ligado na porta 1.":
        "Click a button's key and press the new key. The keyboard is used when no controller is on port 1.",
    "Aperte o botão novo para": "Press the new button for",
    "(no controle, ou clique no botão do desenho; clique de novo no mesmo para cancelar).":
        "(on the controller, or click the button on the drawing; click the same one again to cancel).",
    "Clique num botão do desenho para trocar a função dele.": "Click a button on the drawing to change its function.",
    "Pular": "Jump",
    "Mover": "Move", "Analógico esq. ↑": "Left stick ↑", "Analógico esq. ↓": "Left stick ↓",
    "Analógico esq. ←": "Left stick ←", "Analógico esq. →": "Left stick →", "Analógico dir. ↑": "Right stick ↑",
    "Analógico dir. ↓": "Right stick ↓", "Analógico dir. ←": "Right stick ←", "Analógico dir. →": "Right stick →",
    "Teclado": "Keyboard", "Direcional": "D-pad", "FUNÇÃO NO JOGO": "IN-GAME ACTION", "BOTÃO": "BUTTON",
    # T-916 / T-926: icones de botao no jogo (teclado, Xbox 360, PS3)
    "Ícones de botão no jogo": "Button icons in game", "Sempre as teclas": "Always the keys",
    "Sempre os botões do PS3": "Always the PS3 buttons", "Sempre os botões do Xbox 360": "Always the Xbox 360 buttons",
    "Automático (o último usado)": "Automatic (the last one used)",
    "Automático: o jogo mostra os botões do que você usou por último: as teclas no teclado, os do Xbox 360 num controle Xbox, os do PS3 num DualShock ou DualSense.":
        "Automatic: the game shows the buttons of what you used last: the keys on the keyboard, the Xbox 360 ones on an Xbox controller, the PS3 ones on a DualShock or DualSense.",
    # T-924: o teclado de menu
    "Teclado no menu": "Keyboard in menus", "Enter confirma, Esc volta": "Enter confirms, Esc goes back",
    "Igual à luta": "Same as in a fight",
    # T-946
    "Mouse nos menus": "Mouse in menus", "Teclado sempre nos menus": "Keyboard always in menus",
    "Vem desligado enquanto o mouse nos menus ainda está sendo melhorado. Ligado: o clique escolhe e confirma, o botão direito volta e a roda sobe e desce. Desligado: o mouse não seleciona nem clica nada no jogo e o cursor fica escondido. O painel F3 continua aceitando o mouse.":
        "Off by default while the mouse in menus is still being improved. On: a click picks and confirms, the right button goes back and the wheel moves up and down. Off: the mouse selects and clicks nothing in the game and the cursor stays hidden. The F3 panel still takes the mouse.",
    "Ligado: nos menus o teclado também comanda o jogador 1, mesmo com um controle. Desligado: com um controle no jogador 1, o teclado só comanda se for de um jogador (como antes).":
        "On: in the menus the keyboard also drives player 1, even with a controller. Off: with a controller on player 1, the keyboard only drives a player of its own (as before).",
    "Nos menus e na pausa: setas/WASD navegam, Enter confirma, Esc volta, Tab é o START. Dentro da fase, valem as teclas da tabela.":
        "In menus and the pause: arrows/WASD move, Enter confirms, Esc goes back, Tab is START. Inside a level, the keys in the table apply.",
    # T-908: jogadores 1..4
    "Jogadores": "Players", "Controle 1": "Controller 1", "Controle 2": "Controller 2", "Controle 3": "Controller 3",
    "Controle 4": "Controller 4",
    "Automático: o primeiro controle ou teclado que você usar vira o jogador 1. No jogo, F3 > Controles > Jogadores troca na hora (e tem o Detectar).":
        "Automatic: the first controller or keyboard you use becomes player 1. In the game, F3 > Controls > Players changes it on the spot (and has Detect).",
    # T-913: controles pelo nome + Detectar
    "Controle XInput": "XInput controller", "Controle genérico": "Generic controller",
    "sem fio": "wireless", "com fio": "wired", "luz": "light", "desconectado": "disconnected",
    "Aperte um botão...": "Press a button...",
    "Automático: o primeiro controle ou teclado usado vira o jogador 1. Detectar: aperte um botão no controle (ou uma tecla). A escolha fica gravada pelo controle; se ele estiver desligado, o jogador fica no automático. No jogo: F3 > Controles > Jogadores.":
        "Automatic: the first controller or keyboard used becomes player 1. Detect: press a button on the controller (or a key). The choice is saved by controller; if it is off, that player goes back to automatic. In the game: F3 > Controls > Players.",
    "Aperte um botão no controle que vai ser o jogador {n} (ou uma tecla, para o teclado). Esc ou Cancelar desiste.":
        "Press a button on the controller that will be player {n} (or a key, for the keyboard). Esc or Cancel gives up.",
    "Jogador {n}: {nome}.": "Player {n}: {nome}.",
    "Nenhum botão apertado. Clique em Detectar e aperte um botão no controle.":
        "No button pressed. Click Detect and press a button on the controller.",
    "TECLA": "KEY", "aperte o botão…": "press a button…",
    "Aperte o botão novo (ou a tecla, no Teclado). Esc ou clicar de novo na linha cancela.":
        "Press the new button (or key, on Keyboard). Esc or clicking the row again cancels.",
    "Clique numa linha e aperte a tecla nova.": "Click a row and press the new key.",   # T-932
    "Botões de": "Buttons for",                                                          # T-932: Controle | Teclado
    "Clique numa linha e aperte o botão novo no controle. Se o botão já tinha outra função, as duas trocam de lugar.":
        "Click a row and press the new button on the controller. If that button had another action, the two swap.",
    "Janela": "Window", "Sem borda": "Borderless", "Tela cheia": "Fullscreen", "Desligado": "Off", "Desligada": "Off",
    "Ligado": "On", "No título da janela": "In the window title", "Na tela": "On screen", "Mudo": "Muted",
    "Limite de fps: 60 é o normal. O jogo roda a lógica pelo quadro, então 30 deixa a luta em câmera lenta. Para passar de 60, use a Taxa de atualização (página Gráficos). No online vale o mesmo: com 30, a luta dos dois fica em câmera lenta.":
        "Fps limit: 60 is normal. The game runs its logic per frame, so 30 puts the fight in slow motion. To go above 60, use the Game rate (Graphics page). Online it is the same: at 30 the fight slows down for both players.",
    "Limite de fps: 60 é o normal. O jogo roda a lógica pelo quadro, então 30 deixa a luta em câmera lenta. Para passar de 60, use a Taxa de atualização (página Gráficos); com a Taxa em 120, o limite fica desligado e vale a Taxa. No online vale o mesmo: com 30, a luta dos dois fica em câmera lenta.":
        "Fps limit: 60 is normal. The game runs its logic per frame, so 30 puts the fight in slow motion. To go above 60, use the Game rate (Graphics page); with the Game rate at 120 the limit is off and the rate applies. Online it is the same: at 30 the fight slows down for both players.",
    "120 (pela Taxa)": "120 (by Game rate)",
    # T-587: limite de fps
    "Taxa de atualização": "Game rate", "60 (padrão, igual ao PS3)": "60 (default, same as the PS3)",
    # T-949 (26/11): o 120 nao e mais experimental; ficam a camera lenta e a regra do online
    "120 (mais fluido)": "120 (smoother)",
    "Com a Taxa em 120, o seu PC precisa manter 120 quadros por segundo. Se não conseguir, o jogo inteiro fica em câmera lenta — isso não é defeito; nesse caso, volte para 60. No online, os dois jogadores devem usar a mesma Taxa (com o IP do amigo preenchido, este PC joga em 60).":
        "With the Game rate at 120, your PC has to hold 120 frames per second. If it cannot, the whole game runs in slow motion — this is not a bug; if that happens, go back to 60. Online, both players should use the same Game rate (with the friend's IP filled in, this PC plays at 60).",
    "Limite de fps": "Fps limit", "60 (padrão)": "60 (default)", "30 (luta em câmera lenta)": "30 (fight in slow motion)",
   
    "Atenção: o jogo roda a lógica pelo quadro. Com o limite em 30, a luta inteira fica em câmera lenta, não só a imagem. No online vale o mesmo: com 30, a luta dos dois fica em câmera lenta.":
        "Warning: the game runs its logic per frame. With the limit at 30, the whole fight goes into slow motion, not just the picture. Online it is the same: at 30 the fight slows down for both players.",
    "Controle XInput (Xbox/DS4 via DS4Windows) funciona direto. O teclado usa o keymap.ini ao lado do exe\n"
    "(ou o arquivo escolhido acima). Padrão: quadrado/triângulo/círculo = ataques, X = pulo, R1 = defesa.":
        "XInput controllers (Xbox, or DS4 through DS4Windows) work directly. The keyboard uses keymap.ini next to the exe\n"
        "(or the file chosen above). Default: square/triangle/circle = attacks, X = jump, R1 = block.",
    "Resolução interna": "Internal resolution", "Janela / sem borda / tela cheia": "Window / borderless / fullscreen",
    "VSync": "VSync", "Mostrar fps": "Show fps",
    "Filtro anisotrópico": "Anisotropic filtering", "Antisserrilhado": "Anti-aliasing", "Nitidez": "Sharpening",
    "Backend gráfico": "Graphics backend", "Direct3D 12 (padrão)": "Direct3D 12 (default)",
    "Arquivo de teclas (teclado)": "Key map file (keyboard)", "Som": "Sound", "Volume (%)": "Volume (%)",
    "Idioma do jogo": "Game language",
    "Idioma do launcher": "Launcher language",
    "O idioma do jogo vale da próxima vez que jogar. O do launcher troca na hora.":
        "The game language applies the next time you play. The launcher language changes right away.",
    # LAN
    "Os dois PCs na MESMA rede local. Guia: docs\\COMO_JOGAR_ONLINE_RADMIN.md":
        "Both PCs on the SAME local network. Guide (Portuguese): docs\\COMO_JOGAR_ONLINE_RADMIN.md",
    "Eu CRIO a sala (clico PRIMEIRO)": "I CREATE the room (I click FIRST)",
    "Eu ENTRO na sala do amigo (clico logo depois, até ~10 s)": "I JOIN my friend's room (I click right after, within ~10 s)",
    "Meu IP (192.168.x.x):": "My IP (192.168.x.x):", "IP do amigo:": "My friend's IP:",
    "JOGAR LAN": "PLAY LAN",
    "Abram JUNTOS (combinem 3, 2, 1): o menu anda num horário fixo até a luta (4–7 min).":
        "Start TOGETHER (count 3, 2, 1): the menu advances on a fixed schedule until the fight (4–7 min).",
    "Firewall: na 1ª vez, permita o LittleBigPlanet em 'Redes privadas' (UDP 4658–4660).":
        "Firewall: the first time, allow LittleBigPlanet on 'Private networks' (UDP 4658–4660).",
    # Avancado
    "Abrir a pasta user\\ (saves, cache, logs)": "Open the user\\ folder (saves, cache, logs)",
    "Ver o último log (user\\logs\\last_run.log)": "Open the last log (user\\logs\\last_run.log)",
    "Criar atalho 'Jogar LittleBigPlanet' na área de trabalho": "Create a 'Jogar LittleBigPlanet' shortcut on the desktop",
    "Limpar o cache do jogo (user\\cache)": "Clear the game cache (user\\cache)",
    "Abrir o guia de jogar com amigo": "Open the play-with-a-friend guide",
    "Problema? Clique em Relatar problema, no canto de baixo do Início (junta os logs, sem dados pessoais).":
        "Problem? Click Report a problem, in the bottom corner of Home (it gathers the logs, without personal data).",
    "Ainda não existe:": "Does not exist yet:", "Atalho": "Shortcut", "Criado:": "Created:",
    "Não consegui criar o atalho:": "Could not create the shortcut:", "Cache": "Cache",
    "Apagar user\\cache? O jogo refaz o cache na próxima vez que jogar.":
        "Delete user\\cache? The game rebuilds it the next time you play.",
    # Shaders (T-266)
    "Compilando shaders": "Compiling shaders", "Compilando shaders...": "Compiling shaders...",
    "Só na 1ª vez (ou depois de atualizar o port ou o driver). Depois o jogo abre direto.":
        "Only the first time (or after updating the port or the driver). After that the game starts right away.",
    "Recompilar shaders": "Recompile shaders", "Limpar cache de shaders": "Clear shader cache",
    "Ainda não há exe: faça a página Preparar primeiro.": "There is no exe yet: do the Prepare page first.",
    "Apagar o cache de shaders? Da próxima vez que jogar eles são compilados de novo.":
        "Delete the shader cache? They are compiled again the next time you play.",
    "Este exe ainda não pré-compila shaders (entra num próximo build).":
        "This exe cannot precompile shaders yet (coming in a later build).",
    "Shaders prontos.": "Shaders ready.",
    # Jogar
    "Jogar": "Play", "Escolha a pasta do seu jogo na página Início.": "Choose your game folder on the Home page.",
    "Abrindo o jogo...": "Starting the game...",
    "Jogo aberto": "Game started", "Não abriu:": "Did not start:",
    # Valores que chegam a t() por tabela (DS-3): idioma do jogo (core.GAME_LANGS) e nome do botao do Xbox.
    # O texto mostrado tambem e' o valor gravado no port_settings.ini, entao a volta (tela -> ini) e' cobrada no
    # teste: core.stored_value precisa achar o valor interno (core.OPT_LABELS).
    "Inglês (EUA)": "English (US)", "Espanhol": "Spanish", "Francês": "French",
    "Português (Brasil)": "Portuguese (Brazil)",
    "Português (Portugal)": "Portuguese (Portugal)",
    "Exibir": "View",
    "Online (diagnóstico)": "Online (diagnostics)",
    "Montando o jogo": "Building the game",
    "LittleBigPlanet digital americano (NPUA80472, versão 01.30)": "LittleBigPlanet, US digital (NPUA80472, version 01.30)",
    ("A pasta do jogo instalado (dev_hdd0/game/NPUA80472 do RPCS3 serve; o launcher procura sozinho) ou o arquivo PKG da PSN, "
     "mais a SUA licença (.rap) da compra (achada sozinha no exdata do RPCS3)."):
        ("The installed game folder (the RPCS3 dev_hdd0/game/NPUA80472 one works; the launcher looks for it by itself) or the "
         "PSN PKG file, plus YOUR license (.rap) from the purchase (found by itself in the RPCS3 exdata)."),
    "ERRO: não achei o exe do jogo": "ERROR: I could not find the game executable",
    "Não achei o seu jogo. Escolha a pasta do LittleBigPlanet instalado.": "I could not find your game. Choose the installed LittleBigPlanet folder.",
    # Assistente da 1a vez (T-365)
    "Passo": "Step", "Refazer configuração inicial": "Redo first-time setup", "Pular por agora": "Skip for now",
    # T-666 (item 13): a pagina Avancado em grupos, com nomes que dizem o que acontece
    "Abrir o assistente de configuração": "Run the setup assistant",
    "Atualizações": "Updates", "Ajuda e logs": "Help and logs", "Reparar": "Repair",
    "Você já está na versão mais nova ({v}).": "You already have the newest version ({v}).",
    "Apagar o cache de shaders? Da próxima vez que jogar eles são compilados de novo (alguns minutos).":
        "Delete the shader cache? They are compiled again the next time you play (a few minutes).",
    "Concluir": "Finish", "Avançar ›": "Next ›", "‹ Voltar": "‹ Back", "Pasta do jogo": "Game folder",
    "Vídeo": "Video", "Controle": "Controller", "Desempenho": "Performance",
    "Bem-vindo! Vamos deixar o port pronto em 5 passos rápidos.": "Welcome! Let's get the port ready in 5 quick steps.",
    "Em que idioma você quer o launcher?": "Which language do you want for the launcher?",
    "O idioma do jogo (texto e dublagem) você escolhe depois, na página Idioma. Tudo o que você escolher aqui pode ser mudado depois nas Opções.":
        "You choose the game language (text and voices) later, on the Language page. Everything you pick here can be changed later in Options.",
    "Escolha a pasta do SEU jogo (a que tem a pasta PS3_GAME dentro). Nada do jogo vem neste pacote e nada é enviado para fora do seu PC.":
        "Choose the folder of YOUR game (the one with the PS3_GAME folder inside). Nothing of the game comes in this package and nothing leaves your PC.",
    "Escolher pasta…": "Choose folder…", "Conferir": "Check", "Escolha a pasta do jogo primeiro.": "Choose the game folder first.",
    "O exe do port já está compilado neste PC.": "The port exe is already built on this PC.",
    "Ainda não há exe do port neste PC. Depois de conferir o jogo, a aba Preparar monta o port com o seu jogo.":
        "There is no port exe on this PC yet. After checking the game, the Prepare page builds the port from your game.",
    "Preparar o port": "Set up the port",
    "Como o jogo aparece na tela. Dá para mudar depois na página Gráficos.": "How the game looks on screen. You can change it later on the Graphics page.",
    "Controle detectado:": "Controller detected:",
    "Nenhum controle detectado. Ligue o controle e clique em Detectar de novo, ou jogue pelo teclado (veja a página Controles).":
        "No controller detected. Plug it in and click Detect again, or play with the keyboard (see the Controls page).",
    "Detectar de novo": "Detect again",
    "É o mapa padrão dos botões. Para trocar um botão, use a página Controles depois.":
        "This is the default button map. To change a button, use the Controls page later.",
    "Qual destes descreve o seu PC? O perfil só liga opções gráficas que o launcher já tem; o jogo em si não muda.":
        "Which of these describes your PC? The profile only sets graphics options the launcher already has; the game itself does not change.",
    "PC fraco": "Weak PC", "PC normal": "Normal PC",
    "Processador modesto ou placa de vídeo simples: resolução original do jogo (720p) e nenhum filtro. É o mais leve que o launcher oferece.":
        "Modest CPU or simple graphics card: the game's original resolution (720p) and no filters. It is the lightest the launcher offers.",
    "Processador e placa de vídeo com folga: liga o filtro anisotrópico 4x. A resolução continua a original do jogo (720p).":
        "CPU and graphics card with headroom: turns on 4x anisotropic filtering. The resolution stays the game's original (720p).",
    "Vai ficar assim:": "It will be set to:",
    "Escolha um perfil para concluir.": "Choose a profile to finish.",
    "Se você mudar a resolução aqui, o perfil do passo 5 não a altera.":
        "If you change the resolution here, the step 5 profile will not change it.",
    "Não consegui salvar": "Could not save",
    "Não consegui gravar o idioma em port_settings.ini (arquivo quebrado ou sem permissão). O launcher abre no idioma escolhido, mas o jogo pode usar outro.":
        "Could not write the language to port_settings.ini (broken file or no permission). The launcher opens in the chosen language, but the game may use another.",
    'Idioma e apelido': 'Language and nickname',
    'Onde está o jogo': 'Where is the game',
    'Configuração': 'Settings',
    'Bem-vindo! Vamos deixar o port pronto em 3 passos rápidos.': "Welcome! Let's get the port ready in 3 quick steps.",
    'O mesmo apelido das salas e do online. Vazio = sem apelido (dá para definir depois no Início).': 'The same nickname used in rooms and online. Empty = no nickname (you can set it later on Home).',
    'Apelido inválido: use de 3 a 16 letras, números, - ou _, começando por letra. Ou deixe vazio.': 'Invalid nickname: use 3 to 16 letters, numbers, - or _, starting with a letter. Or leave it empty.',
    'Use o SEU jogo. Nada do jogo vem neste pacote e nada é enviado para fora do seu PC.': 'Use YOUR game. Nothing from the game comes in this package and nothing is sent outside your PC.',
    'Disco americano (NPUA80472)': 'US disc (NPUA80472)',
    'A pasta do disco (com PS3_GAME dentro) ou a ISO do disco, sem extrair.': 'The disc folder (with PS3_GAME inside) or the disc ISO, no extracting needed.',
    'Digital americana (NPUA80472)': 'US digital (NPUA80472)',
    'Em breve neste assistente: o arquivo PKG da PSN mais a SUA licença (.rap).': 'Coming soon to this assistant: the PSN PKG file plus YOUR license (.rap).',
    'Pasta…': 'Folder…',
    'ISO…': 'ISO…',
    'Procurar no PC': 'Search this PC',
    'ISO do disco': 'Disc ISO',
    'Imagem de disco': 'Disc image',
    'Todos os arquivos': 'All files',
    'Chave do disco (.dkey)': 'Disc key (.dkey)',
    'Chave do disco': 'Disc key',
    'Escolher .dkey…': 'Choose .dkey…',
    'Usar a chave': 'Use this key',
    'Chave lida de {arq}.': 'Key read from {arq}.',
    'Não consegui ler a chave: {erro}': 'Could not read the key: {erro}',
    'A chave tem 32 caracteres (0-9 e A-F).': 'The key has 32 characters (0-9 and A-F).',
    'Escolha a pasta ou a ISO do jogo primeiro.': 'Choose the game folder or ISO first.',
    'Procurando o seu jogo em Documentos, Downloads, Área de Trabalho e nos discos…': 'Looking for your game in Documents, Downloads, Desktop and on your drives…',
    "Procurei às {hora} ({seg} s) e não achei o NPUA80472. Escolha a pasta do jogo instalado ou o PKG.":
        "I searched at {hora} ({seg} s) and did not find NPUA80472. Choose the installed game folder or the PKG.",
    "Onde procurei: {lista}": "Where I searched: {lista}",
    "e mais {n}": "and {n} more",
    'Pasta para a cópia decifrada da ISO ({gb} GB)': 'Folder for the decrypted copy of the ISO ({gb} GB)',
    'Criar a cópia decifrada': 'Create the decrypted copy',
    'A sua ISO está criptografada. O launcher vai criar uma cópia decifrada ({gb} GB) em:\n{dest}\n\nA ISO original não muda. Leva alguns minutos. Continuar?': 'Your ISO is encrypted. The launcher will create a decrypted copy ({gb} GB) in:\n{dest}\n\nThe original ISO is not changed. It takes a few minutes. Continue?',
    'Criando a cópia decifrada da ISO…': 'Creating the decrypted copy of the ISO…',
    'Criando a cópia decifrada da ISO… {pct}%': 'Creating the decrypted copy of the ISO… {pct}%',
    'Cancelado. Nada foi gravado.': 'Cancelled. Nothing was written.',
    'Não consegui criar a cópia decifrada: {erro}': 'Could not create the decrypted copy: {erro}',
    'Montando a ISO no Windows (só leitura)…': 'Mounting the ISO in Windows (read-only)…',
    'O Windows não montou a ISO: {erro}': 'Windows did not mount the ISO: {erro}',
    'a unidade montada não tem o jogo': 'the mounted drive does not have the game',
    'Marque o que descreve o seu PC. Só liga opções que o launcher já tem; o jogo em si não muda. Tudo pode ser mudado depois nas Opções.': 'Tick what describes your PC. It only turns on options the launcher already has; the game itself does not change. Everything can be changed later in Options.',
    'PC mediano': 'Mid-range PC',
    'PC forte': 'Strong PC',
    'Resolução original do jogo (720p), sem filtros e carregamento padrão. É o mais leve que o port oferece.': "The game's original resolution (720p), no filters and standard loading. The lightest the port offers.",
    '720p com filtros bons (anisotrópico 8x, FXAA e nitidez) e o carregamento rápido ligado.': '720p with good filters (8x anisotropic, FXAA and sharpening) and fast loading on.',
    '1440p (2x), filtros no máximo e o carregamento rápido ligado.': '1440p (2x), filters at maximum and fast loading on.',
    'Personalizado': 'Custom',
    'Escolher as opções…': 'Choose the options…',
    'Abre uma janela com as opções de imagem e de carregamento para você escolher uma por uma.': 'Opens a window with the picture and loading options so you can pick each one.',
    'Marque um preset para seguir.': 'Tick a preset to continue.',
    'Preparar jogo': 'Prepare game',
    'OK': 'OK',
    'ISO: {nome} ({gb} GB)': 'ISO: {nome} ({gb} GB)',
    'Esta ISO está criptografada. Escolha o arquivo .dkey do SEU disco (ou digite a chave de 32 caracteres). O launcher não busca nem cria chaves.': 'This ISO is encrypted. Choose the .dkey file of YOUR disc (or type the 32-character key). The launcher never looks for or creates keys.',
    'A chave não abre esta ISO (é de outro disco ou está errada).': 'The key does not open this ISO (it belongs to another disc or is wrong).',
    'ISO criptografada: com a chave, o launcher cria uma cópia decifrada ({gb} GB) e usa ela.': 'Encrypted ISO: with the key, the launcher creates a decrypted copy ({gb} GB) and uses it.',
    'Esta ISO não tem o jogo do PS3 (falta {arq}).': 'This ISO does not have the PS3 game ({arq} is missing).',
    'Não consegui ler a ISO: {erro}': 'Could not read the ISO: {erro}',
    # T-904: atalho Jogar LittleBigPlanet
    "Atalho '{nome}' criado na área de trabalho e na pasta do port: abre o jogo direto.": "'{nome}' shortcut created on the desktop and in the port folder: it opens the game directly.",
    # T-878 etapa 2: versao digital (wizard.py e digital.py)
    'Escolha a pasta do jogo instalado ou o PKG primeiro.': 'Choose the installed game folder or the PKG first.',
    'A pasta do jogo instalado (NPUA80472, a do RPCS3 serve) ou o arquivo PKG da PSN, mais a SUA licença (.rap) da compra.': 'The installed game folder (NPUA80472; the RPCS3 one works) or the PSN PKG file, plus YOUR license (.rap) from the purchase.',
    'PKG…': 'PKG…',
    'Licença (.rap)': 'License (.rap)',
    'Escolher .rap…': 'Choose .rap…',
    'Usar o código': 'Use the code',
    'Pasta do jogo instalado (NPUA80472)': 'Installed game folder (NPUA80472)',
    'PKG do jogo': 'Game PKG',
    'Pacote do PS3': 'PS3 package',
    'Licença do PS3': 'PS3 license',
    'Não consegui ler a licença: {erro}': "Couldn't read the license: {erro}",
    'O código da licença tem 32 caracteres (0-9 e A-F).': 'The license code has 32 characters (0-9 and A-F).',
    'Licença lida de {arq}.': 'License read from {arq}.',
    # T-912: a linha da licenca/chave nao some mais; o aviso do codigo fica embaixo dela
    'Licença: o código digitado.': 'License: the typed code.',
    'Chave do disco: a digitada.': 'Disc key: the typed one.',
    'Digite o código de 32 caracteres ou escolha o arquivo .rap.': 'Type the 32-character code or choose the .rap file.',
    'Digite a chave de 32 caracteres ou escolha o arquivo .dkey.': 'Type the 32-character key or choose the .dkey file.',
    'Instalando o jogo do PKG… {pct}%': 'Installing the game from the PKG… {pct}%',
    'Pasta onde instalar o jogo ({gb} GB)': 'Folder to install the game in ({gb} GB)',
    'Sem espaço': 'Not enough space',
    'Falta espaço nessa pasta: o jogo precisa de {gb} GB livres.': 'Not enough space in that folder: the game needs {gb} GB free.',
    'Pasta ocupada': 'Folder already exists',
    'Já existe {dest}. Escolha essa pasta com o botão Pasta… ou outra pasta.': '{dest} already exists. Pick it with the Folder… button, or choose another folder.',
    'Instalar o jogo': 'Install the game',
    'O launcher vai instalar o jogo do PKG ({gb} GB) em:\n{dest}\n\nO PKG não muda. Leva alguns minutos. Continuar?': 'The launcher will install the game from the PKG ({gb} GB) in:\n{dest}\n\nThe PKG is not changed. It takes a few minutes. Continue?',
    'Não consegui instalar o jogo: {erro}': "Couldn't install the game: {erro}",
    'PKG: {nome} ({gb} GB)': 'PKG: {nome} ({gb} GB)',
    'Este PKG é de outro conteúdo ({cid}); o jogo digital americano é {ref}.': 'This PKG is other content ({cid}); the US digital game is {ref}.',
    'Esta é a versão de DISCO; escolha "Disco americano" acima.': 'This is the DISC version; choose "US disc" above.',
    'O código é {id}; a versão digital americana é {ref}.': 'The code is {id}; the US digital version is {ref}.',
    'Falta {arq} aqui: escolha a pasta do jogo instalado (NPUA80472) ou o .pkg.': '{arq} is missing here: choose the installed game folder (NPUA80472) or the .pkg.',
    'Não consegui ler o jogo: {erro}': "Couldn't read the game: {erro}",
    'O EBOOT.BIN não é o do jogo digital americano.': "This EBOOT.BIN is not the US digital game's.",
    'Falta a SUA licença: escolha o arquivo .rap da sua compra (ou digite o código de 32 caracteres). O launcher não busca nem cria licenças.': 'YOUR license is missing: choose the .rap file from your purchase (or type the 32-character code). The launcher does not look for or create licenses.',
    'Esta licença não abre o jogo (é de outro jogo, de outra conta ou o código está errado).': 'This license does not open the game (it is for another game or account, or the code is wrong).',
    'Não consegui abrir o EBOOT com a licença: {erro}': "Couldn't open the EBOOT with the license: {erro}",
    'O EBOOT abriu, mas não é o esperado (SHA {sha}...). A cópia pode estar incompleta.': 'The EBOOT opened, but it is not the expected one (SHA {sha}...). The copy may be incomplete.',
    'Licença confere: o EBOOT digital {ver} abriu.': 'License OK: the digital EBOOT {ver} opened.',
    'O launcher vai instalar o jogo do PKG numa pasta ({gb} GB).': 'The launcher will install the game from the PKG in a folder ({gb} GB).',
    # conferencia do jogo (core.check_game_rows)
    "Jogo: {title}  |  código {id}  |  versão {ver}": "Game: {title}  |  code {id}  |  version {ver}",
    "Jogo: código {id}  |  versão {ver}": "Game: code {id}  |  version {ver}",
    "O código é {id}; o LittleBigPlanet digital americano é {ref}.": "The code is {id}; the US digital LittleBigPlanet is {ref}.",
    "O código é {id}; este port é do {ref} (jogo digital americano).": "The code is {id}; this port is for {ref} (the US digital game).",
    "EBOOT.BIN igual ao da versão 01.30 usado no port.": "EBOOT.BIN matches the version the port uses.",
    "EBOOT.BIN diferente da versão 01.30 (SHA {sha}...). Escolha a pasta do jogo digital com a 01.30 instalada.":
        "EBOOT.BIN differs from version 01.30 (SHA {sha}...). Choose the digital game folder with 01.30 installed.",
    "Não consegui ler o jogo nesta pasta: {erro}": "Could not read the game in this folder: {erro}",
    "Tudo o que você escolher aqui pode ser mudado depois nas Opções (página Idioma).":
        "Everything you pick here can be changed later in Options (Language page).",
    # T-401: aba Preparar com 1 botao (PREPARAR O JOGO)
    "EBOOT decriptado": "Decrypted EBOOT",
    "Atualização 01.30 (recomendado)": "Update 01.30 (recommended)",
    "Programas para montar": "Programs needed to build",
    "Montar o jogo": "Build the game",
    "Conferindo o que falta...": "Checking what is missing...",
    "Nada é baixado nem instalado sem você confirmar.": "Nothing is downloaded or installed without your confirmation.",
    "▸ Avançado: mostrar detalhes": "▸ Advanced: show details",
    "▾ Avançado: esconder detalhes": "▾ Advanced: hide details",
    "pronto": "done", "pulado": "skipped",
    "faltam {n} (~{gb} GB, vai perguntar antes)": "{n} missing (~{gb} GB, it will ask first)",
    "só a montagem: {min} e ~{gb} GB": "building only: {min} and ~{gb} GB",
    "o botão faz sozinho": "the button does it by itself", "vai perguntar": "it will ask you",
    "Pronto para jogar ✓": "Ready to play ✓",
    "Falta preparar o port com o SEU jogo (só na 1ª vez). Clique em PREPARAR O JOGO: ele faz tudo em ordem e só para se precisar de você.":
        "The port still has to be set up with YOUR game (first time only). Click PREPARE THE GAME: it does everything in order and only stops if it needs you.",
    "Montar leva {min}; no total (programas + montagem) ocupa ~{gb} GB. Medido no PC de referência; num PC mais fraco leva mais tempo.":
        "Building takes {min}; in total (programs + build) it uses ~{gb} GB. Measured on the reference PC; a slower PC takes longer.",
    "Preparando... pode deixar o launcher aberto e esperar; ele avisa se precisar de você.":
        "Setting up... just leave the launcher open and wait; it will tell you if it needs you.",
    "PREPARAR O JOGO": "PREPARE THE GAME",
    "A etapa '{nome}' não terminou.": "The step '{nome}' did not finish.",
    "Etapa {n} de {m}: {nome}...": "Step {n} of {m}: {nome}...",
    "Ainda não achei. ": "Still not found. ",
    "esperando você": "waiting for you",
    "Tentar de novo": "Try again", "Copiar detalhes": "Copy details",
    "Detalhes copiados. Cole no relato (botão Relatar problema).": "Details copied. Paste them into your report (Report a problem button).",
    "Procurando a pasta do jogo (RPCS3 e pastas comuns)...": "Looking for the game folder (RPCS3 and common folders)...",
    "Não achei a pasta do jogo neste PC. Onde está a pasta do jogo digital (NPUA80472, a que tem USRDIR dentro)?":
        "Could not find the game folder on this PC. Where is the digital game folder (NPUA80472, the one with USRDIR inside)?",
    "Escolher a pasta": "Choose the folder",
    "  Achei o jogo em {pasta}": "  Found the game in {pasta}",
    "Esta pasta não é o jogo digital (NPUA80472, versão 01.30):\n{pasta}\nEscolha a pasta NPUA80472 (a que tem USRDIR dentro).":
        "This folder is not the digital game (NPUA80472, version 01.30):\n{pasta}\nPick the NPUA80472 folder (the one with USRDIR inside).",
    "Conferindo o EBOOT decriptado...": "Checking the decrypted EBOOT...",
    "O EBOOT.elf ao lado do jogo não é o esperado. Decripte de novo no RPCS3 e clique em Tentar de novo.":
        "The EBOOT.elf next to the game is not the expected one. Decrypt it again in RPCS3 and click Try again.",
    "Não consegui decriptar o EBOOT sozinho. Plano B, no RPCS3:":
        "I could not decrypt the EBOOT by myself. Plan B, in RPCS3:",
    "Decriptando o EBOOT.BIN do jogo (sozinho, sem o RPCS3)...":
        "Decrypting the game's EBOOT.BIN (by itself, no RPCS3 needed)...",
    "Decriptando o EBOOT.BIN da atualização (sozinho, sem o RPCS3)...":
        "Decrypting the update's EBOOT.BIN (by itself, no RPCS3 needed)...",
    "1. Abra o RPCS3 (com o firmware do PS3 instalado).": "1. Open RPCS3 (with the PS3 firmware installed).",
    "2. Menu Utilities > Decrypt PS3 Binaries.": "2. Menu Utilities > Decrypt PS3 Binaries.",
    "3. Escolha {arquivo} (ele grava o EBOOT.elf ao lado).": "3. Choose {arquivo} (it writes EBOOT.elf next to it).",
    "Escolher o arquivo .elf": "Choose the .elf file",
    "Essa pasta não é a versão 01.30 do jogo ({motivo}). Escolha a pasta certa.":
        "This folder is not the game's 01.30 version ({motivo}). Choose the right folder.",
    "Procurando a versão 01.30 no RPCS3...": "Looking for the 01.30 version in RPCS3...",
    "Tem a versão 01.30 do jogo? No RPCS3 ela fica em dev_hdd0/game/NPUA80472.":
        "Do you have game version 01.30? In RPCS3 it is in dev_hdd0/game/NPUA80472.",
    "Escolher pasta": "Choose folder",
    # T-511
    "O GitHub limitou as consultas deste endereço de internet (comum em internet compartilhada). Tente de novo em 1 hora.": "GitHub is limiting requests from this internet address (common on shared connections). Try again in 1 hour.",
    "Não achei a versão publicada no GitHub (o repositório da atualização está certo?).": "Could not find the published version on GitHub (is the update repository right?).",
    "O GitHub respondeu com erro; tente de novo mais tarde.": "GitHub answered with an error; try again later.",
    "A conexão segura com o GitHub foi recusada (antivírus ou proxy que inspeciona HTTPS?). Libere o Python no antivírus ou desligue a verificação de HTTPS dele e tente de novo.": "The secure connection to GitHub was refused (antivirus or proxy inspecting HTTPS?). Allow Python in the antivirus or turn off its HTTPS scanning and try again.",
    "O GitHub demorou demais para responder; tente de novo.": "GitHub took too long to answer; try again.",
    "Sem internet: o endereço github.com não foi encontrado.": "No internet: the address github.com was not found.",
    "A resposta do GitHub veio estranha; tente de novo mais tarde.": "GitHub sent an odd answer; try again later.",
    "Sem conexão com o GitHub (internet, firewall ou antivírus bloqueando o Python?).": "No connection to GitHub (internet, firewall or antivirus blocking Python?).",
    # T-514
    "Pular etapa": "Skip",
    "Você já tem o Visual Studio {versao} neste PC, mas o port só foi testado com o Visual Studio 2026 (versão 18). O Build Tools 2026 é instalado ao lado, sem mexer no que você já tem.": "You already have Visual Studio {versao} on this PC, but the port is only tested with Visual Studio 2026 (version 18). Build Tools 2026 is installed alongside, without touching what you have.",
    "     {nome}: passou de {m} min sem terminar; parei. Clique de novo para tentar outra vez.": "     {nome}: still not done after {m} min; stopped it. Click again to retry.",
    "     ainda instalando {nome}... {m} min": "     still installing {nome}... {m} min",
    "A troca dos arquivos falhou no meio; voltei ao kit anterior e nada mudou. Feche o jogo e tente de novo.": "Replacing the files failed halfway; I went back to the previous kit and nothing changed. Close the game and try again.",
    "A troca dos arquivos falhou e não consegui voltar tudo agora. Feche o launcher e abra de novo: ele termina a volta ao kit anterior.": "Replacing the files failed and I could not undo everything now. Close the launcher and open it again: it will finish going back to the previous kit.",
    "Criar atalho direto para o jogo (área de trabalho e pasta do port)": "Create a direct game shortcut (desktop and port folder)",
    "O jogo fechou logo ao abrir (código {c}). Veja user\\logs\\last_run.log.": "The game closed right after opening (code {c}). See user\\logs\\last_run.log.",
    "Não consegui salvar as configurações. A pasta do port está protegida (somente leitura, OneDrive ou antivírus)? Mova o port para uma pasta sua, como C:\\Jogos.": "Could not save the settings. Is the port folder protected (read-only, OneDrive or antivirus)? Move the port to a folder of yours, such as C:\\Games.",
    "O jogo ainda não foi montado neste PC. Abrir a página Preparar agora?": "The game is not built on this PC yet. Open the Prepare page now?",
    "Espere o PREPARAR O JOGO terminar antes de atualizar.": "Wait for PREPARE THE GAME to finish before updating.",
    # T-510
    "montar o jogo de novo: o port foi atualizado (clique em PREPARAR O JOGO)": "rebuild the game: the port was updated (click PREPARE THE GAME)",
    "O port foi atualizado: o jogo precisa ser montado de novo com o motor novo. Clique em PREPARAR O JOGO.": "The port was updated: the game must be rebuilt with the new engine. Click PREPARE THE GAME.",
    "O port foi atualizado e o jogo ainda é o do motor antigo. Montar de novo agora com o PREPARAR O JOGO (leva alguns minutos)?": "The port was updated and the game still uses the old engine. Rebuild it now with PREPARE THE GAME (takes a few minutes)?",
    # T-502: atualizacao 1.12 baixada do servidor oficial da Sony
    "Sem a pasta, o launcher pode baixar a 01.30 do servidor oficial da Sony (a DLC continua só pela sua pasta, porque precisa de licença).":
        "Without the folder, the launcher can download 01.30 from Sony's official server (DLC still comes only from your folder, because it needs a license).",
    "Baixar da Sony": "Download from Sony",
    "Consultando a lista de atualizações no servidor da Sony...": "Checking the update list on Sony's server...",
    "Consultando o servidor da Sony...": "Checking Sony's server...",
    "Não consegui a atualização pelo servidor da Sony. Escolha a pasta do update, pule ou tente de novo.":
        "Couldn't get the update from Sony's server. Choose the update folder, skip, or try again.",
    "O servidor da Sony tem a versão 01.30: {n} pacote(s), {mb:.0f} MB no total (versões {versoes}).":
        "Sony's server has version 01.30: {n} package(s), {mb:.0f} MB in total (versions {versoes}).",
    "Precisa de ~{gb:.1f} GB livres durante a instalação (livres agora: {livre:.1f} GB). Os pacotes são apagados no fim.":
        "Needs ~{gb:.1f} GB free during the install (free now: {livre:.1f} GB). The packages are deleted at the end.",
    "Baixar {mb:.0f} MB": "Download {mb:.0f} MB",
    "Baixando a atualização da Sony: {a:.0f} de {b:.0f} MB": "Downloading the update from Sony: {a:.0f} of {b:.0f} MB",
    "Extraindo a atualização: pacote {n} de {m}": "Extracting the update: package {n} of {m}",
    "O download da atualização não terminou. Clique em Tentar de novo (continua de onde parou) ou escolha a pasta do update.":
        "The update download didn't finish. Click Try again (it resumes where it stopped) or choose the update folder.",
    "Conferindo o EBOOT decriptado da atualização...": "Checking the update's decrypted EBOOT...",
    "O EBOOT.elf da atualização não é o esperado. Decripte de novo no RPCS3 e clique em Tentar de novo.":
        "The update's EBOOT.elf is not the expected one. Decrypt it again in RPCS3 and click Try again.",
    "Achei a versão 01.30. Falta decriptar o EBOOT dela no RPCS3 (Utilities > Decrypt PS3 Binaries):":
        "Found the 01.30 version. Its EBOOT still has to be decrypted in RPCS3 (Utilities > Decrypt PS3 Binaries):",
    "Escolha {arquivo} (ele grava o EBOOT.elf ao lado).": "Choose {arquivo} (it writes EBOOT.elf next to it).",
    "Já decriptei, continuar": "I decrypted it, continue",
    # T-434: nomes das partes da montagem (kit_pipeline.json), vistos em portugues na VM com o launcher em ingles
    "Ler o EBOOT (funcoes, imports, imagem)": "Read the EBOOT (functions, imports, image)",
    "Extrair as imagens SPU embutidas": "Extract the embedded SPU images",
    "Gerar o codigo do PPU (lifter)": "Generate the PPU code (lifter)",
    "Tabela de funcoes do sistema (NIDs)": "System function table (NIDs)",
    "Gerar o codigo das SPUs (lifter)": "Generate the SPU code (lifter)",
    "Compilar o port": "Compile the port",
    "01.30: ler o EBOOT do update": "01.30: read the update EBOOT",
    "01.30: extrair as imagens SPU": "01.30: extract the SPU images",
    "01.30: gerar o codigo do PPU": "01.30: generate the PPU code",
    "01.30: dividir o codigo do PPU em arquivos menores": "01.30: split the PPU code into smaller files",
    "01.30: gerar o codigo das SPUs": "01.30: generate the SPU code",
    "01.30: gerar o codigo das SPUs comuns (jobs e audio)": "01.30: generate the shared SPU code (jobs and audio)",
    "01.30: compilar o port": "01.30: compile the port",
    # T-434: runtime C++ que o RPCS3 precisa
    "Antes: este PC não tem o runtime C++ da Microsoft, e sem ele o RPCS3 não abre (erro 'CONCRT140.dll' ou 'MSVCP140.dll'). "
    "Clique em 'Instalar o runtime C++' (oficial, via winget, ~25 MB).":
        "First: this PC does not have the Microsoft C++ runtime, and without it RPCS3 does not open (error 'CONCRT140.dll' or "
        "'MSVCP140.dll'). Click 'Install the C++ runtime' (official, via winget, ~25 MB).",
    "Instalar o runtime C++": "Install the C++ runtime",
    "Sem o winget: instale o 'Microsoft Visual C++ Redistributable' (x64) do site da Microsoft e clique em Tentar de novo.":
        "No winget: install the 'Microsoft Visual C++ Redistributable' (x64) from Microsoft's site and click Try again.",
    "O runtime C++ não ficou instalado. Instale o 'Microsoft Visual C++ Redistributable' (x64) do site da Microsoft e "
    "clique em Tentar de novo.":
        "The C++ runtime did not get installed. Install the 'Microsoft Visual C++ Redistributable' (x64) from Microsoft's "
        "site and click Try again.",
    "  Runtime C++ instalado: agora o RPCS3 abre.": "  C++ runtime installed: RPCS3 opens now.",
    "Para montar o jogo faltam programas, e o winget não foi encontrado (precisa do Windows 10 atualizado). Baixe só dos sites oficiais:":
        "Programs are missing to build the game, and winget was not found (needs an updated Windows 10). Download only from the official sites:",
    "Já instalei, conferir de novo": "I installed them, check again",
    "Para montar o jogo faltam estes programas (~{gb} GB, só fontes oficiais, via winget):":
        "To build the game these programs are missing (~{gb} GB, official sources only, via winget):",
    "Instalar aceita os termos de licença de cada um (o instalador pode pedir permissão de administrador).":
        "Installing accepts each one's license terms (the installer may ask for administrator permission).",
    "Instalar e continuar": "Install and continue", "Agora não": "Not now",
    "Etapa {n} de {m}: instalando {nome} ({i}/{k})...": "Step {n} of {m}: installing {nome} ({i}/{k})...",
    "Falta espaço no disco para instalar. Libere espaço e clique em Tentar de novo.":
        "Not enough disk space to install. Free some space and click Try again.",
    "Ainda falta: {lista}. Feche e abra o launcher (o PATH muda) e clique em PREPARAR O JOGO de novo.":
        "Still missing: {lista}. Close and reopen the launcher (PATH changes) and click PREPARE THE GAME again.",
    "A permissão do Windows foi recusada: {lista} não foi instalado. Clique em Tentar de novo e responda Sim na tela do Windows.":
        "The Windows permission was refused: {lista} was not installed. Click Try again and answer Yes on the Windows prompt.",
    "Falta também: {lista}.": "Also missing: {lista}.",
    "  A permissão do Windows foi recusada: {nome} não foi instalado.":
        "  The Windows permission was refused: {nome} was not installed.",
    "Algo deu errado.": "Something went wrong.",
    "Etapa {n} de {m}: montando o jogo — parte {i} de {k}{arq}, {feito} min até agora{falta}":
        "Step {n} of {m}: building the game — part {i} of {k}{arq}, {feito} min so far{falta}",
    ", {a} de {b} arquivos": ", {a} of {b} files",
    "Ao mesmo tempo: {o_que}": "At the same time: {o_que}",
    "instalando {nome} ({i}/{k})": "installing {nome} ({i}/{k})",
    "instalando os programas": "installing the programs",
    "Instalando os programas ao mesmo tempo que o resto (o compilar espera por eles).":
        "Installing the programs at the same time as the rest (compiling waits for them).",
    "Esperando os programas para compilar: {o_que}...": "Waiting for the programs to compile: {o_que}...",
    ", faltam {est}": ", {est} left",
    "  Modo --simular: nada roda de verdade.": "  --simular mode: nothing really runs.",
    "A montagem parou na parte '{nome}'. Clique em Tentar de novo; se repetir, clique em Relatar problema.":
        "The build stopped at '{nome}'. Click Try again; if it happens again, click Report a problem.",
    # T-529: 1a abertura direto no PREPARAR O JOGO, confirmacao unica, Sony como padrao, sem plano B no RPCS3
    "Falta preparar o jogo com a sua cópia (só na primeira vez). Clique em PREPARAR O JOGO.":
        "You still need to prepare the game with your copy (first time only). Click PREPARE THE GAME.",
    "Versão nova do port instalada: o jogo é montado de novo uma vez. Clique em MONTAR DE NOVO.":
        "New port version installed: the game is built again once. Click BUILD AGAIN.",
    "Versão nova do port instalada: falta montar o jogo de novo uma vez.":
        "New port version installed: the game must be built again once.",
    "MONTAR DE NOVO": "BUILD AGAIN",
    # T-666 (itens 1 e 2): o JOGAR diz a peca que falta; a aba Preparar com o jogo pronto na 1.00
    "A pasta da versão 01.30 sumiu (foi movida ou apagada):\n{pasta}\nEscolha onde ela está agora ou baixe de novo (~1,1 GB).":
        "The 01.30 version folder is gone (moved or deleted):\n{pasta}\nChoose where it is now, or download it again (~1.1 GB).",
    "O arquivo do jogo (LittleBigPlanet.exe) sumiu. O antivírus do Windows costuma apagar programas novos logo depois de montados. Abra Segurança do Windows → Histórico de proteção, restaure e clique em Montar de novo.":
        "The game file (LittleBigPlanet.exe) is missing. Windows antivirus often removes new programs right after they are built. Open Windows Security → Protection history, restore it, then click Build again.",
    "Como restaurar o arquivo do jogo:\n\n1. Abra o menu Iniciar e digite Segurança do Windows.\n2. Entre em Proteção contra vírus e ameaças → Histórico de proteção.\n3. Procure o item com LittleBigPlanet.exe e escolha Restaurar.\n4. Para não acontecer de novo, em Configurações de proteção contra vírus e ameaças → Exclusões, adicione a pasta do port.\n\nDepois clique em Montar de novo. O jogo é montado do seu disco; nada é baixado do jogo.":
        "How to restore the game file:\n\n1. Open the Start menu and type Windows Security.\n2. Go to Virus & threat protection → Protection history.\n3. Find the item with LittleBigPlanet.exe and choose Restore.\n4. To stop it happening again, under Virus & threat protection settings → Exclusions, add the port folder.\n\nThen click Build again. The game is built from your own disc; nothing about the game is downloaded.",
    "Pronto para jogar (versão 01.30).":
        "Ready to play (version 01.30).",
    "Baixar de novo": "Download again", "Como resolver": "How to fix",
    "Refazer o passo da 01.30": "Redo the 01.30 step", 
    "O exe da 01.30 está montado, mas não é o que está escolhido para jogar. Clique em PREPARAR O JOGO.":
        "The 01.30 exe is built, but it is not the one chosen to play. Click PREPARE THE GAME.",
    # T-665 (issue #4): por que o JOGAR nao achou o exe
    "A versão 01.30 está escolhida, mas o único exe montado é o do jogo sem atualização. Clique em PREPARAR O JOGO para montar o exe da 01.30.":
        "Version 01.30 is selected, but the only exe built is the one for the game without the update. Click PREPARE THE GAME to build the 01.30 exe.",
    "A pasta da versão 01.30 não existe mais: escolha de novo (Preparar, passo do update). O exe do 01.30 já está montado.":
        "The 01.30 version folder no longer exists: choose it again (Prepare, update step). The 01.30 exe is already built.",

    "O exe do 01.30 está montado, mas falta o arquivo da versão 01.30 (work\\eboot\\EBOOT_01.30.elf): refaça o passo do update em Preparar.":
        "The 01.30 exe is built, but the 01.30 version file (work\\eboot\\EBOOT_01.30.elf) is missing: redo the update step in Prepare.",
    "ERRO: não achei o exe do jogo (LittleBigPlanet.exe) da versão": "ERROR: could not find the game exe (LittleBigPlanet.exe) for version",
    "Procurei em:": "I looked in:",
    "Clique em PREPARAR O JOGO (Preparar) para montar o exe.": "Click PREPARE THE GAME (Prepare) to build the exe.",
    "Falta preparar o jogo com a sua cópia (só na primeira vez).": "You still need to prepare the game with your copy (first time only).",
    "Vou preparar o jogo com a SUA cópia. Só na primeira vez: clique em PREPARAR O JOGO; eu faço tudo em ordem e só paro se precisar de você.":
        "I'll prepare the game with YOUR copy. First time only: click PREPARE THE GAME; I do everything in order and only stop if I need you.",
    "Procurando o seu jogo em Documentos, Downloads, Área de Trabalho e nos discos… Você também pode escolher.":
        "Looking for your game in Documents, Downloads, Desktop and your drives… You can also choose it yourself.",
    "  Achei a versão 01.30 em {pasta}": "  Found the 01.30 version in {pasta}",
    "Ler o seu jogo": "Read your game",
    "Versão 01.30": "01.30 version",
    "trocar": "change",
    "Comprou DLC? Adicionar DLC": "Bought DLC? Add DLC",
    "ADICIONAR DLC": "ADD DLC",
    "achei: {pasta}": "found: {pasta}",
    "baixo da Sony": "I download it from Sony",
    "preciso da pasta do seu jogo": "I need your game folder",
    "Não achei a versão 01.30 na pasta do seu jogo. Escolha a pasta do jogo digital (a que já tem a 01.30).":
        "I could not find version 01.30 in your game folder. Choose the digital game folder (the one that already has 01.30).",
    "baixo da Sony (~{gb} GB)": "I download it from Sony (~{gb} GB)",
    "já achei a sua": "already found yours",
    "vou procurar; se não achar, pergunto onde está": "I'll look for it; if I can't find it, I'll ask where it is",
    "pulado (o jogo fica sem o update)": "skipped (the game stays without the update)",
    "Vou fazer isto, nesta ordem:": "I'll do this, in this order:",
    "{n}. Baixar a versão 01.30 do servidor oficial da Sony: {tam} (versão mais nova do jogo)":
        "{n}. Download the 01.30 version from Sony's official server: {tam} (newest version of the game)",
    "Antes de começar": "Before starting",
    "{n}. Versão 01.30: não consegui falar com o servidor da Sony agora; pergunto de novo nessa etapa.":
        "{n}. 01.30 version: I couldn't reach Sony's server right now; I'll ask again at that step.",
    "{n}. Instalar {k} programa(s) para montar ({nomes}): precisa de ~{gb} GB livres durante a instalação. O Windows pode pedir sua permissão; instalar aceita a licença de cada um (só fontes oficiais).":
        "{n}. Install {k} program(s) to build ({nomes}): needs ~{gb} GB free during the install. Windows may ask for your permission; installing accepts each one's license (official sources only).",
    "conferindo o jogo e as ferramentas": "checking the game and the tools",
    "traduzindo o código do jogo": "translating the game code",
    "lendo os programas do jogo": "reading the game programs",
    "preparando as partes nativas": "preparing the native parts",
    "traduzindo os programas do jogo": "translating the game programs",
    "preparando a compilação": "preparing the build",
    "compilando": "compiling",
    "A montagem não começou: falta um arquivo do jogo, do port ou uma ferramenta, ou um deles não é o esperado.": "The build did not start: a game file, a port file or a tool is missing, or one of them is not the expected one.",
    "A montagem parou ao traduzir o código do jogo.": "The build stopped while translating the game code.",
    "A montagem parou ao ler os programas do jogo.": "The build stopped while reading the game programs.",
    "A montagem parou ao preparar as partes nativas.": "The build stopped while preparing the native parts.",
    "A montagem parou ao traduzir os programas do jogo.": "The build stopped while translating the game programs.",
    "A montagem parou ao preparar a compilação.": "The build stopped while preparing the build.",
    "A montagem parou ao compilar o jogo.": "The build stopped while compiling the game.",
    "A montagem parou.": "The build stopped.",
    "Clique em Tentar de novo; se repetir, clique em Relatar problema.": "Click Try again; if it repeats, click Report a problem.",
    "(estimado pelo tempo deste PC na última montagem)": "(estimated from this PC's last build time)",
    "(estimado pelo PC de referência)": "(estimated from the reference PC)",
    "{n}. Montar o jogo: {min} {onde} (~{gb} GB).": "{n}. Build the game: {min} {onde} (~{gb} GB).",
    "{n}. Montar o jogo de novo.": "{n}. Build the game again.",
    "Etapa {n} de {m}: montando o jogo — {nome} ({i} de {k}{arq}), {feito} min até agora{falta}": "Step {n} of {m}: building the game — {nome} ({i} of {k}{arq}), {feito} min so far{falta}",
    "Disco {disco} com {livre} GB livres (precisa de ~{precisa} GB)": "Drive {disco} has {livre} GB free (needs ~{precisa} GB)",
    "libere espaço antes": "free up space first",
    "COMEÇAR": "START",
    "Consultando a versão 01.30 no servidor da Sony...": "Checking the 01.30 version on Sony's server...",
    "  Pasta do jogo + atualização: forma da 01.30 completa.": "  Game folder + update: the 01.30 layout is complete.",
    "  Aviso: faltam {n} arquivo(s) da forma da 01.30: {nomes}": "  Warning: {n} file(s) of the 01.30 layout are missing: {nomes}",
    "Lendo o EBOOT.BIN do seu disco...": "Reading the EBOOT.BIN from your disc...",
    "Conferindo o EBOOT.elf que já estava ao lado do jogo...": "Checking the EBOOT.elf that was already next to the game...",
    "Não consegui ler o EBOOT.BIN do seu disco. Clique em Tentar de novo; se repetir, clique em Relatar problema.":
        "I couldn't read the EBOOT.BIN from your disc. Click Try again; if it happens again, click Report a problem.",
    "A pasta do jogo não tem USRDIR/EBOOT.BIN.": "The game folder has no USRDIR/EBOOT.BIN.",
    "Pasta da versão 01.30 (NPUA80472, com USRDIR dentro)": "01.30 version folder (NPUA80472, with USRDIR inside)",
    "Não consegui falar com o servidor da Sony para baixar a versão 01.30. Confira a internet e clique em Tentar de novo.":
        "I couldn't reach Sony's server to download the 01.30 version. Check your internet and click Try again.",
    "Já tenho a pasta": "I already have the folder",
    "Lendo o EBOOT.BIN da atualização...": "Reading the update's EBOOT.BIN...",
    # T-878 etapa 5: Preparar com a versão digital (NPUA80316 + a licença da pessoa)
    "  A pasta do jogo digital já tem a versão 01.30.": "  The digital game folder already has version 01.30.",
    "Falta a sua licença (.rap) do jogo digital. Refaça a configuração inicial (Avançado) e escolha a licença da sua compra.":
        "Your license (.rap) for the digital game is missing. Redo the first-time setup (Advanced) and pick the license from your purchase.",
    "O launcher não busca nem cria licenças.": "The launcher never looks for or creates licenses.",
    "Lendo o EBOOT.BIN da atualização com a sua licença...": "Reading the update's EBOOT.BIN with your license...",
    "Não consegui ler o EBOOT.BIN da versão 01.30 com a sua licença. Clique em Tentar de novo; se repetir, use Copiar detalhes.":
        "I couldn't read the 01.30 version's EBOOT.BIN with your license. Click Try again; if it happens again, use Copy details.",
    "A pasta do jogo digital não abriu com a sua licença:\n{pasta}\nEscolha a licença (.rap) da sua compra.":
        "The digital game folder did not open with your license:\n{pasta}\nChoose the license (.rap) of your purchase.",
    "O servidor do host recusou a conta '{apelido}' (código {codigo}). Tente outro apelido.":
        "The host's server refused the account '{apelido}' (code {codigo}). Try another nickname.",
    "Não consegui falar com o servidor do host em {host}. Confira se o host está com o servidor ligado e se os dois estão no mesmo grupo do Radmin VPN.":
        "I couldn't reach the host's server at {host}. Check that the host has the server on and that both of you are in the same Radmin VPN group.",
    "Conferindo o EBOOT.elf que já estava na pasta da atualização...": "Checking the EBOOT.elf that was already in the update folder...",
    "Não consegui ler o EBOOT.BIN da versão 01.30. Clique em Tentar de novo; se repetir, use Copiar detalhes.":
        "I couldn't read the 01.30 version's EBOOT.BIN. Click Try again; if it happens again, use Copy details.",
    "A pasta da atualização não tem USRDIR/EBOOT.BIN.": "The update folder has no USRDIR/EBOOT.BIN.",
    "Etapa {n} de {m}: baixando a versão 01.30 da Sony: {a:.0f} de {b:.0f} MB":
        "Step {n} of {m}: downloading the 01.30 version from Sony: {a:.0f} of {b:.0f} MB",
    "Etapa {n} de {m}: instalando a versão 01.30 ({i} de {k})...": "Step {n} of {m}: installing the 01.30 version ({i} of {k})...",
    "O download da atualização não terminou. Clique em Tentar de novo (continua de onde parou).":
        "The update download didn't finish. Click Try again (it resumes where it stopped).",
    "Preparar agora": "Prepare now",
    "Montar agora": "Build now",
    "Fechar e abrir": "Close and reopen",
    # T-513: Adicionar DLC
    "Adicionar DLC": "Add DLC", "9) Adicionar DLC": "9) Add DLC",
    "  Instalando a DLC: {p}%": "  Installing the DLC: {p}%",
    "Adicionando DLC na pasta do update: {pasta}": "Adding DLC to the update folder: {pasta}",
    "Antes de jogar, clique em PREPARAR O JOGO (ele prepara os gráficos das DLCs).":
        "Before playing, click PREPARE THE GAME (it prepares the DLC graphics).",
    "Configure a versão 01.30 primeiro (etapa 'Versão 01.30'): a DLC é instalada dentro dela.":
        "Set up the 01.30 version first (step '01.30 version'): the DLC is installed inside it.",
    "DLC do PS3": "PS3 DLC",
    "DLC: escolha os .pkg (e .edat ou .rap, se tiver)": "DLC: choose the .pkg files (and .edat or .rap, if you have them)",
    "DLCs ativadas: {lista}.": "DLCs activated: {lista}.",
    "Deixei de lado o que não é DLC: {nomes}": "Skipped what is not DLC: {nomes}",
    "Espere o PREPARAR O JOGO terminar antes de adicionar DLC.": "Wait for PREPARE THE GAME to finish before adding DLC.",
    "Falta espaço no disco: precisa de {mb:.0f} MB, tem {livre:.0f} MB.": "Not enough disk space: needs {mb:.0f} MB, has {livre:.0f} MB.",
    "Feche o jogo antes de adicionar DLC.": "Close the game before adding DLC.",
    "Nenhum .pkg ou .edat na seleção.": "No .pkg or .edat in the selection.",
    "Nenhuma DLC nova nesta seleção.": "No new DLC in this selection.",
    "Não consegui instalar a DLC: {erro}": "Could not install the DLC: {erro}",
    "Nenhuma DLC comprada na pasta do update para este .rap ({nomes}). Escolha também o .pkg da DLC.":
        "No purchased DLC in the update folder for this .rap ({nomes}). Also choose the DLC's .pkg.",
    "{arquivo} não é um .rap válido (um .rap tem 16 bytes).": "{arquivo} is not a valid .rap (a .rap has 16 bytes).",
    "fases {nomes}": "stages {nomes}",
    "{arquivo} não tem conteúdo de DLC (nada dentro de USRDIR).": "{arquivo} has no DLC content (nothing inside USRDIR).",
    "{arquivo} não é um .edat válido (cabeçalho NPD ausente).": "{arquivo} is not a valid .edat (no NPD header).",
    "{arquivo} é de outro jogo ({codigo}); este port é do {titulo}.": "{arquivo} is from another game ({codigo}); this port is {titulo}.",
    "{arquivo} é uma atualização ou o jogo inteiro, não DLC. Use a etapa 'Versão 01.30'.":
        "{arquivo} is an update or the whole game, not DLC. Use the step '01.30 version'.",
    "{arquivo}: não consegui gravar na pasta do update ({motivo}).": "{arquivo}: could not write to the update folder ({motivo}).",
    "{arquivo}: não consegui ler o arquivo ({motivo}).": "{arquivo}: could not read the file ({motivo}).",
    "{arquivo}: o pacote está corrompido ou não é um .pkg do PS3 ({motivo}).": "{arquivo}: the package is corrupted or is not a PS3 .pkg ({motivo}).",
    "{arquivo}: o pacote tem um nome de arquivo inválido ou fora da pasta ({nome}); nada foi instalado.":
        "{arquivo}: the package has an invalid file name or a path outside the folder ({nome}); nothing was installed.",
    "{n} DLC(s) comprada(s) liberada(s) com o arquivo .rap da sua conta.":
        "{n} purchased DLC(s) unlocked with your account's .rap file.",
    "{n} DLC(s) comprada(s) ainda precisam do arquivo .rap da sua conta (o nome dele é o código da DLC). Clique em Adicionar DLC de novo e escolha o .rap.":
        "{n} purchased DLC(s) still need your account's .rap file (its name is the DLC code). Click Add DLC again and choose the .rap.",
    "Estes .rap não são de nenhuma DLC instalada: {nomes}": "These .rap files do not belong to any installed DLC: {nomes}",
    "{n} ajudante(s)": "{n} assist(s)", "{n} extra(s)": "{n} extra(s)", "{n} roupa(s)": "{n} costume(s)",
    # T-570 (shader_tool.py): aqui tambem, porque um teste recarrega o i18n e o setdefault do modulo se perde
    "preparando os shaders ({n} de {m})": "preparing the shaders ({n} of {m})",
    "preparando os shaders": "preparing the shaders",
    "Preparando os shaders ao mesmo tempo (a ferramenta do kit; o jogo não precisa estar montado).":
        "Preparing the shaders at the same time (the kit's tool; the game does not need to be built yet).",
    "Shaders prontos ({s} s).": "Shaders ready ({s} s).",
    "Os shaders já estavam prontos.": "The shaders were already ready.",
    "Não deu para preparar os shaders agora ({motivo}); o Jogar prepara na 1ª vez.":
        "Could not prepare the shaders now ({motivo}); Play prepares them the first time.",
    "Terminando os shaders: {n} de {m}...": "Finishing the shaders: {n} of {m}...",
    "Ferramenta de shaders baixada da release e conferida.": "Shader tool downloaded from the release and checked.",
    "Não deu para baixar a ferramenta de shaders ({motivo}); o Jogar prepara na 1ª vez.":
        "Could not download the shader tool ({motivo}); Play prepares the shaders the first time.",
}


EN.update({                             # T-677
    "Esta pasta não é a do LittleBigPlanet digital (NPUA80472). Escolha a pasta NPUA80472 "
    "(com PARAM.SFO e USRDIR\\EBOOT.BIN dentro).":
        "This folder is not the digital LittleBigPlanet one (NPUA80472). Choose the NPUA80472 folder "
        "(with PARAM.SFO and USRDIR\\EBOOT.BIN inside).",
})

EN.update({                             # T-671
    "Espere terminar o que está rodando agora: {tarefa}.": "Wait for what is running now to finish: {tarefa}.",
    "Fechar": "Close",
    "Ainda está rodando: {tarefa}. Se fechar agora, ela para no meio e precisa ser feita de novo. Fechar mesmo assim?":
        "Still running: {tarefa}. If you close now, it stops halfway and has to be done again. Close anyway?",
    "O launcher já está aberto (veja a barra de tarefas).": "The launcher is already open (check the taskbar).",
})

EN.update({                             # T-735 (atualizacao rapida: lift_estavel + estimativa do montar de novo)
    "  PORT_FORCAR_LIFT=1: todos os passos de geração serão refeitos.": "  PORT_FORCAR_LIFT=1: every code generation step will be redone.",
    "  O código do jogo não mudou desde a última montagem: os passos de geração serão pulados.":
        "  The game code has not changed since the last build: the code generation steps will be skipped.",
    "  Igual à última montagem (entradas e saídas sem mudança): passo pulado.":
        "  Same as the last build (inputs and outputs unchanged): step skipped.",
    "  Refazendo: {motivo}.": "  Redoing: {motivo}.",
    "  Código gerado: {rodaram} passo(s) rodaram, {pulados} pulado(s); {data_mantida} arquivo(s) iguais mantiveram a data (não recompilam), {mudaram} mudaram, {novos} novo(s), {sumiram} saíram.":
        "  Generated code: {rodaram} step(s) ran, {pulados} skipped; {data_mantida} identical file(s) kept their date (not recompiled), {mudaram} changed, {novos} new, {sumiram} removed.",
    "PORT_FORCAR_LIFT=1": "PORT_FORCAR_LIFT=1",
    "sem carimbo (primeira vez)": "no stamp yet (first time)",
    "a montagem anterior parou no meio": "the previous build stopped halfway",
    "sem carimbo deste passo": "no stamp for this step",
    "falta uma entrada": "an input is missing",
    "as entradas mudaram": "the inputs changed",
    "faltam as saidas": "the outputs are missing",
    "as saidas mudaram ou faltam": "the outputs changed or are missing",
    "roda junto com": "runs together with",
    "pode mudar com": "may change with",
    "O código do jogo mudou: quando o launcher reabrir, clique em MONTAR DE NOVO; o jogo é recompilado inteiro (demora como na primeira vez).":
        "The game code changed: when the launcher reopens, click BUILD AGAIN; the whole game is recompiled (takes as long as the first time).",
    "O código do port mudou: quando o launcher reabrir, clique em MONTAR DE NOVO; só o que mudou é recompilado (costuma levar poucos minutos).":
        "The port code changed: when the launcher reopens, click BUILD AGAIN; only what changed is recompiled (usually a few minutes).",
    "Só o launcher e os textos mudaram: não precisa montar o jogo de novo.":
        "Only the launcher and texts changed: no need to build the game again.",
    "montar de novo só o que mudou: {min}": "build again only what changed: {min}",
    "montar de novo o jogo inteiro (o código do jogo mudou): {min}": "build the whole game again (the game code changed): {min}",
    "Versão nova do port instalada: só o código do port mudou, a montagem recompila só o que mudou ({min}). Clique em MONTAR DE NOVO.":
        "New port version installed: only the port code changed, the build recompiles only what changed ({min}). Click BUILD AGAIN.",
    "Versão nova do port instalada: o código do jogo mudou, a montagem recompila o jogo inteiro ({min}). Clique em MONTAR DE NOVO.":
        "New port version installed: the game code changed, the build recompiles the whole game ({min}). Click BUILD AGAIN.",
})

try:                                    # T-532: as frases do atualizador moram no updater.py (EN_UPD); aqui entram de novo a cada import/reload
    import updater as _updater
    EN.update(_updater.EN_UPD)
except Exception:                       # circular no 1o import (o proprio updater se registra) ou sem o updater: segue sem
    pass

# T-182: textos do assistente digital que estavam sem traducao (test_en_sem_portugues)
EN.update({
    '  Achei a sua licença do jogo e guardei no port (só neste PC).': '  I found your game license and saved it in the port (only on this PC).',
    'Entrar no jogo de (apelido do amigo)': "Join (friend's nickname)'s game",
    'Ainda estou procurando o seu jogo. Espere um pouco ou escolha a pasta.':
        'Still looking for your game. Wait a moment or choose the folder.',
    'Gerar e compilar o LittleBigPlanet (lift PPU + SPU + build)':
        'Generate and build LittleBigPlanet (PPU + SPU lift + build)',
    'Uma atualização anterior parou no meio e não consigo ler o registro dela. Nada foi alterado e os arquivos antigos '
    'continuam em user\\atualizacao_velho. Extraia o pacote de novo por cima desta pasta e mande um relato do problema.':
        'A previous update stopped halfway and I cannot read its record. Nothing was changed and the old files are still in '
        'user\\atualizacao_velho. Extract the package again over this folder and send a problem report.',
    'Escolher o arquivo .rap': 'Choose the .rap file',
    'Esta licença não abre o jogo: {motivo}': 'This license does not open the game: {motivo}',
    'Licença': 'License',
    'Não achei a sua licença do jogo (arquivo .rap da sua compra). Ela costuma ficar em dev_hdd0\\home\x0000001\\exdata do RPCS3. Escolha o arquivo .rap.': 'I could not find your game license (the .rap file from your purchase). It is usually in the exdata folder of RPCS3. Choose the .rap file.',
    'Sem função no jogo': 'No function in the game',
    'Sua licença do jogo (.rap)': 'Your game license (.rap)',
})

try:                                    # T-668: as frases do Relatar problema moram no diag.py (EN_DIAG), como as do updater
    import diag as _diag
    EN.update(_diag.EN_DIAG)
except Exception:
    pass

EN.update({                             # T-262/T-263
    "A pasta do port está no OneDrive ({pasta}): a sincronização prende arquivos no meio da montagem e enche a sua nuvem. "
    "Mova a pasta do port para C:\\Jogos antes de começar.":
        "The port folder is in OneDrive ({pasta}): syncing locks files in the middle of the build and fills your cloud. "
        "Move the port folder to C:\\Games before starting.",
    "O caminho da pasta do port tem {n} caracteres (o máximo é {max}): os arquivos da montagem passariam do limite do "
    "Windows. Mova a pasta do port para C:\\Jogos e abra o launcher de lá.":
        "The port folder path has {n} characters (the maximum is {max}): the build files would go past the Windows "
        "limit. Move the port folder to C:\\Games and open the launcher from there."})

EN.update({                             # T-264
    "Seu IP no Radmin: {ip}": "Your Radmin IP: {ip}",
    "Este PC não tem IP do Radmin (26.x): abra o Radmin VPN e entre no mesmo grupo do host antes de jogar.":
        "This PC has no Radmin IP (26.x): open Radmin VPN and join the host's group before playing."})

EN.update({                             # T-260
    "(pouca memória livre agora: compila {n} arquivo(s) por vez, demora mais)":
        "(little free memory now: compiles {n} file(s) at a time, takes longer)"})

EN.update({                             # T-253 (impressao digital da montagem no Avancado)
    "Montagem": "Build",
    "Montagem igual à referência (mesmo código do jogo traduzido): joga online com quem tem a mesma versão do kit.":
        "Build equal to the reference (same translated game code): plays online with anyone on the same kit version.",
    "AVISO: a montagem saiu diferente da referência em {lista}: o online com quem tem a referência pode dessincronizar. "
    "Clique em Relatar problema.":
        "WARNING: the build differs from the reference in {lista}: online with someone on the reference may desync. "
        "Click Report a problem."})

EN.update({                             # T-248 (causa conhecida na tela de erro do PREPARAR)
    "O caminho da pasta do jogo tem acento ou letra especial e a montagem não aceitou. Mova a pasta para um caminho sem "
    "acento (por exemplo C:\\Jogos\\LBP) e clique em Tentar de novo.":
        "The game folder path has an accent or special letter and the build did not accept it. Move the folder to a path "
        "without accents (for example C:\\Games\\LBP) and click Try again.",
    "A pasta do jogo mudou de lugar depois da última montagem. Clique em Tentar de novo: a compilação recomeça nesta pasta.":
        "The game folder was moved after the last build. Click Try again: the compile starts over in this folder.",
    "Acabou o espaço no disco durante a montagem. Libere espaço e clique em Tentar de novo.":
        "The disk ran out of space during the build. Free some space and click Try again."})
