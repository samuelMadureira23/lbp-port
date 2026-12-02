"""T-569: as peças do MSVC (CRT) e do Windows SDK que o build do port usa, baixadas direto da Microsoft, sem o
instalador do Visual Studio (a ideia do xwin). ~100 MB de download (~0,4 GB no disco) contra ~3 GB do VS Build Tools.

De onde vem (só servidores da Microsoft, por HTTPS):
  1. o canal do VS 18 (CHANNEL) diz onde está o catálogo de pacotes (o mesmo que o instalador do VS usa) e o link da
     licença do Visual Studio Build Tools;
  2. do catálogo saem 2 pacotes do CRT (headers + bibliotecas x64 do /MD; .vsix = zip, ~30 MB) e 8 MSIs do Windows
     SDK (4 MB) com as .cab que têm o que o build usa (11 de 27, ~66 MB). Cada arquivo é conferido pelo SHA-256 que o catálogo publica;
  3. das tabelas de cada MSI (lidas pelo msi.dll) sai onde cada arquivo vai e em qual .cab ele está; só as .cab com
     o que o build usa são baixadas e abertas (expand.exe do Windows). Nada é instalado nem registrado no Windows.

Fica em %LOCALAPPDATA%\\LBPPort\\MSVC (PORT_MSVC muda a pasta), no layout do /winsysroot do clang:
  VC\\Tools\\MSVC\\<versão>\\{include, lib\\x64}   e   Windows Kits\\10\\{Include,Lib}\\<sdk>\\...
mais o env.bat (INCLUDE e LIB) que o scripts\\build.bat chama no lugar do vcvars do Visual Studio.

Prova (T-569, LOG 08/11): o exe 1.12 montado só com estas peças sai igual ao montado com o VS Build Tools.
Uso: python msvc_portable.py instalar | conferir [--dir PASTA]"""
import fnmatch
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

CHANNEL = "https://aka.ms/vs/18/stable/channel"
MANIFEST_ID = "Microsoft.VisualStudio.Manifests.VisualStudio"
PRODUCT_ID = "Microsoft.VisualStudio.Product.BuildTools"
VC_PREFIX = "14.51"                         # o MSVC do VS Build Tools 2026 com que o port foi provado
# as libs do /MD (msvcrt, msvcprt, vcruntime, oldnames e as d) estao no pacote "Store" (o "Desktop" so traz o CRT
# estatico libcmt/libcpmt): bytes iguais aos do lib\x64 do VS Build Tools instalado (T-569, 08/11)
VC_PACKAGES = (f"Microsoft.VC.{VC_PREFIX}.CRT.Headers.base", f"Microsoft.VC.{VC_PREFIX}.CRT.x64.Store.base")
SDK_PACKAGE = "Win11SDK_10.0.26100"
SDK_VERSION = "10.0.26100.0"
SDK_MSIS = ("Windows SDK Desktop Headers x86-x86_en-us.msi", "Windows SDK Desktop Headers x64-x86_en-us.msi",
            "Windows SDK for Windows Store Apps Headers-x86_en-us.msi", "Windows SDK OnecoreUap Headers x86-x86_en-us.msi",
            "Windows SDK for Windows Store Apps Headers OnecoreUap-x86_en-us.msi",
            "Universal CRT Headers Libraries and Sources-x86_en-us.msi",
            "Windows SDK for Windows Store Apps Libs-x86_en-us.msi", "Windows SDK Desktop Libs x64-x86_en-us.msi")
# do CRT: o /MD (msvcrt + msvcprt + vcruntime), o oldnames que o clang pede e as versões d do teste Debug do CMake
VC_LIBS = ("msvcrt.lib", "msvcprt.lib", "vcruntime.lib", "oldnames.lib", "msvcrtd.lib", "msvcprtd.lib", "vcruntimed.lib")
# do SDK (relativo a Windows Kits/10): os headers ucrt/shared/um e todas as libs x64 de ucrt e um (import libs)
SDK_KEEP = (f"Include/{SDK_VERSION}/ucrt/*", f"Include/{SDK_VERSION}/shared/*", f"Include/{SDK_VERSION}/um/*",
            f"Lib/{SDK_VERSION}/ucrt/x64/*", f"Lib/{SDK_VERSION}/um/x64/*")
