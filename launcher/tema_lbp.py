"""Desenho do tema artesanal do LBP (T-182): papelao, feltro, costura pespontada, madeira, botoes de costura, etiquetas.
Tudo em Canvas puro, por codigo, sem imagem nem fonte do jogo. Cores e fontes vem de identidade.py."""
import random

import identidade as ID


def pontos_arredondado(x0, y0, x1, y1, r):
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
            x0, y0 + r, x0, y0]


def feltro(c, x0, y0, x1, y1, r, fill, outline="", tags=(), **kw):
    """Retalho de feltro (retangulo de cantos redondos)."""
    return c.create_polygon(pontos_arredondado(x0, y0, x1, y1, r), smooth=True, fill=fill, outline=outline, tags=tags, **kw)


def costura(c, x0, y0, x1, y1, r, cor, inset, w=2, tags=()):
    """Costura pespontada: linha tracejada por dentro da borda."""
    return c.create_polygon(pontos_arredondado(x0 + inset, y0 + inset, x1 - inset, y1 - inset, max(2, r - inset)),
                            smooth=True, fill="", outline=cor, width=w, dash=(6, 4), tags=tags)


def pintas(c, x0, y0, x1, y1, cor, n, seed, tags=(), tam=2):
    """Fibras/pintas do material (papelao ou feltro)."""
    rnd = random.Random(seed)
    for _ in range(n):
        x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        c.create_line(x, y, x + rnd.uniform(-tam, tam) * 2, y + rnd.uniform(-tam, tam), fill=cor, tags=tags)


def botao_de_costura(c, x, y, r, cor, furo, tags=()):
    """Botao de roupa com 4 furos e uma cruz de linha."""
    c.create_oval(x - r, y - r, x + r, y + r, fill=cor, outline=furo, width=1, tags=tags)
    c.create_oval(x - r * .72, y - r * .72, x + r * .72, y + r * .72, fill="", outline=furo, tags=tags)
    d = r * .28
    for dx, dy in ((-d, -d), (d, -d), (-d, d), (d, d)):
        c.create_oval(x + dx - 1.5, y + dy - 1.5, x + dx + 1.5, y + dy + 1.5, fill=furo, outline="", tags=tags)
    c.create_line(x - d, y - d, x + d, y + d, fill=furo, tags=tags)
    c.create_line(x + d, y - d, x - d, y + d, fill=furo, tags=tags)


