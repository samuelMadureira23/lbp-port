"""Relatar problema (T-668): pacote de diagnóstico .zip na Área de Trabalho + página "New issue" do GitHub preenchida.

Por quê: as issues chegavam com 2 prints e sem log (#1, #4), e o "Copiar detalhes" do PREPARAR mandava só o fim cru do
log (11 mil avisos, sem a linha do erro: T-660, absorvida aqui).

O que entra no pacote (lista FECHADA, nada fora dela):
  resumo.txt          versão do kit, motor, Windows/CPU/RAM/GPU/driver, disco livre, Defender e o sim/não dos arquivos-chave
  launcher.json       o estado do launcher (user/launcher.json), com caminhos anonimizados e sem IPs
  logs/<nome>         só os logs de LOG_NAMES (user/logs), anonimizados; o grande é cortado (começo + erros + fim)
Nunca entra arquivo do jogo, EBOOT/ELF, .psarc, chave, save ou firmware: o pacote é montado só a partir de texto lido de
nomes fixos, e o teste (test_diag.py) confere a lista de nomes do .zip.

Nada sai da máquina sozinho (AGENTS §7): o launcher só grava o .zip e abre a página do GitHub no navegador; o usuário vê,
anexa e envia ele mesmo.

Anonimização: pasta do port -> <PASTA_DO_PORT>, pasta do jogo/update -> <PASTA_DO_JOGO>/<PASTA_DO_UPDATE>, pasta do
usuário e nome de login -> <USUARIO>, nome do PC -> <PC>, IPv4 -> <IP1:lan> (o mesmo IP vira sempre o mesmo número;
127.0.0.1 e 0.0.0.0 ficam).
"""
import datetime
import ipaddress
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import urllib.parse
import zipfile
from pathlib import Path

import core

# --------------------------------------------------------------------------------------------- log inteiro do PREPARAR
PREP_LOG = "preparar.log"            # user/logs: o PREPARAR inteiro (o log do Avançado guarda só as últimas 3000 linhas)
PREP_LOG_PREV = "preparar.prev.log"
LOG_NAMES = (PREP_LOG, PREP_LOG_PREV, "last_run.log", "last_run.prev.log", "shaders.log", "shaders_ferramenta.log",
             "online.log", "online.prev.log", "preparo_tempos.txt", "launcher_exe.log")
LOG_MAX = 8 << 20                    # por log dentro do pacote (texto); maior que isso: começo + linhas de erro + fim
HEAD_KEEP, TAIL_KEEP = 256 << 10, 4 << 20


class PrepLog:
    """Grava todas as linhas do PREPARAR em user/logs/preparar.log (o anterior vira preparar.prev.log).
    Thread-safe: o PREPARAR roda numa thread e os programas em outra (T-568)."""

    def __init__(self, folder):
        self.path = Path(folder) / PREP_LOG
        self._lock = threading.Lock()
        self._f = None
        try:
            core.guard_real_user_write(self.path)                 # T-921: teste nao gira o preparar.log de verdade
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.is_file():
                os.replace(self.path, self.path.with_name(PREP_LOG_PREV))
            self._f = open(self.path, "w", encoding="utf-8", errors="replace", newline="\n")
            self._f.write(f"=== PREPARAR {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ===\n")
        except OSError:
            self._f = None                   # sem disco/permissão: o PREPARAR segue sem o arquivo

    def write(self, text):
        with self._lock:
            if self._f is None:
                return
            try:
                self._f.write(str(text).rstrip("\n") + "\n")
            except (OSError, ValueError):
                self._f = None

    def close(self):
        with self._lock:
            if self._f is not None:
                try:
                    self._f.close()
                except OSError:
                    pass
                self._f = None


