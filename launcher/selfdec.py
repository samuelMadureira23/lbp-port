"""Decriptador de EBOOT.BIN (SELF do PS3) -> ELF, implementacao propria (T-437).

Escrito a partir da documentacao publica do formato (psdevwiki: SELF/SCE, appldr, NPDRM), sem codigo de terceiros.
So usa a biblioteca padrao: o AES vem do BCrypt do Windows (ctypes), de pycryptodome se existir, ou de uma
implementacao em Python puro (lenta, so de reserva). O launcher so aceita o ELF se o SHA-256 bater com o esperado.

Fluxo: cabecalho SCE -> info do aplicativo e controle (NPDRM: licenca livre) -> metadata info (AES-256-CBC) ->
cabecalhos de metadata e chaves (AES-128-CTR) -> secoes (AES-128-CTR, zlib) -> remontagem do ELF.
"""
import hashlib
import os
import struct
import zlib

# Chaves publicas do appldr por revisao (key revision do cabecalho SCE): ERK de 32 bytes (AES-256) e RIV de 16.
# Tipo do SELF (app info): 4 = APP (disco), 8 = NPDRM (update/PSN).
KEYSETS = {
    ("APP", 0x1C): ("CFF025375BA0079226BE01F4A31F346D79F62CFB643CA910E16CF60BD9092752",
                    "FD40664E2EBBA01BF359B0DCDF543DA4"),
    # T-161 (LBP1): o EBOOT 01.30 do LittleBigPlanet digital (NPUA80472) usa a revisao 0x01 do NPDRM. Chave publica do
    # appldr, igual a do key_vault.cpp do RPCS3 (codigo aberto; LoadSelfNPDRMKeys, revisao 0x0001).
    ("NPDRM", 0x01): ("F9EDD0301F770FABBA8863D9897F0FEA6551B09431F61312654E28F43533EA6B",
                      "A551CCB4A42C37A734A2B4F9657D5540"),
    ("NPDRM", 0x1C): ("8103EA9DB790578219C4CEDF0592B43064A7D98B601B6C7BC45108C4047AA80F",
                      "246F4B8328BE6A2D394EDE20479247C5"),
}
NP_KLIC_FREE = bytes.fromhex("72F990788F9CFF745725F08E4C128387")   # klicensee da licenca livre (NPDRM tipo 3)
NP_KLIC_KEY = bytes.fromhex("F2FBCA7A75B04EDC1390638CCDFDD1EE")    # a klicensee passa por AES-128-ECB (decifrar) com esta
SELF_TYPES = {4: "APP", 8: "NPDRM"}
LICENSE_FREE = 3
_MASK128 = (1 << 128) - 1


class SelfError(Exception):
    """Erro com mensagem curta e clara para o usuario."""


# ------------------------------------------------------------------------------------------------ AES (ECB)

def _gf_tables():
    sbox = [0] * 256
    p = q = 1
    while True:                                   # p = p * 3, q = q / 3 em GF(2^8)
        p = (p ^ (p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4))
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    return sbox, inv


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


