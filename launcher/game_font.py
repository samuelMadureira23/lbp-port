"""Fonte do PROPRIO JOGO no launcher (T-267): titulos desenhados com a 'headerfont' do All-Stars.

Nada do jogo vem no pacote (AGENTS.md secao 8). Na hora de abrir o launcher, este modulo:
  1. le a chave dos .psarc da MEMORIA do ELF decriptado do usuario (ELF reconhecido do usuario (perfis 1.00 e 1.12), gerado no
     'Preparar'); a chave fica so neste processo, nunca e gravada nem impressa;
  2. abre o titlescreen.psarc DO USUARIO e decodifica so a fonte (atlas .ctxr + tabela .cfbt), com AES-256-CTR
     pelo proprio Windows (CNG/bcrypt via ctypes: sem instalar nada) + raw deflate;
  3. desenha o texto a partir do atlas, que e um campo de distancia (SDF): corte em 50% da letras nitidas em qualquer
     tamanho, e o mesmo campo da o contorno e a sombra (como os titulos dourados do jogo);
  4. entrega um PNG em memoria para o tkinter.
Formato (claude-ciclo 20/10; PSARC: docs/PSARC.md e tools/psarc_extract.py do Codex):
  .ctxr: cabecalho de 0x80 B; byte 0x18 = 0xA5 (A8R8G8B8 linear); largura/altura u16 BE em 0x20; o alfa e o SDF.
  .cfbt: '4o17'; u16 tamanho (43) em 0x8; u16 n_glifos em 0xC; codigos u32 BE em 0x158; depois n registros de 12 B:
         x u16, y u16, w u8, h u8, dx s8, dy s8, avanco u8, (u8), kern u16. Margem do SDF ~11 px.
Sem ELF, sem o .psarc ou fora dos perfis reconhecidos: devolve None e o launcher usa a fonte do sistema.
"""
import ctypes
import hashlib
import struct
import zlib
from pathlib import Path

# enderecos do perfil por versao do ELF (chave = SHA-256; AGENTS.md secao 7). Sao metadados, nao a chave.
PROFILES = {"a9de806aff3c80fb903831dee0a854738b62bfd4090dfbeccc332f49d92609b5":
            {"spu_va": 0xB9F980, "key_ls": 0x114C0, "prefix_ls": 0x114B0, "flag_ls": 0x114A6},
            # T-839: localização no ELF 1.12 validada pelos três campos da imagem
            # SPU em RAM; nenhum material criptográfico é escrito ou distribuído.
            "59a2668afa6f24461aa4998e58fb82e32df4a83953371ad47de820dfa1e0354f":
            {"spu_va": 0xBBEA80, "key_ls": 0x114C0, "prefix_ls": 0x114B0, "flag_ls": 0x114A6}}
# T-878 etapa 3: o 1.12 digital (NPUA80316) e' o mesmo programa; os 24 bytes diferentes ficam fora da imagem SPU
# (work/runs/t878d/prova_pecas_spu.out)
PROFILES["a8895d1ac14c1f7962d1daae48ee370e36b2602e538e36f0c1a0e4f9e2809e90"] = \
    PROFILES["59a2668afa6f24461aa4998e58fb82e32df4a83953371ad47de820dfa1e0354f"]
FONT_PATH = "/enginesupport/fonts/fonts_v7/_ps3/{name}.eng.{ext}"
ARCHIVES = ("titlescreen.psarc", "loadscreenassets.psarc")
BLOCK = 65536


