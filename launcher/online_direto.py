"""Entrar na sala escolhida no F2 do jogo (T-160, lbp-online 02/12): o mesmo que o JOGAR ONLINE do launcher, sem dialogo.

O jogo (ps3recomp libs/network/lbp_salas.c) grava em port_settings.ini [online] host_ip (o IP de onde veio o beacon
da sala), join (o nome da sala = apelido do anfitriao, com a grafia dele; vazio = descobrir) e nick, roda
    python launcher\\online_direto.py --espera-pid <pid do jogo>
e se fecha. Aqui: espera o jogo sair, cria/confere a conta no Refresh do anfitriao (online.lbp_register), pega a grafia
real do apelido (online.lbp_apelido_real), monta o ambiente (online.lbp_env) e abre o jogo como o JOGAR ONLINE
(core.launch_game com extra_env, tag launcher-online). O LBP joga no psnr/Refresh do anfitriao, que entram no boot:
por isso reabrir. Depois de abrir, limpa o 'join' do ini (o proximo Jogar nao puxa para a sala de novo).
Uso a mao: python launcher\\online_direto.py [--espera-pid N] [--pause-on-error]
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import online  # noqa: E402


def show_progress(n, m):
    print(f"\rCompilando shaders... {n}/{m}", end="" if n < m else "\n", flush=True)


def espera_sair(pid, limite_s=90):
    """Espera o jogo antigo fechar (um jogo D3D12 leva ate ~35 s para sumir)."""
    if not pid:
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32
    except (AttributeError, OSError):
        return True
    t0 = time.monotonic()
    while time.monotonic() - t0 < limite_s:
        h = k.OpenProcess(0x1000, False, int(pid))
        if not h:
            return True
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        if not ok or code.value != 259:
            return True
        time.sleep(0.5)
    return False


def meu_apelido(vals, join):
    """CRITICA_T43: o apelido do amigo nunca igual ao do anfitriao (cairiam na mesma conta do Refresh) nem generico do
    Windows (User, Admin...): core.auto_nick troca por Jogador#### (fixo deste PC). core antigo: o [online] nick cru."""
    f = getattr(core, "auto_nick", None)
    if f is None:
        return str(vals.get(("online", "nick"), "") or "").strip()
    try:
        return f(vals, evitar=[join] if join else ())
    except TypeError:                            # core sem 'evitar' (antes do kit4)
        return f(vals)


def escolhe_anfitriao(ip, nick, join, jogadores=online.lbp_jogadores):
    """A grafia do anfitriao: a do beacon; sem ela (Entrar por IP), o unico outro jogador no Refresh dele."""
    if join:
        return online.lbp_apelido_real(ip, join)
    outros = [n for n in jogadores(ip) if n.lower() != nick.lower()]
    if len(outros) == 1:
        return outros[0]
    raise ValueError("Não sei em quem entrar nesse IP ({n} jogadores no servidor): use Procurar salas no F2."
                     .format(n=len(outros)))


def main(argv, launch=core.launch_game):
    pid = 0
    if "--espera-pid" in argv:
        try:
            pid = int(argv[argv.index("--espera-pid") + 1])
        except (IndexError, ValueError):
            pid = 0
    print("Entrando na sala escolhida no jogo...")
    if not espera_sair(pid):
        print("O jogo anterior não fechou: feche-o e use JOGAR ONLINE no launcher.")
        return falha(argv)
    vals = core.load_settings()
    ip = str(vals.get(online.LBP_HOST_KEY, "") or "").strip()
    join = str(vals.get(("online", "join"), "") or "").strip()
    nick = meu_apelido(vals, join)
    print(f"Sala: {join or '(pelo IP)'} em {ip}; eu: {nick}")
    try:
        online.lbp_register(ip, nick, lembrar=core.USER_DIR / "online_contas.txt")
        real = escolhe_anfitriao(ip, nick, join)
        env = online.lbp_env(ip, nick, entrar_no_jogo_de=real)
        env["LBP_JOIN_FRIEND"] = real
    except ValueError as e:
        print("Não deu para entrar:", online.texto_erro(e))
        return falha(argv)
    state = core.load_state()
    if core.fix_moved_paths(state, core.ROOT) | core.portable_setup(state, core.ROOT) | core.mount_game_iso(state):
        core.save_state(state)
    why = core.direct_play_problem(core.ROOT, state)
    if why:
        print(f"A preparação do jogo não vale mais ({why}): abra o launcher e clique em PREPARAR O JOGO.")
        return falha(argv)
    try:
        _p, which, _tag = launch(state["game_dir"], vals, None, extra_env=env, tag="launcher-online",
                                 progress=show_progress, state=state)
    except Exception as e:                       # mesma regra do jogar_direto: a frase e a pausa
        print(f"Não deu para abrir: {e}")
        return falha(argv)
    v = core.load_settings()                     # so o join: host_ip e nick ficam para o JOGAR ONLINE
    v[("online", "join")] = ""
    core.save_settings(v)
    print(f"Jogo aberto ({which}) entrando na sala de {real}. Log: user\\logs\\last_run.log")
    return 0


def falha(argv):
    if "--pause-on-error" in argv or "--espera-pid" in argv:   # aberto pelo jogo: a janela nao some antes de ler
        input("Aperte Enter para fechar.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