class _PyAes:
    """AES em Python puro (reserva; ~20x mais lento que o BCrypt). Blocos independentes (ECB)."""

    def __init__(self, key):
        if len(key) not in (16, 24, 32):
            raise SelfError("chave AES com tamanho invalido")
        self.sbox, self.inv = _gf_tables()
        self.m9 = [_mul(i, 9) for i in range(256)]
        self.m11 = [_mul(i, 11) for i in range(256)]
        self.m13 = [_mul(i, 13) for i in range(256)]
        self.m14 = [_mul(i, 14) for i in range(256)]
        self.m2 = [_xt(i) for i in range(256)]
        self.m3 = [_xt(i) ^ i for i in range(256)]
        self.rounds = {16: 10, 24: 12, 32: 14}[len(key)]
        self.rk = self._expand(key)

    def _expand(self, key):
        nk = len(key) // 4
        w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
        rcon = 1
        for i in range(nk, 4 * (self.rounds + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [self.sbox[b] for b in t]
                t[0] ^= rcon
                rcon = _xt(rcon)
            elif nk > 6 and i % nk == 4:
                t = [self.sbox[b] for b in t]
            w.append([a ^ b for a, b in zip(w[i - nk], t)])
        return [sum((w[4 * r + c] for c in range(4)), []) for r in range(self.rounds + 1)]

    def _enc_block(self, blk):
        s, rk, sb = list(blk), self.rk, self.sbox
        s = [a ^ b for a, b in zip(s, rk[0])]
        for r in range(1, self.rounds + 1):
            s = [sb[b] for b in s]
            s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3], s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
            if r != self.rounds:
                m2, m3 = self.m2, self.m3
                n = []
                for c in range(0, 16, 4):
                    a0, a1, a2, a3 = s[c:c + 4]
                    n += [m2[a0] ^ m3[a1] ^ a2 ^ a3, a0 ^ m2[a1] ^ m3[a2] ^ a3,
                          a0 ^ a1 ^ m2[a2] ^ m3[a3], m3[a0] ^ a1 ^ a2 ^ m2[a3]]
                s = n
            s = [a ^ b for a, b in zip(s, rk[r])]
        return bytes(s)

    def _dec_block(self, blk):
        rk, ib = self.rk, self.inv
        s = [a ^ b for a, b in zip(blk, rk[self.rounds])]
        for r in range(self.rounds - 1, -1, -1):
            s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11], s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
            s = [ib[b] for b in s]
            s = [a ^ b for a, b in zip(s, rk[r])]
            if r:
                m9, m11, m13, m14 = self.m9, self.m11, self.m13, self.m14
                n = []
                for c in range(0, 16, 4):
                    a0, a1, a2, a3 = s[c:c + 4]
                    n += [m14[a0] ^ m11[a1] ^ m13[a2] ^ m9[a3], m9[a0] ^ m14[a1] ^ m11[a2] ^ m13[a3],
                          m13[a0] ^ m9[a1] ^ m14[a2] ^ m11[a3], m11[a0] ^ m13[a1] ^ m9[a2] ^ m14[a3]]
                s = n
        return bytes(s)

    def encrypt(self, data):
        return b"".join(self._enc_block(data[i:i + 16]) for i in range(0, len(data), 16))

    def decrypt(self, data):
        return b"".join(self._dec_block(data[i:i + 16]) for i in range(0, len(data), 16))


class _CngAes:
    """AES-ECB pelo BCrypt do Windows (bcrypt.dll, ja no sistema): rapido e sem pacote extra."""

    def __init__(self, key):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.dll = ctypes.WinDLL("bcrypt")
        self.alg, self.key = wintypes.HANDLE(), wintypes.HANDLE()
        if self.dll.BCryptOpenAlgorithmProvider(ctypes.byref(self.alg), "AES", None, 0) != 0:
            raise OSError("BCryptOpenAlgorithmProvider")
        mode = "ChainingModeECB"
        if self.dll.BCryptSetProperty(self.alg, "ChainingMode", mode, (len(mode) + 1) * 2, 0) != 0:
            raise OSError("BCryptSetProperty")
        if self.dll.BCryptGenerateSymmetricKey(self.alg, ctypes.byref(self.key), None, 0, bytes(key), len(key), 0) != 0:
            raise OSError("BCryptGenerateSymmetricKey")

    def __del__(self):
        try:
            if self.key.value:
                self.dll.BCryptDestroyKey(self.key)
            if self.alg.value:
                self.dll.BCryptCloseAlgorithmProvider(self.alg, 0)
        except Exception:
            pass

    def _run(self, fn, data):
        ct = self.ct
        out = ct.create_string_buffer(len(data))
        n = self.wt.ULONG(0)
        if fn(self.key, bytes(data), len(data), None, None, 0, out, len(data), ct.byref(n), 0) != 0:
            raise OSError("BCrypt AES")
        return out.raw[:n.value]

    def encrypt(self, data):
        return self._run(self.dll.BCryptEncrypt, data) if data else b""

    def decrypt(self, data):
        return self._run(self.dll.BCryptDecrypt, data) if data else b""


