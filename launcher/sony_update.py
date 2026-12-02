"""T-502: baixar a atualização 1.12 do BCUS98472 do servidor oficial da Sony (05/11).
T-252 (LBP1, 02/12): título e versão-alvo vêm do referencia.json (NPUA80472, 01.30; cadeia real 01.28 + 01.30). Onde o
texto abaixo diz BCUS98472/01.12, leia o título/versão do referencia.json.

O jogador não precisa mais trazer a pasta do update. É o mesmo caminho que o PS3 e o RPCS3 usam:
1. lista pública de updates do título:
   https://a0.ww.np.dl.playstation.net/tpl/np/BCUS98472/BCUS98472-ver.xml
   Cada <package> traz version, size, sha1sum, url e ps3_system_ver.
2. baixa os PKG da cadeia até a 01.12 e confere tamanho e SHA-1;
3. extrai os PKG em ordem (o mais novo sobrescreve) numa pasta com a mesma forma de dev_hdd0/game/BCUS98472
   (PARAM.SFO + USRDIR/EBOOT.BIN + psarc). É a forma que core.check_update espera.
4. dali em diante segue o caminho de sempre: core.decrypt_eboot com o SHA-256 do ELF 1.12 (referencia.json) e montar.

Formato do PKG do PS3 escrito a partir da documentação pública (psdevwiki: PKG files), sem código de terceiros:
- cabeçalho big-endian com magic 7F 'PKG', revisão 0x8000 (retail) e tipo 1 (PS3);
- área de dados em AES-128-CTR com a chave pública dos PKG do PS3 e o contador = data_riv + (offset / 16);
- tabela de itens com 0x20 bytes por item: nome, dados, tamanho e flags (tipo 4 = pasta).
O AES é o do selfdec (BCrypt do Windows, pycryptodome ou Python puro). As chaves públicas ficam no fonte, como as do
selfdec (regra do usuario, 02/11).

Segurança:
- A lista XML vem por HTTPS com uma CA da Sony que o Windows pode não conhecer. Se a verificação falhar, tenta de novo
  sem verificar, só nessa URL, e avisa no log.
- Os PKG vêm por HTTP, de *.dl.playstation.net. A integridade vem do SHA-1 da lista + o SHA-1 interno do PKG (rodapé)
  + o SHA-256 do ELF 1.12 depois de decriptar, que é a prova forte.
- Se referencia.json tiver "update_pkgs" (tamanho e sha1 de cada versão), exige igualdade. Isso deixa de depender do
  TLS; fica pronto para fixar depois do 1º teste real.
- T-574: sony_blocos.json tem o SHA-1 de cada bloco de 8 MB do PKG conhecido. Se o PKG chegar errado (na VM de
  08/11 veio errado 2x seguidas e certo depois; os 6 servidores da Akamai testados em 08/11 entregam certo, então o
  provável é um servidor da CDN com cópia ruim por alguns minutos), troca só os blocos errados por Range, pedindo a
  outro IP da CDN se o mesmo servidor errar de novo. O log diz se o bloco estragou na rede ou no disco. O PKG final
  continua conferido inteiro (SHA-1 da lista + rodapé + fixado).

Nada é baixado sem a confirmação da pessoa (a tela pergunta com o tamanho). DLC não vem daqui: precisa de licença e
continua só pela pasta do usuário.

Teste sem rede:  python launcher/sony_update.py --simular   (XML e PKG sintéticos, servidor falso)
"""
import argparse
import hashlib
import http.client
import os
import socket
import re
import shutil
import time
import ssl
import struct
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pathnorm  # noqa: E402
import selfdec  # noqa: E402