class _Crypto:
    """AES-256-CTR do psarc com o CNG do Windows. A chave so existe dentro do objeto (handle do bcrypt)."""

    def __init__(self, key, prefix):
        bc = ctypes.windll.bcrypt
        self.bc, self.prefix = bc, prefix
        self.alg, self.key = ctypes.c_void_p(), ctypes.c_void_p()
        if bc.BCryptOpenAlgorithmProvider(ctypes.byref(self.alg), "AES", None, 0):
            raise OSError("bcrypt AES")
        mode = "ChainingModeECB\0"
        if bc.BCryptSetProperty(self.alg, "ChainingMode", ctypes.c_wchar_p(mode), len(mode) * 2, 0):
            raise OSError("bcrypt ECB")
        kb = ctypes.create_string_buffer(key, len(key))
        if bc.BCryptGenerateSymmetricKey(self.alg, ctypes.byref(self.key), None, 0, kb, len(key), 0):
            raise OSError("bcrypt key")
        ctypes.memset(kb, 0, len(key))

    def ctr(self, nonce, data):
        n = (len(data) + 15) // 16
        ctrs = b"".join(nonce + struct.pack(">I", i) for i in range(n))
        inb, outb = ctypes.create_string_buffer(ctrs, len(ctrs)), ctypes.create_string_buffer(len(ctrs))
        got = ctypes.c_ulong()
        if self.bc.BCryptEncrypt(self.key, inb, len(ctrs), None, None, 0, outb, len(ctrs), ctypes.byref(got), 0):
            raise OSError("bcrypt encrypt")
        ks = outb.raw
        return bytes(a ^ b for a, b in zip(data, ks))

    def close(self):
        if self.key:
            self.bc.BCryptDestroyKey(self.key); self.key = ctypes.c_void_p()
        if self.alg:
            self.bc.BCryptCloseAlgorithmProvider(self.alg, 0); self.alg = ctypes.c_void_p()


def _crypto_from_elf(elf_path):
    data = Path(elf_path).read_bytes()
    prof = PROFILES.get(hashlib.sha256(data).hexdigest())
    if not prof or data[:6] != b"\x7fELF\x02\x02":
        return None
    phoff = struct.unpack_from(">Q", data, 32)[0]
    stride, count = struct.unpack_from(">HH", data, 54)

    def ppu(va, size):
        for i in range(count):
            kind, _f, off, addr, _p, filesz, _m, _a = struct.unpack_from(">II6Q", data, phoff + i * stride)
            if kind == 1 and addr <= va and va + size <= addr + filesz:
                return data[off + va - addr:off + va - addr + size]
        raise ValueError("endereco fora do ELF")

    sva = prof["spu_va"]
    spu = ppu(sva, 52)
    sph = struct.unpack_from(">I", spu, 28)[0]
    sstride, scount = struct.unpack_from(">HH", spu, 42)

    def ls(addr_ls, size):
        for i in range(scount):
            kind, off, addr, _p, filesz, _m, _f, _a = struct.unpack(">8I", ppu(sva + sph + i * sstride, 32))
            if kind == 1 and addr <= addr_ls and addr_ls + size <= addr + filesz:
                return ppu(sva + off + addr_ls - addr, size)
        raise ValueError("endereco fora da SPU")

    if ls(prof["flag_ls"], 1) == b"\0":
        return None
    return _Crypto(ls(prof["key_ls"], 32), ls(prof["prefix_ls"], 4))


def _read_entry(psarc, name, crypto):
    """Um arquivo do psarc, achado pelo MD5 do nome (sem ler o manifest inteiro)."""
    want = hashlib.md5(name.encode()).digest()
    with open(psarc, "rb") as f:
        magic, ver, comp, toc_size, stride, count, bsize, flags = struct.unpack(">4sI4s5I", f.read(32))
        if (magic, comp, stride, bsize) != (b"PSAR", b"zlib", 30, BLOCK):
            return None
        toc = f.read(toc_size - 32)
        sizes = [int.from_bytes(toc[count * 30 + i:count * 30 + i + 2], "big") or BLOCK
                 for i in range(0, len(toc) - count * 30, 2)]
        for i in range(count):
            e = toc[i * 30:(i + 1) * 30]
            if e[:16] != want:
                continue
            bidx, size, pos = int.from_bytes(e[16:20], "big"), int.from_bytes(e[20:25], "big"), int.from_bytes(e[25:30], "big")
            out, left = bytearray(), size
            while left:
                f.seek(pos)
                raw = f.read(sizes[bidx])
                exp = min(left, BLOCK)
                if len(raw) == exp:
                    out += raw
                else:
                    nonce = crypto.prefix + struct.pack(">I", len(raw)) + b"\0\0" + raw[:2]
                    dec = zlib.decompressobj(-15)
                    blk = dec.decompress(crypto.ctr(nonce, raw[2:]), exp + 1)
                    if len(blk) != exp or dec.unused_data != struct.pack(">I", zlib.adler32(blk)):
                        raise ValueError("bloco do psarc nao confere")
                    out += blk
                left -= exp; pos += sizes[bidx]; bidx += 1
            return bytes(out)
    return None