class _CryptoAes:
    """pycryptodome (se estiver instalado)."""

    def __init__(self, key):
        from Crypto.Cipher import AES
        self.c = AES.new(bytes(key), AES.MODE_ECB)

    def encrypt(self, data):
        return self.c.encrypt(bytes(data))

    def decrypt(self, data):
        return self.c.decrypt(bytes(data))


BACKENDS = (("cng", _CngAes), ("pycryptodome", _CryptoAes), ("python", _PyAes))
_selected = {}


def aes(key, backend=None):
    """AES-ECB com a melhor opcao disponivel (ou a pedida: 'cng', 'pycryptodome', 'python')."""
    for name, cls in BACKENDS:
        if backend and name != backend:
            continue
        if backend is None and name in _selected and _selected[name] is False:
            continue
        try:
            obj = cls(key)
            _selected[name] = True
            obj.backend = name
            return obj
        except Exception:
            _selected[name] = False
            if backend:
                raise
    raise SelfError("nenhum AES disponivel")


def _xor(a, b):
    n = len(a)
    return (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).to_bytes(n, "big")


def cbc_decrypt(key, iv, data, backend=None):
    if len(data) % 16:
        raise SelfError("dados CBC fora de bloco de 16 bytes")
    return _xor(aes(key, backend).decrypt(data), bytes(iv) + bytes(data[:-16]))


def ctr_crypt(key, iv, data, backend=None):
    """AES-CTR com contador de 128 bits big-endian (a mesma funcao cifra e decifra)."""
    n = len(data)
    blocks = (n + 15) // 16
    start = int.from_bytes(iv, "big")
    counters = b"".join(((start + i) & _MASK128).to_bytes(16, "big") for i in range(blocks))
    ks = aes(key, backend).encrypt(counters)[:n]
    return _xor(data, ks)


# ------------------------------------------------------------------------------------------------ SELF

def parse_header(data):
    """Le o cabecalho SCE + o estendido do SELF. Devolve um dict com os offsets e campos."""
    if len(data) < 0x70 or data[:4] != b"SCE\x00":
        raise SelfError("nao e um EBOOT.BIN do PS3 (assinatura SCE ausente)")
    version, key_rev, htype, meta_off, header_len, data_len = _u("IHHIQQ", data, 4)
    if htype != 1:
        raise SelfError("o arquivo nao e um SELF (tipo de cabecalho %d)" % htype)
    (ext_ver, app_off, elf_off, phdr_off, shdr_off, secinfo_off, sce_off, ctrl_off, ctrl_size) = _u("9Q", data, 0x20)
    auth_id, vendor, self_type, app_ver = _u("QIIQ", data, app_off)
    h = dict(version=version, key_rev=key_rev, meta_off=meta_off, header_len=header_len, data_len=data_len,
             app_off=app_off, elf_off=elf_off, phdr_off=phdr_off, shdr_off=shdr_off, ctrl_off=ctrl_off,
             ctrl_size=ctrl_size, self_type=self_type, auth_id=auth_id)
    h["controls"] = list(_controls(data, ctrl_off, ctrl_size))
    return h


def _u(fmt, data, off):
    return struct.unpack_from(">" + fmt, data, off)


def _controls(data, off, size):
    end = off + size
    while off + 16 <= end:
        ctype, csize, nxt = _u("IIQ", data, off)
        if csize < 16 or off + csize > len(data):
            break
        yield ctype, bytes(data[off:off + csize])
        off += csize
        if not nxt and off >= end:
            break


def _elf_layout(data, elf_off):
    ident = data[elf_off:elf_off + 16]
    if ident[:4] != b"\x7fELF":
        raise SelfError("cabecalho ELF ausente dentro do SELF")
    if ident[4] == 2:
        phoff, shoff = _u("QQ", data, elf_off + 0x20)
        ehsize, phentsize, phnum, shentsize, shnum = _u("HHHHH", data, elf_off + 0x34)
    elif ident[4] == 1:
        phoff, shoff = _u("II", data, elf_off + 0x1C)
        ehsize, phentsize, phnum, shentsize, shnum = _u("HHHHH", data, elf_off + 0x28)
    else:
        raise SelfError("classe ELF desconhecida")
    return dict(is64=ident[4] == 2, ehsize=ehsize, phoff=phoff, shoff=shoff, phentsize=phentsize, phnum=phnum,
                shentsize=shentsize, shnum=shnum)


