"""T-877: a ISO do disco (BCUS98472) sem extrair.

Implementacao propria, so com a biblioteca padrao (o AES vem do selfdec: BCrypt do Windows). O formato foi conferido
na leitura do ISO.cpp do RPCS3 (24/11), sem copiar codigo:
- ISO9660: descritor primario no setor 16 ("CD001"), diretorios com registros de tamanho variavel; arquivo grande pode
  vir em varios trechos (bandeira 0x80 = "continua no proximo registro").
- PS3: setor 0 = tabela de regioes. u32 BE no byte 0 = N; ha 2N-1 regioes, a i-esima termina no u32 BE do byte
  12 + 4i. Regiao par = aberta e inclui o setor gravado; regiao impar = cifrada e termina ANTES do setor gravado.
- Setor cifrado: AES-128-CBC, IV = 12 zeros + numero do setor (u32 BE); cada setor e independente.
- Chave: o arquivo .dkey/.key da pessoa (16 bytes crus ou 32 caracteres hex) e a propria chave AES. A ISO "3k3y"
  cifrada traz o D1 no byte 0xF80 do setor 0; a chave e o AES-128-CBC do D1 com KEY_D1/IV_D1 (constantes da
  plataforma, iguais para todo disco). "Decrypted 3K BLD" no byte 0xF70 = ISO ja decifrada.

A ISO decifrada (ou a copia decifrada que o launcher cria a partir da cifrada) e montada pelo proprio Windows
(Mount-DiskImage, so leitura): o jogo le a unidade montada como se fosse a pasta do disco. A chave nunca e gravada
em log nem no estado do launcher: so passa pela memoria enquanto a copia e feita.
"""
import hashlib
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import selfdec  # noqa: E402

SECTOR = 2048
PVD_LBA = 16
KEY_D1 = bytes.fromhex("380bcf0b53455b3c7817ab4fa3ba90ed")
IV_D1 = bytes.fromhex("69474772af6fdab342743aefaa186287")
W_ENC = b"Encrypted 3K BLD"
W_DEC = b"Decrypted 3K BLD"
# arquivo do disco -> comeco que ele tem quando esta aberto (decifrado): o mesmo teste do RPCS3 para "ISO cifrada"
DEC_MAGICS = (("PS3_GAME/USRDIR/EBOOT.BIN", b"SCE\x00"), ("PS3_GAME/LICDIR/LIC.DAT", b"PS3LICDA"))
CHUNK_SECTORS = 4096                 # 8 MB por leitura na copia decifrada


class IsoError(ValueError):
    pass


def parse_key(data):
    """Conteudo do .dkey/.key (ou o texto digitado) -> 16 bytes. Aceita 16 bytes crus ou 32 caracteres hex."""
    if isinstance(data, str):
        data = data.encode("ascii", "replace")
    raw = bytes(data)
    if len(raw) == 16 and not re.fullmatch(rb"[0-9A-Fa-f]{16}", raw):
        return raw
    txt = re.sub(rb"\s+", b"", raw)
    if re.fullmatch(rb"[0-9A-Fa-f]{32}", txt):
        return bytes.fromhex(txt.decode("ascii"))
    raise IsoError("a chave do disco tem 32 caracteres hexadecimais (0-9, A-F) ou 16 bytes")


def read_key_file(path):
    p = Path(path)
    if p.stat().st_size > 4096:
        raise IsoError("isto nao parece um arquivo .dkey (grande demais)")
    return parse_key(p.read_bytes())


def key_from_d1(d1):
    """D1 (16 bytes) -> chave do disco: um bloco de AES-128-CBC com KEY_D1 e IV_D1 = ECB(D1 xor IV_D1)."""
    block = bytes(a ^ b for a, b in zip(d1, IV_D1))
    return bytes(selfdec.aes(KEY_D1).encrypt(block))


def parse_regions(sec0, total_sectors):
    """Tabela do setor 0 -> [(primeiro, ultimo, cifrada)] em setores (inclusivo). Tabela ausente ou absurda = uma regiao
    aberta com o disco inteiro (ISO comum ou ISO decifrada sem tabela)."""
    plain = [(0, max(0, total_sectors - 1), False)]
    if len(sec0) < 16:
        return plain
    n = struct.unpack_from(">I", sec0, 0)[0]
    if n < 1 or n > 127 or 12 + 4 * (2 * n - 1) > len(sec0):
        return plain
    out, first = [], 0
    for i in range(2 * n - 1):
        v = struct.unpack_from(">I", sec0, 12 + 4 * i)[0]
        last = v - (i % 2)
        if last < first - 1 or last >= total_sectors + 1:
            return plain
        out.append((first, last, i % 2 == 1))
        first = last + 1
    if first < total_sectors:
        out.append((first, total_sectors - 1, False))
    return out


