"""T-932: os icones de botao da previa da pagina Controles (ao lado de 'Icones de botao no jogo').

Os mesmos desenhos que o jogo poe no lugar dos icones do PS3 (ps3recomp libs/video/rsx_btn_xbox.h, T-926, e a tecla de
rsx_btn_icons.h, T-916): a gema do Xbox 360 (aro escuro, a cor clara em cima e escura embaixo, brilho na metade de
cima), a tecla (aro cinza, face quase preta) e, para o PS3, o botao escuro com o simbolo colorido. Tudo desenhado aqui
(distancia ate a forma, com borda suave), nada do jogo nem de fabricante. A letra/tecla vai por cima como texto do Tk
(quem chama), igual a fonte Segoe UI do jogo.

Sem Tk aqui: cada funcao devolve um PNG (bytes) para tk.PhotoImage(data=...).
"""
import math
import struct
import zlib

# as mesmas cores do jogo (rsx_btn_xbox.h)
XBOX_COLORS = {"A": (70, 170, 40), "B": (210, 40, 35), "X": (30, 100, 220), "Y": (235, 175, 20)}
SILVER = (175, 178, 186)
# o simbolo de cada botao do PS3 (funcao -> cor)
PS_COLORS = {"triangle": (64, 196, 150), "circle": (238, 72, 72), "cross": (110, 160, 255), "square": (225, 120, 200)}
# Xbox: nome do botao fisico (controls.PHYS) -> glifo do 360 (o mesmo bx_glyph_of_phys do jogo)
XBOX_OF_PHYS = {"sul": "A", "leste": "B", "oeste": "X", "norte": "Y", "l1": "LB", "r1": "RB", "l2": "LT", "r2": "RT",
                "l3": "LS", "r3": "RS", "start": "Start", "select": "Back", "up": "↑", "down": "↓", "left": "←", "right": "→"}
# nome da tecla no keymap.ini -> o que vai na tecla (o bi_vk_label do jogo)
_KEY_TEXT = {"space": "␣", "enter": "↵", "backspace": "⌫", "up": "↑", "down": "↓", "left": "←", "right": "→",
             "tab": "Tab", "esc": "Esc", "lshift": "⇧", "rshift": "⇧", "shift": "⇧", "lctrl": "Ctrl", "rctrl": "Ctrl",
             "lalt": "Alt", "ralt": "Alt", "insert": "Ins", "delete": "Del", "home": "Home", "end": "End",
             "pageup": "PgUp", "pagedown": "PgDn", "capslock": "Caps"}


def key_text(name):
    """O texto da tecla como o jogo escreve: letra/numero em maiuscula, setas e espaco/enter como simbolo."""
    n = (name or "").strip().lower()
    if not n:
        return "—"
    if n in _KEY_TEXT:
        return _KEY_TEXT[n]
    if n.startswith("num") and n[3:].isdigit():
        return "N" + n[3:]
    return n.upper() if len(n) <= 3 else n[:4].capitalize()


# ----------------------------------------------------------------- formas por distancia (px; < 0 = dentro)
def _circle(cx, cy, r):
    return lambda x, y: math.hypot(x - cx, y - cy) - r


def _rrect(x0, y0, x1, y1, rad):
    cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    rad = min(rad, hw, hh)

    def d(x, y):
        qx, qy = abs(x - cx) - hw + rad, abs(y - cy) - hh + rad
        return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - rad
    return d


def _segment(ax, ay, bx, by, half):
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy or 1e-9

    def d(x, y):
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ll))
        return math.hypot(x - ax - t * dx, y - ay - t * dy) - half
    return d


def _union(*fs):
    return lambda x, y: min(f(x, y) for f in fs)


def _ring(f, half):
    return lambda x, y: abs(f(x, y)) - half


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