def _phdr(data, off, is64):
    if is64:
        _t, _f, p_off, _va, _pa, filesz, _msz, _al = _u("IIQQQQQQ", data, off)
    else:
        _t, p_off, _va, _pa, filesz, _msz, _f, _al = _u("IIIIIIII", data, off)
    return p_off, filesz


def keyset_for(self_type, key_rev):
    name = SELF_TYPES.get(self_type)
    if name is None:
        raise SelfError("tipo de SELF %d nao suportado (so APP e NPDRM)" % self_type)
    ks = KEYSETS.get((name, key_rev))
    if not ks:
        raise SelfError("revisao de chave 0x%X (%s) nao suportada por este launcher" % (key_rev, name))
    return bytes.fromhex(ks[0]), bytes.fromhex(ks[1])


class LicenseError(SelfError):
    """O EBOOT exige licenca (.rap) e ela nao veio ou nao e a deste jogo."""


def _npd(controls):
    return next((c for t, c in controls if t == 3 and len(c) >= 0x50 and c[16:20] == b"NPD\x00"), None)


def npdrm_info(data):
    """(content id, tipo de licenca) do bloco NPD do EBOOT, ou None se nao for NPDRM. Tipo 3 = livre; 1/2 = exige .rap."""
    try:
        npd = _npd(parse_header(data)["controls"])
    except (struct.error, IndexError, ValueError):
        return None
    if npd is None:
        return None
    return npd[0x20:0x50].split(b"\x00")[0].decode("ascii", "replace").upper(), _u("I", npd, 24)[0] & 3


def _decrypt_metadata_info(blob, h, controls, rif=None):
    """Decripta os 0x40 bytes (chave, iv) que protegem os cabecalhos. No NPDRM ha uma camada externa: AES-128-CBC
    (iv zero) com a klicensee passada por AES-128-ECB com NP_KLIC_KEY; depois vem a camada AES-256 da revisao.
    Licenca livre: a klicensee e a publica. Licenca paga (T-878, digital): a klicensee e a chave RIF que sai do .rap
    DA PESSOA (rap.rap_to_rif); ela so existe na memoria de quem chama, nunca e gravada aqui."""
    erk, riv = keyset_for(h["self_type"], h["key_rev"])
    if SELF_TYPES[h["self_type"]] != "NPDRM":
        return cbc_decrypt(erk, riv, blob)
    npd = _npd(controls)
    if npd is None:
        raise SelfError("SELF NPDRM sem o bloco de licenca")
    if _u("I", npd, 24)[0] & 3 == LICENSE_FREE:
        klic = NP_KLIC_FREE
    elif rif is None:
        raise LicenseError("este EBOOT exige licenca (RAP): use o .rap da sua compra")
    else:
        klic = bytes(rif)
    npkey = aes(NP_KLIC_KEY).decrypt(klic)
    return cbc_decrypt(erk, riv, cbc_decrypt(npkey, bytes(16), blob))


def metadata_ok(info):
    return len(info) == 0x40 and not any(info[16:32]) and not any(info[48:64])


def license_ok(data, rif=None):
    """True se a licenca (livre, ou a chave RIF dada) abre o cabecalho do EBOOT. Nao decripta o resto (rapido)."""
    try:
        h = parse_header(data)
        base = 0x20 + h["meta_off"]
        return metadata_ok(_decrypt_metadata_info(bytes(data[base:base + 0x40]), h, h["controls"], rif))
    except (SelfError, struct.error, IndexError, ValueError):
        return False