class GameFont:
    """Atlas SDF + glifos de uma fonte do jogo; render(texto, altura) -> PNG RGBA (bytes) para o tkinter."""

    def __init__(self, atlas, table):
        self.w, self.h = struct.unpack_from(">HH", atlas, 0x20)
        if atlas[0x18] != 0xA5 or table[:4] != b"4o17":
            raise ValueError("formato de fonte inesperado")
        px = atlas[0x80:0x80 + self.w * self.h * 4]
        self.sdf = px[0::4]                                    # o alfa de A8R8G8B8 e o campo de distancia
        self.size = struct.unpack_from(">H", table, 8)[0]
        n = struct.unpack_from(">H", table, 0xC)[0]
        codes = struct.unpack_from(f">{n}I", table, 0x158)
        rec = 0x158 + 4 * n
        self.glyphs = {}
        for i, c in enumerate(codes):
            x, y, w, h, dx, dy, adv = struct.unpack_from(">HHBBbbB", table, rec + 12 * i)
            self.glyphs[chr(c)] = (x, y, w, h, dx, dy, adv)
        sp = self.glyphs.get("i")
        self.space = sp[6] if sp else self.size // 4

    def _layout(self, text):
        pen, items = 0, []
        for ch in text:
            g = self.glyphs.get(ch) or self.glyphs.get(ch.upper())
            if g is None:
                pen += self.space
                continue
            items.append((pen, g))
            pen += g[6]
        return pen, items

    def width(self, text, height):
        """Largura aproximada do texto (em pixels) na altura de linha dada, sem desenhar: serve para caber/quebrar."""
        return self._layout(text)[0] * height / self.size

    def render(self, text, height, fill=((255, 232, 140), (240, 160, 20)), outline=(10, 22, 56), outline_w=0.12,
               shadow=(0, 0, 0, 150), shadow_off=(0.06, 0.08)):
        """Texto em PNG RGBA com degrade vertical, contorno e sombra. height = altura da linha em pixels."""
        s = height / self.size
        adv, items = self._layout(text)
        pad = int(14 * s) + 2
        W, H = int(adv * s) + 2 * pad, int(self.size * 1.15 * s) + 2 * pad
        field = bytearray(W * H)                               # SDF composto (max), 0..255
        for pen, (gx, gy, gw, gh, dx, dy, _a) in items:
            ox, oy = pad + (pen + dx) * s, pad + (dy - 11) * s
            x0, y0 = max(0, int(ox)), max(0, int(oy))
            x1, y1 = min(W, int(ox + gw * s) + 1), min(H, int(oy + gh * s) + 1)
            for yy in range(y0, y1):
                v = (yy - oy) / s
                if not 0 <= v < gh - 1:
                    continue
                iv, fv = int(v), v - int(v)
                r0, r1 = (gy + iv) * self.w + gx, (gy + iv + 1) * self.w + gx
                row = yy * W
                for xx in range(x0, x1):
                    u = (xx - ox) / s
                    if not 0 <= u < gw - 1:
                        continue
                    iu, fu = int(u), u - int(u)
                    a = self.sdf[r0 + iu] * (1 - fu) + self.sdf[r0 + iu + 1] * fu
                    b = self.sdf[r1 + iu] * (1 - fu) + self.sdf[r1 + iu + 1] * fu
                    val = int(a * (1 - fv) + b * fv)
                    if val > field[row + xx]:
                        field[row + xx] = val
        # meia largura do anti-serrilhado: ~0,6 px de saida. O SDF do jogo varia ~10,7/255 por pixel do atlas (medido no
        # 'I' da headerfont); 1 px de saida = 1/s px do atlas. A largura antiga (0,075/s) dava ~3,6 px de rampa: borrado.
        aa = max(0.004, 0.6 * (10.7 / 255) / s)

        def cover(d, edge):
            t = (d - (edge - aa)) / (2 * aa)
            return 0.0 if t <= 0 else 1.0 if t >= 1 else t * t * (3 - 2 * t)

        sx, sy = int(shadow_off[0] * height), int(shadow_off[1] * height)
        out = bytearray(W * H * 4)
        e_fill, e_out = 0.5, 0.5 - outline_w
        for yy in range(H):
            k = min(1.0, max(0.0, (yy - pad) / max(1, H - 2 * pad)))
            fr, fg, fb = (int(fill[0][i] + (fill[1][i] - fill[0][i]) * k) for i in range(3))
            for xx in range(W):
                d = field[yy * W + xx] / 255
                ys, xs = yy - sy, xx - sx
                sh = cover(field[ys * W + xs] / 255, e_out) * shadow[3] / 255 if 0 <= ys < H and 0 <= xs < W else 0.0
                o = cover(d, e_out)
                f = cover(d, e_fill)
                # camadas: sombra < contorno < preenchimento
                r, g, b, a = shadow[0], shadow[1], shadow[2], sh
                r, g, b = (r * a * (1 - o) + outline[0] * o, g * a * (1 - o) + outline[1] * o, b * a * (1 - o) + outline[2] * o)
                a = o + a * (1 - o)
                r, g, b = (r * (1 - f) + fr * f, g * (1 - f) + fg * f, b * (1 - f) + fb * f)
                a = f + a * (1 - f)
                if a > 0:
                    i = 4 * (yy * W + xx)
                    out[i:i + 4] = bytes((min(255, int(r / a if a < 1 and o + f > 0 else r)), min(255, int(g / a if a < 1 and o + f > 0 else g)),
                                          min(255, int(b / a if a < 1 and o + f > 0 else b)), int(a * 255)))
        return _png(*_crop(W, H, out))


