"""T-903: as DLLs do FFmpeg LGPL do filme de abertura, baixadas da release.

O filme de abertura (movies/attract.pam) decodifica pelo FFmpeg LGPL shared carregado em tempo de execucao: avcodec-63,
avutil-61 e swresample-7 ao lado do PSASBR.exe. Elas nao podem ir dentro do zip do kit (o atualizador recusa .dll,
updater.TIPOS_PROIBIDOS), entao vem como anexo da release desta versao (PSASBR-ffmpeg-lgpl.zip, conferido pelo
ffmpeg_zip_sha256 do referencia.json), igual ao PSASBR-shaders.exe (T-586). O launcher baixa no Preparar, poe em
kit\\ffmpeg\\bin (o build.bat copia de la para o lado do exe) e ja copia para um exe 1.12 que esteja montado.

Sem o anexo, sem SHA fixado ou com qualquer falha: nada aparece na tela alem de uma linha no registro do Preparar, e o
jogo so pula o filme, como antes da T-903.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import zipfile
from pathlib import Path

import core
import i18n
from i18n import t

ASSET_NAME = "PSASBR-ffmpeg-lgpl.zip"
SHA_KEY = "ffmpeg_zip_sha256"
DLLS = ("avcodec-63.dll", "avutil-61.dll", "swresample-7.dll")
DOCS = ("LICENSE_FFMPEG_LGPL.txt", "THIRD_PARTY_FFMPEG.txt")
MARKER = "baixado.sha256"          # kit\ffmpeg\bin\baixado.sha256 = o SHA do anexo que deu estas DLLs
MAX_ZIP = 200 << 20                 # o anexo tem ~40 MB; um enorme nao e ele

TEXTS = {
    "Filme de abertura: FFmpeg (LGPL) baixado da release e conferido.":
        "Intro movie: FFmpeg (LGPL) downloaded from the release and checked.",
    "Filme de abertura: não deu para baixar o FFmpeg ({motivo}); o jogo pula o filme.":
        "Intro movie: could not download FFmpeg ({motivo}); the game skips the movie.",
    "a release desta versão não tem o anexo": "this version's release has no such attachment",
}
for _pt, _en in TEXTS.items():
    i18n.EN.setdefault(_pt, _en)


def bin_dir(root=core.ROOT):
    return Path(root) / "kit" / "ffmpeg" / "bin"


def pinned_sha(root=core.ROOT):
    """O SHA-256 do anexo desta versao (launcher/referencia.json, ffmpeg_zip_sha256), ou '' se nao ha."""
    try:
        ref = json.loads((Path(root) / "launcher" / "referencia.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    want = str(ref.get(SHA_KEY, "")).lower()
    return want if re.fullmatch(r"[0-9a-f]{64}", want) else ""


def installed(root=core.ROOT, want=None):
    """As 3 DLLs estao em kit\\ffmpeg\\bin e vieram do anexo desta versao (marca com o mesmo SHA)."""
    d = bin_dir(root)
    want = pinned_sha(root) if want is None else want
    if not all((d / n).is_file() for n in DLLS):
        return False
    try:
        return bool(want) and (d / MARKER).read_text(encoding="ascii").strip() == want
    except OSError:
        return False


def asset_url(root=core.ROOT, ver=None):
    """O anexo PSASBR-ffmpeg-lgpl.zip da release DESTA versao no repositorio do atualizador."""
    import updater
    root = Path(root)
    ver = ver or updater.installed_version(root / "launcher" / "release.json")
    repo, api = updater.repository(root), updater.api_base(root)
    web = updater.WEB if api == updater.GITHUB_API else api
    url = f"{web}/{repo}/releases/download/v{ver}/{ASSET_NAME}"
    if not updater._allowed_download(url, api, repo):
        raise ValueError(f"endereco fora do repositorio: {url}")
    return url


def extract(zpath, dest):
    """So as 3 DLLs e os 2 textos, pelo nome (sem pastas): nada mais do zip sai dele."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    want = set(DLLS) | set(DOCS)
    got = set()
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            name = info.filename.rsplit("/", 1)[-1]
            if info.is_dir() or name not in want or name in got:
                continue
            tmp = dest / (name + ".novo")
            with z.open(info) as src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out)
            os.replace(tmp, dest / name)
            got.add(name)
    missing = [n for n in DLLS if n not in got]
    if missing:
        raise ValueError(f"{ASSET_NAME} sem {', '.join(missing)}")
    return sorted(got)


