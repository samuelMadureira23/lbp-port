"""T-570: os shaders ficam prontos enquanto os programas baixam e o jogo e montado.

O PSASBR-shaders.exe e o caminho --precompile-shaders / --shader-source-id do PSASBR.exe sozinho (mesma biblioteca do
runtime, sem o codigo recompilado do jogo; allstars-ps3 shader_tool.cpp). Ele vem pronto no kit (kit\\shaders\\) e so
precisa do ELF 1.12 decriptado e dos .psarc do disco/update do usuario, que existem desde a etapa da 1.12 -- muito antes
de o PSASBR.exe ser compilado. Ele grava no MESMO shadercache que o Jogar usa (build-v112\\shadercache) e diz a mesma
identidade (tradutor incluso); com codigo 0 o launcher grava o ready-<tradutor>.txt (core.write_ready), e o primeiro
Jogar acha o cache pronto (core.shader_cache_ready). Prova (T-570): shaders.pack 29365/29365 registros iguais aos do
PSASBR.exe, .pwr iguais; luta KZ4P com esse cache sem compilar nada.

Roda com prioridade IDLE (core.set_low_priority): usa a CPU parada do download e cede ao compilar do Montar. Se falhar,
o Jogar prepara como antes (reaproveitando o que ja ficou no cache).
"""
import hashlib
import json
import os
import re
import subprocess
import threading
from pathlib import Path

import core
import i18n
from i18n import t

TOOL_NAME = "PSASBR-shaders.exe"
LOG_NAME = "shaders_ferramenta.log"

# Textos desta etapa (em ingles direto aqui: o i18n.py tem outro dono agora; o teste de idioma importa o launcher, que
# importa este modulo, antes de conferir)
TEXTS = {
    "preparando os shaders ({n} de {m})": "preparing the shaders ({n} of {m})",
    "preparando os shaders": "preparing the shaders",
    "Preparando os shaders ao mesmo tempo (a ferramenta do kit; o jogo não precisa estar montado).":
        "Preparing the shaders at the same time (the kit's tool; the game does not need to be built yet).",
    "Shaders prontos ({s} s).": "Shaders ready ({s} s).",
    "Os shaders já estavam prontos.": "The shaders were already ready.",
    "Não deu para preparar os shaders agora ({motivo}); o Jogar prepara na 1ª vez.":
        "Could not prepare the shaders now ({motivo}); Play prepares them the first time.",
    "Terminando os shaders: {n} de {m}...": "Finishing the shaders: {n} of {m}...",
    "Ferramenta de shaders baixada da release e conferida.": "Shader tool downloaded from the release and checked.",
    "Não deu para baixar a ferramenta de shaders ({motivo}); o Jogar prepara na 1ª vez.":
        "Could not download the shader tool ({motivo}); Play prepares the shaders the first time.",
}
for _pt, _en in TEXTS.items():
    i18n.EN.setdefault(_pt, _en)


