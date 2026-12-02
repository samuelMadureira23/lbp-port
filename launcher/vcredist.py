"""T-161 (LBP1 27/11: "o usuario nao abre nem instala outro programa"): o runtime C++ da Microsoft sem winget.

O exe do jogo e /MD (MSVCP140/VCRUNTIME140): num Windows novo ele nao abre sem o "Microsoft Visual C++ Redistributable"
x64 (All-Stars T-569, VM limpa). O launcher baixa o instalador OFICIAL (aka.ms, servidor da Microsoft), confere a
ASSINATURA digital (Authenticode valida, assinante Microsoft Corporation: o arquivo muda a cada versao, um SHA fixo nao
serve) e roda em modo silencioso (/install /quiet /norestart). A unica tela e a confirmacao do Windows (UAC).

    python launcher\\vcredist.py instalar
"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
MAX_BYTES = 64 << 20
SIGNER = "Microsoft Corporation"
DLLS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "concrt140.dll")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# codigos do instalador: 0 ok, 1638 ja tem uma versao igual ou mais nova, 3010 ok mas pede reiniciar
OK_CODES = (0, 1638, 3010)
# T-236: "Nao" na tela do Windows (UAC) ou cancelado: 1602, ERROR_CANCELLED e o mesmo como HRESULT (com e sem sinal)
UAC_CODES = (1602, 1223, 0x800704C7, 0x800704C7 - (1 << 32))
RC_UAC = 1223
TENTATIVAS = 3


class VcError(Exception):
    pass


class VcUac(VcError):
    """A pessoa recusou a permissao do Windows: nada de tentar por outro caminho, so clicando de novo."""
    def __init__(self):
        super().__init__("a permissao do Windows foi recusada e o runtime C++ da Microsoft nao foi instalado; "
                         "clique de novo e responda Sim na tela do Windows")


def installed(sysdir=None, exists=os.path.exists):
    sysdir = sysdir or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    return all(exists(os.path.join(sysdir, d)) for d in DLLS)


def signature(path, run=subprocess.run):
    """(status, assinante) do Authenticode, pelo PowerShell do proprio Windows. ('Erro', '') se nao der para ler."""
    ps = ("$s = Get-AuthenticodeSignature -LiteralPath $env:VC_PATH; "
          "[pscustomobject]@{s=[string]$s.Status; n=[string]$s.SignerCertificate.GetNameInfo('SimpleName', $false)} "
          "| ConvertTo-Json -Compress")
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                timeout=60, env=dict(os.environ, VC_PATH=str(path)), creationflags=NO_WINDOW)
        d = json.loads((r.stdout or "").strip() or "{}")
        return d.get("s") or "Erro", d.get("n") or ""
    except (OSError, ValueError, subprocess.SubprocessError):
        return "Erro", ""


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


def download(dest, opener=urllib.request.urlopen, timeout=60):
    req = urllib.request.Request(URL, headers={"User-Agent": "LBPPort-Launcher"})
    for i in range(TENTATIVAS):      # T-236: sem SHA fixo um pedaco antigo nao da para provar que e do mesmo arquivo: recomeca
        try:
            with opener(req, timeout=timeout) as r:
                data = _le(r, MAX_BYTES + 1)
            break
        except (OSError, http.client.HTTPException) as e:
            erro = e
    else:
        e = erro
        raise VcError(f"falha ao baixar o runtime C++ da Microsoft ({getattr(e, 'reason', None) or type(e).__name__})")
    if not data or len(data) > MAX_BYTES or data[:2] != b"MZ":
        raise VcError("o arquivo baixado nao e o instalador do runtime C++")
    Path(dest).write_bytes(data)
    return dest


def install(log=print, run=subprocess.run, opener=urllib.request.urlopen, sig=None):
    """Baixa, confere a assinatura e instala em silencio. Devolve o codigo do instalador (0/1638/3010 = ok)."""
    if installed():
        log("O runtime C++ da Microsoft ja esta instalado.")
        return 0
    with tempfile.TemporaryDirectory(prefix="lbp_vcredist_") as d:
        exe = Path(d) / "vc_redist.x64.exe"
        download(exe, opener)
        status, signer = (sig or signature)(exe)
        if status != "Valid" or signer != SIGNER:
            raise VcError(f"a assinatura do instalador nao confere ({status}, {signer or 'sem assinante'}); nada foi instalado")
        log("Instalando o runtime C++ da Microsoft (o Windows pode pedir confirmação)...")
        try:
            p = run([str(exe), "/install", "/quiet", "/norestart"], timeout=900, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as e:
            if getattr(e, "winerror", None) == 1223:
                raise VcUac()
            raise VcError(f"o instalador nao abriu ({e})")
        rc = p.returncode
    if rc in UAC_CODES:
        raise VcUac()
    if rc not in OK_CODES:
        raise VcError(f"o instalador do runtime C++ terminou com o codigo {rc}")
    return rc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["instalar"]:
        try:
            install()
        except VcError as e:
            print(f"ERRO: {e}")
            return RC_UAC if isinstance(e, VcUac) else 1
        return 0
    print(("pronto" if installed() else "falta") + " (runtime C++ x64)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