# ----------------------------------------------------------------------------------------------- linhas de erro
_ERR_RE = re.compile(
    r"FAILED:|\bfatal error\b|\berror\s*(?:[A-Z]{1,4}\d{2,5}\b|:)|\bLNK\d{4}\b|\bout of memory\b|\bbad_alloc\b|"
    r"ninja: build stopped|ninja: error|No space left|not enough space|n[ãa]o h[áa] espa[çc]o|Traceback \(most recent|"
    r"(?-i:\bERRO\b)|c[óo]digo -?\d+\)|exit code -?[1-9]|\bAccess is denied|Acesso negado|cannot open (?:file|output)", re.I)
_NOT_ERR_RE = re.compile(r"-Werror|\b0 error|\berror(?:s)? generated\b.*\b0\b|warning:", re.I)
# filtro barato e sensível a maiúsculas para o arquivo inteiro (o _ERR_RE com re.I leva 13 s em 64 MB; este, 0,9 s); a
# linha candidata ainda passa pelo _ERR_RE
_PRE_RE = re.compile(r"AILED:|rror|RROR|LNK\d|emory|EMORY|bad_alloc|inja:|pace|spa[çc]o|raceback|ERRO|[óo]digo|xit code|"
                     r"enied|egado|annot open")
FAILED_AFTER = 4                     # depois de 'FAILED:' vem o comando e as linhas do compilador: guarda algumas


def error_lines(lines, limit=80, width=400):
    """As linhas que dizem o erro (FAILED:, error:, LNK, out of memory...), com as que vêm logo depois de um FAILED:.
    Sem repetir; no máximo `limit` linhas de até `width` caracteres. lines = lista ou texto."""
    if isinstance(lines, str):
        lines = lines.splitlines()
    out, seen, after = [], set(), 0
    for ln in lines:
        s = ln.rstrip()
        noise = bool(_NOT_ERR_RE.search(s))
        hit = bool(_ERR_RE.search(s)) and not noise
        if hit or (after > 0 and not noise):
            key = s.strip()
            if key and key not in seen:
                seen.add(key)
                out.append(s[:width])
                if len(out) >= limit:
                    break
            after = FAILED_AFTER if "FAILED:" in s else max(0, after - 1)
    return out


def tail_lines(path, n=40, max_bytes=1 << 20):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    return data.splitlines()[-n:]


def file_error_lines(path, limit=80):
    """error_lines de um arquivo inteiro, em blocos de 16 MB: o regex roda sobre o bloco (não linha a linha), e só as
    linhas com acerto (mais as que vêm depois de um FAILED:) passam pelo error_lines. 174 MB: ~51 s linha a linha."""
    picked = []
    try:
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            rest = ""
            while True:
                data = f.read(16 << 20)
                buf = rest + data
                if not buf:
                    break
                cut = buf.rfind("\n") + 1 if data else len(buf)
                block, rest = buf[:cut], buf[cut:]
                last_end = -1
                for m in _PRE_RE.finditer(block):
                    a = block.rfind("\n", 0, m.start()) + 1
                    if a <= last_end:
                        continue                                # outra ocorrência na mesma linha (ou no contexto)
                    e = block.find("\n", a)
                    e = len(block) if e < 0 else e
                    line = block[a:e]
                    last_end = e
                    if not _ERR_RE.search(line):
                        continue
                    b = e + 1
                    if "FAILED:" in line:                       # o comando e as linhas do compilador vêm logo depois
                        for _ in range(FAILED_AFTER):
                            nb = block.find("\n", b)
                            b = len(block) if nb < 0 else nb + 1
                        last_end = b - 1
                    picked.extend(block[a:b].splitlines())
                if len(picked) > limit * 8 or not data:
                    break
    except OSError:
        return []
    return error_lines(picked, limit)


def copy_details(msg, details, prep_log, widget_tail, anon=None):
    """Texto do 'Copiar detalhes' do PREPARAR: a frase, o detalhe, as LINHAS DE ERRO do log inteiro e só então o fim."""
    anon = anon or (lambda s: s)
    errs = file_error_lines(prep_log) if prep_log and Path(prep_log).is_file() else error_lines(widget_tail)
    parts = [msg, (details or "").strip()]
    if errs:
        parts += ["--- linhas de erro / error lines ---"] + errs
    else:
        parts += ["--- nenhuma linha de erro achada no log / no error line found ---"]
    tail = widget_tail if isinstance(widget_tail, list) else str(widget_tail or "").splitlines()
    parts += ["--- fim do log / log tail ---"] + [l for l in tail[-25:]]
    return anon("\n".join(p for p in parts if p is not None))