LICENSE_URL = "https://go.microsoft.com/fwlink/?LinkId=2327714"   # Microsoft Visual Studio Build Tools (o canal manda)
MAX_FILE = 1 << 30
ALLOWED_HOSTS = ("download.visualstudio.microsoft.com", "aka.ms", "download.microsoft.com", "go.microsoft.com")
MARKER = "msvc_portable.json"


class MsvcError(RuntimeError):
    pass


def default_dir(env=None):
    env = os.environ if env is None else env
    if env.get("PORT_MSVC"):
        return env["PORT_MSVC"]
    base = env.get("LOCALAPPDATA")
    return os.path.join(base, "LBPPort", "MSVC") if base else ""


def _vc_dir(folder):
    root = Path(folder) / "VC" / "Tools" / "MSVC"
    vs = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    return vs[-1] if vs else None


def is_ready(folder):
    """Tudo o que o build precisa está lá (e o env.bat que o build.bat chama)."""
    if not folder or not (Path(folder) / "env.bat").is_file():
        return False
    vc = _vc_dir(folder)
    kits = Path(folder) / "Windows Kits" / "10"
    need = ([vc / "include" / "vcruntime.h"] + [vc / "lib" / "x64" / n for n in VC_LIBS] if vc else [None]) + [
        kits / "Include" / SDK_VERSION / "um" / "windows.h", kits / "Include" / SDK_VERSION / "ucrt" / "stdio.h",
        kits / "Include" / SDK_VERSION / "shared" / "basetsd.h", kits / "Lib" / SDK_VERSION / "ucrt" / "x64" / "ucrt.lib",
        kits / "Lib" / SDK_VERSION / "um" / "x64" / "kernel32.lib"]
    ok = all(p is not None and p.is_file() for p in need)
    if ok:
        _refresh_env_bat(folder)
    return ok


def _refresh_env_bat(folder):
    """T-670: o env.bat de uma instalacao antiga (ANSI, caminho absoluto) e regravado no formato novo, sem baixar nada."""
    bat = Path(folder) / "env.bat"
    try:
        old = bat.read_bytes()
        if not old.isascii() or b"%~dp0" not in old:
            write_env_bat(folder)
    except OSError:
        pass


def env_lines(folder):
    """INCLUDE e LIB (o que o vcvars faria, só com estas peças)."""
    folder = Path(folder)
    vc = _vc_dir(folder)
    k = folder / "Windows Kits" / "10"
    inc = [vc / "include"] + [k / "Include" / SDK_VERSION / d for d in ("ucrt", "shared", "um")]
    lib = [vc / "lib" / "x64", k / "Lib" / SDK_VERSION / "ucrt" / "x64", k / "Lib" / SDK_VERSION / "um" / "x64"]
    return {"INCLUDE": ";".join(map(str, inc)), "LIB": ";".join(map(str, lib))}


def write_env_bat(folder):
    """T-670: caminhos relativos a pasta do proprio env.bat (%~dp0), so ASCII. O cmd le o .bat na pagina OEM (850/437):
    gravado em ANSI com o caminho absoluto, um perfil com acento (C:\\Users\\João) virava outra letra e o INCLUDE/LIB
    apontava para pasta que nao existe (montagem falhava com vcruntime.h). Relativo tambem sobrevive a mover a pasta."""
    folder = Path(folder)
    e = env_lines(folder)
    rel = lambda v: ";".join("%~dp0" + str(Path(p).relative_to(folder)) for p in v.split(";"))
    (folder / "env.bat").write_text(
        "@rem T-569: gerado pelo launcher\\msvc_portable.py (no lugar do vcvars do Visual Studio)\r\n"
        f'set "INCLUDE={rel(e["INCLUDE"])}"\r\nset "LIB={rel(e["LIB"])}"\r\nset "LIBPATH="\r\n', encoding="ascii")


# ------------------------------------------------------------------ rede
def _opener():
    try:
        import updater                  # o mesmo SSL do atualizador (T-562: raiz que falta no Windows novo)
        return updater.urlopen
    except Exception:
        return urllib.request.urlopen


def _host_ok(url):
    from urllib.parse import urlsplit
    u = urlsplit(url)
    return u.scheme == "https" and (u.hostname or "") in ALLOWED_HOSTS