def copy_to_builds(root=core.ROOT):
    """Copia as DLLs para o lado de cada PSASBR.exe 1.12 ja montado (o build.bat faz isso nos builds seguintes)."""
    src = bin_dir(root)
    done = []
    for b in core.BUILD112_DIRS:
        d = Path(root) / b
        if not (d / "PSASBR.exe").is_file():
            continue
        for n in DLLS:
            s, t_ = src / n, d / n
            if s.is_file() and (not t_.is_file() or t_.stat().st_size != s.stat().st_size):
                shutil.copyfile(s, t_)
        done.append(b)
    return done


def fetch(root=core.ROOT, opener=None):
    """Baixa o anexo desta versao, confere o SHA, extrai em kit\\ffmpeg\\bin e copia para o exe montado. None sem nada a
    fazer (sem SHA fixado, ja instalado, ou PC de desenvolvimento com .git). Levanta OSError/ValueError se falhar."""
    import updater
    root = Path(root)
    want = pinned_sha(root)
    if not want or (root / ".git").exists():
        return None
    if installed(root, want):
        copy_to_builds(root)
        return None
    d = bin_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d.parent / (ASSET_NAME + ".baixando")
    try:
        got = updater.download(asset_url(root), tmp, opener=opener or updater.urlopen,
                               timeout=updater.DOWNLOAD_TIMEOUT)
        if str(got).lower() != want:
            raise ValueError(f"{ASSET_NAME} baixado com SHA-256 {str(got)[:16]}..., esperado {want[:16]}...")
        if tmp.stat().st_size > MAX_ZIP:
            raise ValueError(f"{ASSET_NAME} grande demais")
        (d / MARKER).unlink(missing_ok=True)
        extract(tmp, d)
        (d / MARKER).write_text(want + "\n", encoding="ascii")
    finally:
        tmp.unlink(missing_ok=True)
    copy_to_builds(root)
    return d


_FETCH = {"thread": None}


def fetch_async(root=core.ROOT, log=None, opener=None):
    """Uma vez por launcher, numa thread. Falha = uma linha no registro do Preparar e o jogo pula o filme."""
    if _FETCH["thread"] is not None:
        return _FETCH["thread"]
    log = log or (lambda s: None)

    def go():
        try:
            if fetch(root, opener=opener):
                log(t("Filme de abertura: FFmpeg (LGPL) baixado da release e conferido."))
        except Exception as e:                          # nunca derruba o Preparar
            motivo = (t("a release desta versão não tem o anexo") if getattr(e, "code", None) == 404
                      else f"{type(e).__name__}: {e}")
            log(t("Filme de abertura: não deu para baixar o FFmpeg ({motivo}); o jogo pula o filme.")
                .format(motivo=motivo))

    _FETCH["thread"] = th = threading.Thread(target=go, daemon=True, name="ffmpeg-baixar")
    th.start()
    return th


def before_play(root=core.ROOT, log=None, opener=None):
    """No Jogar: o exe pode ter sido montado depois do download (o Montar leva minutos) -> copia as DLLs ja baixadas para o
    lado dele; se ainda nao ha DLLs, tenta baixar (na thread: esta abertura pula o filme, a proxima toca). Nunca levanta."""
    try:
        if installed(root):
            copy_to_builds(root)
        else:
            fetch_async(root, log, opener)
    except Exception as e:                              # nunca impede o Jogar
        if log:
            log(f"  [ffmpeg] {type(e).__name__}: {e}")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
