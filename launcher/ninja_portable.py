"""T-161 (LBP1 27/11: "o usuario nao abre nem instala outro programa"): o Ninja portatil, sem winget.

Baixa o ninja-win.zip do release OFICIAL no GitHub (ninja-build/ninja), confere tamanho e SHA-256 FIXADOS aqui (iguais
ao 'digest' que o GitHub publica para o anexo, conferido em 27/11) e extrai so o ninja.exe para
%LOCALAPPDATA%\\LBPPort\\Ninja (PORT_NINJA muda a pasta). Sem admin, sem instalador, ~0,3 MB.
Mesmo jeito do llvm_portable.py (download retomavel, SHA antes de usar).

    python launcher\\ninja_portable.py instalar     # baixa e extrai (usado pelo Instalar o que falta)
    python launcher\\ninja_portable.py onde         # a pasta e se ja esta pronto
"""
import hashlib
import http.client
import io
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.13.2"
URL = f"https://github.com/ninja-build/ninja/releases/download/v{VERSION}/ninja-win.zip"
SIZE = 291570
SHA256 = "07fc8261b42b20e71d1720b39068c2e14ffcee6396b76fb7a795fb460b78dc65"
EXE = "ninja.exe"
TENTATIVAS = 3


class NinjaError(Exception):
    pass


def default_dir(env=None):
    env = os.environ if env is None else env
    if env.get("PORT_NINJA"):
        return env["PORT_NINJA"]
    local = env.get("LOCALAPPDATA", "")
    return os.path.join(local, "LBPPort", "Ninja") if local else ""


def exe_path(folder=None):
    folder = folder if folder is not None else default_dir()
    return os.path.join(folder, EXE) if folder else ""


def is_ready(folder=None, exists=os.path.exists):
    p = exe_path(folder)
    return bool(p) and exists(p)


def _opener():
    try:
        import updater                  # o mesmo SSL do atualizador (certificados do Windows)
        return updater.urlopen
    except Exception:
        return urllib.request.urlopen


def _le(r, limite):
    """Le ate o fim ou o limite. O read(n) do Python devolve curto, sem erro, se a conexao fecha no meio: compara o tamanho."""
    data = b""
    while len(data) < limite:
        b = r.read(limite - len(data))
        if not b:
            break
        data += b
    diz = (getattr(r, "headers", None) or {}).get("Content-Length")
    if diz and len(data) < min(int(diz), limite):
        raise http.client.IncompleteRead(data)
    return data


def fetch(opener=None, timeout=30):
    """Os bytes do zip oficial, conferidos (tamanho + SHA-256 fixados). Errado = NinjaError, nada gravado."""
    opener = opener or _opener()
    req = urllib.request.Request(URL, headers={"User-Agent": "LBPPort-Launcher"})
    for i in range(TENTATIVAS):                   # T-236: 0,3 MB, recomecar sai mais barato que continuar
        try:
            with opener(req, timeout=timeout) as r:
                data = _le(r, SIZE + 1)
            break
        except (OSError, http.client.HTTPException) as e:
            erro = e
    else:
        e = erro
        raise NinjaError(f"falha ao baixar o Ninja ({getattr(e, 'reason', None) or type(e).__name__}); clique de novo")
    if len(data) != SIZE:
        raise NinjaError(f"o Ninja baixado tem {len(data)} bytes, o oficial tem {SIZE}; nada foi instalado")
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise NinjaError("o Ninja baixado nao confere com o SHA-256 oficial; nada foi instalado")
    return data


def install(folder=None, opener=None, log=print, data=None):
    """Baixa (ou usa data), confere e grava <folder>/ninja.exe (via .tmp + replace). Devolve o caminho."""
    folder = folder if folder is not None else default_dir()
    if not folder:
        raise NinjaError("sem LOCALAPPDATA para guardar o Ninja")
    data = fetch(opener) if data is None else data
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if n.lower().rstrip("/") == EXE]
            if not names:
                raise NinjaError("o zip oficial do Ninja nao tem o ninja.exe")
            exe = z.read(names[0])
    except zipfile.BadZipFile:
        raise NinjaError("o zip do Ninja esta estragado")
    os.makedirs(folder, exist_ok=True)
    dst = Path(exe_path(folder))
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_bytes(exe)
    os.replace(tmp, dst)
    log(f"Ninja {VERSION} pronto em {dst}")
    return str(dst)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "onde"
    if cmd == "onde":
        print(f"{default_dir()} ({'pronto' if is_ready() else 'falta'})")
        return 0
    if cmd == "instalar":
        if is_ready():
            print(f"Ninja ja esta em {default_dir()}")
            return 0
        try:
            install()
        except NinjaError as e:
            print(f"ERRO: {e}")
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