def retalho(c, x, y, w, h, cor, borda, linha, padrao, S, seed, tags=()):
    """Retalho de tecido torto, com costura e um padrao (bolinhas, listras ou xadrez)."""
    pts = [x, y + S(4), x + w, y, x + w + S(3), y + h, x + S(2), y + h + S(5)]
    c.create_polygon(pts, fill=cor, outline=borda, tags=tags)
    ix0, iy0, ix1, iy1 = x + S(8), y + S(9), x + w - S(5), y + h - S(5)
    if padrao == "bolinhas":
        for i in range(int((ix1 - ix0) // S(14)) + 1):
            for j in range(int((iy1 - iy0) // S(14)) + 1):
                px = ix0 + i * S(14) + (S(7) if j % 2 else 0)
                py = iy0 + j * S(14)
                if px < ix1 - S(3) and py < iy1 - S(3):
                    c.create_oval(px - S(3), py - S(3), px + S(3), py + S(3), fill=linha, outline="", tags=tags)
    elif padrao == "listras":
        k = ix0
        while k < ix1:
            c.create_line(k, iy0, k - S(10), iy1, fill=linha, width=S(3), tags=tags)
            k += S(14)
    else:
        for k in range(int(ix0), int(ix1), S(16)):
            c.create_line(k, iy0, k, iy1, fill=linha, width=S(2), tags=tags)
        for k in range(int(iy0), int(iy1), S(16)):
            c.create_line(ix0, k, ix1, k, fill=linha, width=S(2), tags=tags)
    c.create_polygon([x + S(4), y + S(8), x + w - S(2), y + S(4), x + w, y + h - S(3), x + S(5), y + h + S(1)],
                     fill="", outline=linha, dash=(5, 4), width=2, tags=tags)


def etiqueta(c, x, y, w, h, texto, fonte, bg, fg, borda, S, tags=()):
    """Etiqueta de papel com furo e barbante, levemente torta."""
    pts = [x + S(14), y + S(2), x + w, y, x + w - S(2), y + h, x + S(14), y + h - S(2), x, y + h / 2]
    c.create_polygon(pts, fill=bg, outline=borda, width=1, tags=tags)
    c.create_oval(x + S(10), y + h / 2 - S(4), x + S(18), y + h / 2 + S(4), fill="", outline=borda, width=2, tags=tags)
    c.create_text(x + S(30), y + h / 2, text=texto, anchor="w", font=fonte, fill=fg, tags=tags)


def tabua(c, x0, y0, x1, y1, cor, veio, S, seed, tags=()):
    """Tabua de madeira com veios."""
    c.create_rectangle(x0, y0, x1, y1, fill=cor, outline=veio, tags=tags)
    rnd = random.Random(seed)
    for _ in range(int((x1 - x0) / S(6))):
        x = rnd.uniform(x0, x1)
        y = rnd.uniform(y0 + S(2), y1 - S(2))
        c.create_line(x, y, x + rnd.uniform(S(20), S(90)), y + rnd.uniform(-1, 1), fill=veio, tags=tags)
    for k in (x0 + S(18), x1 - S(18)):
        botao_de_costura(c, k, (y0 + y1) / 2, S(4), veio, cor, tags=tags)


def fundo_inicio(c, S, home_w, home_h, V):
    """Fundo da Inicio: papelao/feltro com pintas, painel esquerdo costurado, retalhos e tabua no lado direito."""
    W, H = S(4000), S(1300)
    c.create_rectangle(0, 0, W, H, fill=V["fundo"], width=0, tags="art")
    for y in range(0, H, S(7)):                  # papelao ondulado: listras finas
        c.create_line(0, y, W, y, fill=V["fundo2"], tags="art")
    pintas(c, 0, 0, S(2000), S(1300), V["fundo2"], 700, 7, tags="art", tam=3)
    # lado direito: retalhos, fita, botoes
    px = S(480)
    ret = V["retalhos"]
    retalho(c, px + S(40), S(110), S(150), S(130), ret[0], V["painel_borda"], V["fita"], "bolinhas", S, 1, tags="art")
    retalho(c, px + S(230), S(150), S(130), S(160), ret[1], V["painel_borda"], V["fita"], "listras", S, 2, tags="art")
    retalho(c, px + S(60), S(290), S(170), S(120), ret[2], V["painel_borda"], "#b8860b", "xadrez", S, 3, tags="art")
    retalho(c, px + S(300), S(370), S(120), S(110), ret[3], V["painel_borda"], V["fita"], "bolinhas", S, 4, tags="art")
    # fitas de papel colando os retalhos
    for fx, fy, fw, fh in ((px + S(150), S(100), S(70), S(20)), (px + S(330), S(300), S(20), S(70)),
                           (px + S(30), S(405), S(80), S(20))):
        c.create_rectangle(fx, fy, fx + fw, fy + fh, fill=V["fita"], outline=V["painel_borda"], stipple="gray75", tags="art")
    for bx, by, br, bc in ((px + S(255), S(130), S(11), V["principal"]), (px + S(410), S(340), S(9), V["botao"]),
                           (px + S(130), S(250), S(8), V["sub_bg"])):
        botao_de_costura(c, bx, by, br, bc, V["painel_borda"], tags="art")
    # linha de barbante em ziguezague
    zz = []
    for i in range(14):
        zz += [px + S(30) + i * S(30), S(500) + (S(10) if i % 2 else 0)]
    c.create_line(*zz, fill=V["costura"], width=2, dash=(7, 4), tags="art")
    # tabua de madeira no pe
    tabua(c, S(430), S(560), S(4000), S(650), V["madeira"], V["madeira_linha"], S, 11, tags="art")
    painel(c, S, V)


def painel(c, S, V):
    """Painel esquerdo (menu): feltro/papel costurado."""
    H = S(1300)
    pw = S(430)
    c.create_rectangle(0, 0, pw, H, fill=V["painel"], width=0, tags="art")
    pintas(c, 0, 0, pw, S(1300), V["painel_borda"], 260, 5, tags="art", tam=2)
    c.create_line(pw, 0, pw, H, fill=V["painel_borda"], width=S(3), tags="art")
    c.create_line(pw - S(8), 0, pw - S(8), H, fill=V["costura"], width=2, dash=(7, 5), tags="art")


def titulo_inicio(c, S, V, sub_texto, x):
    """Nome em texto simples + etiqueta com o subtitulo."""
    c.create_text(x + 2, S(76) + 2, anchor="w", text=ID.NOME, font=(ID.F_TITULO, 28, "bold"), fill=V["painel_borda"], tags="art")
    c.create_text(x, S(76), anchor="w", text=ID.NOME, font=(ID.F_TITULO, 28, "bold"), fill=V["titulo"], tags="art")
    etiqueta(c, x - S(2), S(108), S(170), S(34), sub_texto, (ID.F_CORPO, 11, "bold"), V["sub_bg"], V["sub_fg"],
             V["painel_borda"], S, tags="art")


def lateral(c, S, w, h, ativo_y, selecionado):
    """Barra lateral de madeira (tabuas verticais)."""
    c.create_rectangle(0, 0, w, S(1300), fill=ID.MADEIRA, width=0)
    for k in range(0, w, S(50)):
        c.create_line(k, 0, k, S(1300), fill="#46291a", width=2)
    pintas(c, 0, 0, w, S(1300), "#6e4a2e", 120, 3, tam=3)
    c.create_line(w - S(2), 0, w - S(2), S(1300), fill=ID.MOSTARDA, width=S(3))
