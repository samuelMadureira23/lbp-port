"""O atalho 'Jogar LittleBigPlanet' (T-632/T-904): abre o jogo direto com o que esta salvo no Launcher (pasta do jogo e opcoes).
Uso: jogar_direto.py [--pause-on-error]   (o online e configurado dentro do jogo, tecla F3)

T-904: antes de abrir, confere se a preparacao ainda vale (core.direct_play_problem: pasta do jogo, exe da versao
escolhida, motor atual depois de um update do port). Se nao vale, abre o LAUNCHER em vez do jogo quebrado.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

REASONS = {
    "jogo": "a pasta do jogo mudou ou sumiu",
    "exe": "o jogo ainda nao esta montado para a versao escolhida",
    "motor": "o port foi atualizado e o jogo precisa ser montado de novo",
}


def show_progress(n, m):
    """'Compilando shaders... N/M' na mesma linha do console (T-266)."""
    print(f"\rCompilando shaders... {n}/{m}", end="" if n < m else "\n", flush=True)


def launcher_command(root=core.ROOT, exe=None):
    """Como abrir o launcher: o 'LBP Launcher.exe' do kit; sem ele, o pythonw com launcher.py."""
    stub = Path(root) / core.LAUNCHER_EXE
    if stub.is_file():
        return [str(stub)]
    exe = Path(exe or sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return [str(pyw if pyw.is_file() else exe), str(Path(root) / "launcher" / "launcher.py")]


def open_launcher(root=core.ROOT, popen=subprocess.Popen):
    try:
        popen(launcher_command(root), cwd=str(root))
        return True
    except OSError:
        return False


def main(argv, root=core.ROOT, popen=subprocess.Popen, play=None):
    state = core.load_state()
    if Path(root) == core.ROOT and (core.fix_moved_paths(state, root) | core.portable_setup(state, root) | core.mount_game_iso(state)):
        core.save_state(state)
    why = core.direct_play_problem(root, state)
    if why:
        print(f"A preparacao do jogo nao vale mais ({REASONS.get(why, why)}). Abrindo o launcher...")
        if open_launcher(root, popen):
            return 0
        print("Nao consegui abrir o launcher: abra o launcher e clique em PREPARAR O JOGO.")
        if "--pause-on-error" in argv:
            input("Aperte Enter para fechar.")
        return 1
    try:
        _p, which, _tag = (play or core.play_direct)(state=state, progress=show_progress)
    except Exception as e:                       # T-514: qualquer erro mostra a frase e pausa (antes o console sumia)
        print(f"Nao deu para abrir: {e}")
        print("Abra o launcher e veja Opcoes > Preparar.")
        if "--pause-on-error" in argv:          # atalho direto (T-632): a janela nao some antes de ler o erro
            input("Aperte Enter para fechar.")
        return 1
    print(f"Jogo aberto ({which}). Log: user\\logs\\last_run.log")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
