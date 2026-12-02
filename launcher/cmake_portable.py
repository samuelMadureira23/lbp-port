"""T-161 (LBP1 27/11: "o usuario nao abre nem instala outro programa"): o CMake portatil, sem winget.

So entra se a montagem do LBP ainda precisar do CMake (sem o roteiro ninja pre-gerado, ver kit/). Baixa o zip OFICIAL do
release da Kitware no GitHub, confere tamanho e SHA-256 FIXADOS aqui (iguais ao 'digest' publicado pelo GitHub,
conferido em 27/11) e extrai em %LOCALAPPDATA%\\LBPPort\\CMake (PORT_CMAKE muda a pasta): bin\\cmake.exe. Sem admin.

    python launcher\\cmake_portable.py instalar
"""
import hashlib
import http.client
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "4.4.4"
NAME = f"cmake-{VERSION}-windows-x86_64"
URL = f"https://github.com/Kitware/CMake/releases/download/v{VERSION}/{NAME}.zip"
SIZE = 54400562
SHA256 = "bace36e94b31c68ab6fa295f26dfa11219e0701cf7c94b0284a7d1cb13dac536"


class CMakeError(Exception):
    pass


def default_dir(env=None):
    env = os.environ if env is None else env
    if env.get("PORT_CMAKE"):
        return env["PORT_CMAKE"]
    local = env.get("LOCALAPPDATA", "")
    return os.path.join(local, "LBPPort", "CMake") if local else ""


def exe_path(folder=None):
    folder = folder if folder is not None else default_dir()
    return os.path.join(folder, "bin", "cmake.exe") if folder else ""


def is_ready(folder=None, exists=os.path.exists):
    p = exe_path(folder)
    return bool(p) and exists(p) and exists(os.path.join(os.path.dirname(os.path.dirname(p)), "share"))


def _opener():
    try:
        import updater
        return updater.urlopen
    except Exception:
        return urllib.request.urlopen


def _baixa(part, opener, progress, timeout):
    """Um pedido: continua o .part (Range) e devolve (tamanho, sha do ARQUIVO INTEIRO). Queda de rede guarda o .part."""
    h, got = hashlib.sha256(), part.stat().st_size if part.exists() else 0
    if got > SIZE:
        part.unlink()
        got = 0
    if got:
        with open(part, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    if got == SIZE:
        return got, h.hexdigest()
    req = urllib.request.Request(URL, headers={"User-Agent": "LBPPort-Launcher"})
    if got:
        req.add_header("Range", f"bytes={got}-")
    try:
        with opener(req, timeout=timeout) as r:
            if got and getattr(r, "status", None) != 206:       # o servidor mandou do comeco
                h, got = hashlib.sha256(), 0
            with open(part, "ab" if got else "wb") as f:
                while got <= SIZE:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    got += len(b)
                    h.update(b)
                    f.write(b)
                    if progress:
                        progress(min(got, SIZE), SIZE)
    except (OSError, http.client.HTTPException) as e:
        if getattr(e, "code", None) == 416:
            part.unlink(missing_ok=True)
        raise CMakeError(f"falha ao baixar o CMake ({getattr(e, 'reason', None) or type(e).__name__}); "
                         "clique de novo para continuar de onde parou")
    if got < SIZE:
        raise CMakeError(f"o download do CMake parou em {got} de {SIZE} bytes; clique de novo para continuar de onde parou")
    return got, h.hexdigest()


def download(dest, opener=None, progress=None, timeout=60):
    """T-236: continua o .part. O SHA e do arquivo inteiro; errado apaga o parcial e, se havia parcial, recomeca do zero."""
    opener = opener or _opener()
    part = Path(str(dest) + ".part")
    for _ in range(2):
        tinha = part.exists()
        if _baixa(part, opener, progress, timeout) == (SIZE, SHA256):
            os.replace(part, dest)
            return dest
        part.unlink(missing_ok=True)
        if not tinha:
            break
    raise CMakeError("o CMake baixado nao confere com o tamanho/SHA-256 oficial; nada foi instalado")


def extract(archive, folder):
    """Extrai o zip (tirando a pasta de cima cmake-x.y.z-...) em folder, via pasta .tmp renomeada no fim."""
    folder = Path(folder)
    tmp = folder.with_name(folder.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            parts = Path(info.filename).parts
            if len(parts) < 2 or parts[0] != NAME or ".." in parts:
                continue
            out = tmp.joinpath(*parts[1:])
            if info.is_dir():
                out.mkdir(parents=True, exist_ok=True)
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
    if not (tmp / "bin" / "cmake.exe").is_file():
        shutil.rmtree(tmp, ignore_errors=True)
        raise CMakeError("o zip do CMake nao tem bin/cmake.exe")
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(tmp, folder)


def install(folder=None, opener=None, log=print):
    folder = folder if folder is not None else default_dir()
    if not folder:
        raise CMakeError("sem LOCALAPPDATA para guardar o CMake")
    os.makedirs(os.path.dirname(folder) or ".", exist_ok=True)
    arc = Path(folder).with_name(f"{NAME}.zip")
    log(f"Baixando o CMake {VERSION} (~52 MB, release oficial)...")
    download(arc, opener)
    try:
        extract(arc, folder)
    finally:
        arc.unlink(missing_ok=True)
    log(f"CMake {VERSION} pronto em {folder}")
    return exe_path(folder)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["instalar"]:
        if is_ready():
            print(f"CMake ja esta em {default_dir()}")
            return 0
        try:
            install()
        except CMakeError as e:
            print(f"ERRO: {e}")
            return 1
        return 0
    print(f"{default_dir()} ({'pronto' if is_ready() else 'falta'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
