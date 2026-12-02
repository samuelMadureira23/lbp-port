"""T-161 (LBP1): o HDD0 do jogo na pasta do usuario do port, sem mexer na pasta do jogo da pessoa.

O LittleBigPlanet digital (NPUA80472) e um titulo HG: mora em /dev_hdd0/game/NPUA80472 e ESCREVE em USRDIR/output
(docs/BOOT_PRONTIDAO_LBP1.md, T-017). O exe deriva /app_home de PS3_HDD0_ROOT (<hdd0>/game/<id>/USRDIR). Entao o launcher
monta user/hdd0/game/NPUA80472 como espelho da pasta do jogo da pessoa (a do RPCS3, ou a instalada do .pkg):
- os arquivos do jogo entram por HARDLINK (sem copiar 2 GB; mesmo disco) ou, se o hardlink nao der (outro disco, FAT,
  rede), por COPIA;
- USRDIR/output e sempre COPIADO e so quando falta: e ali que o jogo grava; a pasta original nunca recebe escrita e o que
  o jogo gravou no espelho nao e apagado na proxima abertura;
- o data.edat continua criptografado: o runtime (libs/filesystem/edat.c) o abre com PS3_RIF_KEY, a chave que sai do .rap da
  pessoa so na memoria do launcher (core.launch_game), nunca em arquivo.
Igual ao New-LbpHdd0Run do scripts/run_env.ps1 (desenvolvimento), sem PowerShell.
"""
import os
import shutil
import struct
from pathlib import Path

TITLE = "NPUA80472"
OUTPUT = ("USRDIR", "output")


def target(hdd0_root, title=TITLE):
    return Path(hdd0_root) / "game" / title


def _is_output(rel_parts):
    return tuple(p.lower() for p in rel_parts[:2]) == tuple(p.lower() for p in OUTPUT)


def _same(src_st, dst):
    try:
        d = dst.stat()
    except OSError:
        return False
    return d.st_size == src_st.st_size and int(d.st_mtime) == int(src_st.st_mtime)


def _files(src_root, dirs):
    """{caminho relativo em minusculas: (relativo, origem)} de todos os arquivos de src_root (o Windows nao diferencia
    maiusculas: a camada de cima troca o arquivo de mesmo nome escrito com outra caixa). dirs recebe as pastas (vazias
    tambem: USRDIR/output vazia tem de existir no espelho)."""
    out = {}
    for dirpath, _dirnames, filenames in os.walk(src_root):
        rel_dir = Path(dirpath).relative_to(src_root)
        dirs.add(rel_dir)
        for name in filenames:
            rel = rel_dir / name
            out[str(rel).lower()] = (rel, Path(dirpath) / name)
    return out


SFO_DO_UPDATE = ("APP_VER", "PS3_SYSTEM_VER")


def _sfo_strings(b):
    """{chave: (deslocamento do valor, tamanho maximo)} das chaves de texto (utf8, 0x0204) de um PARAM.SFO."""
    if len(b) < 20 or b[:4] != b"\0PSF":
        raise ValueError("nao e um PARAM.SFO")
    kstart, dstart, n = struct.unpack_from("<III", b, 8)
    out = {}
    for i in range(n):
        koff, fmt, _ln, mx, doff = struct.unpack_from("<HHIII", b, 20 + 16 * i)
        k0 = kstart + koff
        key = b[k0:b.index(b"\0", k0)].decode("ascii")
        if fmt == 0x0204 and dstart + doff + mx <= len(b):
            out[key] = (20 + 16 * i, dstart + doff, mx)
    return out


def sfo_value(b, key):
    _i, off, mx = _sfo_strings(b)[key]
    return b[off:off + mx].split(b"\0", 1)[0].decode("utf-8")


def sfo_mesclado(jogo, update, keys=SFO_DO_UPDATE):
    """T-252: o PARAM.SFO do jogo com as chaves `keys` do update (mesmo leiaute: so troca o valor dentro do tamanho
    maximo do campo, como o PS3 faz ao instalar o patch). None se algum dos dois nao for um SFO legivel."""
    try:
        sj, su = _sfo_strings(jogo), _sfo_strings(update)
    except (ValueError, struct.error, UnicodeDecodeError):
        return None
    out = bytearray(jogo)
    for k in keys:
        if k not in sj or k not in su:
            continue
        v = sfo_value(update, k).encode("utf-8")
        idx, off, mx = sj[k]
        if len(v) + 1 > mx:
            continue
        out[off:off + mx] = v + b"\0" * (mx - len(v))
        struct.pack_into("<I", out, idx + 4, len(v) + 1)  # data_len
    return bytes(out)


