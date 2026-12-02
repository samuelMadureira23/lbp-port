"""T-552: LLVM portátil enxuto para compilar o port (~0,25 GB no disco em vez dos ~3 GB do instalador do LLVM).

Prova do conjunto mínimo: docs/LLVM_MINIMO.md (T-550): o build completo da 1.12 passa só com estes arquivos.
De onde vem: SÓ o release oficial do LLVM no GitHub (github.com/llvm/llvm-project/releases), o
clang+llvm-<versão>-x86_64-pc-windows-msvc.tar.xz. Antes de extrair, o arquivo baixado é conferido contra o tamanho e o
SHA-256 que o GitHub publica para o anexo (campo "digest" da API) e, se a tabela PINNED tiver valores, contra eles também.
Sem hash publicado nem fixado, NADA é instalado. Do .tar.xz sai só a lista de WANTED_* para
%LOCALAPPDATA%\\LBPPort\\LLVM (sem admin, sem instalador); o .tar.xz é apagado no fim.
O scripts\\build.bat usa esta pasta quando ela existe (PORT_LLVM muda a pasta).

Uso: python launcher/llvm_portable.py instalar [--dir PASTA]   (baixa ~1 GB: só com a confirmação do launcher)
     python launcher/llvm_portable.py conferir [--dir PASTA]   (0 = pronto)
"""
import fnmatch
import hashlib
import http.client
import json
import os
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pathnorm  # noqa: E402

VERSION = "23.1.3"                      # a versão provada no T-550 (Clang 23.1.3)
TAG = f"llvmorg-{VERSION}"
ASSET = f"clang+llvm-{VERSION}-x86_64-pc-windows-msvc.tar.xz"
REPO = "llvm/llvm-project"
API = f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}"
RELEASES = f"https://github.com/{REPO}/releases"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
# Tamanho e SHA-256 conferidos à mão (opcional; preencher depois de uma consulta revisada). Com valores, o download
# precisa bater com eles E com o que a API publica.
PINNED = {"size": None, "sha256": None}
MAX_DOWNLOAD = 3 << 30                  # um anexo maior que 3 GB não é este pacote

# docs/LLVM_MINIMO.md, "Lista exata" (caminhos relativos à raiz do pacote, depois da pasta do topo)
WANTED_BIN = ("clang-cl", "lld-link", "llvm-lib", "llvm-ar", "llvm-mt", "llvm-rc", "llvm-profdata")
WANTED_GLOBS = tuple(f"bin/{b}.exe" for b in WANTED_BIN) + (
    "lib/clang/*/include/*",            # fnmatch: '*' casa também '/', então pega a árvore inteira de include
    "lib/clang/*/lib/windows/clang_rt.builtins-x86_64.lib",
    "lib/clang/*/lib/windows/clang_rt.profile-x86_64.lib",
    "LICENSE.TXT",
)
# O mínimo para o build.bat usar a pasta (llvm-profdata é do PGO). T-676: llvm-rc também: sem ele o build.bat larga as
# peças portáteis do MSVC e procura o Visual Studio
REQUIRED_BIN = ("clang-cl", "lld-link", "llvm-lib", "llvm-mt", "llvm-rc")


class LlvmError(RuntimeError):
    pass


def default_dir(env=None):
    """PORT_LLVM, senão %LOCALAPPDATA%\\LBPPort\\LLVM ('' se não houver LOCALAPPDATA)."""
    env = os.environ if env is None else env
    if env.get("PORT_LLVM"):
        return env["PORT_LLVM"]
    local = env.get("LOCALAPPDATA", "")
    return os.path.join(local, "LBPPort", "LLVM") if local else ""


def is_ready(folder, exists=os.path.exists, listdir=os.listdir):
    """True se a pasta tem o que o build usa: os exes de REQUIRED_BIN e lib/clang/<N>/include/stddef.h."""
    if not folder:
        return False
    if not all(exists(os.path.join(folder, "bin", b + ".exe")) for b in REQUIRED_BIN):
        return False
    try:
        majors = listdir(os.path.join(folder, "lib", "clang"))
    except OSError:
        return False
    return any(exists(os.path.join(folder, "lib", "clang", m, "include", "stddef.h")) for m in majors)


def _opener():
    try:
        import updater                  # o mesmo SSL do atualizador (certificados do Windows)
        return updater.urlopen
    except Exception:
        return urllib.request.urlopen


