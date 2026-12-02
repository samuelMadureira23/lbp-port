"""Desenho PROPRIO dos controles (T-274) num tk.Canvas: linhas finas, a funcao de cada botao ao lado, no tema do
launcher (estilo da tela de controles do GoW 2018, sem copiar arte nenhuma). Coordenadas num quadro de 720x360.

draw(canvas, kind, mapping, labels, on_click, waiting=None, ox=0, oy=0)
  kind     = 'ds4' | 'ds5' | 'xbox'
  mapping  = {funcao do PS3: botao fisico}
  labels   = {funcao: texto da funcao} (ex. 'Pular')
  on_click = callback(botao_fisico) ao clicar num botao ou no rotulo dele
  waiting  = botao fisico destacado (esperando o botao novo)
"""
import controls

LINE, DIM, GOLD, BLUE, TXT, MUTE = "#cfe0ff", "#5e7bb0", "#f6b21b", "#36a3ff", "#ffffff", "#9db3d6"

# corpo: contorno suave (pontos do lado esquerdo; o direito e espelhado em x = 360)
_BODY = {
    "ds4": [(250, 70), (200, 72), (160, 82), (132, 104), (112, 150), (96, 210), (84, 270), (90, 312), (118, 330),
            (150, 322), (184, 290), (214, 262), (252, 252), (300, 250), (360, 250)],
    "ds5": [(250, 66), (196, 70), (152, 84), (122, 112), (102, 160), (86, 222), (78, 282), (88, 320), (122, 336),
            (156, 322), (186, 288), (220, 258), (262, 248), (310, 246), (360, 246)],
    "xbox": [(250, 74), (196, 76), (150, 88), (120, 114), (100, 160), (84, 222), (80, 280), (96, 318), (130, 330),
             (166, 312), (200, 278), (236, 256), (282, 248), (320, 246), (360, 246)],
}

# botoes: fisico -> (x, y, forma, tamanho); forma: 'c' circulo, 'r' retangulo (l/r), 'p' pilula, 'd' seta do d-pad
_BTN = {
    "ds4": {"l2": (190, 30, "r", (70, 16)), "l1": (190, 56, "r", (70, 10)), "r2": (530, 30, "r", (70, 16)),
            "r1": (530, 56, "r", (70, 10)), "up": (190, 128, "d", 0), "down": (190, 176, "d", 2),
            "left": (166, 152, "d", 3), "right": (214, 152, "d", 1), "norte": (530, 124, "c", 13),
            "sul": (530, 180, "c", 13), "oeste": (502, 152, "c", 13), "leste": (558, 152, "c", 13),
            "l3": (262, 214, "c", 26), "r3": (458, 214, "c", 26), "select": (250, 104, "p", (14, 7)),
            "start": (470, 104, "p", (14, 7))},
    "ds5": {"l2": (186, 26, "r", (74, 18)), "l1": (186, 54, "r", (74, 10)), "r2": (534, 26, "r", (74, 18)),
            "r1": (534, 54, "r", (74, 10)), "up": (186, 132, "d", 0), "down": (186, 180, "d", 2),
            "left": (162, 156, "d", 3), "right": (210, 156, "d", 1), "norte": (534, 128, "c", 13),
            "sul": (534, 184, "c", 13), "oeste": (506, 156, "c", 13), "leste": (562, 156, "c", 13),
            "l3": (266, 214, "c", 26), "r3": (454, 214, "c", 26), "select": (248, 96, "p", (8, 10)),
            "start": (472, 96, "p", (8, 10))},
    "xbox": {"l2": (188, 30, "r", (70, 16)), "l1": (188, 58, "r", (70, 10)), "r2": (532, 30, "r", (70, 16)),
             "r1": (532, 58, "r", (70, 10)), "l3": (196, 140, "c", 26), "r3": (428, 210, "c", 26),
             "up": (292, 186, "d", 0), "down": (292, 234, "d", 2), "left": (268, 210, "d", 3),
             "right": (316, 210, "d", 1), "norte": (526, 112, "c", 13), "sul": (526, 168, "c", 13),
             "oeste": (498, 140, "c", 13), "leste": (554, 140, "c", 13), "select": (318, 140, "c", 8),
             "start": (402, 140, "c", 8)},
}
# rotulos: coluna da esquerda / direita (ordem de cima para baixo)
_LEFT = ["l2", "l1", "up", "left", "down", "right", "select", "l3"]
_RIGHT = ["r2", "r1", "norte", "leste", "oeste", "sul", "start", "r3"]
_LX, _RX = 8, 712


def _mirror(pts):
    return pts + [(720 - x, y) for x, y in reversed(pts)]


