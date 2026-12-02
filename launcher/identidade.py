"""Identidade do launcher do LittleBigPlanet (T-182, pedido do usuario de 30/11): tudo o que e' "cara" fica AQUI.

O launcher do All-Stars so serviu de molde das mecanicas. Este arquivo diz como o do LBP se chama, que cores e fontes usa,
que verbos tem nos botoes e que recursos estao ligados. A logica (launcher.py, wizard.py...) so le daqui.

Estilo: artesanal ORIGINAL (papelao, feltro/tecido, costura pespontada, madeira, botoes de costura, etiquetas de papel,
cores quentes), desenhado por codigo (tema_lbp.py, Canvas puro). Nao ha logotipo, personagem, arte, fonte nem imagem do
jogo, nem arte do All-Stars: o nome e' texto simples e as fontes sao as que o proprio Windows traz.

Tema ligado por padrao NESTE ramo; LBP_TEMA=0 volta ao visual herdado. Visual unico: A (papelao claro), escolhido pelo
Jogador1 em 30/11.
"""
import os

TEMA_ATIVO = os.environ.get("LBP_TEMA", "1") != "0"

# ----------------------------------------------------------------------------------------------- nome
NOME = "LittleBigPlanet"
SUBTITULO = "port para PC"                                   # EN: ver EN abaixo
JANELA = "LittleBigPlanet — port para PC"                    # a mesma chave do i18n (launcher.__init__)

# ----------------------------------------------------------------------------------------------- verbos dos botoes
# O launcher chama t(VERBOS[chave]); o EN esta no i18n.py (JOGAR, JOGAR ONLINE, PREPARAR O JOGO...).
VERBOS = {
    "jogar": "JOGAR",
    "online": "JOGAR ONLINE",
    "preparar": "PREPARAR O JOGO",
    "remontar": "MONTAR DE NOVO",
    "opcoes": "OPÇÕES",
    "pasta": "PASTA DO JOGO",
}

# ----------------------------------------------------------------------------------------------- recursos
# True = aparece na tela. False = o All-Stars tinha, o LBP1 nao (ou nao se sabe): fica escondido ate conferir
# (docs/T182_INVENTARIO_LAUNCHER.md diz o porque de cada um). A logica do recurso nao foi apagada.
RECURSOS = {
    "dlc": False,                   # Adicionar DLC: o dlc_install grava em USRDIR/entitlements (layout do All-Stars); nao provado no LBP1
    "trofeus": False,               # a aba Trofeus ja esta fora do PAGES (T-161)
    "mods": False,                  # T-236: o botao 'Mods (em breve)' so dava um aviso
    "icones_botao": False,          # RSX_BTN_ICONS / port_botoes.txt: nada no runtime le (o jogo mostra os botoes do PS3)
    "teclado_menu": False,          # PAD_KB_MENU: nada no runtime le
    "versao_jogo": False,           # Avancado > Versao do jogo: so a 01.30 existe no LBP (a outra opcao nao tem exe)
    "guardar_cache": False,         # Guardar cache entre partidas: o hdd1 do LBP so tem cache/ e output/ vazios; sem efeito comprovado
    "jogadores": False,             # [controles] jogador1..4: o cellPad.c do runtime nao le (cada pad pega a menor porta livre)
    "res_1080p": False,             # "1080p (1,5x)": o runtime le RSX_RES_SCALE com atoi (1,5 vira 1); ligar quando o T-189 (trem 49) trouxer o 1,5x
    "online": True,                 # JOGAR ONLINE + apelido (o objetivo 3 do port)
}

# ----------------------------------------------------------------------------------------------- fontes
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
F_TITULO = "Segoe Print" if TEMA_ATIVO and os.path.isfile(os.path.join(_FONTS, "segoepr.ttf")) else "Segoe UI Black"
F_CORPO = "Segoe UI"

# ----------------------------------------------------------------------------------------------- paleta das telas (A)
PAPEL = "#e8d5ae"          # papelao claro (fundo das paginas)
PAPEL2 = "#f5e9cd"         # papel mais claro (cartoes, campos)
PAPEL3 = "#ecdcb8"         # listra alternada
MADEIRA = "#5a3a22"        # barra lateral
TINTA = "#3a2415"          # texto
TINTA2 = "#6b5338"         # texto de apoio
CREME = "#fff4dc"          # texto sobre feltro / botao
FELTRO = "#2f6f73"         # botao comum (feltro verde-azulado)
FELTRO_HI = "#3f8a8f"
FELTRO_LO = "#235a5e"
FERRUGEM = "#a63f17"       # destaque / botao principal (terracota)
FERRUGEM_HI = "#c24f22"
MOSTARDA = "#e0a526"       # linha de costura, argola (so desenho)
HOVER_LINHA = "#f3d9a6"   # linha da tabela de Controles sob o mouse
LINHA = "#b79d70"
LINHA_HI = "#8c6d3f"