def panel_png(w, h, rgb=(5, 20, 52), a_left=0.88, a_right=0.55, edge=(246, 178, 27)):
    """Painel lateral do menu (nosso, nao do jogo): azul-marinho translucido em degrade + filete dourado na borda."""
    row = bytearray()
    for x in range(w):
        if x >= w - 3:
            row += bytes((*edge, 230))
        else:
            k = x / max(1, w - 4)
            row += bytes((*rgb, int(255 * (a_left + (a_right - a_left) * k))))
    return _png(w, h, bytes(row) * h)


def bar_png(w, h, alpha=235):
    """Barra de selecao do menu (nossa): faixa azul-ciano que some para a direita, como a selecao do menu do jogo.
    alpha menor = a mesma barra mais fraca (o item sob o mouse, sem parecer o item escolhido)."""
    out = bytearray()
    for y in range(h):
        edge = 1.0 - abs((y - (h - 1) / 2) / ((h - 1) / 2)) ** 3
        for x in range(w):
            k = x / max(1, w - 1)
            a = int(alpha * edge * (1 - k) ** 1.4)
            out += bytes((int(30 + 60 * (1 - k)), int(140 + 90 * (1 - k)), 255, a))
    return _png(w, h, bytes(out))


def _crop(w, h, rgba, margin=2):
    """Recorta ao contorno do que foi desenhado (alfa > 0), com uma margem."""
    rows = [y for y in range(h) if any(rgba[4 * (y * w + x) + 3] for x in range(w))]
    if not rows:
        return w, h, bytes(rgba)
    cols = [x for x in range(w) if any(rgba[4 * (y * w + x) + 3] for y in rows)]
    y0, y1 = max(0, rows[0] - margin), min(h, rows[-1] + 1 + margin)
    x0, x1 = max(0, cols[0] - margin), min(w, cols[-1] + 1 + margin)
    out = b"".join(bytes(rgba[4 * (y * w + x0):4 * (y * w + x1)]) for y in range(y0, y1))
    return x1 - x0, y1 - y0, out


def _png(w, h, rgba):
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    raw = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def load(game_dir, elf_path, name="headerfont"):
    """GameFont do jogo do usuario, ou None (sem ELF, sem psarc, perfil diferente, fora do Windows)."""
    try:
        g = Path(game_dir)
        usr = (g / "PS3_GAME" if (g / "PS3_GAME").is_dir() else g) / "USRDIR"
        if not Path(elf_path).is_file() or not usr.is_dir():
            return None
        crypto = _crypto_from_elf(elf_path)
        if crypto is None:
            return None
        try:
            for arc in ARCHIVES:
                p = usr / arc
                if not p.is_file():
                    continue
                atlas = _read_entry(p, FONT_PATH.format(name=name, ext="ctxr"), crypto)
                table = _read_entry(p, FONT_PATH.format(name=name, ext="cfbt"), crypto)
                if atlas and table:
                    return GameFont(atlas, table)
        finally:
            crypto.close()
    except (OSError, ValueError, AttributeError, struct.error, zlib.error):
        return None
    return None