def _req(url, start=0, api=False):
    h = {"User-Agent": "LBPPort-Launcher"}
    if api:
        h.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    if start:
        h["Range"] = f"bytes={start}-"
    return urllib.request.Request(url, headers=h)


def release_asset(opener=None, timeout=20, pinned=None):
    """{'url', 'size', 'sha256'} do anexo oficial, pela API do GitHub. Recusa URL fora do release oficial, tamanho
    estranho e anexo sem hash (nem publicado nem fixado). Se PINNED tiver valores, eles precisam bater."""
    opener = opener or _opener()
    pinned = PINNED if pinned is None else pinned
    try:
        with opener(_req(API, api=True), timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
    except (OSError, ValueError) as e:
        raise LlvmError(f"não consegui consultar o release oficial do LLVM ({e})")
    for a in data.get("assets") or []:
        if a.get("name") != ASSET:
            continue
        url = str(a.get("browser_download_url") or "")
        # 08/11: a API passou a mandar o '+' do nome como %2B (clang%2Bllvm-...); comparo o endereco decodificado
        if urllib.parse.unquote(url) != DOWNLOAD_PREFIX + f"{TAG}/{ASSET}":
            raise LlvmError(f"endereço inesperado para {ASSET}: {url!r}")
        size = int(a.get("size") or 0)
        if not 0 < size <= MAX_DOWNLOAD:
            raise LlvmError(f"tamanho inesperado para {ASSET}: {size}")
        dig = str(a.get("digest") or "")
        sha = dig[7:].lower() if dig.lower().startswith("sha256:") else ""
        if pinned.get("sha256"):
            if sha and sha != pinned["sha256"].lower():
                raise LlvmError("o SHA-256 publicado do LLVM não bate com o fixado no launcher")
            sha = pinned["sha256"].lower()
        if pinned.get("size") and pinned["size"] != size:
            raise LlvmError("o tamanho publicado do LLVM não bate com o fixado no launcher")
        if len(sha) != 64:
            raise LlvmError(f"o GitHub não publicou o SHA-256 de {ASSET}; não instalo sem conferir")
        return {"url": url, "size": size, "sha256": sha}
    raise LlvmError(f"o release {TAG} não tem o anexo {ASSET}")


def download(asset, dest, opener=None, progress=None, timeout=30):
    """Baixa para dest (via .part; continua de onde parou). Confere tamanho e SHA-256; errado = apaga e recusa."""
    opener = opener or _opener()
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if have > asset["size"]:
        part.unlink()
        have = 0
    got = have
    try:
        if have == asset["size"]:                        # T-681: ja chegou inteiro (o replace do fim falhou): nao pede de novo
            raise _Complete
        with opener(_req(asset["url"], have), timeout=timeout) as r:
            status = getattr(r, "status", None) or getattr(r, "code", 200)
            if have and status != 206:                   # o servidor ignorou o Range: recomeça
                have = 0
            got = have
            with open(part, "ab" if have else "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    got += len(b)
                    if got > asset["size"]:
                        raise LlvmError("o servidor mandou mais que o tamanho publicado")
                    f.write(b)
                    if progress:
                        progress(got, asset["size"])
    except _Complete:
        pass
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
        # T-681: a conexao que cai no meio (IncompleteRead, ConnectionReset, timeout) saia como traceback
        raise LlvmError(f"falha ao baixar o LLVM ({getattr(e, 'reason', None) or type(e).__name__}); clique de novo para continuar")
    if got != asset["size"]:
        raise LlvmError(f"download incompleto ({got} de {asset['size']} bytes); clique de novo para continuar")
    h = hashlib.sha256()
    with open(part, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != asset["sha256"]:
        part.unlink()
        raise LlvmError("o arquivo baixado do LLVM não confere com o SHA-256 publicado; apaguei e nada foi instalado")
    for i in range(10):                                  # T-681: o antivirus examina o arquivo de ~1 GB por instantes
        try:
            os.replace(part, dest)
            return dest
        except PermissionError:
            if i == 9:
                raise LlvmError("o antivírus está segurando o arquivo baixado do LLVM; espere um pouco e clique de novo "
                                "(o download não se perde)")
            time.sleep(0.5)


class _Complete(Exception):
    pass


def _rel(name):
    """Caminho dentro do pacote sem a pasta do topo (clang+llvm-<ver>-.../bin/x -> bin/x); None se estranho."""
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if len(parts) < 2 or any(p in ("", ".", "..") or pathnorm.bad_part(p) for p in parts) or name.startswith("/"):
        return None
    return "/".join(parts[1:])


def wanted(rel):
    return any(fnmatch.fnmatchcase(rel, g) for g in WANTED_GLOBS)


def extract(archive, out_dir, progress=None, log=print):
    """Extrai SÓ a lista mínima de um .tar.xz (ou .tar) do LLVM para out_dir. Grava numa pasta nova ao lado e troca no
    fim (uma extração interrompida não estraga um LLVM que já funcionava). Links do pacote (clang-cl -> clang) saem
    como arquivo de verdade. Devolve o número de arquivos."""
    out_dir = Path(out_dir)
    tmp = out_dir.with_name(out_dir.name + ".novo")
    shutil.rmtree(tmp, ignore_errors=True)
    n = 0
    try:
        with tarfile.open(archive, "r:*") as tf:
            log("Lendo o índice do pacote do LLVM (leva alguns minutos num HD)...")
            members = [(m, _rel(m.name)) for m in tf.getmembers()]
            pick = [(m, r) for m, r in members if r and (m.isfile() or m.islnk() or m.issym()) and wanted(r)]
            pick.sort(key=lambda mr: mr[0].offset_data)
            for i, (m, r) in enumerate(pick, 1):
                src = tf.extractfile(m)
                if src is None:
                    continue
                dst = tmp.joinpath(*r.split("/"))
                dst.parent.mkdir(parents=True, exist_ok=True)
                with src, open(dst, "wb") as f:
                    shutil.copyfileobj(src, f, 1 << 20)
                n += 1
                if progress:
                    progress(i, len(pick))
    except (tarfile.TarError, EOFError, OSError) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise LlvmError(f"não consegui extrair o LLVM ({type(e).__name__}: {e})")
    if not is_ready(str(tmp)):
        shutil.rmtree(tmp, ignore_errors=True)
        raise LlvmError("o pacote do LLVM não tem os arquivos que o build usa (clang-cl, lld-link, llvm-lib, llvm-mt, "
                        "lib/clang/*/include); nada foi instalado")
    old = out_dir.with_name(out_dir.name + ".velho")
    shutil.rmtree(old, ignore_errors=True)
    if out_dir.exists():
        os.replace(out_dir, old)
    os.replace(tmp, out_dir)
    shutil.rmtree(old, ignore_errors=True)
    return n


def install(folder=None, opener=None, log=print, free=shutil.disk_usage):
    """O caminho inteiro: consulta, baixa, confere, extrai, apaga o .tar.xz. Devolve a pasta."""
    folder = Path(folder or default_dir())
    if not str(folder):
        raise LlvmError("sem LOCALAPPDATA: defina PORT_LLVM com a pasta do LLVM")
    if is_ready(str(folder)):
        log(f"LLVM portátil já está pronto em {folder}")
        return folder
    log(f"LLVM portátil {VERSION}: consultando o release oficial ({RELEASES}/tag/{TAG})")
    asset = release_asset(opener)
    folder.parent.mkdir(parents=True, exist_ok=True)
    need = asset["size"] + (300 << 20)
    try:
        livre = free(folder.parent).free
    except OSError:
        livre = None
    if livre is not None and livre < need:
        raise LlvmError(f"pouco espaço em {folder.parent}: precisa de ~{need / 2**30:.1f} GB, há {livre / 2**30:.1f} GB")
    log(f"Baixando {ASSET} ({asset['size'] / 2**20:.0f} MB) de {asset['url']}")
    log(f"SHA-256 publicado: {asset['sha256']}")
    seen = [-1]

    def prog(got, total):
        pct = int(100 * got / total)
        if pct // 5 != seen[0]:
            seen[0] = pct // 5
            log(f"  {got / 2**20:.0f} MB / {total / 2**20:.0f} MB ({pct}%)")
    arq = folder.parent / ASSET
    download(asset, arq, opener, prog)
    log("Download conferido (tamanho e SHA-256). Extraindo só o necessário...")
    n = extract(arq, folder, log=log)
    try:
        arq.unlink()
    except OSError:
        pass
    log(f"LLVM portátil pronto: {n} arquivos em {folder}")
    return folder


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    folder = argv[argv.index("--dir") + 1] if "--dir" in argv else None
    if argv[:1] == ["conferir"]:
        f = folder or default_dir()
        ok = is_ready(f)
        print(f"{'pronto' if ok else 'faltando'}: {f}")
        return 0 if ok else 1
    if argv[:1] == ["instalar"]:
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass
        try:
            install(folder)
        except LlvmError as e:
            print(f"ERRO: {e}")
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