def _referencia():
    """referencia.json do launcher (sem importar o core: o core importa quem importa este)."""
    try:
        import json
        return json.loads((Path(__file__).resolve().parent / "referencia.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# T-252 (LBP1, pedido do 02/12): o titulo e a versao-alvo vem do referencia.json (NPUA80472 e 01.30; no All-Stars
# eram fixos no BCUS98472 1.12). A lista real da Sony (02/12) tem 01.28 (81 MB) e 01.30 (6,5 MB): cadeia, nao cumulativa.
_REF = _referencia()
TITLE = _REF.get("title_id") or "NPUA80472"
TARGET = _REF.get("update_app_ver") or "01.30"
XML_URL = "https://a0.ww.np.dl.playstation.net/tpl/np/{tid}/{tid}-ver.xml"
PKG_HOST_SUFFIX = ".dl.playstation.net"
PKG_KEY_PS3 = bytes.fromhex("2E7B71D7C9C9A14EA3221F188828B8F8")   # chave pública dos PKG retail do PS3
PKG_MAGIC = b"\x7fPKG"
MAX_XML = 1 << 20                   # 1 MB: a lista real tem poucos KB
MAX_PKG = 8 << 30                   # teto por PKG (8 GB)
CHUNK = 4 << 20                     # 4 MB por bloco de leitura/decriptação
USER_AGENT = "LBPPort-Launcher"
BLOCOS_JSON = Path(__file__).resolve().parent / "sony_blocos.json"   # T-574: SHA-1 de cada bloco do PKG conhecido
REPARO_MAX = 0.25                   # T-574: acima de 1/4 dos blocos errados, baixa o PKG inteiro de novo


class UpdateError(Exception):
    """Erro com mensagem curta e clara para o usuário."""


# ------------------------------------------------------------------ lista de updates (XML)
class Package:
    def __init__(self, version, url, size, sha1, system_ver=""):
        self.version, self.url, self.size, self.sha1, self.system_ver = version, url, int(size), sha1.lower(), system_ver

    @property
    def name(self):
        return Path(urllib.parse.urlparse(self.url).path).name or f"{TITLE}-{self.version}.pkg"

    def __repr__(self):
        return f"Package({self.version}, {self.size} B, {self.name})"


def vkey(v):
    """'01.12' -> (1, 12): ordem numérica das versões."""
    try:
        return tuple(int(p) for p in str(v).split("."))
    except ValueError:
        raise UpdateError(f"versão inválida na lista da Sony: {v!r}")


def _pkg_url_ok(url):
    u = urllib.parse.urlparse(url)
    return u.scheme in ("http", "https") and (u.hostname or "").lower().endswith(PKG_HOST_SUFFIX)


def parse_ver_xml(text, title=TITLE):
    """Pacotes da lista <titlepatch><tag><package .../></tag></titlepatch>, em ordem de versão."""
    if isinstance(text, bytes):
        if len(text) > MAX_XML:
            raise UpdateError("a lista de updates veio grande demais")
        text = text.decode("utf-8", "replace")
    if len(text) > MAX_XML or "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise UpdateError("a lista de updates veio num formato inesperado")
    try:
        root = ET.fromstring(text.strip())
    except ET.ParseError as e:
        raise UpdateError(f"a lista de updates não é um XML válido ({e})")
    if root.tag != "titlepatch":
        raise UpdateError("a lista de updates não tem <titlepatch>")
    if root.get("titleid") and root.get("titleid") != title:
        raise UpdateError(f"a lista é do {root.get('titleid')}, não do {title}")
    out = []
    for p in root.iter("package"):
        try:
            pkg = Package(p.get("version", ""), p.get("url", ""), p.get("size", "0"), p.get("sha1sum", ""),
                          p.get("ps3_system_ver", ""))
        except ValueError:
            raise UpdateError("um pacote da lista não tem tamanho válido")
        vkey(pkg.version)
        if not _pkg_url_ok(pkg.url):
            raise UpdateError(f"endereço de pacote fora do servidor da Sony: {pkg.url}")
        if len(pkg.sha1) != 40 or any(c not in "0123456789abcdef" for c in pkg.sha1):
            raise UpdateError(f"SHA-1 inválido na lista para a versão {pkg.version}")
        if not 0 < pkg.size <= MAX_PKG:
            raise UpdateError(f"tamanho inválido na lista para a versão {pkg.version}")
        out.append(pkg)
    if not out:
        raise UpdateError("a lista da Sony não tem nenhum pacote")
    out.sort(key=lambda k: vkey(k.version))
    return out


def chain_to(pkgs, target=TARGET):
    """Cadeia até a versão alvo, em ordem.
    O PS3 instala os updates em sequência. Sem saber se a versão-alvo é cumulativa, a cadeia inteira é o caminho
    seguro: o mais novo sobrescreve o que mudou. Se referencia.json disser "update_cumulativo": true, fica só a alvo."""
    if not any(p.version == target for p in pkgs):
        raise UpdateError(f"a lista da Sony não tem a versão {target}")
    return [p for p in pkgs if vkey(p.version) <= vkey(target)]


def _unverified_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def fetch_ver_xml(title=TITLE, opener=None, timeout=15, log=print):
    """Baixa a lista (poucos KB). Devolve (texto, verificado). Só tenta sem verificar o certificado se a verificação
    falhar (a CA é da Sony) e só nesta URL."""
    url = XML_URL.format(tid=title)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if opener is not None:
        try:
            with opener(req, timeout=timeout) as r:
                return r.read(MAX_XML + 1), True
        except (urllib.error.URLError, OSError) as e:
            raise UpdateError(f"não consegui falar com o servidor da Sony ({getattr(e, 'reason', e)})")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(MAX_XML + 1), True
    except urllib.error.URLError as e:
        if not isinstance(getattr(e, "reason", None), ssl.SSLError):
            raise UpdateError(f"não consegui falar com o servidor da Sony ({getattr(e, 'reason', e)})")
    log("  aviso: o certificado do servidor da lista é de uma CA da Sony que o Windows não conhece; "
        "a lista foi lida sem verificar o certificado (os pacotes são conferidos por SHA-1 e o EBOOT por SHA-256).")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_unverified_ctx()) as r:
            return r.read(MAX_XML + 1), False
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f"não consegui falar com o servidor da Sony ({getattr(e, 'reason', e)})")


# ------------------------------------------------------------------ download
def _sha1_variants(path, blk=None, blocks=None):
    """(sha1 do arquivo inteiro, sha1 sem os últimos 0x20 bytes, sha1 gravado no rodapé do PKG).
    T-574: com blk e uma lista em blocks, na mesma leitura guarda também o SHA-1 de cada bloco de blk bytes."""
    size = Path(path).stat().st_size
    whole, body = hashlib.sha1(), hashlib.sha1()
    cut = max(0, size - 0x20)
    done = 0
    bh, bfill = hashlib.sha1(), 0
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            whole.update(b)
            if done < cut:
                body.update(b[:cut - done])
            done += len(b)
            while blk and blocks is not None and b:
                take = min(len(b), blk - bfill)
                bh.update(b[:take])
                bfill += take
                b = b[take:]
                if bfill == blk:
                    blocks.append(bh.hexdigest())
                    bh, bfill = hashlib.sha1(), 0
        if blk and blocks is not None and bfill:
            blocks.append(bh.hexdigest())
        f.seek(cut)
        footer = f.read(0x20)
    return whole.hexdigest(), body.hexdigest(), footer[:20].hex()


