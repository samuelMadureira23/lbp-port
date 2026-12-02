"""Ícones de teclado no jogo (T-916): a lista que o jogo usa para reconhecer os ícones de botão do PS3.

O jogo desenha cada botão (X, O, quadrado, L1, analógico...) com uma textura pequena própria,
ui/textures/ps3_buttons/<variante>/_ps3/<nome>.ctxr (docs/ICONES_TECLADO_T915.md). Para trocar o ícone pela tecla do
teclado na hora, o port precisa reconhecer essas texturas quando a placa de vídeo as recebe. Este módulo lê os .psarc DO
USUÁRIO (com a mesma leitura da fonte do jogo, game_font.py: chave só na memória) e grava em port_botoes.txt, ao lado do
port_settings.ini, uma linha por ícone:
    <fnv1a64 dos pixels, hex> <largura> <altura> <variante/nome>
Só hashes e nomes: nenhum pixel do jogo sai do .psarc. A primeira linha (#) diz de quais arquivos veio; enquanto eles não
mudam, a lista não é refeita. Qualquer problema: nada é gravado e o jogo mostra os ícones normais.
"""
import hashlib
import struct
from pathlib import Path

try:
    import game_font
except ImportError:  # pragma: no cover
    game_font = None

LIST_NAME = "port_botoes.txt"
ARCHIVES = ("core.psarc", "titlescreen.psarc", "loadscreenassets.psarc", "loadscreen.psarc")
VARIANTS = ("regular/normal", "regular/lit", "large/lit")
NAMES = ("button_x", "button_cir", "button_squ", "button_tri", "button_l1", "button_l2", "button_r1", "button_r2",
         "button_select", "button_start", "arrow_up", "arrow_down", "arrow_left", "arrow_right", "stick_l", "stick_r",
         "stick_l_tilt", "stick_r_tilt", "stick_l_tilted", "stick_r_tilted", "stick_fighting")
PATH = "/ui/textures/ps3_buttons/{v}/_ps3/{n}.ctxr"
# T-924 (25/11): a tela de selecao do versus tem icones proprios ("L2 CONFIGURACOES", o triangulo do "CPU"),
# no mesmo formato (A8R8G8B8 linear), fora da pasta ps3_buttons (titlescreen.psarc).
GLOW = "/ui/textures/character_select/_ps3/fx_glow_bg_icon_{n}.ctxr"
GLOW_NAMES = ("l1", "l2", "r1", "r2", "tri")


def fnv1a64(b):
    h = 0xCBF29CE484222325
    for x in b:
        h = ((h ^ x) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def ctxr_pixels(data):
    """(largura, altura, pixels) de um .ctxr A8R8G8B8 linear (0xA5), ou None."""
    if not data or len(data) < 0x80 or data[0x18] != 0xA5:
        return None
    w, h = struct.unpack_from(">HH", data, 0x20)
    off = struct.unpack_from(">I", data, 0x10)[0] if len(data) >= 0x14 else 0x80
    off = off if 0x80 <= off < len(data) else 0x80
    n = w * h * 4
    if not w or not h or w > 128 or h > 128 or off + n > len(data):
        return None
    return w, h, data[off:off + n]


def wanted():
    """{nome no psarc: 'variante/nome'} de todos os ícones possíveis (os que não existem são ignorados)."""
    out = {PATH.format(v=v, n=n): f"{v}/{n}" for v in VARIANTS for n in NAMES}
    out.update({GLOW.format(n=n): f"character_select/fx_glow_bg_icon_{n}" for n in GLOW_NAMES})   # T-924
    return out


def _read_many(psarc, names, crypto):
    """{nome: bytes} dos nomes que estão no psarc, lendo a tabela uma vez só."""
    want = {hashlib.md5(n.encode()).digest(): n for n in names}
    out = {}
    with open(psarc, "rb") as f:
        magic, _ver, comp, toc_size, stride, count, bsize, _flags = struct.unpack(">4sI4s5I", f.read(32))
        if (magic, comp, stride, bsize) != (b"PSAR", b"zlib", 30, game_font.BLOCK):
            return out
        toc = f.read(toc_size - 32)
    hits = [i for i in range(count) if toc[i * 30:i * 30 + 16] in want]
    for i in hits:
        n = want[toc[i * 30:i * 30 + 16]]
        out[n] = game_font._read_entry(psarc, n, crypto)
    return out


def sources(game_dir, update_dir=None):
    """Os .psarc lidos: os do disco com os ícones e todos os do update (1.12/DLC), na ordem."""
    g = Path(game_dir)
    usr = (g / "PS3_GAME" if (g / "PS3_GAME").is_dir() else g) / "USRDIR"
    out = [usr / a for a in ARCHIVES if (usr / a).is_file()]
    if update_dir:
        u = Path(update_dir)
        u = u / "USRDIR" if (u / "USRDIR").is_dir() else u
        out += sorted(p for p in u.glob("*.psarc") if p.is_file())
    return out


LIST_VERSION = 2   # T-924: mudou o que entra na lista (icones da selecao do versus) -> a lista antiga e refeita


def signature(paths, elf):
    parts = [f"{p}:{p.stat().st_size}:{int(p.stat().st_mtime)}" for p in paths] + [f"lista:{LIST_VERSION}"]
    if elf and Path(elf).is_file():
        parts.append(f"{elf}:{Path(elf).stat().st_size}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def build_lines(paths, crypto):
    """Linhas da lista (sem repetir hash), de todos os pacotes."""
    names = wanted()
    seen, lines = set(), []
    for p in paths:
        for n, data in _read_many(p, list(names), crypto).items():
            px = ctxr_pixels(data)
            if not px:
                continue
            w, h, pix = px
            hv = fnv1a64(pix)
            if hv in seen:
                continue
            seen.add(hv)
            lines.append(f"{hv:016x} {w} {h} {names[n]}")
    return lines


def ensure(game_dir, elf, root, update_dir=None, log=None):
    """Grava root/port_botoes.txt se faltar ou se os arquivos do jogo mudaram. Devolve o caminho ou None."""
    try:
        if game_font is None or not game_dir:
            return None
        dest = Path(root) / LIST_NAME
        paths = sources(game_dir, update_dir)
        if not paths:
            return None
        sig = signature(paths, elf)
        if dest.is_file():
            first = dest.read_text(encoding="ascii", errors="replace").split("\n", 1)[0]
            if first == f"# {sig}":
                return dest
        if not elf or not Path(elf).is_file():
            return None
        crypto = game_font._crypto_from_elf(elf)
        if crypto is None:
            return None
        try:
            lines = build_lines(paths, crypto)
        finally:
            crypto.close()
        if not lines:
            return None
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(f"# {sig}\n" + "\n".join(lines) + "\n", encoding="ascii")
        tmp.replace(dest)
        if log:
            log(f"icones de teclado: {len(lines)} icones reconhecidos em {dest.name}")
        return dest
    except Exception as e:  # noqa: BLE001  (nunca impede o jogo de abrir)
        if log:
            log(f"icones de teclado: lista nao gerada ({e})")
        return None