def pinned_sha(root=core.ROOT):
    """T-586: o SHA-256 da ferramenta desta versao (launcher/referencia.json, shader_tool_sha256), ou '' se nao ha."""
    try:
        ref = json.loads((Path(root) / "launcher" / "referencia.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    want = str(ref.get("shader_tool_sha256", "")).lower()
    return want if re.fullmatch(r"[0-9a-f]{64}", want) else ""


def _sha_ok(p, want):
    if not want:
        return True
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest() == want


def find_tool(root=core.ROOT):
    """O PSASBR-shaders.exe: o do kit (kit\\shaders\\, baixado da release e conferido pelo SHA desta versao) ou, no PC de
    desenvolvimento, o de um build 1.12."""
    root = Path(root)
    kit = root / "kit" / "shaders" / TOOL_NAME
    if kit.is_file() and _sha_ok(kit, pinned_sha(root)):     # um de outra versao (sobrou de um update) nao vale
        return kit
    for d in [root / b for b in core.BUILD112_DIRS]:
        p = d / TOOL_NAME
        if p.is_file():
            return p
    return None


def tool_url(root=core.ROOT, ver=None):
    """O anexo PSASBR-shaders.exe da release DESTA versao (vX.Y.Z do release.json) no repositorio do atualizador."""
    import updater
    root = Path(root)
    ver = ver or updater.installed_version(root / "launcher" / "release.json")
    repo, api = updater.repository(root), updater.api_base(root)
    web = updater.WEB if api == updater.GITHUB_API else api
    url = f"{web}/{repo}/releases/download/v{ver}/{TOOL_NAME}"
    if not updater._allowed_download(url, api, repo):
        raise ValueError(f"endereco fora do repositorio: {url}")
    return url


def fetch_tool(root=core.ROOT, opener=None):
    """T-586: a ferramenta nao vem no zip do kit (o atualizador recusa .exe dentro do kit). Baixa o anexo da release desta
    versao para kit\\shaders\\ e confere pelo shader_tool_sha256 do referencia.json: SHA diferente = apaga e nao usa.
    None sem nada a fazer (sem SHA fixado, ou PC de desenvolvimento com .git). Levanta OSError/ValueError se falhar."""
    import updater
    root = Path(root)
    want = pinned_sha(root)
    if not want or (root / ".git").exists():
        return None
    dest = root / "kit" / "shaders" / TOOL_NAME
    if dest.is_file() and _sha_ok(dest, want):
        return dest
    tmp = dest.with_name(TOOL_NAME + ".baixando")
    got = updater.download(tool_url(root), tmp, opener=opener or updater.urlopen, timeout=updater.DOWNLOAD_TIMEOUT)
    if str(got).lower() != want:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"{TOOL_NAME} baixado com SHA-256 {str(got)[:16]}..., esperado {want[:16]}...")
    os.replace(tmp, dest)
    return dest


_FETCH = {"thread": None}


def fetch_async(root=core.ROOT, log=None, opener=None):
    """Uma vez por launcher: baixa a ferramenta numa thread (1,2 MB). O Preparar chama start_if_possible a cada etapa;
    na proxima chamada depois de baixar ela liga. Falha = o Jogar prepara os shaders como antes."""
    if _FETCH["thread"] is not None:
        return _FETCH["thread"]
    log = log or (lambda s: None)

    def go():
        try:
            if fetch_tool(root, opener=opener):
                log(t("Ferramenta de shaders baixada da release e conferida."))
        except Exception as e:                          # nunca derruba o Preparar
            log(t("Não deu para baixar a ferramenta de shaders ({motivo}); o Jogar prepara na 1ª vez.")
                .format(motivo=f"{type(e).__name__}: {e}"))

    _FETCH["thread"] = th = threading.Thread(target=go, daemon=True, name="shaders-baixar")
    th.start()
    return th


def target_exe(root=core.ROOT):
    """O PSASBR.exe 1.12 que o Jogar vai abrir: o que ja existe ou, antes de montar, o do kit (build-v112). O cache e
    a pasta shadercache ao lado dele (core.shader_cache_dir)."""
    root = Path(root)
    for d in core.BUILD112_DIRS:
        exe = core.game_exe(root / d)
        if exe:
            return Path(exe)
    return root / "build-v112" / "PSASBR.exe"


def marker_ready(exe, identity):
    """ready-<tradutor>.txt com esta identidade (o mesmo teste do core.shader_cache_ready, sem precisar do exe)."""
    return bool(identity.get("translator")) and core._marker_matches(core.shader_ready_marker(exe, None, identity), identity)


class EarlyShaders:
    """Uma rodada da ferramenta numa thread. status() = texto curto para a tela; done = Event; ok/message no fim."""

    def __init__(self, tool, elf, exe, env, root=core.ROOT, popen=subprocess.Popen, run=subprocess.run, log=None):
        self.tool, self.elf, self.exe, self.env, self.root = Path(tool), str(elf), Path(exe), env, Path(root)
        self.popen, self.run, self.log = popen, run, (log or (lambda s: None))
        self.n = self.m = 0
        self.ok = None
        self.message = ""
        self.done = threading.Event()
        self.tier1 = threading.Event()                 # T-583: '[shc] tier1 done' = o que o jogo usa ja esta no cache
        self.identity = None
        self.proc = None

    def status(self):
        return t("preparando os shaders ({n} de {m})").format(n=self.n, m=self.m) if self.m else t("preparando os shaders")

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="shaders").start()
        return self

    def _finish(self, ok, message):
        self.ok, self.message = ok, message
        self.log(message)
        self.done.set()

    def _run(self):
        import time
        t0 = time.time()
        try:
            cache = core.shader_cache_dir(self.exe)
            cache.mkdir(parents=True, exist_ok=True)
            env = dict(self.env)
            env["RSX_SHADER_CACHE_DIR"] = str(cache)
            cmd = [str(self.tool), self.elf]
            identity = core.shader_source_identity(cmd, env, self.tool.parent, run=self.run)
            if not identity.get("translator"):          # sem id do tradutor o marcador seria do exe: o Jogar prepara
                return self._finish(False, t("Não deu para preparar os shaders agora ({motivo}); o Jogar prepara na 1ª vez.")
                                    .format(motivo="ferramenta sem id do tradutor"))
            if marker_ready(self.exe, identity):
                return self._finish(True, t("Os shaders já estavam prontos."))
            self.identity = identity
            core.set_background_flag(self.exe, False)   # T-583: sobra de um 'Jogar agora' antigo deixaria so 2 trabalhadores
            logs = core.logs_dir(self.root)
            logs.mkdir(parents=True, exist_ok=True)
            with open(logs / LOG_NAME, "w", encoding="utf-8", errors="replace") as lg:
                p = self.proc = self.popen([str(self.tool), core.SHC_FLAG, self.elf], cwd=str(self.tool.parent), env=env,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                           errors="replace", **core.HIDDEN_CMD)
                core.set_low_priority(p)                # IDLE: a CPU parada do download; cede ao compilar
                for line in p.stdout:
                    lg.write(line)
                    nm = core.parse_shc(line)
                    if nm:
                        self.n, self.m = nm
                    elif core._SHC_TIER1_RE.search(line):
                        self.tier1.set()
                rc = p.wait()
            if rc != 0:
                return self._finish(False, t("Não deu para preparar os shaders agora ({motivo}); o Jogar prepara na 1ª vez.")
                                    .format(motivo=f"codigo {rc}, {LOG_NAME}"))
            if core.shader_source_identity(cmd, env, self.tool.parent, run=self.run) != identity:
                return self._finish(False, t("Não deu para preparar os shaders agora ({motivo}); o Jogar prepara na 1ª vez.")
                                    .format(motivo="os arquivos do jogo mudaram"))
            core.write_ready(self.exe, identity, None)   # ready-<tradutor>.txt: o exe montado depois tem o mesmo tradutor
            self._finish(True, t("Shaders prontos ({s} s).").format(s=int(time.time() - t0)))
        except Exception as e:                          # nunca derruba o Preparar: o Jogar prepara como antes
            self._finish(False, t("Não deu para preparar os shaders agora ({motivo}); o Jogar prepara na 1ª vez.")
                         .format(motivo=f"{type(e).__name__}: {e}"))

    def hand_over(self, exe, hasher=core.sha256_file):
        """T-583: o tier1 saiu e o exe ja foi montado: grava tier1-<sha do exe> e o pid desta ferramenta no cache dele.
        O Jogar (core.launch_game) ve o tier1 pronto e o preparo rodando: abre o jogo na hora e nao lanca um 2o preparo;
        ao acabar, write_ready apaga o pid. True se passou; False (o Preparar espera o fim, como antes) se ainda nao deu:
        sem tier1, ja acabou, sem exe, ou o exe usa outra pasta de cache (o jogo nao acharia estes shaders)."""
        if not self.tier1.is_set() or self.done.is_set() or self.identity is None or not exe:
            return False
        exe = Path(exe)
        try:
            if not exe.is_file() or core.shader_cache_dir(exe) != core.shader_cache_dir(self.exe):
                return False
            core.write_tier1(exe, self.identity, hasher(exe))
            core._write_pid(exe, getattr(self.proc, "pid", None))
        except OSError:
            return False
        return True


