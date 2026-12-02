"""SDATA do PS3 (.sdat com cabecalho NPD): decifrar como o RPCS3 faz ao instalar uma PKG (T-269).

O patch.sdat da atualizacao 01.30 vem na PKG oficial cifrado (flags 0x0100003c: SDATA, chave cifrada 0x08, e a variante
0x20, com 0x20 bytes de metadado antes de cada bloco). O RPCS3 grava a pasta do jogo com ele ja decifrado (FSHb); a
receita e o runtime esperam essa forma. A chave do SDATA e publica (a mesma do extract_jobmods.py e do unedat.cpp do
RPCS3); o AES e o do launcher (selfdec: BCrypt do Windows, pycryptodome ou Python puro).
Provado em 02/12: o patch.sdat da PKG 01.30 decifrado aqui = o do hdd0 do RPCS3, byte a byte (sha256 5f2d084c...)."""
import os
import struct
from pathlib import Path

import selfdec

SDAT_KEY = bytes([0x0D, 0x65, 0x5E, 0xF8, 0xE6, 0x74, 0xA9, 0x8A, 0xB8, 0x50, 0x5C, 0xFA, 0x7D, 0x01, 0x29, 0x33])
EDAT_KEY_0 = bytes([0xBE, 0x95, 0x9C, 0xA8, 0x30, 0x8D, 0xEF, 0xA2, 0xE5, 0xE1, 0x80, 0xC6, 0x37, 0x12, 0xA9, 0xAE])
F_COMPRIMIDO, F_CHAVE_CIFRADA, F_META_POR_BLOCO, F_SDATA = 0x01, 0x08, 0x20, 0x01000000


def decifrar(d):
    """bytes decifrados do SDATA, ou None se nao for SDATA que este codigo sabe abrir (ja decifrado, EDAT, comprimido)."""
    if len(d) < 0x100 or d[:3] != b"NPD":
        return None
    digest, dev_hash = d[0x40:0x50], d[0x60:0x70]
    flags, bs = struct.unpack_from(">II", d, 0x80)
    tam = struct.unpack_from(">Q", d, 0x88)[0]
    if not flags & F_SDATA or flags & F_COMPRIMIDO or not bs or not tam:
        return None
    n = (tam + bs - 1) // bs
    meta = bool(flags & F_META_POR_BLOCO)
    fim = 0x100 + (n * (0x20 + bs) if meta else n * 0x10 + n * bs)
    if len(d) < fim - bs:                                   # o ultimo bloco pode ser parcial
        return None
    ecb = selfdec.aes(bytes(a ^ b for a, b in zip(dev_hash, SDAT_KEY)))
    out = bytearray()
    for bn in range(n):
        ln = bs if not (bn == n - 1 and tam % bs) else tam % bs
        pad = (ln + 15) & ~15
        off = 0x100 + bn * (0x20 + bs) + 0x20 if meta else 0x100 + n * 0x10 + bn * bs
        kr = ecb.encrypt(dev_hash[:12] + struct.pack(">I", bn))
        kf = selfdec.cbc_decrypt(EDAT_KEY_0, b"\0" * 16, kr) if flags & F_CHAVE_CIFRADA else kr
        out += selfdec.cbc_decrypt(kf, digest, d[off:off + pad])[:ln]
    return bytes(out[:tam])


def decifrar_pasta(usrdir, log=print):
    """Decifra no lugar os .sdat cifrados do USRDIR (troca atomica). Devolve os nomes decifrados ([] = nada a fazer)."""
    feitos = []
    u = Path(usrdir)
    if not u.is_dir():
        return feitos
    for p in sorted(u.glob("*.sdat")):
        with open(p, "rb") as f:
            if f.read(3) != b"NPD":
                continue
        plain = decifrar(p.read_bytes())
        if plain is None:
            log(f"  {p.name}: cifrado num formato que nao sei abrir (fica como esta)")
            continue
        tmp = p.with_name(p.name + ".decifrando")
        tmp.write_bytes(plain)
        os.replace(tmp, p)
        log(f"  {p.name}: decifrado ({len(plain)} bytes), como o RPCS3 faz ao instalar")
        feitos.append(p.name)
    return feitos