def block_manifest(pkg, path=None):
    """T-574: {'bloco': bytes, 'sha1': [hex por bloco]} do PKG conhecido (chave = sha1sum da lista), ou None."""
    try:
        import json
        m = json.loads(Path(path or BLOCOS_JSON).read_text(encoding="utf-8")).get(pkg.sha1)
    except (OSError, ValueError):
        return None
    if not isinstance(m, dict) or int(m.get("tamanho", -1)) != pkg.size or not m.get("bloco"):
        return None
    blk, sha = int(m["bloco"]), [str(x).lower() for x in m.get("sha1", [])]
    return {"bloco": blk, "sha1": sha} if len(sha) == (pkg.size + blk - 1) // blk else None


def verify_pkg_file(path, pkg, pinned=None, blk=None, blocks=None):
    """Confere tamanho e SHA-1. A lista da Sony dá o sha1sum do arquivo; aceita o do arquivo inteiro ou o sem o
    rodapé (as duas convenções aparecem em ferramentas). Também confere o SHA-1 do próprio rodapé do PKG.
    Devolve a linha de log; levanta UpdateError se não bater. blk/blocks: SHA-1 por bloco na mesma leitura (T-574)."""
    size = Path(path).stat().st_size
    if size != pkg.size:
        raise UpdateError(f"{pkg.name}: tamanho {size} diferente da lista ({pkg.size})")
    whole, body, footer = _sha1_variants(path, blk, blocks)
    # T-562: o detalhe diz qual dos 3 falhou. Rodape interno == corpo e a lista diferente = um PKG inteiro, so que outro
    # (servidor/cache com outra copia); rodape != corpo = bytes estragados no caminho (rede ou disco).
    det = (f"{size} bytes; lista {pkg.sha1}; arquivo inteiro {whole}; sem o rodapé {body}; rodapé interno {footer} "
           f"({'confere com o corpo' if footer == body else 'NÃO confere com o corpo = bytes estragados'})")
    if pkg.sha1 not in (whole, body):
        raise UpdateError(f"{pkg.name}: SHA-1 não confere com a lista da Sony [{det}]")
    if footer != body:
        raise UpdateError(f"{pkg.name}: o SHA-1 interno do PKG não confere (arquivo corrompido) [{det}]")
    if pinned:
        if int(pinned.get("size", -1)) != size or str(pinned.get("sha1", "")).lower() not in (whole, body):
            raise UpdateError(f"{pkg.name}: não é o pacote {pkg.version} conhecido (referencia.json)")
    return f"OK: {pkg.name} conferido (tamanho e SHA-1{' fixado' if pinned else ''})."


def _peer(r):
    """IP:porta do servidor que respondeu (qual cópia da CDN), se der para saber."""
    try:
        return "%s:%s" % r.fp.raw._sock.getpeername()[:2]
    except Exception:
        return "?"


