"""T-533: .rap (licença da conta PSN de quem comprou a DLC) -> chave RIF que o runtime usa nos .edat pagos.

O runtime (ps3recomp libs/filesystem/edat.c) abre um .edat de licença paga (tipo 1/2) com a chave RIF do
comprador, lida de <arquivo>.edat.rifkey (16 bytes) ou de $PS3_RIF_KEY. Ele não lê .rap. Este módulo faz a
conversão rap -> chave RIF (o algoritmo público, o mesmo do rap_to_rif do RPCS3, Crypto/unedat.cpp) e o
"Adicionar DLC" grava o .rifkey ao lado de cada .edat pago cujo content id é o nome do .rap.

As constantes do algoritmo são as da plataforma (iguais para todo .rap), e ficam no fonte como a chave pública
dos PKG e as do selfdec (regra do usuario, 02/11). A chave RIF de cada pessoa só é gravada na pasta do update
dela, nunca no repositório.

Prova (06/11): o .rap da conta + o data.edat pago (licença 2) do LittleBigPlanet que estão no PC: a chave daqui
decifra o arquivo no edat.c com o hash de todos os blocos conferido.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import selfdec  # noqa: E402

RAP_KEY = bytes.fromhex("869F7745C13FD890CCF29188E3CC3EDF")
RAP_PBOX = bytes.fromhex("0C030604010B0F0802070005 0A0E0D09".replace(" ", ""))
RAP_E1 = bytes.fromhex("A93E1FD67C55A329B75FDDA62A95C7A5")
RAP_E2 = bytes.fromhex("67D45DA3296D006A4E7C537BF5538C74")


class RapError(ValueError):
    pass


def rap_to_rif(rap):
    """Os 16 bytes do .rap -> os 16 bytes da chave RIF (a mesma que o PS3_RIF_KEY / .rifkey do runtime espera)."""
    rap = bytes(rap)
    if len(rap) != 16:
        raise RapError(f"um .rap tem 16 bytes (este tem {len(rap)})")
    key = bytearray(selfdec.aes(RAP_KEY).decrypt(rap))     # CBC de 1 bloco com IV zero = ECB
    for _round in range(5):
        for p in RAP_PBOX:
            key[p] ^= RAP_E1[p]
        for i in range(15, 0, -1):
            key[RAP_PBOX[i]] ^= key[RAP_PBOX[i - 1]]
        o = 0                                                # subtrai E2 com empréstimo, na ordem da PBOX
        for p in RAP_PBOX:                                   # (= os três ramos do rap_to_rif do RPCS3)
            v = key[p] - RAP_E2[p] - o
            o = 1 if v < 0 else 0
            key[p] = v & 0xFF
    return bytes(key)


def rif_to_rap(rif):
    """O inverso (para gerar .rap de teste a partir de uma chave conhecida)."""
    key = bytearray(bytes(rif))
    if len(key) != 16:
        raise RapError("uma chave RIF tem 16 bytes")
    for _round in range(5):
        o = 0
        for p in RAP_PBOX:                                   # desfaz a subtração com empréstimo (soma com vai-um)
            v = key[p] + RAP_E2[p] + o
            o = 1 if v > 0xFF else 0
            key[p] = v & 0xFF
        for i in range(1, 16):
            key[RAP_PBOX[i]] ^= key[RAP_PBOX[i - 1]]
        for p in RAP_PBOX:
            key[p] ^= RAP_E1[p]
    return selfdec.aes(RAP_KEY).encrypt(bytes(key))


def read_rap(path):
    data = Path(path).read_bytes()
    if len(data) != 16:
        raise RapError(f"{Path(path).name}: um .rap tem 16 bytes (este tem {len(data)})")
    return data


def rap_content_id(path):
    """O content id que o .rap licencia é o nome do arquivo (UP9000-BCUS98472_00-XXXX.rap)."""
    return Path(path).stem.upper()


def edat_content_id(path):
    """Content id do cabeçalho NPD (0x10..0x3F) ou '' se não for um .edat."""
    try:
        with open(path, "rb") as f:
            h = f.read(0x40)
    except OSError:
        return ""
    if len(h) < 0x40 or h[:4] != b"NPD\0":
        return ""
    return h[0x10:0x40].split(b"\0")[0].decode("ascii", "replace").upper()


def edat_license(path):
    try:
        with open(path, "rb") as f:
            h = f.read(12)
    except OSError:
        return None
    if len(h) < 12 or h[:4] != b"NPD\0":
        return None
    return struct.unpack(">I", h[8:12])[0]