def start_if_possible(game_dir, vals, state, root=core.ROOT, popen=subprocess.Popen, run=subprocess.run, log=None,
                      runtime_ok=None):
    """Liga a ferramenta se der: ELF 1.12 + update configurados, ferramenta no kit, pasta do jogo e o runtime C++ da
    Microsoft instalado (sem ele o exe nem abre: o Windows mostra 'VCRUNTIME140.dll nao foi encontrado'; T-569). None
    se nao: o Preparar tenta de novo a cada etapa, e o runtime e o 1o programa que ele instala."""
    upd = core.update_ready(state, root)
    tool = find_tool(root)
    if not tool:                                        # T-586: vem da release (anexo), nao do zip do kit
        fetch_async(root, log)
    if not (upd and tool and game_dir):
        return None
    if not (core.vcredist_ok() if runtime_ok is None else runtime_ok):
        return None
    elf = Path(root) / "work" / "eboot" / core.ELF112_DEST.name
    env_add, _tag = core.play_env(game_dir, vals, root=root, update_dir=upd)
    env = dict(os.environ)
    env.update(env_add)
    if log:
        log(t("Preparando os shaders ao mesmo tempo (a ferramenta do kit; o jogo não precisa estar montado)."))
    return EarlyShaders(tool, elf, target_exe(root), env, root, popen, run, log).start()