# ------------------------------------------------------------------------------------------------ anonimização
class Anon:
    """Troca caminhos e nomes pessoais por marcadores. Mesma instância = mesma numeração dos IPs no pacote todo."""

    def __init__(self, root=None, state=None, home=None, user=None, pc=None, secrets=None):
        state = state or {}
        home = home if home is not None else os.path.expanduser("~")
        user = user if user is not None else (os.environ.get("USERNAME") or Path(home).name)
        pc = pc if pc is not None else (os.environ.get("COMPUTERNAME") or platform.node())
        pairs = []
        for p, tag in ((state.get("update_dir"), "<PASTA_DO_UPDATE>"), (state.get("game_dir"), "<PASTA_DO_JOGO>"),
                       (root, "<PASTA_DO_PORT>"), (home, r"C:\Users\<USUARIO>")):
            if p and len(str(p)) >= 4:
                pairs.append((str(p).rstrip("\\/"), tag))
        pairs.sort(key=lambda x: -len(x[0]))        # o mais longo primeiro: a pasta do jogo dentro do port fica a do jogo
        self._paths = []
        for p, tag in pairs:
            alts = {p, p.replace("\\", "/"), p.replace("/", "\\"), p.replace("\\", "\\\\")}
            rx = re.compile("|".join(re.escape(a) for a in sorted(alts, key=len, reverse=True)), re.I)
            self._paths.append((rx, tag.replace("\\", "/") if "/" in p and "\\" not in p else tag))
        self._words = []
        for w, tag in ((user, "<USUARIO>"), (pc, "<PC>")):
            if w and len(w) >= 3:
                self._words.append((re.compile(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])", re.I), tag))
        for w, tag in (secrets or {}).items():            # T-182: apelido (= nome da sala) e apelido do amigo
            if w and len(w) >= 3:
                self._words.append((re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(w) + r"(?![A-Za-z0-9_-])", re.I), tag))
        self._ips = {}

    # T-182: variaveis do online (apelido/ID online, sala) e ticket/chave/token: o VALOR vira marcador onde quer que apareca
    _VAR_RE = re.compile(r"(?i)(?<![A-Za-z0-9_])(PS3_NP_ONLINE_ID|PS3_ONLINE_JOIN|PORT_SALAS?|PORT_LBP_HOST)"
                         r"(\s*[=:]\s*)[^\s,;\"']+")
    _SECRET_RE = re.compile(r"(?i)(?<![A-Za-z0-9_])(ticket|chave|key|token|secret|senha|password|npsso|authorization|"
                            r"idps|psid|rap|rif)(\s*[=:]\s*)[^\s,;\"']+")

    # T-182: PS3_NET_DUMP grava os primeiros bytes de cada pacote em hexa (sysNet.c trace_dump: "[sys_net]   <hex>[...]").
    # Pode levar apelido, sala e ticket em claro: a linha inteira sai do pacote.
    _DUMP_RE = re.compile(r"(?m)^(\[sys_net\])[ \t]+(?:[0-9a-fA-F]{2}){8,}(?:\.\.\.)?[ \t]*$")

    _IP_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
    KEEP_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}

    def _ip(self, m):
        s = m.group(1)
        try:
            a = ipaddress.IPv4Address(s)
        except ValueError:
            return s                                 # número de versão como 1.2.3.4000: não é IP
        if s in self.KEEP_IPS:
            return s
        if s not in self._ips:
            kind = "radmin" if s.startswith("26.") else ("lan" if a.is_private else ("loop" if a.is_loopback else "net"))
            self._ips[s] = f"<IP{len(self._ips) + 1}:{kind}>"
        return self._ips[s]

    def __call__(self, text):
        if not text:
            return text
        for rx, tag in self._paths:
            text = rx.sub(lambda m, tag=tag: tag, text)
        text = self._DUMP_RE.sub(lambda m: m.group(1) + "   <DUMP_DE_PACOTE_REMOVIDO>", text)
        text = self._VAR_RE.sub(lambda m: m.group(1) + m.group(2) + "<MARCADOR>", text)
        text = self._SECRET_RE.sub(lambda m: m.group(1) + m.group(2) + "<SEGREDO>", text)
        for rx, tag in self._words:
            text = rx.sub(tag, text)
        return self._IP_RE.sub(self._ip, text)


