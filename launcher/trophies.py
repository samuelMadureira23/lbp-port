"""T-731: lista de trofeus no launcher. Le o TROPHY.TRP do jogo DO JOGADOR (nada do pacote vem no repositorio) e o arquivo
de progresso que o port grava (gamedata/trophies/<commid>.json, relativo a user/saves).

O parser repete a logica do ps3recomp (libs/network/trophy_trp.c, T-729): conteudo TRP = cabecalho de 0x40 bytes
(big-endian: magic 0xDCA24D00, nº de entradas em +16, tamanho da entrada em +20) + entradas de 0x40 (nome[32], offset
u64 em +32, tamanho u64 em +40). Dentro: TROPCONF.SFM (id, ttype, hidden, pid), TROP.SFM / TROP_17.SFM (nomes e
descricoes em ingles e em portugues do Brasil) e TROPnnn.PNG (icones). .ESFM (cifrado) e' pulado, como no runtime.
"""
import html
import json
import re
import struct
from pathlib import Path

COMMID = "NPWR02621"
TRP_MAGIC = 0xDCA24D00
GRADES = {"P": 1, "G": 2, "S": 3, "B": 4}           # platina, ouro, prata, bronze (os mesmos numeros do runtime)
GRADE_NAMES = {1: "Platina", 2: "Ouro", 3: "Prata", 4: "Bronze"}
GRADE_COLORS = {1: "#bfe6ff", 2: "#ffd25a", 3: "#d4dbe8", 4: "#d9955a"}