# cor antiga (azul/dourado herdado) -> cor nova. launcher.py e wizard.py chamam K("#xxxxxx") em cada literal de cor,
# entao uma troca de paleta e' trocar esta tabela (a logica nao muda).
K_MAP = {
    "#071a3d": PAPEL, "#06204a": PAPEL, "#0d2a5c": PAPEL2, "#0a2250": PAPEL3, "#05143a": MADEIRA,
    "#e8f0ff": TINTA, "#ffffff": TINTA, "#fafafa": TINTA, "#9db3d6": TINTA2, "#c9d8f0": CREME,
    "#f6b21b": FERRUGEM, "#ffd25a": FERRUGEM_HI, "#14213d": CREME,
    "#d9980f": "#8a3010", "#5a5030": "#cdb78f", "#2a2a2a": "#8a7650", "#5f7399": "#8a7650",
    "#7dff8a": "#2f7d32", "#9dff9d": "#2f7d32", "#ff8a8a": "#b3261e", "#ff6b6b": "#b3261e", "#ffb36b": "#9a5200",
    "#f0d79f": "#5a3b00", "#152849": "#f6dfa0",
    "#1f4a8c": LINHA, "#1d3f7a": LINHA, "#3f7fd8": LINHA_HI, "#3f6db5": LINHA_HI, "#41648f": LINHA_HI,
    "#1a4a8f": "#3f8085", "#1e5bb5": FELTRO_HI, "#123468": FELTRO, "#0e2a57": FELTRO_LO,
    "#0d2a52": PAPEL2, "#153d6e": "#f3d9a6", "#a8d0ff": FERRUGEM_HI, "#8bbcff": MOSTARDA,
    "#16305c": "#cdb78f", "#0c2247": "#d9c8a2",
    "#202020": TINTA, "#1c1c20": TINTA,
}


def K(cor):
    """Cor do tema para uma cor herdada. Tema desligado: devolve a mesma cor."""
    return K_MAP.get(cor.lower(), cor) if TEMA_ATIVO else cor


# ----------------------------------------------------------------------------------------------- a Inicio (duas variacoes)
HOME = {
    "A": dict(  # papelao claro (unico)
        nome="Papelão claro", fundo="#d9bd8c", fundo2="#cfae78", painel="#f5e9cd", painel_borda="#b79d70", costura="#c24f22",
        titulo="#3a2415", sub_bg="#e0a526", sub_fg="#3a2415", texto="#3a2415", apoio="#6b5338", ok="#2f7d32", aviso="#9a4a00",
        botao="#2f6f73", botao_hi="#3f8a8f", botao_fg="#fff4dc", botao_costura="#f1d28a",
        principal="#a63f17", principal_hi="#c24f22", principal_fg="#fff4dc", principal_costura="#ffe3a8",
        chip_bg="#2f6f73", chip_line="#1f4a4d", chip_fg="#fff4dc", madeira="#8a5a33", madeira_linha="#6e4526",
        retalhos=("#c24f22", "#2f6f73", "#e0a526", "#7b4a8a"), fita="#f3e3b0",
    ),
}


def home():
    return HOME["A"]


# ----------------------------------------------------------------------------------------------- textos que mudam
# PT novo -> EN (o launcher junta isto ao i18n.EN ao abrir; o PT esta no proprio codigo)
EN = {
    "port para PC": "PC port",
    "JOGAR ONLINE": "PLAY ONLINE",
    "Agarrar": "Grab",
    "Menu / pausa": "Menu / pause",
    "Quadrado": "Square",
    "Triângulo": "Triangle",
    "Círculo": "Circle",
    "Direcional": "D-pad",
    "Sem função no jogo": "No use in the game",
}

# nome da funcao de cada botao, na tabela de Controles. So o que o repo prova: pular (X; T-074 segurou X no pulo longo),
# agarrar (R1; T-077 usou R1 e o pulo ficou baixo) e Start abrir o menu (CRITICA_T5). O resto mostra so o nome do botao do PS3 (Jogador1/coord 30/11: nunca "a conferir" na tela).
FUNCOES = {
    "cross": "Pular", "r1": "Agarrar", "start": "Menu / pausa",
    "square": "Quadrado", "triangle": "Triângulo", "circle": "Círculo", "l1": "L1", "l2": "L2",
    "r2": "R2", "l3": "L3", "r3": "R3", "select": "SELECT",
    "up": "Direcional", "down": "Direcional", "left": "Direcional", "right": "Direcional",
}