class _Img:
    """RGBA em float, composicao 'por cima' com borda suave de 1 px."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[0.0, 0.0, 0.0, 0.0] for _ in range(w * h)]

    def fill(self, dist, color, alpha=1.0):
        """color = (r,g,b) ou funcao (x, y) -> (r,g,b)."""
        for y in range(self.h):
            for x in range(self.w):
                d = dist(x + 0.5, y + 0.5)
                cov = 0.5 - d
                if cov <= 0:
                    continue
                a = min(1.0, cov) * alpha
                c = color(x + 0.5, y + 0.5) if callable(color) else color
                p = self.px[y * self.w + x]
                oa = p[3] * (1 - a)
                na = a + oa
                for i in range(3):
                    p[i] = (c[i] * a + p[i] * oa) / na if na else 0.0
                p[3] = na

    def png(self):
        raw = bytearray()
        for y in range(self.h):
            raw.append(0)
            for x in range(self.w):
                r, g, b, a = self.px[y * self.w + x]
                raw += bytes((int(r + 0.5), int(g + 0.5), int(b + 0.5), int(a * 255 + 0.5)))

        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def _gem(img, cx, cy, r, base, outline=(16, 16, 18)):
    """A gema do 360 (bx_gem): aro escuro, a cor clara em cima e escura embaixo, brilho na metade de cima."""
    ol = max(1.0, r * 0.12)
    img.fill(_circle(cx, cy, r), outline)
    deep, light = _mix(base, (0, 0, 0), 110 / 256), _mix(base, (255, 255, 255), 70 / 256)
    r0 = r - ol
    hx, hy = cx, cy - r0 * 0.35                       # a luz vem de cima

    def shade(x, y):
        return _mix(deep, light, 1.0 - math.hypot(x - hx, y - hy) / (r0 * 1.45))
    img.fill(_circle(cx, cy, r0), shade)
    gw, gh = r0 * 0.72, r0 * 0.42                     # o brilho
    gcy = cy - r0 + r0 * 0.12 + gh
    img.fill(lambda x, y: (math.hypot((x - cx) / gw, (y - gcy) / gh) - 1.0) * min(gw, gh),
             _mix(light, (255, 255, 255), 120 / 256), 0.55)


def xbox_button(size, glyph):
    """Gema do 360 (A/B/X/Y coloridos; Start/Back e o resto prateados). O texto vai por cima (quem chama)."""
    img = _Img(size, size)
    r = size / 2 - 0.5
    _gem(img, size / 2, size / 2, r, XBOX_COLORS.get(glyph, SILVER))
    return img.png()


def ps_button(size, func):
    """Botao escuro do PS3 com o simbolo colorido (cross/circle/square/triangle)."""
    img = _Img(size, size)
    c = size / 2
    r = c - 0.5
    _gem(img, c, c, r, (46, 46, 52), outline=(120, 120, 128))
    col = PS_COLORS.get(func, (230, 230, 230))
    s = r * 0.48                                      # meio lado do simbolo
    th = max(0.8, size * 0.048)                       # meia espessura do traco (fino, como no controle)
    if func == "cross":
        f = _union(_segment(c - s, c - s, c + s, c + s, th), _segment(c - s, c + s, c + s, c - s, th))
    elif func == "circle":
        f = _ring(_circle(c, c, s * 0.95), th)
    elif func == "square":
        f = _ring(_rrect(c - s * 0.82, c - s * 0.82, c + s * 0.82, c + s * 0.82, th), th)
    else:                                             # triangle
        top, bl, br = (c, c - s * 1.0), (c - s * 1.08, c + s * 0.72), (c + s * 1.08, c + s * 0.72)
        f = _union(_segment(*top, *bl, th), _segment(*bl, *br, th), _segment(*br, *top, th))
    img.fill(f, col)
    return img.png()


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(c, str) else c


def help_badge(size, fill, edge):
    """O circulo do '?' das dicas (o texto vai por cima)."""
    img = _Img(size, size)
    r = size / 2 - 0.5
    img.fill(_circle(size / 2, size / 2, r), _hex(edge))
    img.fill(_circle(size / 2, size / 2, r - max(1.0, size / 14)), _hex(fill))
    return img.png()


def key_cap(w, h):
    """A tecla do jogo (bi_draw_cap): aro cinza e face quase preta, cantos redondos. O texto vai por cima."""
    img = _Img(w, h)
    m, rad = 0.5, min(w, h) / 3
    img.fill(_rrect(m, m, w - m, h - m, rad), (150, 150, 150))
    b = max(1.2, h * 0.09)
    img.fill(_rrect(m + b, m + b, w - m - b, h - m - b - b / 3, rad - b), (18, 18, 22))
    return img.png()