def mirror(game_dir, hdd0_root, title=TITLE, link=os.link, copy=shutil.copy2, overlay=None):
    """Monta/atualiza <hdd0_root>/game/<title> a partir de game_dir. Devolve {'links', 'copias', 'iguais', 'output'}.
    Arquivo igual (tamanho + data) ja no lugar e pulado: a 2a abertura so le a lista de arquivos. Nunca escreve em game_dir.
    T-252: overlay = a pasta da atualizacao baixada da Sony (user/sony_update/NPUA80472, 01.28 + 01.30) quando o jogo da
    pessoa nao tem a 01.30: os arquivos dela vencem os do jogo, como o PS3 instala o patch por cima. Nunca escreve nela.
    T-203: o arquivo do espelho e sempre APAGADO e ligado de novo (unlink + link/copia), nunca reescrito: um hardlink da
    pasta do jogo nunca recebe os bytes do update."""
    src_root = Path(game_dir).resolve()
    dst_root = target(hdd0_root, title)
    layers = [src_root]
    if overlay and Path(overlay).is_dir() and Path(overlay).resolve() != src_root:
        layers.append(Path(overlay).resolve())
    for root in layers:
        if dst_root.resolve() == root or root in dst_root.resolve().parents:
            raise ValueError("a pasta do usuario do port nao pode ficar dentro da pasta do jogo")
    files, dirs = {}, set()
    per_layer = []
    for root in layers:                                   # a de cima (update) vence
        f = _files(root, dirs)
        per_layer.append(f)
        files.update(f)
    stats = {"links": 0, "copias": 0, "iguais": 0, "output": 0}
    for rel in sorted(dirs, key=lambda r: len(r.parts)):
        (dst_root / rel).mkdir(parents=True, exist_ok=True)
    # T-252 (lbp-online, VM 02/12): com update, o PARAM.SFO do espelho e o do JOGO com APP_VER e PS3_SYSTEM_VER do
    # update, como o PS3 (e o RPCS3) instala o patch: a copia 01.30 do usuario e CATEGORY HG + APP_VER 01.30. O SFO do
    # pacote inteiro mudaria o CATEGORY (o cellGame decide o tipo do jogo por ele). Sempre comparado pelo conteudo: um
    # espelho velho com o SFO 01.00 e trocado na proxima abertura.
    sfo = None
    if len(per_layer) > 1 and "param.sfo" in per_layer[0] and "param.sfo" in per_layer[-1]:
        sfo = sfo_mesclado(per_layer[0]["param.sfo"][1].read_bytes(), per_layer[-1]["param.sfo"][1].read_bytes())
    if sfo is not None:
        rel, _src = files.pop("param.sfo")
        dst = dst_root / rel
        try:
            same = dst.is_file() and dst.read_bytes() == sfo
        except OSError:
            same = False
        if same:
            stats["iguais"] += 1
        else:
            if dst.exists() or dst.is_symlink():
                _writable(dst)
                dst.unlink()                              # T-203: nunca reescreve um hardlink da pasta do jogo
            dst.write_bytes(sfo)
            stats["copias"] += 1
    for rel, src in files.values():
        dst = dst_root / rel
        if _is_output(rel.parts):
            if not dst.exists():                      # o que o jogo gravou no espelho fica
                copy(src, dst)
                _writable(dst)
                stats["output"] += 1
            continue
        st = src.stat()
        if _same(st, dst):
            stats["iguais"] += 1
            continue
        if dst.exists() or dst.is_symlink():
            _writable(dst)
            dst.unlink()
        try:
            link(src, dst)
            stats["links"] += 1
        except OSError:
            copy(src, dst)
            stats["copias"] += 1
    return stats


# T-252: a forma da pasta 01.30 (so nomes; a copia do usuario em user/hdd0/game/NPUA80472, 02/12). O PS3 instala o patch
# DENTRO da pasta do jogo: o jogo 01.00 + 01.28 + 01.30 por cima tem de ter tudo isto em USRDIR.
FORMA_0130 = ("PARAM.SFO", "USRDIR/EBOOT.BIN", "USRDIR/data.edat", "USRDIR/data.farc", "USRDIR/patch.sdat",
              "USRDIR/patch7.farc", "USRDIR/patch8.farc")


def faltam_0130(game_dir, overlay=None):
    """Os nomes de FORMA_0130 que nem a pasta do jogo nem a do update (por cima) tem. [] = a forma da 01.30."""
    roots = [Path(game_dir)] + ([Path(overlay)] if overlay else [])
    return [n for n in FORMA_0130 if not any((r / n).is_file() for r in roots)]


def _writable(p):
    try:
        os.chmod(p, 0o666)
    except OSError:
        pass


def ready(hdd0_root, title=TITLE):
    """O espelho existe (PARAM.SFO e o EBOOT no lugar)."""
    t = target(hdd0_root, title)
    return (t / "PARAM.SFO").is_file() and (t / "USRDIR" / "EBOOT.BIN").is_file()
