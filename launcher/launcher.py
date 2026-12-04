"""Launcher do port de PlayStation All-Stars Battle Royale (T-257). Abra pelo 'Abrir Launcher.exe'.

Paginas (inspiradas no launcher do port de PC do God of War III, docs/LAUNCHER_REFERENCIA_GOW3.md):
Inicio | Preparar (1a vez) | Graficos | Controles | Idioma | Online | Avancado. A sala do online e criada DENTRO do jogo
(tecla F3, T-268; decisao de 20/10); a pagina Online guarda apelido e IPs e tem o botao 'Jogar online' (T-411). A logica fica em core.py (testada sem jogo).
Nao baixa nem instala nada; nada do jogo vem neste pacote.
"""
import ctypes
import ctypes.wintypes
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zlib
import tkinter as tk
import http.client
import urllib.error
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls  # noqa: E402
import core  # noqa: E402
import pad_devices  # noqa: E402  (T-913: controles ligados pelo nome)
import key_preview  # noqa: E402  (T-932: previa dos icones de botao do jogo)
import i18n  # noqa: E402
import identidade  # noqa: E402  (T-182: nome, paleta, fontes, verbos e recursos do LBP)
import tema_lbp  # noqa: E402  (T-182: desenho artesanal em Canvas)
from identidade import K  # noqa: E402
import cleanup  # noqa: E402  (T-411: tira os .bat velhos da copia portatil)
import online  # noqa: E402  (T-411: botao Jogar online, sem .bat)
import servidor_host  # noqa: E402  (T-246: Abrir/Fechar servidor do anfitriao)
SRV_QUEM = "No jogo agora, como o servidor vê (o amigo digita o seu apelido exatamente assim): {nomes}"
SRV_QUEM_NINGUEM = "No jogo agora: ninguém ainda. Abra o jogo e chegue ao Pod; o seu apelido aparece aqui."
HOST_FALHOU = "Não consegui abrir o servidor do anfitrião: {motivo}"
SRV_RELER_MS = 2000      # o dialogo Jogar online rele o estado do servidor (o online_host.ps1 sobe as portas aos poucos)
import updater  # noqa: E402  (T-411: Avancado -> Procurar atualizacoes)
import prep  # noqa: E402  (T-401: o que falta no PREPARAR O JOGO)
import shader_tool  # noqa: E402  (T-570: shaders pela ferramenta do kit enquanto os programas baixam)
import ffmpeg_dlls  # noqa: E402  (T-903: DLLs do FFmpeg LGPL do filme de abertura, anexo da release)
import sony_update  # noqa: E402  (T-502: baixar a atualizacao 1.12 do servidor oficial da Sony)
import dlc_install  # noqa: E402  (T-513: Adicionar DLC .pkg/.edat/.rap sem o RPCS3)
import prep_tempos  # noqa: E402  (T-575: tempo de cada parte do Preparar em user\logs\preparo_tempos.txt)
import diag  # noqa: E402  (T-668: Relatar problema + log inteiro do PREPARAR)
import trophies  # noqa: E402  (T-731: lista de trofeus do TROPHY.TRP do jogo do usuario)
import lift_estavel  # noqa: E402  (T-735: pula lift igual e mantem a data do codigo gerado igual)
import mods_manager  # noqa: E402  (T-848: instalar e organizar mods locais)
import mods_dialog  # noqa: E402
import wizard  # noqa: E402  (assistente da 1a vez, T-365)
try:
    import game_font  # noqa: E402  (fonte do jogo do usuario; T-267)
except ImportError:
    game_font = None
if identidade.TEMA_ATIVO:        # T-182 (30/11): nada do jogo na tela (nem a fonte dele): tema proprio, so Canvas
    game_font = None
i18n.EN.update(identidade.EN)
from i18n import t  # noqa: E402

def _dpi_aware():
    """Pixels FISICOS (20/10: menu borrado). Sem isto, com escala de 125-150% o Windows estica a janela inteira
    como bitmap. Devolve o fator da tela (1.0 = 96 DPI)."""
    try:
        u = ctypes.windll.user32
        if not u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):      # per-monitor v2
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except OSError:
                u.SetProcessDPIAware()
        return max(1.0, u.GetDpiForSystem() / 96.0)
    except (AttributeError, OSError):
        return 1.0


UI = _dpi_aware()           # antes de qualquer tk.Tk()