def _arrow(c, x, y, d, tag, color, w):
    pts = {0: [(x - 9, y + 10), (x - 9, y - 4), (x, y - 12), (x + 9, y - 4), (x + 9, y + 10)],
           1: [(x - 10, y - 9), (x + 4, y - 9), (x + 12, y), (x + 4, y + 9), (x - 10, y + 9)],
           2: [(x - 9, y - 10), (x - 9, y + 4), (x, y + 12), (x + 9, y + 4), (x + 9, y - 10)],
           3: [(x + 10, y - 9), (x - 4, y - 9), (x - 12, y), (x - 4, y + 9), (x + 10, y + 9)]}[d]
    return c.create_polygon(*[v for p in pts for v in p], outline=color, fill="", width=w, tags=tag)


def draw(c, kind, mapping, labels, on_click, waiting=None, ox=0, oy=0):
    c.delete("pad")
    sh = lambda pts: [v for x, y in pts for v in (x + ox, y + oy)]
    body = _mirror(_BODY[kind])
    c.create_polygon(*sh(body), outline=LINE, fill="", width=2, smooth=True, tags="pad")
    if kind in ("ds4", "ds5"):                               # touchpad e botao PS
        tw = 64 if kind == "ds4" else 74
        c.create_rectangle(ox + 360 - tw, oy + 82, ox + 360 + tw, oy + 160, outline=DIM, width=1.5, tags="pad")
        c.create_oval(ox + 350, oy + 196, ox + 370, oy + 216, outline=DIM, width=1.5, tags="pad")
    else:                                                    # botao Xbox
        c.create_oval(ox + 346, oy + 92, ox + 374, oy + 120, outline=DIM, width=1.5, tags="pad")
    phys_to_func = {p: f for f, p in mapping.items()}
    for phys, (x, y, shape, size) in _BTN[kind].items():
        tag = ("pad", f"btn_{phys}")
        color = GOLD if phys == waiting else LINE
        w = 2.5 if phys == waiting else 1.5
        X, Y = x + ox, y + oy
        if shape == "c":
            c.create_oval(X - size, Y - size, X + size, Y + size, outline=color, width=w, fill="#071a3d", tags=tag)
            if size < 20:
                c.create_text(X, Y, text=controls.phys_label(kind, phys), fill=color,
                              font=("Segoe UI Semibold", 9 if len(controls.phys_label(kind, phys)) < 3 else 6), tags=tag)
            else:
                c.create_oval(X - size + 9, Y - size + 9, X + size - 9, Y + size - 9, outline=DIM, width=1, tags=tag)
        elif shape == "r":
            bw, bh = size
            c.create_rectangle(X - bw / 2, Y - bh / 2, X + bw / 2, Y + bh / 2, outline=color, width=w, fill="#071a3d",
                               tags=tag)
            c.create_text(X, Y, text=controls.phys_label(kind, phys), fill=color, font=("Segoe UI Semibold", 8), tags=tag)
        elif shape == "p":
            bw, bh = size
            c.create_rectangle(X - bw, Y - bh, X + bw, Y + bh, outline=color, width=w, fill="#071a3d", tags=tag)
        else:
            _arrow(c, X, Y, size, tag, color, w)
        c.tag_bind(f"btn_{phys}", "<Button-1>", lambda _e, p=phys: on_click(p))
    _labels(c, kind, {p: (b[0] + ox, b[1] + oy) for p, b in _BTN[kind].items()}, phys_to_func, labels, on_click,
            waiting, ox, oy)


def _labels(c, kind, pos, phys_to_func, labels, on_click, waiting, ox, oy):
    """Rotulos com linha-guia (a funcao que esta em cada botao fisico); pos = {fisico: (x, y)} ja no canvas."""
    for names, x_text, anchor in ((_LEFT, _LX, "w"), (_RIGHT, _RX, "e")):
        # rotulos na ordem da altura dos botoes: as linhas-guia nao se cruzam
        names = sorted((n for n in names if n in pos), key=lambda n: (pos[n][1], pos[n][0]))
        for i, phys in enumerate(names):
            bx, by = pos[phys]
            ty = oy + 24 + i * 41
            func = phys_to_func.get(phys)
            name = labels.get(func) or controls.PS3_NAMES.get(func, "—")
            sym = controls.PS3_NAMES.get(func, "")
            on = phys == waiting
            tag = ("pad", f"lbl_{phys}")
            ex = ox + x_text + (96 if anchor == "w" else -96)
            c.create_line(ex, ty, bx, by, fill=GOLD if on else DIM, width=1, tags=("pad", "guide"))
            c.create_text(ox + x_text, ty - 7, text=name, anchor=anchor, fill=GOLD if on else TXT,
                          font=("Segoe UI Semibold", 10), tags=tag)
            pl = controls.phys_label(kind, phys)
            c.create_text(ox + x_text, ty + 8, text=pl if sym in ("", pl) else f"{sym}  ·  {pl}", anchor=anchor,
                          fill=GOLD if on else MUTE, font=("Segoe UI", 8), tags=tag)
            c.tag_bind(f"lbl_{phys}", "<Button-1>", lambda _e, p=phys: on_click(p))
    c.tag_raise("pad")
    c.tag_lower("guide")                     # linhas-guia por baixo de tudo (o corpo e os botoes ficam por cima)