def secrets_from(vals):
    """T-182: {apelido: marcador} do port_settings.ini ([online] nick = apelido e nome da sala; join = apelido do amigo)."""
    out = {}
    for key, tag in ((("online", "nick"), "<APELIDO>"), (("online", "join"), "<APELIDO_AMIGO>")):
        v = str((vals or {}).get(key, "") or "").strip()
        if len(v) >= 3:
            out[v] = tag
    return out


def anon_state(state, anon):
    """user/launcher.json para o pacote: IPs viram marcador, caminhos passam pela anonimização."""
    out = {}
    for k, v in (state or {}).items():
        if k in ("meu_ip", "amigo_ip") and v:
            out[k] = "<IP>"
        elif isinstance(v, str):
            out[k] = anon(v)
        elif isinstance(v, (dict, list)):
            out[k] = json.loads(anon(json.dumps(v, ensure_ascii=False)))
        else:
            out[k] = v
    return out


# ------------------------------------------------------------------------------------------------ informações do PC
def _reg(path, name, hive=None):
    try:
        import winreg
        with winreg.OpenKey(hive or winreg.HKEY_LOCAL_MACHINE, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except (OSError, ImportError):
        return None


def windows_version():
    if os.name != "nt":
        return platform.platform()
    cv = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    name, disp, build, ubr = (_reg(cv, n) for n in ("ProductName", "DisplayVersion", "CurrentBuildNumber", "UBR"))
    if build and str(build).isdigit() and int(build) >= 22000 and name:
        name = name.replace("Windows 10", "Windows 11")           # o registro ainda diz 10 no Windows 11
    return " ".join(str(x) for x in (name or "Windows", disp or "", f"(build {build}.{ubr})" if build else "") if x).strip()


def cpu_info():
    name = _reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or platform.processor()
    return f"{str(name).strip()} ({os.cpu_count()} threads)"


def ram_gb():
    if os.name != "nt":
        return None
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return round(m.ullTotalPhys / 2**30, 1), round(m.ullAvailPhys / 2**30, 1), round(m.ullTotalPageFile / 2**30, 1)


GPU_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def gpus():
    """[(nome, driver, data)] pelas chaves da classe de vídeo (lidas sem admin)."""
    out = []
    if os.name != "nt":
        return out
    for i in range(16):
        sub = f"{GPU_CLASS}\\{i:04d}"
        desc = _reg(sub, "DriverDesc")
        if desc is None:
            if i > 4:
                break
            continue
        if "Basic Display" in str(desc) or "Remote" in str(desc) or "Parsec" in str(desc) or "Virtual" in str(desc):
            continue
        out.append((str(desc), str(_reg(sub, "DriverVersion") or "?"), str(_reg(sub, "DriverDate") or "?")))
    return out


def nvidia_version(driver):
    """'32.0.15.6636' -> '566.36' (a versão que a NVIDIA mostra); outro formato volta igual."""
    p = str(driver).split(".")
    if len(p) == 4 and len(p[3]) == 4 and p[2][-1:].isdigit():
        return f"{p[2][-1]}{p[3][:2]}.{p[3][2:]}"
    return driver


def disk_free_gb(path):
    try:
        u = shutil.disk_usage(str(path))
        return round(u.free / 2**30, 1), round(u.total / 2**30, 1)
    except OSError:
        return None


PORT_WORDS = ("littlebigplanet", "lbp", "npua80472", "launcher", "ps3recomp")


def defender(run=None, timeout=20, keep=()):
    """Estado do Windows Defender e as detecções dos últimos 30 dias (sem admin; se não der, diz por quê).
    PRIVACIDADE: só entram as detecções em arquivos do port (pastas em `keep` ou nomes de PORT_WORDS); as outras do PC
    (outros programas, cache do navegador) viram só uma contagem."""
    if os.name != "nt" and run is None:
        return ["Defender: (não é Windows)"]
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                                             errors="replace", **core.HIDDEN_CMD))
    ps = ("$ErrorActionPreference='Stop'; try { $s = Get-MpComputerStatus; "
          "'status: antivirus=' + $s.AntivirusEnabled + ' realtime=' + $s.RealTimeProtectionEnabled + "
          "' signatures=' + $s.AntivirusSignatureLastUpdated.ToString('yyyy-MM-dd') } catch { 'status: ? ' + $_.Exception.Message }; "
          "try { $n = @{}; Get-MpThreat | ForEach-Object { $n[[string]$_.ThreatID] = $_.ThreatName }; "
          "Get-MpThreatDetection | Where-Object { $_.InitialDetectionTime -gt (Get-Date).AddDays(-30) } | "
          "Sort-Object InitialDetectionTime -Descending | Select-Object -First 15 | ForEach-Object { "
          "'detection: ' + $_.InitialDetectionTime.ToString('yyyy-MM-dd HH:mm') + ' | ' + $n[[string]$_.ThreatID] + "
          "' | action_ok=' + $_.ActionSuccess + ' | ' + (($_.Resources | Select-Object -First 3) -join ' ; ') } } "
          "catch { 'detections: ? ' + $_.Exception.Message }")
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps])
        lines = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
    except (OSError, subprocess.SubprocessError) as e:
        return [f"Defender: ? ({type(e).__name__})"]
    keys = [str(k).lower().rstrip("\\/") for k in keep if k] + list(PORT_WORDS)
    det = [l for l in lines if l.startswith("detection:")]
    mine = [l for l in det if any(k in l.lower() or k.replace("\\", "/") in l.lower() for k in keys)]
    lines = [l for l in lines if not l.startswith("detection:")] + mine
    if len(det) > len(mine):
        lines.append(f"detections outside the port folders (30 days): {len(det) - len(mine)} (not listed)")
    if not det and not any(l.startswith("detections: ?") for l in lines):
        lines.append("detections (30 days): none")
    return ["Defender " + l[:400] for l in lines[:20]]