def _app_id():
    """A barra de tarefas agrupa pelo AppUserModelID: sem ele o launcher entra no grupo do pythonw e mostra o simbolo do
    Python (20/10). O mesmo ID vai no atalho 'LBP Launcher'."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass


APP_ID = "LBPPort.Launcher"
_app_id()                   # antes de qualquer tk.Tk() tambem


def S(v):
    """Tamanho logico (layout pensado a 96 DPI) -> pixels fisicos."""
    return int(round(v * UI))


def work_area(root):
    """(x, y, largura, altura) da area util da tela, sem a barra de tarefas (SPI_GETWORKAREA); fora do Windows, a tela."""
    try:
        r = ctypes.wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except (AttributeError, OSError):
        pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def fit_geometry(w, h, area, title_h=None):
    """T-434: a janela cabe na area util (1280x720 com barra de tarefas = 680 px) e abre centrada nela.
    Em 720p o Windows abria a janela em y=31 e os botoes de baixo ficavam sob a barra de tarefas."""
    ax, ay, aw, ah = area
    title_h = S(32) if title_h is None else title_h               # barra de titulo + borda
    w = max(S(640), min(w, aw - S(8)))
    h = max(S(420), min(h, ah - title_h - S(4)))
    x = ax + max(0, (aw - w) // 2)
    y = ay + max(0, (ah - h - title_h) // 2)
    return f"{w}x{h}+{x}+{y}"


def windows_animations_enabled():
    """Segue a preferência de animação do Windows."""
    enabled = ctypes.wintypes.BOOL()
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        return not ok or bool(enabled.value)
    except (AttributeError, OSError):
        return True


def dark_titlebar(win):
    """T-703: barra de titulo escura (Windows 10 2004+/11) e, no Windows 11, na cor do launcher. A barra branca do
    Windows em cima de uma janela azul-marinho era o que mais destoava. Sem suporte, fica como esta."""
    try:
        hwnd = int(win.wm_frame(), 16)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dwm.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.DWORD, ctypes.c_void_p, ctypes.wintypes.DWORD]
        on = ctypes.c_int(1)
        if dwm(hwnd, 20, ctypes.byref(on), 4) != 0:              # DWMWA_USE_IMMERSIVE_DARK_MODE
            dwm(hwnd, 19, ctypes.byref(on), 4)                   # o mesmo atributo antes do Windows 10 2004
        col = ctypes.c_int(0x003A1405)                           # COLORREF 0x00BBGGRR de #05143a
        dwm(hwnd, 35, ctypes.byref(col), 4)                      # DWMWA_CAPTION_COLOR (so no Windows 11)
        u = ctypes.windll.user32                                 # o Windows 10 so repinta a barra ao trocar o estado
        act = 1 if u.GetForegroundWindow() == hwnd else 0
        u.SendMessageW(ctypes.wintypes.HWND(hwnd), 0x0086, 1 - act, 0)      # WM_NCACTIVATE
        u.SendMessageW(ctypes.wintypes.HWND(hwnd), 0x0086, act, 0)
    except (AttributeError, OSError, ValueError, tk.TclError):
        pass


def _png_rgba(w, h, rgba):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _rgb(color):
    return tuple(int(color[k:k + 2], 16) for k in (1, 3, 5))


def _photo_rgba(image):
    """T-749: pixels de um PhotoImage como RGBA (bytes) numa chamada so: o Tk escreve o PNG (filtro 0, RGB ou RGBA) e
    aqui so se descomprime. Antes eram 2 chamadas ao Tk por pixel (get + transparency get: ~0,4 s na capa). None se o
    PNG nao vier no formato esperado."""
    try:
        data = image.tk.call(image.name, "data", "-format", "png")
        if isinstance(data, str):
            import base64
            data = base64.b64decode(data)
        w, h, depth, ctype, _c, _f, inter = struct.unpack(">IIBBBBB", data[16:29])
        if depth != 8 or ctype not in (2, 6) or inter:
            return None
        pos, idat = 8, []
        while pos < len(data):
            n = struct.unpack(">I", data[pos:pos + 4])[0]
            if data[pos + 4:pos + 8] == b"IDAT":
                idat.append(data[pos + 8:pos + 8 + n])
            pos += 12 + n
        raw = zlib.decompress(b"".join(idat))
        bpp = 4 if ctype == 6 else 3
        stride = w * bpp + 1
        if len(raw) < stride * h or any(raw[y * stride] for y in range(h)):      # so filtro 0 (o que o Tk escreve)
            return None
        rows = (raw[y * stride + 1:(y + 1) * stride] for y in range(h))
        if bpp == 4:
            return b"".join(rows)
        out = bytearray(w * h * 4)                                                # RGB -> RGBA opaco
        px = b"".join(rows)
        out[0::4], out[1::4], out[2::4], out[3::4] = px[0::3], px[1::3], px[2::3], b"\xff" * (w * h)
        return bytes(out)
    except (tk.TclError, struct.error, zlib.error, ValueError, TypeError):
        return None


def feathered_cover(image):
    """Suaviza o fundo da capa local do jogo até ele se fundir ao painel."""
    w, h = image.width(), image.height()
    rgba = bytearray(w * h * 4)
    src = _photo_rgba(image)
    if src is None or len(src) != w * h * 4:              # caminho antigo, pixel a pixel (mesmo resultado, mais lento)
        for y in range(h):
            for x in range(w):
                edge = min(1.0, min(x, w - 1 - x) / (w * 0.15), min(y, h - 1 - y) / (h * 0.25))
                if edge <= 0 or image.transparency_get(x, y):
                    continue
                alpha = round(255 * edge * edge * (3 - 2 * edge))
                index = (y * w + x) * 4
                rgba[index:index + 4] = bytes((*image.get(x, y), alpha))
        return _png_rgba(w, h, rgba)
    # T-749: a mesma conta, com a borda por coluna e por linha calculada uma vez e os pixels lidos de uma vez
    ex = [min(x, w - 1 - x) / (w * 0.15) for x in range(w)]
    ey = [min(y, h - 1 - y) / (h * 0.25) for y in range(h)]
    for y in range(h):
        base = y * w * 4
        for x in range(w):
            edge = min(1.0, ex[x], ey[y])
            i = base + 4 * x
            if edge <= 0 or src[i + 3] == 0:
                continue
            rgba[i:i + 3] = src[i:i + 3]
            rgba[i + 3] = round(255 * edge * edge * (3 - 2 * edge))
    return _png_rgba(w, h, rgba)


SKIN_MID = 64     # T-738: largura (e altura) do meio da pele dos botoes; ver rrect_png(mid=)


def rrect_png(size, r, fill, border=None, ss=4, mid=1):
    """T-703: quadrado size x size com cantos de raio r (PNG RGBA, anti-serrilhado), opcionalmente com borda de 1 px.
    E a 'pele' dos botoes: o ttk estica o meio e mantem os cantos (9-slice), em qualquer tamanho e escala.
    T-738: o ttk nao estica o meio, ele LADRILHA (um Tk_RedrawImage por pedaco). Com meio de 1 px, um botao de
    650x37 eram ~20 mil desenhos com alfa (~1 s cada botao): os 9 botoes-linha do Avancado travavam a janela ~11 s.
    mid > 1 repete a coluna e a linha do meio (size impar: a do centro) mid vezes; a imagem fica igual esticada."""
    fill, border = _rgb(fill), (_rgb(border) if border else None)
    out = bytearray(size * size * 4)

    def inside(x, y, inset):
        lo, hi, rr = inset, size - inset, max(0.0, r - inset)
        if not (lo <= x <= hi and lo <= y <= hi):
            return False
        cx, cy = min(max(x, lo + rr), hi - rr), min(max(y, lo + rr), hi - rr)
        return (x - cx) ** 2 + (y - cy) ** 2 <= rr * rr
    for py in range(size):
        for px in range(size):
            a = b = 0
            for sy in range(ss):
                for sx in range(ss):
                    x, y = px + (sx + 0.5) / ss, py + (sy + 0.5) / ss
                    if inside(x, y, 0):
                        a += 1
                        b += bool(border) and not inside(x, y, 1)
            if a:
                k = b / a
                col = tuple(int(fill[i] * (1 - k) + border[i] * k) for i in range(3)) if border else fill
                out[4 * (py * size + px):4 * (py * size + px) + 4] = bytes((*col, 255 * a // (ss * ss)))
    if mid > 1:
        c, row = size // 2, 4 * size
        rows = [bytes(out[y * row:(y + 1) * row]) for y in range(size)]
        rows = [rw[:4 * c] + rw[4 * c:4 * c + 4] * mid + rw[4 * c + 4:] for rw in rows]
        rows = rows[:c] + [rows[c]] * mid + rows[c + 1:]
        side = size - 1 + mid
        return _png_rgba(side, side, b"".join(rows))
    return _png_rgba(size, size, out)


_UI_PNG = {}                # T-749: (funcao, argumentos) -> PNG; em memoria e em user/cache/ui_png
UI_PNG_SUB = ("cache", "ui_png")     # dentro de core.USER_DIR (lido na hora: os testes trocam a pasta)
UI_PNG_MAX_AGE = 14 * 86400  # s: chave de codigo antigo (depois de atualizar) some do disco sozinha
_UI_PNG_CLEAN = []


def ui_png(fn, *args, **kw):
    """T-749: PNG sintetico do tema (pele dos botoes, paineis, barras) calculado em Python puro, guardado em memoria e em
    user/cache/ui_png. Na abertura eram ~0,6 s de contas por pixel refeitas toda vez. A chave leva a funcao, os
    argumentos e a data/tamanho do arquivo dela: codigo novo = chave nova. So imagens geradas aqui (nada do jogo)."""
    import hashlib
    try:
        src = Path(sys.modules[fn.__module__].__file__).stat()
        stamp = (src.st_mtime_ns, src.st_size)
    except (OSError, KeyError, AttributeError, TypeError):
        stamp = None
    key = hashlib.sha1(repr((fn.__module__, fn.__qualname__, args, sorted(kw.items()), stamp)).encode()).hexdigest()[:24]
    if key in _UI_PNG:
        return _UI_PNG[key]
    path = core.USER_DIR.joinpath(*UI_PNG_SUB, f"{key}.png")
    data = None
    if stamp is not None:
        try:
            data = path.read_bytes()
            if not data.startswith(b"\x89PNG\r\n\x1a\n") or not data.endswith(b"IEND\xaeB`\x82"):
                data = None                                     # arquivo cortado: refaz
        except OSError:
            data = None
    if data is None:
        data = fn(*args, **kw)
        if stamp is not None:
            _ui_png_save(path, data)
    _UI_PNG[key] = data
    return data


def _ui_png_save(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not _UI_PNG_CLEAN:                                   # 1x por processo: tira as chaves velhas
            _UI_PNG_CLEAN.append(True)
            old = time.time() - UI_PNG_MAX_AGE
            for p in path.parent.glob("*.png"):
                try:
                    if re.fullmatch(r"[0-9a-f]{24}\.png", p.name) and p.stat().st_mtime < old:
                        p.unlink()
                except OSError:
                    pass
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError:
        pass                                                    # pasta protegida: so fica em memoria


# LBP1 (T-161): sem as abas Carregamento e Troféus do All-Stars (as opções delas não valem no LBP)
GROUPS = {"Gráficos": ("video",), "Áudio": ("audio",), "Idioma": ("idioma",)}
PAGES = ("Preparar", "Gráficos", "Controles", "Áudio", "Idioma", "Avançado")   # a Inicio e a tela do jogo, fora das abas
# T-846 (Jogador1): grupo "Abertura e carregamento" (pagina Carregamento na barra, o nome inteiro nao cabe nela).
# Uma linha simples embaixo de cada opcao, na ordem do core.SETTINGS.
LOAD_HELP = {
    ("carga", "pular_abertura"): "Ligado: abre direto na tela PRESS START, sem aviso de saúde, logos nem filme (a tela fica preta uns 12 segundos enquanto o jogo carrega). Desligado: abertura como no PS3, com avisos, logos e o filme. Com o título parado, o filme ainda passa.",
    ("carga", "carga_rapida"): "Encurta as telas de carregamento antes da fase e nos menus. Dentro da fase nada muda, nem no online.",
    ("carga", "guardar_cache"): "O jogo monta um cache no disco a cada vez que você joga. Ligado, ele fica guardado para a próxima vez se o jogo for fechado normalmente; se o jogo travar ou for fechado à força, o cache é apagado e refeito como antes.",
}
# T-936 (revisao T-933 L6/L7/L13/L30): a ajuda de cada opcao vai num '?' ao lado do nome (o mesmo padrao de Controles)
OPT_HELP = {
    ("video", "resolucao_interna"): "Mais alto = mais nítido, exige uma placa de vídeo mais forte.",
    ("video", "anisotropia"): "Mais alto = mais nítido, exige uma placa de vídeo mais forte.",
    ("video", "limite_fps"): "60 é o normal. O jogo roda a lógica pelo quadro, então 30 deixa a luta em câmera lenta (no online, a dos dois). Para passar de 60, use a Taxa de atualização; com a Taxa em 120, o limite fica desligado e vale a Taxa.",
    ("video", "taxa"): "O jogo passa a calcular e desenhar 120 vezes por segundo em vez de 60. Não é geração de quadro: cada quadro é real e o controle responde mais rápido. Se o seu PC não sustentar 120 quadros por segundo, o jogo inteiro roda em câmera lenta (não é defeito); nesse caso volte para 60. No online, os dois jogadores devem usar a mesma Taxa: misturado funciona, mas câmera, poses e o chefe do cenário podem diferir; e se um dos PCs não sustentar 120, a luta dos dois fica em câmera lenta. Com o IP do amigo preenchido (Avançado), este PC joga com a Taxa em 60.",
    **LOAD_HELP,
}
ON_SCREEN = {("video", "mostrar_fps"), ("video", "posicao_fps"), ("video", "mostrar_rede"), ("video", "posicao_rede"),
             ("video", "avisos_trofeu")}           # T-936 (L7): bloco 'Na tela' de Graficos
# T-936 (revisao T-933 L14/L15): so na tabela do launcher (o controls.FUNCS/PHYS_NAMES tambem vira o pad_layout.json
# do F3, que fica como esta): o L2 e a provocacao no PS3; PS3_PHYS = os nomes dos botoes do PS3 (o resto e o nome maiusculo)
FUNC_EXTRA = {}
PS3_PHYS = {"sul": "✕", "leste": "○", "oeste": "□", "norte": "△"}
ADV_KEYS = {("carga", "guardar_cache")}             # T-936 (L30): mora no bloco Cache do Avancado


def shc_eta_text(kind, sec):
    """T-567: texto da estimativa na janela de shaders (ShcEta.estimate)."""
    mins = max(1, int(-(-(sec or 0) // 60)))          # para cima: "~3 min", nunca "~0 min"
    if kind == "pronto":
        return t("Pronto.")
    if kind == "quase":
        return t("Quase pronto para jogar...")
    if kind == "calculando":
        return t("Calculando o tempo...")
    if kind == "tier1":
        return t("Pode jogar em menos de 1 min") if sec < 60 else f"{t('Pode jogar em cerca de')} {mins} min"
    if kind == "resto":
        return f"{t('O resto termina em cerca de')} {mins} min"
    return f"{t('Falta cerca de')} {mins} min"


class _ScrollPage(ttk.Frame):
    """T-709: pagina de opcoes com rolagem vertical (roda do mouse e barra, so quando o conteudo passa da janela). Os
    campos sao filhos desta moldura; pack/pack_forget/winfo_manager vao para o quadro de fora, entao o resto do launcher
    trata como uma pagina normal. Sem isso o fim das paginas Graficos e Avancado ficava cortado em janela pequena."""

    def __init__(self, master, bg):
        self.outer = ttk.Frame(master)
        self.canvas = tk.Canvas(self.outer, highlightthickness=0, bd=0, bg=bg)
        self.bar = ttk.Scrollbar(self.outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._sb)
        self.canvas.pack(side="left", fill="both", expand=True)
        super().__init__(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self, anchor="nw")
        self.bind("<Configure>", lambda _e: self._fit())
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(self._win, width=e.width), self._fit()))
        self.outer.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.outer.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _sb(self, lo, hi):
        self.bar.set(lo, hi)
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.bar.pack_forget()
        elif not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", before=self.canvas)

    def _content_h(self):
        """Altura do que rola: a moldura e, na aba Troféus (T-749), as linhas desenhadas no Canvas abaixo dela."""
        box = self.canvas.bbox("all")
        return max(self.winfo_reqheight(), box[3] if box else 0)

    def _fit(self):
        self._wrap_texts()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self._content_h() <= self.canvas.winfo_height():
            self.canvas.yview_moveto(0)

    def _wrap_texts(self):
        """T-932: na janela estreita os textos longos (wraplength fixo de ~650 px) passavam da aba e o fim sumia: eles
        quebram na largura que a aba tem (nunca mais largo que o original). Textos curtos e as dicas ficam como estao."""
        width = self.canvas.winfo_width()
        if width <= 1 or not self.winfo_ismapped():
            return
        orig = self.__dict__.setdefault("_wrap_orig", {})
        base, stack = self.winfo_rootx(), list(self.winfo_children())
        while stack:
            w = stack.pop()
            if isinstance(w, tk.Toplevel):
                continue
            stack.extend(w.winfo_children())
            try:
                cur = int(w.winfo_fpixels(w.cget("wraplength")))
            except (tk.TclError, ValueError):
                continue
            key = str(w)
            if key not in orig:
                if cur < S(400):
                    continue
                orig[key] = cur
            want = max(S(240), min(orig[key], width - (w.winfo_rootx() - base) - S(16)))
            if want != cur:
                w.configure(wraplength=want)

    def _wheel(self, e):
        if self._content_h() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def pack(self, **kw):
        self.outer.pack(**kw)

    def pack_forget(self):
        self.outer.pack_forget()

    def winfo_manager(self):
        return self.outer.winfo_manager()


class _HelpTip:
    """T-932 (26/11: a aba Controles tinha texto demais): um '?' redondo ao lado do nome da opcao; a explicacao
    aparece ao passar o mouse (ou ao clicar, e some ao clicar de novo ou sair)."""
    BG, FG, EDGE, TIP_BG = K("#1a4a8f"), K("#e8f0ff"), K("#9db3d6"), K("#0d2a5c")

    def __init__(self, parent, text, bg=K("#071a3d")):
        self.text, self.win = text, None
        size = S(18)
        try:
            self.img = tk.PhotoImage(master=parent, data=key_preview.help_badge(size, self.BG, self.EDGE))
        except tk.TclError:
            self.img = None
        self.btn = tk.Label(parent, text="?", image=self.img, compound="center", bg=bg, fg=self.FG, bd=0,
                            font=("Segoe UI Semibold", -max(9, size * 2 // 3)), cursor="question_arrow")
        self.btn.bind("<Enter>", lambda _e: self.show())
        self.btn.bind("<Leave>", lambda _e: self.hide())
        self.btn.bind("<Button-1>", lambda _e: self.hide() if self.win else self.show())

    def show(self):
        if self.win is not None or not self.text:
            return
        w = tk.Toplevel(self.btn)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        tk.Label(w, text=self.text, justify="left", wraplength=S(380), bg=self.TIP_BG, fg=self.FG,
                 font=("Segoe UI", 10), padx=S(10), pady=S(7), bd=1, relief="solid",
                 highlightthickness=0).pack()
        w.update_idletasks()
        x = self.btn.winfo_rootx() + self.btn.winfo_width() + S(6)
        y = self.btn.winfo_rooty() - S(4)
        sw = self.btn.winfo_screenwidth()
        if x + w.winfo_reqwidth() > sw:                # sem sair da tela: abre para a esquerda
            x = max(0, self.btn.winfo_rootx() - w.winfo_reqwidth() - S(6))
        w.geometry(f"+{x}+{y}")
        self.win = w

    def hide(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None


class _GameText:
    """Linha de texto da tela inicial na fonte do jogo (normalfont); sem ela, texto do sistema sobre uma faixa escura.
    Mesma interface de um Label (configure(text=, foreground=), cget('text')) para o resto do launcher."""

    MAX_LINES = 3

    def __init__(self, app, name, x, y, height, max_w=640):
        self.app, self.tag, self.x, self.y, self.height = app, f"gt_{name}", S(x), S(y), height
        self.max_w = S(max_w)           # T-703: o texto fica DENTRO do painel escuro (antes vazava por cima da arte)
        self.text, self.color = "", K("#ffffff")
        self.dy = 0                     # quanto o texto de cima empurrou este para baixo
        self.push = None                # o texto logo abaixo: desce quando este quebra em mais linhas

    def configure(self, text=None, foreground=None):
        if text is not None:
            self.text = text
        if foreground is not None:
            self.color = foreground
        self.draw()

    def cget(self, key):
        return self.text if key == "text" else self.color

    def _lines(self, gf):
        """Quebra por palavra na largura do painel, medindo na fonte do jogo (T-514: frase longa quebra em linhas)."""
        lines, cur = [], ""
        for word in self.text.split():
            new = f"{cur} {word}".strip()
            if cur and gf.width(new, self.height * UI) > self.max_w:
                lines.append(cur)
                cur = word
            else:
                cur = new
        return lines + [cur] if cur else lines

    def draw(self):
        c = self.app.canvas
        c.delete(self.tag)
        extra = 0
        if self.text:
            y = self.y + self.dy
            gf = self.app.fonts.get("normalfont")
            lines = self._lines(gf) if gf is not None else []
            if lines and len(lines) <= self.MAX_LINES:
                rgb = tuple(int(self.color[k:k + 2], 16) for k in (1, 3, 5))
                pitch = S(self.height * 1.1)
                for i, line in enumerate(lines):
                    img = self.app._text_img(line, self.height, (rgb, rgb), font="normalfont", outline=(5, 20, 52))
                    c.create_image(self.x, y + i * pitch, image=img, anchor="w", tags=("ui", self.tag))
                extra = (len(lines) - 1) * pitch
            else:                       # sem a fonte do jogo, ou frase longa demais: fonte do sistema, na mesma largura
                one = S(20)
                it = c.create_text(self.x, y - one // 2, text=self.text, anchor="nw", font=("Segoe UI Semibold", 10),
                                   fill=self.color, width=self.max_w, tags=("ui", self.tag))
                box = c.bbox(it)
                extra = max(0, box[3] - box[1] - one) if box else 0
        if self.push is not None and self.push.dy != extra:
            self.push.dy = extra
            self.push.draw()


GAME_DIR_WRONG = ("Esta pasta não é a do LittleBigPlanet digital (NPUA80472). Escolha a pasta NPUA80472 "
                  "(com PARAM.SFO e USRDIR\\EBOOT.BIN dentro).")


# T-280: a janela tem ciclos (widgets <-> master, callbacks) e as threads de trabalho a seguram; se o coletor de ciclos
# do Python roda numa dessas threads, ele apaga o interpretador Tcl fora da thread que o criou e o processo morre com
# "Tcl_AsyncDelete: async handler deleted by the wrong thread". Guardar toda janela aqui faz o Tcl so ser apagado na
# saida, na thread principal. No launcher de verdade ha uma janela so: nada muda; nos testes, cada Launcher() fica.
_JANELAS = []


class Launcher(tk.Tk):
    TICK_S = 2                   # T-236: o tempo decorrido anda mesmo sem linha nova da montagem

    def __init__(self):
        super().__init__()
        _JANELAS.append(self)                      # T-280
        self.title(t("LittleBigPlanet — port para PC"))
        self._icon_set = False
        self.set_window_icon()                        # T-182: user\lbp.ico ou, sem ele, o icone do exe (build\port_icon.ico)
        self.geometry(fit_geometry(S(990), S(650), work_area(self)))
        self.st = core.load_state()
        moved = core.fix_moved_paths(self.st)           # T-673: kit movido/renomeado: caminhos de dentro do kit seguem
        moved = core.mount_game_iso(self.st) or moved   # T-877: jogo em ISO: monta de novo (depois de reiniciar o PC)
        if core.portable_setup(self.st) or moved:      # T-411: copia portatil se configura sozinha (era o .bat)
            core.save_state(self.st)
        self.bats_moved = cleanup.clean()              # .bat velhos -> user\bat_antigos (o launcher e a porta unica)
        cleanup.migrate_exes_later()                   # T-632: exes antigos da raiz saem, atalhos antigos sao trocados
        self.vals = core.load_settings()
        self._loaded = dict(self.vals)      # o que estava no ini ao abrir (ver core.merge_settings)
        self.opt_vars = {}
        self.dirty = False
        self.restart = False
        self._animate_ui = windows_animations_enabled()
        self.protocol("WM_DELETE_WINDOW", self.on_close)  # T-671
        self.log_q = queue.Queue()
        self.apply_theme()
        # T-703: barra de titulo escura na janela e em toda caixa (Toplevel), assim que cada uma aparece
        for cls in ("Tk", "Toplevel"):
            self.bind_class(cls, "<Map>", self._dark_on_map, add="+")
        self.home = tk.Frame(self, bg=K("#06204a"))
        # Opcoes (T-267): barra lateral no tema do jogo + pagina a direita (titulo na fonte do jogo, filete dourado)
        self.opts = tk.Frame(self, bg=self.BG)
        self.side = tk.Canvas(self.opts, width=S(self.SIDE_W), highlightthickness=0, bg=K("#05143a"))
        self.side.pack(side="left", fill="y")
        self._side_motion = None
        self._side_pos = None
        self.side.bind("<Configure>", lambda e: self.side.coords("ver", S(30), e.height - S(22)))
        right = tk.Frame(self.opts, bg=self.BG)
        right.pack(side="left", fill="both", expand=True)
        # T-936 (revisao T-933 L11): maximizada, as opcoes ficavam no canto de cima e o Salvar a ~2000 px delas; a area
        # da pagina para em OPTS_MAX_W (a sobra fica vazia a direita, no fundo da janela)
        self._opts_right = right
        self.opts.bind("<Configure>", self._cap_opts_width, add="+")
        self.page_title = tk.Label(right, bg=self.BG, fg=self.GOLD, font=(identidade.F_TITULO, 20), anchor="w")
        self.page_title.pack(fill="x", padx=24, pady=(18, 6))
        tk.Frame(right, bg=self.LINE, height=1).pack(fill="x", padx=24)
        # T-434: a barra de baixo entra ANTES da pagina (side=bottom): numa tela baixa o pack corta a pagina, nao os botoes
        # T-703: alinhada ao titulo (24) e separada da pagina por um filete, para o texto nao parecer cortado por ela
        bottom = ttk.Frame(right); bottom.pack(side="bottom", fill="x", padx=24, pady=(10, 14))
        tk.Frame(right, bg=self.LINE, height=1).pack(side="bottom", fill="x", padx=24)
        self.page_area = tk.Frame(right, bg=self.BG)
        self.page_area.pack(fill="both", expand=True, padx=18, pady=(12, 6))
        self.pages, self.cur_page = {}, None
        # T-870 (issue #8): estado de cada opcao (a coluna 'depois de Montar de novo') e o link da montagem, por
        # (secao, chave). Preenchidos em build_settings_page e recalculados em refresh_opt_states.
        self.opt_state_labels, self.opt_links = {}, {}
        # T-932 (26/11: na janela padrao a tabela de Controles mostrava so 3 linhas de cada lado): todas as abas
        # de opcoes rolam (roda do mouse e barra, so quando passam da janela); VOLTAR/Salvar seguem fixos embaixo
        for name in PAGES:
            self.pages[name] = (_ScrollPage(self.page_area, self.BG) if name != "Preparar" else ttk.Frame(self.page_area))
        self.game_var = tk.StringVar(value=self.st.get("game_dir", ""))
        ttk.Button(bottom, text=t("‹ VOLTAR"), command=lambda: (self.save_all(), self.show_home())).pack(side="left")
        self.save_btn = ttk.Button(bottom, text=t("Salvar"), style="Gold.TButton", command=self.save_all)
        self.save_btn.pack(side="right")
        self.save_msg = ttk.Label(bottom, text="", style="Muted.TLabel")
        self.save_msg.pack(side="right", padx=8)
        self.build_online_vars()                            # T-709: apelido e IPs (Inicio e Avancado)
        self.build_home(); self.build_prep()
        self.build_settings_page("Gráficos")
        self.build_controls_page(); self.build_settings_page("Áudio"); self.build_settings_page("Idioma")
        self.build_adv()
        self.dirty = False
        self.save_msg.configure(text="")
        self._pump_id = self.after(150, self.pump)
        self.refresh_status()
        self.show_home()
        self.wiz = None
        self._auto_update_id = self.after(1200, self.auto_check_update)          # T-432: ve a versao nova sem travar a abertura
        self._tr_prewarm_id = self.after(2500, self._tr_prewarm)                 # T-749: troféus prontos antes do clique
        self._shortcut_id = self.after(6000, self.auto_shortcut_later)            # T-904: shaders terminaram com o launcher fechado
        if core.needs_setup(self.st):                      # 1a vez: T-878, o assistente de inicio de novo (pular = T-529, direto ao Preparar)
            self.start_wizard(first=True)
        elif self.st.get("abrir_em") in PAGES:             # o assistente mandou abrir uma pagina (ex. Preparar)
            self.show_opts(self.st.pop("abrir_em"))
            start = self.st.pop("preparar_ao_abrir", False)
            core.save_state(self.st)
            if start:                                      # T-878: 'Preparar jogo' + troca de idioma: ja comeca a preparar
                self.after(300, self.start_prepare_from_wizard)

    OPTS_MAX_W = 1000

    def _cap_opts_width(self, _e=None):
        extra = max(0, self.opts.winfo_width() - S(self.SIDE_W) - S(self.OPTS_MAX_W))
        if extra != self.__dict__.get("_opts_extra"):
            self._opts_extra = extra
            self._opts_right.pack_configure(padx=(0, extra))

    def first_run(self):
        """T-529: a 1a abertura e' a tela PREPARAR O JOGO. Idioma = o do Windows; o resto fica no padrao (Opcoes muda).
        A pasta do jogo e' procurada em segundo plano antes de perguntar qualquer coisa."""
        try:
            vals, st = core.first_run_setup(self.vals, self.st, i18n.lang())
            self.vals.update(vals)
            self.st.update(st)
            core.save_settings(self.vals)
            core.save_state(self.st)
            core.save_ui_language(i18n.lang())
        except OSError as e:                              # pasta protegida: segue (o Salvar avisa depois)
            self.log(f"{t('Não consegui salvar')}: {e}")
        self.show_opts("Preparar")
        if not self._game:
            self.bg(self._find_game_early)

    def _find_game_early(self):
        """T-529 (item 11): acha a pasta do jogo antes de perguntar (RPCS3 e pastas comuns, ~1-4 s)."""
        g = self._search_game()
        self.ui(self.prep_stage.configure, {"text": ""})
        if g and not self._game:
            self._set_game(str(g))
        self.ui(lambda: self.prep_show(self.prep_plan()) if not self._prep_busy else None)

    def _search_game(self):
        """T-666 (item 7): a busca diz onde procura e mostra 'Escolher pasta' ao lado do botao; a pasta escolhida
        vale na hora (a varredura num HD lento pode levar bem mais que os ~1-4 s). Devolve Path ou None."""
        self.ui(lambda: (self.prep_stage.configure(text=t("Procurando o seu jogo em Documentos, Downloads, Área de Trabalho e nos discos… Você também pode escolher.")),
                         self.prep_pick.pack(side="left", padx=(12, 0))))
        try:
            g = prep.find_game(self.rpcs3_dirs())
        except Exception:                                  # a busca e um favor: falhou, o PREPARAR pergunta
            g = None
        self.ui(self.prep_pick.pack_forget)
        return Path(self._game) if self._game else g      # escolheu durante a busca: vale o que a pessoa escolheu

    def _pick_during_search(self):
        d = filedialog.askdirectory(title=t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)"))
        if d:
            self._set_game(d)

    def _dark_on_map(self, e):
        w = e.widget
        if not getattr(w, "_dark_done", False):
            try:
                w._dark_done = True
            except AttributeError:                         # widget que o Tk devolve como texto: so nao guarda a marca
                pass
            dark_titlebar(w)

    # ------------------------------------------------------------ assistente (so 'Refazer configuracao inicial', T-365)
    def px(self, v):
        return S(v)

    def start_wizard(self, first=False):
        """Mostra o assistente no lugar das paginas; first=False e o 'Refazer configuracao inicial' de Avancado."""
        if self.wiz is not None:
            return
        self.home.pack_forget()
        self.opts.pack_forget()
        self.wiz = wizard.Wizard(self, first)
        self.wiz.pack(fill="both", expand=True)

    def wizard_closed(self, result):
        """result = None (pulou/cancelou) ou {vals, state, prepare}. Mudou o idioma: remonta a janela no idioma novo."""
        lang0 = self.wiz.lang0
        self.wiz.destroy()
        self.wiz = None
        if result and result["state"].get("idioma_launcher", "en") != lang0 and not self.heavy_busy():   # T-671
            if result["prepare"] or result.get("skipped"):
                self.st["abrir_em"] = "Preparar"
                if result["prepare"]:
                    self.st["preparar_ao_abrir"] = True
                core.save_state(self.st)
            self.restart = True
            self.destroy()
            return
        if result and result.get("skipped"):              # T-878: pulou na 1a vez = o caminho da T-529 (Preparar, busca do jogo)
            self.first_run()
            return
        self.refresh_status()
        if result and result["prepare"]:
            self.show_opts("Preparar")
            self.after(300, self.start_prepare_from_wizard)
        else:
            self.show_home()

    def start_prepare_from_wizard(self):
        """T-878 (24/11): 'Preparar jogo' fecha o assistente e o Preparar ja comeca, sem repetir o que o assistente
        perguntou (versao, pasta, idioma, preset: ja estao salvos). So aparece o que o assistente nao cobre: a confirmacao
        do que vai ser baixado/instalado (Sony, programas) e as perguntas de erro."""
        if self.wiz is not None or getattr(self, "_prep_busy", False) or self.heavy_busy():
            return
        self.prep_all()

    # ------------------------------------------------------------ comum
    def log(self, text):
        pl = self.__dict__.get("_plog")                 # T-668: durante o PREPARAR, tudo vai tambem para user\logs\preparar.log
        if pl is not None:
            pl.write(text)
        self.log_q.put(("log", text))

    def set_prog(self, n):
        self.log_q.put(("prog", n))

    LOG_MAX_LINES = 3000          # o log do Avancado guarda so o fim (a compilacao solta ~580 mil linhas: T-401)
    PUMP_MAX = 2000               # itens por volta: a janela nunca fica presa esvaziando a fila

    def pump(self):
        """Esvazia a fila em lotes: as linhas de log vao num insert so por volta e o resto da fila fica para a proxima
        (T-401: com uma linha por insert a montagem real deixou a janela congelada ~23 min)."""
        lines = []

        def flush():
            if lines:
                self.out.configure(state="normal")
                self.out.insert("end", "\n".join(lines) + "\n")
                del lines[:]
                extra = int(self.out.index("end-1c").split(".")[0]) - self.LOG_MAX_LINES
                if extra > 0:
                    self.out.delete("1.0", f"{extra + 1}.0")
                self.out.see("end")
                self.out.configure(state="disabled")
        for _ in range(self.PUMP_MAX):
            if self.log_q.empty():
                break
            kind, val = self.log_q.get()
            if kind == "log":
                lines.append(val)
                continue
            flush()                                        # a ordem log -> tela se mantem (o erro le o fim do log)
            if kind == "play":
                self.close_shc()
                self.play_msg.configure(text=val)
            elif kind == "shc":
                if not (getattr(self, "shc_control", None) or {}).get("action"):   # depois de 'jogar'/'cancelar' nao reabre
                    self.show_shc(*val)
            elif kind == "tier1":                          # T-556: o que o jogo usa esta pronto; o resto e opcional
                self.show_tier1()
            elif kind == "ui":                             # T-401: atualizacao de tela vinda de uma etapa em segundo plano
                try:
                    val()
                except Exception as e:                     # T-514: um erro aqui nao pode parar a fila da tela
                    lines.append(f"[erro na tela] {type(e).__name__}: {e}")
            elif kind == "prog":
                self.prog["value"] = max(self.prog["value"], val)
                self.refresh_status()
        flush()
        self._pump_id = self.after(50 if not self.log_q.empty() else 150, self.pump)

    def destroy(self):
        for job in (self._pump_id, self._auto_update_id, self._menu_motion, self._side_motion):
            if job is not None:
                self.after_cancel(job)
        if getattr(self, "_fit_job", None):
            self.after_cancel(self._fit_job)
            self._fit_job = None
        for name in ("_tr_prewarm_id", "_tr_job_id", "_tr_poll_id"):     # T-749: troféus em segundo plano
            if self.__dict__.get(name):
                self.after_cancel(self.__dict__[name])
                self.__dict__[name] = None
        if getattr(self, "_pad_id", None):
            self.after_cancel(self._pad_id)   # senao o pump agendado roda depois do destroy (troca de idioma)
        super().destroy()

    def show_shc(self, n, m):
        """Janela 'Compilando shaders... N/M' (T-266), como nos jogos atuais; fecha quando o jogo abre ou da erro."""
        import time
        if not getattr(self, "shc_win", None):
            self.shc_win = w = tk.Toplevel(self)
            core.apply_window_icon(w)
            w.title(t("Preparando os shaders"))
            w.resizable(False, False)
            w.transient(self)
            w.configure(bg=self.BG)                     # o tema escuro do launcher (o Toplevel nasce cinza)
            w.protocol("WM_DELETE_WINDOW", lambda: self.shc_action("cancel"))
            self.shc_lbl = ttk.Label(w, text="", font=("Segoe UI", 11))
            self.shc_lbl.pack(padx=S(24), pady=(S(18), S(8)))
            self.shc_bar = ttk.Progressbar(w, mode="determinate", length=S(420))
            self.shc_bar.pack(padx=S(24), pady=(0, S(6)))
            self.shc_eta = ttk.Label(w, text="", style="Muted.TLabel")
            self.shc_eta.pack(padx=S(24), pady=(0, S(8)))
            ttk.Label(w, text=t("Só na 1ª vez (ou depois de atualizar o port ou o driver). Assim a partida não trava "
                                "compilando.\nSe parar no meio, na próxima vez continua de onde parou."),
                      style="Muted.TLabel", justify="center").pack(padx=S(24), pady=(0, S(10)))
            # T-556: so aparece quando o exe diz '[shc] tier1 done' (show_tier1). Sem clique, nada muda: o preparo vai ate o fim.
            self.shc_ready = tk.Frame(w, bg=self.BG)
            ttk.Label(self.shc_ready, text=t("Os shaders necessários para jogar estão prontos. Você já pode jogar; "
                                             "o resto continua carregando em segundo plano."),
                      justify="center", wraplength=S(420)).pack(pady=(0, S(8)))
            ttk.Button(self.shc_ready, text=t("Jogar agora"), command=lambda: self.shc_action("background")).pack()
            self.shc_ready_pos = (S(24), (0, S(12)))
            row = tk.Frame(w, bg=self.BG); row.pack(pady=(0, S(16)))
            ttk.Button(row, text=t("Jogar mesmo assim"), command=lambda: self.shc_action("play")).pack(side="left", padx=S(6))
            ttk.Button(row, text=t("Cancelar"), command=lambda: self.shc_action("cancel")).pack(side="left", padx=S(6))
            self.shc_est = core.ShcEta(time.monotonic())
        self.shc_bar.configure(maximum=max(m, 1), value=n)
        self.shc_lbl.configure(text=f"{t('Preparando os shaders...')} {n} {t('de')} {m}")
        now = time.monotonic()
        est = self.shc_est
        est.tier1_total = est.tier1_total or (getattr(self, "shc_control", None) or {}).get("tier1_total", 0)
        est.update(n, m, now)
        self.shc_eta.configure(text=shc_eta_text(*est.estimate(now)))

    def show_tier1(self):
        """T-556: mostra o aviso 'pode jogar' e o botao 'Jogar agora' (a janela segue com a barra; sem clique nada muda)."""
        if getattr(self, "shc_est", None) and getattr(self, "shc_win", None):
            self.shc_est.tier1_done(time.monotonic())   # T-567: daqui em diante a estimativa e do resto
        if getattr(self, "shc_win", None) and getattr(self, "shc_ready", None) and not self.shc_ready.winfo_ismapped():
            padx, pady = self.shc_ready_pos
            self.shc_ready.pack(padx=padx, pady=pady, before=self.shc_ready.master.winfo_children()[-1])

    def shc_action(self, action):
        """Botoes da janela de shaders: 'play' abre o jogo ja (ele compila o resto jogando), 'cancel' nao abre.
        'background' (T-556, 'Jogar agora'): abre o jogo e o preparo segue em segundo plano, com prioridade baixa."""
        ctl = getattr(self, "shc_control", None)
        if action == "background":
            if ctl is not None and not ctl.get("action"):
                ctl["action"] = "background"
            self.close_shc()
            self.play_msg.configure(text=t("Abrindo o jogo... Os shaders restantes continuam sendo preparados em segundo plano."))
            return
        if ctl is not None and not ctl.get("action"):
            self.bg(lambda: core.stop_precompile(ctl, action))
        self.close_shc()
        if action == "cancel":
            self.play_msg.configure(text=t("Cancelado. Na próxima vez os shaders continuam de onde pararam."))

    def close_shc(self):
        if getattr(self, "shc_win", None):
            self.shc_win.destroy()
            self.shc_win = None

    def mark_dirty(self, *_):
        self.dirty = True
        self.save_msg.configure(text=t("Há mudanças não salvas."))
        if hasattr(self, "status_lbl"):
            self.refresh_status()

    def save_all(self):
        mine = dict(self.vals)                     # inclui o que nao tem campo na tela (ex. o arquivo de teclas)
        mine.update({k: core.stored_value(k[0], k[1], v.get(), t) for k, v in self.opt_vars.items()})
        extra = None
        try:                                       # T-678: o teclado tambem (antes ficava fora: OSError mudo no VOLTAR)
            if hasattr(self, "ctrl_map"):
                if self.kb_dirty:
                    controls.save_keyboard(self.kb_path, self.kb)
                    mine[("controles", "keymap")] = str(self.kb_path)
                    self.kb_dirty = False
                extra = {"controle": controls.map_section(self.ctrl_map)}
            self.vals = core.merge_settings(self._loaded, mine, core.load_settings())
            core.save_settings(self.vals, extra=extra)
            self._loaded = dict(self.vals)
            self.st.update(game_dir=self.game_var.get())
            core.save_state(self.st)
        except OSError as e:                       # T-514: pasta somente leitura/OneDrive/antivirus: antes era mudo
            messagebox.showerror(t("Salvar"), t("Não consegui salvar as configurações. A pasta do port está protegida (somente leitura, OneDrive ou antivírus)? Mova o port para uma pasta sua, como C:\\Jogos.") + f"\n\n{e}")
            return False
        self.dirty = False
        self.save_msg.configure(text=t("Salvo."))
        self.refresh_status()

    def bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    # T-671: um trabalho pesado por vez (montar, botao 5, instalar programas, atualizar, DLC). Antes dois cliques no
    # botao 5 montavam duas vezes no mesmo build/, e o PREPARAR rodava enquanto o atualizador trocava src/ e kit/.
    HEAVY = (("_prep_busy", "PREPARAR O JOGO"), ("_pipe_busy", "5) Gerar e compilar"), ("_inst_busy", "Instalar o que falta"),
             ("_upd_busy", "Atualizar"), ("_dlc_busy", "Adicionar DLC"))

    def heavy_busy(self):
        for attr, name in self.HEAVY:
            if self.__dict__.get(attr):
                return name
        return None

    def refuse_if_busy(self, title):
        name = self.heavy_busy()
        if name:
            messagebox.showwarning(title, t("Espere terminar o que está rodando agora: {tarefa}.").format(tarefa=t(name)))
        return bool(name)

    def track_child(self, p):
        """O processo de um passo (cmd -> ninja -> clang-cl): o fechar da janela fecha ele junto (nao fica orfao)."""
        self.__dict__.setdefault("_children", set()).add(p)
        return p

    def untrack_child(self, p):
        self.__dict__.get("_children", set()).discard(p)

    def on_close(self):
        """T-671: fechar com a montagem rodando pergunta antes e fecha os processos dela (antes a compilacao seguia sozinha
        e o proximo PREPARAR montava por cima)."""
        name = self.heavy_busy()
        if name and not messagebox.askyesno(t("Fechar"), t("Ainda está rodando: {tarefa}. Se fechar agora, ela para no meio e precisa ser feita de novo. Fechar mesmo assim?").format(tarefa=t(name))):
            return
        for p in list(self.__dict__.get("_children", ())):
            core.kill_tree(p.pid)
        servidor = self.__dict__.get("servidor")       # T-246: o servidor que o launcher abriu fecha junto
        if servidor is not None:
            servidor.fechar()
        try:                                           # T-279: o output/temp de 1 GiB do jogo nao fica no disco
            if not core.running_games():
                core.clean_disk_caches(core.ROOT, core.load_settings())
        except Exception:
            pass
        self.restart = False
        self.destroy()

    # ------------------------------------------------------------ Inicio
    # ------------------------------------------------------------ Inicio (T-267: no tema do jogo)
    # Fundo, logo e elenco vem do JOGO DO USUARIO (PS3_GAME/PIC1, ICON0, PIC0) e os textos usam a FONTE do jogo dele
    # (game_font: headerfont/normalfont do titlescreen.psarc, chave lida da memoria do ELF). Nada disso vai no pacote.
    # Sem pasta/ELF: visual neutro nosso (degrade azul) e fonte do sistema, no mesmo layout.
    HOME_W, HOME_H = 990, 650
    PANEL_W = 430                   # T-703: era 400 e 'JOGAR COM AMIGOS' passava por cima do filete dourado
    MENU_X, MENU_H = 52, 36         # margem esquerda e altura de linha dos itens do menu
    GOLD, GOLD_HI, INK = K("#f6b21b"), K("#ffd25a"), K("#14213d")
    CHIP_FG = identidade.home()["chip_fg"] if identidade.TEMA_ATIVO else "white"
    H = identidade.home()                          # T-182: cores da Inicio na variacao escolhida
    CHIP_NICK = H["sub_bg"] if identidade.TEMA_ATIVO else "#ffd25a"       # apelido/aviso sobre os botoes do canto
    CHIP_WARN = "#ffcf8a" if identidade.TEMA_ATIVO else "#ffb36b"
    SEL_FG = identidade.CREME if identidade.TEMA_ATIVO else "#ffd25a"     # texto da linha selecionada
    HOME_TXT = H["texto"] if identidade.TEMA_ATIVO else "#c9d8f0"
    HOME_OK = H["ok"] if identidade.TEMA_ATIVO else "#9dff9d"
    HOME_WARN = H["aviso"] if identidade.TEMA_ATIVO else "#ffd25a"
    WHITE_FILL = ((255, 255, 255), (198, 222, 255))
    GOLD_FILL = ((255, 236, 150), (242, 160, 18))
    CHIP_BG, CHIP_LINE = (identidade.home()["chip_bg"], identidade.home()["chip_line"]) if identidade.TEMA_ATIVO else ("#0d2a5c", "#3f6db5")       # botoes pequenos por cima da arte (Atualizar, Relatar problema)

    def build_home(self):
        f = self.home
        self.canvas = c = tk.Canvas(f, width=S(self.HOME_W), height=S(self.HOME_H), highlightthickness=0, bg=K("#06204a"),
                                    takefocus=True)
        c.pack(fill="both", expand=True)
        c.bind("<Configure>", self.place_art)
        c.bind("<FocusIn>", self._focus_home_menu)
        c.bind("<FocusOut>", self._focus_home_menu)
        c.bind("<Up>", self._focus_home_menu)
        c.bind("<Down>", self._focus_home_menu)
        c.bind("<Return>", self._invoke_home_menu)
        c.bind("<space>", self._invoke_home_menu)
        self._menu_index = None
        self._home_offset = 0
        self._menu_motion = None
        self._menu_hover = None
        self._menu_rows = {}
        self._menu_marker = None
        self._menu_marker_pos = None
        self._menu_marker_alpha = 0
        self.art, self._art_dir, self.fonts, self._img, self._hover = {}, None, {}, {}, {}
        # T-703: estado e recado abaixo de um filete, separados do menu (o estado parecia legenda do ultimo item) e
        # quebrados na largura do painel; o recado desce sozinho quando o estado ocupa mais de uma linha
        text_w = self.PANEL_W - self.MENU_X - 24
        self.status_lbl = _GameText(self, "status", self.MENU_X, 468, 23, max_w=text_w)
        self.play_msg = _GameText(self, "msg", self.MENU_X, 498, 19, max_w=text_w)
        self.status_lbl.push = self.play_msg
        self.keys_hint = _GameText(self, "keys", self.MENU_X, 606, 16, max_w=text_w)
        # T-432: Atualizar fixo no canto do menu, sempre visivel; fica dourado com a versao nova (pedido de 02/11)
        self._latest = None
        bar = tk.Frame(f, bg=K("#06204a"))             # T-656: Atualizar + (so com experimental.on) o seletor de canal ao lado
        if updater.has_repo():                         # T-182: sem repositorio a barra vazia NAO aparece (era um risco solto)
            bar.place(in_=c, relx=1.0, x=-S(18), y=S(16), anchor="ne")
        self.home_upd_btn = tk.Button(bar, text="⟳  " + t("Atualizar"), command=self.home_update_click,
                                      font=("Segoe UI Semibold", 10), relief="flat", bd=0, padx=S(14), pady=S(5),
                                      cursor="hand2", highlightthickness=1)
        if updater.has_repo():                      # T-182: sem repositorio do LBP, nada de Atualizar (nem canal)
            self.home_upd_btn.pack(side="right")
        if updater.has_repo() and updater.experimental_enabled():            # 12/11: Estavel / Experimental do lado do Atualizar
            self.chan_names = {"normal": t("Estável"), "experimental": t("Experimental")}
            self.chan_var = tk.StringVar(value=self.chan_names[updater.channel()])
            cc = ttk.Combobox(bar, textvariable=self.chan_var, values=list(self.chan_names.values()), state="readonly",
                              width=12, font=("Segoe UI", 10))
            cc.pack(side="right", padx=(0, S(8)), ipady=S(3))
            cc.bind("<<ComboboxSelected>>", self.change_channel)
            self.chan_cb = cc
        # T-703: a versao e uma etiqueta na MESMA cor dos botoes do canto, logo abaixo do Atualizar (era uma caixa de
        # outro azul, colada e desalinhada); os tres botoes pequenos tem a mesma fonte, cor e borda
        self.home_upd_lbl = tk.Label(f, text="v" + updater.installed_version(), font=("Segoe UI", 9), bg=self.CHIP_BG,
                                     fg=K("#c9d8f0"), wraplength=S(420), justify="right", padx=S(8), pady=S(2))   # T-514: frase longa quebra, nao corta
        self.home_upd_lbl.place(in_=c, relx=1.0, x=-S(18), y=S(60), anchor="ne")
        chip = dict(font=("Segoe UI Semibold", 9), relief="flat", bd=0, cursor="hand2", bg=self.CHIP_BG, fg=self.CHIP_FG,
                    activebackground=self.GOLD, activeforeground=self.INK, highlightthickness=1,
                    highlightbackground=self.CHIP_LINE)
        self.home_upd_copy = tk.Button(f, text=t("Copiar detalhes"), command=self.copy_update_details, padx=S(10),
                                       pady=S(2), **chip)
        # T-668: Relatar problema sempre a mao, no canto de baixo (monta o pacote de diagnostico; nada e enviado sozinho)
        self.home_report_btn = tk.Button(f, text="⚑  " + t("Relatar problema"), command=self.report_problem, padx=S(12),
                                         pady=S(4), **chip)
        self.home_report_btn.place(in_=c, relx=1.0, rely=1.0, x=-S(18), y=-S(16), anchor="se")
        # T-936 (revisao T-933 L1): era 'Mods' + um '!' solto; o proprio botao diz que esta em construcao
        mods_txt = t("Mods (em breve)") if mods_dialog.UNDER_CONSTRUCTION else t("Mods")
        self.home_mods_btn = tk.Button(f, text=mods_txt, command=self.show_mods, padx=S(14), pady=S(4), **chip)
        if identidade.RECURSOS["mods"]:
            self.home_mods_btn.place(in_=c, relx=1.0, rely=1.0, x=-S(18), y=-S(58), anchor="se")
        # T-709 (14/11): o apelido do online fica sempre visivel no Inicio, numa linha so a esquerda do Atualizar e
        # da mesma altura dele ("Apelido:", o nome em dourado e o botao Mudar apelido); no lugar da aba Online. Segue o
        # Atualizar quando o texto dele cresce (aviso de versao nova); a linha da versao fica ABAIXO, sem tocar nele
        box = self.home_nick_box = tk.Frame(f, bg=self.CHIP_BG, highlightthickness=1, highlightbackground=self.CHIP_LINE)
        self.home_nick_lbl = tk.Label(box, text=t("Apelido") + ":", bg=self.CHIP_BG, fg=K("#c9d8f0"), font=("Segoe UI", 9))
        self.home_nick_lbl.pack(side="left", padx=(S(10), S(6)))
        self.home_nick_name = tk.Label(box, text="", bg=self.CHIP_BG, font=(identidade.F_TITULO, 11))
        self.home_nick_name.pack(side="left", padx=(0, S(8)))
        nick_chip = dict(chip, highlightthickness=0)
        self.home_nick_btn = tk.Button(box, text="", command=self.edit_nick, padx=S(10), **nick_chip)
        self.home_nick_btn.pack(side="left", fill="y", padx=(0, 1), pady=1)
        if updater.has_repo():
            self.home_nick_box.place(in_=bar, relx=0.0, rely=0.0, relheight=1.0, x=-S(10), anchor="ne")
        else:                                          # T-182: o apelido (usado no online) fica no canto, onde estaria o Atualizar
            self.home_nick_box.place(in_=c, relx=1.0, x=-S(18), y=S(16), height=S(32), anchor="ne")
        self.opt_vars[("online", "nick")].trace_add("write", self.refresh_nick_chip)
        self._nick_fitting = False
        f.bind("<Configure>", lambda _e: self._fit_soon(), add="+")
        f.bind("<Configure>", self._cap_home_size, add="+")
        self.refresh_nick_chip()
        self._upd_ui(None)
        self.game_var.trace_add("write", self.mark_dirty)
        self.draw_art()

    def _cap_home_size(self, _e=None):
        """T-936 (revisao T-933 L3): maximizada numa tela grande, o Inicio para no tamanho da arte do jogo (o fundo vai ate
        1920x1080) e fica no centro; os botoes dos cantos acompanham (place in_=canvas). Antes o menu ficava preso a
        esquerda, os botoes nos cantos da tela e a arte no meio, com faixas vazias em volta."""
        f = self.home
        mw, mh = max(1920, S(self.HOME_W)), max(1080, S(self.HOME_H))
        px, py = max(0, (f.winfo_width() - mw) // 2), max(0, (f.winfo_height() - mh) // 2)
        if (px, py) != self.__dict__.get("_home_pad"):
            self._home_pad = (px, py)
            self.canvas.pack_configure(padx=px, pady=py)

    def mods_notice(self):
        messagebox.showinfo(t("Mods"), t(mods_dialog.NOTICE), parent=self)

    def show_mods(self):
        if mods_dialog.UNDER_CONSTRUCTION:                 # T-936 (L32): em construcao, so o aviso (sem a tabela apagada)
            self.mods_notice()
            return
        previous = getattr(self, "mods_window", None)
        if previous is not None and previous.winfo_exists():
            previous.lift()
            return
        try:
            manager = mods_manager.Manager.for_play(state=dict(self.st))
        except mods_manager.ModError:
            manager = None
        self.mods_window = mods_dialog.ModsDialog(self, manager, S)

    # ------------------------------------------------------------ Atualizar no menu + aviso ao abrir (T-432)
    def _upd_ui(self, info, failed_msg=None, details=True):
        """Botao e linha do canto conforme a ultima verificacao (info None = nao deu para saber)."""
        self._latest = info
        cur = "v" + updater.installed_version()
        self.home_upd_copy.place_forget()
        if getattr(self, "home_nick_box", None) is not None:
            self._fit_soon()
        if info and info["newer"]:
            self.home_upd_btn.configure(text="⟳  " + t("Atualizar · {v} disponível").format(v=info["tag"]),
                                        bg=self.GOLD, fg=self.INK, activebackground=self.GOLD_HI,
                                        activeforeground=self.INK, highlightbackground=self.GOLD_HI)
            self.home_upd_lbl.configure(text=t("{v} disponível").format(v=info["tag"]) + f"  ({cur})", fg=self.CHIP_NICK)
            return
        self.home_upd_btn.configure(text="⟳  " + t("Atualizar"), bg=self.CHIP_BG, fg=self.CHIP_FG, activebackground=self.GOLD,
                                    activeforeground=self.INK, highlightbackground=K("#3f6db5"))
        if info:
            self.home_upd_lbl.configure(text=f"{cur} · " + t("Você está na versão mais recente"), fg=self.CHIP_FG)
        else:
            self.home_upd_lbl.configure(text=failed_msg or cur, fg=self.CHIP_FG)
            if failed_msg and details:                       # T-532: 'Copiar detalhes' tambem no canto do menu
                self._place_update_copy()

    def _place_update_copy(self):
        self.home_upd_lbl.update_idletasks()
        y = self.home_upd_lbl.winfo_y() + self.home_upd_lbl.winfo_reqheight() + S(6)
        self.home_upd_copy.place(in_=self.canvas, relx=1.0, x=-S(18), y=y, anchor="ne")

    def _check_latest(self, then):
        """Verificacao em segundo plano (so le a API; nao baixa nada); then(info) roda na tela."""
        def run():
            try:
                info = updater.check_latest(lang=i18n.lang())
            except Exception as e:                 # T-678: IncompleteRead/BadStatusLine... prendiam 'Procurando versao nova'
                updater.last_error = ("Não deu para ver se há versão nova (sem internet?).", f"{type(e).__name__}: {e}")
                info = None
            self.log_q.put(("ui", lambda: then(info)))
        self.bg(run)

    def report_callback_exception(self, exc, val, tb):
        """T-678: erro num clique (callback do Tk) ia so para o stderr, que some no pythonw: a tela ficava parada sem
        aviso. Agora vai para o log da aba Preparar e aparece numa janela curta."""
        import traceback
        txt = "".join(traceback.format_exception(exc, val, tb))
        try:
            self.log("[erro na tela] " + txt.rstrip())
        except Exception:
            pass
        print(txt, file=sys.stderr)
        try:
            messagebox.showerror(t("Algo deu errado."), f"{type(val).__name__}: {val}")
        except Exception:
            pass

    def auto_check_update(self):
        """Toda abertura: ve sozinho se ha versao nova; falhou (sem internet, limite da API): so anota no log."""
        self._auto_update_id = None
        if os.environ.get("PORT_UPDATE_CHECK", "1") == "0" or (core.ROOT / ".git").exists() or not updater.has_repo():
            return

        def then(info):
            self._upd_ui(info)
            if info is None:
                self.log(self._check_failed_msg(detail=True))
            elif info["newer"] and self.wiz is None:
                self.ask_update(info)
        self._check_latest(then)

    @staticmethod
    def _check_failed_msg(detail=False):
        """T-511: o motivo de verdade (limite do GitHub, antivírus/HTTPS, demora...) em vez de sempre 'sem internet?'."""
        err = updater.last_error
        if not err:
            return t("Não deu para ver se há versão nova (sem internet?).")
        return t(err[0]) + (f"  [{err[1]}]" if detail else "")

    def home_update_click(self):
        if self._latest and self._latest["newer"]:
            self.ask_update(self._latest)
            return
        if (core.ROOT / ".git").exists():
            self._upd_ui(None, t("Esta é a pasta de desenvolvimento (git): atualize pelo git, não pelo launcher."), details=False)
            return
        self.home_upd_lbl.configure(text=t("Procurando versão nova..."))

        def then(info):
            if info is None:
                self.log(self._check_failed_msg(detail=True))
            self._upd_ui(info, self._check_failed_msg())
            if info and info["newer"]:
                self.ask_update(info)
        self._check_latest(then)

    def ask_update(self, info):
        """Aviso 'Atualizacao disponivel' com a versao, as novidades (corpo da release) e Atualizar / Agora nao."""
        old = getattr(self, "upd_dialog", None)
        if old is not None and old.winfo_exists():
            old.lift()
            return
        d = self.upd_dialog = tk.Toplevel(self)
        core.apply_window_icon(d)
        d.title(t("Atualização disponível"))
        d.configure(bg=self.BG)
        d.transient(self)
        d.resizable(False, False)
        pad = S(22)
        tk.Label(d, text=t("Atualização disponível"), font=(identidade.F_TITULO, 16), bg=self.BG,
                 fg=self.GOLD).pack(anchor="w", padx=pad, pady=(S(18), S(4)))
        tk.Label(d, text=t("Há uma versão nova do port: {new} (você tem {cur}).").format(new=info["tag"], cur=info["current"]),
                 font=("Segoe UI", 11), bg=self.BG, fg=self.FG).pack(anchor="w", padx=pad)
        if info.get("notes"):
            tk.Label(d, text=t("Novidades:"), font=("Segoe UI Semibold", 10), bg=self.BG,
                     fg=self.GOLD_HI).pack(anchor="w", padx=pad, pady=(S(12), S(2)))
            tk.Label(d, text=info["notes"], justify="left", wraplength=S(540), font=("Segoe UI", 10), bg=self.BG2,
                     fg=self.FG, padx=S(12), pady=S(8), anchor="w").pack(fill="x", padx=pad)
        tk.Label(d, text=t("Quer atualizar agora? O launcher baixa, confere o download e reabre sozinho. Seus saves e "
                           "configurações ficam. Depois o jogo é montado de novo uma vez (os programas "
                           "são reaproveitados)."), justify="left", wraplength=S(540), font=("Segoe UI", 10),
                 bg=self.BG, fg=self.MUTED).pack(anchor="w", padx=pad, pady=(S(12), S(10)))
        row = tk.Frame(d, bg=self.BG)
        row.pack(fill="x", padx=pad, pady=(0, S(18)))

        def now():
            d.destroy()
            self.check_updates()
        ttk.Button(row, text=t("Atualizar"), style="Gold.TButton", command=now).pack(side="right")
        ttk.Button(row, text=t("Agora não"), command=d.destroy).pack(side="right", padx=S(8))
        d.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - d.winfo_width()) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - d.winfo_height()) // 3)
        d.geometry(f"+{x}+{y}")
        d.lift()

    def _text_img(self, text, height, fill, font="headerfont", outline=(10, 22, 56)):
        """PhotoImage do texto na fonte do jogo (cache por texto/estilo); None sem a fonte do jogo."""
        gf = self.fonts.get(font)
        if gf is None:
            return None
        key = (font, text, height, fill, outline)
        if key not in self._img:
            self._img[key] = tk.PhotoImage(data=gf.render(text, height * UI, fill=fill, outline=outline))
        return self._img[key]

    def _menu_item(self, label, y, cmd, primary=False):
        """A faixa do menu responde em toda a largura, inclusive sem a fonte do jogo."""
        if identidade.TEMA_ATIVO:
            return self._menu_item_lbp(label, y, cmd, primary)
        c, tag = self.canvas, f"item_{label}"
        self._menu_rows[label] = y
        x, y = S(self.MENU_X), S(y)
        left, right = S(self.MENU_X - 16), S(self.PANEL_W - 26)
        half = S(23 if primary else 20)
        tags = ("menu", tag)
        rect = c.create_rectangle(left, y - half, right, y + half,
                                  fill=K("#0d2a52"), outline=K("#41648f"), tags=tags,
                                  state="normal" if primary else "hidden")
        if primary:
            c.create_rectangle(left, y - half, left + S(3), y + half, fill=self.GOLD, width=0, tags=tags)
        c.create_image(left, y, image=self._img["menu_hit_large" if primary else "menu_hit"],
                       anchor="w", tags=tags)
        size = 43 if primary else self.MENU_H
        gf = self.fonts.get("headerfont")
        if gf is not None:
            room = self.PANEL_W - self.MENU_X - 38
            width = gf.width(label, size)
            if width > room:
                size = max(24, int(size * room / width))
        normal, highlighted = self._text_img(label, size, self.WHITE_FILL), self._text_img(label, size, self.GOLD_FILL)
        if normal is not None:
            txt = c.create_image(x, y, image=highlighted if primary else normal, anchor="w", tags=tags)
        else:
            txt = c.create_text(x, y, text=label, anchor="w",
                                font=(identidade.F_TITULO, 21 if primary else 17),
                                fill=self.GOLD_HI if primary else self.FG, tags=tags)

        def hover(on=False, focused=False):
            highlighted_now = on or focused
            c.itemconfigure(rect, state="normal" if focused or primary or (on and game_font is None) else "hidden",
                            fill=K("#153d6e") if highlighted_now else K("#0d2a52"),
                            outline=K("#a8d0ff") if focused else (self.LINE_HI if on else K("#41648f")))
            if normal is not None:
                c.itemconfigure(txt, image=highlighted if highlighted_now or primary else normal)
            else:
                c.itemconfigure(txt, fill=self.GOLD_HI if highlighted_now or primary else self.FG)

        self._hover[label] = hover

        def pointer(inside):
            hover(inside, self._menu_has_focus(label))
            if inside or self._menu_hover == label:
                self._menu_hover = label if inside else None
                self._animate_menu_marker()
            c.configure(cursor="hand2" if inside else "")

        c.tag_bind(tag, "<Enter>", lambda _e: pointer(True))
        c.tag_bind(tag, "<Leave>", lambda _e: pointer(False))
        c.tag_bind(tag, "<Button-1>", lambda _e: cmd())

    def _menu_item_lbp(self, label, y, cmd, primary=False):
        """T-182: botao de feltro costurado (mesma interface do _menu_item: tags, _hover, _menu_rows, clique)."""
        c, tag, V = self.canvas, f"item_{label}", self.H
        self._menu_rows[label] = y
        left, right, cy = S(self.MENU_X - 16), S(self.PANEL_W - 26), S(y)
        half = S(25 if primary else 21)
        tags = ("menu", tag)
        fill, fill_hi = (V["principal"], V["principal_hi"]) if primary else (V["botao"], V["botao_hi"])
        fg = V["principal_fg"] if primary else V["botao_fg"]
        stitch = V["principal_costura"] if primary else V["botao_costura"]
        tema_lbp.feltro(c, left + S(2), cy - half + S(3), right + S(2), cy + half + S(3), S(10), V["painel_borda"], tags=tags)
        body = tema_lbp.feltro(c, left, cy - half, right, cy + half, S(10), fill, tags=tags)
        seam = tema_lbp.costura(c, left, cy - half, right, cy + half, S(10), stitch, S(5), tags=tags)
        tema_lbp.botao_de_costura(c, right - S(24), cy, S(7), stitch, fill, tags=tags)
        c.create_image(left, cy, image=self._img["menu_hit_large" if primary else "menu_hit"], anchor="w", tags=tags)
        txt = c.create_text(left + S(22), cy, text=label, anchor="w", font=(identidade.F_TITULO, 17 if primary else 14, "bold"),
                            fill=fg, tags=tags)
        size = 17 if primary else 14
        while size > 9 and c.bbox(txt) and c.bbox(txt)[2] > right - S(40):      # nome comprido (EN/outros idiomas) nao passa do botao
            size -= 1
            c.itemconfigure(txt, font=(identidade.F_TITULO, size, "bold"))

        def hover(on=False, focused=False):
            lit = on or focused
            c.itemconfigure(body, fill=fill_hi if lit else fill, outline=identidade.MOSTARDA if focused else "",
                            width=3 if focused else 1)

        self._hover[label] = hover

        def pointer(inside):
            hover(inside, self._menu_has_focus(label))
            if inside or self._menu_hover == label:
                self._menu_hover = label if inside else None
            c.configure(cursor="hand2" if inside else "")

        c.tag_bind(tag, "<Enter>", lambda _e: pointer(True))
        c.tag_bind(tag, "<Leave>", lambda _e: pointer(False))
        c.tag_bind(tag, "<Button-1>", lambda _e: cmd())

    def _animate_menu_marker(self):
        """Desliza a faixa do jogo quando o mouse muda de linha e apaga ao sair."""
        c = self.canvas
        if self._menu_motion is not None:
            c.after_cancel(self._menu_motion)
            self._menu_motion = None
        if self._menu_marker is None:
            return
        images = self._img["menu_glow"]
        target = self._menu_rows.get(self._menu_hover)
        start = self._menu_marker_pos
        if start is None:
            if target is None:
                return
            start = target - 4
        if target is None:
            target = start
        start_alpha = self._menu_marker_alpha
        target_alpha = len(images) - 1 if self._menu_hover is not None else 0
        if start == target and start_alpha == target_alpha:
            return
        begin = time.monotonic()

        def frame():
            fraction = min(1.0, (time.monotonic() - begin) / 0.15) if self._animate_ui else 1.0
            eased = 1 - (1 - fraction) ** 3
            self._menu_marker_pos = start + (target - start) * eased
            self._menu_marker_alpha = round(start_alpha + (target_alpha - start_alpha) * eased)
            c.coords(self._menu_marker, S(self.MENU_X - 16), S(self._menu_marker_pos) + self._home_offset)
            c.itemconfigure(self._menu_marker, image=images[self._menu_marker_alpha])
            if fraction < 1:
                self._menu_motion = c.after(15, frame)
            else:
                self._menu_motion = None
                if target_alpha == 0:
                    self._menu_marker_pos = None

        frame()

    def _menu_has_focus(self, label):
        return (self._menu_index is not None and self._menu_key[self._menu_index] == label
                and self.focus_get() is self.canvas)

    def _focus_home_menu(self, event):
        index = self._menu_index
        if index is not None:
            self._hover[self._menu_key[index]]()
        if event.type == tk.EventType.FocusOut:
            self._menu_index = None
            return
        if event.type == tk.EventType.FocusIn:
            index = 0
        else:
            index = ((index or 0) + (1 if event.keysym == "Down" else -1)) % len(self._menu_key)
        self._menu_index = index
        self._hover[self._menu_key[index]](focused=True)
        return "break"

    def _invoke_home_menu(self, _event):
        if self._menu_index is not None:
            self._menu_commands[self._menu_index]()
        return "break"

    def draw_art(self):
        """(Re)desenha fundo, logo, elenco, menu e fontes quando a pasta do jogo muda."""
        game = self.game_var.get()
        if game == self._art_dir:
            return
        self._art_dir = game
        c = self.canvas
        c.delete("art", "menu")
        self.art, self._img = {}, {}
        try:
            for k, p in core.game_art(game).items():     # T-182: ICON0/PIC1 lidos da copia do usuario em tempo de execucao (sem copia = {} = estilo artesanal)
                img = tk.PhotoImage(file=str(p))
                if k == "roster" and img.width() > self.HOME_W // 2:
                    img = img.subsample(2)          # PIC0 1000x560 -> 500x280 (o fundo fica inteiro e centralizado)
                if identidade.TEMA_ATIVO and k == "bg":          # T-182: corta o rodape (classificacao, Dolby/DTS) da PIC1
                    cut = tk.PhotoImage()
                    cut.tk.call(cut, "copy", img, "-from", 0, 0, img.width(), int(img.height() * 0.775))
                    img = cut
                self.art[k] = img
        except tk.TclError:
            self.art = {}
        self.fonts = {}
        if game_font is not None:
            for name in ("headerfont", "normalfont"):
                gf = game_font.load(game, core.ELF_DEST, name)
                if gf is not None:
                    self.fonts[name] = gf
        if "bg" in self.art:
            c.create_image(0, 0, image=self.art["bg"], anchor="center", tags=("art", "bg"))
            # Uma sombra no alto dá contraste aos controles sem cobrir os personagens.
            w, h = self.art["bg"].width(), S(220)
            rgba = b"".join(bytes((5, 20, 47, round(142 * (1 - y / (h - 1)) ** 2))) * w for y in range(h))
            self._img["art_shade"] = tk.PhotoImage(data=_png_rgba(w, h, rgba))
            c.create_image(0, 0, image=self._img["art_shade"], anchor="n", tags=("art", "shade"))
        elif identidade.TEMA_ATIVO:                 # T-182: papelao/feltro desenhado por codigo (tema_lbp.py)
            tema_lbp.fundo_inicio(c, S, self.HOME_W, self.HOME_H, self.H)
        else:                                       # visual neutro nosso: degrade azul
            top, bot = (6, 32, 74), (26, 115, 200)
            for i in range(0, S(1200), 6):
                k = min(i / S(self.HOME_H), 1.0)
                col = "#%02x%02x%02x" % tuple(int(a + (b - a) * k) for a, b in zip(top, bot))
                c.create_rectangle(0, i, 4000, i + 6, fill=col, outline=col, tags="art")
        if "roster" in self.art:
            c.create_image(0, 0, image=self.art["roster"], anchor="se", tags=("art", "roster"))
        if game_font is not None:
            self._img["panel"] = tk.PhotoImage(data=ui_png(
                game_font.panel_png, S(self.PANEL_W), S(1200), a_left=0.91, a_right=0.65))
            c.create_image(0, 0, image=self._img["panel"], anchor="nw", tags="art")
        elif identidade.TEMA_ATIVO:
            if "bg" in self.art:                    # com a copia: o fundo e do jogo; o painel do menu continua artesanal
                tema_lbp.painel(c, S, self.H)
        else:
            c.create_rectangle(0, 0, S(self.PANEL_W), S(1200), fill=self.BG, width=0, tags="art")
        hit_width = S(self.PANEL_W - self.MENU_X - 10)
        for key, height in (("menu_hit", 40), ("menu_hit_large", 46)):
            h = S(height)
            self._img[key] = tk.PhotoImage(data=_png_rgba(hit_width, h, bytes(4 * hit_width * h)))
        if "icon" in self.art:
            self._img["cover"] = (self.art["icon"] if identidade.TEMA_ATIVO      # T-182: o logo inteiro, sem apagar as pontas
                                  else tk.PhotoImage(data=feathered_cover(self.art["icon"])))
            c.create_image(S(self.MENU_X), S(28), image=self._img["cover"], anchor="nw", tags="art")
            self.set_window_icon()
        elif identidade.TEMA_ATIVO:
            tema_lbp.titulo_inicio(c, S, self.H, t(identidade.SUBTITULO), S(self.MENU_X))
        else:
            c.create_text(S(self.MENU_X), S(80), anchor="w", text=identidade.NOME, font=(identidade.F_TITULO, 19), fill="white", tags="art")
            c.create_text(S(self.MENU_X), S(116), anchor="w", text=t(identidade.SUBTITULO), font=(identidade.F_TITULO, 17), fill=self.GOLD, tags="art")
        self._menu_key = None
        self.draw_menu()
        if getattr(self, "keys_hint", None):
            self.keys_hint.configure(text=t("No jogo · F3 menu · F9 fps"),
                                     foreground=self.HOME_TXT)
        for gt in (getattr(self, "status_lbl", None), getattr(self, "play_msg", None)):
            if gt is not None:
                gt.draw()
        if getattr(self, "cur_page", None):
            self.select_page(self.cur_page)
        c.tag_raise("ui")
        self.place_art()

    def draw_menu(self, ready=None):
        """T-529 (item 10): sem o jogo montado, o 1o item e' PREPARAR O JOGO; pronto, JOGAR.
        T-537 (06/11): o Adicionar DLC nao fica no menu principal, so ao lado do botao da aba PREPARAR O JOGO."""
        if ready is None:
            ready = core.status(dict(self.st, game_dir=self.game_var.get()), t=t)[1]
        if ready:
            # T-276 (02/12, online igual ao All-Stars): so JOGAR. O online e no jogo (F2 -> Procurar salas -> Entrar);
            # no PC do anfitriao o JOGAR abre o servidor sozinho (play_solo). Saiu o JOGAR ONLINE com IP/apelido.
            items = [(t(identidade.VERBOS["jogar"]), self.play_solo)]
        elif self._needs_rebuild():                # T-666 (item 16): depois de atualizar o kit nao e "preparar" do zero
            items = [(t(identidade.VERBOS["remontar"]), lambda: self.show_opts("Preparar"))]
        else:
            items = [(t(identidade.VERBOS["preparar"]), lambda: self.show_opts("Preparar"))]
        # T-702 (13/11, botao unico): saiu o JOGAR COM AMIGOS; o online e pelo proprio JOGAR (F3 no jogo)
        items += [(t(identidade.VERBOS["opcoes"]), lambda: self.show_opts("Gráficos")), (t(identidade.VERBOS["pasta"]), self.pick_game)]
        key = tuple(lbl for lbl, _ in items)
        if key == getattr(self, "_menu_key", None):
            return
        self._menu_key = key
        self._menu_commands = [cmd for _, cmd in items]
        if self._menu_motion is not None:
            self.canvas.after_cancel(self._menu_motion)
            self._menu_motion = None
        self.canvas.delete("menu")
        self._home_offset = 0
        self._menu_hover = None
        self._hover.clear()
        self._menu_rows.clear()
        self._menu_marker = None
        self._menu_marker_pos = None
        self._menu_marker_alpha = 0
        if game_font is not None:
            if "menu_glow" not in self._img:
                w, h = S(self.PANEL_W - self.MENU_X - 10), S(36)
                self._img["menu_glow"] = [tk.PhotoImage(data=ui_png(game_font.bar_png, w, h, alpha=alpha))
                                          for alpha in (0, 35, 70, 105, 140, 175)]
            self._menu_marker = self.canvas.create_image(0, 0, image=self._img["menu_glow"][0],
                                                         anchor="w", tags="menu")
        self.canvas.configure(cursor="")
        for i, (label, cmd) in enumerate(items):
            self._menu_item(label, (240, 294, 343, 392)[i], cmd, primary=i == 0)
        self.canvas.create_line(S(self.MENU_X), S(436), S(self.PANEL_W - 26), S(436),
                                fill=self.CHIP_LINE, tags="menu")
        self.canvas.tag_raise("ui")
        if self._menu_index is not None and self.focus_get() is self.canvas:
            self._hover[key[self._menu_index]](focused=True)
        self.place_art()

    def place_art(self, _event=None):
        """Fundo centralizado (cobre a area toda, ate 1920x1080) e elenco no canto de baixo, em qualquer tamanho/escala."""
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 10:
            w, h = S(self.HOME_W), S(self.HOME_H)
        c.coords("bg", w / 2, h / 2)
        c.coords("shade", w / 2, 0)
        c.coords("roster", w - S(17), h - S(42))
        shortage = max(0, S(self.HOME_H) - h)
        cover = self.art.get("icon")
        cover_bottom = S(28) + cover.height() if cover is not None else S(135)
        room_above_menu = max(0, S(204) - cover_bottom)
        offset = -min(shortage // 2, room_above_menu)
        c.move("menu", 0, offset - self._home_offset)
        self._home_offset = offset
        for text, y in ((self.status_lbl, S(468) + offset), (self.play_msg, S(498) + offset),
                        (self.keys_hint, h - S(35))):
            if text.y != y:
                text.y = y
                text.draw()
        c.itemconfigure(self.keys_hint.tag, state="normal" if h >= self.play_msg.y + S(75) else "hidden")

    def refresh_status(self):
        st = dict(self.st, game_dir=self.game_var.get())
        text, ok = core.status(st, t=t)
        if hasattr(self, "canvas"):
            self.draw_art()
            self.draw_menu(ok)
        self.status_lbl.configure(text=text, foreground=(self.HOME_OK if ok else self.HOME_WARN))

    def pick_game(self):
        d = core.normalize_game_dir(filedialog.askdirectory(title=t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)")))
        if d:
            if not core.is_game_dir(d):            # T-677: antes aceitava qualquer pasta e o JOGAR morria ao abrir
                messagebox.showwarning(t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)"), t(GAME_DIR_WRONG))
                return
            self.st.pop("jogo_ok", None)
            self.game_var.set(d)
            self.save_all()

    def pick_game_trophies(self):
        """T-936 (L24): o PASTA DO JOGO do Inicio, a partir da aba Troféus (que se refaz com a pasta escolhida)."""
        self.pick_game()
        if self.cur_page == "Troféus":
            self.show_trophies()

    def show_home(self):
        self.opts.pack_forget()
        self.home.pack(fill="both", expand=True)

    def show_opts(self, page=None):
        self.home.pack_forget()
        self.opts.pack(fill="both", expand=True)
        self.select_page(page or self.cur_page or PAGES[0])

    # ------------------------------------------------------------ Opcoes no tema do jogo (T-267)
    BG, BG2, FG, MUTED = K("#071a3d"), K("#0d2a5c"), K("#e8f0ff"), K("#9db3d6")
    OK_C = K("#7dff8a")
    SIDE_W = 250
    STATE_COLORS = {"ativo": K("#7dff8a"), "próximo build": K("#ffd25a"), "em breve": K("#9db3d6")}
    # T-666 (item 15): a coluna de estado em palavras de quem joga ('ativo' e o normal: nao mostra nada)
    STATE_WORDS = {"ativo": "", "próximo build": "depois de Montar de novo", "em breve": "ainda não"}
    ROW_A, ROW_B, HOVER_C, SEL_C, MUTE_C = K("#0d2a5c"), K("#0a2250"), K("#1a4a8f"), K("#1e5bb5"), K("#9db3d6")
    LINE, LINE_HI, OFF_C = K("#1f4a8c"), K("#3f7fd8"), K("#5f7399")     # T-703: filete/borda, borda em foco, texto desligado

    def _btn_skin(self, st, style, radius, normal, hover, pressed, disabled, parent=None):
        """T-703: botao com cantos arredondados. Cada estado e uma imagem pequena (fundo, borda) que o ttk estica pelo
        meio (9-slice); os cantos sao transparentes, entao o 'background' do estilo e a cor de quem esta atras."""
        r = S(radius)
        focus = (normal[0], K("#8bbcff"))
        focus_hover = (hover[0], K("#8bbcff"))
        # T-738: meio largo (SKIN_MID) para o ttk ladrilhar poucos pedacos; width/height = o tamanho antigo (2r+3),
        # senao o tamanho da imagem vira o minimo do botao e todos cresceriam
        imgs = [tk.PhotoImage(master=self, data=ui_png(rrect_png, 2 * r + 3, r, *colors, mid=SKIN_MID))
                for colors in (normal, hover, pressed, disabled, focus, focus_hover)]
        self._skin += imgs                                  # o Tk so guarda o nome: sem referencia a imagem some
        elem = f"{style}.skin"
        if elem not in st.element_names():
            st.element_create(elem, "image", imgs[0], ("disabled", imgs[3]), ("pressed", imgs[2]),
                              ("focus", "active", imgs[5]), ("focus", imgs[4]), ("active", imgs[1]),
                              border=r + 1, padding=0, sticky="nsew",     # sem padding=0 a borda vira margem interna
                              width=2 * r + 3, height=2 * r + 3)
        st.layout(style, [(elem, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        st.configure(style, background=parent or self.BG, borderwidth=0, focusthickness=0)
        # o 'clam' troca o fundo para cinza-claro no estado ativo: atras dos cantos fica sempre a cor de quem esta atras
        st.map(style, background=[(s, parent or self.BG) for s in ("disabled", "pressed", "active")])

    def apply_theme(self):
        """ttk escuro, nas cores da UI do jogo (azul-marinho, dourado, azul de selecao)."""
        st = ttk.Style(self)
        st.theme_use("clam")
        bg, bg2, fg = self.BG, self.BG2, self.FG
        gold, off = (self.GOLD, None), (K("#5a5030"), None)
        self._skin = []
        st.configure(".", background=bg, foreground=fg, fieldbackground=bg2, bordercolor=K("#1d3f7a"), lightcolor=bg2,
                     darkcolor=bg, troughcolor=bg2, font=("Segoe UI", 10))
        st.configure("TFrame", background=bg)
        st.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", 11))
        st.configure("Muted.TLabel", foreground=self.MUTED, font=("Segoe UI", 10))
        # T-870 (issue #8): o link 'Montar de novo' ao lado do aviso 'depois de Montar de novo', na coluna de estado
        st.configure("Link.TLabel", background=bg, foreground=self.GOLD_HI, font=("Segoe UI Semibold", 10, "underline"))
        st.configure("Warning.TLabel", background=K("#152849"), foreground=K("#f0d79f"),
                     font=("Segoe UI", 10), padding=(S(9), S(6)))
        st.configure("Card.TFrame", background=bg2, borderwidth=1, relief="solid")
        st.configure("Card.TLabel", background=bg2)
        st.configure("Muted.Card.TLabel", background=bg2, foreground=self.MUTED, font=("Segoe UI", 10))
        # T-703: tres pesos de botao em vez de dois retangulos chapados: principal (dourado), comum (azul com borda) e
        # discreto (so texto, para 'Avancado: mostrar detalhes'); todos com passar-o-mouse, apertado e desligado
        self._btn_skin(st, "TButton", 5, (K("#123468"), self.LINE), (K("#1e5bb5"), self.LINE_HI), (K("#0e2a57"), self.LINE),
                       (K("#0c2247"), K("#16305c")))
        st.configure("TButton", foreground=self.SEL_FG if identidade.TEMA_ATIVO else fg, padding=(14, 7), font=("Segoe UI Semibold", 10))
        st.map("TButton", foreground=[("disabled", self.OFF_C), ("active", "white")])
        st.configure("Tool.TButton", padding=(6, 5))        # o mesmo botao com menos margem (grade de 4 no Preparar)
        self._btn_skin(st, "Gold.TButton", 5, gold, (self.GOLD_HI, None), (K("#d9980f"), None), off)
        st.configure("Gold.TButton", foreground=self.INK, font=(identidade.F_TITULO, 11), padding=(18, 7))
        st.map("Gold.TButton", foreground=[("disabled", K("#2a2a2a")), ("active", self.INK)])
        self._btn_skin(st, "Big.TButton", 7, gold, (self.GOLD_HI, None), (K("#d9980f"), None), off)
        st.configure("Big.TButton", foreground=self.INK, font=(identidade.F_TITULO, 16), padding=(46, 9))
        st.map("Big.TButton", foreground=[("disabled", K("#2a2a2a")), ("active", self.INK)])
        self._btn_skin(st, "Ghost.TButton", 5, (bg, None), (bg2, self.LINE), (K("#0a2250"), self.LINE), (bg, None))
        st.configure("Ghost.TButton", foreground=self.MUTED, padding=(10, 6), font=("Segoe UI Semibold", 10))
        st.map("Ghost.TButton", foreground=[("disabled", self.OFF_C), ("active", self.FG)])
        # linha de lista (Avancado): retangulo chapado, texto a esquerda, dentro de um quadro com filetes
        self._btn_skin(st, "Row.TButton", 0, (bg2, None), (self.HOVER_C, None), (self.SEL_C, None), (bg2, None), parent=bg2)
        st.configure("Row.TButton", foreground=fg, anchor="w", padding=(14, 6), font=("Segoe UI", 10))
        st.map("Row.TButton", foreground=[("disabled", self.OFF_C), ("active", "white")])
        # os mesmos botoes dentro de uma caixa na cor BG2 (a pergunta do Preparar): so muda a cor atras dos cantos
        self._btn_skin(st, "Card.TButton", 5, (K("#123468"), self.LINE), (K("#1e5bb5"), self.LINE_HI), (K("#0e2a57"), self.LINE),
                       (K("#0c2247"), K("#16305c")), parent=bg2)
        st.configure("Card.TButton", foreground=self.SEL_FG if identidade.TEMA_ATIVO else fg, padding=(14, 7), font=("Segoe UI Semibold", 10))
        st.map("Card.TButton", foreground=[("disabled", self.OFF_C), ("active", "white")])
        self._btn_skin(st, "CardGold.TButton", 5, gold, (self.GOLD_HI, None), (K("#d9980f"), None), off, parent=bg2)
        st.configure("CardGold.TButton", foreground=self.INK, font=(identidade.F_TITULO, 11), padding=(18, 7))
        st.map("CardGold.TButton", foreground=[("disabled", K("#2a2a2a")), ("active", self.INK)])
        # campos: borda de 1 px sem relevo (o 'clam' desenha um chanfro claro/escuro), seta maior, borda clara em foco
        st.configure("TCombobox", fieldbackground=bg2, background=bg2, foreground=fg, arrowcolor=self.GOLD,
                     bordercolor=self.LINE, lightcolor=bg2, darkcolor=bg2, arrowsize=S(14),
                     selectbackground=bg2, selectforeground=fg, padding=5)
        st.map("TCombobox", fieldbackground=[("readonly", bg2)], foreground=[("disabled", self.OFF_C), ("readonly", fg)],
               selectbackground=[("readonly", bg2)], selectforeground=[("readonly", fg)],
               background=[("disabled", bg2), ("active", K("#123468"))], arrowcolor=[("disabled", self.OFF_C)],
               bordercolor=[("focus", self.LINE_HI), ("active", self.LINE_HI)], lightcolor=[("focus", bg2)],
               darkcolor=[("focus", bg2)])
        st.configure("TEntry", fieldbackground=bg2, foreground=fg, insertcolor=fg, padding=5, bordercolor=self.LINE,
                     lightcolor=bg2, darkcolor=bg2)
        st.map("TEntry", bordercolor=[("focus", self.LINE_HI)], lightcolor=[("focus", bg2)], darkcolor=[("focus", bg2)])
        st.configure("Horizontal.TProgressbar", background=self.GOLD, troughcolor=bg2, bordercolor=bg2,
                     lightcolor=self.GOLD, darkcolor=self.GOLD, thickness=S(10))
        # T-936 (L21): a barra do Volume (cabo dourado num trilho azul)
        st.configure("Horizontal.TScale", background=self.GOLD, troughcolor=bg2, bordercolor=self.LINE,
                     lightcolor=self.GOLD, darkcolor=K("#d9980f"), gripcount=0)
        st.map("Horizontal.TScale", background=[("active", self.GOLD_HI)])
        for k, v in (("background", bg2), ("foreground", fg), ("selectBackground", self.SEL_C), ("selectForeground", "white")):
            self.option_add(f"*TCombobox*Listbox.{k}", v)

    def select_page(self, name):
        if self.cur_page and self.cur_page in self.pages:
            self.pages[self.cur_page].pack_forget()
        self.cur_page = name
        self.pages[name].pack(fill="both", expand=True)
        # T-666 (item 10): Salvar so nas abas com opcoes; no Preparar e no Avancado nao ha nada a salvar
        if hasattr(self, "save_btn"):
            if name in ("Preparar", "Troféus"):                  # T-731: a lista de troféus não tem o que salvar
                self.save_btn.pack_forget()
                self.save_msg.configure(text="")
            elif not self.save_btn.winfo_manager():
                self.save_btn.pack(side="right", before=self.save_msg)
        if name == "Preparar" and hasattr(self, "prep_list") and not getattr(self, "_prep_busy", True):
            self._prep_refresh_bg()                          # T-529 (item 4): a lista nunca fica velha ao abrir a aba
        # T-870 (issue #8): a coluna de estado das opcoes vem do exe instalado (core.exe_reads). Depois de um MONTAR
        # DE NOVO o exe muda, entao ela e' recalculada ao abrir a aba (nunca fica dizendo 'depois de Montar de novo'
        # para uma opcao que o exe novo ja le). Durante a montagem nao recalcula: o exe esta sendo escrito.
        if name in GROUPS and not getattr(self, "_prep_busy", False):
            self.refresh_opt_states()
        if name == "Troféus":
            self.show_trophies()                             # T-731: lê o TRP e o progresso toda vez que abre (pode ter pegado um)
        img = self._text_img(t(name).upper(), 37, self.GOLD_FILL)
        if img is not None:
            self.page_title.configure(image=img, text="")
        else:
            self.page_title.configure(image="", text=t(name).upper())
        self.draw_sidebar()

    def _prep_refresh_bg(self):
        """T-749: a lista do Preparar e recalculada numa thread (o prep_plan roda o vswhere e procura os programas: ~0,1 s
        que travava a troca de aba). A aba mostra a lista que ja estava e troca quando a conta chega."""
        def work():
            try:
                steps = self.prep_plan()
            except Exception:                                # a lista velha continua; o PREPARAR refaz a conta
                return
            self.ui(lambda: None if getattr(self, "_prep_busy", True) else self.prep_show(steps))
        self.bg(work)

    def draw_sidebar(self):
        """Menu lateral como o do jogo: itens na fonte do jogo; o ativo em dourado sobre a barra azul."""
        c = self.side
        if self._side_motion is not None:
            c.after_cancel(self._side_motion)
            self._side_motion = None
        c.delete("all")
        if identidade.TEMA_ATIVO:
            return self._draw_sidebar_lbp()
        target = S(62 + PAGES.index(self.cur_page) * 54)
        start = self._side_pos if self._animate_ui and self._side_pos is not None and c.winfo_ismapped() else target
        selection = None
        if game_font is not None:
            if "side_panel" not in self._img:
                self._img["side_panel"] = tk.PhotoImage(data=ui_png(game_font.panel_png, S(self.SIDE_W), S(1200)))
                self._img["side_bar"] = tk.PhotoImage(data=ui_png(game_font.bar_png, S(self.SIDE_W - 24), S(46), alpha=190))
            c.create_image(0, 0, image=self._img["side_panel"], anchor="nw")
            selection = c.create_image(S(10), start, image=self._img["side_bar"], anchor="w")
            # T-703: a linha inteira e clicavel (imagem transparente: retangulo sem cor nao recebe o mouse) e o item
            # sob o mouse ganha a barra de selecao mais fraca; antes so o cursor mudava, e so em cima das letras
            if "side_hit" not in self._img:
                w, h = S(self.SIDE_W - 24), S(50)
                self._img["side_hit"] = tk.PhotoImage(data=_png_rgba(w, h, bytes(4 * w * h)))
                self._img["side_hover"] = tk.PhotoImage(data=ui_png(game_font.bar_png, w, h, alpha=80))
        for i, name in enumerate(PAGES):
            y, tag, on = S(62 + i * 54), f"pg_{i}", name == self.cur_page
            hover = None
            if "side_hit" in self._img:                    # a barra fica ABAIXO da area de clique: nunca e ela o item sob o mouse
                if not on:
                    hover = c.create_image(S(10), y, image=self._img["side_hover"], anchor="w", state="hidden")
                c.create_image(S(10), y, image=self._img["side_hit"], anchor="w", tags=tag)
            img = self._text_img(t(name).upper(), 30, self.GOLD_FILL if on else self.WHITE_FILL)
            if img is not None:
                c.create_image(S(30), y, image=img, anchor="w", tags=tag)
            else:
                c.create_text(S(30), y, text=t(name).upper(), anchor="w", font=(identidade.F_TITULO, 14),
                              fill=self.GOLD_HI if on else "white", tags=tag)

            def over(_e, on=True, hover=hover):
                c.configure(cursor="hand2" if on else "")
                if hover is not None:
                    c.itemconfigure(hover, state="normal" if on else "hidden")
            c.tag_bind(tag, "<Button-1>", lambda _e, n=name: self.select_page(n))
            c.tag_bind(tag, "<Enter>", over)
            c.tag_bind(tag, "<Leave>", lambda e, over=over: over(e, on=False))
        # versao instalada no pe da barra (o canto ficava vazio); o <Configure> da barra a mantem no pe
        c.create_text(S(30), max(c.winfo_height(), S(120)) - S(22), anchor="w", text="v" + updater.installed_version(),
                      fill=self.OFF_C, font=("Segoe UI", 9), tags="ver")
        self._side_pos = target
        if selection is not None and self._animate_ui and start != target:
            begin = time.monotonic()

            def slide():
                fraction = min(1.0, (time.monotonic() - begin) / 0.12)
                self._side_pos = start + (target - start) * (1 - (1 - fraction) ** 3)
                c.coords(selection, S(10), self._side_pos)
                self._side_motion = c.after(15, slide) if fraction < 1 else None

            slide()

    def _draw_sidebar_lbp(self):
        """T-182: barra de madeira; a pagina atual e' uma etiqueta de papel costurada."""
        c, w = self.side, S(self.SIDE_W)
        tema_lbp.lateral(c, S, w, 0, 0, None)
        if "side_hit" not in self._img:
            hw, hh = w - S(24), S(50)
            self._img["side_hit"] = tk.PhotoImage(data=_png_rgba(hw, hh, bytes(4 * hw * hh)))
        for i, name in enumerate(PAGES):
            y, tag, on = S(62 + i * 54), f"pg_{i}", name == self.cur_page
            hover = tema_lbp.feltro(c, S(10), y - S(22), w - S(14), y + S(22), S(8), "#7a5233", state="hidden")
            if on:
                tema_lbp.feltro(c, S(11), y - S(20), w - S(13), y + S(24), S(8), "#3a2415")
                tema_lbp.feltro(c, S(10), y - S(22), w - S(14), y + S(22), S(8), identidade.PAPEL2)
                tema_lbp.costura(c, S(10), y - S(22), w - S(14), y + S(22), S(8), identidade.FERRUGEM_HI, S(4))
            c.create_image(S(10), y, image=self._img["side_hit"], anchor="w", tags=tag)
            c.create_text(S(30), y, text=t(name).upper(), anchor="w", font=(identidade.F_TITULO, 12, "bold"),
                          fill=identidade.TINTA if on else identidade.CREME, tags=tag)

            def over(_e, on_=True, hover=hover, cur=on):
                c.configure(cursor="hand2" if on_ else "")
                if not cur:
                    c.itemconfigure(hover, state="normal" if on_ else "hidden")
            c.tag_bind(tag, "<Button-1>", lambda _e, n=name: self.select_page(n))
            c.tag_bind(tag, "<Enter>", over)
            c.tag_bind(tag, "<Leave>", lambda e, over=over: over(e, on_=False))
            c.tag_lower(hover)
        c.create_text(S(30), max(c.winfo_height(), S(120)) - S(22), anchor="w", text="v" + updater.installed_version(),
                      fill="#d9c39a", font=("Segoe UI", 9), tags="ver")
        self._side_pos = S(62 + PAGES.index(self.cur_page) * 54)

    # ------------------------------------------------------------ Preparar
    # T-401 (28/10: "muito confusa"): UM botao, PREPARAR O JOGO. Ele faz as etapas em ordem (launcher/prep.py diz o que
    # falta) e so para para perguntar o que nao da para descobrir, numa caixa com 1 pergunta e 1-2 botoes. Os botoes antigos
    # (refazer so um passo) e o log ficam em "Avancado: mostrar detalhes".
    sim_delay = 0.3                 # --simular: pausa de cada parte do 'montar' (os prints usam mais)
    # T-529: sem 'EBOOT' e sem 'DLC' nos nomes (a DLC tem o botao proprio; o conteudo extra ja vem na atualizacao)
    PREP_NAMES = ("Pasta do jogo", "Ler o seu jogo", "Versão 01.30", "Programas para montar", "Montar o jogo")

    def build_prep(self):
        f = self.pages["Preparar"]
        f.columnconfigure(0, weight=1)
        self.prep_head = tk.Label(f, text=t("Conferindo o que falta..."), bg=self.BG, fg=self.FG, font=("Segoe UI Semibold", 13),
                                  anchor="w", justify="left", wraplength=S(660))
        self.prep_head.grid(row=0, column=0, sticky="we", padx=6, pady=(8, 6))
        # T-537 (06/11): o Adicionar DLC fica do lado do botao grande (PREPARAR O JOGO / JOGAR), so nesta aba
        btns = ttk.Frame(f)
        btns.grid(row=1, column=0, sticky="w", padx=6, pady=4)
        self.prep_btn = ttk.Button(btns, text=t("PREPARAR O JOGO"), style="Big.TButton", command=self.prep_all)
        self.prep_btn.pack(side="left")
        self.prep_dlc = ttk.Button(btns, text=t("Comprou DLC? Adicionar DLC"), command=self.add_dlc)
        self.prep_dlc.pack(side="left", padx=(12, 0))
        self.prep_dlc.pack_forget()
        self.prep_opt = ttk.Button(btns, text="")          # T-666 (item 2): "Baixar a 1.12" ao lado do JOGAR
        # T-666 (item 7): enquanto procura o jogo, a pessoa pode escolher a pasta sem esperar a busca acabar
        self.prep_pick = ttk.Button(btns, text=t("Escolher pasta"), command=self._pick_during_search)
        self.prep_stage = ttk.Label(f, text="", style="Muted.TLabel")
        self.prep_stage.grid(row=2, column=0, sticky="w", padx=6, pady=(4, 0))
        self.prep_bar = ttk.Progressbar(f, mode="determinate", maximum=100)
        self.prep_bar.grid(row=3, column=0, sticky="we", padx=6)
        self.prep_bar.grid_remove()
        # caixa de pergunta (escondida): 1 frase + 1-2 botoes
        self.prep_ask = tk.Frame(f, bg=self.BG2, highlightbackground=self.GOLD, highlightthickness=1)
        self.prep_ask.grid(row=4, column=0, sticky="we", padx=6, pady=8)
        self.ask_msg = tk.Label(self.prep_ask, bg=self.BG2, fg=self.FG, font=("Segoe UI", 11), justify="left", anchor="w",
                                wraplength=S(640))
        self.ask_msg.pack(fill="x", padx=12, pady=(10, 6))
        self.ask_btns = tk.Frame(self.prep_ask, bg=self.BG2)
        self.ask_btns.pack(fill="x", padx=12, pady=(0, 10))
        self.prep_ask.grid_remove()
        # lista das 5 etapas (T-703: num quadro com borda, para ler como um bloco so e nao como texto solto na pagina)
        # prep_list e o quadro inteiro: a pergunta do Preparar o esconde e mostra com grid_remove()/grid()
        card = self.prep_list = tk.Frame(f, bg=self.BG2, highlightbackground=self.LINE, highlightthickness=1)
        card.grid(row=5, column=0, sticky="we", padx=6, pady=(6, 4))
        lst = tk.Frame(card, bg=self.BG2)
        lst.pack(fill="x", padx=S(10), pady=S(7))
        lst.columnconfigure(2, weight=1)
        self.prep_rows = []
        for i, name in enumerate(self.PREP_NAMES):
            mark = tk.Label(lst, text="○", bg=self.BG2, fg=self.MUTED, font=("Segoe UI Symbol", 12), width=2)
            mark.grid(row=i, column=0, sticky="we", ipady=S(2))
            lbl = tk.Label(lst, text=f"{i + 1}. {t(name)}", bg=self.BG2, fg=self.FG, font=("Segoe UI", 11), anchor="w")
            lbl.grid(row=i, column=1, sticky="nswe")
            det = tk.Label(lst, text="", bg=self.BG2, fg=self.MUTED, font=("Segoe UI", 10), anchor="w", wraplength=S(380),
                           justify="left")
            det.configure(padx=S(13))
            det.grid(row=i, column=2, columnspan=1 if i == 0 else 2, sticky="nswe")
            self.prep_rows.append((mark, lbl, det))
        # T-529: a pasta achada sozinha, com 'trocar' do lado (antes o assistente fazia navegar ate ela)
        self.prep_change = tk.Label(lst, text=t("trocar"), bg=self.BG2, fg=self.GOLD_HI, font=("Segoe UI", 10, "underline"),
                                    cursor="hand2")
        self.prep_change.grid(row=0, column=3, sticky="nswe", ipadx=S(9))
        self.prep_change.bind("<Button-1>", lambda _e: self._prep_change_game())
        self.prep_change.grid_remove()
        # Avancado (fechado): os botoes de antes (refazer um passo so) + barra antiga + log completo
        self.adv_btn = ttk.Button(f, text=t("▸ Avançado: mostrar detalhes"), style="Ghost.TButton", command=self.toggle_prep_adv)
        self.adv_btn.grid(row=6, column=0, sticky="w", padx=6, pady=(6, 2))
        adv = self.prep_adv = ttk.Frame(f)
        adv.grid(row=7, column=0, sticky="nsew", padx=0, pady=0)
        adv.columnconfigure(0, weight=1)
        # T-666 (item 12): sem numeros (chocavam com as etapas 1-5 da lista) e sem jargao (ELF, decriptar, exe);
        # 4 por linha para o log nao ficar cortado na janela padrao
        ttk.Label(adv, text=t("Reparar (só se pedirem): cada botão refaz uma parte só."), style="Muted.TLabel").grid(
            row=0, column=0, sticky="w", padx=8, pady=(2, 0))
        # T-703: as 4 colunas dividem a largura da pagina por igual (com largura fixa a 4a passava da borda)
        bar = ttk.Frame(adv); bar.grid(row=1, column=0, sticky="we", padx=3, pady=(0, 4))
        for col in range(4):
            bar.columnconfigure(col, weight=1, uniform="reparar")
        for txt, fn in ((t("Conferir o jogo"), self.do_check_game), (t("Reler o jogo"), self.do_check_elf),
                        (t("Conferir os programas"), self.do_check_tools), (t("Instalar o que falta"), self.do_install_missing),
                        (t("Montar de novo"), self.do_pipeline), (t("Conferir o jogo montado"), self.do_check_exe),
                        (t("Escolher a 01.30"), self.do_check_update), (t("Reler a 01.30"), self.do_check_elf112),
                        (t("Adicionar DLC"), self.do_add_dlc), (t("Ajuda: decriptar com o RPCS3"), lambda: self.log(core.DECRYPT_GUIDE))):
            ttk.Button(bar, text=txt, command=fn, style="Tool.TButton").grid(
                row=len(bar.grid_slaves()) // 4, column=len(bar.grid_slaves()) % 4, padx=3, pady=2, sticky="we")
        self.prog = ttk.Progressbar(adv, mode="determinate", maximum=6)
        self.prog.grid(row=2, column=0, sticky="we", padx=6)
        self.out = tk.Text(adv, height=12, wrap="word", state="disabled", font=("Consolas", 9), bg=self.BG2, fg=self.FG,
                           insertbackground=self.FG, relief="flat", highlightthickness=0, padx=8, pady=6)
        self.out.grid(row=3, column=0, sticky="nsew", padx=6, pady=(4, 2))
        adv.rowconfigure(3, weight=1, minsize=S(90))
        f.rowconfigure(7, weight=1)
        adv.grid_remove()
        self._prep_busy = False
        self._prep_sim = set()          # --simular: etapas que o modo simulado da por feitas (nada roda de verdade)
        self._prep_rpcs3 = None         # pastas do RPCS3 achadas (1 varredura por vez que o launcher abre)
        self._prep_asked = None         # ultima pergunta feita (para dizer "ainda nao achei" na 2a vez)
        # a pasta do jogo numa str comum: as etapas rodam fora da thread do Tk (StringVar.get la quebra antes do mainloop)
        self._game = self.game_var.get()
        self.game_var.trace_add("write", lambda *_: setattr(self, "_game", self.game_var.get()))
        self.log(t("Nada é baixado nem instalado sem você confirmar."))
        self.bg(lambda: self.ui(self.prep_show, self.prep_plan()))

    def ui(self, fn, *a):
        """Roda fn(*a) na thread da janela (as etapas rodam em segundo plano)."""
        self.log_q.put(("ui", lambda: fn(*a)))

    def toggle_prep_adv(self):
        if self.prep_adv.winfo_ismapped():
            self.prep_adv.grid_remove()
            self.adv_btn.configure(text=t("▸ Avançado: mostrar detalhes"))
        else:
            self.prep_adv.grid()
            self.adv_btn.configure(text=t("▾ Avançado: esconder detalhes"))

    def prep_plan(self):
        # T-530: o menu da Home (draw_menu -> dlc_ready) chama isto antes do build_prep criar _game e _prep_sim
        # T-624: game_var.get() so quando _game nao existe; como argumento de .get() ele rodava sempre, e chamado da thread de
        # fundo (bg -> prep_plan) o Tk dava "main thread is not in main loop"
        game = self.__dict__["_game"] if "_game" in self.__dict__ else self.game_var.get()
        st = dict(self.st, game_dir=game)
        sim = self.__dict__.get("_prep_sim", set())
        missing = [] if "programas" in sim else core.missing_tools(state=self.st)   # T-569: 1.12 sem CMake
        tools_plan = core.install_plan(missing, core.winget_path()) if missing else []
        steps = prep.plan(st, missing=missing, tools_plan=tools_plan)
        for s in steps:
            if s["id"] in sim and s["estado"] != "pulado":
                s["estado"] = "feito"
        return steps

    @staticmethod
    def _size(gb):
        """'1,1 GB' ou, abaixo de 1 GB, '350 MB' (o servidor falso do --simular tem pacotes de poucos KB)."""
        return f"{Launcher._num(gb)} GB" if gb >= 0.95 else f"{max(1, round(gb * 1024))} MB"

    @staticmethod
    def _num(x):
        s = f"{x:.1f}".rstrip("0").rstrip(".")
        return s.replace(".", ",") if i18n.lang() == "pt" else s

    def _sony_possible(self):
        """T-182: so existe baixar da Sony se a referencia.json traz os pacotes. Sem pacotes, nunca promete nem tenta baixar.
        T-252 (02/12): o LBP1 traz os 2 da lista oficial (update_pkgs_digital: 01.28 + 01.30), entao a pasta do jogo
        digital sem a 01.30 ganha a oferta de baixar no PREPARAR."""
        if self.simular:                                  # o servidor falso do --simular tem os seus proprios pacotes
            return True
        try:
            ref = self._sony_ref()
            return any(isinstance(p, dict) for p in ref.get("update_pkgs", []))
        except (OSError, ValueError, AttributeError, TypeError):
            return False

    def _sony_gb(self):
        """Tamanho da atualizacao da Sony (referencia.json; LBP1: 01.28 + 01.30, ~83 MB). 0 = nao sei.
        T-252: os pinos do codigo do jogo escolhido (core.sony_ref_for), os mesmos que o download confere."""
        try:
            ref = core.sony_ref_for(self._upd_title())
            pk = [p for p in ref.get("update_pkgs", []) if isinstance(p, dict)]
            if ref.get("update_cumulativo") and pk:
                pk = pk[-1:]
            return sum(int(p.get("size") or 0) for p in pk) / 2 ** 30
        except (OSError, ValueError, AttributeError):
            return 0

    @staticmethod
    def _build_estimate(steps):
        """(segundos, GB) da montagem: a MESMA conta na lista e na confirmacao. Com a 1.12 ainda por vir, ela entra no lugar
        do 1.00 (T-558: com o update o preparo monta so a 1.12)."""
        mont = next(s for s in steps if s["id"] == "montar")
        upd = next(s for s in steps if s["id"] == "update")
        secs, gb = mont.get("segundos", 0), mont.get("gb", 0)
        if upd["estado"] == "pergunta" and "112" not in mont.get("versoes", ()):
            secs, gb = prep.segundos_montar(["112"], None, mont.get("jobs")), prep.GB_112   # T-260: com o -j (VM: 9 x 34 min)
        return secs, gb

    def _medido_onde(self, mont=None):
        onde = (t("(estimado pelo tempo deste PC na última montagem)") if self.st.get("montar_segundos_medido")   # T-260: e estimativa
                else t("(estimado pelo PC de referência)"))
        if mont and mont.get("poucos_jobs"):                # T-260: pouca memoria livre agora: compila menos arquivos por vez
            onde += " " + t("(pouca memória livre agora: compila {n} arquivo(s) por vez, demora mais)").format(n=mont["jobs"])
        return onde

    def _step_detail(self, s, steps=None):
        e = s["estado"]
        if s["id"] == "jogo" and s.get("pasta"):
            return t("achei: {pasta}").format(pasta=Path(s["pasta"]).name or s["pasta"])   # o caminho todo fica no Inicio
        if e == "feito":
            return t("pronto")
        if e == "pulado":
            return t("pulado (o jogo fica sem o update)")
        if s["id"] == "jogo":
            return t("vou procurar; se não achar, pergunto onde está")
        if s["id"] == "update":
            if e == "auto":
                return t("já achei a sua")
            gb = self._sony_gb()
            if not self._sony_possible():                # T-182: LBP1 nao baixa: a 01.30 vem da pasta do jogo da pessoa
                return t("preciso da pasta do seu jogo")
            return t("baixo da Sony (~{gb} GB)").format(gb=self._num(gb)) if gb else t("baixo da Sony")
        if s["id"] == "programas":
            return t("faltam {n} (~{gb} GB, vai perguntar antes)").format(n=len(s["faltam"]), gb=self._num(s["gb"]))
        if s["id"] == "montar":
            secs, gb = self._build_estimate(steps) if steps else (s["segundos"], s["gb"])
            if s.get("caso") == "rapido":                                    # T-735 (P4): pela contagem do que mudou
                return t("montar de novo só o que mudou: {min}").format(min=prep.minutes(secs))
            if s.get("caso") == "longo":
                return t("montar de novo o jogo inteiro (o código do jogo mudou): {min}").format(min=prep.minutes(secs))
            if s.get("motor_novo"):                                          # T-236: montar de novo nao tem medida
                return t("o botão faz sozinho")
            txt = t("só a montagem: {min} e ~{gb} GB").format(min=prep.minutes(secs), gb=self._num(gb))
            return txt + " " + self._medido_onde(s)
        return t("o botão faz sozinho") if e == "auto" else t("vai perguntar")

    def prep_show(self, steps, running=False):
        """Atualiza a frase de cima, o botao e a lista das 5 etapas."""
        colors = {"feito": self.OK_C, "pulado": self.MUTED, "auto": self.GOLD_HI, "pergunta": self.GOLD_HI}
        nxt = prep.next_step(steps)
        for i, (s, (mark, lbl, det)) in enumerate(zip(steps, self.prep_rows)):
            active = bool(nxt and s["id"] == nxt["id"])
            bg = self.HOVER_C if active else (self.ROW_A if i % 2 == 0 else self.ROW_B)
            mark.configure(bg=bg)
            lbl.configure(bg=bg, fg=self.SEL_FG if active else self.FG)
            det.configure(bg=bg, fg=(self.SEL_FG if identidade.TEMA_ATIVO else self.FG) if active else self.MUTED)
            if i == 0:
                self.prep_change.configure(bg=bg)
            sym = {"feito": "✓", "pulado": "–"}.get(s["estado"], "●" if nxt and s["id"] == nxt["id"] else "○")
            mark.configure(text=sym, fg=(self.SEL_FG if identidade.TEMA_ATIVO and sym == "●" else colors[s["estado"]]) if sym != "○" else self.MUTED)
            det.configure(text=self._step_detail(s, steps))
        if steps and steps[0].get("pasta") and not running:
            self.prep_change.grid()
        else:
            self.prep_change.grid_remove()
        # T-537: com a 1.12 instalada o botao aparece ao lado do PREPARAR O JOGO e do JOGAR (depois da DLC vem o PREPARAR)
        if not running and self.dlc_ready(steps):
            self.prep_dlc.pack(side="left", padx=(12, 0))
        else:
            self.prep_dlc.pack_forget()
        if running:
            self.prep_head.configure(text=t("Preparando... pode deixar o launcher aberto e esperar; ele avisa se precisar de você."), fg=self.FG)
            return
        if nxt is None:
            self.prep_head.configure(text=t("Pronto para jogar ✓"), fg=self.OK_C)
            self.prep_btn.configure(text=t("JOGAR"), command=self.prep_play, state="normal")
            self.prep_opt.pack_forget()
            return
        # T-666 (item 2): da para jogar a 1.00 e so a 1.12 falta -> a aba nao pode dizer "PREPARAR O JOGO" (o Inicio
        # ja deixa jogar); diz que esta pronto e que a 1.12 e opcional
        if (nxt["id"] == "update" and core.play_command(state=dict(self.st))[0]
                and all(s["estado"] in ("feito", "pulado") for s in steps if s["id"] != "update")):
            self.prep_head.configure(text=t("Pronto para jogar (versão 01.30)."), fg=self.OK_C)
            self.prep_btn.configure(text=t("JOGAR"), command=self.prep_play, state="normal")
            self.prep_opt.configure(text=t("Escolher a 01.30"), command=self._redo_update)
            self.prep_opt.pack(side="left", padx=(12, 0))
            return
        self.prep_opt.pack_forget()
        # T-529: so a frase; tempos e tamanhos ficam na lista e na confirmacao (uma conta so, sem numeros diferentes)
        txt = t("Vou preparar o jogo com a SUA cópia. Só na primeira vez: eu faço tudo em ordem e só paro se precisar de você.")   # T-936 (L5)
        btn = t("PREPARAR O JOGO")
        novo = next((s for s in steps if s["id"] == "montar" and s.get("motor_novo") and s["estado"] == "auto"), None)
        if novo:                                                             # T-666 (item 16)
            btn = t("MONTAR DE NOVO")
            if novo.get("caso") == "rapido":                                 # T-735 (P4): o tempo pelo que mudou de verdade
                txt = t("Versão nova do port instalada: só o código do port mudou, a montagem recompila só o que mudou ({min}). Clique em MONTAR DE NOVO.").format(
                    min=prep.minutes(novo["segundos"]))
            elif novo.get("caso") == "longo":
                txt = t("Versão nova do port instalada: o código do jogo mudou, a montagem recompila o jogo inteiro ({min}). Clique em MONTAR DE NOVO.").format(
                    min=prep.minutes(novo["segundos"]))
            else:
                txt = t("Versão nova do port instalada: o jogo é montado de novo uma vez. Clique em MONTAR DE NOVO.")
        self.prep_head.configure(text=txt, fg=self.FG)
        self.prep_btn.configure(text=btn, command=self.prep_all, state="normal")

    def prep_play(self):
        self.show_home()
        self.play_solo()

    def dlc_ready(self, steps=None):
        """T-529: o botao Adicionar DLC so aparece com a atualizacao 1.12 instalada e com a logica da T-513 no launcher."""
        if not identidade.RECURSOS["dlc"] or not callable(getattr(self, "do_add_dlc", None)):
            return False                                     # T-182: sem prova de DLC do LBP, o botao fica escondido
        steps = steps if steps is not None else self.prep_plan()
        return any(s["id"] == "update" and s["estado"] == "feito" for s in steps)

    def add_dlc(self):
        fn = getattr(self, "do_add_dlc", None)
        if callable(fn):
            fn()

    def _prep_change_game(self):
        """'trocar' ao lado da pasta achada: escolhe outra e confere de novo no PREPARAR."""
        if self._prep_busy:
            return
        d = core.normalize_game_dir(filedialog.askdirectory(title=t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)")))   # T-677
        if d:
            self.st.pop("jogo_ok", None)
            self._set_game(d)
            self.after(100, lambda: self.prep_show(self.prep_plan()))

    # --- T-529 (item 12): UMA confirmacao com tudo (atualizacao + programas + montagem + espaco livre)
    def _confirm_lines(self, steps):
        """(texto, precisa_confirmar). Consulta o tamanho da atualizacao na Sony (poucos KB) quando ela vai ser baixada."""
        upd = next(s for s in steps if s["id"] == "update")
        progs = next(s for s in steps if s["id"] == "programas")
        mont = next(s for s in steps if s["id"] == "montar")
        lines, n = [], 0
        need = {"sys": 0.0, "port": 0.0, "sony": 0.0}       # GB por disco: programas (sistema), montar (port), atualizacao (pasta do usuario)
        self._sony_chain = None
        add112 = False
        if upd["estado"] == "pergunta" and not upd.get("pasta") and self._sony_possible():
            try:
                self.log(t("Consultando a versão 01.30 no servidor da Sony..."))
                chain, total, _v = sony_update.plan(opener=self._sony_opener(), log=self.log, ref=self._sony_ref(),
                                                    title=self._sony_title())
                self._sony_chain = chain
                gb = total / 2 ** 30
                n += 1
                lines.append(t("{n}. Baixar a versão 01.30 do servidor oficial da Sony: {tam} (versão mais nova do jogo)").format(
                    n=n, tam=self._size(gb)))
                need["sony"] += 2 * gb + 0.25
                add112 = True
            except Exception as e:                       # sem internet agora: a etapa explica depois e oferece as saidas
                self.log(f"Sony: {type(e).__name__}: {e}")
                n += 1
                lines.append(t("{n}. Versão 01.30: não consegui falar com o servidor da Sony agora; pergunto de novo nessa etapa.").format(n=n))
        if progs["estado"] == "pergunta" and progs.get("faltam"):
            n += 1
            names = ", ".join(p.split(" (")[0] for p in (progs.get("nomes") or progs["faltam"]))
            # T-586: ~gb = espaco livre que a instalacao precisa (o download do LLVM passa pelo disco); com as pecas
            # portateis nao e' "via winget" nem o VS Build Tools inteiro
            lines.append(t("{n}. Instalar {k} programa(s) para montar ({nomes}): precisa de ~{gb} GB livres durante a instalação. O Windows pode pedir sua permissão; instalar aceita a licença de cada um (só fontes oficiais).").format(
                n=n, k=len(progs["faltam"]), nomes=names, gb=self._num(progs["gb"])))
            note = core.vs_note() if any(p.startswith("Visual Studio") for p in progs["faltam"]) else None
            if note:
                lines.append("    " + t(note[0]).format(**note[1]))
            need["sys"] += progs["gb"]
        ask = bool(lines)
        secs, gbm = self._build_estimate(steps)              # a mesma conta da lista (item 2 do coordenador)
        if mont["estado"] == "auto" or (add112 and secs):
            n += 1
            # T-236: so tempo medido (a faixa "de X a 3X min" era chute)
            lines.append(t("{n}. Montar o jogo: {min} {onde} (~{gb} GB).").format(
                n=n, min=prep.minutes(secs), onde=self._medido_onde(mont), gb=self._num(gbm))
                if not mont.get("motor_novo") else t("{n}. Montar o jogo de novo.").format(n=n))
            need["port"] += gbm
        lines += self._space_lines(need)
        if mont["estado"] != "feito":                     # T-262: OneDrive prende arquivos no meio da montagem
            _r, avisos = core.pasta_do_port()
            for a in avisos:
                lines.append("⚠ " + t(core.AVISO_ONEDRIVE).format(pasta=core.ROOT))
                ask = True
        return t("Vou fazer isto, nesta ordem:") + "\n" + "\n".join(lines), ask

    @staticmethod
    def _space_lines(need, disk_usage=None):
        """Espaco livre por disco (o do sistema, o do port e o da pasta do usuario podem ser o mesmo: soma)."""
        disk_usage = disk_usage or shutil.disk_usage
        where = {"sys": os.environ.get("SystemDrive", "C:") + "\\", "port": str(core.ROOT), "sony": str(sony_update.default_root())}
        per = {}
        for k, gb in need.items():
            if gb <= 0:
                continue
            drive = (os.path.splitdrive(os.path.abspath(where[k]))[0] or where[k]).upper() + "\\"
            per[drive] = per.get(drive, 0.0) + gb
        out = []
        for drive, gb in per.items():
            try:
                free = disk_usage(drive).free / 1e9
            except OSError:
                continue
            mark = "  ✓" if free >= gb else "  ⚠ " + t("libere espaço antes")
            out.append(t("Disco {disco} com {livre} GB livres (precisa de ~{precisa} GB)").format(
                disco=drive.rstrip("\\"), livre=Launcher._num(free), precisa=Launcher._num(gb)) + mark)
        return out

    def _find_update_quiet(self):
        """Atalho 'ja tenho': a 1.12 ja instalada no RPCS3 entra sem perguntar. True = achou (o plano muda)."""
        if self.st.get("update_dir") or self.st.get("update_perguntado") or self.st.get("update_pulado"):
            return False
        if self._is_digital():
            # T-878: a 1.12 digital vai DENTRO da pasta do jogo (PS3/RPCS3); a do disco no RPCS3 não serve a ela
            g = getattr(self, "_game", "") or self.st.get("game_dir")
            if not core.digital_has_112(g):
                return False
            self.log(t("  A pasta do jogo digital já tem a versão 01.30."))
            self.st["update_dir"] = str(g)
            core.save_state(self.st)
            return True
        found = prep.find_update(self.rpcs3_dirs())
        if not found:
            return False
        ok, lines = core.check_update(found)
        for ln in lines:
            self.log("  " + ln)
        if ok:
            self.log(t("  Achei a versão 01.30 em {pasta}").format(pasta=found))
            self.st["update_dir"] = str(found)
            core.save_state(self.st)
        return ok

    def _prep_confirm(self, steps):
        if self._find_update_quiet():
            steps = self.prep_plan()
        mont = next((s for s in steps if s["id"] == "montar"), {})
        recusa, _a = core.pasta_do_port()
        if recusa and mont.get("estado") != "feito":       # T-263: raiz longa: o build passaria do limite do Windows
            self.ui(self.prep_stage.configure, {"text": t("Antes de começar")})
            self.ask("confirmar", t(core.RECUSA_LONGA).format(n=len(str(core.ROOT)), max=core.RAIZ_MAX),
                     [(t("Agora não"), self.prep_stop)])
            return False
        text, ask = self._confirm_lines(steps)
        self.ui(self.prep_stage.configure, {"text": t("Antes de começar")})
        if not ask:                                       # so falta montar (ex. depois de atualizar o kit): nao pergunta
            self._prep_confirmed = True
            return True

        def go():
            self._prep_confirmed = True
            self.prep_all()
        self.ask("confirmar", text, [(t("COMEÇAR"), go), (t("Agora não"), self.prep_stop)])
        return False

    # --- a sequencia
    def prep_all(self):
        if self._prep_busy:
            return
        if self.refuse_if_busy(t("PREPARAR O JOGO")):      # T-671
            return
        self._prep_busy = True
        self.prep_ask.grid_remove()
        self.prep_list.grid()
        self.prep_btn.configure(state="disabled")
        self.prep_bar.grid()
        self.bg(self._prep_run)

    def _prep_run(self):
        ok = False
        es = self.__dict__.get("_early_shc")
        if es is not None and es.done.is_set():
            del self._early_shc                                             # T-570: um Preparar novo pode rodar de novo
        tp = self._tempos()
        medindo = False
        self._plog = diag.PrepLog(core.logs_dir())                         # T-668/T-660: o log INTEIRO (o Avancado guarda 3000 linhas)
        try:
            last = None
            while True:
                steps = self.prep_plan()
                nxt = prep.next_step(steps)
                if nxt is None:
                    self._wait_early_shaders()                              # T-570: o Jogar acha os shaders prontos
                    ok = True
                    break
                if nxt["id"] == last and nxt["estado"] == "auto":            # a etapa rodou e nao ficou pronta: nao repete
                    self.ui(self.prep_error, t("A etapa '{nome}' não terminou.").format(nome=t(self.PREP_NAMES[prep.STEPS.index(last)])), "")
                    return
                if nxt["id"] in ("update", "programas", "montar") and not getattr(self, "_prep_confirmed", False):
                    if not self._prep_confirm(steps):                       # T-529: uma confirmacao so, antes do que pesa
                        return
                    continue                                                # a 1.12 pode ter sido achada: planeja de novo
                self._start_parallel(steps)                                 # T-568: programas instalando junto
                self._start_early_shaders()                                 # T-570: shaders junto, desde o ELF 1.12
                if nxt["id"] == "programas" and self.__dict__.get("_par"):
                    m = next((s for s in steps if s["id"] == "montar" and s["estado"] == "auto"), None)
                    if m is None or nxt["id"] == last:
                        if not self._wait_programas():                      # nada a adiantar: espera os programas
                            return
                        last = None
                        continue
                    nxt = m                                                 # gera o codigo agora; compila quando chegar
                last = nxt["id"]
                n = prep.STEPS.index(nxt["id"])
                self.ui(self.prep_show, steps, True)
                self.ui(self.prep_progress, n, 0, t("Etapa {n} de {m}: {nome}...").format(
                    n=n + 1, m=len(prep.STEPS), nome=self._low(t(self.PREP_NAMES[n]))))
                if not medindo:                                             # T-575: so a partir da 1a etapa que roda
                    medindo = True
                    tp.comeco("Preparar" + (" (--simular)" if self.simular else ""))
                tp.abre("etapa " + nxt["id"])
                seguiu = getattr(self, "_prep_" + nxt["id"])(nxt)
                tp.fecha("etapa " + nxt["id"], ok=bool(seguiu))
                if not seguiu:
                    return                                                  # parou numa pergunta ou num erro
        except Exception as e:                                              # nada de janela travada: vira erro com detalhes
            import traceback
            self.ui(self.prep_error, t("Algo deu errado."), f"{e}\n{traceback.format_exc()}")
        finally:
            self._prep_busy = False
            pl, self._plog = self.__dict__.get("_plog"), None
            if pl is not None:
                pl.close()
            if medindo:
                tp.fim(ok)
            if ok:
                self.ui(self.prep_finish)

    def _tempos(self):
        """T-575: o registro de tempos do preparo (um por launcher aberto)."""
        tp = self.__dict__.get("_tp")
        if tp is None:
            tp = self._tp = prep_tempos.Tempos(core.logs_dir() / prep_tempos.ARQUIVO)
        return tp

    @staticmethod
    def _low(name):
        """'EBOOT decriptado' fica; 'Pasta do jogo' vira 'pasta do jogo' (so a 1a letra, e so se a 2a for minuscula)."""
        return name[0].lower() + name[1:] if len(name) > 1 and name[1].islower() else name

    def prep_progress(self, n, frac, text):
        self.prep_bar["value"] = 100 * (n + max(0.0, min(1.0, frac))) / len(prep.STEPS)
        par = self.__dict__.get("_par")
        if par and not par["done"].is_set() and par["status"] and not text.startswith(par["status"]):
            text += "\n" + t("Ao mesmo tempo: {o_que}").format(o_que=par["status"])   # T-568
        es = self.__dict__.get("_early_shc")
        if es is not None and not es.done.is_set() and not text.startswith(t("Terminando os shaders: {n} de {m}...").split("{")[0]):
            text += "\n" + t("Ao mesmo tempo: {o_que}").format(o_que=es.status())       # T-570
        self.prep_stage.configure(text=text)

    def prep_finish(self):
        self.prep_bar["value"] = 100
        self.prep_stage.configure(text="")
        self.prep_bar.grid_remove()
        self.prep_show(self.prep_plan())
        self.refresh_status()
        self.auto_shortcut_later()                                          # T-904: o atalho so quando os shaders acabarem

    def auto_shortcut_later(self):
        """T-904 (24/11): cria o atalho 'Jogar LittleBigPlanet' sozinho, uma vez, quando o jogo esta preparado E os shaders
        terminaram por completo (core.direct_play_ready). Se a ferramenta de shaders do Preparar ainda roda em segundo
        plano (T-583: o Preparar acaba no tier1), espera ela terminar. Tudo fora da janela; nunca pergunta nada."""
        if (self.st.get(core.PLAY_SHORTCUT_STATE) or self.__dict__.get("_shortcut_busy") or self.simular
                or core.is_dev(core.ROOT)):                                 # PC de desenvolvimento: nada (como a T-632)
            return
        self._shortcut_busy = True
        icon, lang, es = self.make_icon(), i18n.lang(), self.__dict__.get("_early_shc")
        st = dict(self.st)

        def run():
            made = []
            try:
                if es is not None:
                    es.done.wait()
                made = core.auto_play_shortcut(state=st, lang=lang, icon=icon)
            except Exception as e:                                          # nunca derruba o launcher
                self.log(f"  [atalho] {type(e).__name__}: {e}")
            self.ui(self._shortcut_done, made)
        self.bg(run)

    def _shortcut_done(self, made):
        self._shortcut_busy = False
        if not made:
            return
        self.st[core.PLAY_SHORTCUT_STATE] = made
        try:
            core.save_state(self.st)
        except OSError:
            pass
        msg = t("Atalho '{nome}' criado na área de trabalho e na pasta do port: abre o jogo direto.").format(nome=core.GAME_SHORTCUT["pt" if i18n.lang() == "pt" else "en"])
        self.log(msg)
        stage = self.__dict__.get("prep_stage")
        if stage is not None and not self._prep_busy:                       # aparece na pagina Preparar (sem janela)
            try:
                stage.configure(text="✔ " + msg)
            except tk.TclError:
                pass

    def prep_stop(self):
        """Parou (pergunta/erro): volta o botao, mantem a barra onde estava."""
        self.prep_btn.configure(state="normal")
        self.prep_show(self.prep_plan())

    def prep_question(self, step, msg, buttons):
        """Caixa com 1 pergunta e 1-2 botoes [(texto, funcao)]; o 1o e' o dourado."""
        if self._prep_asked == step and step in ("jogo", "decriptar", "update_elf"):
            msg = t("Ainda não achei. ") + msg
        self._prep_asked = step
        self.ask_msg.configure(text=msg)
        for w in self.ask_btns.winfo_children():
            w.destroy()
        for i, (txt, fn) in enumerate(buttons):
            ttk.Button(self.ask_btns, text=txt, style="CardGold.TButton" if i == 0 else "Card.TButton",
                       command=lambda fn=fn: (self.prep_ask.grid_remove(), self.prep_list.grid(), fn())).pack(side="left", padx=(0, 8))
        self.prep_ask.grid()
        self.prep_list.grid_remove()                                        # a pergunta e' o foco; a lista volta ao seguir
        self.prep_stage.configure(text=self.prep_stage.cget("text").rstrip(".") + " — " + t("esperando você"))
        self.prep_stop()
        self.prep_btn.configure(state="disabled")   # T-666 (item 9): a pergunta e' o foco; nada de 2 botoes dourados

    def prep_error(self, msg, details, extra=None, first=None):
        """Erro: 1 frase simples + Tentar de novo / Copiar detalhes (o detalhe tecnico vai para o log do Avancado).
        first: (texto, funcao) no lugar do Tentar de novo quando repetir nao resolve (T-666: pasta errada -> Escolher a pasta)."""
        if details:
            self.log("  " + details.strip())
        # T-668 (absorve a T-660): as LINHAS DE ERRO do log inteiro do PREPARAR, nao o fim cru (11 mil avisos sem a causa)
        try:
            anon = diag.Anon(core.ROOT, dict(self.st), secrets=diag.secrets_from(self.vals))
        except Exception:
            anon = None
        self._prep_details = diag.copy_details(msg, details, core.logs_dir() / diag.PREP_LOG,
                                               self.out.get("end-60l", "end").splitlines(), anon)
        self._prep_asked = None
        self.prep_question("erro", "⚠ " + msg, [first or (t("Tentar de novo"), self.prep_all), (t("Copiar detalhes"), self.prep_copy)]
                           + list(extra or []) + [(t("Relatar problema"), lambda: self.report_problem(msg))])
        self.prep_ask.configure(highlightbackground=K("#ff6b6b"))

    # ------------------------------------------------------------ Relatar problema (T-668)
    def report_problem(self, problem=""):
        """Monta o pacote .zip na Area de Trabalho (thread: o Defender leva alguns segundos) e mostra o que fazer com ele."""
        if self.__dict__.get("_report_busy"):
            return
        self._report_busy = True
        btn = self.__dict__.get("home_report_btn")
        if btn is not None:
            btn.configure(text="⚑  " + t("Montando o pacote de diagnóstico..."), state="disabled")
        st = dict(self.st)

        def run():
            try:
                zp, summ = diag.build_bundle(core.ROOT, st, problem=problem)
                self.ui(self._report_done, zp, summ, problem)
            except Exception as e:                                           # nada de janela travada
                self.ui(messagebox.showerror, t("Relatar problema"),
                        t("Não consegui montar o pacote: {motivo}").format(motivo=f"{type(e).__name__}: {e}"))
            finally:
                self._report_busy = False
                if btn is not None:
                    self.ui(lambda: btn.configure(text="⚑  " + t("Relatar problema"), state="normal"))
        self.bg(run)

    def _report_done(self, zp, summ, problem):
        old = self.__dict__.get("report_dialog")
        if old is not None and old.winfo_exists():
            old.destroy()
        d = self.report_dialog = tk.Toplevel(self)
        core.apply_window_icon(d)
        d.title(t("Relatar problema"))
        d.configure(bg=self.BG)
        d.transient(self)
        d.resizable(False, False)
        pad, wrap = S(22), S(560)
        tk.Label(d, text=t("Pacote de diagnóstico pronto"), font=(identidade.F_TITULO, 16), bg=self.BG,
                 fg=self.GOLD).pack(anchor="w", padx=pad, pady=(S(18), S(4)))
        tk.Label(d, text=t("Criei este arquivo na sua Área de Trabalho:"), font=("Segoe UI", 11), bg=self.BG,
                 fg=self.FG).pack(anchor="w", padx=pad)
        tk.Label(d, text=zp.name, font=("Consolas", 11), bg=self.BG2, fg=self.GOLD_HI, padx=S(12), pady=S(6),
                 anchor="w").pack(fill="x", padx=pad, pady=(S(6), S(10)))
        tk.Label(d, text=t("Ele tem só: a versão do kit, o seu PC (Windows, processador, memória, placa de vídeo, espaço "
                           "livre, antivírus), o que existe ou falta nas pastas do port e os logs do launcher e do jogo. Seu "
                           "nome de usuário, o nome do PC, as pastas, os IPs, o apelido e a sala do online e qualquer ticket ou "
                           "chave foram trocados por marcadores. Nenhum arquivo "
                           "do jogo vai junto."), justify="left", wraplength=wrap, font=("Segoe UI", 10), bg=self.BG,
                 fg=self.MUTED).pack(anchor="w", padx=pad)
        _ajuda = ("Nada foi enviado. Para pedir ajuda: clique em Abrir o GitHub, confira o texto, ARRASTE o arquivo "
                  ".zip para a página e clique em Submit.") if updater.has_repo() else \
                 "Nada foi enviado. Para pedir ajuda, mande este arquivo .zip a quem lhe passou o port."
        tk.Label(d, text=t(_ajuda), justify="left", wraplength=wrap,
                 font=("Segoe UI Semibold", 10), bg=self.BG, fg=self.FG).pack(anchor="w", padx=pad, pady=(S(10), S(12)))
        row = tk.Frame(d, bg=self.BG)
        row.pack(fill="x", padx=pad, pady=(0, S(18)))

        def github():
            try:
                repo = updater.repository()
            except Exception:              # LBP v0.1 (T-161): sem repositorio, so mostra o .zip para mandar a quem enviou o pacote
                show()
                return
            import webbrowser
            webbrowser.open(diag.issue_url(repo, summ, problem, updater.installed_version()))

        def show():
            subprocess.Popen(["explorer", "/select,", str(zp)])
        if updater.has_repo():
            ttk.Button(row, text=t("Abrir o GitHub"), style="Gold.TButton", command=github).pack(side="right")
            ttk.Button(row, text=t("Mostrar o arquivo"), command=show).pack(side="right", padx=S(8))
        else:                                       # T-182: sem repositorio do LBP so mostra o arquivo
            ttk.Button(row, text=t("Mostrar o arquivo"), style="Gold.TButton", command=show).pack(side="right", padx=S(8))
        ttk.Button(row, text=t("Fechar"), command=d.destroy).pack(side="right")
        d.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - d.winfo_width()) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - d.winfo_height()) // 3)
        d.geometry(f"+{x}+{y}")
        d.lift()

    def prep_copy(self):
        self.clipboard_clear()
        self.clipboard_append(getattr(self, "_prep_details", ""))
        self.prep_stage.configure(text=t("Detalhes copiados. Cole no relato (botão Relatar problema)."))
        self.prep_ask.grid()                                                # a caixa continua (ainda falta tentar de novo)

    def ask(self, step, msg, buttons):
        self.ui(lambda: (self.prep_ask.configure(highlightbackground=self.GOLD), self.prep_question(step, msg, buttons)))
        return False

    def fail(self, msg, lines, extra=None, first=None):
        # o prep_error ja poe as linhas no log (antes elas saiam 2 vezes: T-562)
        self.ui(self.prep_error, msg, "\n".join(lines), extra, first)
        return False

    def rpcs3_dirs(self):
        if self._prep_rpcs3 is None:
            self._prep_rpcs3 = prep.find_rpcs3()
        return self._prep_rpcs3

    def _set_game(self, d):
        self._game = d
        if str(d) != str(self.st.get("game_dir")):        # T-877: escolheu outra pasta: a ISO montada deixa de ser o jogo
            self.st.pop("game_iso", None)
        self.st["game_dir"] = d
        core.save_state(self.st)
        self.ui(lambda: (self.game_var.set(d), self.save_all()))           # como o 'Escolher...' do Início

    def pick_and_continue(self, title, apply, kind="dir"):
        """Dialogo (na thread da janela) e segue o PREPARAR O JOGO com o que foi escolhido."""
        p = filedialog.askdirectory(title=title) if kind == "dir" else filedialog.askopenfilename(
            title=title, filetypes=[("ELF", "*.elf"), (t("Todos"), "*.*")])
        if p:
            apply(p)
            self.prep_all()
        else:
            self.prep_ask.grid()                                            # cancelou: a pergunta continua na tela

    # --- as 5 etapas (rodam em segundo plano; devolvem True = pode seguir, False = parou numa pergunta/erro)
    def _prep_jogo(self, s):
        if not s["pasta"]:
            self.log(t("Procurando a pasta do jogo (RPCS3 e pastas comuns)..."))
            g = self._search_game()
            if not g:
                return self.ask("jogo", t("Não achei a pasta do jogo neste PC. Onde está a pasta do jogo digital (NPUA80472, a que tem USRDIR dentro)?"),
                                [(t("Escolher a pasta"), lambda: self.pick_and_continue(t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)"),
                                                                                      lambda d: self._set_game(d)))])
            self._set_game(str(g))
            self.log(t("  Achei o jogo em {pasta}").format(pasta=g))
            game = str(g)
        else:
            game = s["pasta"]
        self.log(t("Conferindo o jogo (lê o EBOOT.BIN, pode levar alguns segundos)..."))
        ok, lines = core.check_game(game)
        for ln in lines:
            self.log("  " + ln)
        if not ok and core.is_digital_dir(game):
            # T-878: a pasta digital e o jogo certo; o que falhou foi a licenca ou o EBOOT (as linhas dizem qual)
            return self.fail(t("A pasta do jogo digital não abriu com a sua licença:\n{pasta}\nEscolha a licença (.rap) da sua compra.").format(pasta=game),
                             lines, first=(t("Escolher o arquivo .rap"), lambda: self._pick_rap(game)),
                             extra=[(t("Tentar de novo"), self.prep_all)])
        if not ok:
            self._prep_forget_game()
            # T-666 (item 6): diz qual pasta foi lida e como e a certa; o botao principal escolhe outra (repetir nao resolve)
            return self.fail(t("Esta pasta não é o jogo digital (NPUA80472, versão 01.30):\n{pasta}\nEscolha a pasta NPUA80472 (a que tem USRDIR dentro).").format(pasta=game),
                             lines, first=(t("Escolher a pasta"), lambda: self.pick_and_continue(
                                 t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)"), lambda d: self._set_game(d))))
        self.st["jogo_ok"] = game
        self.st["game_dir"] = game
        core.save_state(self.st)
        return True

    def _prep_forget_game(self):
        self._game = ""
        self.ui(lambda: (self.game_var.set(""), self.save_all()))
        self.st.pop("game_dir", None)
        self.st.pop("jogo_ok", None)
        core.save_state(self.st)

    def _prep_decriptar(self, s):
        game = self._game
        own = core.eboot_bin_for(game)
        lines = []
        if own:                                          # T-437: sem RPCS3 e sem firmware
            self.log(t("Lendo o EBOOT.BIN do seu disco..."))
            ok, lines = core.decrypt_eboot(own)
            for ln in lines:
                self.log("  " + ln)
            if ok:
                return True
        if s.get("elf"):                                 # atalho 'ja tenho': um EBOOT.elf que ja estava ao lado do jogo
            self.log(t("Conferindo o EBOOT.elf que já estava ao lado do jogo..."))
            ok, more = core.check_and_copy_elf(s["elf"])
            for ln in more:
                self.log("  " + ln)
            if ok:
                return True
            lines += more
        # T-529: sem plano B no RPCS3 (Jogador1: nada que dependa dele). Erro curto + Copiar detalhes.
        return self.fail(t("Não consegui ler o EBOOT.BIN do seu disco. Clique em Tentar de novo; se repetir, clique em Relatar problema."),
                         lines or [t("A pasta do jogo não tem USRDIR/EBOOT.BIN.")])

    def _licenca_sozinha(self, game):
        """LBP1 (T-161): acha o .rap da pessoa perto do jogo (digital.find_rap), confere que ele abre o EBOOT e guarda em
        user/licenca. Devolve a chave RIF (so na memoria) ou None."""
        import digital
        import rap as rapmod
        try:
            f = digital.find_rap(game) if game else None
            if not f:
                return None
            r = digital.read_rap(f)
            ok, _rows, _st = digital.check(game, r)
            if not ok:
                return None
            digital.save_rap(r)
            self.log(t("  Achei a sua licença do jogo e guardei no port (só neste PC)."))
            return rapmod.rap_to_rif(r)
        except (OSError, digital.DigitalError):
            return None

    def _pick_rap(self, game=None):
        """Escolher o .rap: confere com o jogo antes de guardar; depois o PREPARAR continua."""
        import digital
        f = filedialog.askopenfilename(title=t("Sua licença do jogo (.rap)"), filetypes=[("RAP", "*.rap"), ("*", "*.*")])
        if not f:
            return
        game = game or self.st.get("update_dir") or self.st.get("game_dir")
        try:
            r = digital.read_rap(f)
            ok, rows, _st = digital.check(game, r)
        except (OSError, digital.DigitalError) as e:
            ok, rows = False, [(False, str(e), {})]
        if not ok:
            msg = "; ".join(text.format(**fl) for r_ok, text, fl in rows if not r_ok)
            messagebox.showerror(t("Licença"), t("Esta licença não abre o jogo: {motivo}").format(motivo=msg))
            return
        digital.save_rap(r)
        self.prep_all()

    UPDATE_PICK = "Pasta da versão 01.30 (NPUA80472, com USRDIR dentro)"

    def _pick_update(self):
        self.pick_and_continue(t(self.UPDATE_PICK), self._set_update)

    def _prep_update(self, s):
        upd = s.get("pasta")
        bad = getattr(self, "_update_bad", None)
        self._update_bad = None
        if bad:
            return self.ask("update", t("Essa pasta não é a versão 01.30 do jogo ({motivo}). Escolha a pasta certa.").format(
                motivo=bad[-1].replace("ERRO: ", "")),
                            [(t("Escolher pasta"), self._pick_update)] + self._skip_extra())
        if not upd:
            self._find_update_quiet()
            upd = self.st.get("update_dir")
        if not upd:
            chain = getattr(self, "_sony_chain", None)
            if chain:                                    # T-529: confirmado com o tamanho na tela -> baixa aqui mesmo
                ok = self._sony_download(chain)
                if not ok or self.simular:                # --simular: o PKG falso nao tem EBOOT de verdade
                    return ok
                # T-562: baixou e instalou; falta ler o EBOOT.BIN da 1.12 nesta mesma etapa (antes ela voltava True com
                # o ELF 1.12 ainda faltando, o plano via a etapa 'auto' de novo e a tela dizia "não terminou")
                upd = self.st.get("update_dir")
            elif not self._sony_possible():              # T-182: LBP1: a 01.30 esta na pasta do jogo digital, nao se baixa
                return self.ask("update", t("Não achei a versão 01.30 na pasta do seu jogo. Escolha a pasta do jogo digital (a que já tem a 01.30)."),
                                [(t("Já tenho a pasta"), self._pick_update)] + self._skip_extra())
            else:
                return self.ask("update", t("Não consegui falar com o servidor da Sony para baixar a versão 01.30. Confira a internet e clique em Tentar de novo."),
                                [(t("Tentar de novo"), self._sony_retry)] + self._skip_extra()
                                + [(t("Já tenho a pasta"), self._pick_update)])
        own = core.eboot_bin_for(upd, update=True)
        lines = []
        if own and self._is_digital():                   # T-878: o EBOOT da 1.12 digital só abre com a licença da pessoa
            rif = core.digital_rif()
            if rif is None:
                # LBP1 (T-161, Jogador1: nada de abrir outro programa): o .rap DA PESSOA que ja esta no PC (exdata do
                # RPCS3 ou ao lado do jogo) entra sozinho; so pergunta se nao achar. Nunca busca fora nem cria licenca.
                rif = self._licenca_sozinha(upd)
            if rif is None:
                return self.ask("update", t("Não achei a sua licença do jogo (arquivo .rap da sua compra). Ela costuma ficar em dev_hdd0\home\00000001\exdata do RPCS3. Escolha o arquivo .rap."),
                                [(t("Escolher o arquivo .rap"), self._pick_rap)])
            self.log(t("Lendo o EBOOT.BIN da atualização com a sua licença..."))
            try:
                ok, lines = core.decrypt_eboot(own, dest=core.ELF112_DEST, key="elf112_sha256", rif=rif)
            finally:
                del rif
            for ln in lines:
                self.log("  " + ln)
            if ok:
                return True
            return self.fail(t("Não consegui ler o EBOOT.BIN da versão 01.30 com a sua licença. Clique em Tentar de novo; se repetir, use Copiar detalhes."),
                             lines)
        if own:                                          # T-437: SELF NPDRM de licença livre, decripta sem RAP
            self.log(t("Lendo o EBOOT.BIN da atualização..."))
            ok, lines = core.decrypt_eboot(own, dest=core.ELF112_DEST, key="elf112_sha256")
            for ln in lines:
                self.log("  " + ln)
            if ok:
                return True
        elf = core.default_elf112_for(upd)
        if elf:                                          # atalho 'ja tenho': um EBOOT.elf que ja estava na pasta
            self.log(t("Conferindo o EBOOT.elf que já estava na pasta da atualização..."))
            ok, more = core.check_and_copy_elf(elf, dest=core.ELF112_DEST, key="elf112_sha256")
            for ln in more:
                self.log("  " + ln)
            if ok:
                return True
            lines += more
        return self.fail(t("Não consegui ler o EBOOT.BIN da versão 01.30. Clique em Tentar de novo; se repetir, use Copiar detalhes."),
                         lines or [t("A pasta da atualização não tem USRDIR/EBOOT.BIN.")],
                         extra=self._skip_extra())

    # --- T-502/T-529: a atualização 1.12 baixada do servidor oficial da Sony (launcher/sony_update.py)
    def _sony_opener(self):
        """Modo --simular: servidor falso com PKGs sintéticos (nada é baixado). Senão, a rede de verdade."""
        if self.simular:
            if not getattr(self, "_sony_fake", None):
                self._sony_fake = sony_update.simulated_server()
            return self._sony_fake
        return None

    def _sony_ref(self):
        """Os pinos da referencia (update_pkgs/update_cumulativo) valem para os pacotes reais da Sony; o servidor
        falso do --simular tem os seus proprios pacotes (cadeia 01.11 + 01.12), entao la eles nao entram."""
        return {} if self.simular else core.sony_ref_for(self._upd_title())

    def _sony_retry(self):
        """Sem servidor na confirmacao: confirma de novo (consulta o tamanho outra vez) e segue."""
        self._prep_confirmed = False
        self.prep_all()

    def _sony_download(self, chain):
        """Roda dentro do PREPARAR O JOGO (ja confirmado): baixa, confere, extrai. True = pode seguir."""
        n = prep.STEPS.index("update")
        tp = self._tempos()
        seq = tp.sequencia("update")                     # T-575: baixar / conferir SHA-1 / extrair / conferir e mover
        ult = {}

        def log(text):
            s = str(text)
            atual = seq.atual or ""
            if s.startswith("Baixando "):
                seq.passa("baixar " + s.split(" ")[1])
            elif s.strip().startswith("Baixando de novo"):
                seq.passa("baixar de novo")
            elif s.startswith("Extraindo "):
                m = re.search(r"(\d+) itens", s)
                seq.passa("extrair " + s.split(" ")[1] + (f" ({m.group(1)} itens)" if m else ""))
            elif atual.startswith("baixar") and ult.get("baixar") is not None:
                seq.passa("conferir SHA-1", em=ult.pop("baixar"))    # o download acabou no ultimo progresso
            elif atual.startswith("extrair") and ult.get("extrair") is not None:
                seq.passa("conferir e mover a pasta", em=ult.pop("extrair"))
            self.log(text)

        def progress(fase, frac, info):
            ult[fase] = tp.clock()
            if fase == "baixar":
                txt = t("Etapa {n} de {m}: baixando a versão 01.30 da Sony: {a:.0f} de {b:.0f} MB").format(
                    n=n + 1, m=len(prep.STEPS), a=info["mb"], b=info["total_mb"])
            else:
                txt = t("Etapa {n} de {m}: instalando a versão 01.30 ({i} de {k})...").format(
                    n=n + 1, m=len(prep.STEPS), i=info["n"], k=info["de"])
            self.ui(self.prep_progress, n, frac, txt)
        try:
            opener = self._sony_opener() or sony_update.urllib.request.urlopen
            try:
                final = sony_update.install(chain, progress=progress, log=log, opener=opener, ref=self._sony_ref(),
                                            title=self._sony_title())
            finally:
                seq.fecha()
        except Exception as e:                           # T-514: IncompleteRead/HTTPException também
            return self.fail(t("O download da atualização não terminou. Clique em Tentar de novo (continua de onde parou)."),
                             [f"{type(e).__name__}: {e}"], extra=self._skip_extra())
        self.st["update_dir"] = str(final)
        g = getattr(self, "_game", "") or self.st.get("game_dir")
        if g:                                            # T-252: jogo + update por cima = a forma da pasta 01.30?
            import lbp_hdd0
            falta = lbp_hdd0.faltam_0130(g, final)
            self.log(t("  Pasta do jogo + atualização: forma da 01.30 completa.") if not falta else
                     t("  Aviso: faltam {n} arquivo(s) da forma da 01.30: {nomes}").format(n=len(falta), nomes=", ".join(falta)))
        self.st.pop("update_pulado", None)               # T-665: escolher/baixar o update desfaz o 'Pular etapa'
        self.st["update_perguntado"] = True
        core.save_state(self.st)
        self._sony_chain = None
        if self.simular:                                 # os PKGs do servidor falso nao tem um EBOOT de verdade
            self._prep_sim.add("update")
        return True

    def _upd_title(self):
        """T-878: o código da atualização que serve ao jogo escolhido (a versão digital NPUA80316 tem a sua própria 1.12)."""
        g = getattr(self, "_game", "") or self.st.get("game_dir")
        return core.update_title_for(g) if g else core.GAME_TITLE

    def _sony_title(self):
        """O código consultado na Sony (o servidor falso do --simular só tem o do disco)."""
        return sony_update.TITLE if self.simular else self._upd_title()

    def _is_digital(self):
        return self._upd_title() == core.DIGITAL_TITLE

    def _skip_extra(self):
        """O botão 'Pular etapa' da atualização. T-878: a versão digital só roda na 1.12, então não tem como pular."""
        return [] if self._is_digital() else [(t("Pular etapa"), self._skip_update)]

    def _set_update(self, d):
        ok, lines = core.check_update(d, title=self._upd_title())
        for ln in lines:
            self.log("  " + ln)
        self.st["update_perguntado"] = True
        if ok:
            self.st["update_dir"] = d
            self.st.pop("update_pulado", None)           # T-665
        else:
            self._update_bad = lines
        core.save_state(self.st)

    def _skip_update(self):
        self.st["update_pulado"] = True
        core.save_state(self.st)
        self.prep_all()

    def _prep_programas(self, s):
        winget = core.winget_path()
        plan = core.install_plan(s["faltam"], winget)
        lines = core.format_plan(plan, t)
        if core.precisa_winget(plan):
            return self.ask("programas", t("Para montar o jogo faltam programas, e o winget não foi encontrado (precisa do Windows 10 atualizado). Baixe só dos sites oficiais:") +
                            "\n" + "\n".join(lines), [(t("Já instalei, conferir de novo"), self.prep_all)])
        return self._install_now(plan)                   # T-529: ja confirmado (com os tamanhos) antes de comecar

    def _install_now(self, plan):
        """Instala os programas que faltam dentro do PREPARAR O JOGO. True = pode seguir."""
        try:
            ok, msg, lines = self._install_core(plan)
        except Exception as e:
            return self.fail(t("Algo deu errado."), [str(e)])
        return True if ok else self.fail(msg, lines)

    def _install_core(self, plan, status=None):
        """(ok, frase, linhas). status(texto): modo em paralelo (T-568), a frase vai para a 2a linha da tela."""
        n = prep.STEPS.index("programas")
        seq = self._tempos().sequencia("programas")       # T-575: um tempo por programa

        def progress(i, m, nome):
            seq.passa(str(nome))
            if status:
                return status(t("instalando {nome} ({i}/{k})").format(nome=nome, i=i, k=m))
            self.ui(self.prep_progress, n, (i - 1) / m, t("Etapa {n} de {m}: instalando {nome} ({i}/{k})...").format(
                n=n + 1, m=len(prep.STEPS), nome=nome, i=i, k=m))
        try:
            res = core.install_missing(plan, simulate=self.simular, log=self.log, t=t, progress=progress)
        finally:
            seq.fecha()
        if self.simular:
            self._prep_sim.add("programas")
        elif res.get("sem_espaco"):
            return False, t("Falta espaço no disco para instalar. Libere espaço e clique em Tentar de novo."), []
        elif res.get("recusados"):
            msg = t("A permissão do Windows foi recusada: {lista} não foi instalado. Clique em Tentar de novo e responda Sim "
                    "na tela do Windows.").format(lista=", ".join(res["recusados"]))
            resto = [x for x in res["faltando"] if x not in res["recusados"]]
            return False, msg + (" " + t("Falta também: {lista}.").format(lista=", ".join(resto)) if resto else ""), []
        elif res["faltando"]:
            return False, t("Ainda falta: {lista}. Feche e abra o launcher (o PATH muda) e clique em PREPARAR O JOGO de novo.").format(
                lista=", ".join(res["faltando"])), []
        return True, "", []

    # --- T-568: os programas instalam ENQUANTO a 1.12 baixa e o codigo e gerado; so o compilar espera por eles.
    # (08/11: preparo mais rapido sem nenhuma diferenca no jogo; na VM eram ~15 min de programas parados.)
    def _start_parallel(self, steps):
        """Liga a instalacao dos programas numa thread, uma vez, depois da confirmacao. Se algum so instala pelo winget
        e ele nao existe, a etapa pergunta e segue como antes."""
        if self.__dict__.get("_par") or not self.__dict__.get("_prep_confirmed"):
            return
        ps = next((s for s in steps if s["id"] == "programas" and s["estado"] == "pergunta" and s.get("faltam")), None)
        if not ps:
            return
        plan = core.install_plan(ps["faltam"], core.winget_path())
        if core.precisa_winget(plan):
            return
        par = {"done": threading.Event(), "res": None, "status": t("instalando os programas")}
        self._par = par
        self.log(t("Instalando os programas ao mesmo tempo que o resto (o compilar espera por eles)."))

        def run():
            try:
                par["res"] = self._install_core(plan, status=lambda txt: par.__setitem__("status", txt))
            except Exception as e:
                par["res"] = (False, t("Algo deu errado."), [str(e)])
            finally:
                par["done"].set()
        threading.Thread(target=run, daemon=True, name="programas").start()

    def _start_early_shaders(self):
        """T-570: o PSASBR-shaders.exe do kit prepara os shaders assim que o ELF 1.12 existe, junto com os programas e o
        Montar (prioridade IDLE). Uma vez por Preparar; sem a ferramenta ou sem a 1.12 nada muda (o Jogar prepara)."""
        if "_early_shc" in self.__dict__ or self.simular or not self.__dict__.get("_prep_confirmed"):
            return
        ffmpeg_dlls.fetch_async(log=self.log)       # T-903: DLLs do filme de abertura (anexo da release), 1x por launcher
        try:
            es = shader_tool.start_if_possible(self.game_var.get(), core.load_settings(), self.st, log=self.log)
        except Exception as e:                                              # nunca para o Preparar
            self.log(f"  [shaders] {type(e).__name__}: {e}")
            es = None
        if es is not None:
            self._early_shc = es
            try:
                tp = self._tempos()
            except Exception:                                               # medir nunca para o Preparar
                return
            t0 = tp.clock()

            def medir():                                                    # T-575: quanto os shaders levaram
                es.done.wait()
                tp.marca("shaders (junto com o resto)", tp.clock() - t0,
                         "ok" if getattr(es, "ok", None) else ("falhou: " + str(getattr(es, "message", "")))[:120], 1)
            threading.Thread(target=medir, daemon=True, name="tempo-shaders").start()

    def _wait_early_shaders(self):
        """T-570: no fim do Preparar, espera a ferramenta (normalmente ja acabou: ela comeca antes dos programas e do
        Montar). Se ela falhou, o Jogar prepara como antes."""
        es = self.__dict__.get("_early_shc")
        if es is None:
            return
        n = len(prep.STEPS) - 1
        while not es.done.wait(1.0):
            if self._early_shaders_hand_over(es):                          # T-583: o tier1 basta para jogar
                return
            self.ui(self.prep_progress, n, 1.0, t("Terminando os shaders: {n} de {m}...").format(n=es.n, m=es.m or "?"))

    def _early_shaders_hand_over(self, es):
        """T-583: com o tier1 da ferramenta pronto e o exe montado, o Preparar acaba ja (o Jogar abre na hora) e o resto dos
        shaders segue em segundo plano. Na VM de 09/11: tier1 00:35, fim 00:43 (~8 min a menos para jogar)."""
        hand_over = getattr(es, "hand_over", None)
        if hand_over is None or not getattr(es, "tier1", None) or not es.tier1.is_set():
            return False
        try:
            if not hand_over(shader_tool.target_exe(core.ROOT)):
                return False
        except Exception as e:                                              # nunca para o Preparar: espera o fim, como antes
            self.log(f"  [shaders] {type(e).__name__}: {e}")
            return False
        self.log(t("Os shaders necessários para jogar estão prontos. Você já pode jogar; o resto continua carregando em segundo plano."))
        return True

    def _wait_programas(self, n=None, frac=0.0):
        """Espera os programas da thread (True = instalados). Sem thread: True na hora."""
        par = self.__dict__.get("_par")
        if not par:
            return True
        n = prep.STEPS.index("programas") if n is None else n
        while not par["done"].wait(1.0):
            self.ui(self.prep_progress, n, frac, t("Esperando os programas para compilar: {o_que}...").format(o_que=par["status"]))
        self._par = None
        ok, msg, lines = par["res"]
        return True if ok else self.fail(msg, lines)

    def _lifts_inicio(self, steps):
        """T-735 (P1+P2): o que os passos de geracao refazem e o disco de antes. None no --simular ou se algo der errado
        (aí roda tudo, como antes: nunca para o Preparar)."""
        if self.simular:
            return None
        try:
            lf = lift_estavel.Lifts(core.ROOT, steps, pipeline=core.load_json(core.PIPELINE_FILE))
            plano = lf.inicio()
        except Exception as e:                                              # nunca para o Preparar
            self.log(f"  [lifts] {type(e).__name__}: {e}")
            return None
        if lf.force:
            self.log(t("  PORT_FORCAR_LIFT=1: todos os passos de geração serão refeitos."))
        elif plano and not any(plano.values()):
            self.log(t("  O código do jogo não mudou desde a última montagem: os passos de geração serão pulados."))
        return lf

    def _lifts_precisa(self, lf, st):
        """(rodar?, motivo) do passo; sem lf, ou se a conta falhar, roda (na dúvida, refaz)."""
        if lf is None:
            return True, None
        try:
            return lf.precisa(st)
        except Exception as e:
            self.log(f"  [lifts] {type(e).__name__}: {e}")
            return True, None

    def _lifts_fim(self, lf, ok):
        """P1: arquivo gerado igual volta à data antiga (o ninja não o recompila); com ok, grava os carimbos (P2)."""
        if lf is None or not lf.ativo:
            return
        try:
            res = lf.fim(ok)
        except Exception as e:                                              # sem estado gravado a proxima refaz: seguro
            self.log(f"  [lifts] {type(e).__name__}: {e}")
            return
        self.log(t(lift_estavel.RESUMO).format(**res))

    def _prep_montar(self, s):
        steps = core.pipeline_steps(versions=tuple(s["versoes"]))
        lf = self._lifts_inicio(steps)
        try:
            return self._prep_montar_passos(s, steps, lf)
        finally:
            self._lifts_fim(lf, False)                                      # so faz algo se um lift parou no meio

    def _decifrar_update(self, st):
        """T-269: antes do passo montar, o .sdat do update baixado a parte que ainda esta cifrado (instalado por um kit
        antigo) e decifrado como o RPCS3 faz; a receita e o jogo leem o patch.sdat decifrado (FSHb)."""
        upd = (self.__dict__.get("st") or {}).get("update_dir")
        if st.get("id") != "montar" or not upd:
            return
        import sdata
        try:
            sdata.decifrar_pasta(Path(upd) / "USRDIR", log=self.log)
        except OSError as e:                                    # a receita recusa depois, com a frase dela
            self.log(f"  nao consegui decifrar o update: {e}")

    def _prep_montar_passos(self, s, steps, lf):
        n = prep.STEPS.index("montar")
        t0, espera = time.time(), 0
        # T-560: pelo que ja foi feito (ninja); T-735: sem o peso dos passos pulados e, no montar de novo, com a estimativa
        prog = prep.BuildProgress(steps, weights=prep.step_weights(steps, lf, s.get("segundos") if s.get("caso") else None))

        def tick(i, st):
            files, left, et = prog.files(), prog.remaining(), prog.etapa
            extra = t(", {a} de {b} arquivos").format(a=files[0], b=files[1]) if files else ""
            falta = t(", faltam {est}").format(est=prep.minutes(left)) if left is not None else ""
            # T-666 (item 8): um contador so na linha principal e o tempo dito ("ate agora" / "faltam"); o nome tecnico
            # da parte (PPU, SPU, ninja...) fica so no log do Avancado
            if et and prog.na_receita():                                    # T-236: a etapa da receita pelo nome
                self.ui(self.prep_progress, n, min(0.99, prog.frac()),
                        t("Etapa {n} de {m}: montando o jogo — {nome} ({i} de {k}{arq}), {feito} min até agora{falta}").format(
                            n=n + 1, m=len(prep.STEPS), nome=t(prep.ETAPA_NOME.get(et[2], et[2])), i=et[0], k=et[1], arq=extra,
                            feito=int((time.time() - t0) // 60), falta=falta))
                return
            self.ui(self.prep_progress, n, min(0.99, prog.frac()),
                    t("Etapa {n} de {m}: montando o jogo — parte {i} de {k}{arq}, {feito} min até agora{falta}").format(
                        n=n + 1, m=len(prep.STEPS), i=i + 1, k=len(steps), arq=extra,
                        feito=int((time.time() - t0) // 60), falta=falta))
        tp = self._tempos()
        for i, st in enumerate(steps):
            prog.start(i)
            self.log(f"[{i + 1}/{len(steps)}] {t(st['nome'])}")
            tick(i, st)
            self._decifrar_update(st)                                       # T-269
            cmd = core.step_command(st, game_dir=self._game, update_dir=(self.__dict__.get("st") or {}).get("update_dir") or "")   # T-268
            if cmd is None:
                continue
            if st["id"].startswith("build"):
                self._lifts_fim(lf, True)                                   # T-735: antes de compilar
            else:
                rodar, motivo = self._lifts_precisa(lf, st)
                if not rodar:
                    self.log(t("  Igual à última montagem (entradas e saídas sem mudança): passo pulado."))
                    prog.skip(i)
                    tp.marca("montar: " + st["id"], 0, "pulado (igual)", 1)
                    continue
                if motivo:
                    self.log(t("  Refazendo: {motivo}.").format(motivo=lift_estavel.motivo_texto(motivo, t)))
            if st["id"] == "montar" or st["id"].startswith("build"):         # T-236: o 'montar' da receita tambem compila
                tp.abre("montar: esperando os programas")
                te = time.time()
                pronto = self._wait_programas(n, prog.frac())                # T-568
                espera += time.time() - te
                tp.fecha("montar: esperando os programas", ok=None, nivel=1)
                if not pronto:
                    return False
            tp.abre("montar: " + st["id"])
            self.log(f"  >>> {st['nome']}: {' '.join(cmd)}")
            if self.simular:
                self.log(t("  Modo --simular: nada roda de verdade."))
                time.sleep(self.sim_delay)
                tp.fecha("montar: " + st["id"], nivel=1)
                continue
            p = self.track_child(subprocess.Popen(core.popen_command(cmd), cwd=str(core.ROOT), stdin=subprocess.DEVNULL,
                                 creationflags=core.PREP_FLAGS, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8", errors="replace", env=core.step_env(st, self._game)))
            fim, trava, last = threading.Event(), threading.Lock(), time.time()

            def relogio():
                while not fim.wait(self.TICK_S):
                    with trava:
                        tick(i, st)
            rel = threading.Thread(target=relogio, daemon=True, name="montar-relogio")
            rel.start()
            try:
                for line in p.stdout:
                    self.log("     " + line.rstrip())
                    with trava:
                        prog.line(line)
                        if time.time() - last > self.TICK_S:
                            last = time.time()
                            tick(i, st)
                p.stdout.close()
                rc = p.wait()
            finally:
                fim.set()
                rel.join()
            if rc == 0 and st["id"] == "montar" and (not prog.result or prog.result[0] != "ok"):
                rc = 1                                                      # T-236: sem RESULT ok nao montou
            self.untrack_child(p)
            tp.fecha("montar: " + st["id"], ok=rc == 0, nivel=1)
            if rc != 0 and st["id"] == "montar":                            # T-236: a frase da etapa; o motivo vai no detalhe
                etapa, motivo = prog.result[1:] if prog.result else (prog.etapa[2] if prog.etapa else "", "sem RESULT")
                frase = prep.ETAPA_ERRO.get(etapa, "A montagem parou.")
                causa = prep.causa_frase(motivo)                            # T-248: acento, pasta movida, disco cheio
                return self.fail(t(causa) if causa else
                                 t(frase) + " " + t("Clique em Tentar de novo; se repetir, clique em Relatar problema."),
                                 [f"ERRO na etapa '{etapa or '?'}' (código {p.returncode}): {motivo}"])
            if rc != 0:
                return self.fail(t("A montagem parou na parte '{nome}'. Clique em Tentar de novo; se repetir, clique em Relatar problema.").format(
                    nome=t(st["nome"])), [f"ERRO em '{st['nome']}' (código {p.returncode})"])
            if lf is not None:
                lf.rodou(st)
        self._lifts_fim(lf, True)                                           # sem passo de build (so gerar)
        if self.simular:
            self._prep_sim.add("montar")
            return True
        if not s.get("motor_novo"):                                          # T-236: so a montagem inteira, sem a espera
            self.st["montar_segundos_medido"] = int(time.time() - t0 - espera)
            if prog.jobs:                                                   # T-260: com quantos compiladores mediu
                self.st["montar_jobs_medido"] = prog.jobs
            else:
                self.st.pop("montar_jobs_medido", None)
        for v in s["versoes"]:                                              # T-510: carimbo do motor ao lado do exe novo
            exe = prep._exe(core.ROOT, v)
            if exe:
                core.stamp_exe(exe)
        self.st.pop("montagem_pendente", None)
        self.st.pop("montagem_tipo", None)                                  # T-735
        core.save_state(self.st)
        self._refresh_opt_states_soon()                                     # T-870: o exe e' outro: verde nas opcoes
        self.do_check_exe()
        return True

    def do_check_game(self):
        def run():
            self.log(t("Conferindo o jogo (lê o EBOOT.BIN, pode levar alguns segundos)..."))
            ok, lines = core.check_game(self.game_var.get())
            for l in lines:
                self.log("  " + l)
            if ok:
                self.set_prog(1)
        self.bg(run)

    def do_check_elf(self):
        guess = core.default_elf_for(self.game_var.get())
        path = str(guess) if guess else filedialog.askopenfilename(title=t("EBOOT decriptado (.elf)"),
                                                                   filetypes=[("ELF", "*.elf"), (t("Todos"), "*.*")])
        if not path:
            return

        def run():
            ok, lines = core.check_and_copy_elf(path)
            for l in lines:
                self.log("  " + l)
            if ok:
                self.set_prog(3)
        self.bg(run)

    def do_check_update(self):
        path = filedialog.askdirectory(title=t(self.UPDATE_PICK),
                                       initialdir=self.st.get("update_dir") or None)
        if not path:
            return

        def run():
            ok, lines = core.check_update(path)
            for l in lines:
                self.log("  " + l)
            if ok:
                self.st["update_dir"] = path
                self.st.pop("update_pulado", None)       # T-665: o botao 7 desfaz o 'Pular etapa' (so a interface nao desfazia)
                core.save_state(self.st)
                self.log(t("  Update salvo. Clique em PREPARAR O JOGO: o launcher decripta o EBOOT do update sozinho (o botão Reler a 01.30 só serve se você já tem o .elf)."))
        self.bg(run)

    # --- T-513: as DLCs do proprio jogador (.pkg/.edat/.rap) na pasta do update, sem o RPCS3 (launcher/dlc_install.py)
    def do_add_dlc(self):
        title = t("Adicionar DLC")
        if self.__dict__.get("_prep_busy") or self.__dict__.get("_dlc_busy"):
            messagebox.showwarning(title, t("Espere o PREPARAR O JOGO terminar antes de adicionar DLC."))
            return
        if self.refuse_if_busy(title):                     # T-671: nem durante o Atualizar / botao 5
            return
        if core.running_games():
            messagebox.showwarning(title, t("Feche o jogo antes de adicionar DLC."))
            return
        upd = self.st.get("update_dir")
        if not upd:
            messagebox.showwarning(title, t(dlc_install.NEED_UPDATE))
            return
        paths = filedialog.askopenfilenames(title=t("DLC: escolha os .pkg (e .edat ou .rap, se tiver)"),
                                            filetypes=[(t("DLC do PS3"), "*.pkg *.edat *.rap"), (t("Todos"), "*.*")])
        if not paths:
            return
        self._dlc_busy = True

        def run():
            seen = [-1]

            def prog(done, total):
                pct = int(100 * done / total)
                if pct // 10 != seen[0]:
                    seen[0] = pct // 10
                    self.log(t("  Instalando a DLC: {p}%").format(p=pct))
            tp = self._tempos()
            tp.comeco(f"Adicionar DLC ({len(paths)} arquivo(s))")             # T-575
            ok = False
            try:
                self.log(t("Adicionando DLC na pasta do update: {pasta}").format(pasta=upd))
                res = dlc_install.install(paths, upd, log=lambda s: self.log("  " + s), progress=prog)
                ok = True
            except dlc_install.DlcError as e:
                msg = t(e.base).format(**e.fields)
                self.log("  " + msg)
                return self.ui(messagebox.showerror, title, msg)
            except Exception as e:                         # disco, permissão: explica e solta o botão
                msg = t("Não consegui instalar a DLC: {erro}").format(erro=f"{type(e).__name__}: {e}")
                self.log("  " + msg)
                return self.ui(messagebox.showerror, title, msg)
            finally:
                self._dlc_busy = False
                tp.fim(ok)
            for ln in res["linhas"]:
                self.log("  " + ln)
            self.ui(messagebox.showinfo, title, self.dlc_summary(res))
        self.bg(run)

    @staticmethod
    def dlc_summary(res, counts=None):
        """Texto do fim do 'Adicionar DLC' (T-513), sem jargão (06/11): o que ficou ativado e o próximo passo."""
        a = res["ativadas"]
        parts = list(a["lutadores"])
        if a["fases"]:
            parts.append(t("fases {nomes}").format(nomes=" e ".join(a["fases"]) if i18n.lang() == "pt" else " and ".join(a["fases"])))
        if a["roupas"]:
            parts.append(t("{n} roupa(s)").format(n=a["roupas"]))
        if a["ajudantes"]:
            parts.append(t("{n} ajudante(s)").format(n=a["ajudantes"]))
        if a["outros"]:
            parts.append(t("{n} extra(s)").format(n=a["outros"]))
        out = [t("DLCs ativadas: {lista}.").format(lista=", ".join(parts))] if parts else             ([] if res.get("liberadas") else [t("Nenhuma DLC nova nesta seleção.")])
        if res.get("liberadas"):                           # T-533: DLC comprada (.edat pago + .rap da conta)
            out.append(t("{n} DLC(s) comprada(s) liberada(s) com o arquivo .rap da sua conta.").format(n=len(res["liberadas"])))
        if res["pagos"]:
            out.append(t("{n} DLC(s) comprada(s) ainda precisam do arquivo .rap da sua conta (o nome dele é o código da DLC). "
                         "Clique em Adicionar DLC de novo e escolha o .rap.").format(n=len(res["pagos"])))
        if res.get("rap_sobrando"):
            out.append(t("Estes .rap não são de nenhuma DLC instalada: {nomes}").format(nomes=", ".join(res["rap_sobrando"][:5])))
        if res["ignorados"]:
            out.append(t("Deixei de lado o que não é DLC: {nomes}").format(nomes=", ".join(res["ignorados"][:5])))
        out.append(t("Antes de jogar, clique em PREPARAR O JOGO (ele prepara os gráficos das DLCs)."))
        return "\n".join(out)

    def do_check_elf112(self):
        upd = self.st.get("update_dir")
        if not upd:
            self.log(t("  Escolha antes a pasta da versão 01.30 (botão Escolher a 01.30)."))
            return
        guess = core.default_elf112_for(upd)
        path = str(guess) if guess else filedialog.askopenfilename(title=t("EBOOT do update decriptado (.elf)"),
                                                                   filetypes=[("ELF", "*.elf"), (t("Todos"), "*.*")])
        if not path:
            return

        def run():
            ok, lines = core.check_and_copy_elf(path, dest=core.ELF112_DEST, key="elf112_sha256")
            for l in lines:
                self.log("  " + l)
            if ok:
                self.log(t("  Pronto: clique em PREPARAR O JOGO para montar o exe da 01.30."))
        self.bg(run)

    def do_check_tools(self):
        missing = 0
        for name, ok, tip in core.check_tools(state=self.st):
            self.log(f"  {'OK ' if ok else 'FALTA'}  {name}" + ("" if ok else f"  -> {tip}"))
            missing += 0 if ok else 1
        self.log(t("  Tudo pronto para compilar.") if not missing else f"  Instale o que falta ({missing}) e confira de novo.")
        if not missing:
            self.set_prog(4)

    # T-366: instala SO o que o passo 4 marcou como faltando, pelo winget (fonte oficial), depois de mostrar lista/tamanho/origem
    # e pedir confirmacao. Com --simular (ou self.simular) nada e executado: so mostra os comandos.
    simular = "--simular" in sys.argv[1:]

    def confirm_install(self, text):
        return messagebox.askyesno(t("Instalar o que falta"), text)

    def do_install_missing(self):
        if self.refuse_if_busy(t("Instalar o que falta")):     # T-671: o 2o clique nao abre outro winget
            return
        missing = core.missing_tools(state=self.st)
        if not missing:
            self.log(t("  Nada falta: todas as ferramentas já estão no PC."))
            self.set_prog(4)
            return
        winget = core.winget_path()
        plan = core.install_plan(missing, winget)
        pode = not core.precisa_winget(plan)                    # T-236: portatil nao precisa do winget
        self.log(t("  Vai instalar (só fontes oficiais):") if pode else
                 t("  O winget não foi encontrado neste PC (precisa do Windows 10 atualizado). Faltam estes; baixe só dos sites oficiais:"))
        for ln in core.format_plan(plan, t):
            self.log(ln)
        if self.simular:
            self.log(t("  Modo --simular: nada será instalado; só os comandos aparecem."))
        elif pode and not self.confirm_install(
                t("Instalar agora?") + "\n\n" + "\n".join(core.format_plan(plan, t)) + "\n\n" +
                t("Isto baixa e instala programas e aceita os termos de licença de cada um (o instalador pode pedir permissão de administrador).")):
            self.log(t("  Instalação cancelada."))
            return

        def run():
            res = core.install_missing(plan, simulate=self.simular, log=self.log, t=t,
                                       progress=lambda i, n, nome: self.set_prog(min(3, 3 * (i - 1) // n)))
            if self.simular or not pode:
                return
            if res.get("sem_espaco"):                      # a mensagem de espaço (quanto falta e onde) já foi para o log
                return
            if res["faltando"]:
                self.log(t("  Ainda falta: {lista}. Feche e abra o launcher (o PATH muda) e clique em Conferir os programas de novo.").format(
                    lista=", ".join(res["faltando"])))
            else:
                self.log(t("  Tudo pronto para compilar."))
                self.set_prog(4)

        def run_once():
            try:
                run()
            finally:
                self._inst_busy = False
        self._inst_busy = True
        self.bg(run_once)

    def do_pipeline(self):
        if self.refuse_if_busy(t("5) Gerar e compilar")):     # T-671: dois cliques = duas montagens no mesmo build/
            return
        # T-680: as versoes pela MESMA regra do PREPARAR (prep.plan: a que o JOGAR abre), e a pasta lida aqui na janela
        game = self.game_var.get()
        plan = prep.plan(dict(self.st, game_dir=game), core.ROOT, missing=[])
        vers = tuple(next(s for s in plan if s["id"] == "montar")["alvo"])
        steps = core.pipeline_steps(versions=vers)

        def run():
            lf = self._lifts_inicio(steps)                  # T-735: o mesmo do PREPARAR (pula o que nao mudou)
            try:
                return run_steps(lf)
            finally:
                self._lifts_fim(lf, False)

        def run_steps(lf):
            for st in steps:
                self._decifrar_update(st)                                   # T-269
                cmd = core.step_command(st, game_dir=game, update_dir=(self.__dict__.get("st") or {}).get("update_dir") or "")   # T-268
                if cmd is None:
                    self.log(f"  PENDENTE: {st['nome']} — {st['dica']}")
                    continue
                if st["id"].startswith("build"):
                    self._lifts_fim(lf, True)
                else:
                    rodar, motivo = self._lifts_precisa(lf, st)
                    if not rodar:
                        self.log(f"  {t(st['nome'])}")
                        self.log(t("  Igual à última montagem (entradas e saídas sem mudança): passo pulado."))
                        continue
                    if motivo:
                        self.log(t("  Refazendo: {motivo}.").format(motivo=lift_estavel.motivo_texto(motivo, t)))
                self.log(f"  >>> {st['nome']}: {' '.join(cmd)}")
                p = self.track_child(subprocess.Popen(core.popen_command(cmd), cwd=str(core.ROOT), stdin=subprocess.DEVNULL,
                                     creationflags=core.PREP_FLAGS, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace",
                                     env=core.step_env(st, game)))
                for line in p.stdout:
                    self.log("     " + line.rstrip())
                rc = p.wait()
                self.untrack_child(p)
                if rc != 0:
                    self.log(f"  ERRO em '{st['nome']}' (código {p.returncode}). Copie as linhas acima ou use Relatar problema.")
                    return
                if lf is not None:
                    lf.rodou(st)
            self._lifts_fim(lf, True)
            self.set_prog(5)
            self.log(t("  Passos com comando concluídos."))
            for v in vers:                                  # T-680: como o PREPARAR: carimbo do motor e sem 'montar de novo'
                exe = prep._exe(core.ROOT, v)
                if exe:
                    core.stamp_exe(exe)
            self.st.pop("montagem_pendente", None)
            self.st.pop("montagem_tipo", None)                                  # T-735
            core.save_state(self.st)
            self._refresh_opt_states_soon()                                 # T-870: idem no 'Montar de novo' do Avancado

        def run_once():
            try:
                run()
            finally:
                self._pipe_busy = False
        self._pipe_busy = True
        self.bg(run_once)

    def do_check_exe(self):
        cmd, _which = core.play_command(state=dict(self.st))

        def run():                                     # T-520: o SHA-256 de ~200 MB nao trava a janela
            if not cmd:                                # T-665: sem exe = diz qual procurou e por que (nada de cair no build\ do 1.00)
                ok, lines = False, core.exe_missing_lines(core.ROOT, dict(self.st), t)
            else:
                ok, lines = core.check_exe(cmd[0])
            for l in lines:
                self.log("  " + l)
            if ok:
                self.set_prog(6)
        self.bg(run)

    # ------------------------------------------------------------ Graficos / Controles
    def warn_fps_limit(self, shown):
        """T-587: o limite de fps muda a velocidade da luta (a logica do jogo e por quadro), nao so a imagem."""
        if core.stored_value("video", "limite_fps", shown, t) != "60":
            messagebox.showwarning(t("Limite de fps"), t("Atenção: o jogo roda a lógica pelo quadro. Com o limite em 30, a luta inteira fica em câmera lenta, não só a imagem. No online vale o mesmo: com 30, a luta dos dois fica em câmera lenta."))

    def sync_limite_fps(self):
        """T-700: Taxa em 120 -> 'Limite de fps' acinzentado mostrando 120 (a Taxa vence o limite no env).

        So a exibicao muda: a variavel do campo (a escolha salva, 60 ou 30) nao e tocada, entao o env e o ini
        saem iguais e, voltando a Taxa para 60, o campo reaparece com o valor que o usuario tinha.
        """
        w, v = getattr(self, "limite_widget", None), self.opt_vars.get(("video", "limite_fps"))
        taxa = self.opt_vars.get(("video", "taxa"))
        if w is None or v is None or taxa is None:
            return
        if core.stored_value("video", "taxa", taxa.get(), t) in core.LOGIC_HZ:
            if getattr(self, "limite_shown", None) is None:
                self.limite_shown = tk.StringVar()
            self.limite_shown.set(t("120 (pela Taxa)"))
            w.configure(textvariable=self.limite_shown, state="disabled")
            off = True
        else:
            w.configure(textvariable=v, state="readonly")
            off = False
        nl = self.__dict__.get("opt_name_labels", {}).get(("video", "limite_fps"))
        if nl is not None:                             # T-936 (L8): o nome tambem fica cinza, como a caixa
            nl.configure(foreground=self.OFF_C if off else self.FG)

    def warn_taxa(self, shown):
        """O 120 deixa o jogo em camera lenta se o PC nao sustentar (26/11, T-949: nao e mais experimental).

        O aviso vem antes de jogar, em palavras de leigo e em tom normal, com a regra do online.
        """
        if core.stored_value("video", "taxa", shown, t) != "60":
            messagebox.showwarning(t("Taxa de atualização"), t("Com a Taxa em 120, o seu PC precisa manter 120 quadros por segundo. Se não conseguir, o jogo inteiro fica em câmera lenta — isso não é defeito; nesse caso, volte para 60. No online, os dois jogadores devem usar a mesma Taxa (com o IP do amigo preenchido, este PC joga em 60)."))

    def build_settings_page(self, page):
        f = self.pages[page]
        # T-870 (issue #8): o estado de cada opcao e' lido do MESMO exe que o JOGAR vai abrir; a conta e' refeita em
        # refresh_opt_states() toda vez que a aba aparece (depois de um MONTAR DE NOVO o exe e' outro).
        supported = self._supported_now()
        # T-703: a sobra vai para a coluna 3, vazia; sem isso uma frase larga empurrava os campos para a direita
        f.columnconfigure(3, weight=1)
        # T-936 (revisao T-933 L6/L7/L13): a ajuda de cada opcao fica num '?' ao lado do nome (como em Controles; antes
        # vinha em paragrafos no fim da aba ou embaixo de cada opcao); em Graficos, o que aparece na tela (fps, rede,
        # avisos de trofeu) fica num bloco proprio 'Na tela', depois da imagem. L12: sem o subtitulo do Carregamento.
        # L30: o 'Guardar cache entre partidas' foi para o bloco Cache do Avancado (junto do Limpar cache).
        rows = [s_ for s_ in core.SETTINGS if s_[0] in GROUPS[page] and (s_[0], s_[1]) not in ADV_KEYS
                and (s_[0], s_[1]) not in core.HIDDEN_SETTINGS]          # LBP1 (T-161)
        rows = ([s_ for s_ in rows if (s_[0], s_[1]) not in ON_SCREEN]
                + [None] + [s_ for s_ in rows if (s_[0], s_[1]) in ON_SCREEN])
        if rows[-1] is None:
            rows.pop()
        r = 0
        names = self.__dict__.setdefault("opt_name_labels", {})
        for item in rows:
            if item is None:                               # T-936 L7: subtitulo do bloco 'Na tela'
                ttk.Label(f, text=t("Na tela"), font=(identidade.F_TITULO, 12), foreground=self.GOLD).grid(
                    row=r, column=0, columnspan=4, sticky="w", padx=8, pady=(S(14), S(2)))
                r += 1
                continue
            sec, key, label, opts, default, var = item
            cur = self.vals[(sec, key)]
            v = tk.StringVar(value=core.display_value(sec, key, cur, t))
            v.trace_add("write", self.mark_dirty)
            self.opt_vars[(sec, key)] = v
            name = ttk.Frame(f)
            name.grid(row=r, column=0, sticky="w", padx=8, pady=4)
            nl = ttk.Label(name, text=t(label))
            nl.pack(side="left")
            names[(sec, key)] = nl
            if (sec, key) in OPT_HELP:
                self._help(name, OPT_HELP[(sec, key)]).btn.pack(side="left", padx=(S(5), 0))
            shown = [core.display_value(sec, key, o, t) for o in core.visible_opts(sec, key, opts, cur)] if opts else None
            if (sec, key) == ("audio", "volume"):          # T-936 L21: uma barra de 0 a 100 (0 = mudo)
                w = self.build_volume_bar(f, v)
            elif opts:
                w = ttk.Combobox(f, textvariable=v, values=shown, state="readonly", width=42 if page == "Idioma" else 24)
            else:
                w = ttk.Entry(f, textvariable=v, width=44)
            w.grid(row=r, column=1, sticky="w", padx=8)
            if (sec, key) == ("video", "taxa"):                # T-690/T-949: aviso de camera lenta + online ao escolher 120
                w.bind("<<ComboboxSelected>>", lambda _e, v=v: self.warn_taxa(v.get()))
            if (sec, key) == ("video", "limite_fps"):          # T-587: aviso forte ao sair do 60
                w.bind("<<ComboboxSelected>>", lambda _e, v=v: self.warn_fps_limit(v.get()))
                self.limite_widget = w
            st = core.option_state(var, supported)
            palavra = self.STATE_WORDS.get(st, st)     # T-666 (item 15)
            lbl = ttk.Label(f, text=t(palavra) if palavra else "", foreground=self.STATE_COLORS.get(st, self.MUTED),
                            font=("Segoe UI Semibold", 10))
            lbl.grid(row=r, column=2, sticky="w", padx=8)
            self.opt_state_labels[(sec, key)] = lbl
            # T-870 (issue #8): ao lado do 'depois de Montar de novo' vai um link que leva direto ao MONTAR DE NOVO
            # (mesma acao do botao do Preparar: a confirmacao com o tempo aparece antes de compilar). Escondido quando
            # nao ha nada a montar; refresh_opt_states decide a cada abertura da aba.
            lnk = ttk.Label(f, text="▸ " + t("Montar de novo"), style="Link.TLabel", cursor="hand2")
            lnk.bind("<Button-1>", lambda _e: self.opt_rebuild())
            lnk.grid(row=r, column=3, sticky="w", padx=8)
            lnk.grid_remove()
            self.opt_links[(sec, key)] = lnk
            r += 1
            if (sec, key) == ("video", "taxa"):
                # T-936 (L27): o IP do amigo (Avancado) poe a Taxa em 60 no jogo; o aviso aparece aqui tambem
                self.taxa_ip_note = ttk.Label(f, text=t("Com o IP do amigo preenchido (Avançado), este PC joga com a "
                                                        "Taxa em 60."), style="Muted.TLabel")
                self.taxa_ip_note.grid(row=r, column=0, columnspan=4, sticky="w", padx=8, pady=(0, 4))
                r += 1
                self.opt_vars[("online", "amigo_ip")].trace_add("write", lambda *_: self.refresh_taxa_ip_note())
                self.refresh_taxa_ip_note()
        if page == "Gráficos" and ("video", "taxa") in self.opt_vars:   # T-700: com a Taxa em 120 o limite e da Taxa (core.py: a taxa vence)
            self.opt_vars[("video", "taxa")].trace_add("write", lambda *_: self.sync_limite_fps())
            self.sync_limite_fps()
        if page == "Idioma":
            ttk.Label(f, text=t("Idioma do launcher")).grid(row=r, column=0, sticky="w", padx=8, pady=(14, 3))
            names = list(i18n.LANGS)
            cur = next(n for n in names if i18n.LANGS[n] == i18n.lang())
            self.ui_lang = tk.StringVar(value=cur)
            cb = ttk.Combobox(f, textvariable=self.ui_lang, values=names, state="readonly", width=42)   # T-936 L23
            cb.grid(row=r, column=1, sticky="w", padx=8, pady=(14, 3))
            cb.bind("<<ComboboxSelected>>", self.change_ui_lang)
            ttk.Label(f, text=t("O idioma do jogo vale da próxima vez que jogar. O do launcher troca na hora."),
                      style="Muted.TLabel", wraplength=S(680)).grid(row=r + 1, column=0, columnspan=4, sticky="w", padx=8, pady=10)
        self.align_option_columns()
        self.refresh_opt_states(supported)          # T-870: mostra/esconde o link 'Montar de novo' (sem reler o exe)

    def align_option_columns(self):
        """T-936 (L22): a coluna das caixas no MESMO lugar em todas as abas de opcoes (antes 'pulava' a cada aba): a
        coluna dos nomes de todas tem a largura do nome mais largo de todas."""
        pages = [self.pages[p] for p in GROUPS if p in self.pages]
        if not pages:
            return
        pages[0].update_idletasks()
        need = max([w.winfo_reqwidth() for pg in pages for w in pg.grid_slaves(column=0)
                    if int(w.grid_info().get("columnspan", 1)) == 1] or [0])
        for pg in pages:
            pg.columnconfigure(0, minsize=need + 16)

    def build_volume_bar(self, f, v):
        """T-936 (L21): Volume como barra (0 a 100, de 5 em 5); 0 = mudo. v e a variavel da opcao (texto '0'..'100')."""
        box = ttk.Frame(f)
        try:
            n = max(0, min(100, int(v.get())))
        except ValueError:
            n = 100
        self.volume_num = tk.DoubleVar(value=n)
        val = ttk.Label(box, text="", width=10)

        def show(*_):
            k = int(round(self.volume_num.get() / 5.0) * 5)
            val.configure(text=t("0 (mudo)") if k == 0 else f"{k}%")
            if v.get() != str(k):
                v.set(str(k))
        self.volume_bar = ttk.Scale(box, from_=0, to=100, orient="horizontal", length=S(230),
                                    variable=self.volume_num, command=show)
        self.volume_bar.pack(side="left")
        val.pack(side="left", padx=(S(10), 0))
        self.volume_value = val
        self._volume_show = show                       # a barra chama ao arrastar; os testes chamam direto
        show()
        return box

    def refresh_taxa_ip_note(self):
        """T-936 (L27): o aviso 'IP do amigo = Taxa em 60' so aparece em Graficos quando o IP esta preenchido."""
        note = self.__dict__.get("taxa_ip_note")
        if note is not None and note.winfo_exists():
            (note.grid if self.opt_vars[("online", "amigo_ip")].get().strip() else note.grid_remove)()

    def _supported_now(self):
        """T-870 (issue #8): as variaveis que o exe instalado le, do MESMO executavel que o JOGAR abre (o estado da tela,
        nao o launcher.json do disco: a pasta do update pode ter sido escolhida agora). None = sem exe para conferir."""
        try:
            cmd, _which = core.play_command(state=dict(self.st))
        except Exception:                                  # tela nunca cai por causa do estado das opcoes
            return None
        return core.exe_reads(cmd[0], {s[5] for s in core.SETTINGS}) if cmd else None

    def refresh_opt_states(self, supported=None):
        """T-870 (issue #8): recalcula a coluna de estado das opcoes e o link 'Montar de novo'.

        A pagina e' montada uma vez, na abertura. Depois de um update do kit o usuario monta o jogo de novo no mesmo
        launcher; o exe muda, mas o texto ficaria 'depois de Montar de novo' (amarelo) para sempre. Aqui a conta e'
        refeita: verde quando o exe novo le a variavel, e o link so aparece quando ha mesmo uma montagem pendente.
        """
        labels = getattr(self, "opt_state_labels", None)
        if not labels or not isinstance(labels, dict):
            return
        if supported is None:
            supported = self._supported_now()
        links = getattr(self, "opt_links", {})
        can_build = None
        for (sec, key), lbl in labels.items():
            var = next((s[5] for s in core.SETTINGS if (s[0], s[1]) == (sec, key)), "")
            st = core.option_state(var, supported)
            palavra = self.STATE_WORDS.get(st, st)
            lbl.configure(text=t(palavra) if palavra else "", foreground=self.STATE_COLORS.get(st, self.MUTED))
            lnk = links.get((sec, key)) if isinstance(links, dict) else None
            if lnk is not None:
                if st == "próximo build":
                    if can_build is None:
                        can_build = self._can_rebuild()
                    (lnk.grid if can_build else lnk.grid_remove)()
                else:
                    lnk.grid_remove()

    def _can_rebuild(self):
        """T-870: a montagem esta mesmo pendente (exe de motor velho ou update pedindo MONTAR DE NOVO)? Sem isso o link
        cairia num Preparar que nao tem o que fazer (ex.: copia portatil, sem fontes para compilar)."""
        try:
            return bool(self._needs_rebuild())
        except Exception:
            return False

    def _refresh_opt_states_soon(self):
        """T-870: a montagem roda noutra thread e o refresh toca o Tk, entao ele vai pela fila da tela (self.ui). Se a
        fila nao existir (telas de teste montadas a mao), nao derruba o fim de uma montagem que ja deu certo."""
        try:
            self.ui(self.refresh_opt_states)
        except Exception:
            pass

    def opt_rebuild(self):
        """T-870 (issue #8): link 'Montar de novo' do aviso. Abre o Preparar e faz a mesma acao do botao de la; a
        confirmacao com o tempo e o espaco em disco aparece antes de compilar."""
        if getattr(self, "_prep_busy", False):
            return
        self.show_opts("Preparar")
        self.prep_all()

    # ------------------------------------------------------------ Controles (T-274)
    # Lista de duas colunas, como no emulador: 'funcao do jogo | botao' (20/10). No topo, so o tipo
    # de controle (muda os nomes dos botoes) ou o Teclado. Clicar na linha -> 'aperte o botao novo'. Grava
    # [controles] tipo e [controle] funcao=fisico (formato do claude-int) e o teclado no user\keymap.ini. Os desenhos
    # dos controles ficam em launcher/assets/controles (e no pad_layout.json do F3), fora desta pagina.
    # T-932 (26/11, print work/runs/t924/local_aba_controles.png: "confusa, texto demais"): os paragrafos da
    # direita viraram um '?' com dica; a caixa 'Tipo de controle' saiu (desde a T-929 ela so dava nome aos botoes da
    # tabela): os nomes seguem os icones escolhidos (Xbox = A/B/X/Y, PS3 = os simbolos; Automatico/Teclado = o controle
    # ligado agora) e a tabela troca entre Controle e Teclado num seletor logo acima dela. O [controles] tipo do ini
    # fica como estava (o launcher nao grava mais). Ao lado da opcao dos icones, a previa de como fica no jogo.
    PREVIEW_FUNCS = ("cross", "circle", "triangle")     # os 3 botoes da previa (Pular e os dois botoes ao lado)

    def build_controls_page(self):
        f = self.pages["Controles"]
        self.ctrl_map = controls.load_map(core.SETTINGS_FILE)
        self.ctrl_wait, self.kb_dirty = None, False
        self.pad_reader = controls.PadReader()
        self.kb_path = core.USER_DIR / "keymap.ini"
        src = self.kb_path
        if not src.is_file():
            cmd, _w = core.play_command()
            src = Path(cmd[0]).parent / "keymap.ini" if cmd else src
        self.kb = controls.load_keyboard(src)
        self.ctrl_table = "teclado" if self.vals.get(("controles", "icones")) == "teclado" else "controle"
        self.build_players_row(f)
        self._build_hidden_if(f, "icones_botao", self.build_key_icons_row)
        self._build_hidden_if(f, "teclado_menu", self.build_menu_input_row)           # T-946
        bar = ttk.Frame(f); bar.pack(fill="x", padx=8, pady=(S(8), S(6)))
        self._table_bar = bar
        ttk.Label(bar, text=t("Botões de")).pack(side="left")
        self.table_btns = {}
        for k, lbl in (("controle", "Controle"), ("teclado", "Teclado")):
            b = tk.Label(bar, text=t(lbl), font=("Segoe UI Semibold", 10), padx=S(14), pady=S(3), cursor="hand2")
            b.pack(side="left", padx=(S(10) if k == "controle" else S(2), 0))
            b.bind("<Button-1>", lambda _e, k=k: self.set_ctrl_table(k))
            self.table_btns[k] = b
        ttk.Button(bar, text=t("Padrão"), command=self.reset_controls).pack(side="right")
        self.build_kb_menu_row(f)                      # T-936 (L17): so vale para o teclado, entao mora na aba Teclado
        self.ctrl_hint = ttk.Label(f, text="", style="Muted.TLabel", wraplength=S(700), justify="left")
        self.ctrl_hint.pack(fill="x", padx=8, side="bottom", pady=(6, 0))
        self.ctrl_list = tk.Frame(f, bg=self.BG)
        self.ctrl_list.pack(fill="both", expand=True, padx=8)
        for col in (0, 1):
            self.ctrl_list.columnconfigure(col, weight=1, uniform="controls")
        self.ctrl_list.bind("<Configure>", self._layout_ctrl_cols)
        self.build_ctrl_list()
        self._pad_id = self.after(40, self.poll_pad)

    def _help(self, parent, text):
        """O '?' com a dica (T-932); devolve o _HelpTip (o botao e .btn)."""
        return _HelpTip(parent, t(text), bg=self.BG)

    def build_key_icons_row(self, f):
        """T-916 (25/11, pedido de um jogador) + T-926: no jogo, os icones de botao do PS3 viram as teclas do
        teclado ou os botoes do controle do Xbox 360 ([controles] icones). O F3 (Controles) tem a mesma opcao e troca na hora.
        T-932: ao lado, a previa com 3 botoes como ficam no jogo (no Automatico, as 3 familias pequenas)."""
        key = ("controles", "icones")
        row = ttk.Frame(f); row.pack(fill="x", padx=8, pady=(4, 6))
        ttk.Label(row, text=t("Ícones de botão no jogo")).grid(row=0, column=0, sticky="w")
        self.help_icons = self._help(row, "Automático: o jogo mostra os botões do que você usou por último: as teclas "
                                          "no teclado, os do Xbox 360 num controle Xbox, os do PS3 num DualShock ou DualSense.")
        self.help_icons.btn.grid(row=0, column=1, padx=(S(5), 0))
        v = tk.StringVar(value=core.display_value(*key, self.vals.get(key, "auto"), t))
        v.trace_add("write", self.mark_dirty)
        v.trace_add("write", self.on_icons_change)
        self.opt_vars[key] = v
        opts = next(s[3] for s in core.SETTINGS if (s[0], s[1]) == key)
        self.key_icons_combo = ttk.Combobox(row, textvariable=v, values=[core.display_value(*key, o, t) for o in opts],
                                            state="readonly", width=28)
        self.key_icons_combo.grid(row=0, column=2, padx=8, sticky="w")
        self.icons_preview = tk.Canvas(row, width=S(120), height=S(30), bg=self.BG, highlightthickness=0, bd=0)
        self.icons_preview.grid(row=0, column=3, padx=(S(4), 0), sticky="w")
        self._icons_row = row
        row.bind("<Configure>", self._layout_icons_row)
        self.draw_icons_preview()

    def _layout_icons_row(self, *_):
        """T-932: a previa ao lado da caixa; na janela estreita, logo abaixo dela (nada cortado)."""
        row, c = getattr(self, "_icons_row", None), getattr(self, "icons_preview", None)
        if row is None or c is None or not c.grid_info():
            return
        need = sum(w.winfo_reqwidth() for w in row.grid_slaves() if w is not c) + c.winfo_reqwidth() + S(30)
        below = 1 < row.winfo_width() < need
        if below != (int(c.grid_info().get("row", 0)) == 1):
            c.grid_configure(row=1 if below else 0, column=2 if below else 3, pady=(S(2), 0) if below else 0,
                             padx=8 if below else (S(4), 0))

    def build_menu_input_row(self, f):
        """T-946 (26/11): 'Mouse nos menus' e 'Teclado sempre nos menus' ([controles] mouse_menus / teclado_sempre).
        Padrao: teclado Ligado; mouse Desligado desde a T-953 (27/11, enquanto o mouse e polido). O F3 (Controles >
        Teclado e mouse) tem as mesmas opcoes e troca na hora."""
        row = ttk.Frame(f); row.pack(fill="x", padx=8, pady=(0, 6))
        self.menu_input_row = row
        helps = {"mouse_menus": "Vem desligado enquanto o mouse nos menus ainda está sendo melhorado. Ligado: o clique escolhe e confirma, o botão direito volta e a roda sobe e desce. Desligado: o mouse não seleciona nem clica nada no jogo e o cursor fica escondido. O painel F3 continua aceitando o mouse.",
                 "teclado_sempre": "Ligado: nos menus o teclado também comanda o jogador 1, mesmo com um controle. "
                                   "Desligado: com um controle no jogador 1, o teclado só comanda se for de um jogador "
                                   "(como antes)."}
        self.menu_input_combos, self.menu_input_helps = {}, {}
        col = 0
        for name, label in (("mouse_menus", "Mouse nos menus"), ("teclado_sempre", "Teclado sempre nos menus")):
            key = ("controles", name)
            ttk.Label(row, text=t(label)).grid(row=0, column=col, sticky="w", padx=(0 if col == 0 else S(24), 0))
            h = self._help(row, helps[name])
            h.btn.grid(row=0, column=col + 1, padx=(S(5), 0))
            default = next(s[4] for s in core.SETTINGS if (s[0], s[1]) == key)      # T-953: mouse vem desligado
            v = tk.StringVar(value=core.display_value(*key, self.vals.get(key, default), t))
            v.trace_add("write", self.mark_dirty)
            self.opt_vars[key] = v
            opts = next(s[3] for s in core.SETTINGS if (s[0], s[1]) == key)
            c = ttk.Combobox(row, textvariable=v, values=[core.display_value(*key, o, t) for o in opts],
                             state="readonly", width=11)
            c.grid(row=0, column=col + 2, padx=8, sticky="w")
            self.menu_input_combos[name], self.menu_input_helps[name] = c, h
            col += 3

    def build_kb_menu_row(self, f):
        """T-924 (25/11): o teclado de menu ([controles] teclado_menu). Ligado: nos menus, na pausa e no resultado
        Enter confirma e Esc volta; na luta, as teclas de luta. O F3 (Controles > Jogadores) tem a mesma opcao."""
        key = ("controles", "teclado_menu")
        row = ttk.Frame(f)
        self.kb_menu_row = row
        ttk.Label(row, text=t("Teclado no menu")).pack(side="left")
        self.help_kb_menu = self._help(row, "Nos menus e na pausa: setas/WASD navegam, Enter confirma, "
                                            "Esc volta, Tab é o START. Dentro da fase, valem as teclas da tabela.")
        self.help_kb_menu.btn.pack(side="left", padx=(S(5), 0))
        v = tk.StringVar(value=core.display_value(*key, self.vals.get(key, "liga"), t))
        v.trace_add("write", self.mark_dirty)
        self.opt_vars[key] = v
        opts = next(s[3] for s in core.SETTINGS if (s[0], s[1]) == key)
        self.kb_menu_combo = ttk.Combobox(row, textvariable=v, values=[core.display_value(*key, o, t) for o in opts],
                                          state="readonly", width=26)
        self.kb_menu_combo.pack(side="left", padx=8)

    # ------------------------------------------------------------ T-932: previa dos icones e nomes da tabela
    def icons_value(self):
        """O [controles] icones escolhido agora na tela (auto | teclado | xbox | playstation)."""
        key = ("controles", "icones")
        v = self.opt_vars.get(key)
        return core.stored_value(*key, v.get(), t) if v is not None else self.vals.get(key, "auto") or "auto"

    @staticmethod
    def kind_of_device(dev_id):
        """'xbox' | 'ds4' | 'ds5' pelo ID do controle (pad_devices): XInput = Xbox; Sony pelo PID; outro HID = os
        nomes do PS3 (o jogo mostra os icones do PS3 nele)."""
        if str(dev_id).startswith("xinput:"):
            return "xbox"
        vp = pad_devices.id_vid_pid(dev_id)
        if vp and vp[0] == controls.SONY_VID:
            return controls.SONY_PIDS.get(vp[1], "ds4")
        return "ds4"

    def _p1_kind(self):
        """O tipo do controle do jogador 1 (lido uma vez por montagem da tabela): o escolhido em Jogadores; no
        Automatico, o primeiro controle ligado (a ordem do jogo); Teclado ou nenhum ligado = None."""
        if "_p1_now" not in self.__dict__ or self._p1_now is False:
            key = ("controles", "jogador1")
            v = self.opt_vars[key].get() if key in self.opt_vars else self.vals.get(key, "auto")
            k = None
            if v and v not in ("auto", "teclado"):
                k = self.kind_of_device(v)
            elif v != "teclado":
                try:
                    devs = pad_devices.connected_devices()
                except (OSError, AttributeError, ValueError):
                    devs = []
                k = self.kind_of_device(devs[0].id) if devs else None
            self._p1_now = k
        return self._p1_now

    def names_kind(self):
        """De que controle sao os nomes da tabela (coordenador #11302/#11306): Xbox e PS3 seguem os icones;
        Automatico/Teclado = o controle do jogador 1, senao Xbox. T-936 (revisao T-933 L14): 'ps3' = os nomes do PS3
        (os simbolos, START, SELECT), os mesmos da previa e do jogo; antes um DualShock mostrava OPTIONS/SHARE na tabela
        e START/SELECT na coluna da funcao."""
        icon, p1 = self.icons_value(), self._p1_kind()
        if icon == "xbox":
            return "xbox"
        if icon == "playstation" or p1 in ("ds4", "ds5"):
            return "ps3"
        return "xbox"

    def on_p1_change(self, *_):
        """Trocou o jogador 1: os nomes da tabela acompanham (fora do meio de um 'aperte o botao')."""
        if hasattr(self, "ctrl_cells") and not getattr(self, "ctrl_wait", None):
            self.build_ctrl_list()

    def on_icons_change(self, *_):
        """Trocou os icones: a previa e os nomes da tabela acompanham; Teclado abre a tabela do teclado, Xbox/PS3 a do
        controle."""
        self.draw_icons_preview()
        if not hasattr(self, "ctrl_cells"):
            return
        icon = self.icons_value()
        want = "teclado" if icon == "teclado" else "controle" if icon in ("xbox", "playstation") else self.ctrl_table
        self.set_ctrl_table(want)

    def set_ctrl_table(self, which):
        self.ctrl_table = "teclado" if which == "teclado" else "controle"
        self.cancel_wait()
        self.build_ctrl_list()

    def _show_kb_menu_row(self):
        """T-936 (L17): a linha 'Teclado no menu' aparece so com a tabela do Teclado, logo abaixo do seletor."""
        row = self.__dict__.get("kb_menu_row")
        if row is None:
            return
        if self.ctrl_table == "teclado":
            if not row.winfo_manager():
                row.pack(fill="x", padx=8, pady=(0, 6), after=self._table_bar)
        elif row.winfo_manager():
            row.pack_forget()

    def _paint_table_btns(self):
        for k, b in getattr(self, "table_btns", {}).items():
            on = k == self.ctrl_table
            b.configure(bg=self.SEL_C if on else self.ROW_B, fg=self.SEL_FG if on else self.MUTED)

    def _preview_items(self, fam):
        """[(tipo, texto)] dos 3 botoes da previa numa familia de icones, como o jogo desenha."""
        out = []
        cmap = getattr(self, "ctrl_map", None) or controls.DEFAULT_MAP
        kb = getattr(self, "kb", None) or {}
        for fn in self.PREVIEW_FUNCS:
            if fam == "xbox":                          # o botao do Xbox que aperta a funcao ([controle] remapeado)
                out.append(("xbox", key_preview.XBOX_OF_PHYS.get(cmap.get(fn, controls.DEFAULT_MAP[fn]), "?")))
            elif fam == "playstation":                 # os icones do proprio jogo: sempre o simbolo da funcao
                out.append(("ps", fn))
            else:                                      # a tecla principal da funcao (keymap.ini)
                out.append(("key", key_preview.key_text((kb.get(fn) or [""])[0])))
        return out

    def _preview_img(self, kind, size, arg):
        cache = self.__dict__.setdefault("_kp_imgs", {})
        k = (kind, size, arg)
        if k not in cache:
            png = (key_preview.xbox_button(size, arg) if kind == "xbox" else key_preview.ps_button(size, arg)
                   if kind == "ps" else key_preview.key_cap(arg, size))
            cache[k] = tk.PhotoImage(master=self.icons_preview, data=png)
        return cache[k]

    def draw_icons_preview(self, *_):
        """Os 3 botoes da opcao escolhida (no Automatico, as 3 familias pequenas: Xbox, PS3, teclado)."""
        c = getattr(self, "icons_preview", None)
        if c is None:
            return
        c.delete("all")
        icon = self.icons_value()
        fams = ("xbox", "playstation", "teclado") if icon == "auto" else (icon,)
        size = S(20) if icon == "auto" else S(26)
        h = int(c.cget("height"))
        cy, x = h // 2, 0
        for gi, fam in enumerate(fams):
            if gi:                                     # um traco fino entre as familias
                x += S(6)
                c.create_line(x, cy - size // 2 + 2, x, cy + size // 2 - 2, fill=self.MUTE_C)
                x += S(7)
            for kind, txt in self._preview_items(fam):
                if kind == "key":
                    font = ("Segoe UI", -max(8, int(size * 0.5)), "bold")
                    w = max(size, tkfont.Font(root=c, font=font).measure(txt) + S(10))
                    c.create_image(x, cy, image=self._preview_img("key", size, w), anchor="w")
                    c.create_text(x + w / 2, cy - 1, text=txt, fill=K("#ffffff"), font=font)
                elif kind == "xbox":
                    w = size
                    c.create_image(x, cy, image=self._preview_img("xbox", size, txt), anchor="w")
                    face = txt in key_preview.XBOX_COLORS
                    font = ("Segoe UI Black", -max(7, int(size * (0.5 if face or len(txt) == 1 else 0.3))))
                    if face:                           # sombra escura, letra branca (como no jogo)
                        c.create_text(x + w / 2 + 1, cy + 1, text=txt, fill=K("#202020"), font=font)
                    c.create_text(x + w / 2, cy, text=txt, fill=K("#fafafa") if face else K("#1c1c20"), font=font)
                else:
                    w = size
                    c.create_image(x, cy, image=self._preview_img("ps", size, txt), anchor="w")
                x += w + S(3)
        c.configure(width=max(1, x))
        self._layout_icons_row()

    def _build_hidden_if(self, f, recurso, build):
        """T-182: monta a linha (os campos e variaveis seguem existindo para o resto do codigo) mas a esconde quando o runtime
        do LBP nao le a opcao (identidade.RECURSOS[recurso] = False)."""
        antes = set(f.pack_slaves())
        build(f)
        if not identidade.RECURSOS[recurso]:
            for w in f.pack_slaves():
                if w not in antes:
                    w.pack_forget()

    def build_players_row(self, f):
        """T-908 (24/11): quem e o jogador 1..4 ao abrir o jogo ([controles] jogadorN). Automatico = o primeiro
        dispositivo USADO vira o P1 (um controle parado nao segura o lugar). No jogo, F3 > Controles > Jogadores troca na
        hora e tem o Detectar."""
        # T-913 (25/11): a lista mostra os controles LIGADOS pelo nome (pad_devices.py, mesmas regras do F3);
        # o ini guarda o ID do controle (opt_vars), a caixa mostra o nome (player_combo_vars).
        if getattr(self, "_player_det", None):         # a aba foi remontada no meio de um Detectar
            self._player_det.stop()
        grid = ttk.Frame(f); grid.pack(fill="x", padx=8, pady=(0, 2))
        lab = ttk.Frame(grid)
        lab.grid(row=0, column=0, rowspan=4, sticky="nw", padx=(0, S(8)))
        ttk.Label(lab, text=t("Jogadores")).pack(side="left")
        self.help_players = self._help(lab, self.PLAYERS_HELP)       # T-932: a explicacao foi para o '?'
        self.help_players.btn.pack(side="left", padx=(S(5), 0))
        grid.columnconfigure(4, weight=1)
        self.player_combo_vars, self.player_combos, self.player_btns, self.player_choices = {}, {}, {}, {}
        self.player_seen, self.player_detecting, self._player_det, self._player_det_id = {}, None, None, None
        for n in range(1, 5):
            key = ("controles", f"jogador{n}")
            v = tk.StringVar(value=self.vals.get(key, "auto") or "auto")
            v.trace_add("write", self.mark_dirty)
            if n == 1:
                v.trace_add("write", self.on_p1_change)      # T-932: os nomes da tabela seguem o controle do P1
            self.opt_vars[key] = v
            r, c = n - 1, 1                            # um jogador por linha: o nome inteiro cabe na caixa
            ttk.Label(grid, text=f"{n}", style="Muted.TLabel").grid(row=r, column=c, sticky="e", padx=(0, 2), pady=1)
            cv = tk.StringVar()
            cb = ttk.Combobox(grid, textvariable=cv, state="readonly", width=40,   # T-932: cabe na janela menor
                              postcommand=self.refresh_players)
            cb.grid(row=r, column=c + 1, sticky="w", pady=1)
            cb.bind("<<ComboboxSelected>>", lambda _e, n=n: self.on_player_pick(n))
            b = ttk.Button(grid, text=t("Detectar"), command=lambda n=n: self.start_player_detect(n))
            b.grid(row=r, column=c + 2, sticky="w", padx=(4, 0), pady=1)
            self.player_combo_vars[n], self.player_combos[n], self.player_btns[n] = cv, cb, b
        self.refresh_players()
        self.player_hint = ttk.Label(grid, text="", style="Muted.TLabel", wraplength=S(232), justify="left")
        self.player_hint.grid(row=0, column=4, rowspan=4, sticky="new", padx=(S(14), 0))
        self.player_hint.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - 4, 120)))
        ttk.Frame(f).pack(pady=(0, 6))
        self._player_hint_default()
        if not identidade.RECURSOS["jogadores"]:          # T-182: o runtime (cellPad.c) nao le [controles] jogador1..4: so escondido
            grid.pack_forget()

    PLAYERS_HELP = ("Automático: o primeiro controle ou teclado usado vira o jogador 1. Detectar: aperte um botão no "
                    "controle (ou uma tecla). A escolha fica gravada pelo controle; se ele estiver desligado, o jogador "
                    "fica no automático. No jogo: F3 > Controles > Jogadores.")

    def _player_hint_default(self):
        """T-932: sem texto parado ao lado dos jogadores (a explicacao esta no '?'); so o recado do Detectar aparece."""
        self.player_hint.configure(text="")

    def refresh_players(self, devs=None):
        """Remonta as 4 listas com os controles ligados agora (ao abrir a lista, ao detectar, ao escolher)."""
        devs = pad_devices.connected_devices() if devs is None else devs
        for d in devs:
            self.player_seen[d.id] = d.product
        vals = {n: self.opt_vars[("controles", f"jogador{n}")].get() for n in range(1, 5)}
        for n in range(1, 5):
            taken = {v for m, v in vals.items() if m != n}
            ch = pad_devices.choices(vals[n], devs, t, taken, self.player_seen)
            self.player_choices[n] = ch
            self.player_combos[n].configure(values=[lbl for lbl, _v in ch])
            if self.player_detecting != n:
                self.player_combo_vars[n].set(next(lbl for lbl, v in ch if v == vals[n]))

    def _set_player(self, n, value):
        """Grava o controle do jogador n; quem tinha esse controle (ou o teclado) fica com o antigo do n (troca, como no F3)."""
        var = self.opt_vars[("controles", f"jogador{n}")]
        if value != "auto":
            for m in range(1, 5):
                other = self.opt_vars[("controles", f"jogador{m}")]
                if m != n and other.get() == value:
                    other.set(var.get())
        if var.get() != value:
            var.set(value)

    def on_player_pick(self, n):
        lbl = self.player_combo_vars[n].get()
        value = next((v for l, v in self.player_choices.get(n, ()) if l == lbl), None)
        if value is not None:
            self._set_player(n, value)
        self.refresh_players()

    def start_player_detect(self, n):
        again = self.player_detecting == n
        self.stop_player_detect()
        if again:                                      # clicar de novo cancela
            return
        if hasattr(self, "cancel_wait"):
            self.cancel_wait()
        devs = pad_devices.connected_devices()
        self.refresh_players(devs)
        self.player_detecting, self._player_det_t = n, 0
        self._player_det = pad_devices.Detector(devs)
        self.player_combo_vars[n].set(t("Aperte um botão..."))
        self.player_btns[n].configure(text=t("Cancelar"))
        self.player_hint.configure(text=t("Aperte um botão no controle que vai ser o jogador {n} (ou uma tecla, para o "
                                          "teclado). Esc ou Cancelar desiste.").format(n=n))
        self.bind("<KeyPress>", self.on_player_detect_key)
        self._player_det_id = self.after(30, self.poll_player_detect)

    def stop_player_detect(self, msg=None):
        n, self.player_detecting = self.player_detecting, None
        if self._player_det_id:
            try:
                self.after_cancel(self._player_det_id)
            except (tk.TclError, ValueError):
                pass
            self._player_det_id = None
        if self._player_det:
            self._player_det.stop()
            self._player_det = None
        if n is None:
            return
        try:
            self.unbind("<KeyPress>")
        except tk.TclError:
            pass
        self.player_btns[n].configure(text=t("Detectar"))
        self.refresh_players()
        if msg:
            self.player_hint.configure(text=msg)
        else:
            self._player_hint_default()

    def poll_player_detect(self):
        self._player_det_id = None
        n, det = self.player_detecting, self._player_det
        if n is None or det is None:
            return
        dev = det.poll()
        if dev is not None:
            self._set_player(n, dev.id)
            self.stop_player_detect(t("Jogador {n}: {nome}.").format(n=n, nome=pad_devices.device_label(dev, t)))
            return
        self._player_det_t += 30
        if self._player_det_t >= 10000:
            self.stop_player_detect(t("Nenhum botão apertado. Clique em Detectar e aperte um botão no controle."))
            return
        self._player_det_id = self.after(30, self.poll_player_detect)

    def on_player_detect_key(self, ev):
        n = self.player_detecting
        if n is None:
            return None
        if ev is not None and getattr(ev, "keysym", "") == "Escape":
            self.stop_player_detect()
            return "break"
        self._set_player(n, "teclado")
        self.stop_player_detect(t("Jogador {n}: {nome}.").format(n=n, nome=t("Teclado")))
        return "break"

    def _show_kind(self):
        """'teclado' (a tabela do teclado) ou o controle dos nomes da tabela (T-932: segue os icones, names_kind)."""
        return "teclado" if getattr(self, "ctrl_table", "controle") == "teclado" else self.names_kind()

    def _pad_name(self, kind, phys):
        """Nome do botao fisico no controle escolhido."""
        if phys in ("up", "down", "left", "right"):
            return f"{t('Direcional')} {controls.ARROWS[phys]}"
        if kind == "ps3":                              # T-936 (L14): os nomes do PS3 (START/SELECT, nao OPTIONS/SHARE)
            return PS3_PHYS.get(phys) or phys.upper()
        k = kind if kind in controls.TYPES else "xbox"
        return t(controls.phys_label(k, phys))              # T-182: "Exibir" -> View no EN

    def _rows(self):
        """[(chave, funcao legivel, valor)] da lista atual."""
        kind = self._show_kind()
        if kind == "teclado":
            out = []
            for b in controls.KB_BUTTONS:
                name = controls.KB_LABELS.get(b)
                out.append((b, t(name) if name else self.func_name(b), ", ".join(self.kb.get(b, [])) or "—"))
            return out
        return [(fn, self.func_name(fn), self._pad_name(kind, self.ctrl_map[fn])) for fn, _lbl in controls.FUNCS]

    @staticmethod
    def func_name(fn):
        """T-936 (revisao T-933 L15/L16): o nome da funcao no jogo, sem repetir o botao ('Pular', nao 'Pular (X)'; o
        botao ja esta ao lado). Mover leva a seta (sao 4 linhas); botao sem funcao na luta diz isso."""
        lbl = FUNC_EXTRA.get(fn) or dict(controls.FUNCS).get(fn)
        if identidade.TEMA_ATIVO:                          # T-182: nomes de funcao do LBP (identidade.FUNCOES), nao os do All-Stars
            lbl = identidade.FUNCOES.get(fn, "Sem função no jogo")
        if fn in controls.ARROWS:
            return f"{t(lbl)} {controls.ARROWS[fn]}"
        return t(lbl) if lbl else t("Sem função no jogo")

    def build_ctrl_list(self):
        """Duas colunas 'funcao | botao' (o teclado, com 24 linhas, vira duas listas lado a lado)."""
        for w in self.ctrl_list.winfo_children():
            w.destroy()
        self.ctrl_cells = {}
        self._p1_now = False                           # T-932: relê o controle do jogador 1 (nomes da tabela)
        self._paint_table_btns()
        self._show_kb_menu_row()
        self.draw_icons_preview()                      # a tecla/botao novo aparece na previa
        rows = self._rows()
        per_col = -(-len(rows) // 2)                   # T-936 (L19): metade em cada coluna (era 12 + 4 no controle)
        self._ctrl_boxes, self._ctrl_one_col = [], None
        for col in range((len(rows) + per_col - 1) // per_col):
            box = tk.Frame(self.ctrl_list, bg=self.BG)
            box.grid(row=0, column=col, sticky="new", padx=(0, S(14)))
            box.columnconfigure(0, weight=1)
            box.columnconfigure(1, minsize=S(150))     # T-932: a coluna do botao no mesmo lugar de antes
            self._ctrl_boxes.append(box)
            tk.Label(box, text=t("FUNÇÃO NO JOGO"), bg=self.BG, fg=self.MUTE_C, font=("Segoe UI Semibold", 9),
                     anchor="w").grid(row=0, column=0, sticky="w", padx=(S(10), 0), pady=(0, 4))
            tk.Label(box, text=t("BOTÃO") if self._show_kind() != "teclado" else t("TECLA"), bg=self.BG,
                     fg=self.MUTE_C, font=("Segoe UI Semibold", 9), anchor="w").grid(row=0, column=1, sticky="w",
                                                                                    padx=(S(12), 0), pady=(0, 4))
            for r, (key, name, val) in enumerate(rows[col * per_col:(col + 1) * per_col], start=1):
                bg = self.ROW_A if r % 2 else self.ROW_B
                # T-932: sem largura fixa (cortava o nome na janela estreita); a coluna se ajusta ao texto
                fl = tk.Label(box, text=name, bg=bg, fg=self.FG, font=("Segoe UI", 11), anchor="w",
                              padx=S(10), pady=S(3), cursor="hand2")
                vl = tk.Label(box, text=val, bg=bg, fg=self.FG, font=self.value_font(val), anchor="w",
                              padx=S(10), pady=S(3), cursor="hand2")
                fl.grid(row=r, column=0, sticky="nswe")       # T-936: a faixa da linha cheia, mesmo com o simbolo
                vl.grid(row=r, column=1, sticky="nswe")
                for w in (fl, vl):
                    w.bind("<Button-1>", lambda _e, k=key: self.on_row_click(k))
                    w.bind("<Enter>", lambda _e, k=key: self._row_hover(k, True))
                    w.bind("<Leave>", lambda _e, k=key: self._row_hover(k, False))
                self.ctrl_cells[key] = (fl, vl, bg)
        self._paint_rows()
        self._layout_ctrl_cols()

    PS_SYMBOLS = set("✕○□△")

    def value_font(self, text):
        """T-936 (L18): simbolo do PS3 sozinho na celula = Segoe UI Symbol (os quatro do mesmo tamanho)."""
        return ("Segoe UI Symbol", 11) if text in self.PS_SYMBOLS else ("Segoe UI Semibold", 11)

    def _layout_ctrl_cols(self, *_):
        """T-932: duas colunas lado a lado quando cabem; na janela estreita, uma embaixo da outra (a aba rola)."""
        boxes = getattr(self, "_ctrl_boxes", [])
        if not boxes:
            return
        self.ctrl_list.update_idletasks()
        avail = self.ctrl_list.winfo_width()
        need = sum(b.winfo_reqwidth() for b in boxes) + S(14) * len(boxes)
        one = len(boxes) > 1 and 1 < avail < need
        if one == getattr(self, "_ctrl_one_col", None) and all(b.grid_info() for b in boxes):
            return
        self._ctrl_one_col = one
        self.ctrl_list.columnconfigure(1, weight=0 if one else 1, uniform="" if one else "controls")
        for i, b in enumerate(boxes):
            b.grid_configure(row=i if one else 0, column=0 if one else i, sticky="nw" if one else "new",   # T-936 (L20)
                             pady=(0, S(12)) if one and i < len(boxes) - 1 else 0)

    def _row_hover(self, key, on):
        if key == self.ctrl_wait:
            return
        fl, vl, bg = self.ctrl_cells[key]
        for w in (fl, vl):
            w.configure(bg=(identidade.HOVER_LINHA if identidade.TEMA_ATIVO else self.HOVER_C) if on else bg)

    def _paint_rows(self):
        kb = self._show_kind() == "teclado"
        for key, (fl, vl, bg) in self.ctrl_cells.items():
            on = key == self.ctrl_wait
            for w in (fl, vl):
                w.configure(bg=self.SEL_C if on else bg, fg=self.SEL_FG if on else self.FG)
            if on:
                vl.configure(text=t("aperte a tecla…") if kb else t("aperte o botão…"))
        if self.ctrl_wait:
            self.ctrl_hint.configure(text=t("Aperte o botão novo (ou a tecla, no Teclado). Esc ou clicar de novo na "
                                            "linha cancela."))
        elif kb:
            self.ctrl_hint.configure(text=t("Clique numa linha e aperte a tecla nova."))   # T-932: 1 linha curta
        else:
            self.ctrl_hint.configure(text=t("Clique numa linha e aperte o botão novo no controle. Se o botão já tinha "
                                            "outra função, as duas trocam de lugar."))

    def on_row_click(self, key):
        if self.ctrl_wait == key:
            self.cancel_wait()
            return
        self.cancel_wait()
        self.stop_player_detect()                      # T-913: um Detectar de jogador por vez com o remapear
        self.ctrl_wait = key
        self.bind("<KeyPress>", self.on_key)
        if self.pad_reader:
            self.pad_reader.pressed()                  # descarta o que ja estava apertado
        self._paint_rows()

    def cancel_wait(self):
        if self.ctrl_wait is not None:
            self.ctrl_wait = None
            self.unbind("<KeyPress>")
            if hasattr(self, "ctrl_cells"):
                self.build_ctrl_list()

    def poll_pad(self):
        """'Aperte o botao novo': le o controle (XInput e DS4/DualSense por HID) enquanto uma linha espera."""
        try:
            if self.ctrl_wait and self._show_kind() != "teclado":
                got = self.pad_reader.pressed()
                if got:
                    self.ctrl_map = controls.assign(self.ctrl_map, self.ctrl_wait, got[0])
                    self.mark_dirty()
                    self.cancel_wait()
        finally:
            self._pad_id = self.after(40, self.poll_pad)

    def on_key(self, ev):
        if not self.ctrl_wait:
            return None
        if ev.keysym == "Escape":
            self.cancel_wait()
            return "break"
        if self._show_kind() != "teclado":
            return "break"
        name = controls.tk_key_name(ev.keysym)
        if not name:
            return "break"
        self.kb = controls.set_key(self.kb, self.ctrl_wait, name)
        self.kb_dirty = True
        self.mark_dirty()
        self.cancel_wait()
        return "break"

    def reset_controls(self):
        self.cancel_wait()
        if self._show_kind() == "teclado":
            cmd, _w = core.play_command()
            ref = Path(cmd[0]).parent / "keymap.ini" if cmd else None
            if ref and ref.is_file():                  # o keymap.ini que vem com o exe = padrao do port
                self.kb, self.kb_dirty = controls.load_keyboard(ref), True
        else:
            self.ctrl_map = dict(controls.DEFAULT_MAP)
        self.mark_dirty()
        self.build_ctrl_list()

    def change_ui_lang(self, *_):
        """Troca o idioma do launcher: salva tudo e remonta a janela (mesmo processo)."""
        if self.refuse_if_busy(t("Idioma")):                # T-671: remontar a janela largava a montagem sem dono
            self.ui_lang.set(next(n for n in i18n.LANGS if i18n.LANGS[n] == i18n.lang()))
            return
        self.save_all()
        self.st["idioma_launcher"] = i18n.LANGS[self.ui_lang.get()]
        core.save_ui_language(self.st["idioma_launcher"])
        core.save_state(self.st)
        self.restart = True
        self.destroy()

    # ------------------------------------------------------------ Trofeus (T-731)
    TR_STATUS = {"sem_jogo": "Escolha a pasta do seu jogo para ver os troféus.",     # T-936 (L24): o botao fica aqui
                 "sem_trp": "Não achei os troféus do seu jogo. Clique em PREPARAR O JOGO na tela inicial: a lista vem do próprio jogo, que você mesmo escolheu.",
                 "trp_ruim": "Não consegui ler o arquivo de troféus do seu jogo (TROPHY.TRP). Confira se a pasta do jogo está completa."}

    def show_trophies(self):
        """Lista de troféus: o TROPHY.TRP do jogo do usuário (ícone, nome, descrição, tipo) + o progresso que o port grava
        (user/saves/gamedata/trophies). Nada do pacote do jogo é copiado: tudo é lido da pasta dele.
        T-749 (15/11, "extremamente liso"): eram ~500 widgets recriados a cada abertura (1,4-1,7 s de janela
        parada, e a rolagem rasgava). Agora: as linhas são itens do Canvas que rola a página (o Tk só desenha o que
        aparece), refeitas só quando o TRP, o progresso ou o idioma mudam; o TRP (3 MB) é lido numa thread e fica em
        memória; os ícones chegam aos poucos (after) e ficam guardados; tudo já é aquecido ~2,5 s depois de abrir."""
        args = (self.st.get("game_dir") or self.game_var.get(), self.st.get("update_dir"), core.saves_dir())
        info, why = trophies.load(*args, cached_only=True)
        if why == "frio":
            self._tr_load_bg(args)
        else:
            self._draw_trophies(self.pages["Troféus"], info, why)

    def _tr_load_bg(self, args):
        """Lê o TRP numa thread; a lista aparece quando ele chega (ou só aquece o cache, se a aba não está aberta)."""
        if self.__dict__.get("_tr_loading"):
            return
        self._tr_loading = True
        box = []

        def work():
            try:
                res = trophies.load(*args)
            except Exception:                                  # a lista é um favor: um TRP estranho não derruba o launcher
                res = (None, "trp_ruim")
            box.append(res)                                    # a thread só entrega; quem desenha é a thread da janela

        def poll():                                            # 15 ms (a fila do pump passa a cada 150 ms)
            self._tr_poll_id = None
            if box:
                self._trophies_loaded(box[0])
            else:
                self._tr_poll_id = self.after(15, poll)
        self.bg(work)
        poll()

    def _trophies_loaded(self, res):
        self._tr_loading = False
        if self.cur_page == "Troféus" and self.opts.winfo_manager():     # a aba está na tela (mesmo minimizada)
            self._draw_trophies(self.pages["Troféus"], *res)
        elif res[0] is not None:
            self._tr_queue_icons(self._tr_icon_jobs(res[0]))   # aquece os ícones sem desenhar nada

    def _tr_prewarm(self):
        """T-749: pouco depois de abrir o launcher, lê o TRP numa thread e prepara os ícones aos poucos: a 1a abertura da
        aba Troféus já sai pronta."""
        self._tr_prewarm_id = None
        game = self.st.get("game_dir") or self.game_var.get()
        if game:
            self._tr_load_bg((game, self.st.get("update_dir"), core.saves_dir()))

    def _draw_trophies(self, f, info, why):
        lg = "pt" if i18n.lang() == "pt" else "en"
        sig = (why, lg) if info is None else (str(info["path"]), info["stamp"], tuple(sorted(info["got"].items())), lg)
        if sig == self.__dict__.get("_tr_sig") and f.winfo_children():
            return                                             # nada mudou: a aba abre como estava (sem refazer nada)
        self._tr_sig = sig
        for w in f.winfo_children():
            w.destroy()
        f.canvas.delete("tr")                               # as linhas são itens do Canvas da página (abaixo da moldura)
        self._tr_relayout = None
        self._tr_gen = self.__dict__.get("_tr_gen", 0) + 1  # ícone de uma lista velha que chegar atrasado não desenha
        f.canvas.yview_moveto(0)                            # a rolagem de antes não vale para o conteúdo novo
        self._tr_jobs, self._tr_pending = [], 0
        try:
            self._fill_trophies(f, info, why, lg)
        finally:
            f.update_idletasks()
            f._fit()                                        # a barra some se a lista nova cabe

    def _tr_font(self, spec):
        fonts = self.__dict__.setdefault("_tr_fonts", {})
        if spec not in fonts:
            fonts[spec] = tkfont.Font(root=self, font=spec)
        return fonts[spec]

    def _tr_inset(self):
        """(x, y) do texto dentro de um tk.Label padrão (borda + padx/pady): a lista desenhada fica no mesmo pixel."""
        if "_tr_ins" not in self.__dict__:
            p = tk.Label(self)
            px = lambda opt: p.winfo_pixels(str(p.cget(opt)))     # noqa: E731  (o Tk devolve Tcl_Obj, ex. '2')
            bd = px("bd") + px("highlightthickness")
            self._tr_ins = (bd + px("padx"), bd + px("pady"))
            p.destroy()
        return self._tr_ins

    @staticmethod
    def _tr_key(info, tr):
        return str(info["path"]), info["stamp"], tr["id"]

    def _tr_icon(self, key, data):
        """PhotoImage do ícone (reduzido ao quadrado de 56), guardado em memória; False se o PNG não abre."""
        icons = self.__dict__.setdefault("_tr_icons", {})
        if key not in icons:
            try:
                img = tk.PhotoImage(master=self, data=data)
                k = max(1, round(max(img.width(), img.height()) / S(56)))
                img = img.subsample(k) if k > 1 else img
                s60, w, h = S(60), img.width(), img.height()
                if w > s60 or h > s60:                     # o Label cortava o que passa do quadro de 60: corta igual
                    x0, y0 = max(0, -int((s60 - w) / 2)), max(0, -int((s60 - h) / 2))
                    cut = tk.PhotoImage(master=self, width=min(w, s60), height=min(h, s60))
                    cut.tk.call(cut.name, "copy", img.name, "-from", x0, y0, x0 + min(w, s60), y0 + min(h, s60))
                    img = cut
                icons[key] = img
            except tk.TclError:
                icons[key] = False
        return icons[key]

    def _tr_icon_jobs(self, info, place=None):
        jobs = []
        for tr in info["trophies"]:
            if tr["icon"] and not (tr["hidden"] and tr["id"] not in info["got"]):
                key = self._tr_key(info, tr)
                if key not in self.__dict__.get("_tr_icons", {}):
                    jobs.append((key, tr["icon"], place(tr) if place else None))
        return jobs

    TR_ICON_BUDGET = 0.008      # s de ícones por volta do after: a janela continua respondendo enquanto eles chegam

    def _tr_queue_icons(self, jobs):
        self._tr_jobs = list(jobs)
        self._tr_pending = len(self._tr_jobs)
        if self._tr_jobs and not self.__dict__.get("_tr_job_id"):
            self._tr_job_id = self.after(1, self._tr_icon_step)

    def _tr_icon_step(self):
        self._tr_job_id = None
        jobs = self.__dict__.get("_tr_jobs") or []
        end = time.perf_counter() + self.TR_ICON_BUDGET
        while jobs and time.perf_counter() < end:
            key, data, place = jobs.pop(0)
            img = self._tr_icon(key, data)
            if place is not None:
                try:
                    place(img)
                except tk.TclError:                            # a lista foi refeita no meio: o ícone fica no cache
                    pass
        self._tr_pending = len(jobs)
        if jobs:
            self._tr_job_id = self.after(1, self._tr_icon_step)

    def _fill_trophies(self, f, info, why, lg):
        f.columnconfigure(0, weight=1)
        if info is None:
            ttk.Label(f, text=t(self.TR_STATUS[why]), style="Muted.TLabel", wraplength=S(640),
                      justify="left").grid(row=0, column=0, sticky="w", padx=10, pady=14)
            if why == "sem_jogo":                              # T-936 (L24): o botao na propria aba
                ttk.Button(f, text=t("Escolher a pasta do jogo"), command=self.pick_game_trophies).grid(
                    row=1, column=0, sticky="w", padx=10)
            return
        got = info["got"]
        head = ttk.Frame(f); head.grid(row=0, column=0, sticky="we", padx=8, pady=(2, 8))
        head.columnconfigure(0, weight=1)
        ttk.Label(head, text=t("{n} de {m} troféus ({p}%)").format(n=len(got), m=info["total"], p=info["pct"]),
                  font=(identidade.F_TITULO, 13), foreground=self.GOLD).grid(row=0, column=0, sticky="w")
        bar = ttk.Progressbar(head, maximum=max(1, info["total"]), value=len(got))
        bar.grid(row=1, column=0, sticky="we", pady=(6, 4))
        gl = "   ".join(f"{t(trophies.GRADE_NAMES[g])} {a}/{b}" for g, (a, b) in sorted(info["by_grade"].items()) if b)
        ttk.Label(head, text=gl, style="Muted.TLabel").grid(row=2, column=0, sticky="w")
        # T-749: as linhas eram tk.Frame/tk.Label (9 widgets por troféu, ~500 no total); agora são itens do Canvas que já
        # rola a página, logo abaixo da moldura do cabeçalho: o Tk só desenha o que aparece na janela. A conta é a MESMA
        # do grid/pack de antes (mesmo pixel): linha = ícone 60x60 (padx 6/10, pady 6) | nome+descrição (pady 6) |
        # tipo+data à direita (padx 8/12), tudo centrado na altura da linha, 2 px entre linhas (pady=1), margem 8
        cv, gen = f.canvas, self._tr_gen
        f.update_idletasks()                                    # altura do cabeçalho (é o único na moldura)
        ix, iy = self._tr_inset()
        x0, s60, wrap = 8, S(60), S(360)
        col0 = x0 + 6 + s60 + 10
        f_name, f_det, f_side, f_q = ("Segoe UI Semibold", 11), ("Segoe UI", 9), ("Segoe UI Semibold", 9), (identidade.F_TITULO, 18)
        probe = cv.create_text(0, 0, text="Ag", font=f_det, anchor="nw")
        b = cv.bbox(probe)
        fudge = max(0, ((b[3] - b[1]) - self._tr_font(f_det).metrics("linespace")) // 2) if b else 0
        cv.delete(probe)
        fs, fd, fq = self._tr_font(f_side), self._tr_font(f_det), self._tr_font(f_q)
        gh = fs.metrics("linespace") + 2 * iy
        side_h = gh + fd.metrics("linespace") + 2 * iy
        qw, qh = fq.measure("?") + 2 * ix, fq.metrics("linespace") + 2 * iy

        def text_h(item, font):
            b = cv.bbox(item)
            return (b[3] - b[1] - 2 * fudge) if b else self._tr_font(font).metrics("linespace")

        def q_mark(slot_y):
            cv.create_text(x0 + 6 + (s60 - qw) // 2 + ix, slot_y + (s60 - qh) // 2 + iy, text="?", font=f_q,
                           fill=self.OFF_C, anchor="nw", tags="tr")

        def icon(slot_y, img):                                  # int(x / 2): o Tk trunca para zero, como no Label
            cv.create_image(x0 + 6 + int((s60 - img.width()) / 2), slot_y + int((s60 - img.height()) / 2), image=img,
                            anchor="nw", tags="tr")

        rows, slots = [], {}
        y = f.winfo_reqheight() + 1
        for r, tr in enumerate(info["trophies"]):
            have = tr["id"] in got
            hidden = tr["hidden"] and not have
            bg = self.ROW_A if r % 2 == 0 else self.ROW_B
            name = t("Troféu oculto") if hidden else trophies.pick(tr["name"], lg) or t("Troféu {n}").format(n=tr["id"] + 1)
            detail = t("A descrição aparece quando você pega este troféu.") if hidden else trophies.pick(tr["detail"], lg)
            grade = t(trophies.GRADE_NAMES.get(tr["grade"], "Bronze")).upper()
            when, when_c = (trophies.fmt_date(got[tr["id"]], lg), self.OK_C) if have else (t("Bloqueado"), self.OFF_C)
            rect = cv.create_rectangle(x0, y, x0 + 1, y + 1, fill=bg, width=0, tags="tr")
            nm = cv.create_text(0, 0, text=name, font=f_name, fill=self.FG if have else self.MUTED, anchor="nw",
                                justify="left", width=wrap, tags="tr")
            nh = text_h(nm, f_name) + 2 * iy
            dt, dh = None, 0
            if detail:
                dt = cv.create_text(0, 0, text=detail, font=f_det, fill=self.MUTED, anchor="nw", justify="left",
                                    width=wrap, tags="tr")
                dh = text_h(dt, f_det) + 2 * iy
            h = max(s60 + 12, nh + dh + 12, side_h)
            by = y + 6 + (h - 12 - nh - dh) // 2
            cv.coords(nm, col0 + ix, by + iy)
            if dt is not None:
                cv.coords(dt, col0 + ix, by + nh + iy)
            sy = y + (h - side_h) // 2
            g = cv.create_text(0, sy + iy, text=grade, font=f_side, anchor="ne", tags="tr",
                               fill=trophies.GRADE_COLORS.get(tr["grade"], self.MUTED))
            w2 = cv.create_text(0, sy + gh + iy, text=when, font=f_det, fill=when_c, anchor="ne", tags="tr")
            rows.append((rect, g, w2, y, h, sy))
            slot_y = slots[tr["id"]] = y + 6 + (h - 12 - s60) // 2
            img = None if not tr["icon"] or hidden else self.__dict__.get("_tr_icons", {}).get(self._tr_key(info, tr))
            if not tr["icon"] or hidden or img is False:
                q_mark(slot_y)
            elif img is not None:
                icon(slot_y, img)
            y += h + 2

        def place(tr):
            def put(img):
                if self._tr_gen == gen:
                    q_mark(slots[tr["id"]]) if img is False else icon(slots[tr["id"]], img)
            return put

        def relayout():
            w = cv.winfo_width() - 2 * x0
            if w <= 1:
                return
            for rect, g, w2, ry, h, sy in rows:
                cv.coords(rect, x0, ry, x0 + w, ry + h)
                cv.coords(g, x0 + w - 12 - ix, sy + iy)
                cv.coords(w2, x0 + w - 12 - ix, sy + gh + iy)
        self._tr_relayout = relayout
        if not getattr(cv, "_tr_bound", False):                 # a largura muda com a janela: só o lado direito mexe
            cv.bind("<Configure>", lambda _e: self.__dict__.get("_tr_relayout") and self._tr_relayout(), add="+")
            cv._tr_bound = True
        relayout()
        self._tr_queue_icons(self._tr_icon_jobs(info, place))

    # ------------------------------------------------------------ Avancado
    def build_adv(self):
        f = self.pages["Avançado"]
        # T-936 (revisao T-933 L25/L26/L29/L30/L31): blocos Atualizacoes (so o port), Jogo (versao do jogo + DLC), Online,
        # Save e recompensas, Cache (tudo de cache num lugar so, com o que cada um faz), Ajuda e logs (com o Relatar
        # problema) e Reparar (com o atalho). O rodape 'No jogo · F2...' fica so no Inicio (L4).
        f.columnconfigure(0, weight=1)

        def title(row, text, top=8):
            ttk.Label(f, text=text, font=(identidade.F_TITULO, 12), foreground=self.GOLD).grid(
                row=row, column=0, sticky="w", padx=10, pady=(top, 3))

        # T-411: atualizacao do port dentro do launcher (eram .bat de atualizar)
        up = ttk.Frame(f); up.grid(row=0, column=0, sticky="w", padx=10, pady=(0, 6))
        ttk.Label(up, text=t("Atualizações"), font=(identidade.F_TITULO, 12), foreground=self.GOLD).pack(
            side="left", padx=(0, 12))
        # T-666 (item 13): abre o MESMO aviso do Inicio (versao, novidades, Atualizar / Agora nao)
        self.update_btn = ttk.Button(up, text=t("Procurar atualizações"), style="Gold.TButton", command=self.adv_check_updates)
        self.update_btn.pack(side="left")
        # T-936 (L26): o teste e o da conexao com o servidor das ATUALIZACOES (DNS, proxy, HTTPS, relogio; T-532), nao o
        # do online: o nome diz isso e ele fica neste bloco
        self.test_btn = ttk.Button(up, text=t("Testar a conexão das atualizações"), command=self.test_connection)
        self.test_btn.pack(side="left", padx=(10, 0))
        if not updater.has_repo():                    # T-182: sem repositorio do LBP, o bloco de atualizacao nao existe
            up.grid_remove()
        self.update_msg = ttk.Label(f, text=t("Versão instalada: {v}").format(v=updater.installed_version()),
                                    style="Muted.TLabel", wraplength=S(670), justify="left")
        self.update_msg.grid(row=1, column=0, sticky="w", padx=10, pady=(0, S(3)))
        self.update_copy = ttk.Button(up, text=t("Copiar detalhes"), command=self.copy_update_details)   # T-532: so depois de um erro
        self.update_prog = ttk.Progressbar(f, length=520, maximum=1000)
        # T-936 (L25): a versao do JOGO (1.12 + DLC) num bloco proprio, longe da versao do port
        title(3, t("Jogo"))
        vr = ttk.Frame(f); vr.grid(row=4, column=0, sticky="w", padx=10, pady=(0, 4))
        ttk.Label(vr, text=t("Versão do jogo")).pack(side="left")
        self.ver_names = {"1.12": t("01.30 (recomendado)"), "1.00": t("01.30 (sem update)")}
        self.ver_var = tk.StringVar(value=self.ver_names["1.00" if self.st.get("versao") == "1.00" else "1.12"])
        cb = ttk.Combobox(vr, textvariable=self.ver_var, values=list(self.ver_names.values()), state="readonly", width=26)
        cb.pack(side="left", padx=8)
        cb.bind("<<ComboboxSelected>>", self.change_version)
        if identidade.RECURSOS["dlc"]:
            ttk.Button(vr, text=t("Adicionar DLC"), command=self.do_add_dlc).pack(side="left", padx=(4, 0))
        if not identidade.RECURSOS["versao_jogo"]:      # T-182: so existe a 01.30 (o 'sem update' nao tem exe no LBP): a escolha nao faz nada
            for r_ in (3, 4):
                for w_ in f.grid_slaves(row=r_):
                    w_.grid_remove()
            # T-253: no lugar da versao do jogo, a impressao digital da montagem (o que decide o online)
            nivel, imp = core.impressao(core.ROOT, t)
            if nivel:
                title(3, t("Montagem"))
                kw = dict(style="Muted.TLabel") if nivel == "INFO" else dict(foreground=K("#ff8a8a"))
                ttk.Label(f, text="\n".join(imp), wraplength=S(670), justify="left", **kw).grid(
                    row=4, column=0, sticky="w", padx=10, pady=(0, 4))
        # T-709 (14/11): o IP do amigo e o Meu IP (Radmin/LAN virtual) moram aqui, no lugar da aba Online
        i = 5
        # T-182: IP do amigo / Meu IP / Detectar e a frase "o jogo procura a sala sozinho (F3)" eram do All-Stars; o LBP nao
        # tem busca de salas em jogo. A entrada de verdade e o JOGAR ONLINE (dialogo proprio); aqui so fica o log.
        title(i, t("Online (diagnóstico)"))
        ob = ttk.Frame(f)
        ob.grid(row=i + 1, column=0, sticky="we", padx=10)
        self.online_warn = ttk.Label(ob, text="", foreground=K("#ff8a8a"), wraplength=S(660), justify="left")
        self.online_warn.grid(row=3, column=0, columnspan=4, sticky="w")
        self.online_warn.grid_remove()                  # sem erro, a linha nao ocupa espaco (nunca aparece com os campos de IP escondidos)
        # T-742 (15/11): log de diagnostico do online, para quem achar um erro na partida (como o da T-740)
        dk = ("online", "log_diag")
        ttk.Label(ob, text=t("Log de diagnóstico do online")).grid(row=4, column=0, sticky="w", pady=(6, 3))
        ttk.Combobox(ob, textvariable=self.opt_vars[dk], state="readonly", width=21,
                     values=[core.display_value(*dk, o, t) for o in ("nao", "sim")]).grid(row=4, column=1, sticky="w",
                                                                                          padx=8, pady=(6, 3))
        ttk.Label(ob, text=t("Ligue só se achar um erro no online: o jogo grava mais detalhes da rede no user\\logs\\last_run.log da próxima vez que jogar (o arquivo fica maior). Depois mande esse arquivo e desligue."),
                  style="Muted.TLabel", wraplength=S(660), justify="left").grid(row=5, column=0, columnspan=4, sticky="w")
        i += 2

        def rows(row, items):
            box = tk.Frame(f, bg=self.LINE)                 # a cor do quadro aparece como borda e como filete entre linhas
            box.grid(row=row, column=0, sticky="we", padx=10)
            for k, (txt, fn) in enumerate(items):
                ttk.Button(box, text=txt, command=fn, style="Row.TButton").pack(
                    fill="x", padx=1, pady=(1, 1 if k == len(items) - 1 else 0))
            return box

        # T-936 (L30): tudo de cache num lugar, e cada linha diz o que faz. O 'Guardar cache entre partidas' veio do
        # Carregamento ([carga] guardar_cache, o mesmo ini)
        title(i, t("Cache"))
        ck = ("carga", "guardar_cache")
        if ck not in self.opt_vars:
            v = tk.StringVar(value=core.display_value(*ck, self.vals[ck], t))
            v.trace_add("write", self.mark_dirty)
            self.opt_vars[ck] = v
        cr = ttk.Frame(f); cr.grid(row=i + 1, column=0, sticky="w", padx=10, pady=(0, 6))
        ttk.Label(cr, text=t("Guardar cache entre partidas")).pack(side="left")
        self._help(cr, LOAD_HELP[ck]).btn.pack(side="left", padx=(S(5), 0))
        opts = next(s_[3] for s_ in core.SETTINGS if (s_[0], s_[1]) == ck)
        ttk.Combobox(cr, textvariable=self.opt_vars[ck], state="readonly", width=21,
                     values=[core.display_value(*ck, o, t) for o in opts]).pack(side="left", padx=8)
        if not identidade.RECURSOS["guardar_cache"]:    # T-182: o hdd1 do LBP so tem pastas vazias (cache/ e output/): nada para guardar
            cr.grid_remove()
        rows(i + 2, ((t("Limpar o cache do jogo (user\\cache): o jogo refaz na próxima vez que jogar"), self.clear_cache),
                     (t("Limpar cache de shaders: compila de novo da próxima vez que jogar (alguns minutos)"), self.clear_shaders),
                     (t("Recompilar shaders agora: compila todos antes de jogar"), self.recompile_shaders)))
        i += 3
        title(i, t("Ajuda e logs"))
        rows(i + 1, ((t("Abrir a pasta user\\ (saves, cache, logs)"), lambda: self.open_dir(core.USER_DIR)),
                     (t("Ver o último log (user\\logs\\last_run.log)"), self.open_last_log),
                     (t("Ver o log do online (user\\logs\\online.log)"), lambda: self.open_file(core.logs_dir() / online.LOG_NAME)),
                     *self._guia_online(),
                     # T-936 (L31): o Relatar problema aqui tambem (o mesmo do canto do Inicio)
                     ("⚑  " + t("Relatar problema (junta os logs, sem dados pessoais)"), self.report_problem)))
        i += 2
        title(i, t("Reparar"))
        rows(i + 1, ((t("Abrir o assistente de configuração"), lambda: self.start_wizard(first=False)),
                     # T-936 (L29): o atalho saiu de 'Ajuda e logs'
                     (t("Criar atalho direto para o jogo (área de trabalho e pasta do port)"), self.make_shortcut)))
        if self.bats_moved:
            self.update_msg.configure(text=t("Atalhos .bat antigos guardados em user\\bat_antigos (agora é tudo pelo launcher)."))

    def adv_check_updates(self):
        """T-666 (item 13): o botao do Avancado nao baixa direto; abre o mesmo aviso do Inicio (ou diz que ja esta na
        versao mais nova)."""
        if self._latest and self._latest["newer"]:
            self.ask_update(self._latest)
            return
        if (core.ROOT / ".git").exists():
            self._upd_ui(None, t("Esta é a pasta de desenvolvimento (git): atualize pelo git, não pelo launcher."), details=False)
            return
        self.update_msg.configure(text=t("Procurando versão nova..."))

        def then(info):
            if info is None:
                self.log(self._check_failed_msg(detail=True))
            self._upd_ui(info, self._check_failed_msg())
            if info and info["newer"]:
                self.ask_update(info)
            elif info:
                messagebox.showinfo(t("Atualizar"), t("Você já está na versão mais nova ({v}).").format(v=info["current"]))
        self._check_latest(then)

    # ------------------------------------------------------------ atualizacao e versao (T-411)
    def change_version(self, *_):
        v = next(k for k, n in self.ver_names.items() if n == self.ver_var.get())
        if v == "1.12":
            self.st.pop("versao", None)
        else:
            self.st["versao"] = v
        core.save_state(self.st)
        self.refresh_status()

    def change_channel(self, *_):
        """T-656: Normal / Experimental (grava no port_settings.ini) e ja olha de novo qual versao ha nesse canal."""
        v = next(k for k, n in self.chan_names.items() if n == self.chan_var.get())
        if not updater.set_channel(v):           # codex #10455: sem gravar, a tela volta ao canal que vale e nao consulta
            self.chan_var.set(self.chan_names[updater.channel()])
            messagebox.showerror(t("Salvar"), t("Não consegui salvar as configurações. A pasta do port está protegida (somente leitura, OneDrive ou antivírus)? Mova o port para uma pasta sua, como C:\\Jogos."))
            return
        self._latest = None
        self.home_update_click()

    def check_updates(self):
        if self.__dict__.get("_prep_busy"):        # T-514: nao troca src/ e kit/ no meio da montagem
            messagebox.showwarning(t("Atualizar"), t("Espere o PREPARAR O JOGO terminar antes de atualizar."))
            return
        if self.refuse_if_busy(t("Atualizar")):             # T-671: nem durante o botao 5, instalar ou DLC
            return
        self._upd_busy = True
        self._upd_error = None                       # T-532: o jogo aberto nao recusa mais; o atualizador baixa e espera ele fechar
        self.update_copy.pack_forget()
        self.home_upd_copy.place_forget()
        self.update_btn.state(["disabled"])
        if self.__dict__.get("chan_cb"):            # codex #10456: o canal nao muda no meio de uma atualizacao
            self.chan_cb.state(["disabled"])
        self.home_upd_btn.configure(state="disabled")
        self.update_prog["value"] = 0
        self.update_prog.grid(row=2, column=0, sticky="we", padx=10, pady=(0, S(6)))

        def say(s):                                    # a mesma linha no Avancado e no canto do menu
            self.log_q.put(("ui", lambda: (self.update_msg.configure(text=s),
                                           self.home_upd_lbl.configure(text=s))))

        speed = {"t0": None, "g0": 0}

        def prog(i, n, got, total):
            now_ = time.monotonic()
            if speed["t0"] is None:                  # velocidade desde o primeiro pedaco (depois de continuar, so o que veio agora)
                speed["t0"], speed["g0"] = now_, got
            dt = now_ - speed["t0"]
            rate = f" ({(got - speed['g0']) / 1048576 / dt:.1f} MB/s)" if dt >= 1 and got > speed["g0"] else ""
            frac = ((i - 1) + (min(got / total, 1) if total else 0.5)) / n
            mb = f"{got / 1048576:.1f}" + (f" / {total / 1048576:.1f} MB" if total else " MB")
            self.log_q.put(("ui", lambda: (self.update_prog.configure(value=int(frac * 1000)),
                                           self.update_msg.configure(text=f"{t('Baixando')} {mb}{rate}"))))

        def run():
            try:
                done, msg, rebuild = updater.run(log=lambda s: say(t(s) if s in i18n.EN else s), progress=prog)
                if rebuild:                            # T-510: fica gravado; so sai quando o PREPARAR O JOGO montar de novo
                    # T-735 (P4): o caso diz quanto a montagem leva; dois updates seguidos ficam com o mais longo
                    antes = self.st.get("montagem_tipo") if self.st.get("montagem_pendente") else ""
                    self.st["montagem_pendente"] = True
                    self.st["montagem_tipo"] = updater.worst_kind(antes, rebuild if isinstance(rebuild, str) else "port")
                    core.save_state(self.st)
                moved = cleanup.clean()
                txt = t(msg) if not done else t("Pronto: {n} atualização(ões) aplicada(s).").format(n=len(done))
                if rebuild == "jogo":
                    txt += " " + t("O código do jogo mudou: quando o launcher reabrir, clique em MONTAR DE NOVO; o jogo é recompilado inteiro (demora como na primeira vez).")
                elif rebuild:
                    txt += " " + t("O código do port mudou: quando o launcher reabrir, clique em MONTAR DE NOVO; só o que mudou é recompilado (costuma levar poucos minutos).")
                elif done:
                    txt += " " + t("Só o launcher e os textos mudaram: não precisa montar o jogo de novo.")
                if done:
                    txt += " " + t("Reiniciando o launcher...")
                if moved:
                    txt += " " + t("Atalhos .bat antigos guardados em user\\bat_antigos (agora é tudo pelo launcher).")
                say(txt)
                if done:                               # 30/10: reabre sozinho com o codigo novo
                    self.log_q.put(("ui", lambda: self.after(2500, self.relaunch)))
            except updater.CheckError as e:                # T-511: a frase traduzida + o erro técnico no log
                self.log(f"{t('Não atualizou:')} {e.detail}")
                say(f"{t('Não atualizou:')} {t(e.msg)}")
                self._update_failed(e)
            except (OSError, ValueError, zipfile.BadZipFile, http.client.HTTPException) as e:
                self.log(f"{t('Não atualizou:')} {type(e).__name__}: {e}")
                if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)):
                    say(f"{t('Não atualizou:')} {t(updater.explain(e))}")   # T-514: rede no meio do download: a frase, nao o erro cru
                else:
                    say(f"{t('Não atualizou:')} {e}")
                self._update_failed(e)
            except Exception as e:                     # T-514: nada de botao desabilitado sem mensagem
                say(f"{t('Não atualizou:')} {type(e).__name__}: {e}")
                self._update_failed(e)
            finally:
                self._upd_busy = False
                self.log_q.put(("ui", lambda: (self.update_btn.state(["!disabled"]), self.update_prog.grid_remove(),
                                               self.__dict__.get("chan_cb") and self.chan_cb.state(["!disabled"]),
                                               self.home_upd_btn.configure(state="normal"), self.refresh_status())))
        self.bg(run)

    def _update_failed(self, err):
        """T-532: o erro fica guardado e o botao 'Copiar detalhes' aparece ao lado da mensagem."""
        self._upd_error = err
        self.log_q.put(("ui", lambda: (self.update_copy.pack(side="left", padx=(0, 6)),
                                       self._place_update_copy())))

    def copy_update_details(self):
        """Copia versao, Python/OpenSSL, proxy, relogio, o erro e o fim de user\\logs\\atualizador.log (sem senhas)."""
        self.clipboard_clear()
        self.clipboard_append(updater.details_text(core.ROOT, getattr(self, "_upd_error", None)))
        self.update_msg.configure(text=t("Detalhes copiados. Cole no relato (botão Relatar problema)."))

    def test_connection(self):
        """T-532: mostra POR QUE a atualizacao nao chega (DNS, proxy, HTTPS, relogio, download) numa janela."""
        self.test_btn.state(["disabled"])
        self.update_msg.configure(text=t("Testando a conexão..."))

        def run():
            try:
                ok, lines, verdict = updater.test_connection(core.ROOT)
            except Exception as e:                  # o teste nunca derruba o launcher
                ok, lines, verdict = False, [f"{type(e).__name__}: {e}"], f"{type(e).__name__}: {e}"
            text = "\n".join(lines)
            self.log_q.put(("ui", lambda: (self.test_btn.state(["!disabled"]),
                                           self.update_msg.configure(text=t(verdict)),
                                           self._show_text(t("Resultado do teste de conexão"), t(verdict), text))))
        self.bg(run)

    def _show_text(self, title, head, body):
        d = tk.Toplevel(self)
        core.apply_window_icon(d)
        d.title(title)
        d.configure(bg=self.BG)
        d.transient(self)
        tk.Label(d, text=head, font=("Segoe UI Semibold", 11), bg=self.BG, fg=self.GOLD, wraplength=S(620),
                 justify="left").pack(anchor="w", padx=S(16), pady=(S(14), S(6)))
        box = tk.Text(d, width=92, height=16, font=("Consolas", 9), bg=self.BG2, fg=self.FG, wrap="word")
        box.insert("1.0", body)
        box.configure(state="disabled")
        box.pack(padx=S(16), fill="both", expand=True)
        row = tk.Frame(d, bg=self.BG)
        row.pack(fill="x", padx=S(16), pady=S(12))

        def copy():
            self.clipboard_clear()
            self.clipboard_append(head + "\n\n" + body)
            self.update_msg.configure(text=t("Detalhes copiados. Cole no relato (botão Relatar problema)."))
        ttk.Button(row, text=t("Copiar detalhes"), command=copy).pack(side="left")
        ttk.Button(row, text=t("Fechar"), command=d.destroy).pack(side="right")
        d.lift()

    def _needs_rebuild(self):
        cmd, _which = core.play_command(state=dict(self.st))
        return bool(cmd) and core.exe_stale(cmd[0], state=self.st)

    def relaunch(self):
        """Abre um launcher novo (processo novo, que carrega os .py atualizados) e fecha este."""
        try:
            self.save_all()
        except Exception:
            pass
        try:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())] + sys.argv[1:], cwd=str(core.ROOT),
                             env=dict(os.environ, PORT_LAUNCHER_RELAUNCH="1"))    # T-671: espera este fechar
        except OSError as e:
            self.update_msg.configure(text=f"{t('Feche e abra o launcher de novo para usar o que mudou.')} ({e})")
            return
        self.restart = False
        self.destroy()

    def open_dir(self, d):
        Path(d).mkdir(parents=True, exist_ok=True)
        os.startfile(str(d))

    def _guia_online(self):
        """T-236: a linha do guia so aparece se o guia veio junto. O pacote o leva na raiz (.txt); no projeto, docs/."""
        g = core.ROOT / "COMO_JOGAR_ONLINE.txt"
        if not g.is_file():
            g = core.ROOT / "docs" / "COMO_JOGAR_ONLINE_RADMIN.md"
        return [(t("Abrir o guia de jogar com amigo"), lambda: self.open_file(g))] if g.is_file() else []

    def open_file(self, p):
        if Path(p).exists():
            try:
                os.startfile(str(p))
            except OSError:                        # T-514: .md/.log sem programa associado (Windows limpo): Bloco de Notas
                subprocess.Popen(["notepad.exe", str(p)])
        else:
            messagebox.showinfo(t("Avançado"), f"{t('Ainda não existe:')} {p}")

    def open_last_log(self):
        self.open_file(core.last_log())

    def set_window_icon(self):
        """Icone do jogo do usuario (user\lbp.ico, gerado do ICON0) na janela, na barra de tarefas e em todas as
        caixas de dialogo (default=), no lugar da pena do Tk."""
        if self._icon_set:
            return
        ico = core.window_icon_path()
        if ico is None and hasattr(self, "game_var"):
            ico = self.make_icon()
        try:
            if ico and Path(ico).is_file():
                self.iconbitmap(default=str(ico))
                self._icon_set = True
        except tk.TclError:
            pass

    def make_icon(self):
        """user\\lbp.ico a partir do ICON0 (320x176) do jogo do usuario: reduzido a 256 de largura e centralizado
        num quadrado transparente de 256x256. None se nao houver ICON0."""
        src = core.game_art(self.game_var.get()).get("icon")
        if not src:
            return None
        try:
            img = tk.PhotoImage(file=str(src))
            small = img.zoom(4).subsample(5) if img.width() > 256 else img
            sq = tk.PhotoImage(width=256, height=256)
            sq.tk.call(sq, "copy", small, "-to", (256 - small.width()) // 2, (256 - small.height()) // 2)
            dest = core.shortcut_icon_path()
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".png")
            sq.write(str(tmp), format="png")
            dest.write_bytes(core.ico_from_png(tmp.read_bytes()))
            tmp.unlink()
            return dest
        except (tk.TclError, OSError):
            return None

    def make_shortcut(self):
        icon = self.make_icon()
        if not core.play_command()[0]:                          # T-632: o atalho pula o launcher; so depois do Preparar
            messagebox.showwarning(t("Atalho"), t("Ainda não há exe: faça a página Preparar primeiro."))
            return
        msgs = []
        for cmd, lnk in core.game_shortcut_commands(lang=i18n.lang(), icon=icon):
            r = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            msgs.append(f"{t('Criado:')} {lnk}" if r.returncode == 0 else f"{t('Não consegui criar o atalho:')}\n{r.stderr}")
        messagebox.showinfo(t("Atalho"), "\n".join(msgs))

    def clear_cache(self):
        if messagebox.askyesno(t("Cache"), t("Apagar user\\cache? O jogo refaz o cache na próxima vez que jogar.")):
            core.clear_cache()

    def _exe(self):
        cmd, _which = core.play_command()
        if not cmd:
            messagebox.showwarning(t("Avançado"), t("Ainda não há exe: faça a página Preparar primeiro."))
        return cmd[0] if cmd else None

    def clear_shaders(self):
        exe = self._exe()
        if exe and messagebox.askyesno(t("Cache"), t("Apagar o cache de shaders? Da próxima vez que jogar eles são compilados de novo (alguns minutos).")):
            core.clear_shader_cache(exe)

    def recompile_shaders(self):
        exe = self._exe()
        if not exe:
            return
        if not core.supports_precompile(exe):
            messagebox.showinfo(t("Avançado"), t("Este exe ainda não pré-compila shaders (entra num próximo build)."))
            return
        self._launch(None, only_shaders=True)

    # ------------------------------------------------------------ jogar
    # ------------------------------------------------------------ Online (T-411)
    def online_fields(self):
        return [self.opt_vars[k].get().strip() for k in online.KEYS]          # apelido, IP do amigo, meu IP

    def build_online_vars(self):
        """T-709 (14/11): a aba Online saiu das Opcoes. Apelido (botao do Inicio) e IPs (Avancado) guardam os
        valores aqui, como as outras opcoes, e vao ao ini pelo save_all."""
        for sec, key, _label, _opts, _default, _var in core.SETTINGS:
            if sec == "online":
                v = tk.StringVar(value=core.display_value(sec, key, self.vals[(sec, key)], t))
                v.trace_add("write", self.mark_dirty)
                self.opt_vars[(sec, key)] = v

    def refresh_online_warn(self):
        """Erros dos IPs (so no Avancado); o apelido invalido e tratado na janela do Inicio."""
        _nick, amigo, meu = self.online_fields()
        bad = [t(p) for p in online.problems("Aaa", meu, amigo)] if (amigo or meu) else []
        if getattr(self, "online_warn", None) is not None and self.online_warn.winfo_exists():
            self.online_warn.configure(text="\n".join(bad))
            (self.online_warn.grid if bad else self.online_warn.grid_remove)()     # T-936 (L28)

    # ------------------------------------------------------------ apelido no Inicio (T-709)
    def nick_chip_text(self):
        """(nome mostrado, cor, texto do botao): sem apelido valido, 'Sem apelido' em cor de aviso."""
        nick = self.opt_vars[("online", "nick")].get().strip()
        if core.valid_nick(nick):
            return nick, self.CHIP_NICK, t("Mudar apelido")
        return t("Sem apelido"), self.CHIP_WARN, t("Definir apelido")

    def refresh_nick_chip(self, *_):
        name = getattr(self, "home_nick_name", None)
        if name is not None and name.winfo_exists():
            txt, color, btn = self.nick_chip_text()
            name.configure(text=txt, fg=color)
            self.home_nick_btn.configure(text=btn)
            self._fit_soon()

    def _fit_soon(self):
        """Um unico ajuste do painel do apelido por vez (e cancelado no destroy)."""
        if getattr(self, "_fit_job", None) is None:
            self._fit_job = self.after_idle(self._fit_run)

    def _fit_run(self):
        self._fit_job = None
        self.fit_nick_box()

    def fit_nick_box(self):
        """O painel do apelido nunca passa do filete dourado do menu: sem espaco esconde o rotulo 'Apelido:', e sem
        espaco ainda corta o nome com '...' (o nome completo continua no ini e no botao Mudar apelido)."""
        box, name = getattr(self, "home_nick_box", None), getattr(self, "home_nick_name", None)
        if box is None or not box.winfo_exists() or self._nick_fitting:
            return
        self._nick_fitting = True
        try:
            full, _color, _btn = self.nick_chip_text()   # _btn: o texto inteiro do botao (o lapis e so sem espaco)
            lbl = self.home_nick_lbl
            if not lbl.winfo_manager():
                lbl.pack(side="left", padx=(S(10), S(6)), before=name)
            name.configure(text=full)
            name.pack_configure(padx=(0, S(8)))
            self.home_nick_btn.configure(text=_btn)
            self.update_idletasks()
            bar = self.home_upd_btn.master
            if updater.has_repo():
                borda = bar.winfo_x() - S(10)
            else:                                      # T-182: sem Atualizar o painel vai ate a margem direita do canvas
                borda = self.canvas.winfo_x() + self.canvas.winfo_width() - S(18)
            avail = borda - self.canvas.winfo_x() - S(self.PANEL_W) - S(8)   # T-936: o Inicio pode estar centrado
            if avail <= S(120):
                return                                     # janela ainda sem tamanho
            if box.winfo_reqwidth() > avail:               # T-936 (L2): primeiro o botao vira um lapis
                self.home_nick_btn.configure(text="✎")
                self.update_idletasks()
            if box.winfo_reqwidth() > avail:               # depois sai o 'Apelido:', mas o nome guarda a margem
                lbl.pack_forget()
                name.pack_configure(padx=(S(10), S(8)))
                self.update_idletasks()
            n = len(full)
            while box.winfo_reqwidth() > avail and n > 3:
                n -= 1
                name.configure(text=full[:n] + "…")
                self.update_idletasks()
        finally:
            self._nick_fitting = False

    def edit_nick(self):
        """Janela pequena: valida (core.valid_nick), salva no ini e mostra o erro sem fechar se o apelido nao servir."""
        var = self.opt_vars[("online", "nick")]
        w = tk.Toplevel(self)
        core.apply_window_icon(w)
        w.title(t("Apelido"))
        w.configure(bg=self.BG)
        w.resizable(False, False)
        w.transient(self)
        tk.Label(w, text=t("Seu apelido no online (o nome que os outros jogadores veem):"), bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 11), wraplength=S(380), justify="left").pack(padx=S(20), pady=(S(18), S(8)), anchor="w")
        ev = tk.StringVar(value=var.get().strip() or online.default_nick())
        ent = ttk.Entry(w, textvariable=ev, width=28)
        ent.pack(padx=S(20), anchor="w")
        err = tk.Label(w, text="", bg=self.BG, fg=K("#ff8a8a"), font=("Segoe UI", 10), wraplength=S(380), justify="left")
        err.pack(padx=S(20), pady=(S(6), 0), anchor="w")
        self._nick_dlg = (w, ev, err)

        def ok(_e=None):
            nick = ev.get().strip()
            if not core.valid_nick(nick):
                err.configure(text=t("Apelido inválido: 3 a 16 letras, números, - ou _, começando por letra."))
                return
            var.set(nick)
            if self.save_all() is not False:
                self.refresh_nick_chip()
                w.destroy()
        self._nick_ok = ok
        row = ttk.Frame(w)
        row.pack(padx=S(20), pady=(S(12), S(16)), anchor="e")
        ttk.Button(row, text=t("Cancelar"), command=w.destroy).pack(side="right", padx=(S(8), 0))
        ttk.Button(row, text=t("Salvar"), style="Gold.TButton", command=ok).pack(side="right")
        ent.bind("<Return>", ok)
        w.bind("<Escape>", lambda _e: w.destroy())
        w.update_idletasks()
        w.geometry("+%d+%d" % (self.winfo_rootx() + (self.winfo_width() - w.winfo_width()) // 2,
                               self.winfo_rooty() + (self.winfo_height() - w.winfo_height()) // 3))
        try:
            w.grab_set()
        except tk.TclError:
            pass
        ent.focus_set()
        ent.select_range(0, "end")

    def detect_my_ip(self):
        ip = online.detect_my_ip()
        if ip:
            self.opt_vars[("online", "meu_ip")].set(ip)
        else:
            messagebox.showwarning(t("Online"), t("Não achei o IP da rede local nem de uma VPN de jogos (LAN virtual). Ligue a VPN e digite o seu IP."))

    def confirm(self, title, msg, yes, no=None, alt=None):
        """T-529 (item 6): pergunta com os botoes no idioma do launcher (o Sim/Nao do Windows segue o idioma do sistema)."""
        res = {"ok": False}
        w = tk.Toplevel(self)
        core.apply_window_icon(w)
        w.title(title)
        w.configure(bg=self.BG)
        w.resizable(False, False)
        w.transient(self)
        tk.Label(w, text=msg, bg=self.BG, fg=self.FG, font=("Segoe UI", 11), wraplength=S(420), justify="left").pack(
            padx=S(20), pady=(S(18), S(12)), anchor="w")
        row = ttk.Frame(w)
        row.pack(padx=S(20), pady=(0, S(16)), anchor="e")

        def done(v):
            res["ok"] = v
            w.destroy()
        ttk.Button(row, text=yes, style="Gold.TButton", command=lambda: done(True)).pack(side="left", padx=(0, 8))
        if alt:                                            # T-666 (item 1): 2a acao (ex.: Baixar de novo / Como resolver)
            ttk.Button(row, text=alt[0], command=lambda: done("alt")).pack(side="left", padx=(0, 8))
        ttk.Button(row, text=no or t("Agora não"), command=lambda: done(False)).pack(side="left")
        w.protocol("WM_DELETE_WINDOW", lambda: done(False))
        w.bind("<Escape>", lambda _e: done(False))
        w.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - w.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - w.winfo_height()) // 3
        w.geometry(f"+{max(0, x)}+{max(0, y)}")
        w.grab_set()
        self.wait_window(w)
        if res["ok"] == "alt":
            alt[1]()
            return False
        return res["ok"]

    def _play_blocked(self):
        """T-666 (item 1, issue #4): o JOGAR nao acha o exe. Em vez de 'falta preparar (só na primeira vez)', nomeia a
        peca que falta (motivo em codigo: core.play_problem, T-665) e oferece a acao certa."""
        prob = core.play_problem(state=dict(self.st))
        code, detail = prob if prob else ("sem_exe", None)
        if code == "dir_sumiu":
            if self.confirm(t("Jogar"), t("A pasta da versão 01.30 sumiu (foi movida ou apagada):\n{pasta}\nEscolha onde ela está agora ou baixe de novo (~1,1 GB).").format(pasta=detail or ""),
                            t("Escolher pasta"), alt=(t("Baixar de novo"), self._redo_update)):
                self.do_check_update()
            return
        if code == "sem_exe" and self._exe_sumiu():
            if self.confirm(t("Jogar"), t("O arquivo do jogo (LittleBigPlanet.exe) sumiu. O antivírus do Windows costuma apagar programas novos logo depois de montados. Abra Segurança do Windows → Histórico de proteção, restaure e clique em Montar de novo."), t("Montar de novo"),
                            alt=(t("Como resolver"), lambda: messagebox.showinfo(t("Jogar"), t("Como restaurar o arquivo do jogo:\n\n1. Abra o menu Iniciar e digite Segurança do Windows.\n2. Entre em Proteção contra vírus e ameaças → Histórico de proteção.\n3. Procure o item com LittleBigPlanet.exe e escolha Restaurar.\n4. Para não acontecer de novo, em Configurações de proteção contra vírus e ameaças → Exclusões, adicione a pasta do port.\n\nDepois clique em Montar de novo. O jogo é montado do seu disco; nada é baixado do jogo.")))):
                self.show_opts("Preparar")
                self.prep_all()
            return
        why = core.play_diagnosis(state=dict(self.st), t=t)
        if code == "elf_falta":
            if self.confirm(t("Jogar"), why, t("Refazer o passo da 01.30"), alt=(t("Escolher pasta"), self.do_check_update)):
                self._redo_update()
            return
        if self.confirm(t("Jogar"), why or t("Falta preparar o jogo com a sua cópia (só na primeira vez)."), t("Preparar agora")):
            self.show_opts("Preparar")

    def _exe_sumiu(self):
        """T-666 (item 1): ja houve montagem (a pasta do build existe) mas o exe nao esta la. O antivirus do Windows
        apaga programas recem-montados; dizer isso vale mais que 'falta preparar (só na primeira vez)'."""
        for d in core.BUILD112_DIRS + core.BUILD100_DIRS:
            p = core.ROOT / d
            if p.is_dir() and not core.game_exe(p):
                return True
        return False

    def _redo_update(self):
        """T-666 (itens 1 e 2): refaz o passo da 1.12 do zero (a pasta sumiu, falta o .elf ou a pessoa quer baixar)."""
        for k in ("update_dir", "update_pulado", "update_perguntado"):
            self.st.pop(k, None)
        core.save_state(self.st)
        self.show_opts("Preparar")
        self.prep_all()

    def _launch(self, lan, only_shaders=False, extra_env=None):
        if self.__dict__.get("_launching"):           # T-514: 2o clique enquanto abre/compila shaders nao abre outro
            return
        if self.refuse_if_busy(t("Jogar")):                 # T-671: o exe pode estar sendo montado/trocado agora
            return
        if self.dirty:
            self.save_all()
        game = self.game_var.get()
        if not game:
            messagebox.showwarning(t("Jogar"), t("Escolha a pasta do seu jogo na página Início."))
            return
        if not core.play_command(state=dict(self.st))[0]:   # T-514: ainda não montou -> leva ao Preparar
            self._play_blocked()                            # T-666 (item 1): diz a peca que falta e oferece a acao certa
            return
        if self._needs_rebuild():                  # T-510: nunca abre o motor antigo depois de um update do kit
            if self.confirm(t("Jogar"), t("Versão nova do port instalada: falta montar o jogo de novo uma vez."), t("Montar agora")):
                self.show_opts("Preparar")
                self.prep_all()
            return
        if not self.simular:                        # T-903: kit montado antes do anexo existir; sem ele o jogo pula o filme
            ffmpeg_dlls.before_play(log=self.log)
        # jogo anterior ainda aberto (deste launcher ou de outro jeito): o 2o 'acquire local' esperaria a vaga dele
        # (claude-otim #5320) e o botao ficaria parado. Pergunta, fecha e espera ele sumir.
        old = core.running_games()
        if old:
            if not self.confirm(t("Jogar"), t("O jogo anterior ainda está aberto. Fechar e abrir de novo?"), t("Fechar e abrir")):
                return
        vals = core.load_settings()
        say = lambda s: self.log_q.put(("play", s))   # noqa: E731
        self.play_msg.configure(text=t("Abrindo o jogo..."))
        # T-702: o online vai pelo proprio Jogar (apelido da pagina Online); a sala se cria/procura no F3 do jogo

        self._launching = True

        def run():
            try:
                if old:                                # um jogo D3D12 leva ate ~35 s para sumir depois do kill (#5134)
                    say(t("Fechando o jogo anterior..."))
                    if not core.close_games(old, wait_s=60):
                        say(t("Não consegui fechar o jogo anterior. Feche-o e tente de novo."))
                        return
                    say(t("Abrindo o jogo..."))
                self.shc_control = ctl = {}
                _p, which, _tag = core.launch_game(game, vals, lan, only_shaders=only_shaders, extra_env=extra_env,
                                                   tag="launcher-online" if extra_env else None,
                                                   progress=lambda n, m: self.log_q.put(("shc", (n, m))), control=ctl,
                                                   on_tier1=lambda: self.log_q.put(("tier1", None)))
                self.game_proc = _p
                if ctl.get("action") == "cancel":
                    return
                if only_shaders:
                    say(t("Shaders prontos."))
                    self.ui(self.auto_shortcut_later)          # T-919: os shaders acabaram agora (antes so no Preparar/abertura)
                else:
                    rc = self._died_at_start(_p)
                    if rc is not None:
                        say(t("O jogo fechou logo ao abrir (código {c}). Veja user\\logs\\last_run.log.").format(c=rc))
                    else:
                        say(f"{t('Jogo aberto')}. Log: user\\logs\\last_run.log"
                            + (" " + t("Os shaders restantes continuam em segundo plano.") if ctl.get("action") == "background" else ""))
                        # T-919: o 1o Jogar e quem termina os shaders; a tentativa do Preparar e a da abertura vieram cedo
                        # demais e nada tentava de novo ate reabrir o launcher. Shaders ainda em segundo plano: o
                        # direct_play_ready diz 'shaders' e a proxima abertura do launcher cria.
                        self.ui(self.auto_shortcut_later)
            except (ValueError, FileNotFoundError, RuntimeError) as e:
                say(f"{t('Não abriu:')} {e}")
            except Exception as e:                         # T-514: TimeoutExpired, PermissionError... nunca fica mudo
                say(f"{t('Não abriu:')} {type(e).__name__}: {e}")
            finally:
                self._launching = False
        self.bg(run)

    START_CHECK_S = 4.0

    def _died_at_start(self, proc, sleep=time.sleep):
        """T-514: falta de DLL, quarentena do antivirus, placa sem D3D12: o exe sai em menos de 4 s. Codigo de saida ou None."""
        poll = getattr(proc, "poll", None)
        if poll is None:
            return None
        waited = 0.0
        while waited < self.START_CHECK_S:
            rc = poll()
            if rc is not None:
                return rc
            sleep(0.25)
            waited += 0.25
        return None

    def play_online_lbp(self):
        """LBP1 (T-161): JOGAR ONLINE pelo Radmin, so o CLIENTE (o servidor roda no PC do host, scripts\\online_host.ps1).
        Pede o IP do host (padrao vazio; fica no port_settings.ini, [online] host_ip) e o apelido, cria a conta do apelido no
        servidor do host e abre o jogo com as variaveis do online (online.lbp_env). Guia: docs/COMO_JOGAR_ONLINE_RADMIN.md."""
        import online
        old = self.__dict__.get("online_dialog")
        if old is not None and old.winfo_exists():
            old.lift()
            return
        vals = core.load_settings()
        d = self.online_dialog = tk.Toplevel(self)
        core.apply_window_icon(d)
        d.title(t("Jogar online"))
        d.configure(bg=self.BG)
        d.transient(self)
        d.resizable(False, False)
        pad, wrap = S(22), S(520)
        tk.Label(d, text=t("Jogar online (Radmin VPN)"), font=(identidade.F_TITULO, 16), bg=self.BG,
                 fg=self.GOLD).pack(anchor="w", padx=pad, pady=(S(18), S(4)))
        tk.Label(d, text=online.status_text(t), justify="left", wraplength=wrap, font=("Segoe UI", 10), bg=self.BG,
                 fg=self.MUTED).pack(anchor="w", padx=pad)
        tem_radmin, radmin_txt = online.radmin_linha(t=t)  # T-264: o 26.x deste PC (ou o aviso de que nao tem)
        tk.Label(d, text=radmin_txt, justify="left", wraplength=wrap, font=("Segoe UI", 11, "bold"), bg=self.BG,
                 fg=self.FG if tem_radmin else K("#ff8a8a")).pack(anchor="w", padx=pad, pady=(S(8), 0))
        form = tk.Frame(d, bg=self.BG)
        form.pack(fill="x", padx=pad, pady=(S(12), S(4)))
        ip_var = tk.StringVar(value=str(vals.get(online.LBP_HOST_KEY, "") or ""))
        nick_var = tk.StringVar(value=str(vals.get(("online", "nick"), "") or ""))
        # T-168: entrar no jogo de um amigo (liga o JoinFriend: LBP_JOIN_FRIEND + presenca ao host; vazio = anfitriao)
        join_var = tk.StringVar(value=str(vals.get(("online", "join"), "") or ""))
        for row, (txt, var) in enumerate(((t("IP do host no Radmin (26.x.x.x)"), ip_var), (t("Seu apelido"), nick_var),
                                          (t("Entrar no jogo de (apelido do amigo)"), join_var))):
            tk.Label(form, text=txt, font=("Segoe UI", 11), bg=self.BG, fg=self.FG).grid(row=row, column=0, sticky="w",
                                                                                          pady=S(4))
            ttk.Entry(form, textvariable=var, width=24).grid(row=row, column=1, sticky="w", padx=(S(10), 0), pady=S(4))
        msg = tk.Label(d, text="", justify="left", wraplength=wrap, font=("Segoe UI", 10), bg=self.BG, fg=K("#ff8a8a"))
        msg.pack(anchor="w", padx=pad)
        srv_estado = ["fechado"]
        if servidor_host.existe(core.ROOT):           # T-246: so no PC do anfitriao (o kit do amigo nao traz o servidor)
            srv = self.__dict__.get("servidor") or servidor_host.Servidor(core.ROOT)
            self.servidor = srv
            sf = tk.Frame(d, bg=self.BG)
            sf.pack(fill="x", padx=pad, pady=(S(8), 0))
            srv_lbl = tk.Label(sf, text="", justify="left", wraplength=wrap - S(160), font=("Segoe UI", 10), bg=self.BG,
                               fg=self.FG)
            srv_lbl.pack(side="left", anchor="w")
            srv_btn = ttk.Button(sf, text=t(servidor_host.B_ABRIR))
            srv_btn.pack(side="right")
            srv_fw = tk.Label(d, text="", justify="left", wraplength=wrap, font=("Segoe UI", 9), bg=self.BG, fg=self.MUTED)
            srv_fw.pack(anchor="w", padx=pad)
            # T-275: o apelido do host como o servidor o guarda (e assim que o amigo digita; o jogo diferencia maiusculas)
            srv_quem = tk.Label(d, text="", justify="left", wraplength=wrap, font=("Segoe UI", 9), bg=self.BG, fg=self.FG)
            srv_quem.pack(anchor="w", padx=pad)

            def srv_quem_mostra(nomes):
                if not d.winfo_exists():
                    return
                if nomes is None:
                    srv_quem.configure(text="")
                elif nomes:
                    srv_quem.configure(text=t(SRV_QUEM).format(nomes=", ".join(nomes)))
                else:
                    srv_quem.configure(text=t(SRV_QUEM_NINGUEM))

            def srv_mostra(estado, info):
                srv_estado[0] = estado
                if not d.winfo_exists():
                    return
                if estado == "aberto":
                    if not join_var.get().strip():     # anfitriao: o IP do host e o 26.x do servidor (nunca 127.0.0.1)
                        ip_var.set(info)
                    srv_lbl.configure(text=t(servidor_host.E_ABERTO).format(ip=info), fg=self.FG)
                    srv_fw.configure(text=t(servidor_host.M_FIREWALL))
                elif estado == "abrindo":              # porta ainda subindo (online_host.ps1): sem "erro", confere de novo
                    srv_lbl.configure(text=info, fg=self.MUTED)
                elif estado == "erro":
                    srv_lbl.configure(text=t(servidor_host.E_ERRO).format(motivo=info), fg=K("#ff8a8a"))
                else:
                    srv_lbl.configure(text=t(servidor_host.E_FECHADO), fg=self.FG)
                srv_btn.configure(text=t(servidor_host.B_FECHAR if estado == "aberto" else servidor_host.B_ABRIR))
                srv_btn.state(["disabled"] if estado == "abrindo" else ["!disabled"])

            srv_ocupado = [False]                       # um clique em Abrir/Fechar em andamento: a releitura espera

            def srv_le(repete=True):
                if srv_ocupado[0]:
                    e = None
                else:
                    try:
                        e, info = srv.estado(t)
                    except OSError as ex:
                        e, info = "erro", str(ex)
                if e is not None:
                    self.ui(lambda: srv_mostra(e, info))
                    nomes = None
                    if e == "aberto":
                        try:
                            nomes = online.lbp_jogadores(info, timeout=2)
                        except ValueError:
                            nomes = None
                    self.ui(lambda: srv_quem_mostra(nomes))
                if repete:                              # bug 02/12 11:24: o estado lido so na abertura congelava
                    self.ui(lambda: d.winfo_exists() and d.after(SRV_RELER_MS, lambda: self.bg(srv_le)))

            def srv_clique():
                srv_btn.state(["disabled"])
                srv_ocupado[0] = True
                if srv_estado[0] == "aberto":
                    def fecha():
                        try:
                            srv.fechar()
                        finally:
                            srv_ocupado[0] = False
                        srv_le(repete=False)
                    self.bg(fecha)
                    return
                srv_lbl.configure(text=t(servidor_host.B_ABRINDO), fg=self.MUTED)

                def abre():
                    try:
                        ip = srv.abrir()
                    except servidor_host.ServidorErro as ex:
                        err = ex.texto(t)
                        self.ui(lambda: srv_mostra("erro", err))
                        return
                    except OSError as ex:
                        err = t(servidor_host.M_FALHOU).format(erro=ex)
                        self.ui(lambda: srv_mostra("erro", err))
                        return
                    finally:
                        srv_ocupado[0] = False
                    self.ui(lambda: srv_mostra("aberto", ip))
                self.bg(abre)
            srv_btn.configure(command=srv_clique)
            srv_btn.state(["disabled"])
            self.bg(srv_le)
        row = tk.Frame(d, bg=self.BG)
        row.pack(fill="x", padx=pad, pady=(S(10), S(18)))

        def go():
            ip, nick, join = ip_var.get().strip(), nick_var.get().strip(), join_var.get().strip()
            try:
                env = online.lbp_env(ip, nick, entrar_no_jogo_de=join)
            except ValueError as e:
                msg.configure(text=online.texto_erro(e, t))
                return
            if servidor_host.existe(core.ROOT):      # T-246: o anfitriao precisa do servidor no ar ANTES de jogar
                if not srv_ocupado[0]:                 # bug 02/12 11:24: confere AGORA, nao o estado da abertura do dialogo
                    try:
                        e_agora, info_agora = srv.estado(t)
                        srv_mostra(e_agora, info_agora)
                    except OSError:
                        pass
                aviso = servidor_host.aviso_anfitriao(ip, join, srv_estado[0], online.local_ipv4s())
                if aviso:
                    msg.configure(text=t(aviso), fg=K("#ff8a8a"))
                    return
            v = core.load_settings()
            v[online.LBP_HOST_KEY], v[("online", "nick")], v[("online", "join")] = ip, nick, join
            core.save_settings(v)
            var = getattr(self, "opt_vars", {}).get(("online", "nick"))
            if var is not None:
                var.set(nick)
            btn.state(["disabled"])
            msg.configure(text=t("Conferindo o servidor do host..."), fg=self.MUTED)

            def run():
                try:
                    online.lbp_register(ip, nick, lembrar=core.USER_DIR / "online_contas.txt")
                    if join:                           # T-275: a grafia exata do host (o JoinFriend do jogo usa strncmp)
                        env["LBP_JOIN_FRIEND"] = online.lbp_apelido_real(ip, join)
                except ValueError as e:
                    err = online.texto_erro(e, t)
                    self.ui(lambda: (msg.configure(text=err, fg=K("#ff8a8a")), btn.state(["!disabled"])))
                    return
                self.ui(lambda: (d.destroy(), self._launch(None, extra_env=env)))
            self.bg(run)

        btn = ttk.Button(row, text=t("Jogar online"), style="Gold.TButton", command=go)
        btn.pack(side="right")
        ttk.Button(row, text=t("Cancelar"), command=d.destroy).pack(side="right", padx=S(8))
        d.bind("<Return>", lambda e: go())

    def play_solo(self):
        """T-276: no PC que tem o servidor (o do anfitriao) e o Radmin, abre o servidor e o jogo como anfitriao; nos outros
        PCs, o jogo normal com o apelido automatico (o online vem do F2 no jogo e do online_direto.py)."""
        ip = None
        if servidor_host.existe(core.ROOT):
            try:
                ip = servidor_host.ip_radmin(online.local_ipv4s())
            except servidor_host.ServidorErro:
                ip = None                              # sem Radmin: joga sozinho, como antes
        if not ip:
            self._launch(None)
            return
        if self.__dict__.get("_host_abrindo"):
            return
        self._host_abrindo = True
        self.play_msg.configure(text=t(servidor_host.B_ABRINDO))
        srv = self.__dict__.get("servidor") or servidor_host.Servidor(core.ROOT)
        self.servidor = srv

        def abre():
            try:
                if srv.estado()[0] != "aberto":
                    srv.abrir()                        # abrir() ja liga o beacon
                else:                                  # lbp-online 02/12: servidor ja no ar (online_host, outro launcher):
                    srv.liga_beacon(ip)                # sem isto o beacon nao ligava e o amigo nao achava a sala
                nick = core.auto_nick(core.load_settings())
                online.lbp_register(ip, nick, lembrar=core.USER_DIR / "online_contas.txt")
                env = online.lbp_env(ip, nick)
            except servidor_host.ServidorErro as e:
                err = e.texto(t)
            except ValueError as e:
                err = online.texto_erro(e, t)
            except OSError as e:
                err = t(servidor_host.M_FALHOU).format(erro=e)
            else:
                err = None
            finally:
                self._host_abrindo = False
            if err:
                self.ui(lambda: self.play_msg.configure(text=t(HOST_FALHOU).format(motivo=err)))
                return
            self.ui(lambda: self._launch(None, extra_env=env))
        self.bg(abre)


def main():
    # T-671: um launcher por vez nesta pasta (dois montavam no mesmo build/ e o 2o desfazia a atualizacao do 1o)
    lock = core.single_instance(wait=20 if os.environ.pop("PORT_LAUNCHER_RELAUNCH", "") == "1" else 1.5)
    if lock is None:
        i18n.set_lang(core.load_state().get("idioma_launcher") or core.windows_lang())
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo(t("LittleBigPlanet — port para PC"), t("O launcher já está aberto (veja a barra de tarefas)."))
        r.destroy()
        return
    try:                                               # T-517: uma atualizacao que parou no meio volta ao kit antigo
        if updater.recover():
            print("Atualização interrompida: voltei ao kit anterior.")
    except Exception as e:
        print(f"Não deu para desfazer a atualização interrompida: {e}")
    while True:
        i18n.set_lang(core.load_state().get("idioma_launcher") or core.windows_lang())   # T-529: o do Windows na 1a vez
        app = Launcher()
        app.mainloop()
        if not app.restart:
            break


if __name__ == "__main__":
    main()