# area da imagem no quadro de 720x360: entre as colunas de rotulos
PHOTO_BOX = (118, 6, 602, 354)


def photo_scale(img_w, img_h, kf=1.0):
    """(zoom, reducao) inteiros para a foto caber na area entre as colunas o MAIOR possivel (PhotoImage so escala por
    inteiros: zoom(z).subsample(s) = z/s)."""
    bw, bh = (PHOTO_BOX[2] - PHOTO_BOX[0]) * kf, (PHOTO_BOX[3] - PHOTO_BOX[1]) * kf   # kf = ajuste a largura do canvas
    best = (1, max(1, -(-img_w // int(bw)), -(-img_h // int(bh))))
    for z in range(1, 5):
        for sub in range(1, 17):
            f = z / sub
            if img_w * f <= bw and img_h * f <= bh and f > best[0] / best[1]:
                best = (z, sub)
    return best


def draw_photo(c, kind, photo, points, k, mapping, labels, on_click, waiting=None, ox=0, oy=0, kf=1.0):
    """Foto REAL do controle (launcher/assets/controles/<tipo>.png, a mesma do F3) com os rotulos por cima.
    points = {fisico: [x, y]} em pixels da imagem ORIGINAL (<tipo>.json); k = fator de escala ja aplicado (orig / tela)."""
    c.delete("pad")
    # kf: o quadro de 720 sera reduzido por c.scale(kf) depois; a imagem NAO muda de tamanho com o scale, entao ela ja
    # vem no tamanho final e aqui ocupa photo/kf no quadro (ao reduzir, posicao e pontos caem certos sobre ela)
    bw, bh = photo.width() / kf, photo.height() / kf
    x0 = ox + (PHOTO_BOX[0] + PHOTO_BOX[2]) / 2 - bw / 2
    y0 = oy + (PHOTO_BOX[1] + PHOTO_BOX[3]) / 2 - bh / 2
    c.create_image(x0, y0, image=photo, anchor="nw", tags=("pad", "photo"))
    pos = {p: (x0 + xy[0] / k / kf, y0 + xy[1] / k / kf) for p, xy in points.items() if p in controls.PHYS}
    for phys, (X, Y) in pos.items():                  # area de clique em cada botao (contorno so no que espera)
        r = 13
        on = phys == waiting
        c.create_oval(X - r, Y - r, X + r, Y + r, outline=GOLD if on else "", width=2.5, fill="",
                      tags=("pad", f"btn_{phys}"))
        c.tag_bind(f"btn_{phys}", "<Button-1>", lambda _e, p=phys: on_click(p))
    _labels(c, kind, pos, {p: f for f, p in mapping.items()}, labels, on_click, waiting, ox, oy)
    c.tag_raise("guide", "photo")            # com foto, as linhas-guia vao por cima da imagem, ate um ponto no botao
    for phys, (X, Y) in pos.items():
        c.create_oval(X - 2.5, Y - 2.5, X + 2.5, Y + 2.5, fill=GOLD if phys == waiting else LINE, outline="",
                      tags=("pad", f"btn_{phys}"))
        c.tag_raise(f"btn_{phys}")


def layout():
    """O mesmo desenho em dados, para o menu F3 (claude-gpu, em C/GDI): launcher/pad_layout.json. Quadro 720x360;
    corpo = pontos do lado esquerdo (espelhar em x = 360); botoes: [x, y, forma, tamanho] com forma c|r|p|d
    (d-pad: tamanho = direcao 0 cima, 1 direita, 2 baixo, 3 esquerda)."""
    return {"frame": [720, 360], "body": {k: [list(p) for p in v] for k, v in _BODY.items()},
            "buttons": {k: {p: [b[0], b[1], b[2], list(b[3]) if isinstance(b[3], tuple) else b[3]] for p, b in v.items()}
                        for k, v in _BTN.items()},
            "label_columns": {"left": _LEFT, "right": _RIGHT},
            "phys_names": controls.PHYS_NAMES, "arrows": controls.ARROWS, "ps3_names": controls.PS3_NAMES,
            "funcs": [[f, lbl] for f, lbl in controls.FUNCS], "default_map": controls.DEFAULT_MAP,
            "types": controls.TYPES}


if __name__ == "__main__":
    import json
    from pathlib import Path
    out = Path(__file__).with_name("pad_layout.json")
    out.write_text(json.dumps(layout(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("escrito", out)