def _get(url, opener, timeout=30, limit=64 << 20):
    if not _host_ok(url):
        raise MsvcError(f"endereço fora da Microsoft: {url!r}")
    try:
        with opener(urllib.request.Request(url, headers={"User-Agent": "LBPPort-Launcher"}), timeout=timeout) as r:
            final = getattr(r, "url", url) or url
            if not _host_ok(final):
                raise MsvcError(f"o servidor mandou para fora da Microsoft: {final!r}")
            data = r.read(limit + 1)
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:   # T-681
        raise MsvcError(f"não consegui falar com o servidor da Microsoft ({getattr(e, 'reason', None) or type(e).__name__})")
    if len(data) > limit:
        raise MsvcError(f"resposta grande demais de {url}")
    return data


def _sha(data_or_path):
    h = hashlib.sha256()
    if isinstance(data_or_path, (bytes, bytearray)):
        h.update(data_or_path)
    else:
        with open(data_or_path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    return h.hexdigest()


def catalog(opener=None, log=print):
    """(catálogo de pacotes, link da licença do VS Build Tools) a partir do canal do VS 18."""
    opener = opener or _opener()
    ch = json.loads(_get(CHANNEL, opener).decode("utf-8-sig"))
    items = {i.get("id"): i for i in ch.get("channelItems", [])}
    man = items.get(MANIFEST_ID) or {}
    pay = (man.get("payloads") or [{}])[0]
    url, sha = pay.get("url", ""), str(pay.get("sha256", "")).lower()
    if not url:
        raise MsvcError("o canal do Visual Studio não tem o catálogo de pacotes")
    lic = [x.get("license") for x in (items.get(PRODUCT_ID) or {}).get("localizedResources", [])
           if str(x.get("language", "")).lower() == "en-us" and x.get("license")]
    log(f"Lendo o catálogo de pacotes da Microsoft ({pay.get('size', 0) / 2**20:.0f} MB)...")
    data = _get(url, opener, timeout=60)
    if len(sha) == 64 and _sha(data) != sha:
        # VS 18.11.3 (08/11): o servidor entrega o catalogo com outro tamanho/SHA que o canal publica (18,4 x 31,3 MB),
        # mesmo conteudo de versao. Aceito so se for o JSON da MESMA versao que o canal anuncia (o canal e o catalogo vem
        # do mesmo host da Microsoft por HTTPS; cada pacote baixado continua conferido pelo SHA-256 dele).
        try:
            cat = json.loads(data.decode("utf-8-sig"))
        except ValueError:
            cat = None
        ver = str(man.get("version", ""))
        got = str(((cat or {}).get("info") or {}).get("buildVersion", "")) if isinstance(cat, dict) else ""
        if not ver or got != ver:
            raise MsvcError("o catálogo da Microsoft não confere com o SHA-256 do canal")
        log(f"Aviso: o catálogo veio com outro SHA-256 que o do canal (a Microsoft republicou o arquivo); a versão "
            f"confere ({ver}) e cada pacote é conferido pelo SHA-256 dele.")
        return cat, (lic[0] if lic else "")
    return json.loads(data.decode("utf-8-sig")), (lic[0] if lic else "")


def _payloads(cat, pid):
    for p in cat.get("packages", []):
        if p.get("id") == pid and not p.get("language"):
            return p.get("payloads") or []
    raise MsvcError(f"o catálogo da Microsoft não tem o pacote {pid}")


def _item(pay):
    url, sha, size = pay.get("url", ""), str(pay.get("sha256", "")).lower(), int(pay.get("size") or 0)
    name = PurePosixPath(str(pay.get("fileName", "")).replace("\\", "/")).name
    if not _host_ok(url):
        raise MsvcError(f"endereço fora da Microsoft no catálogo: {url!r}")
    if len(sha) != 64 or not 0 < size <= MAX_FILE or not name or name in (".", ".."):
        raise MsvcError(f"item estranho no catálogo: {name!r} ({size} bytes)")
    return {"url": url, "sha256": sha, "size": size, "name": name}


def plan_vc(cat):
    return [_item(p) for pid in VC_PACKAGES for p in _payloads(cat, pid)]


def plan_sdk_msis(cat):
    pays = {PurePosixPath(str(p.get("fileName", "")).replace("\\", "/")).name: p for p in _payloads(cat, SDK_PACKAGE)}
    miss = [m for m in SDK_MSIS if m not in pays]
    if miss:
        raise MsvcError(f"o catálogo do Windows SDK não tem: {', '.join(miss)}")
    return [_item(pays[m]) for m in SDK_MSIS], pays


def download(item, dest_dir, opener=None, progress=None, timeout=60):
    """Baixa um item para dest_dir/<nome> (.part, continua de onde parou) e confere o SHA-256.
    O tamanho do catalogo e so uma estimativa: no catalogo do VS 18.11.3 (08/11) ele veio maior que o arquivo
    (CRT.Headers: 2079990 no catalogo, 2067137 servidos, SHA igual). Quem manda e o SHA-256; o tamanho esperado do
    download e o Content-Length do servidor (teto: o dobro do catalogo e MAX_FILE)."""
    opener = opener or _opener()
    dest = Path(dest_dir) / item["name"]
    if dest.is_file() and _sha(dest) == item["sha256"]:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    cap = min(MAX_FILE, 2 * item["size"])
    have = part.stat().st_size if part.is_file() else 0
    if have and _sha(part) == item["sha256"]:                 # o .part ja estava completo
        os.replace(part, dest)
        return dest
    if have >= cap:
        part.unlink()
        have = 0
    h = {"User-Agent": "LBPPort-Launcher"}
    if have:
        h["Range"] = f"bytes={have}-"
    try:
        with opener(urllib.request.Request(item["url"], headers=h), timeout=timeout) as r:
            if not _host_ok(getattr(r, "url", item["url"]) or item["url"]):
                raise MsvcError("o servidor mandou para fora da Microsoft")
            if have and (getattr(r, "status", None) or getattr(r, "code", 200)) != 206:
                have = 0
            hdrs = getattr(r, "headers", None)
            length = hdrs.get("Content-Length") if hdrs is not None else None
            expected = have + int(length) if length and str(length).isdigit() else None
            if expected is not None and expected > cap:
                raise MsvcError(f"{item['name']}: o servidor anuncia {expected} bytes, muito mais que o catálogo")
            got = have
            with open(part, "ab" if have else "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    got += len(b)
                    if got > (expected if expected is not None else cap):
                        raise MsvcError(f"{item['name']}: o servidor mandou mais que o tamanho anunciado")
                    f.write(b)
                    if progress:
                        progress(len(b))
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:   # T-681: queda no meio
        raise MsvcError(f"falha ao baixar {item['name']} ({getattr(e, 'reason', None) or type(e).__name__}); clique de novo para continuar")
    if expected is not None and got != expected:
        raise MsvcError(f"{item['name']}: download incompleto ({got} de {expected} bytes); clique de novo para continuar")
    if _sha(part) != item["sha256"]:
        if expected is None and got < item["size"]:            # sem Content-Length: pode ter parado no meio
            raise MsvcError(f"{item['name']}: download incompleto ({got} bytes); clique de novo para continuar")
        part.unlink()
        raise MsvcError(f"{item['name']} não confere com o SHA-256 da Microsoft; apaguei e nada foi instalado")
    os.replace(part, dest)
    return dest


# ------------------------------------------------------------------ MSI, .cab e vsix
# Sem o msiexec (o serviço do Windows Installer): ele recusa com 1601 quando o launcher roda pelo Python de uma venv e
# pode estar bloqueado por política. As tabelas da MSI são lidas pelo msi.dll (só leitura de arquivo, sem serviço) e as
# .cab são abertas pelo expand.exe do Windows; os arquivos vão para o caminho da tabela Directory (como no xwin).
def _msi_query(path, sql, ncols):
    """Linhas (tuplas de texto) de uma consulta na MSI, pelo msi.dll do Windows."""
    import ctypes
    msi = ctypes.windll.msi
    H = ctypes.c_ulong
    db, view, rec = H(), H(), H()
    if msi.MsiOpenDatabaseW(str(path), ctypes.c_wchar_p(None), ctypes.byref(db)):
        raise MsvcError(f"não consegui abrir {Path(path).name}")
    out = []
    try:
        if msi.MsiDatabaseOpenViewW(db, sql, ctypes.byref(view)) or msi.MsiViewExecute(view, H(0)):
            raise MsvcError(f"{Path(path).name}: consulta recusada ({sql})")
        while msi.MsiViewFetch(view, ctypes.byref(rec)) == 0:
            row = []
            for i in range(1, ncols + 1):
                n = ctypes.c_ulong(1024)
                buf = ctypes.create_unicode_buffer(1024)
                msi.MsiRecordGetStringW(rec, i, buf, ctypes.byref(n))
                row.append(buf.value)
            msi.MsiCloseHandle(rec)
            out.append(tuple(row))
    finally:
        if view.value:
            msi.MsiCloseHandle(view)
        msi.MsiCloseHandle(db)
    return out


def msi_cabs(path, query=_msi_query):
    """As .cab externas que a MSI usa (tabela Media); '#' = cab dentro da própria MSI."""
    return [c for _d, _l, c in query(path, "SELECT `DiskId`,`LastSequence`,`Cabinet` FROM `Media`", 3)
            if c and not c.startswith("#")]


def _long(name):
    """'curto|longo' ou 'alvo:origem' (tabelas Directory/File) -> o nome longo do alvo."""
    return name.split(":")[0].split("|")[-1]


def msi_layout(path, query=_msi_query):
    """[(cab, chave do arquivo dentro da cab, caminho relativo ao TARGETDIR)] de cada arquivo da MSI, como o msiexec /a
    poria (ex.: 'Windows Kits/10/Lib/10.0.26100.0/um/x64/kernel32.Lib')."""
    dirs = {d: (parent, _long(dd)) for d, parent, dd in
            query(path, "SELECT `Directory`,`Directory_Parent`,`DefaultDir` FROM `Directory`", 3)}
    memo = {}

    def dpath(d, depth=0):
        if d in memo:
            return memo[d]
        if d not in dirs or depth > 64:
            raise MsvcError(f"{Path(path).name}: pasta {d!r} quebrada na tabela Directory")
        parent, name = dirs[d]
        if not parent or parent == d:                       # a raiz (TARGETDIR / SourceDir)
            res = []
        else:
            res = dpath(parent, depth + 1) + ([] if name in (".", "") else [name])
        memo[d] = res
        return res
    comp = dict(query(path, "SELECT `Component`,`Directory_` FROM `Component`", 2))
    media = sorted((int(last or 0), cab) for _d, last, cab in
                   query(path, "SELECT `DiskId`,`LastSequence`,`Cabinet` FROM `Media`", 3))
    out = []
    for key, c, fname, seq in query(path, "SELECT `File`,`Component_`,`FileName`,`Sequence` FROM `File`", 4):
        cab = next((cb for last, cb in media if int(seq or 0) <= last and cb), None)
        if not cab or cab.startswith("#") or c not in comp:
            raise MsvcError(f"{Path(path).name}: não sei de qual .cab sai {fname!r}")
        parts = dpath(comp[c]) + [_long(fname)]
        if any(x in ("", ".", "..") or "/" in x or "\\" in x for x in parts):
            raise MsvcError(f"{Path(path).name}: caminho estranho {'/'.join(parts)!r}")
        out.append((cab, key, "/".join(parts)))
    return out


def sdk_wanted(layout):
    """Do layout de uma MSI, só o que o build usa (SDK_KEEP): [(cab, chave, caminho relativo a Windows Kits/10)]."""
    pre = "windows kits/10/"
    out = []
    for cab, key, rel in layout:
        if rel.lower().startswith(pre):
            r = rel[len(pre):]
            if any(fnmatch.fnmatchcase(r.lower(), g.lower()) for g in SDK_KEEP):
                out.append((cab, key, r))
    return out


def extract_cab(cab, out, run=subprocess.run):
    """Abre a .cab inteira em out (cada arquivo com o nome da chave da tabela File) pelo expand.exe do Windows."""
    Path(out).mkdir(parents=True, exist_ok=True)
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "expand.exe")
    r = run([exe, str(cab), "-F:*", str(out)], capture_output=True, timeout=1800,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise MsvcError(f"o expand.exe do Windows não conseguiu abrir {Path(cab).name} (código {r.returncode})")


def extract_vsix(path, out):
    """Do .vsix (zip) só Contents/VC/Tools/MSVC/<ver>/include/** e lib/x64/<VC_LIBS>."""
    n = 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            parts = PurePosixPath(info.filename.replace("\\", "/")).parts
            if info.is_dir() or len(parts) < 7 or parts[:4] != ("Contents", "VC", "Tools", "MSVC") or ".." in parts:
                continue
            ver, kind = parts[4], parts[5]
            if kind == "include" or (kind == "lib" and parts[6:] and parts[6] == "x64" and len(parts) == 8
                                      and parts[7].lower() in VC_LIBS):
                dest = Path(out, "VC", "Tools", "MSVC", ver, *parts[5:])
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(dest, "wb") as f:
                    shutil.copyfileobj(src, f)
                n += 1
    return n


# ------------------------------------------------------------------ instalar
def install(folder=None, opener=None, log=print, free=shutil.disk_usage, run=subprocess.run, layout=msi_layout, cat=None):
    """Baixa, confere e monta a pasta. Devolve a pasta pronta. Nada pela metade: monta em .novo e troca no fim."""
    folder = Path(folder or default_dir())
    if not str(folder):
        raise MsvcError("sem LOCALAPPDATA para guardar as peças do MSVC")
    opener = opener or _opener()
    if cat is None:
        cat, lic = catalog(opener, log)
        log(f"Licença (Microsoft Visual Studio Build Tools): {lic or LICENSE_URL}")
    vc = plan_vc(cat)
    msis, pays = plan_sdk_msis(cat)
    base = folder.parent
    base.mkdir(parents=True, exist_ok=True)
    try:
        livre = free(base).free
    except OSError:
        livre = None
    need = 3 * sum(i["size"] for i in vc) + (1200 << 20)        # download + .cab aberta + a pasta pronta
    if livre is not None and livre < need:
        raise MsvcError(f"falta espaço: precisa de ~{need / 2**30:.1f} GB livres em {base.anchor}")
    dl = base / "msvc_download"
    stage = folder.with_name(folder.name + ".novo")
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    log(f"Baixando o CRT do MSVC {VC_PREFIX} ({sum(i['size'] for i in vc) / 2**20:.0f} MB, servidor da Microsoft)...")
    for it in vc:
        p = download(it, dl, opener)
        log(f"  OK: {it['name']} (SHA-256 da Microsoft conferido); {extract_vsix(p, stage)} arquivos")
    log(f"Baixando o Windows SDK {SDK_VERSION} (só as partes que o build usa)...")
    wanted = []
    for it in msis:
        w = sdk_wanted(layout(download(it, dl, opener)))
        if not w:
            raise MsvcError(f"{it['name']} não tem nada do que o build usa (o catálogo mudou?)")
        wanted += w
    need_cabs = sorted({c for c, _k, _r in wanted})
    miss = [c for c in need_cabs if c not in pays]
    if miss:
        raise MsvcError(f"o catálogo do Windows SDK não tem: {', '.join(miss)}")
    cab_items = [_item(pays[c]) for c in need_cabs]
    log(f"  {len(msis)} MSIs + {len(cab_items)} .cab ({sum(i['size'] for i in cab_items) / 2**20:.0f} MB)")
    for it in cab_items:
        download(it, dl, opener)
    log("  conferidos (SHA-256 da Microsoft). Extraindo (expand.exe do Windows; nada é instalado no Windows)...")
    by_cab = {}
    for cab, key, rel in wanted:
        by_cab.setdefault(cab, []).append((key, rel))
    with tempfile.TemporaryDirectory(dir=base, prefix="cab_") as tmp:
        for i, (cab, items) in enumerate(sorted(by_cab.items())):
            x = Path(tmp) / str(i)
            extract_cab(dl / cab, x, run=run)
            for key, rel in items:
                src = x / key
                if not src.is_file():
                    raise MsvcError(f"{cab} não tem o arquivo {key} ({rel})")
                d = stage / "Windows Kits" / "10" / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, d)
            shutil.rmtree(x, ignore_errors=True)
    write_env_bat(stage)
    (stage / MARKER).write_text(json.dumps({"vc": VC_PACKAGES, "sdk": SDK_VERSION, "msis": SDK_MSIS}, indent=1), encoding="utf-8")
    if not is_ready(stage):
        raise MsvcError("as peças do MSVC/SDK não ficaram completas; nada foi trocado")
    old = folder.with_name(folder.name + ".velho")
    shutil.rmtree(old, ignore_errors=True)
    if folder.exists():
        os.replace(folder, old)
    os.replace(stage, folder)
    write_env_bat(folder)                          # os caminhos do env.bat apontam para a pasta final
    shutil.rmtree(old, ignore_errors=True)
    shutil.rmtree(dl, ignore_errors=True)
    log(f"OK: MSVC/CRT e Windows SDK prontos em {folder}")
    return folder


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    folder = default_dir()
    if "--dir" in argv:
        folder = argv[argv.index("--dir") + 1]
    if argv[:1] == ["conferir"]:
        ok = is_ready(folder)
        print(("pronto: " if ok else "faltando: ") + str(folder))
        return 0 if ok else 1
    if argv[:1] == ["instalar"]:
        try:
            install(folder, log=lambda s: print(s, flush=True))
            return 0
        except (MsvcError, OSError) as e:
            print(f"ERRO: {e}", flush=True)
            return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