class Iso:
    """Uma ISO de disco de PS3 aberta para leitura (sem montar). key = 16 bytes da chave do disco (ou None)."""

    def __init__(self, path, key=None):
        self.path = Path(path)
        self.f = open(self.path, "rb")
        try:
            self.size = os.fstat(self.f.fileno()).st_size
            self.total = self.size // SECTOR
            head = self._raw(0, 2)
            pvd = self._raw(PVD_LBA, 1)
            if len(pvd) < SECTOR or pvd[1:6] != b"CD001":
                raise IsoError("nao e uma imagem de disco ISO (sem o descritor CD001 no setor 16)")
            self.watermark = head[0xF70:0xF80]
            self.regions = parse_regions(head[:SECTOR], self.total)
            if self.watermark == W_DEC:
                self.regions = [(0, max(0, self.total - 1), False)]
            self.key = key
            if self.key is None and self.watermark == W_ENC:
                self.key = key_from_d1(head[0xF80:0xF90])
            self._aes = None
            root = pvd[156:156 + 34]
            self.root = (struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0])
        except Exception:
            self.f.close()
            raise

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    # ------------------------------------------------------------ setores
    def _raw(self, lba, count):
        self.f.seek(lba * SECTOR)
        return self.f.read(count * SECTOR)

    def encrypted_sector(self, lba):
        return any(a <= lba <= b and enc for a, b, enc in self.regions)

    @property
    def has_encrypted_regions(self):
        return any(enc and b >= a for a, b, enc in self.regions)

    def _decrypt_run(self, lba, data):
        """Decifra setores inteiros consecutivos (todos cifrados), cada um com o proprio IV."""
        if self._aes is None:
            self._aes = selfdec.aes(self.key)
        ecb = bytes(self._aes.decrypt(data))
        prev = bytearray(len(data))
        for i in range(len(data) // SECTOR):
            o = i * SECTOR
            prev[o + 12:o + 16] = struct.pack(">I", lba + i)
            prev[o + 16:o + SECTOR] = data[o:o + SECTOR - 16]
        n = len(data)
        return (int.from_bytes(ecb, "big") ^ int.from_bytes(prev, "big")).to_bytes(n, "big")

    def read(self, lba, count, decrypt=True):
        """Setores [lba, lba+count) ja decifrados onde a regiao e cifrada (se houver chave e decrypt=True)."""
        data = self._raw(lba, count)
        if not decrypt or self.key is None or not self.has_encrypted_regions:
            return data
        out, i = bytearray(), 0
        nsec = len(data) // SECTOR
        while i < nsec:
            enc = self.encrypted_sector(lba + i)
            j = i + 1
            while j < nsec and self.encrypted_sector(lba + j) == enc:
                j += 1
            part = data[i * SECTOR:j * SECTOR]
            out += self._decrypt_run(lba + i, part) if enc else part
            i = j
        out += data[nsec * SECTOR:]
        return bytes(out)

    # ------------------------------------------------------------ ISO9660
    def listdir(self, extent):
        """Entradas de um diretorio (lba, tamanho) -> {NOME: [(lba, tamanho), ...], eh_pasta} (nomes em maiusculas, sem ;1)."""
        lba, size = extent
        data = self.read(lba, (size + SECTOR - 1) // SECTOR)[:size]
        out, pos, last = {}, 0, None
        while pos < len(data):
            ln = data[pos]
            if ln == 0:                                # resto do setor vazio: pula para o proximo
                pos = (pos // SECTOR + 1) * SECTOR
                continue
            rec = data[pos:pos + ln]
            if len(rec) < 34:
                break
            e_lba, e_size, flags, nlen = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0], rec[25], rec[32]
            name = rec[33:33 + nlen]
            pos += ln
            if name in (b"\x00", b"\x01"):
                continue
            nm = name.decode("ascii", "replace").split(";")[0].rstrip(".").upper()
            if last is not None and last[0] == nm:     # trecho seguinte de um arquivo grande
                last[1].append((e_lba, e_size))
            else:
                out[nm] = ([(e_lba, e_size)], bool(flags & 2))
            last = (nm, out[nm][0]) if flags & 0x80 else None
        return out

    def lookup(self, path):
        """'PS3_GAME/USRDIR/EBOOT.BIN' -> ([(lba, tamanho)...], eh_pasta) ou None. Sem diferenca de maiusculas."""
        cur = ([self.root], True)
        for part in [p for p in re.split(r"[\\/]+", path) if p]:
            if not cur[1]:
                return None
            ents = self.listdir(cur[0][0])
            cur = ents.get(part.upper())
            if cur is None:
                return None
        return cur

    def file_size(self, path):
        e = self.lookup(path)
        if e is None or e[1]:
            raise FileNotFoundError(f"nao achei {path} na ISO")
        return sum(s for _l, s in e[0])

    def iter_file(self, path, chunk_sectors=512, decrypt=True):
        e = self.lookup(path)
        if e is None or e[1]:
            raise FileNotFoundError(f"nao achei {path} na ISO")
        for lba, size in e[0]:
            done = 0
            while done < size:
                n = min(chunk_sectors, (size - done + SECTOR - 1) // SECTOR)
                b = self.read(lba + done // SECTOR, n, decrypt)
                take = min(len(b), size - done)
                if take <= 0:
                    raise IsoError(f"a ISO acaba no meio de {path} (arquivo cortado?)")
                yield b[:take]
                done += take

    def read_file(self, path, decrypt=True):
        return b"".join(self.iter_file(path, decrypt=decrypt))

    def sha256(self, path):
        h = hashlib.sha256()
        for b in self.iter_file(path):
            h.update(b)
        return h.hexdigest()

    def head(self, path, n=16, decrypt=True):
        e = self.lookup(path)
        if e is None or e[1] or not e[0][0][1]:
            return None
        lba, size = e[0][0]
        return self.read(lba, 1, decrypt)[:min(n, size)]

    # ------------------------------------------------------------ cifrada ou aberta
    def needs_key(self):
        """True se algum arquivo de prova (EBOOT, LIC.DAT) esta cifrado na imagem: sem a chave o jogo nao le."""
        if not self.has_encrypted_regions:
            return False
        for path, magic in DEC_MAGICS:
            h = self.head(path, len(magic), decrypt=False)
            if h is not None and h != magic:
                return True
        return False

    def key_ok(self):
        """Com a chave, os arquivos de prova aparecem abertos (a chave e deste disco)."""
        if self.key is None:
            return False
        seen = False
        for path, magic in DEC_MAGICS:
            h = self.head(path, len(magic), decrypt=True)
            if h is not None:
                seen = True
                if h != magic:
                    return False
        return seen

    def decrypt_to(self, dst, progress=None, cancel=None):
        """Grava a imagem inteira com as regioes cifradas abertas em dst (via .partial + rename). progress(feito, total)."""
        if self.key is None:
            raise IsoError("falta a chave do disco (.dkey)")
        dst = Path(dst)
        tmp = dst.with_name(dst.name + ".partial")
        try:
            with open(tmp, "wb") as out:
                lba = 0
                while lba < self.total:
                    if cancel is not None and cancel():
                        raise InterruptedError("cancelado")
                    n = min(CHUNK_SECTORS, self.total - lba)
                    out.write(self.read(lba, n))
                    lba += n
                    if progress:
                        progress(lba, self.total)
                rest = self.size - self.total * SECTOR
                if rest:
                    self.f.seek(self.total * SECTOR)
                    out.write(self.f.read(rest))
            os.replace(tmp, dst)
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
        return dst


def decrypted_copy_path(iso_path, dest_dir=None):
    p = Path(iso_path)
    return Path(dest_dir or p.parent) / (p.stem + " (decifrada).iso")


def is_iso_path(p):
    return bool(p) and str(p).lower().endswith(".iso") and Path(p).is_file()


def find_key_file(iso_path):
    """O .dkey/.key ao lado da ISO com o mesmo nome (como o redump entrega), ou None."""
    p = Path(iso_path)
    for ext in (".dkey", ".key"):
        c = p.with_suffix(ext)
        if c.is_file():
            return c
    return None


# ---------------------------------------------------------------- montar pelo Windows
def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def mount(iso_path, run=subprocess.run):
    """Monta a ISO (so leitura) e devolve a raiz da unidade ('E:\\'). Se ja estava montada, devolve a mesma unidade."""
    q = _ps_quote(Path(iso_path).resolve())
    ps = ("$ErrorActionPreference='Stop';$i=Get-DiskImage -ImagePath %s;"
          "if(-not $i.Attached){$i=Mount-DiskImage -ImagePath %s -StorageType ISO -Access ReadOnly -PassThru};"
          "$l=($i|Get-Volume).DriveLetter;if(-not $l){Start-Sleep -Milliseconds 700;$l=(Get-DiskImage -ImagePath %s|Get-Volume).DriveLetter};"
          "Write-Output $l") % (q, q, q)
    r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
            timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    letter = (r.stdout or "").strip().splitlines()[-1:] if r.returncode == 0 else []
    if not letter or not re.fullmatch(r"[A-Za-z]", letter[0].strip()):
        err = (r.stderr or r.stdout or "").strip().splitlines()
        raise IsoError("o Windows nao montou a ISO" + (f": {err[-1][:200]}" if err else ""))
    return letter[0].strip().upper() + ":\\"


def unmount(iso_path, run=subprocess.run):
    q = _ps_quote(Path(iso_path).resolve())
    r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "Dismount-DiskImage -ImagePath %s | Out-Null" % q],
            capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode == 0