# ------------------------------------------------------------------------------------------------ arquivos-chave
def key_files(root, state):
    """[(o que, sim/não)] dos arquivos que decidem se o PREPARAR/JOGAR funciona (só existência, nunca o conteúdo)."""
    root = Path(root)
    st = state or {}

    def isdir(p):
        return bool(p) and Path(p).is_dir()
    out = [("game folder exists (game_dir)", isdir(st.get("game_dir"))),
           ("update folder exists (update_dir)", isdir(st.get("update_dir"))),
           ("ELF 1.12 (work/eboot/" + core.ELF112_DEST.name + ")", (root / "work" / "eboot" / core.ELF112_DEST.name).is_file()),
           ("ELF 1.00 (work/eboot/" + core.ELF_DEST.name + ")", (root / "work" / "eboot" / core.ELF_DEST.name).is_file())]
    for d in core.BUILD112_DIRS + core.BUILD100_DIRS:
        e = core.game_exe(root / d)
        if e is None and not (root / d).is_dir():
            continue
        stamp = root / d / core.STAMP_NAME
        out.append((f"exe in {d}", bool(e)))
        if e:
            try:
                same = stamp.read_text(encoding="utf-8").strip() == core.engine_id()
                out.append((f"engine stamp in {d} matches this kit", same))
            except OSError:
                out.append((f"engine stamp in {d} ({core.STAMP_NAME})", False))
    out.append(("kit sources (src/)", (root / "src").is_dir()))
    out.append(("rebuild pending (montagem_pendente)", bool(st.get("montagem_pendente"))))
    return out


