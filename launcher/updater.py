"""Procurar atualizacoes pelo launcher (T-411; T-432: para qualquer pessoa, pelo GitHub Releases).

Modo publico (padrao):
  1. le a release mais nova de <api>/repos/<repositorio>/releases?per_page=10 (API publica do GitHub, sem login;
     pre-release vale, rascunho e tag -exp no canal Normal nao; se a lista falhar, /releases/latest);
  2. se a tag (vX.Y.Z) e mais nova que a versao instalada (launcher/release.json), pega o anexo
     LBPPort_kit_vX.Y.Z.zip e a lista SHA256SUMS.txt publicada na MESMA release;
  3. baixa o zip, confere o SHA-256 contra a lista e so entao extrai por cima desta pasta, tirando a pasta do topo;
     o zip inteiro e conferido antes de escrever qualquer arquivo: so as pastas do kit (PASTAS_OK) e os textos da raiz
     (RAIZ_OK); nada do jogo (TIPOS_PROIBIDOS) e nada fora da pasta;
  4. anota a versao em user\\atualizacoes_aplicadas.txt; o launcher reinicia sozinho.
O repositorio fica no port_settings.ini, [atualizacao] repositorio = dono/nome (padrao: launcher/release.json).

Modo de desenvolvimento (escondido, desligado por padrao): com [atualizacao] servidor = http://... no ini, usa o
servidor de pacotes de rede local antigo (<servidor>/pacotes.txt + <servidor>/pacotes/<nome>) da copia portatil.
So esse modo tem o envio do log ao vivo (logsend.py).
Nada sai deste PC: so baixa. Recusa caminhos que saiam da pasta (.., C:\\, \\\\).
"""
import configparser
import datetime
import email.utils
import errno
import hashlib
import io
import http.client
import json
import os
import re
import shutil
import stat
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

import core
import pathnorm

RELEASE_FILE = Path(__file__).resolve().parent / "release.json"
GITHUB_API = "https://api.github.com"
APPLIED_NAME = "atualizacoes_aplicadas.txt"
NAME_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.()+-]*\.zip")
REPO_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*")
TAG_OK = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-exp(\d*))?")   # T-656: 0.4.6-exp1 = pre-lancamento (menor que 0.4.6)
EXPERIMENTAL_FLAG = "experimental.on"     # launcher/experimental.on: so a presenca vale; sem ele o canal e sempre o normal
SUMS_NAME = "SHA256SUMS.txt"
# o que um pacote do kit pode escrever (T-432): o resto da pasta (user\, work\, build*\, o jogo) nunca e tocado
PASTAS_OK = {"launcher", "kit", "receita", "src"}          # T-241: exatamente o que o kit/montar_pacote.py leva (DIRS + src)
RAIZ_OK = {"LEIA-ME.txt", "COMO_JOGAR_ONLINE.txt", "README.md", "README_PT.md", "README_GITHUB_EN.md", "ORIGEM_KIT.txt", "CHANGELOG.md", "LICENSE", "CONTRIBUTING.md"}
# atalhos .exe da raiz: o pacote os leva, mas a atualizacao nao troca (podem estar abertos); vem na proxima instalacao
RAIZ_PULAR = {"LBP Launcher.exe", "Open Launcher.exe", "Abrir Launcher.exe"}
# nada do jogo nem binario do PS3 (mesma lista do kit/montar_pacote.py)
TIPOS_PROIBIDOS = {".elf", ".self", ".sprx", ".prx", ".bin", ".psarc", ".pkg", ".pup", ".rrc", ".rsxf", ".sfo", ".edat",
                   ".sdat", ".rap", ".rif", ".at3", ".at9", ".vag", ".bik", ".pam", ".dds", ".gtf", ".mp4", ".exe", ".dll",
                   ".pdb", ".obj", ".lib", ".gz", ".zip", ".7z", ".rar"}
MAX_ZIP = 200 << 20          # o kit tem ~10 MB; um anexo enorme nao e o kit


