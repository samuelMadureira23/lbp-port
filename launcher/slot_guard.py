"""Abre o jogo NA HORA e segura a vaga 'local' em paralelo; sai com o codigo do JOGO.
Uso: slot_guard.py <gpu.py> <nota> -- <jogo> [argumentos]   (chamado por core.slot_wrapped, dentro de um cmd)

Revisao do lbp-critico (30/11, #2249). Antes o cmd fazia 'acquire & jogo & release':
 - o release rodava mesmo sem ter pego a vaga e soltava a da 1a copia -> aqui so solta quem pegou, e se a trava ainda e a dele;
 - matar o acquire aos 20 s perdia a vaga -> aqui ele nunca espera na fila (--wait-min 0) e repete enquanto o jogo vive;
 - o codigo de saida era o do release -> aqui e o do jogo (falha da pre-compilacao nao vira sucesso).
O dono da vaga e o cmd (o gpu.py pula ancestrais python) e o pid do jogo vai registrado na trava. A 1a tentativa so vem
depois de START_S: um jogo que cai ao abrir devolve o codigo ao launcher (_died_at_start, 4 s) sem esperar a fila."""
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

NOWIN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
START_S, RETRY_S, GPU_TIMEOUT_S = 4.5, 3, 120     # o teto do gpu.py e so para processo travado de verdade


def lock_path(gpu):
    """A trava LOCAL da fila da maquina: o involucro do LBP aponta para a pasta do All-Stars (SHARED)."""
    gpu = Path(gpu)
    root = os.environ.get("PORTS_SHARED_ROOT")
    if not root:
        m = re.search(r'^SHARED\s*=.*?r"([^"]+)"', gpu.read_text(encoding="utf-8", errors="replace"), re.M)
        root = m.group(1) if m else gpu.parent.parent
    return Path(root) / "coord" / "locks" / "LOCAL.lock"


def alive(pid):
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return k.GetLastError() == 5                             # acesso negado = existe
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259


def stale(lock):
    """Trava velha (queda do PC, processos mortos): so o acquire a recolhe, entao vale tentar. Na duvida, tenta."""
    try:
        info = json.loads(lock.read_text(encoding="utf-8", errors="replace"))
        pids = [info["owner_pid"]] + [g.get("pid") for g in info.get("games") or []]
        return not any(alive(x) for x in pids if x)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


def claim_id(lock):
    """O que identifica a trava desta partida (quem e quando pegou); None se nao ha trava."""
    try:
        m = re.findall(r'"(?:claimed|owner_pid|owner_start)"\s*:\s*[^,}\n]+', lock.read_text(encoding="utf-8", errors="replace"))
        return tuple(m) or None
    except FileNotFoundError:                                    # so 'nao existe'; leitura que falha sobe e nao zera a vaga
        return None


class Slot(threading.Thread):
    def __init__(self, gpu, note, pid):
        super().__init__(daemon=True)
        self.gpu, self.note, self.pid, self.over, self.mine = gpu, note, pid, threading.Event(), None

    def call(self, *args):
        r = subprocess.run([sys.executable, self.gpu, *args], timeout=GPU_TIMEOUT_S, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **NOWIN)
        return r.returncode, r.stdout.decode("utf-8", "replace")

    def run(self):
        wait, first = START_S, True
        while not self.over.wait(wait):
            wait = RETRY_S
            try:
                lock = lock_path(self.gpu)
                if self.mine and claim_id(lock) == self.mine:
                    continue                                     # segue com a vaga
                self.mine = None
                if lock.exists() and not first and not stale(lock):
                    continue                                     # a outra copia (ou a anterior fechando) esta com ela
                first = False                                    # a 1a vez tenta sempre: o gpu.py recolhe trava velha
                rc, out = self.call("acquire", "local", "--note", self.note, "--minutes", "240", "--wait-min", "0",
                                    "--game-pid", str(self.pid))
                if rc == 0 and "LOCAL" in (x.strip() for x in out.splitlines()):
                    self.mine = claim_id(lock)
                    continue
                print("[slot_guard] vaga: codigo %s (%s); tento de novo" % (rc, out.strip()[-120:]), file=sys.stderr, flush=True)
            except Exception as e:
                print("[slot_guard] vaga: %s; tento de novo" % e, file=sys.stderr, flush=True)
            wait = 12                                            # fila recusando/quebrada: sem martelar o hub

    def finish(self):
        """Jogo fechou: espera um acquire em curso (matar no meio deixaria trava sem dono) e solta so o que e nosso."""
        self.over.set()
        self.join(GPU_TIMEOUT_S + 5)
        try:
            if self.mine and claim_id(lock_path(self.gpu)) == self.mine:
                self.call("release", "local", "--wait-game", "0")
        except Exception as e:
            print("[slot_guard] soltar: %s (cai sozinha quando o cmd acabar)" % e, file=sys.stderr, flush=True)


def main(argv):
    gpu, note, game = argv[1], argv[2], argv[argv.index("--") + 1:]
    p = subprocess.Popen(game)
    slot = None
    try:
        slot = Slot(gpu, note, p.pid)
        slot.start()
    except Exception as e:
        print("[slot_guard] %s; o jogo segue sem a vaga" % e, file=sys.stderr, flush=True)
    rc = p.wait()
    if slot:
        slot.finish()
    return rc


if __name__ == "__main__":
    code = main(sys.argv)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code - 2 ** 32 if code >= 2 ** 31 else code)        # 0xC0000005 chega inteiro (antes virava 1)