def decrypt_self(data, progress=None, rif=None):
    """data = bytes do EBOOT.BIN. Devolve os bytes do ELF decriptado (nao confere SHA: quem chama confere).
    rif = chave RIF (16 B) do .rap da pessoa, so para EBOOT de licenca paga."""
    try:
        return _decrypt_self(data, progress, rif)
    except (struct.error, IndexError, ValueError, MemoryError):
        raise SelfError("EBOOT.BIN truncado ou corrompido (copia incompleta?)")


def _decrypt_self(data, progress, rif=None):
    h = parse_header(data)
    base = 0x20 + h["meta_off"]
    blob = bytes(data[base:base + 0x40])
    info = _decrypt_metadata_info(blob, h, h["controls"], rif)
    if not metadata_ok(info):
        if rif is not None:
            raise LicenseError("a licenca (.rap) nao abre este EBOOT: ela e de outro jogo ou de outra conta")
        raise SelfError("nao consegui abrir o cabecalho (chave da revisao 0x%X nao confere)" % h["key_rev"])
    key, iv = info[:16], info[32:48]
    hdr_start = base + 0x40
    hdr = ctr_crypt(key, iv, bytes(data[hdr_start:h["header_len"]]))
    sig_len, _unk, nsec, nkeys, opt_size = _u("QIIII", hdr, 0)
    secs = [_u("QQIIIIIIII", hdr, 0x20 + 0x30 * i) for i in range(nsec)]
    keys_off = 0x20 + 0x30 * nsec
    keys = [hdr[keys_off + 16 * i:keys_off + 16 * i + 16] for i in range(nkeys)]

    el = _elf_layout(data, h["elf_off"])
    phsize = el["phentsize"] * el["phnum"]
    out = bytearray()

    def put(off, blob_):
        if len(out) < off + len(blob_):
            out.extend(bytes(off + len(blob_) - len(out)))
        out[off:off + len(blob_)] = blob_

    put(0, data[h["elf_off"]:h["elf_off"] + el["ehsize"]])
    put(el["phoff"], data[h["phdr_off"]:h["phdr_off"] + phsize])
    total = sum(s[1] for s in secs if s[2] == 2) or 1
    done = 0
    for off, size, stype, index, _hashed, _sha, encrypted, kidx, iidx, compressed in secs:
        if stype != 2:
            continue
        if index >= el["phnum"]:
            raise SelfError("secao aponta para um program header que nao existe")
        p_off, filesz = _phdr(data, h["phdr_off"] + index * el["phentsize"], el["is64"])
        chunk = bytes(data[off:off + size])
        if encrypted == 3:
            if kidx >= nkeys or iidx >= nkeys:
                raise SelfError("secao com indice de chave invalido")
            chunk = ctr_crypt(keys[kidx], keys[iidx], chunk)
        if compressed == 2:
            try:
                chunk = zlib.decompress(chunk)
            except zlib.error:
                raise SelfError("dados do EBOOT.BIN incompletos ou corrompidos (copia incompleta?)")
        if len(chunk) != filesz:
            raise SelfError("secao com tamanho inesperado (%d x %d)" % (len(chunk), filesz))
        put(p_off, chunk)
        done += size
        if progress:
            progress(done / total)
    if el["shoff"] and el["shnum"]:
        put(el["shoff"], data[h["shdr_off"]:h["shdr_off"] + el["shentsize"] * el["shnum"]])
    return bytes(out)


def decrypt_file(src, dst, expected_sha256=None, progress=None, rif=None):
    """Decripta src (EBOOT.BIN) para dst (.elf). Com expected_sha256 (um SHA ou uma lista de SHAs aceitos, T-878: o 1.12
    digital), so grava se bater. Devolve o SHA-256 do ELF."""
    with open(src, "rb") as f:
        data = f.read()
    elf = decrypt_self(data, progress, rif)
    sha = hashlib.sha256(elf).hexdigest()
    accepted = (expected_sha256,) if isinstance(expected_sha256, str) else tuple(expected_sha256 or ())
    if accepted and sha not in accepted:
        raise SelfError("o ELF gerado nao confere (SHA %s...)" % sha[:16])
    tmp = str(dst) + ".part"
    with open(tmp, "wb") as f:
        f.write(elf)
    os.replace(tmp, dst)
    return sha