# ------------------------------------------------------------------------------------------------ pacote
def system_lines(root, run=None, state=None):
    lines = [f"Windows: {windows_version()}", f"CPU: {cpu_info()}"]
    r = ram_gb()
    lines.append(f"RAM: {r[0]} GB (free {r[1]} GB, commit limit {r[2]} GB)" if r else "RAM: ?")
    g = gpus()
    for name, drv, date in g or [("?", "?", "?")]:
        nv = f" (NVIDIA {nvidia_version(drv)})" if "NVIDIA" in name.upper() else ""
        lines.append(f"GPU: {name} | driver {drv}{nv} | {date}")
    d = disk_free_gb(root)
    lines.append(f"Disk free (port drive): {d[0]} GB of {d[1]} GB" if d else "Disk free: ?")
    st = state or {}
    lines += defender(run, keep=(str(root), st.get("game_dir"), st.get("update_dir")))
    return lines


def summary(root, state, version, engine, sys_lines, problem=""):
    yes = lambda b: "yes" if b else "NO"
    out = ["LittleBigPlanet PC port — diagnostic report (T-668)",
           f"Created: {datetime.datetime.now():%Y-%m-%d %H:%M}",
           f"Kit version: {version}", f"Engine: {engine}",
           f"Launcher language: {state.get('idioma_launcher', '?')}", ""]
    if problem:
        out += ["Problem shown in the launcher:", problem, ""]
    nivel, imp = core.impressao(root)                   # T-253: o que decide o online (lift e nativos de SPU)
    out += ["== Build fingerprint ==", f"{nivel}: " + imp[0]] + imp[1:] + [""] if nivel else ["== Build fingerprint ==", "(not built yet)", ""]
    out += ["== PC =="] + sys_lines + ["", "== Key files =="]
    out += [f"{yes(v):3}  {k}" for k, v in key_files(root, state)]
    return out