def download(pkg, dest_dir, progress=None, opener=urllib.request.urlopen, timeout=30, info=None, fresh=False, blk=None):
    """Baixa um PKG para dest_dir (via .part, continuando de onde parou se o servidor aceitar Range).
    progress(baixado, total). Devolve o caminho.
    T-562: info (dict) recebe o diagnóstico (retomado de, status, servidor, cabeçalhos e o SHA-1 do que chegou pela
    rede quando o download foi do zero); fresh=True apaga o .part e pede sem cache (2ª tentativa depois de SHA-1 errado).
    T-574: com blk, info['blocos_rede'] = {bloco: SHA-1 do que chegou pela rede} dos blocos inteiros desta conexão."""
    info = info if info is not None else {}
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / pkg.name
    if dest.is_file() and dest.stat().st_size == pkg.size:
        return dest
    part = dest.with_name(dest.name + ".part")
    if fresh:
        part.unlink(missing_ok=True)
    have = part.stat().st_size if part.is_file() else 0
    if have > pkg.size:
        part.unlink()
        have = 0
    headers = {"User-Agent": USER_AGENT}
    if fresh:
        headers.update({"Cache-Control": "no-cache", "Pragma": "no-cache"})
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(pkg.url, headers=headers)
    try:
        with opener(req, timeout=timeout) as r:
            status = getattr(r, "status", None) or getattr(r, "code", 200)
            if have and status != 206:                   # servidor ignorou o Range: começa do zero
                have = 0
            hdr = getattr(r, "headers", None) or {}
            info.update(retomado_de=have, status=status, servidor=_peer(r),
                        cabecalhos={k: hdr.get(k) for k in ("Content-Length", "Content-Range", "ETag", "Last-Modified",
                                                             "Server", "X-Cache", "Age") if hdr.get(k)})
            mode = "ab" if have else "wb"
            got = have
            sha = hashlib.sha1() if not have else None   # o que chegou pela rede (só do zero: a retomada não tem o começo)
            rede = info.setdefault("blocos_rede", {}) if blk else None
            bh = hashlib.sha1() if blk and have % blk == 0 else None    # bloco começado no meio não entra
            with open(part, mode) as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    got += len(b)
                    if got > pkg.size:
                        raise UpdateError(f"{pkg.name}: o servidor mandou mais que o tamanho da lista")
                    f.write(b)
                    if sha:
                        sha.update(b)
                    if blk:
                        pos, rest = got - len(b), b
                        while rest:
                            take = min(len(rest), blk - pos % blk)
                            if bh:
                                bh.update(rest[:take])
                            pos += take
                            rest = rest[take:]
                            if pos % blk == 0 or pos == pkg.size:
                                if bh:
                                    rede[(pos - 1) // blk] = bh.hexdigest()
                                bh = hashlib.sha1()
                    if progress:
                        progress(got, pkg.size)
                f.flush()
                os.fsync(f.fileno())                     # no disco antes de conferir (HD lento, antivírus)
            if sha:
                info["sha1_rede"] = sha.hexdigest()
    except urllib.error.URLError as e:
        raise UpdateError(f"falha ao baixar {pkg.name} ({getattr(e, 'reason', e)}); clique de novo para continuar")
    if got != pkg.size:
        raise UpdateError(f"{pkg.name}: download incompleto ({got} de {pkg.size} bytes); clique de novo para continuar")
    os.replace(part, dest)
    return dest


def _edge_ips(url):
    """T-574: os outros servidores (IPs) do mesmo nome na CDN. Um servidor da Akamai com a cópia estragada devolve o
    mesmo erro em toda tentativa (o Windows guarda o IP por minutos); pedir a outro IP resolve."""
    try:
        host = urllib.parse.urlsplit(url).hostname
        return list(dict.fromkeys(ai[4][0] for ai in socket.getaddrinfo(host, 80, socket.AF_INET, socket.SOCK_STREAM)))
    except OSError:
        return []


def _range_from_ip(url, ip, a, n, timeout=30):
    """Os bytes a..a+n-1 de url pedidos direto ao IP (cabeçalho Host = o nome do servidor). Só HTTP (os PKG)."""
    u = urllib.parse.urlsplit(url)
    c = http.client.HTTPConnection(ip, u.port or 80, timeout=timeout)
    try:
        c.request("GET", u.path, headers={"Host": u.hostname, "User-Agent": USER_AGENT, "Range": f"bytes={a}-{a + n - 1}",
                                          "Cache-Control": "no-cache"})
        r = c.getresponse()
        if r.status != 206:
            raise UpdateError(f"o servidor {ip} não aceitou pedir só um pedaço (HTTP {r.status})")
        return r.read(n)
    finally:
        c.close()


def repair_blocks(path, pkg, man, disk, rede, opener=urllib.request.urlopen, log=print, timeout=30, tries=3,
                  edges=None):
    """T-574: troca no lugar só os blocos cujo SHA-1 no disco não bate com o manifesto (sony_blocos.json).
    disk = SHA-1 por bloco lido do disco; rede = {bloco: SHA-1 do que chegou pela rede} (pode faltar).
    Cada bloco vem de novo por Range, é conferido antes de gravar e relido do disco depois. Se o mesmo servidor
    mandar o bloco errado de novo, pede aos outros IPs da CDN (edges; None = descobre só se precisar).
    Devolve a lista de blocos trocados ([] = nada a trocar); levanta UpdateError se não der (o chamador baixa o PKG
    inteiro)."""
    blk, want = man["bloco"], man["sha1"]
    bad = [i for i, (a, b) in enumerate(zip(disk, want)) if a != b]
    if len(disk) != len(want) or len(bad) > max(1, int(len(want) * REPARO_MAX)):
        raise UpdateError(f"{pkg.name}: {len(bad)} de {len(want)} blocos errados; baixa o pacote inteiro")
    for i in bad:
        r_sha = rede.get(i)
        onde = ("chegou certo pela rede: estragou ao gravar/ler no disco" if r_sha == want[i]
                else "chegou errado pela rede" if r_sha else "sem o SHA-1 da rede (bloco retomado)")
        log(f"  bloco {i} ({i * blk} a {min(pkg.size, (i + 1) * blk) - 1}): {onde}")
    for i in bad:
        a, n = i * blk, min(blk, pkg.size - i * blk)
        for t in range(1, tries + 1):
            ip = None
            if t > 1:                                    # o 1o servidor já errou: tenta outro IP da CDN
                if edges is None:
                    edges = _edge_ips(pkg.url)
                ip = edges[(t - 2) % len(edges)] if edges else None
            try:
                if ip:
                    data = _range_from_ip(pkg.url, ip, a, n, timeout)
                else:
                    req = urllib.request.Request(pkg.url, headers={"User-Agent": USER_AGENT,
                                                                   "Range": f"bytes={a}-{a + n - 1}",
                                                                   "Cache-Control": "no-cache", "Pragma": "no-cache"})
                    with opener(req, timeout=timeout) as r:
                        if (getattr(r, "status", None) or getattr(r, "code", 200)) != 206:
                            raise UpdateError(f"{pkg.name}: o servidor não aceitou pedir só um pedaço (Range)")
                        data = bytearray()
                        while len(data) < n:
                            b = r.read(min(1 << 20, n - len(data)))
                            if not b:
                                break
                            data += b
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                if t == tries:
                    raise UpdateError(f"falha ao baixar o bloco {i} de {pkg.name} ({getattr(e, 'reason', e)})")
                continue
            except UpdateError:
                if t == tries or not ip:
                    raise
                continue
            if len(data) != n or hashlib.sha1(data).hexdigest() != want[i]:
                log(f"  bloco {i} veio errado de novo ({ip or 'mesmo servidor'})")
                if t == tries:
                    raise UpdateError(f"{pkg.name}: o bloco {i} veio errado {tries} vezes pela rede")
                continue
            with open(path, "r+b") as f:
                f.seek(a)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            with open(path, "rb") as f:
                f.seek(a)
                if hashlib.sha1(f.read(n)).hexdigest() == want[i]:
                    break
            if t == tries:
                raise UpdateError(f"{pkg.name}: o bloco {i} não fica certo no disco (HD/antivírus?)")
    if bad:
        log(f"  {len(bad)} bloco(s) de {blk >> 20} MB baixado(s) de novo ({len(bad) * blk >> 20} MB, no lugar de "
            f"{pkg.size >> 20} MB): {bad[:12]}{' ...' if len(bad) > 12 else ''}")
    return bad


# ------------------------------------------------------------------ PKG (leitura e extração)
def _ctr_at(riv, offset, data):
    """AES-128-CTR com a chave dos PKG do PS3, no deslocamento 'offset' da área de dados (múltiplo de 16).
    Contador de 128 bits = riv + offset/16 (big-endian). Os contadores saem em lote (array) para ser rápido."""
    if offset % 16:
        raise UpdateError("deslocamento fora de bloco no PKG")
    n = len(data)
    if not n:
        return b""
    blocks = (n + 15) // 16
    start = (int.from_bytes(riv, "big") + offset // 16) & ((1 << 128) - 1)
    hi, lo = start >> 64, start & ((1 << 64) - 1)
    ks = bytearray()
    done = 0
    while done < blocks:
        k = min(blocks - done, (1 << 64) - lo)          # sem passar do limite dos 64 bits de baixo
        arr = array("Q", bytes(16 * k))
        arr[0::2] = array("Q", [hi]) * k
        arr[1::2] = array("Q", range(lo, lo + k))
        if sys.byteorder == "little":
            arr.byteswap()
        ks += selfdec.aes(PKG_KEY_PS3).encrypt(arr.tobytes())
        done += k
        hi, lo = (hi + 1) & ((1 << 64) - 1), 0
    return selfdec._xor(bytes(data), bytes(ks[:n]))


def _debug_at(digest, offset, data):
    """T-513: PKG de depuração (revisão 0, os 'fix'/homebrew): fluxo = SHA-1 de 0x40 bytes por bloco de 16
    (digest[0:8] x2, digest[8:16] x2, 0x18 zeros, contador u64 big-endian = offset/16), 16 primeiros bytes."""
    if offset % 16:
        raise UpdateError("deslocamento fora de bloco no PKG")
    n = len(data)
    head = digest[0:8] * 2 + digest[8:16] * 2 + bytes(0x18)
    first = offset // 16
    ks = b"".join(hashlib.sha1(head + struct.pack(">Q", first + i)).digest()[:16] for i in range((n + 15) // 16))
    return selfdec._xor(bytes(data), ks[:n])


class PkgFile:
    """PKG do PS3 (somente leitura): retail (revisão 0x8000) e, com allow_debug, de depuração (revisão 0)."""
    HEADER = struct.Struct(">4sHHIIIIQQQ36s")           # até 0x54

    def __init__(self, path, allow_debug=False):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            head = f.read(0xC0)
        if len(head) < 0xC0 or head[:4] != PKG_MAGIC:
            raise UpdateError(f"{self.path.name} não é um PKG do PS3")
        (_m, self.revision, self.type, _mo, _mc, _ms, self.item_count, self.total_size, self.data_offset,
         self.data_size, cid) = self.HEADER.unpack_from(head, 0)
        self.content_id = cid.split(b"\0", 1)[0].decode("ascii", "replace")
        self.riv = head[0x70:0x80]
        self.digest = head[0x60:0x70]
        self.debug = self.revision == 0 and allow_debug
        if self.revision != 0x8000 and not self.debug:
            raise UpdateError(f"{self.path.name}: PKG de depuração (revisão {self.revision:#x}); só retail é aceito")
        if self.type != 1:
            raise UpdateError(f"{self.path.name}: não é um PKG de PS3 (tipo {self.type})")
        size = self.path.stat().st_size
        if self.data_offset + self.data_size > size or self.item_count > 100000:
            raise UpdateError(f"{self.path.name}: PKG truncado ou inválido")

    def _read(self, f, off, n):
        """n bytes decriptados a partir de 'off' (relativo à área de dados)."""
        a = off - off % 16
        f.seek(self.data_offset + a)
        raw = f.read(n + (off - a))
        dec = _debug_at(self.digest, a, raw) if self.debug else _ctr_at(self.riv, a, raw)
        return dec[off - a:off - a + n]

    def items(self):
        """[(nome, deslocamento, tamanho, é_pasta)] da tabela de itens."""
        out = []
        with open(self.path, "rb") as f:
            table = self._read(f, 0, 0x20 * self.item_count)
            for i in range(self.item_count):
                noff, nsize, doff, dsize, flags, _pad = struct.unpack_from(">IIQQII", table, 0x20 * i)
                if noff + nsize > self.data_size or doff + dsize > self.data_size:
                    raise UpdateError(f"{self.path.name}: item {i} fora da área de dados")
                name = self._read(f, noff, nsize).split(b"\0", 1)[0].decode("utf-8", "replace")
                out.append((name, doff, dsize, (flags & 0xFF) == 4))
        return out

    def extract(self, out_dir, progress=None, only=None):
        """Extrai em out_dir (nomes relativos, sem sair da pasta). progress(feito, total). Devolve os arquivos.
        only(nome) -> bool escolhe os itens (T-513: a DLC só grava dentro de USRDIR)."""
        out_dir = Path(out_dir).resolve()
        items = [it for it in self.items() if only is None or only(it[0])]
        total = sum(s for _n, _o, s, d in items if not d) or 1
        done, written = 0, []
        with open(self.path, "rb") as f:
            for name, doff, dsize, is_dir in items:
                target = safe_target(out_dir, name)
                if is_dir:
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".tmp")
                with open(tmp, "wb") as w:
                    pos = 0
                    while pos < dsize:
                        n = min(CHUNK, dsize - pos)
                        w.write(self._read(f, doff + pos, n))
                        pos += n
                        done += n
                        if progress:
                            progress(done, total)
                os.replace(tmp, target)
                written.append(target)
        return written


def bad_component(p):
    """Por que um componente de caminho não pode ser gravado como está no Windows ('' = pode).
    T-539 (achado do Codex na T-538): o Win32 tira ponto e espaço do fim ('EBOOT.BIN.' grava em EBOOT.BIN), trata
    CON/NUL/COM1... como dispositivo (com qualquer extensão), ':' abre fluxo alternativo e 'NOME~1' pode ser o nome
    curto 8.3 de outro arquivo. Caracteres e nomes reservados: pathnorm.bad_part (o mesmo do atualizador)."""
    if p in ("", ".", ".."):
        return "vazio, '.' ou '..'"
    if p[-1] in ". " or p[0] == " ":
        return "termina em ponto ou espaço"
    why = pathnorm.bad_part(p)
    if why:
        return why
    if "\\" in p:
        return "contrabarra"
    if pathnorm.bad_part(p.split(".")[0].rstrip(" ")):     # 'NUL .txt': o Win32 também tira o espaço antes do ponto
        return "nome reservado do Windows"
    if re.search(r"~\d", p):
        return "parece nome curto 8.3"
    return ""


def norm_name(name):
    """Forma canônica para comparar nomes como o Windows os grava (pathnorm.norm_key)."""
    return pathnorm.norm_key(name).strip("/")


def safe_target(out_dir, name):
    """Caminho do item dentro de out_dir. Recusa absoluto, unidade, contrabarra, '..', '.', componente vazio e todo
    nome que o Windows gravaria em outro lugar (bad_component)."""
    if not name or name.startswith("/") or "\\" in name:
        raise UpdateError(f"nome de arquivo inválido dentro do PKG: {name!r}")
    parts = name[:-1].split("/") if name.endswith("/") else name.split("/")
    for p in parts:
        why = bad_component(p)
        if why:
            raise UpdateError(f"nome de arquivo inválido dentro do PKG ({why}): {name!r}")
    target = Path(out_dir).joinpath(*parts).resolve()
    if Path(out_dir).resolve() not in target.parents:
        raise UpdateError(f"nome de arquivo fora da pasta dentro do PKG: {name!r}")
    return target


# ------------------------------------------------------------------ o caminho inteiro
def default_root():
    """user/sony_update (a pasta do usuário fica ao atualizar o launcher, como os saves)."""
    import core
    return Path(core.USER_DIR) / "sony_update"


def free_gb(path):
    """GB livres no disco de 'path' (a pasta pode ainda não existir)."""
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / 2 ** 30
    except OSError:
        return 0.0


def plan(opener=None, log=print, ref=None, title=TITLE, target=None):
    """Consulta a lista e devolve (pacotes da cadeia, bytes no total, lista verificada?). Só a lista é baixada.
    target: a versão-alvo; sem ela, a update_app_ver do ref (T-252) ou a do referencia.json."""
    ref = ref or {}
    target = target or ref.get("update_app_ver") or TARGET
    text, verified = fetch_ver_xml(title, opener=opener, log=log)
    pkgs = parse_ver_xml(text, title)
    if ref.get("update_cumulativo"):
        chain = [p for p in pkgs if p.version == target]
        if not chain:
            raise UpdateError(f"a lista da Sony não tem a versão {target}")
    else:
        chain = chain_to(pkgs, target)
    return chain, sum(p.size for p in chain), verified


def _replace_retry(src, dst, tries=10, sleep=time.sleep):
    """T-514: o antivirus/indexador do Windows segura a pasta recem-escrita por instantes (WinError 5 no os.replace)."""
    for i in range(tries):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == tries - 1:
                raise
            sleep(0.5)


def _swap_in(stage, final, log=print, replace=None):
    """T-675: troca a pasta do update sem apagar a antiga antes. (1) o que so existe na antiga (DLC instaladas: .psarc,
    .edat, .rifkey de USRDIR) e copiado para a nova; (2) antiga -> .velho; (3) nova -> final; (4) apaga o .velho.
    Se (3) falhar (arquivo preso), a antiga volta para o lugar: nunca fica sem update nem com pasta pela metade."""
    replace = replace or _replace_retry
    if not final.exists():
        replace(stage, final)
        return
    kept = 0
    for f in sorted(final.rglob("*")):
        rel = f.relative_to(final)
        if f.is_file() and not (stage / rel).exists():
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, stage / rel)
            kept += 1
    if kept:
        log(f"  {kept} arquivo(s) seus da pasta antiga (DLC instaladas) passam para a nova.")
    old = final.with_name(final.name + ".velho")
    if old.exists():
        shutil.rmtree(old)
    replace(final, old)
    try:
        replace(stage, final)
    except OSError:
        if not final.exists():
            replace(old, final)                                 # volta a antiga inteira
        raise
    shutil.rmtree(old, ignore_errors=True)


def install(chain, root=None, progress=None, log=print, opener=urllib.request.urlopen, ref=None, keep_pkgs=False,
            free_bytes=None, title=TITLE):
    """Baixa, confere e extrai a cadeia. Devolve a pasta pronta (forma de dev_hdd0/game/<title>).
    progress(fase, fração 0..1, info): fase 'baixar' (info mb, total_mb) ou 'extrair' (info n, de). A pasta só troca de lugar no fim (nada pela metade como 'pronto').
    title (T-878): BCUS98472 (disco) ou NPUA80316 (a 1.12 da versão digital, outra pasta)."""
    ref = ref or {}
    root = Path(root or default_root())
    pkg_dir, final = root / "pkg", root / title
    stage = root / (title + ".novo")
    need = 2 * sum(p.size for p in chain) + (256 << 20)            # PKG + extraído + folga
    free = free_bytes if free_bytes is not None else free_gb(root) * 2 ** 30
    if free < need:
        raise UpdateError(f"espaço livre insuficiente: precisa de ~{need / 2**30:.1f} GB, tem {free / 2**30:.1f} GB")
    pinned = {p.get("version"): p for p in ref.get("update_pkgs", []) if isinstance(p, dict)}
    total = sum(p.size for p in chain) or 1
    base = 0
    paths = []
    for p in chain:
        log(f"Baixando {p.name} ({p.size / 2**20:.0f} MB, versão {p.version})...")
        man = block_manifest(p)
        blk = man["bloco"] if man else None
        for tentativa in (1, 2):
            info = {}
            path = download(p, pkg_dir, opener=opener, info=info, fresh=tentativa > 1, blk=blk,
                            progress=(lambda got, _t, base=base: progress and progress(
                                "baixar", (base + got) / total, {"mb": (base + got) / 2**20, "total_mb": total / 2**20})))
            disk = []
            try:
                log("  " + verify_pkg_file(path, p, pinned.get(p.version), blk, disk))
                break
            except UpdateError as e:
                log(f"  {e}")
                if man and path.is_file():                          # T-574: troca só os blocos errados
                    try:
                        if repair_blocks(path, p, man, disk, info.get("blocos_rede", {}), opener=opener, log=log):
                            log("  " + verify_pkg_file(path, p, pinned.get(p.version)))
                            break
                    except UpdateError as e2:
                        log(f"  conserto por bloco não deu: {e2}")
                path.unlink(missing_ok=True)                        # estragado: baixa de novo
                rede = info.get("sha1_rede")
                if rede:                                            # T-562: rede x disco
                    igual = rede in str(e)
                    log(f"  SHA-1 do que chegou pela rede: {rede} ("
                        + ("igual ao do disco: veio assim do servidor" if igual else "DIFERENTE do disco: estragou ao gravar")
                        + ")")
                log(f"  download: retomado de {info.get('retomado_de', '?')} bytes, HTTP {info.get('status', '?')}, "
                    f"servidor {info.get('servidor', '?')}, {info.get('cabecalhos', {})}")
                if tentativa == 2:
                    raise
                log("  Baixando de novo do zero (uma vez), sem cache...")
        paths.append(path)
        base += p.size
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    for i, path in enumerate(paths):
        pk = PkgFile(path)
        log(f"Extraindo {path.name} ({pk.content_id}, {pk.item_count} itens)...")
        pk.extract(stage, progress=lambda d, t, i=i: progress and progress(
            "extrair", (i + d / t) / len(paths), {"n": i + 1, "de": len(paths)}))
    import sdata                                                    # T-269: o .sdat da PKG vem cifrado (o RPCS3 decifra)
    sdata.decifrar_pasta(stage / "USRDIR", log=log)
    import core
    ok, lines = core.check_update(stage, title=title)
    for ln in lines:
        log("  " + ln)
    target = chain[-1].version if chain else TARGET                # T-252: a versão da cadeia, não um número fixo
    if not ok:
        raise UpdateError(f"o que veio da Sony não é a atualização {target} esperada: " + lines[-1].replace("ERRO: ", ""))
    _swap_in(stage, final, log)
    if not keep_pkgs:
        for path in paths:
            path.unlink(missing_ok=True)
    log(f"OK: atualização {target} da Sony instalada em {final}.")
    return final


# ------------------------------------------------------------------ simulação (sem rede, sem nada do jogo)
def make_sfo(title=TITLE, ver=TARGET, name=None):
    """PARAM.SFO mínimo (TITLE_ID e APP_VER; o nome TITLE se vier), no formato de core.parse_sfo."""
    keys = [("APP_VER", ver)] + ([("TITLE", name)] if name else []) + [("TITLE_ID", title)]
    kt, dt, idx = b"", b"", b""
    for k, v in keys:
        kb, vb = k.encode() + b"\0", v.encode() + b"\0"
        idx += struct.pack("<HHIII", len(kt), 0x0204, len(vb), len(vb), len(dt))
        kt += kb
        dt += vb
    kt += b"\0" * (-len(kt) % 4)
    kstart = 20 + len(idx)
    return struct.pack("<4sIIII", b"\0PSF", 0x101, kstart, kstart + len(kt), len(keys)) + idx + kt + dt


def make_pkg(files, content_id=f"UP9000-{TITLE}_00-SIMULADO0000001", riv=None, debug=False):
    """PKG retail sintético: files = {nome: bytes ou None (pasta)}. Para testes e --simular.
    debug=True: revisão 0 (cifra SHA-1 dos PKG de depuração, T-513)."""
    riv = riv or hashlib.sha1(content_id.encode()).digest()[:16]
    names = list(files)
    table_size = 0x20 * len(names)
    pos = table_size
    name_offs, blobs = [], []
    for n in names:
        nb = n.encode()
        name_offs.append((pos, len(nb)))
        blobs.append(nb + b"\0" * (-len(nb) % 16))
        pos += len(blobs[-1])
    data_offs = []
    for n in names:
        d = files[n] or b""
        data_offs.append((pos, len(d)))
        blobs.append(d + b"\0" * (-len(d) % 16))
        pos += len(blobs[-1])
    table = b""
    for n, (no, ns), (do, ds) in zip(names, name_offs, data_offs):
        flags = 0x80000004 if files[n] is None else 0x80000003
        table += struct.pack(">IIQQII", no, ns, do, ds, flags, 0)
    plain = table + b"".join(blobs)
    digest = hashlib.sha1(b"dbg" + content_id.encode()).digest()[:16]
    data = _debug_at(digest, 0, plain) if debug else _ctr_at(riv, 0, plain)
    data_offset = 0xC0
    head = bytearray(0xC0)
    PkgFile.HEADER.pack_into(head, 0, PKG_MAGIC, 0 if debug else 0x8000, 1, 0xC0, 0, 0, len(names),
                             data_offset + len(data) + 0x20, data_offset, len(data),
                             content_id.encode().ljust(36, b"\0"))
    head[0x60:0x70] = digest
    head[0x70:0x80] = riv
    body = bytes(head) + data
    return body + hashlib.sha1(body).digest() + b"\0" * 12


def make_xml(pkgs, title=TITLE):
    """Lista no formato da Sony para [(versão, url, bytes do pkg)]."""
    rows = "".join(
        f'<package version="{v}" size="{len(b)}" sha1sum="{hashlib.sha1(b[:-0x20]).hexdigest()}" url="{u}" '
        f'ps3_system_ver="04.3000"/>' for v, u, b in pkgs)
    return (f'<?xml version="1.0" encoding="UTF-8"?><titlepatch titleid="{title}">'
            f'<tag name="{title}_T5" popup="false" signoff="true">{rows}</tag></titlepatch>').encode()


class FakeServer:
    """Abre URLs da lista e dos PKG sintéticos como se fosse o servidor (aceita Range)."""

    def __init__(self, files):
        self.files = files                    # {url: bytes}
        self.requests = []

    def __call__(self, req, timeout=None, **_kw):
        url = req.full_url if hasattr(req, "full_url") else req
        self.requests.append(url)
        if url not in self.files:
            raise urllib.error.URLError("404 (simulado)")
        body = self.files[url]
        rng = req.get_header("Range") if hasattr(req, "get_header") else None
        status = 200
        if rng and rng.startswith("bytes="):
            a, _s, b = rng[6:].partition("-")
            body = body[int(a):int(b) + 1] if b else body[int(a):]
            status = 206
        return _FakeResp(body, status)


class _FakeResp:
    def __init__(self, body, status):
        self._b, self._p, self.status = body, 0, status
        self.headers = {"Content-Length": str(len(body))}

    def read(self, n=-1):
        if n is None or n < 0:
            n = len(self._b) - self._p
        b = self._b[self._p:self._p + n]
        self._p += len(b)
        return b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


SIM_PREV = "01.28"                    # T-252: a cadeia real do NPUA80472 é 01.28 + 01.30 (lista da Sony de 02/12)


def simulated_server(eboot=b"SIMULADO-EBOOT", title=TITLE, target=TARGET, prev=SIM_PREV):
    """Servidor falso com 2 pacotes (prev e target), nada do jogo: o EBOOT é um texto qualquer."""
    base = f"http://b0.ww.np.dl.playstation.net/tppkg/np/{title}/{title}_T2/simulado/"
    tag = lambda v: v.replace(".", "")[-4:].rjust(4, "0")
    # nomes da pasta 01.30 do LBP1 (lbp_hdd0.FORMA_0130); qual pacote traz qual patch e [I] ate o download real na VM
    pa = make_pkg({"PARAM.SFO": make_sfo(title, prev), "USRDIR": None, "USRDIR/EBOOT.BIN": b"velho",
                   "USRDIR/patch.sdat": b"S" * 3000, "USRDIR/patch7.farc": b"A" * 5000},
                  content_id=f"UP9000-{title}_00-SIMULADO000{tag(prev)}")
    pb = make_pkg({"PARAM.SFO": make_sfo(title, target), "USRDIR": None, "USRDIR/EBOOT.BIN": eboot,
                   "USRDIR/patch8.farc": b"B" * 70000}, content_id=f"UP9000-{title}_00-SIMULADO000{tag(target)}")
    ua, ub = base + f"UP9000-{title}_00-A{tag(prev)}.pkg", base + f"UP9000-{title}_00-A{tag(target)}.pkg"
    xml = make_xml([(prev, ua, pa), (target, ub, pb)], title)
    return FakeServer({XML_URL.format(tid=title): xml, ua: pa, ub: pb})


def simulate(root=None, log=print):
    """O caminho inteiro contra o servidor falso. Devolve a pasta pronta."""
    srv = simulated_server()
    root = Path(root or tempfile.mkdtemp(prefix="sony_update_sim_"))
    chain, total, verified = plan(opener=srv, log=log)
    log(f"Lista: {len(chain)} pacote(s), {total} bytes ({', '.join(p.version for p in chain)}); verificada={verified}")
    pct = {}
    final = install(chain, root=root, opener=srv, log=log,
                    progress=lambda fase, f, txt: pct.__setitem__(fase, f))
    log(f"Progresso final: {pct}")
    return final


def main(argv=None):
    ap = argparse.ArgumentParser(description=f"T-252: baixar a atualização {TARGET} do {TITLE} do servidor oficial da Sony (título e versão do referencia.json).")
    ap.add_argument("--simular", action="store_true", help="tudo contra um servidor falso (sem rede)")
    ap.add_argument("--pasta", help="onde montar (padrão: pasta temporária na simulação)")
    a = ap.parse_args(argv)
    if not a.simular:
        print("Uso: --simular. O download de verdade é feito pelo launcher (PREPARAR O JOGO), com a sua confirmação.")
        return 2
    try:
        final = simulate(a.pasta)
    except UpdateError as e:
        print(f"ERRO: {e}")
        return 1
    import core
    ok, _lines = core.check_update(final)
    print("SIMULACAO OK" if ok else "SIMULACAO FALHOU")
    if not a.pasta:
        shutil.rmtree(final.parent, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
