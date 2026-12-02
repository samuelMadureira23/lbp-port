"""Tira os .bat velhos da copia portatil (T-411, 30/10: o launcher e a unica porta de entrada).

O pacote de atualizacao nao apaga arquivo (extrai por cima). Por isso o launcher novo, ao abrir e depois de cada
atualizacao, move os .bat que ja viraram opcao/botao do launcher para user\\bat_antigos\\ (da para voltar a mao).
So age na copia portatil (tem jogo\\PSASBR.exe e nao e o repositorio do port): nunca mexe na pasta de desenvolvimento.
"""
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import core

# os .bat dos zips do pacote portatil antigo (v2, correcao, FINAL, TESTE3/3b, ATUALIZADOR) que o launcher substitui:
# configurar, atualizar e os de jogar online/LAN (agora: Online -> Jogar online; Avancado -> Procurar atualizacoes).
OBSOLETE_RE = re.compile(r"(Configurar_Launcher|Atualizar[^\/]*|Jogar [^\/]*(online|LAN)[^\/]*|ONLINE \d - [^\/]*)\.bat",
                         re.IGNORECASE)
MOVED_DIR = Path("user") / "bat_antigos"
LAUNCHER_EXES = core.LAUNCHER_EXES


def clean(root=core.ROOT):
    """Move os .bat obsoletos para user\\bat_antigos\\. Devolve os nomes movidos ([] fora da copia portatil)."""
    root = Path(root)
    if not core.is_portable(root):
        return []
    moved = []
    names = sorted(f.name for f in root.glob("*.bat") if OBSOLETE_RE.fullmatch(f.name))
    # 30/10: nenhum .bat na pasta. Com o exe do launcher presente, sai todo .bat da raiz (inclusive o Jogar.bat).
    if any((root / exe).is_file() for exe in LAUNCHER_EXES):
        names += sorted(f.name for f in root.glob("*.bat") if f.name not in names)
    for name in names:
        src = root / name
        if not src.is_file():
            continue
        dst = root / MOVED_DIR / name
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dst)
            moved.append(name)
        except OSError:
            pass                                       # aberto/sem permissao: tenta na proxima abertura
    return moved


def start_menu_dir():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")


def retarget_command(root, desktop=None, start_menu=None, exe=None):
    """T-632: PowerShell que troca os atalhos .lnk (area de trabalho, menu Iniciar e a raiz do port) que apontam para os
    exes antigos: launcher -> 'LBP Launcher.exe'; jogar -> atalho direto (python.exe + jogar_direto.py). Imprime
    'trocados N'."""
    root = Path(root)
    q = lambda v: str(v).replace("'", "''")
    play, args = core.direct_play_target(root, exe)
    olds_l = ",".join("'{}'".format(q(root / n)) for n in core.LAUNCHER_EXES[1:])
    olds_p = ",".join("'{}'".format(q(root / n)) for n in core.PLAY_EXES)
    dirs = [(desktop or core.desktop_dir(), False), (start_menu or start_menu_dir(), True), (str(root), False)]
    lista = ",".join("@('{}',${})".format(q(d), "true" if r else "false") for d, r in dirs)
    return ("$ErrorActionPreference='SilentlyContinue';$w=New-Object -ComObject WScript.Shell;$n=0;"
            "$L=@({ol});$P=@({op});"
            "foreach($d in @({lista})){{if(-not(Test-Path -LiteralPath $d[0])){{continue}};"
            "foreach($f in (Get-ChildItem -LiteralPath $d[0] -Filter *.lnk -File -Recurse:$d[1])){{"
            "$s=$w.CreateShortcut($f.FullName);$t=[string]$s.TargetPath;"
            "if($L -contains $t){{$s.TargetPath='{nl}';$s.Arguments='';$s.WorkingDirectory='{r}';$s.Save();$n++}}"
            "elseif($P -contains $t){{$s.TargetPath='{py}';$s.Arguments='{a}';$s.WorkingDirectory='{r}';$s.Save();$n++}}}}}};"
            "'trocados '+$n").format(ol=olds_l, op=olds_p, lista=lista, nl=q(root / core.LAUNCHER_EXE), r=q(root),
                                     py=q(play), a=q(args))


def migrate_exes(root=core.ROOT, run=subprocess.run, wait=3.0, desktop=None, start_menu=None, exe=None):
    """T-632: o kit tem uma entrada so ('LBP Launcher.exe'). O zip ja traz esse nome (VM limpa, 01/12);
    quem abriu um pacote com o nome antigo ('Open Launcher.exe') e migrado. Ao abrir, o launcher:
    renomeia o stub antigo para 'LBP Launcher.exe' (renomear exe em uso funciona); troca os atalhos que apontam para os
    exes antigos; apaga os que sobraram (Play/Jogar e um stub antigo repetido) se nao estiverem em uso. O que falhar fica
    para a proxima abertura. So fora do repositorio (o PC de desenvolvimento fica igual). Devolve (feitos, ficaram)."""
    root = Path(root)
    if (root / ".git").exists() or not (root / "launcher").is_dir():
        return [], []
    old = [root / n for n in core.OLD_EXES if (root / n).is_file()]
    if not old:
        return [], []
    new = root / core.LAUNCHER_EXE
    gone = []
    if not new.exists():
        stub = next((p for p in old if p.name in core.LAUNCHER_EXES), None)
        if stub:
            try:
                os.rename(stub, new)
                gone.append(stub.name + " -> " + new.name)
                old.remove(stub)
            except OSError:
                pass
    if not new.exists():                      # sem o exe novo, nada sai nem e trocado (tenta na proxima abertura)
        return gone, [p.name for p in old]
    try:
        run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
             retarget_command(root, desktop, start_menu, exe)],
            capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        pass
    kept = []
    for p in old:
        for tentativa in range(2):            # o 'Open Launcher.exe' que abriu este launcher ainda pode estar saindo
            try:
                p.unlink()
                gone.append(p.name)
                break
            except FileNotFoundError:
                break
            except OSError:
                if tentativa == 0 and wait:
                    time.sleep(wait)
                else:
                    kept.append(p.name)
                    break
    return gone, kept


def migrate_exes_later(root=core.ROOT, delay=3.0):
    """Roda a migracao fora da janela (o exe antigo que abriu o launcher sai em instantes)."""
    def go():
        time.sleep(delay)
        try:
            migrate_exes(root)
        except Exception:                      # a migracao nunca derruba o launcher
            pass
    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t