_TAG = re.compile(r"<trophy(?=[\s/>])([^>]*?)(/?)>", re.I)
_ATTR = re.compile(r"""(?:^|\s)([A-Za-z_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _entries(data):
    """{nome em maiusculas: (offset, tamanho)} de um TRP; None se o cabecalho nao confere."""
    if len(data) < 0x40 or struct.unpack(">I", data[:4])[0] != TRP_MAGIC:
        return None
    cnt, esz = struct.unpack(">II", data[16:24])
    if esz < 0x30 or esz > 0x400 or cnt > 4096 or 0x40 + cnt * esz > len(data):
        return None
    out = {}
    for i in range(cnt):
        e = data[0x40 + i * esz: 0x40 + (i + 1) * esz]
        name = e[:32].split(b"\0", 1)[0].decode("latin-1").upper()
        off, size = struct.unpack(">QQ", e[32:48])
        if off <= len(data) and size <= len(data) - off:       # entrada fora do arquivo = como se nao existisse
            out[name] = (off, size)
    return out


def _clean(s):
    return " ".join(html.unescape(s).split())


def _elem(body, tag):
    m = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.S | re.I)
    return _clean(m.group(1)) if m else ""


def _sfm(text, into, lang):
    """Le um .SFM: os atributos de cada <trophy> (id, ttype, hidden, pid) e, se lang, nome e descricao nesse idioma."""
    text = text.replace("﻿", "")
    pos = 0
    n = 0
    while True:
        m = _TAG.search(text, pos)
        if not m:
            break
        pos = m.end()
        attrs = {a.lower(): (b or c) for a, b, c in _ATTR.findall(m.group(1))}
        if not str(attrs.get("id", "")).lstrip("-").isdigit():
            continue
        tid = int(attrs["id"])
        if not 0 <= tid < 128:
            continue
        body = ""
        if not m.group(2):
            end = text.find("</trophy>", pos)
            end = len(text) if end < 0 else end
            body, pos = text[pos:end], end
        t = into.setdefault(tid, {"id": tid, "grade": 4, "hidden": False, "pid": -1, "name": {}, "detail": {}})
        n += 1
        if attrs.get("ttype", "")[:1].upper() in GRADES:
            t["grade"] = GRADES[attrs["ttype"][:1].upper()]
        if "hidden" in attrs:
            t["hidden"] = attrs["hidden"][:1].lower() in ("y", "1")
        if str(attrs.get("pid", "")).lstrip("-").isdigit():
            t["pid"] = int(attrs["pid"])
        if lang and body:
            for k in ("name", "detail"):
                v = _elem(body, k)
                if v and not t[k].get(lang):
                    t[k][lang] = v
    return n


def parse_trp(data):
    """Bytes de um TROPHY.TRP -> {'count', 'trophies': [{id, grade, hidden, pid, name{en,pt}, detail{en,pt}, icon}]}
    em ordem de id, ou None se nao for um TRP legivel. 'icon' = bytes do PNG ou None."""
    ent = _entries(data)
    if ent is None:
        return None

    def get(name):
        if name in ent:
            off, size = ent[name]
            return data[off:off + size].decode("utf-8", "replace")
        return None

    tr = {}
    conf = get("TROPCONF.SFM")
    if conf:
        _sfm(conf, tr, None)
    for lang, names in (("en", ("TROP.SFM", "TROP_01.SFM", "TROP_18.SFM")), ("pt", ("TROP_17.SFM", "TROP_07.SFM"))):
        for nm in names:
            txt = get(nm)
            if txt:
                _sfm(txt, tr, lang)
    out = []
    for tid in sorted(tr):
        t = tr[tid]
        icon = None
        if f"TROP{tid:03d}.PNG" in ent:
            off, size = ent[f"TROP{tid:03d}.PNG"]
            icon = data[off:off + size]
        t["icon"] = icon
        out.append(t)
    return {"count": len(out), "trophies": out} if out else None


def find_trp(game_dir, update_dir=None, commid=COMMID):
    """Mesma ordem do runtime: o update instalado (o 1.12 traz um troféu a mais), depois o disco. None se nao achar."""
    cands = []
    if update_dir:
        u = Path(update_dir)
        cands += [u / "TROPDIR" / f"{commid}_00" / "TROPHY.TRP", u / "PS3_GAME" / "TROPDIR" / f"{commid}_00" / "TROPHY.TRP"]
    if game_dir:
        g = Path(game_dir)
        cands += [g / "PS3_GAME" / "TROPDIR" / f"{commid}_00" / "TROPHY.TRP", g / "TROPDIR" / f"{commid}_00" / "TROPHY.TRP"]
    for c in cands:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def load_progress(saves_dir, commid=COMMID):
    """{id: data (epoch s)} dos troféus pegos, do JSON que o sceNpTrophy grava. Arquivo ausente ou estragado = {}."""
    p = Path(saves_dir) / "gamedata" / "trophies" / f"{commid}.json"
    try:
        obj = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    out = {}
    for it in obj.get("trophies", []) if isinstance(obj, dict) else []:
        if isinstance(it, dict) and isinstance(it.get("id"), int) and not isinstance(it.get("id"), bool):
            ts = it.get("timestamp")
            out[it["id"]] = ts if isinstance(ts, (int, float)) and not isinstance(ts, bool) else 0
    return out


_PACKS = {}      # T-749: caminho do TRP -> ((mtime_ns, tamanho), pacote lido); so em memoria, nada do jogo vai ao disco


def _stamp(path):
    st = path.stat()
    return st.st_mtime_ns, st.st_size


def read_pack(path, cached_only=False):
    """T-749: parse_trp do arquivo, guardado em memoria enquanto data e tamanho nao mudam (o TRP tem ~3 MB: a 2a abertura
    da aba nao le de novo). cached_only = so o que ja esta guardado; devolve (False, None) se precisaria ler o disco.
    Devolve (stamp, pacote ou None)."""
    try:
        stamp = _stamp(path)
    except OSError:
        return None, None
    hit = _PACKS.get(str(path))
    if hit is not None and hit[0] == stamp:
        return stamp, hit[1]
    if cached_only:
        return False, None
    try:
        pack = parse_trp(path.read_bytes())
    except OSError:
        return None, None
    _PACKS[str(path)] = (stamp, pack)
    return stamp, pack


def load(game_dir, update_dir, saves_dir, cached_only=False):
    """Tudo que a pagina precisa. Devolve (info, motivo): info = {'path', 'stamp', 'trophies', 'got', 'total', 'pct',
    'by_grade'} com 'got' = {id: data}; motivo (quando info e None) = 'sem_jogo' (pasta nao escolhida), 'sem_trp' (nao
    achou o TROPHY.TRP: jogo nao preparado), 'trp_ruim' (achou e nao conseguiu ler) ou, com cached_only, 'frio' (o TRP
    ainda nao foi lido: leia numa thread). T-749: o TRP lido fica em memoria (read_pack); o progresso e lido sempre."""
    if not game_dir:
        return None, "sem_jogo"
    path = find_trp(game_dir, update_dir)
    if path is None:
        return None, "sem_trp"
    stamp, pack = read_pack(path, cached_only)
    if stamp is False:
        return None, "frio"
    if pack is None:
        return None, "trp_ruim"
    ids = {t["id"] for t in pack["trophies"]}
    got = {i: ts for i, ts in load_progress(saves_dir).items() if i in ids}
    by_grade = {g: [0, 0] for g in GRADE_NAMES}                  # grade -> [pegos, total]
    for t in pack["trophies"]:
        by_grade.setdefault(t["grade"], [0, 0])[1] += 1
        if t["id"] in got:
            by_grade[t["grade"]][0] += 1
    total = len(pack["trophies"])
    return {"path": path, "stamp": stamp, "trophies": pack["trophies"], "got": got, "total": total,
            "pct": int(100 * len(got) / total) if total else 0, "by_grade": by_grade}, None


def fmt_date(ts, lang):
    """Data local do troféu: dd/mm/aaaa hh:mm em português, aaaa-mm-dd hh:mm em inglês. 0/ausente = sem data."""
    import time
    try:
        return time.strftime("%d/%m/%Y %H:%M" if lang == "pt" else "%Y-%m-%d %H:%M", time.localtime(ts)) if ts else ""
    except (OverflowError, OSError, ValueError):
        return ""


def pick(d, lang):
    """Texto no idioma da interface (pt/en), caindo no outro se faltar."""
    return d.get(lang) or d.get("en" if lang == "pt" else "pt") or ""