def _read_capped(path, cap=LOG_MAX, scan=True):
    """Texto do log; grande demais -> começo + linhas de erro + fim (o pacote fica pequeno e a causa não se perde)."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        if size <= cap:
            return f.read().decode("utf-8", "replace")
        head = f.read(HEAD_KEEP).decode("utf-8", "replace")
        f.seek(size - TAIL_KEEP)
        tail = f.read().decode("utf-8", "replace")
    errs = file_error_lines(path, 300) if scan else ["(not scanned: only the PREPARE logs are)"]
    return (head + f"\n\n=== [{size >> 20} MB: middle cut by the report; error lines from the whole file below] ===\n"
            + "\n".join(errs) + "\n=== [last 4 MB] ===\n" + tail)


def bundle_name(now=None):
    return f"LBP_report_{(now or datetime.datetime.now()):%Y%m%d_%H%M%S}.zip"


def build_bundle(root=None, state=None, dest=None, problem="", run=None, version=None):
    """Grava o pacote .zip em dest (padrão: Área de Trabalho). Devolve (caminho do zip, linhas do resumo anonimizadas)."""
    root = Path(root or core.ROOT)
    state = dict(state if state is not None else core.load_state())
    dest = Path(dest or core.desktop_dir())
    if version is None:
        import updater
        version = updater.installed_version()
    try:
        vals = core.load_settings()
    except Exception:                                   # sem ini legivel: so os marcadores gerais
        vals = {}
    anon = Anon(root, state, secrets=secrets_from(vals))
    sys_l = system_lines(root, run, state)
    summ = [anon(l) for l in summary(root, state, version, core.engine_id(), sys_l, anon(problem or ""))]
    logs = core.logs_dir(root)
    dest.mkdir(parents=True, exist_ok=True)
    zp = dest / bundle_name()
    tmp = zp.with_suffix(".tmp")
    included = []
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for n in LOG_NAMES:
            p = logs / n
            if p.is_file():
                try:
                    z.writestr("logs/" + n, anon(_read_capped(p, scan=n.startswith("preparar"))))
                    included.append(n)
                except OSError:
                    pass
        summ += ["", "== Logs in this report ==", ", ".join(included) or "(none: the launcher has not written logs yet)"]
        z.writestr("resumo.txt", "\n".join(summ) + "\n")
        z.writestr("launcher.json", json.dumps(anon_state(state, anon), ensure_ascii=False, indent=1))
    os.replace(tmp, zp)
    return zp, summ


# ------------------------------------------------------------------------------------------------ GitHub
URL_MAX = 7000                       # o GitHub corta URL longa; o resto vai no .zip


def issue_url(repo, summ, problem="", version="", title=None):
    """Página 'New issue' com o formulário bug.yml preenchido (cada campo pelo id do .github/ISSUE_TEMPLATE/bug.yml)."""
    get = lambda pre: next((l.split(":", 1)[1].strip() for l in summ if l.startswith(pre)), "")
    gpu = get("GPU:")
    cpu, ram = get("CPU:"), get("RAM:").split(" (")[0]
    fields = {
        "template": "bug.yml",
        "title": title or ("[v%s] %s" % (version, (problem or "Problem report").splitlines()[0][:80])),
        "version": "1.12 update" if any(l.startswith("yes  ELF 1.12") for l in summ) else "1.00 disc",
        "build": f"kit v{version}",
        "gpu": gpu, "cpu": f"{cpu}, {ram}", "os": get("Windows:"),
        "actual": (problem or "") + "\n\n(Diagnostic report attached: LBP_report_*.zip)",
        "log": "Attached in the LBP_report_*.zip (drag the file here).\n\n" + "\n".join(summ),
    }
    url = f"https://github.com/{repo}/issues/new?" + urllib.parse.urlencode(fields, quote_via=urllib.parse.quote)
    if len(url) > URL_MAX:                       # resumo longo: o campo 'log' só pede o anexo
        fields["log"] = "Attached in the LBP_report_*.zip (drag the file here)."
        url = f"https://github.com/{repo}/issues/new?" + urllib.parse.urlencode(fields, quote_via=urllib.parse.quote)
    return url


# ------------------------------------------------------------------------------------------------ textos (i18n)
EN_DIAG = {
    "Relatar problema": "Report a problem",
    "Montando o pacote de diagnóstico...": "Building the diagnostic report...",
    "Pacote de diagnóstico pronto": "Diagnostic report ready",
    "Criei este arquivo na sua Área de Trabalho:": "I created this file on your Desktop:",
    "Ele tem só: a versão do kit, o seu PC (Windows, processador, memória, placa de vídeo, espaço livre, antivírus), "
    "o que existe ou falta nas pastas do port e os logs do launcher e do jogo. Seu nome de usuário, o nome do PC, as "
    "pastas, os IPs, o apelido e a sala do online e qualquer ticket ou chave foram trocados por marcadores. Nenhum arquivo do jogo vai junto.":
        "It only has: the kit version, your PC (Windows, processor, memory, graphics card, free space, antivirus), what "
        "exists or is missing in the port folders, and the launcher and game logs. Your user name, PC name, folders, "
        "IP addresses, online nickname and room, and any ticket or key were replaced with placeholders. No game file is included.",
    "Nada foi enviado. Para pedir ajuda: clique em Abrir o GitHub, confira o texto, ARRASTE o arquivo .zip para a "
    "página e clique em Submit.":
        "Nothing was sent. To ask for help: click Open GitHub, check the text, DRAG the .zip file onto the page and click "
        "Submit.",
    "Nada foi enviado. Para pedir ajuda, mande este arquivo .zip a quem lhe passou o port.":
        "Nothing was sent. To ask for help, send this .zip file to whoever gave you the port.",
    "Abrir o GitHub": "Open GitHub", "Mostrar o arquivo": "Show the file", "Fechar": "Close",
    "Não consegui montar o pacote: {motivo}": "Could not build the report: {motivo}",
}