def release_info(path=RELEASE_FILE):
    """{'version': '0.3.0', 'repo': 'dono/nome', ...} do launcher/release.json (vazio se faltar)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _release_path(root):
    """release.json da pasta instalada (o que a atualizacao troca); o deste launcher se ela nao tiver um."""
    p = Path(root) / "launcher" / "release.json"
    return p if p.is_file() else RELEASE_FILE


def installed_version(path=RELEASE_FILE):
    return str(release_info(path).get("version", "0.0.0"))


class Ver(tuple):
    """Versao: tupla (maior, menor, patch) (igual a de antes, p.ex. == (0, 4, 5)) + .pre (None = publica; N = -expN).
    Ordem: 0.4.6-exp1 < 0.4.6-exp2 < 0.4.6 < 0.4.7-exp1."""
    pre = None

    def __new__(cls, nums, pre=None):
        o = tuple.__new__(cls, nums)
        o.pre = pre
        return o

    def _key(self):
        return (tuple(self), 1 if self.pre is None else 0, self.pre or 0)

    @staticmethod
    def _of(o):
        return o._key() if isinstance(o, Ver) else (tuple(o), 1, 0)

    def __eq__(self, o):
        return self._key() == self._of(o)

    def __ne__(self, o):
        return not self == o

    def __lt__(self, o):
        return self._key() < self._of(o)

    def __le__(self, o):
        return self._key() <= self._of(o)

    def __gt__(self, o):
        return self._key() > self._of(o)

    def __ge__(self, o):
        return self._key() >= self._of(o)

    __hash__ = tuple.__hash__


def parse_version(s):
    m = TAG_OK.fullmatch(str(s).strip())
    if not m:
        raise ValueError(f"versão estranha: {s!r}")
    return Ver([int(x) for x in m.groups()[:3]], None if m.group(4) is None else int(m.group(4) or 0))


def ver_str(v):
    """'0.4.6' ou '0.4.6-exp1' (sem o 'v')."""
    return ".".join(map(str, v)) + ("" if getattr(v, "pre", None) is None else f"-exp{v.pre or ''}")


def experimental_enabled(root=core.ROOT):
    """T-656: o canal Experimental so existe para quem tem launcher/experimental.on (so a presenca importa)."""
    return (Path(root) / "launcher" / EXPERIMENTAL_FLAG).is_file()


def _ini(root, ini):
    ini = Path(ini or Path(root) / "port_settings.ini")
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        if ini.is_file():
            cp.read(ini, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        pass                                        # ini quebrado: usa os padroes, nao mexe nele
    return cp


def channel(root=core.ROOT, ini=None):
    """'normal' (padrao) ou 'experimental'. Experimental so com o arquivo de ativacao E [atualizacao] canal = experimental."""
    if not experimental_enabled(root):
        return "normal"
    return "experimental" if _ini(root, ini).get("atualizacao", "canal", fallback="").strip().lower() == "experimental" else "normal"


def set_channel(value, root=core.ROOT, ini=None):
    """Grava [atualizacao] canal no ini local do usuario (sem apagar o resto). False se nao deu."""
    path = Path(ini or Path(root) / "port_settings.ini")
    cp = _ini(root, path)
    try:
        if not cp.has_section("atualizacao"):
            cp.add_section("atualizacao")
        cp.set("atualizacao", "canal", "experimental" if value == "experimental" else "normal")
        buf = io.StringIO()
        cp.write(buf)
        core.atomic_write(path, buf.getvalue())
    except (OSError, configparser.Error, UnicodeError):
        return False
    return True


def is_newer(new, cur, chan="normal"):
    """new > cur; e no canal Normal, quem esta numa versao experimental recebe a publica mais nova mesmo menor (volta ao normal)."""
    if chan != "experimental" and getattr(new, "pre", None) is not None:
        return False  # canal Normal nunca oferece versao experimental, mesmo se a resposta vier errada (codex #10454)
    return new > cur or (chan != "experimental" and getattr(cur, "pre", None) is not None and getattr(new, "pre", None) is None)


def lan_server(root=core.ROOT, ini=None):
    """Servidor de rede local do modo de desenvolvimento ([atualizacao] servidor), ou None (padrao)."""
    url = _ini(root, ini).get("atualizacao", "servidor", fallback="").strip()
    return url.rstrip("/") or None


def server(root=core.ROOT, ini=None):
    """Compatibilidade (logsend antigo): o servidor de rede local, ou None."""
    return lan_server(root, ini)


def repository(root=core.ROOT, ini=None, info=None):
    """dono/nome do repositorio no GitHub: [atualizacao] repositorio no ini, senao o do launcher/release.json."""
    if info is None:
        info = release_info(_release_path(root))
    repo = _ini(root, ini).get("atualizacao", "repositorio", fallback="").strip() or str(info.get("repo", "")).strip()
    if not REPO_OK.fullmatch(repo):
        raise ValueError(f"repositório de atualização inválido: {repo!r} (use dono/nome)")
    return repo


def has_repo(root=core.ROOT, ini=None, info=None):
    """T-182: o LBP so liga Procurar atualizacoes / Abrir o GitHub com um repositorio DO LBP configurado (release.json
    'repo' ou [atualizacao] repositorio). Vazio = False: o launcher esconde o recurso (nunca cai no repositorio do All-Stars)."""
    try:
        repository(root, ini, info)
        return True
    except ValueError:
        return False


def api_base(root=core.ROOT, ini=None):
    """[atualizacao] api (para testes com uma release falsa local); padrao: a API publica do GitHub."""
    return (_ini(root, ini).get("atualizacao", "api", fallback="").strip() or GITHUB_API).rstrip("/")


def applied_file(root=core.ROOT):
    return Path(root) / "user" / APPLIED_NAME


def applied(root=core.ROOT):
    try:
        return {l.strip() for l in applied_file(root).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()}
    except OSError:
        return set()


def mark_applied(name, root=core.ROOT):
    f = applied_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as out:
        out.write(name + "\n")


# ------------------------------------------------------------------ log, textos e mensagens (T-532)
LOG_NAME = "atualizador.log"
LOG_MAX = 256 * 1024


def log_path(root=core.ROOT):
    return Path(root) / "user" / "logs" / LOG_NAME


def file_log(root, msg):
    '''Uma linha com data em user\\logs\\atualizador.log (sempre, com ou sem erro). Nunca levanta.'''
    try:
        p = log_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.is_file() and p.stat().st_size > LOG_MAX:
            os.replace(p, p.with_name("atualizador.antigo.log"))
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


def _tee(root, log):
    def w(s):
        file_log(root, str(s))
        log(s)
    return w


def _t(text):
    '''Traduz um texto do atualizador para o idioma do launcher (sem i18n, devolve igual).'''
    try:
        import i18n
        return i18n.t(text)
    except Exception:
        return text


M_NO_SPACE = "Falta espaço livre no disco para atualizar. Libere espaço no disco do kit e tente de novo."
M_CLOCK = ("A data e a hora deste PC parecem erradas, e por isso a conexão segura com o GitHub falhou. "
           "Acerte o relógio do Windows (Configurações > Hora e idioma) e tente de novo.")
M_DROP = "A conexão caiu no meio do download e não consegui continuar. Confira a internet e tente de novo (ele continua de onde parou)."
M_BUSY = ("Um arquivo do kit está em uso (o jogo aberto ou o antivírus). Feche o jogo, espere o antivírus terminar "
          "e tente de novo. Nada foi alterado.")
M_DIARIO = ("Uma atualização anterior parou no meio e não consigo ler o registro dela. Nada foi alterado e os arquivos antigos "
            "continuam em user\\atualizacao_velho. Extraia o pacote de novo por cima desta pasta e mande um relato do problema.")
M_BADZIP = "O arquivo baixado está corrompido ou incompleto. Nada foi alterado. Tente de novo; se repetir, baixe o kit do site do projeto."
M_SHA = ("O arquivo baixado não confere com a lista de verificação (SHA-256) da versão. Nada foi alterado. "
         "Tente de novo; se repetir, baixe o kit do site do projeto.")
M_PROXY = ("A rede pede usuário e senha no proxy (erro 407). O launcher usa o proxy configurado no Windows, mas não "
           "sabe entrar com senha: baixe o kit pelo navegador, no site do projeto.")
M_BADPKG = "O pacote da atualização tem arquivos que ele não deveria ter. Por segurança nada foi alterado."
M_GAME_OPEN = "O jogo continua aberto. Feche o jogo e clique em Atualizar de novo."
M_REFUSED = ("O computador recusou a conexão com o GitHub: o firewall ou o antivírus está bloqueando o Python, ou o proxy "
             "configurado no Windows está errado. Libere o Python no firewall/antivírus e tente de novo.")
M_REDIRECT = "O GitHub mandou o launcher em círculos (redirecionamento sem fim). Tente de novo mais tarde."
M_ROOT = ("A conexão segura com o GitHub falhou: o Windows não reconheceu o certificado (Windows recém-instalado ainda "
          "sem os certificados raiz, ou um antivírus/proxy que inspeciona HTTPS). Abra https://github.com uma vez no "
          "Edge e tente de novo; se repetir, libere o Python no antivírus ou desligue a verificação de HTTPS dele.")

EN_UPD = {
    M_NO_SPACE: "Not enough free disk space to update. Free some space on the kit's drive and try again.",
    M_CLOCK: "This PC's date and time look wrong, so the secure connection to GitHub failed. Fix the Windows clock "
             "(Settings > Time & language) and try again.",
    M_DROP: "The connection dropped in the middle of the download and I could not continue. Check the internet and try "
            "again (it continues where it stopped).",
    M_BUSY: "A kit file is in use (the game is open or the antivirus is holding it). Close the game, wait for the "
            "antivirus to finish and try again. Nothing was changed.",
    M_BADZIP: "The downloaded file is corrupted or incomplete. Nothing was changed. Try again; if it repeats, download "
              "the kit from the project's site.",
    M_SHA: "The downloaded file does not match the version's checksum list (SHA-256). Nothing was changed. Try again; "
           "if it repeats, download the kit from the project's site.",
    M_PROXY: "The network asks for a user and password on the proxy (error 407). The launcher uses the proxy set in "
             "Windows but cannot sign in: download the kit with your browser, from the project's site.",
    M_BADPKG: "The update package has files it should not have. For safety nothing was changed.",
    M_GAME_OPEN: "The game is still open. Close the game and click Update again.",
    M_REFUSED: "This computer refused the connection to GitHub: the firewall or antivirus is blocking Python, or the proxy set in "
               "Windows is wrong. Allow Python in the firewall/antivirus and try again.",
    M_REDIRECT: "GitHub sent the launcher in circles (endless redirect). Try again later.",
    M_ROOT: "The secure connection to GitHub failed: Windows did not recognize the certificate (a fresh Windows still "
            "without its root certificates, or an antivirus/proxy that inspects HTTPS). Open https://github.com once in "
            "Edge and try again; if it repeats, allow Python in the antivirus or turn off its HTTPS scanning.",
    "O GitHub limitou as consultas deste endereço de internet (comum em internet compartilhada). Tente de novo em 1 hora.":
        "GitHub limited the requests from this internet address (common on shared internet). Try again in 1 hour.",
    "Não achei a versão publicada no GitHub (o repositório da atualização está certo?).":
        "I could not find the published version on GitHub (is the update repository right?).",
    "O GitHub respondeu com erro; tente de novo mais tarde.": "GitHub answered with an error; try again later.",
    "A conexão segura com o GitHub foi recusada (antivírus ou proxy que inspeciona HTTPS?). Libere o Python no antivírus ou desligue a verificação de HTTPS dele e tente de novo.":
        "The secure connection to GitHub was refused (an antivirus or proxy that inspects HTTPS?). Allow Python in the antivirus or turn off its HTTPS scanning and try again.",
    "O GitHub demorou demais para responder; tente de novo.": "GitHub took too long to answer; try again.",
    "Sem internet: o endereço github.com não foi encontrado.": "No internet: the address github.com was not found.",
    "A resposta do GitHub veio estranha; tente de novo mais tarde.": "GitHub's answer looked odd; try again later.",
    "Sem conexão com o GitHub (internet, firewall ou antivírus bloqueando o Python?).":
        "No connection to GitHub (internet, firewall or an antivirus blocking Python?).",
    "O jogo está aberto: feche-o para terminar a atualização (espero até {m} min).":
        "The game is open: close it to finish the update (I will wait up to {m} min).",
    "Conexão falhou ({erro}). Nova tentativa {n} de {m} em {s} s...": "Connection failed ({erro}). Attempt {n} of {m} in {s} s...",
    "Continuando o download de onde parou ({mb:.1f} MB já baixados)...": "Continuing the download where it stopped ({mb:.1f} MB already downloaded)...",
    "O servidor ignorou o pedido de continuar; baixando de novo do começo.": "The server ignored the resume request; downloading again from the start.",
    "Procurando atualizações em github.com/{repo} ...": "Looking for updates at github.com/{repo} ...",
    "Baixando {nome} ...": "Downloading {nome} ...",
    "Aplicando {nome} ...": "Applying {nome} ...",
    "  {n} arquivo(s).": "  {n} file(s).",
    "Testar a conexão": "Test the connection",
    "Fechar": "Close",
    "Copiar detalhes": "Copy details",
    "Detalhes copiados. Cole no relato (botão Relatar problema).": "Details copied. Paste them into your report (Report a problem button).",
    "Testando a conexão...": "Testing the connection...",
    "Resultado do teste de conexão": "Connection test result",
    "Conexão com o GitHub: tudo certo.": "Connection to GitHub: all good.",
}
try:                                         # os textos do atualizador entram no dicionario do launcher (sem editar o i18n.py)
    import i18n as _i18n
    _i18n.EN.update(EN_UPD)
except Exception:
    pass


# ------------------------------------------------------------------ rede (T-511)
WEB = "https://github.com"          # plano B sem a API (o limite de 60 consultas/h por endereco de internet)
last_error = None                   # (frase para o usuario, detalhe tecnico) da ultima consulta que falhou


def ssl_context():
    '''Verificacao normal (cadeia + nome, com os certificados do Windows), sem o modo estrito que o Python 3.13+ liga
    por padrao (VERIFY_X509_STRICT): ele recusa a CA dos antivirus que inspecionam HTTPS (Avast, Kaspersky, ESET...),
    que o navegador aceita, e o launcher dizia 'sem internet' com a internet funcionando (T-511).
    T-532: SSL_CERT_FILE (padrao do OpenSSL) soma uma CA propria (rede de empresa) aos certificados do Windows.'''
    ctx = ssl.create_default_context()
    strict = getattr(ssl, "VERIFY_X509_STRICT", 0)
    if strict:
        ctx.verify_flags &= ~strict
    extra = os.environ.get("SSL_CERT_FILE", "").strip()
    if extra and os.path.isfile(extra):
        try:
            ctx.load_verify_locations(cafile=extra)
        except (ssl.SSLError, OSError):
            pass
    return ctx


# T-562: Windows recem-instalado. O Windows nao traz todas as raizes no repositorio: ele baixa a raiz de uma CA na
# primeira vez que um programa DELE (navegador, SChannel) valida um site com ela ("atualizacao automatica de raizes").
# O Python so le o repositorio e nao dispara essa busca: CERTIFICATE_VERIFY_FAILED "unable to get local issuer
# certificate" no GitHub, sem antivirus nem proxy (VM AllStarsTest, 08/11). Saida, nesta ordem, uma vez por processo:
#  1. pedir ao Windows que valide os sites do GitHub (PowerShell/.NET = SChannel) -> ele baixa e instala a raiz que
#     falta; o contexto novo do Python le o repositorio de novo;
#  2. somar a lista de CAs da Mozilla que ja vem com o Python do usuario (certifi, ou a copia dentro do pip).
# Os dois so mudam QUEM confia; a verificacao (cadeia + nome) continua igual. CA de antivirus/empresa nao entra aqui.
GITHUB_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
UNKNOWN_ISSUER = (2, 19, 20)            # X509_V_ERR_UNABLE_TO_GET_ISSUER_CERT(_LOCALLY), SELF_SIGNED_CERT_IN_CHAIN
_extra_ca = None                        # lista de CAs somada depois que ela resolveu (vale para o resto do processo)
_warmed = set()                         # hosts que o Windows ja validou neste processo
ssl_log = []                            # o que o plano B fez (o launcher mostra no 'Copiar detalhes')


def _unknown_issuer(e):
    for x in (getattr(e, "reason", None), e):
        if isinstance(x, ssl.SSLCertVerificationError) and getattr(x, "verify_code", 0) in UNKNOWN_ISSUER:
            return True
    return False


def warm_windows_roots(hosts, run=None, timeout=60):
    '''Pede ao Windows (SChannel, pelo .NET do PowerShell 5.1) que abra https://<host>/ de cada host: a validacao da
    cadeia do proprio Windows baixa a raiz que falta para o repositorio. Nada e baixado alem do inicio da resposta.
    Devolve True se rodou (o resultado de cada site nao importa).'''
    hosts = [h for h in hosts if h not in _warmed and re.fullmatch(r"[a-z0-9.-]+", h)]
    if not hosts or os.name != "nt":
        return False
    _warmed.update(hosts)
    ps = ("[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;"
          + "".join(f"try{{$r=[Net.WebRequest]::Create('https://{h}/');$r.Method='HEAD';$r.Timeout=15000;"
                    f"$r.GetResponse().Close()}}catch{{}};" for h in hosts))
    import subprocess
    run = run or subprocess.run
    try:
        run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        ssl_log.append(f"T-562: PowerShell para buscar a raiz falhou ({e})")
        return False
    ssl_log.append("T-562: pedi ao Windows a raiz de " + ", ".join(hosts))
    return True


def bundled_cafile():
    '''A lista de CAs da Mozilla que vem com o Python do usuario: certifi, se instalado; senao a do pip (o instalador
    do python.org traz o pip). Nada e baixado. None = nao achei.'''
    try:
        import certifi
        p = certifi.where()
        if os.path.isfile(p):
            return p
    except Exception:
        pass
    import importlib.util
    try:
        spec = importlib.util.find_spec("pip")
    except (ImportError, ValueError):
        spec = None
    for d in (spec.submodule_search_locations or []) if spec else []:
        p = os.path.join(d, "_vendor", "certifi", "cacert.pem")
        if os.path.isfile(p):
            return p
    return None


def _ctx_with(cafile):
    ctx = ssl_context()
    if cafile:
        ctx.load_verify_locations(cafile=cafile)
    return ctx


def urlopen(req, timeout=None, _open=None, _warm=None, _cafile=None):
    # o urllib usa o proxy do Windows (ProxyEnable/ProxyServer do registro) e o das variaveis http(s)_proxy; nao entende PAC/WPAD
    global _extra_ca
    _open = _open or urllib.request.urlopen
    try:
        return _open(req, timeout=timeout, context=_ctx_with(_extra_ca))
    except urllib.error.URLError as e:
        if not _unknown_issuer(e) or _extra_ca:
            raise
        first = e
    host = urllib.parse.urlsplit(req.full_url if isinstance(req, urllib.request.Request) else str(req)).hostname or ""
    gh = host == "github.com" or host.endswith((".github.com", ".githubusercontent.com"))
    hosts = [host] + [h for h in GITHUB_HOSTS if h != host]     # so os sites do GitHub (nada de PowerShell a outro host)
    if gh and (_warm or warm_windows_roots)(hosts):
        try:
            return _open(req, timeout=timeout, context=_ctx_with(None))
        except urllib.error.URLError as e:
            if not _unknown_issuer(e):
                raise
    cafile = _cafile() if _cafile else bundled_cafile()
    if not cafile:
        ssl_log.append("T-562: sem a lista de CAs do certifi/pip para o plano B")
        raise first
    r = _open(req, timeout=timeout, context=_ctx_with(cafile))
    _extra_ca = cafile
    ssl_log.append(f"T-562: conexao segura conferida com a lista de CAs de {cafile}")
    return r


class IncompleteDownload(OSError):
    '''O servidor fechou antes do fim (a parte baixada fica para continuar).'''


def _clock_error(e):
    for x in (getattr(e, "reason", None), e):
        if isinstance(x, ssl.SSLCertVerificationError):
            m = str(x).lower()
            if getattr(x, "verify_code", 0) in (9, 10) or "not yet valid" in m or "has expired" in m:
                return True
    return False


def explain(e):
    '''Frase curta (o launcher traduz) para o que deu errado ao falar com o GitHub; nunca so 'sem internet'.'''
    if isinstance(e, CheckError):
        return e.msg
    if getattr(e, "errno", None) == errno.ENOSPC:
        return M_NO_SPACE
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 407:
            return M_PROXY
        if e.code in (403, 429):
            return "O GitHub limitou as consultas deste endereço de internet (comum em internet compartilhada). Tente de novo em 1 hora."
        if e.code == 404:
            return "Não achei a versão publicada no GitHub (o repositório da atualização está certo?)."
        if e.code in (301, 302, 303, 307, 308):
            return M_REDIRECT
        return "O GitHub respondeu com erro; tente de novo mais tarde."
    if _clock_error(e):
        return M_CLOCK
    reason = getattr(e, "reason", e)
    if isinstance(reason, str) and "407" in reason:
        return M_PROXY
    if _unknown_issuer(e):                                   # T-562: raiz que o Windows ainda nao baixou
        return M_ROOT
    if isinstance(reason, ssl.SSLError) or isinstance(e, ssl.SSLError):
        return "A conexão segura com o GitHub foi recusada (antivírus ou proxy que inspeciona HTTPS?). Libere o Python no antivírus ou desligue a verificação de HTTPS dele e tente de novo."
    if isinstance(reason, ConnectionRefusedError) or isinstance(e, ConnectionRefusedError):
        return M_REFUSED
    if isinstance(reason, (socket.timeout, TimeoutError)) or isinstance(e, TimeoutError):
        return "O GitHub demorou demais para responder; tente de novo."
    if isinstance(reason, socket.gaierror):
        return "Sem internet: o endereço github.com não foi encontrado."
    if isinstance(e, (IncompleteDownload, http.client.IncompleteRead, ConnectionResetError, ConnectionAbortedError, BrokenPipeError)) \
            or isinstance(reason, (ConnectionResetError, ConnectionAbortedError, http.client.IncompleteRead)):
        return M_DROP
    if isinstance(e, zipfile.BadZipFile):
        return M_BADZIP
    if isinstance(e, PermissionError):
        return M_BUSY
    if isinstance(e, ValueError):
        return "A resposta do GitHub veio estranha; tente de novo mais tarde."
    return "Sem conexão com o GitHub (internet, firewall ou antivírus bloqueando o Python?)."


class CheckError(OSError):
    '''Falha ao procurar/baixar a atualizacao: msg = frase para o usuario (traduzivel), detail = erro tecnico.'''

    def __init__(self, msg, detail):
        super().__init__(f"{msg} ({detail})")
        self.msg, self.detail = msg, detail


def fail(e, where=""):
    '''O CheckError de qualquer erro de rede/arquivo: a frase explicada + o detalhe tecnico (e uma linha no log).'''
    if isinstance(e, CheckError):
        return e
    return CheckError(explain(e), (where + ": " if where else "") + f"{type(e).__name__}: {e}")


def _request(url, start=0, gh=True):
    h = {"User-Agent": "LBPPort-Launcher"}
    if gh:
        h.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    if start:
        h["Range"] = f"bytes={start}-"
    return urllib.request.Request(url, headers=h)


def _open(opener, url, timeout, gh=True):
    """gh=True: pedido com os cabecalhos da API do GitHub; False: so a URL (servidor da rede local)."""
    return opener(_request(url) if gh else url, timeout=timeout)


# ------------------------------------------------------------------ GitHub Releases
def latest_release(api, repo, opener=urlopen, timeout=10, web=None, chan="normal"):
    """A ultima release pela API; se a API recusar (limite de consultas, erro do servidor), pelo github.com (plano B)."""
    if web is None and api == GITHUB_API:
        web = WEB
    if chan == "experimental":
        return _newest_release(api, repo, opener, timeout, web)
    # T-283: as releases do LBP saem como pre-release, e /releases/latest nao devolve pre-release (404). O canal Normal le
    # a lista (sem rascunho, sem tag -exp); so se a lista falhar (404, servidor de teste sem ela) volta ao /latest.
    try:
        with _open(opener, f"{api}/repos/{repo}/releases?per_page=10", timeout) as r:
            listing = json.loads(r.read().decode("utf-8", errors="replace"))
        rel = _pick_release(listing, exp=False)
        if rel is not None:
            return rel
        if web:                   # T-284: a lista da API veio [] com a pre-release publicada (o GitHub demora a indexar)
            try:
                return latest_release_web(repo, web, opener=opener, timeout=timeout, atom=True, exp=False)
            except (OSError, ValueError, http.client.HTTPException):
                pass
    except urllib.error.HTTPError as e:
        if web and e.code in (403, 429, 500, 502, 503, 504):
            try:
                return latest_release_web(repo, web, opener=opener, timeout=timeout, atom=True, exp=False)
            except (OSError, ValueError):
                try:
                    return latest_release_web(repo, web, opener=opener, timeout=timeout)
                except (OSError, ValueError):
                    raise e from None
    except (OSError, ValueError, http.client.HTTPException):
        pass
    try:
        with _open(opener, f"{api}/repos/{repo}/releases/latest", timeout) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        if not web or e.code not in (403, 404, 429, 500, 502, 503, 504):
            raise
        try:              # T-284: 404 = so ha pre-release; o feed atom lista a tag mesmo quando a API ainda nao
            return latest_release_web(repo, web, opener=opener, timeout=timeout, atom=True, exp=False)
        except (OSError, ValueError, http.client.HTTPException):
            if e.code == 404:
                raise e from None
        try:
            return latest_release_web(repo, web, opener=opener, timeout=timeout)
        except (OSError, ValueError):
            raise e from None
    if not isinstance(data, dict) or "tag_name" not in data:
        raise ValueError("resposta estranha do GitHub (sem tag_name)")
    if data.get("prerelease") or data.get("draft"):
        raise ValueError("resposta estranha do GitHub (latest e pre-lancamento ou rascunho)")
    return data


def _newest_release(api, repo, opener, timeout, web):
    """T-656, canal Experimental: a mais nova (por versao) das ultimas 10 releases que nao sao rascunho, pre-lancamentos
    incluidos. Plano B: o feed releases.atom do github.com; se nem ele, a ultima publica (canal normal)."""
    try:
        with _open(opener, f"{api}/repos/{repo}/releases?per_page=10", timeout) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        if not web or e.code not in (403, 429, 500, 502, 503, 504):
            raise
        try:
            return latest_release_web(repo, web, opener=opener, timeout=timeout, atom=True)
        except (OSError, ValueError):
            try:
                return latest_release_web(repo, web, opener=opener, timeout=timeout)
            except (OSError, ValueError):
                raise e from None
    best = _pick_release(data, exp=True)
    if best is None and web:          # T-284: lista [] com release publicada -> o feed atom
        try:
            return latest_release_web(repo, web, opener=opener, timeout=timeout, atom=True)
        except (OSError, ValueError, http.client.HTTPException):
            pass
    if best is None:
        raise ValueError("resposta estranha do GitHub (nenhuma release)")
    return best


def _pick_release(data, exp=True):
    """A mais nova (por versao) da lista /releases que nao e rascunho; exp=False tambem pula as tags -exp (canal Normal).
    Pre-release do GitHub (sem -exp) vale nos dois canais: e assim que o LBP publica (T-283). None se nao houver."""
    best = None
    for rel in data if isinstance(data, list) else []:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        try:
            v = parse_version(rel.get("tag_name", ""))
        except ValueError:
            continue
        if not exp and getattr(v, "pre", None) is not None:
            continue
        if best is None or v > best[0]:
            best = (v, rel)
    return None if best is None else best[1]


def _web_release(tag, repo, web):
    ver = ver_str(parse_version(tag))
    base = f"{web}/{repo}/releases/download/{tag}"
    zname = f"LBPPort_kit_v{ver}.zip"
    return {"tag_name": tag, "body": "", "assets": [
        {"name": zname, "size": 0, "browser_download_url": f"{base}/{zname}"},
        {"name": SUMS_NAME, "size": 0, "browser_download_url": f"{base}/{SUMS_NAME}"}]}


def latest_release_web(repo, web=WEB, opener=urlopen, timeout=10, atom=False, exp=True):
    """Plano B (T-511): github.com/<repo>/releases/latest redireciona para .../releases/tag/vX.Y.Z, sem passar pela API
    (que limita 60 consultas por hora por endereco). Monta os anexos pelo nome fixo da release; o SHA256SUMS confere."""
    if atom:                      # T-656: o feed lista tambem os pre-lancamentos
        with _open(opener, f"{web}/{repo}/releases.atom", timeout, gh=False) as r:
            text = r.read().decode("utf-8", errors="replace")
        tags = re.findall(r"/releases/tag/(v?\d+\.\d+\.\d+(?:-exp\d*)?)[\"<]", text)
        if not exp:               # T-283: canal Normal pula so as -exp (pre-release sem -exp vale)
            tags = [t for t in tags if getattr(parse_version(t), "pre", None) is None]
        if not tags:
            raise ValueError("o GitHub não mostrou as versões")
        return _web_release(max(tags, key=parse_version), repo, web)
    with _open(opener, f"{web}/{repo}/releases/latest", timeout, gh=False) as r:
        final = r.geturl()
    m = re.search(r"/releases/tag/(v?\d+\.\d+\.\d+)/?$", urllib.parse.urlparse(final).path)
    if not m:
        raise ValueError("o GitHub não mostrou a última versão")
    return _web_release(m.group(1), repo, web)


def _allowed_download(url, api, repo):
    """Anexo so do proprio repositorio no GitHub (ou do servidor de teste quando [atualizacao] api foi trocado)."""
    u = urllib.parse.urlparse(url)
    if api == GITHUB_API:
        return u.scheme == "https" and u.netloc == "github.com" and \
            u.path.startswith(f"/{repo}/releases/download/")
    a = urllib.parse.urlparse(api)
    return (u.scheme, u.netloc) == (a.scheme, a.netloc)


def pick_assets(rel, api, repo):
    """(zip, sums) da release: o LBPPort_kit_vX.Y.Z.zip da tag e o SHA256SUMS.txt. ValueError se faltar."""
    tag = str(rel.get("tag_name", ""))
    ver = ver_str(parse_version(tag))
    want = f"LBPPort_kit_v{ver}.zip"
    assets = {a.get("name"): a for a in rel.get("assets", []) if isinstance(a, dict)}
    z, s = assets.get(want), assets.get(SUMS_NAME)
    if not z or not s:
        raise ValueError(f"a release {tag} não tem {want} e {SUMS_NAME}")
    for a in (z, s):
        url = str(a.get("browser_download_url", ""))
        if not _allowed_download(url, api, repo):
            raise ValueError(f"anexo fora do repositório: {url!r}")
    if int(z.get("size") or 0) > MAX_ZIP:
        raise ValueError(f"{want} grande demais ({z.get('size')} bytes)")
    return z, s


def parse_sums(text):
    """{nome: sha256} de linhas '<64 hex>  <nome>' (formato do sha256sum; '*' de modo binario aceito)."""
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"\s*([0-9a-fA-F]{64})\s+\*?(\S.*?)\s*", line)
        if m:
            out[m.group(2)] = m.group(1).lower()
    return out


DOWNLOAD_TIMEOUT = 30                # s sem receber nada = tempo esgotado (e tenta de novo)
RETRY_WAITS = (2, 5)                 # espera antes da 2a e da 3a tentativa (s)
RETRY_HTTP = {408, 425, 429, 500, 502, 503, 504}


def _retryable(e):
    '''So o que pode passar sozinho: queda, tempo esgotado, erro 5xx/429. Disco cheio, certificado, 403/404: nao.'''
    if getattr(e, "errno", None) == errno.ENOSPC:
        return False
    if isinstance(e, urllib.error.HTTPError):
        return e.code in RETRY_HTTP
    if _clock_error(e) or isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
        return False
    return isinstance(e, (OSError, http.client.HTTPException))


def download(url, dest, progress=None, opener=urlopen, timeout=30, expect_size=None, gh=True,
             retries=3, sleep=None, on_retry=None):
    '''Baixa url para dest (via .part). progress(baixado, total|None). Devolve o SHA-256 do que veio.
    T-532: ate 'retries' tentativas com espera (RETRY_WAITS); depois de uma queda continua de onde parou (Range)
    e o .part fica no disco se acabar em erro de rede (o proximo clique continua).'''
    sleep = sleep or time.sleep
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, retries + 1):
        try:
            return _download_once(url, dest, part, progress, opener, timeout, expect_size, gh, on_retry)
        except (OSError, http.client.HTTPException) as e:
            if attempt >= retries or not _retryable(e):
                raise
            wait = RETRY_WAITS[min(attempt - 1, len(RETRY_WAITS) - 1)]
            if on_retry:
                on_retry(attempt + 1, retries, wait, e)
            sleep(wait)


def _download_once(url, dest, part, progress, opener, timeout, expect_size, gh, on_retry=None):
    got = part.stat().st_size if part.is_file() else 0
    resume = got > 0
    try:
        cm = opener(_request(url, got, gh), timeout=timeout) if resume else _open(opener, url, timeout, gh)
    except urllib.error.HTTPError as e:
        if resume and e.code == 416:                 # a parte nao serve (ja tinha tudo ou o servidor mudou): recomeca limpo
            part.unlink(missing_ok=True)
            raise IncompleteDownload("parte guardada inválida; recomeçando") from e
        raise
    h = hashlib.sha256()
    with cm as r:
        status = getattr(r, "status", None) or 200
        hdr = r.headers if getattr(r, "headers", None) is not None else {}
        clen = hdr.get("Content-Length")
        clen = int(clen) if clen and str(clen).isdigit() else None
        mode = "wb"
        if resume and status == 206:
            m = re.match(r"bytes (\d+)-(\d+)/(\d+|\*)", str(hdr.get("Content-Range") or ""))
            if not m or int(m.group(1)) != got:
                part.unlink(missing_ok=True)
                raise IncompleteDownload("o servidor respondeu um trecho que não é o pedido")
            total = int(m.group(3)) if m.group(3) != "*" else (got + clen if clen is not None else expect_size)
            with open(part, "rb") as old:
                for chunk in iter(lambda: old.read(1 << 20), b""):
                    h.update(chunk)
            mode = "ab"
            if on_retry is not None and hasattr(on_retry, "resumed"):
                on_retry.resumed(got)
        else:
            if resume:                               # o servidor ignorou o Range (200): recomeca do zero
                got = 0
                if on_retry is not None and hasattr(on_retry, "restarted"):
                    on_retry.restarted()
            got = 0
            total = clen if clen is not None else expect_size
        # read1 devolve o que ja chegou (ate 64 KB): se a conexao travar, so se perde o pedaco em transito, nao 1 MB
        rd = r.read1 if isinstance(r, http.client.HTTPResponse) else (lambda n: r.read(n))
        with open(part, mode) as f:
            while True:
                b = rd(1 << 16)
                if not b:
                    break
                f.write(b)
                h.update(b)
                got += len(b)
                if got > MAX_ZIP:
                    f.close()
                    part.unlink(missing_ok=True)
                    raise OSError(f"{dest.name}: maior que o esperado")
                if progress:
                    progress(got, total)
    if total is not None and got != total:
        if got > total:
            part.unlink(missing_ok=True)
        raise IncompleteDownload(f"{dest.name}: download incompleto ({got} de {total} bytes)")
    _replace(part, dest)
    return h.hexdigest()


# ------------------------------------------------------------------ aplicar um zip
def _top_folder(names):
    """A pasta do topo comum a todos os itens do zip (LBPPort_kit/...), ou None se o zip nao tiver uma."""
    tops = {PurePosixPath(n.replace("\\", "/")).parts[0] for n in names if n.strip("/\\")}
    if len(tops) == 1:
        t = tops.pop()
        if all(n.replace("\\", "/").startswith(t + "/") or n.replace("\\", "/") == t for n in names):
            return t
    return None


def _target(root, member, strip=True, kit=False):
    """Destino de um item do zip (sem a pasta do topo se strip); None = pular. ValueError = caminho ou tipo proibido."""
    if kit and "\\" in member:                         # T-241: o kit so usa '/'
        raise ValueError(f"barra invertida no pacote: {member!r}")
    raw = member.replace("\\", "/")
    p = PurePosixPath(raw)
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or ".." in p.parts:
        raise ValueError(f"caminho fora da pasta no pacote: {member!r}")
    parts = p.parts[1:] if strip else p.parts
    if not parts:
        return None
    for part in parts:                                # T-538: o que o Windows nao aceita (':', nome reservado, '.. ')
        why = pathnorm.bad_part(part)
        if why:
            raise ValueError(f"nome inválido no pacote ({why}): {member!r}")
    if kit:
        if len(parts) == 1:
            if raw.endswith("/") or parts[0] in RAIZ_PULAR:
                return None
            if parts[0] not in RAIZ_OK:
                raise ValueError(f"arquivo fora do kit no pacote: {member!r}")
        elif parts[0] not in PASTAS_OK:
            raise ValueError(f"pasta fora do kit no pacote: {member!r}")
        if not raw.endswith("/") and PurePosixPath(parts[-1]).suffix.lower() in TIPOS_PROIBIDOS:
            raise ValueError(f"tipo de arquivo proibido no pacote: {member!r}")
    t = Path(root).joinpath(*parts)
    if os.path.commonpath([str(Path(root).resolve()), str(t.resolve())]) != str(Path(root).resolve()):
        raise ValueError(f"caminho fora da pasta no pacote: {member!r}")
    if kit and pathnorm.norm_key(t.resolve().relative_to(Path(root).resolve())) != pathnorm.norm_key("/".join(parts)):
        raise ValueError(f"o caminho passa por um atalho de pasta: {member!r}")     # T-241: juncao para user\\, build\\...
    return t


def _so_arquivo(info):
    """T-241: link, dispositivo ou nome cru com barra invertida (o zipfile a troca por '/' ao ler) nao entram."""
    if "\\" in info.orig_filename:
        raise ValueError(f"barra invertida no pacote: {info.orig_filename!r}")
    modo = stat.S_IFMT(info.external_attr >> 16)
    if modo not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError(f"link ou arquivo especial no pacote: {info.filename!r}")


STAGE_DIR = "user/atualizacao_novo"     # T-517: o zip extraido inteiro aqui antes de mexer no kit
BACKUP_DIR = "user/atualizacao_velho"   # os arquivos antigos que a troca substituiu (volta atras)
JOURNAL = "troca.json"                  # dentro de BACKUP_DIR: existe = troca em andamento
ROLLED_BACK = "A troca dos arquivos falhou no meio; voltei ao kit anterior e nada mudou. Feche o jogo e tente de novo."
ROLLBACK_FAIL = "A troca dos arquivos falhou e não consegui voltar tudo agora. Feche o launcher e abra de novo: ele termina a volta ao kit anterior."


REPLACE_TRIES, REPLACE_WAIT = 30, 0.3     # ~9 s: o antivirus segura um arquivo recem-escrito por alguns segundos (T-532)


def _replace(src, dst, tries=None, sleep=None):
    """os.replace com varias tentativas: antivirus e indexador seguram o arquivo por alguns ms ou segundos."""
    tries = tries or REPLACE_TRIES
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            (sleep or time.sleep)(REPLACE_WAIT)


def _rmdir_empty(root, dirs):
    for d in sorted(dirs, key=lambda x: -len(Path(x).parts)):
        try:
            (Path(root) / d).rmdir()
        except OSError:
            pass


def _diario(jpath):
    """O diario da troca, ou None se nao da para ler ou nao tem a forma certa (T-244/B2)."""
    try:
        j = json.loads(jpath.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    def rel_ok(r):
        return isinstance(r, str) and r and ".." not in PurePosixPath(r).parts and not re.match(r"^([A-Za-z]:|/)", r) and "\\" not in r
    if not (isinstance(j, dict) and isinstance(j.get("files", []), list) and isinstance(j.get("dirs", []), list)):
        return None
    if not all(isinstance(f, list) and len(f) == 2 and rel_ok(f[0]) and isinstance(f[1], bool) for f in j.get("files", [])):
        return None
    return j if all(rel_ok(d) for d in j.get("dirs", [])) else None


def recover(root=core.ROOT):
    """T-517: uma troca que parou no meio (luz caiu, launcher fechado a forca) volta ao kit antigo. Sobras de uma
    extracao que nao chegou a trocar nada sao so apagadas. Devolve True se voltou alguma coisa."""
    root = Path(root)
    bdir, jpath = root / BACKUP_DIR, root / BACKUP_DIR / JOURNAL
    restored = False
    if jpath.is_file():
        j = _diario(jpath)
        if j is None:                                  # T-244 (B2): sem o diario nao se sabe o que voltar: o backup FICA
            return False
        for rel, had_old in j.get("files", []):
            dest, old = root / rel, bdir / rel
            if old.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                _replace(old, dest)
                restored = True
            elif not had_old and dest.is_file():       # arquivo que so existe no kit novo
                dest.unlink()
                restored = True
        _rmdir_empty(root, j.get("dirs", []))
        jpath.unlink()
    shutil.rmtree(bdir, ignore_errors=True)
    shutil.rmtree(root / STAGE_DIR, ignore_errors=True)
    return restored


def _same_content(a, b, chunk=1 << 20):
    """T-631: True se os dois arquivos tem exatamente os mesmos bytes (tamanho primeiro, depois comparacao em blocos).
    Qualquer erro de leitura conta como diferente: na duvida o arquivo e trocado."""
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                x = fa.read(chunk)
                if x != fb.read(chunk):
                    return False
                if not x:
                    return True
    except OSError:
        return False


def apply_zip(zpath, root=core.ROOT, kit=False):
    """Aplica o zip por cima de root, sem a pasta do topo. T-517: atomico.
    1) confere TODOS os caminhos e se algum arquivo esta em uso, antes de escrever qualquer coisa;
    2) extrai tudo em user/atualizacao_novo e confere o tamanho de cada arquivo (o zipfile confere o CRC);
    3) troca arquivo a arquivo guardando o antigo em user/atualizacao_velho, com um diario (troca.json);
    4) se algo falhar na troca, volta tudo ao kit antigo. Disco cheio ou zip ruim no passo 2 nao mexe no kit.
    kit=True: so as pastas/arquivos do kit e nada do jogo. Devolve a lista de caminhos relativos escritos
    (T-631: so os que mudaram; arquivo de conteudo igual fica como esta, com a data antiga)."""
    root = Path(root)
    recover(root)                                    # sobra de uma tentativa anterior
    if (root / BACKUP_DIR / JOURNAL).exists():       # T-244 (B2): diario ilegivel: atualizar por cima perderia o backup
        raise CheckError(M_DIARIO, f"{BACKUP_DIR}/{JOURNAL}")
    stage, bdir = root / STAGE_DIR, root / BACKUP_DIR
    with zipfile.ZipFile(zpath) as z:
        infos = z.infolist()
        if kit:
            for i in infos:
                _so_arquivo(i)
        strip = True if not kit else _top_folder([i.filename for i in infos]) is not None
        plan = [(i, _target(root, i.filename, strip=strip, kit=kit)) for i in infos]
        for info, dest in plan:                      # o pacote nunca escreve na area da propria troca
            if dest is not None and pathnorm.norm_key(dest.relative_to(root)).startswith("user/atualizacao_"):
                raise ValueError(f"caminho reservado no pacote: {info.filename!r}")
        names = [(str(dest.relative_to(root)).replace("\\", "/"), info.is_dir()) for info, dest in plan if dest is not None]
        clash = pathnorm.find_conflicts([n for n, d in names if not d], [n for n, d in names if d])
        if clash:                                    # T-538: dois itens no mesmo destino (maiusculas, ponto ou espaco no fim): recusa ANTES de extrair
            raise ValueError(f"o pacote tem dois itens para o mesmo destino no Windows: {clash[0]!r} e {clash[1]!r}")
        for attempt in range(REPLACE_TRIES):         # arquivo aberto (o jogo, o exe do atalho): nada e escrito
            busy = []                                # o antivirus segura por segundos um arquivo: espera um pouco antes de desistir
            for info, dest in plan:
                if dest is not None and not info.is_dir() and dest.is_file():
                    try:
                        if not os.access(dest, os.W_OK):     # T-674: atributo somente-leitura (zip/OneDrive/copia de midia)
                            os.chmod(dest, stat.S_IREAD | stat.S_IWRITE)   # nao e 'em uso': tira o atributo e segue
                        open(dest, "r+b").close()
                    except PermissionError:
                        busy.append(str(dest.relative_to(root)))
            if not busy:
                break
            if attempt < REPLACE_TRIES - 1:
                time.sleep(REPLACE_WAIT)
        if busy:
            raise CheckError(M_BUSY, "em uso: " + ", ".join(busy[:3]) + (" ..." if len(busy) > 3 else ""))
        files, dirs = [], []                         # (info, destino, relativo)
        for info, dest in plan:
            if dest is None:
                continue
            rel = str(dest.relative_to(root)).replace("\\", "/")
            (dirs if info.is_dir() else files).append((info, dest, rel))
        try:                                         # 2) extrair a parte
            shutil.rmtree(stage, ignore_errors=True)
            for info, _dest, rel in files:
                tmp = stage / rel
                tmp.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(tmp, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                if tmp.stat().st_size != info.file_size:
                    raise OSError(f"{rel}: extraído com tamanho errado")
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise
    # T-631: arquivo igual ao que ja esta no kit nao e regravado: mantem a data (o ninja so recompila o que mudou de
    # verdade) e nao entra no diario nem na lista devolvida (needs_rebuild olha so o que mudou)
    files = [(i, d, r) for i, d, r in files if not (d.is_file() and _same_content(stage / r, d))]
    # 3) trocar, com diario
    need = {d for _i, d, _r in dirs} | {dest.parent for _i, dest, _r in files}
    new_dirs = set()
    for d in need:                                   # pastas que o kit novo cria (somem na volta atras)
        while d != root and root in d.parents and not d.exists():
            new_dirs.add(str(d.relative_to(root)).replace("\\", "/"))
            d = d.parent
    new_dirs = sorted(new_dirs, key=lambda x: len(Path(x).parts))
    journal = {"files": [[rel, dest.is_file()] for _i, dest, rel in files], "dirs": new_dirs}
    bdir.mkdir(parents=True, exist_ok=True)
    jpath = bdir / JOURNAL
    core.atomic_write(jpath, json.dumps(journal))
    written = []
    try:
        for d in new_dirs:
            (root / d).mkdir(parents=True, exist_ok=True)
        for _info, dest, rel in files:
            if dest.is_file():
                (bdir / rel).parent.mkdir(parents=True, exist_ok=True)
                _replace(dest, bdir / rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            _replace(stage / rel, dest)
            written.append(rel)
    except BaseException as e:
        try:
            recover(root)
        except OSError as e2:                       # nao deu para voltar: o diario fica e o launcher tenta ao abrir
            raise CheckError(ROLLBACK_FAIL, f"{type(e).__name__}: {e} / {type(e2).__name__}: {e2}") from e
        if isinstance(e, OSError):
            raise CheckError(ROLLED_BACK, f"{type(e).__name__}: {e}") from e
        raise
    jpath.unlink()                                   # o ponto sem volta: o kit novo esta inteiro
    shutil.rmtree(bdir, ignore_errors=True)
    shutil.rmtree(stage, ignore_errors=True)
    return written


# T-735 (P4): o que o update mudou diz quanto o MONTAR DE NOVO leva. "jogo" = muda o codigo gerado do jogo (lifters, o que
# os lifts leem, o perfil de PGO, o cabecalho que todo PPU liftado inclui): recompila o jogo inteiro (~20 min). "port" = so o
# codigo do port/runtime: os lifts saem iguais e mantem a data (lift_estavel), so o que mudou recompila (~1 min).
# Fora disso (launcher, docs, testes, ferramentas de empacotar) nao precisa montar. Na duvida (src/ ou kit/ nao listado
# aqui), "port": o PREPARAR decide de verdade pelo carimbo de cada lift, isto so muda o texto e a estimativa.
JOGO_PREFIXOS = ("kit/tools_", "kit/pgo/")
JOGO_ARQS = {"kit/picar_grupos.py", "kit/ppu_hle_nids.cpp", "kit/ppu_lifter_paralelo.patch", "kit/rt_lift_jobmods.patch",
             "kit/spu_0001_extra.txt", "kit/spu_0001_112_extra.txt", "kit/jobmod_extra.json", "kit/jobmods_register.c",
             "kit/jobmods_rt_register.c", "kit/rt_register.c", "launcher/kit_spu.py",
             "src/ps3recomp/runtime/ppu/ppu_fastmem.h"}
# no kit/ mas nao entram na montagem (empacotar, testes, leia-me)
SEM_MONTAR = {"kit/README.md", "kit/montar_pacote.py", "kit/fazer_ferramentas.py"}
PORT_EXTRA = {"launcher/kit_pipeline.json"}      # passos e tabelas dos lifts: o carimbo de cada passo decide


def rebuild_kind(written):
    """'jogo' | 'port' | '' (nada a montar) para a lista de arquivos escritos pelo update."""
    kind = ""
    for w in written:
        w = str(w).replace("\\", "/")
        name = w.rsplit("/", 1)[-1]
        if w in JOGO_ARQS or w.startswith(JOGO_PREFIXOS):
            return "jogo"
        if w in SEM_MONTAR or (w.startswith("kit/") and name.startswith("test_")):
            continue
        if w.startswith(("src/", "kit/")) or w in PORT_EXTRA:
            kind = "port"
    return kind


def worst_kind(a, b):
    """O caso mais longo de dois updates seguidos ('jogo' > 'port' > '')."""
    order = {"": 0, "port": 1, "jogo": 2}
    a, b = a or "", b or ""
    a = a if a in order else "port"
    b = b if b in order else "port"
    return a if order[a] >= order[b] else b


def needs_rebuild(written):
    """O fonte do port ou o kit mudou: o executavel precisa ser montado de novo (aba Preparar). T-735: devolve o caso
    ('port' ou 'jogo', verdadeiro) ou '' (falso), ver rebuild_kind."""
    return rebuild_kind(written)


def notes_summary(body, lang="en", max_lines=6, max_chars=150):
    """Resumo curto das novidades a partir do corpo da release. O corpo tem o ingles primeiro e o portugues depois de
    uma linha '---'; pega a parte do idioma e as primeiras linhas de lista ('- ...'), sem markdown."""
    parts = [p.strip() for p in re.split(r"\n-{3,}\s*\n", str(body or "").replace("\r\n", "\n")) if p.strip()]
    if not parts:
        return ""
    text = parts[-1] if lang == "pt" and len(parts) > 1 else parts[0]
    items, open_item = [], False
    for raw in text.splitlines():
        ln = raw.strip()
        if ln.startswith(("- ", "* ")):
            items.append(ln[2:].strip())
            open_item = True
        elif open_item and ln and raw[:1].isspace():      # item quebrado em varias linhas no markdown
            items[-1] += " " + ln
        else:
            open_item = False
    if not items:
        items = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    out = []
    for it in items[:max_lines]:
        it = re.sub(r"[*_`]", "", it)
        if len(it) > max_chars:                            # corta no fim de uma frase; senao, com reticencias
            cut = it.rfind(". ", 0, max_chars)
            it = it[:cut + 1] if cut >= 20 else it[:max_chars - 1].rstrip() + "…"
        out.append("• " + it)
    return "\n".join(out)


def check_latest(root=core.ROOT, opener=urlopen, ini=None, timeout=15, lang="en"):
    """So OLHA a ultima release (nao baixa nada), para o aviso ao abrir e o botao do menu.
    Devolve {'tag', 'current', 'newer', 'notes'} ou None quando nao da para saber: pasta de desenvolvimento (git),
    servidor de rede local configurado, sem internet, limite da API do GitHub, resposta estranha. O motivo fica em
    last_error (frase, detalhe) para o launcher mostrar (T-511)."""
    global last_error
    if (Path(root) / ".git").exists() or lan_server(root, ini):
        return None
    try:                                   # LBP v0.1 (T-161): sem repositorio = atualizacao automatica desligada
        repository(root, ini)
    except ValueError:
        last_error = ("Esta versão não procura atualizações sozinha: peça a versão nova a quem lhe mandou o pacote.", "")
        return None
    try:
        chan = channel(root, ini)
        rel = latest_release(api_base(root, ini), repository(root, ini), opener=opener, timeout=timeout, chan=chan)
        new = parse_version(rel.get("tag_name", ""))
        cur = parse_version(installed_version(_release_path(root)))
    except (OSError, ValueError) as e:
        last_error = (explain(e), f"{type(e).__name__}: {e}")
        file_log(root, "consulta falhou: " + last_error[1])
        return None
    last_error = None
    return {"tag": "v" + ver_str(new), "current": "v" + ver_str(cur), "newer": is_newer(new, cur, chan), "channel": chan,
            "notes": notes_summary(rel.get("body"), lang)}


def wait_for_game(root, log, running=None, minutes=10, poll=2.0, sleep=None, clock=None):
    '''T-532: o jogo aberto trava a troca dos arquivos. Em vez de recusar, avisa e espera ele fechar (ate 'minutes').'''
    running = running or (lambda: core.running_games(root))
    sleep, clock = sleep or time.sleep, clock or time.monotonic
    t0, warned = clock(), False
    while running():
        if not warned:
            log(_t("O jogo está aberto: feche-o para terminar a atualização (espero até {m} min).").format(m=minutes))
            warned = True
        if clock() - t0 > minutes * 60:
            raise CheckError(M_GAME_OPEN, f"o jogo continuou aberto por {minutes} min")
        sleep(poll)


def free_space_ok(root, size):
    '''Espaco para o zip + a copia extraida + o backup da troca (3x o zip, no minimo 100 MB).'''
    need = max(3 * int(size or 0), 100 << 20)
    free = shutil.disk_usage(Path(root)).free
    if free < need:
        raise CheckError(M_NO_SPACE, f"livre {free >> 20} MB, preciso de ~{need >> 20} MB")


class _Retry:
    '''on_retry do download: escreve as linhas no log (e na tela).'''

    def __init__(self, log):
        self.log = log

    def __call__(self, n, m, wait, e):
        self.log(_t("Conexão falhou ({erro}). Nova tentativa {n} de {m} em {s} s...").format(
            erro=f"{type(e).__name__}: {e}"[:120], n=n, m=m, s=wait))

    def resumed(self, got):
        self.log(_t("Continuando o download de onde parou ({mb:.1f} MB já baixados)...").format(mb=got / 1048576))

    def restarted(self):
        self.log(_t("O servidor ignorou o pedido de continuar; baixando de novo do começo."))


def run_github(root=core.ROOT, log=print, progress=None, opener=urlopen, ini=None, game_running=None, sleep=None,
               game_wait_min=10, retries=3):
    '''Procura a ultima release no GitHub e aplica se for mais nova. Devolve (aplicados, mensagem, precisa_recompilar).
    Qualquer falha sai como CheckError (frase traduzivel + detalhe tecnico) e fica em user\\logs\\atualizador.log;
    o kit nunca fica pela metade (apply_zip e atomico).'''
    root = Path(root)
    log = _tee(root, log)
    api, repo = api_base(root, ini), repository(root, ini)
    log(_t("Procurando atualizações em github.com/{repo} ...").format(repo=repo))
    tmpdir = root / "user" / "atualizacao_tmp"
    keep = False
    try:
        try:
            chan = channel(root, ini)
            rel = latest_release(api, repo, opener=opener, chan=chan)
            new = parse_version(rel.get("tag_name", ""))
            cur = parse_version(installed_version(_release_path(root)))
            if not is_newer(new, cur, chan):
                log(f"versao instalada v{ver_str(cur)}; a mais nova e v{ver_str(new)} (canal {chan}): nada a fazer")
                return [], "Você está na versão mais recente.", False
            zasset, sasset = pick_assets(rel, api, repo)
            name = zasset["name"]
            size = int(zasset.get("size") or 0)
            free_space_ok(root, size)
            sums_path, zpath = tmpdir / SUMS_NAME, tmpdir / name
            retry = _Retry(log)
            try:
                download(sasset["browser_download_url"], sums_path, opener=opener, timeout=DOWNLOAD_TIMEOUT, retries=retries, sleep=sleep, on_retry=retry)
                sums = parse_sums(sums_path.read_text(encoding="utf-8", errors="replace"))
                if name not in sums:
                    raise ValueError(f"{SUMS_NAME} da release não tem o hash de {name}")
                log(_t("Baixando {nome} ...").format(nome=name))
                got = download(zasset["browser_download_url"], zpath, opener=opener, timeout=DOWNLOAD_TIMEOUT, retries=retries, sleep=sleep, on_retry=retry,
                               progress=(lambda g, t: progress(1, 1, g, t)) if progress else None,
                               expect_size=size or None)
            except (OSError, http.client.HTTPException) as e:
                keep = _retryable(e) and (tmpdir / (SUMS_NAME)).exists()      # a parte baixada fica para o proximo clique continuar
                raise
            if got != sums[name]:
                zpath.unlink(missing_ok=True)
                raise CheckError(M_SHA, f"{name}: veio {got[:16]}..., a lista diz {sums[name][:16]}...")
            wait_for_game(root, log, game_running, minutes=game_wait_min, sleep=sleep)
            log(_t("Aplicando {nome} ...").format(nome=name))
            try:
                files = apply_zip(zpath, root, kit=True)
            except ValueError as e:
                raise CheckError(M_BADPKG, str(e)) from e
        except CheckError as e:
            file_log(root, "ERRO: " + e.detail)
            raise
        except (OSError, ValueError, zipfile.BadZipFile, http.client.HTTPException) as e:
            err = fail(e, f"github.com/{repo}")
            file_log(root, "ERRO: " + err.detail)
            raise err from e
    finally:
        if not keep:
            shutil.rmtree(tmpdir, ignore_errors=True)
    tag = "v" + ver_str(new)
    mark_applied(tag, root)
    log(_t("  {n} arquivo(s).").format(n=len(files)))
    return [tag], "Pronto: {n} atualização(ões) aplicada(s).", needs_rebuild(files)


# ------------------------------------------------------------------ detalhes e teste de conexao (T-532)
def _mask(url):
    return re.sub(r"//[^/@\s]+@", "//***@", str(url))


def proxies():
    '''Proxy que o urllib vai usar: variaveis http(s)_proxy ou o do Windows (registro); {} = direto. Sem PAC/WPAD.'''
    try:
        return {k: _mask(v) for k, v in urllib.request.getproxies().items()}
    except Exception:
        return {}


def system_info(root=core.ROOT, ini=None):
    '''Linhas com o que ajuda a entender uma falha: versao, Python/OpenSSL, proxy, relogio, repositorio.'''
    import platform
    try:
        repo = repository(root, ini)
    except ValueError as e:
        repo = f"inválido ({e})"
    px = proxies()
    return [f"Launcher {installed_version(_release_path(root))} | Python {sys.version.split()[0]} | {ssl.OPENSSL_VERSION}",
            f"Windows: {platform.platform()}",
            f"Relógio do PC: {datetime.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %z')}",
            f"Repositório: {repo} | API: {api_base(root, ini)}",
            "Proxy: " + (", ".join(f"{k}={v}" for k, v in sorted(px.items())) if px else "nenhum (conexão direta)"),
            "Certificado extra (SSL_CERT_FILE): " + (os.environ.get("SSL_CERT_FILE") or "nenhum")] + list(ssl_log[-5:])


def details_text(root=core.ROOT, error=None, ini=None, tail=40):
    '''Texto do botao 'Copiar detalhes': o sistema, o erro e o fim de user\\logs\\atualizador.log. Sem senhas nem arquivos do jogo.'''
    out = system_info(root, ini)
    if error:
        out += ["", "Erro: " + str(getattr(error, "detail", error))]
    try:
        lines = log_path(root).read_text(encoding="utf-8", errors="replace").splitlines()[-tail:]
    except OSError:
        lines = []
    return "\n".join(out + ["", f"--- {LOG_NAME} (últimas {len(lines)} linhas) ---"] + lines)


def test_connection(root=core.ROOT, opener=urlopen, ini=None, timeout=8, resolve=None, now=None):
    '''Mostra POR QUE a atualizacao nao chega: DNS, proxy, HTTPS na API, plano B, relogio do PC e o download.
    Devolve (ok, linhas, veredito). Nada e baixado alem de 1 byte do zip.'''
    resolve = resolve or socket.getaddrinfo
    now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))
    lines, bad = list(system_info(root, ini)), []

    def add(ok, text):
        lines.append(("OK  " if ok else "FALHOU  ") + text)
        if not ok:
            bad.append(text)

    try:
        repo, api = repository(root, ini), api_base(root, ini)
    except ValueError as e:
        add(False, str(e))
        return False, lines, str(e)
    host = urllib.parse.urlparse(api).hostname or ""
    try:
        resolve(host, urllib.parse.urlparse(api).port or 443)
        add(True, f"endereço {host} encontrado (DNS)")
    except OSError as e:
        add(False, f"{explain(e)} ({type(e).__name__}: {e})")
        return False, lines, explain(e)
    rel, skew = None, None
    try:
        for url in (f"{api}/repos/{repo}/releases?per_page=10", f"{api}/repos/{repo}/releases/latest"):
            try:                  # T-283: a lista conta pre-release; sem lista (404, servidor de teste), o /latest
                with _open(opener, url, timeout) as r:
                    hdr = r.headers if getattr(r, "headers", None) is not None else {}
                    remaining = hdr.get("X-RateLimit-Remaining")
                    date = hdr.get("Date")
                    data = json.loads(r.read().decode("utf-8", errors="replace"))
            except urllib.error.HTTPError as e:
                if e.code != 404 or url.endswith("/latest"):
                    raise
                continue
            rel = _pick_release(data, exp=False) if isinstance(data, list) else data
            break
        if isinstance(data, list) and rel is None and api == GITHUB_API:
            add(True, "API do GitHub respondeu, ainda sem a lista de versões (o plano B abaixo procura)" +   # T-284
                (f" (consultas restantes nesta hora: {remaining})" if remaining else ""))
        elif not isinstance(rel, dict) or "tag_name" not in rel:
            raise ValueError("resposta sem tag_name")
        else:
            add(True, f"API do GitHub respondeu: última versão {rel['tag_name']}" +
                (f" (consultas restantes nesta hora: {remaining})" if remaining else ""))
        if date:
            try:
                skew = abs((now() - email.utils.parsedate_to_datetime(date)).total_seconds())
            except (TypeError, ValueError):
                skew = None
    except (OSError, ValueError, http.client.HTTPException) as e:
        rel = None
        add(False, f"{explain(e)} (API: {type(e).__name__}: {e})")
        if _clock_error(e):
            lines.append("DICA  " + M_CLOCK)
    if api == GITHUB_API:
        try:
            try:          # T-284: o atom ve pre-release; o /releases/latest do site nao
                alt = latest_release_web(repo, WEB, opener=opener, timeout=timeout, atom=True, exp=False)
            except (OSError, ValueError, http.client.HTTPException):
                alt = latest_release_web(repo, WEB, opener=opener, timeout=timeout)
            add(True, f"plano B (github.com) respondeu: última versão {alt['tag_name']}")
            rel = rel or alt
        except (OSError, ValueError, http.client.HTTPException) as e:
            add(False, f"{explain(e)} (plano B: {type(e).__name__}: {e})")
    if skew is not None:
        if skew > 300:
            add(False, f"o relógio deste PC difere {int(skew // 60)} min do servidor: {M_CLOCK}")
        else:
            add(True, f"relógio do PC confere com o servidor (diferença de {int(skew)} s)")
    if rel:
        try:
            zasset, _sums = pick_assets(rel, api, repo)
            req = urllib.request.Request(zasset["browser_download_url"], headers={"User-Agent": "LBPPort-Launcher", "Range": "bytes=0-0"})
            with opener(req, timeout=timeout) as r:
                final = urllib.parse.urlparse(r.geturl()).netloc if hasattr(r, "geturl") else ""
                r.read(1)
            add(True, "download do zip funciona" + (f" (veio de {final})" if final else ""))
        except (OSError, ValueError, http.client.HTTPException) as e:
            add(False, f"{explain(e)} (download: {type(e).__name__}: {e})")
    verdict = "Conexão com o GitHub: tudo certo." if not bad else explain_text(bad[0])
    file_log(root, "teste de conexão: " + ("OK" if not bad else "; ".join(bad)[:400]))
    return (not bad), lines, verdict


def explain_text(line):
    '''A parte 'frase' de uma linha de falha do teste (antes do parenteses tecnico).'''
    return line.split(" (", 1)[0] if " (" in line else line



# ------------------------------------------------------------------ rede local (desenvolvimento)
def parse_list(text):
    """Nomes de pacote de pacotes.txt, na ordem. So nomes simples .zip (nada de pasta ou caminho)."""
    out = []
    for line in text.splitlines():
        name = line.strip().split()[0] if line.strip() else ""
        if not name or name.startswith("#"):
            continue
        if not NAME_OK.fullmatch(name):
            raise ValueError(f"nome de pacote estranho no servidor: {name!r}")
        out.append(name)
    return out


def fetch_list(url, opener=urlopen, timeout=8):
    with opener(f"{url}/pacotes.txt", timeout=timeout) as r:
        return parse_list(r.read().decode("utf-8", errors="replace"))


def pending(names, root=core.ROOT):
    done = applied(root)
    return [n for n in names if n not in done]


def run_lan(url, root=core.ROOT, log=print, progress=None, opener=urlopen):
    log(f"Procurando atualizações em {url} ...")
    try:
        names = fetch_list(url, opener=opener)
    except (OSError, ValueError) as e:
        raise OSError(f"não achei o servidor de atualização da rede local ({url}): {e}.") from e
    todo = pending(names, root)
    if not todo:
        return [], "Já estava tudo atualizado.", False
    done, rebuild = [], False
    for i, name in enumerate(todo, 1):
        log(f"[{i}/{len(todo)}] Baixando {name} ...")
        z = Path(root) / "user" / name
        download(f"{url}/pacotes/{name}", z, opener=opener, gh=False,
                 progress=(lambda g, t, i=i: progress(i, len(todo), g, t)) if progress else None)
        log(f"[{i}/{len(todo)}] Aplicando {name} ...")
        try:
            files = apply_zip(z, root)
        finally:
            z.unlink(missing_ok=True)
        mark_applied(name, root)
        done.append(name)
        rebuild = worst_kind(rebuild, needs_rebuild(files))
        log(f"  {len(files)} arquivo(s).")
    return done, "Pronto: {n} atualização(ões) aplicada(s).", rebuild


def run(root=core.ROOT, log=print, progress=None, opener=urlopen, url=None, ini=None):
    """Procura e aplica. Devolve (aplicados, mensagem, precisa_recompilar). Levanta OSError/ValueError com texto para a tela."""
    if (Path(root) / ".git").exists():             # pasta de desenvolvimento: nunca extrai zip por cima do repositorio
        return [], "Esta é a pasta de desenvolvimento (git): atualize pelo git, não pelo launcher.", False
    lan = url or lan_server(root, ini)
    if lan:
        return run_lan(lan.rstrip("/"), root, log, progress, opener)
    return run_github(root, log, progress, opener, ini)
