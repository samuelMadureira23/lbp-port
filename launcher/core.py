"""Nucleo do launcher do port (T-257 = T-241 kit 'traga seu jogo' + T-256 opcoes de PC).

Sem interface aqui: so verificacoes, configuracao e montagem dos comandos, para os testes rodarem sem jogo e sem tkinter.
Nada do jogo e embutido: so os SHA-256 de referencia (impressoes digitais, nao o conteudo).
"""
import configparser
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:        # T-552: modulo irmao (tambem como launcher.core)
    sys.path.append(str(Path(__file__).resolve().parent))
import iso  # noqa: E402  (T-877: ISO do disco)
import llvm_portable  # noqa: E402
import msvc_portable  # noqa: E402
import ninja_portable  # noqa: E402  (T-161: Ninja do release oficial, sem winget)
import vcredist  # noqa: E402  (T-236: codigo da permissao recusada)
import cmake_portable  # noqa: E402  (T-161: CMake do release oficial, sem winget)

ROOT = Path(__file__).resolve().parent.parent          # pasta do port (a do Abrir Launcher.exe)
REF_FILE = Path(__file__).resolve().parent / "referencia.json"
PIPELINE_FILE = Path(__file__).resolve().parent / "kit_pipeline.json"
SETTINGS_FILE = ROOT / "port_settings.ini"
ELF_DEST = ROOT / "work" / "eboot" / "EBOOT_1.00_disc.elf"   # (All-Stars: disco 1.00; o LBP1 nao usa)
# T-300 (21/10: versao publica com o 1.12 + DLC): o update do PROPRIO usuario (pasta dev_hdd0/game/BCUS98472 do
# RPCS3, com o PARAM.SFO 01.12, o EBOOT.BIN do update, os .psarc do patch/DLC e os .edat de direito). O disco 1.00
# continua sendo a base (/dev_bdvd); o update entra por PORT_UPDATE_DIR e o exe do 1.12 e um build separado.
# LBP1 (T-161): o jogo digital NPUA80472 ja vem com a 01.30 na mesma pasta. O launcher reaproveita o caminho "update"
# do All-Stars (chaves '112' por dentro): pasta do update = pasta do jogo, ELF = o da 01.30 (686ad6a2...), exe = build\.
ELF112_DEST = ROOT / "work" / "eboot" / "EBOOT_01.30.elf"
BUILD112_DIRS = ("build", "jogo")                                 # jogo\ = copia portatil (T-411)
BUILD100_DIRS = ()
USER_DIR = ROOT / "user"            # como no port do GoW3: saves, cache e logs do usuario (manter ao atualizar)
STATE_FILE = USER_DIR / "launcher.json"

# T-921 (25/11, URGENTE v0.6): a bateria de testes gravava no user\ da pasta REAL onde roda. Na raiz do PC de
# desenvolvimento essa pasta e a do usuario: as 04:36 o user\launcher.json dele virou {assistente_feito, idioma_launcher,
# game_dir} (sem update_dir/versao: o JOGAR caiu no 1.00) e o preparar.log/preparo_tempos.txt viraram os de um Preparar
# simulado. Causa: threads do launcher (self.bg) que seguem depois do tearDown, quando os mock.patch de STATE_FILE/
# USER_DIR ja voltaram, e classes de teste que abrem o Preparar sem trocar a pasta dos logs. Trava: com o unittest
# carregado (o launcher de verdade nunca carrega; conferido), nada grava no user\ nem no port_settings.ini desta pasta.
# _PORT_ROOT nao e trocado pelos testes (eles trocam ROOT/STATE_FILE/USER_DIR). PORT_TESTS_WRITE_REAL=1 desliga.
_PORT_ROOT = ROOT


class RealUserWriteRefused(PermissionError):
    """T-921: teste tentando gravar no user\\ ou no port_settings.ini reais (OSError: quem ja trata disco cheio segue)."""


def guard_real_user_write(path):
    """T-921: recusa (RealUserWriteRefused) gravar no user\\ ou no port_settings.ini da pasta real durante os testes."""
    if "unittest" not in sys.modules or os.environ.get("PORT_TESTS_WRITE_REAL") == "1":
        return
    try:
        p = Path(path).resolve()
        user = (_PORT_ROOT / "user").resolve()
        ini = (_PORT_ROOT / "port_settings.ini").resolve()
    except (OSError, RuntimeError):
        return
    if p == user or user in p.parents or p == ini:
        raise RealUserWriteRefused(f"teste gravando no {p} real (T-921): troque STATE_FILE/USER_DIR/SETTINGS_FILE "
                                   "ou espere as threads do launcher antes do tearDown")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def reference():
    return load_json(REF_FILE)


# ---------------------------------------------------------------- aba (a): preparar com o seu jogo

def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def parse_sfo(path):
    """Le um PARAM.SFO do PS3 e devolve {chave: valor} (texto ou inteiro)."""
    return parse_sfo_bytes(Path(path).read_bytes())


def parse_sfo_bytes(data):
    """O mesmo que parse_sfo, a partir dos bytes (T-877: o PARAM.SFO lido de dentro da ISO)."""
    if len(data) < 20 or data[:4] != b"\x00PSF":
        raise ValueError("nao e um PARAM.SFO (assinatura \\0PSF ausente)")
    try:                                           # T-677/B3: SFO cortado (copia pela metade) = ValueError, nao struct.error
        _ver, key_start, data_start, count = struct.unpack_from("<IIII", data, 4)
        out = {}
        for i in range(count):
            key_off, fmt, length, _max_len, data_off = struct.unpack_from("<HHIII", data, 20 + 16 * i)
            k0 = key_start + key_off
            key = data[k0:data.index(b"\x00", k0)].decode("ascii", "replace")
            raw = data[data_start + data_off:data_start + data_off + length]
            if fmt == 0x0404:
                out[key] = struct.unpack("<I", raw[:4])[0]
            else:
                out[key] = raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
    except struct.error as e:
        raise ValueError(f"PARAM.SFO cortado ou estragado ({e})") from None
    return out


# LBP1 (T-161): so existe a versao digital americana (NPUA80472, titulo HG em dev_hdd0/game). GAME_TITLE = DIGITAL_TITLE:
# toda pasta do jogo segue o caminho digital (licenca .rap da pessoa).
GAME_TITLE = "NPUA80472"
DIGITAL_TITLE = "NPUA80472"       # = digital.TITLE


def game_sfo(p):
    """PARAM.SFO da pasta do jogo (disco ou digital) como dict, ou {} se nao der para ler."""
    try:
        return parse_sfo(find_game_files(p)[0])
    except (OSError, ValueError, TypeError):
        return {}


def is_game_dir(p):
    """Pasta do jogo certo (PARAM.SFO do NPUA80472, o LBP1 digital americano, + USRDIR/EBOOT.BIN). Nao le o EBOOT (e rapido).
    T-677: mora aqui (o prep.py usa o mesmo) para o menu (status) e o PREPARAR (prep.plan) usarem a mesma regra."""
    return game_sfo(p).get("TITLE_ID") in (GAME_TITLE, DIGITAL_TITLE)


def is_digital_dir(p):
    """T-878: a pasta e a do jogo digital (NPUA80472, sem PS3_GAME; no LBP1 GAME_TITLE e DIGITAL_TITLE sao o mesmo)."""
    return game_sfo(p).get("TITLE_ID") == DIGITAL_TITLE


def digital_has_112(game_dir, ref=None):
    """T-878: a pasta digital ja tem a 01.30 por cima (o PS3 e o RPCS3 instalam a atualizacao da versao digital DENTRO da
    pasta do jogo). Ai ela mesma e a pasta da atualizacao: nada a baixar."""
    ref = ref or reference()
    s = game_sfo(game_dir)
    return s.get("TITLE_ID") == DIGITAL_TITLE and s.get("APP_VER") == ref.get("update_app_ver", "01.30")


def update_title_for(game_dir):
    """O codigo da atualizacao que serve a esta pasta (no LBP1 so ha o NPUA80472; a 01.30 e a do digital)."""
    return DIGITAL_TITLE if is_digital_dir(game_dir) else GAME_TITLE


def sony_ref_for(title, ref=None):
    """Os pinos da atualizacao da Sony para este codigo (no LBP1, update_pkgs_digital = os pacotes ate a 01.30, se houver)."""
    ref = ref or reference()
    if title == DIGITAL_TITLE:
        return dict(ref, title_id=DIGITAL_TITLE, update_pkgs=ref.get("update_pkgs_digital", []))
    return ref


def digital_rif(root=None):
    """A licenca da pessoa (user/licenca, gravada pelo assistente) ja convertida para o EBOOT digital, ou None.
    So na memoria: quem chama nao guarda, nao mostra e nao manda para log."""
    import digital
    import rap as rapmod
    r = digital.load_rap(root)
    return rapmod.rap_to_rif(r) if r else None


def normalize_game_dir(d):
    """T-677: escolheu a propria pasta PS3_GAME: a pasta do jogo e a de cima (o build usa {game}\\PS3_GAME\\ICON0.PNG e o
    jogo monta PS3_VFS_ROOT nela; antes saia PS3_GAME\\PS3_GAME e o exe ficava sem o icone e com outro SHA)."""
    if not d:
        return d
    p = Path(str(d).strip())
    if p.name.upper() == "PS3_GAME" and (p / "PARAM.SFO").is_file() and not (p / "PS3_GAME").is_dir():
        return str(p.parent)
    return str(p)


def find_game_files(game_dir):
    """Aceita a pasta do jogo (com PS3_GAME) ou a propria PS3_GAME. Devolve (sfo, eboot) ou levanta erro claro."""
    g = Path(game_dir)
    base = g / "PS3_GAME" if (g / "PS3_GAME").is_dir() else g
    sfo, eboot = base / "PARAM.SFO", base / "USRDIR" / "EBOOT.BIN"
    if not sfo.is_file():
        raise FileNotFoundError(f"nao achei PARAM.SFO em {base}")
    if not eboot.is_file():
        raise FileNotFoundError(f"nao achei USRDIR\\EBOOT.BIN em {base}")
    return sfo, eboot


def game_art(game_dir):
    """Arte do launcher (T-267) lida do JOGO DO USUARIO, na hora: nada disso vem no pacote (AGENTS.md secao 8).
    {'icon': ICON0.PNG (logo 320x176), 'roster': PIC0.PNG (elenco, com transparencia), 'bg': PIC1.PNG (fundo 1920x1080)};
    so as que existirem. Sem pasta valida = {} e o launcher usa o visual neutro."""
    if not game_dir:
        return {}
    g = Path(game_dir)
    base = g / "PS3_GAME" if (g / "PS3_GAME").is_dir() else g
    names = {"icon": "ICON0.PNG", "roster": "PIC0.PNG", "bg": "PIC1.PNG"}
    return {k: base / n for k, n in names.items() if (base / n).is_file()}


def check_game(game_dir, ref=None, hasher=sha256_file):
    """Confere titulo e versao (PARAM.SFO) e o SHA do EBOOT.BIN contra o disco BCUS98472 1.00. Devolve (ok, linhas)."""
    ref = ref or reference()
    lines, ok = [], True
    try:
        sfo, eboot = find_game_files(game_dir)
    except FileNotFoundError as e:
        return False, [f"ERRO: {e}"]
    try:
        info = parse_sfo(sfo)
    except ValueError as e:
        return False, [f"ERRO: {e}"]
    title_id, ver = info.get("TITLE_ID", "?"), info.get("APP_VER", info.get("VERSION", "?"))
    if title_id == DIGITAL_TITLE:                 # T-878 etapa 5: a digital confere com a licenca da pessoa
        return check_digital_game(game_dir)
    lines.append(f"Jogo: {info.get('TITLE', '?')}  |  codigo {title_id}  |  versao {ver}")
    if title_id != ref["title_id"]:
        ok = False
        lines.append(f"ERRO: o codigo e {title_id}; este port e do {ref['title_id']} (jogo digital americano).")
    sha = hasher(eboot)
    if sha == ref["eboot_sha256"]:
        lines.append("OK: EBOOT.BIN igual ao da versão 01.30 usado no port.")
    else:
        ok = False
        lines.append(f"ERRO: EBOOT.BIN diferente da versão 01.30 (SHA {sha[:16]}...). Escolha a pasta do jogo "
                     "(a 01.30 já vem nela).")        # T-182: o texto antigo falava de DISCO e dos botoes 7 e 8 do All-Stars
    return ok, lines


def check_digital_game(game_dir, root=None):
    """T-878 etapa 5: a pasta digital (NPUA80316) com a licenca que o assistente guardou em user/licenca. A licenca so e
    usada na memoria; as linhas nunca a mostram (digital.check). Devolve (ok, linhas) como check_game."""
    import digital
    ok, rows, _st = digital.check(game_dir, digital.load_rap(root))
    lines = [("OK: " if r_ok else "ERRO: ") + text.format(**fields) for r_ok, text, fields in rows]
    if not ok and _st == digital.NEEDS_RAP:
        lines.append("ERRO: refaca o assistente (Avancado -> Refazer configuracao inicial) e escolha a sua licenca .rap.")
    return ok, lines


def default_elf_for(game_dir):
    """Onde o RPCS3 costuma gravar o EBOOT decriptado (mesma pasta, extensao .elf)."""
    try:
        _sfo, eboot = find_game_files(game_dir)
    except FileNotFoundError:
        return None
    for cand in (eboot.with_suffix(".elf"), eboot.with_name("EBOOT.elf")):
        if cand.is_file():
            return cand
    return None


def check_update(update_dir, ref=None, title=None):
    """Confere a pasta do update 1.12 (+ DLC) do usuario: PARAM.SFO do titulo certo na versao 01.12 e USRDIR/EBOOT.BIN.
    Lista o conteudo de DLC achado (so para informar; o jogo testa cada direito pelo .edat). Devolve (ok, linhas).
    title (T-878): o codigo esperado (o do jogo escolhido; a digital NPUA80316 tem a sua propria 1.12)."""
    ref = ref or reference()
    if title:
        ref = dict(ref, title_id=title)
    d = Path(update_dir or "")
    sfo, usr = d / "PARAM.SFO", d / "USRDIR"
    if not update_dir or not sfo.is_file() or not (usr / "EBOOT.BIN").is_file():
        return False, ["ERRO: escolha a pasta do update (no RPCS3: dev_hdd0/game/NPUA80472, com PARAM.SFO e USRDIR/EBOOT.BIN)."]
    try:
        info = parse_sfo(sfo)
    except ValueError as e:
        return False, [f"ERRO: {e}"]
    tid, ver = info.get("TITLE_ID", "?"), info.get("APP_VER", "?")
    lines = [f"Update: codigo {tid}  |  versao {ver}"]
    if tid != ref["title_id"]:
        return False, lines + [f"ERRO: o update e do {tid}; este port e do {ref['title_id']}."]
    want = ref.get("update_app_ver", "01.30")
    if ver != want:
        return False, lines + [f"ERRO: versao {ver}; o port suporta o update {want}."]
    c = dlc_counts(d)
    lines.append(f"OK: update {want} conferido.")
    lines.append(f"DLC achado: {c['lutadores']} lutador(es), {c['fases']} fase(s), {c['edat']} arquivo(s) de direito (.edat).")
    return True, lines


def dlc_counts(update_dir):
    """Lutadores e fases de DLC (.psarc em USRDIR) e direitos (.edat em USRDIR, com subpastas: entitlements/**, T-513)."""
    usr = Path(update_dir) / "USRDIR"
    if not usr.is_dir():
        return {"lutadores": 0, "fases": 0, "edat": 0}
    names = {p.name.lower() for p in usr.iterdir() if p.is_file()}
    return {"lutadores": sum(1 for n in names if n.endswith("_char_setup.psarc")),
            "fases": sum(1 for n in ("heavenlysword.psarc", "medievil.psarc") if n in names),
            "edat": sum(1 for p in usr.rglob("*") if p.suffix.lower() == ".edat" and p.is_file())}


def default_elf112_for(update_dir):
    """Onde o RPCS3 grava o EBOOT do update decriptado (USRDIR/EBOOT.elf)."""
    if not update_dir:
        return None
    usr = Path(update_dir) / "USRDIR"
    for cand in (usr / "EBOOT.elf", usr / "EBOOT.ELF"):
        if cand.is_file():
            return cand
    return None


ELF112_DIGITAL_KEY = "elf112_sha256_digital"


def elf_shas(key, ref=None):
    """Os SHA-256 aceitos para o ELF 'key' (T-878 etapa 3): o 1.12 da versao digital NPUA80316 (24 bytes fora do codigo
    diferentes do de disco, docs/VERSAO_DIGITAL.md) vale como a MESMA 1.12. O 1.00 digital nao entra (o port usa a 1.12)."""
    ref = ref or reference()
    out = [ref[key]]
    if key == "elf112_sha256" and ref.get(ELF112_DIGITAL_KEY):
        out.append(ref[ELF112_DIGITAL_KEY])
    return out


def check_and_copy_elf(elf_path, ref=None, hasher=sha256_file, dest=ELF_DEST, key="elf_sha256"):
    """Confere o .elf decriptado (key = elf_sha256 do disco 1.00 ou elf112_sha256 do update) e copia para work/eboot."""
    ref = ref or reference()
    if not elf_path or not Path(elf_path).is_file():
        return False, ["ERRO: escolha o EBOOT decriptado (.elf) que o RPCS3 gerou."]
    sha = hasher(elf_path)
    if sha not in elf_shas(key, ref):
        which = "da versão 01.30 (USRDIR/EBOOT.BIN da pasta do update)" if key == "elf112_sha256" else "da versão 01.30"
        return False, [f"ERRO: o .elf nao e o esperado (SHA {sha[:16]}...). Decripte o EBOOT.BIN {which} de novo."]
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(elf_path, dest)
    return True, [f"OK: ELF conferido e copiado para {Path(dest).relative_to(ROOT) if ROOT in Path(dest).parents else dest}."]


def eboot_bin_for(folder, update=False):
    """T-437: o EBOOT.BIN que o launcher decripta sozinho. Disco: <jogo>/PS3_GAME/USRDIR; update: <pasta>/USRDIR."""
    try:
        if update:
            p = Path(folder) / "USRDIR" / "EBOOT.BIN"
        else:
            p = find_game_files(folder)[1]
    except (FileNotFoundError, TypeError):
        return None
    return p if p.is_file() else None


def decrypt_eboot(eboot_bin, ref=None, dest=ELF_DEST, key="elf_sha256", progress=None, decrypt=None, rif=None):
    """T-437: decripta o EBOOT.BIN (SELF) sozinho, sem RPCS3 nem firmware (launcher/selfdec.py), e so grava o .elf em
    work/eboot se o SHA-256 bater com o esperado (key = elf_sha256 do disco 1.00 ou elf112_sha256 do update 1.12).
    Mesmo formato de check_and_copy_elf: (ok, linhas). Se falhar, o caminho do RPCS3 (DECRYPT_GUIDE) segue valendo.
    rif = a licenca da pessoa (so na memoria), so para o EBOOT da versao digital (T-878)."""
    import selfdec
    ref = ref or reference()
    decrypt = decrypt or selfdec.decrypt_file
    which = "versão 01.30" if key == "elf112_sha256" else "versão 01.30"
    if not eboot_bin or not Path(eboot_bin).is_file():
        return False, [f"ERRO: nao achei o EBOOT.BIN do {which}."]
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    shas = elf_shas(key, ref)
    try:
        if rif is None:
            decrypt(eboot_bin, dest, shas if len(shas) > 1 else shas[0], progress)
        else:
            decrypt(eboot_bin, dest, shas, progress, rif=rif)
    except selfdec.SelfError as e:
        return False, [f"ERRO: nao consegui decriptar o EBOOT.BIN do {which} sozinho ({e}).",
                       "Plano B: decripte no RPCS3 (veja 'Como decriptar') e escolha o .elf."]
    except OSError as e:
        return False, [f"ERRO: falha ao ler/gravar o EBOOT ({e}).", "Plano B: decripte no RPCS3 (veja 'Como decriptar')."]
    shown = Path(dest).relative_to(ROOT) if ROOT in Path(dest).parents else dest
    return True, [f"OK: EBOOT.BIN do {which} decriptado sozinho em {time.monotonic() - t0:.1f} s (SHA conferido) -> {shown}."]


DECRYPT_GUIDE = (
    "Como decriptar o EBOOT com o SEU RPCS3 (o port nao faz isso por voce):\n"
    "  1. Abra o RPCS3 (com o firmware do PS3 instalado nele).\n"
    "  2. Menu Utilities > Decrypt PS3 Binaries.\n"
    "  3. Escolha o EBOOT.BIN da pasta do jogo (NPUA80472\\USRDIR\\EBOOT.BIN).\n"
    "  4. O RPCS3 grava o EBOOT.elf na mesma pasta. Volte aqui e clique em 'Reler o jogo'."
)


VS_NEEDED = "18"      # T-519/T-527: scripts/build.bat aceita o VS 18 (2026) com C++, qualquer edicao; o 17 (2022) nao foi provado
VS_NOTE = ("Você já tem o Visual Studio {versao} neste PC, mas o port só foi testado com o Visual Studio 2026 "
           "(versão 18). O Build Tools 2026 é instalado ao lado, sem mexer no que você já tem.")


def installed_vs(run=subprocess.run, env=None):
    """T-519: [(versao_maior, pasta)] dos Visual Studio instalados (vswhere do proprio instalador da Microsoft)."""
    env = env or os.environ
    vswhere = Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    try:
        if not vswhere.is_file():
            return []
        r = run([str(vswhere), "-all", "-products", "*", "-format", "json", "-utf8"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        items = json.loads(r.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    return [(str(i.get("installationVersion", "")).split(".")[0], i.get("installationPath", "")) for i in items
            if isinstance(i, dict) and i.get("installationVersion")]


def vs_note(found=None):
    """A frase para quem tem outro Visual Studio (ex. o 2022) e nao o 18: por que o launcher instala outro. None se nao precisa."""
    found = installed_vs() if found is None else found
    vers = sorted({v for v, _p in found if v and v != VS_NEEDED}, reverse=True)
    if not vers or any(v == VS_NEEDED for v, _p in found):
        return None
    names = {"17": "2022 (17)", "16": "2019 (16)", "15": "2017 (15)"}
    return VS_NOTE, {"versao": ", ".join(names.get(v, v) for v in vers)}


VCVARS_DEFAULT = r"C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
VC_COMPONENT = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"


def vcvars_path(env=None, exists=os.path.exists, run=subprocess.run):
    """T-527: o vcvars64.bat que o scripts/build.bat vai usar, pelo MESMO criterio dele: PORT_VCVARS64; senao o vswhere
    (VS 18+ com C++, qualquer edicao: Build Tools, Community, Professional, Enterprise; PORT_VS_MIN muda o minimo);
    senao o Build Tools 18 no caminho padrao. None = nao tem."""
    env = env or os.environ
    own = env.get("PORT_VCVARS64")
    if own:
        return own if exists(own) else None
    vswhere = env.get("PORT_VSWHERE") or str(Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
                                              / "Microsoft Visual Studio" / "Installer" / "vswhere.exe")
    if exists(vswhere):
        try:
            r = run([vswhere, "-latest", "-products", "*", "-version", env.get("PORT_VS_MIN") or "18.0",
                     "-requires", VC_COMPONENT, "-property", "installationPath"], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in (r.stdout or "").splitlines():
                if line.strip():
                    vc = str(Path(line.strip()) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat")
                    if exists(vc):
                        return vc
                    break
        except (OSError, subprocess.SubprocessError):
            pass
    return VCVARS_DEFAULT if exists(VCVARS_DEFAULT) else None


ROTEIRO_KIT = ROOT / "kit" / "ninja_v112" / "roteiro.ninja.in"


def cmake_optional(env, state, vs_found, portable_ready, exists=os.path.exists, roteiro=ROTEIRO_KIT):
    """T-569: a 1.12 compila sem CMake pelo roteiro do ninja do kit (scripts/build.bat, PORT_ROTEIRO), que so vale com as
    pecas portateis do MSVC. Entao o CMake nao e preciso quando: o kit traz o roteiro, a versao e a 1.12 (nao a 1.00 nem
    o update pulado) e o build vai usar as pecas portateis (ja instaladas, ou o VS nao esta la e elas vao ser baixadas;
    PORT_MSVC_WINGET=1 = o VS do winget, que precisa do CMake)."""
    st = state or {}
    if st.get("versao") == "1.00" or st.get("update_pulado") or env.get("PORT_MSVC_WINGET") == "1":
        return False
    return bool(exists(str(roteiro))) and (portable_ready or not vs_found)


def build_rc_dir(env=None, exists=os.path.exists):
    """T-676: a pasta de onde o scripts/build.bat tira llvm-rc/llvm-mt (a MESMA regra dele): o LLVM portatil se tem
    clang-cl, senao PORT_LLVM_FULL (padrao C:\\Program Files\\LLVM). Sem os dois ali, o build.bat larga as pecas
    portateis do MSVC e procura o Visual Studio."""
    env = os.environ if env is None else env
    llvm = llvm_portable.default_dir(env)
    if llvm and exists(os.path.join(llvm, "bin", "clang-cl.exe")):
        return os.path.join(llvm, "bin")
    return os.path.join(env.get("PORT_LLVM_FULL") or r"C:\Program Files\LLVM", "bin")


def check_tools(env=None, which=shutil.which, exists=os.path.exists, vcvars=None, state=None):
    """O que o build precisa no PC (so verifica; nao instala nada). Devolve lista de (nome, ok, dica).
    state = o estado do launcher (versao do jogo): com a 1.12 e o roteiro do ninja o CMake e dispensado (T-569)."""
    env = env or os.environ
    # T-236: so conta o que a receita acha (receita/montar_trem.py toolchain + step_env): a pasta PORT_*, a portatil pronta
    # ou UM lugar fixo. Aceitar outro VS/LLVM/Ninja daria "pronto" aqui e "ferramenta faltando" na montagem.
    if vcvars is not None:
        vs_found = vcvars is not False
    else:
        vs_found = not env.get("PORT_MSVC") and bool(exists(env.get("PORT_VCVARS64") or VCVARS_DEFAULT))
    portable_ready = msvc_portable.is_ready(msvc_portable.default_dir(env))
    vc_ok = vs_found or portable_ready                                      # T-569: as pecas portateis no lugar do VS
    cmake_ok = ((not env.get("PORT_CMAKE") and (bool(which("cmake")) or exists(r"C:\Program Files\CMake\bin\cmake.exe")))
                or cmake_portable.is_ready(cmake_portable.default_dir(env), exists))
    cmake_tip = "instale o CMake"
    if not cmake_ok and cmake_optional(env, state, vs_found, portable_ready, exists):
        cmake_ok, cmake_tip = True, "não precisa: a 01.30 compila pelo roteiro do ninja do kit"
    llvm_dir = os.path.join(env.get("PORT_LLVM") or r"C:\Program Files\LLVM", "bin")
    llvm_ok = (all(exists(os.path.join(llvm_dir, n + ".exe")) for n in ("clang-cl", "lld-link", "llvm-lib", "llvm-rc", "llvm-mt"))
               or llvm_portable.is_ready(llvm_portable.default_dir(env), exists))
    res = [
        ("Python 3", True, "ja esta rodando este launcher"),
        # T-569: o jogo e a ferramenta de shaders sao /MD (MSVCP140/VCRUNTIME140); o VS Build Tools trazia o runtime,
        # as pecas portateis nao (VM limpa 08/11: "VCRUNTIME140.dll nao foi encontrado" no PSASBR-shaders.exe)
        (VCREDIST_NAME, vcredist_ok(exists=exists), "instale o 'Microsoft Visual C++ Redistributable' (x64)"),
        ("Visual Studio Build Tools (C++ x64)", vc_ok, "instale 'Build Tools for Visual Studio' com 'Desenvolvimento para desktop com C++'"),
        ("LLVM (clang-cl)", llvm_ok, "instale o LLVM para Windows"),
        ("CMake", cmake_ok, cmake_tip),
        ("Ninja", (not env.get("PORT_NINJA") and bool(which("ninja")))
         or ninja_portable.is_ready(ninja_portable.default_dir(env), exists), "instale o Ninja"),
    ]
    return res


def pipeline_steps(path=PIPELINE_FILE, versions=("100",)):
    """Passos de geracao/compilacao (lift PPU, lift SPU, build). Os ainda sem comando ficam como 'pendente'.
    versions: '100' (disco) e/ou '112' (update). T-558: do 1.00 o 1.12 so reaproveita os 3 jobs SPU e o audio (o lift_spu);
    o passo 'pula_com': '100' (lift_spu_comum) faz so isso quando o 1.00 nao e montado junto, e sai da lista quando e."""
    vs = tuple(versions)
    return [s for s in load_json(path)["steps"]
            if s.get("versao", "100") in vs and not (s.get("pula_com") and s["pula_com"] in vs)]


def pipeline_versions(root=ROOT, state=None):
    """Versoes a gerar (T-558): com o ELF do update conferido (work/eboot/EBOOT_01.30.elf) so o 1.12, que e o unico
    que o JOGAR abre; senao (ou com o update pulado, ou Avancado -> Versao do jogo = 1.00) so o 1.00."""
    st = state or {}
    if st.get("update_pulado") or st.get("versao") == "1.00":
        return ("100",)
    return ("112",) if (Path(root) / "work" / "eboot" / ELF112_DEST.name).is_file() else ("100",)


def step_command(step, root=ROOT, game_dir="", update_dir=""):
    """Comando de um passo com {root}, {py}, {game} (pasta do jogo do usuario; a receita do LBP le o USRDIR) e {update}
    (T-268: o update 01.30 baixado a parte, user/sony_update/NPUA80472; vazio = ja esta no jogo) trocados;
    None se o passo ainda esta pendente."""
    cmd = step.get("cmd")
    if not cmd or step.get("pendente"):
        return None
    return [c.replace("{root}", str(root)).replace("{py}", console_python()).replace("{game}", str(game_dir or ""))
            .replace("{update}", str(update_dir or "")) for c in cmd]


_CMD_SPECIAL = set(' 	&()^|<>,;=%!"')


def popen_command(cmd):
    r"""T-593 (issue #2): um passo ["cmd", "/c", <bat>, args...] vira a linha 'cmd /d /s /c ""<bat>" args"'. Em lista, o
    subprocess passa 'cmd /c "<kit>\scripts\build.bat" Release'; com & ( ) no caminho o cmd tira as aspas (regra do /c
    sem /s) e parte a linha no &. Com /s ele tira so o par de fora e cada argumento fica com as suas aspas. Outros passos
    (python ...) seguem em lista."""
    if os.name != "nt" or not isinstance(cmd, (list, tuple)) or len(cmd) < 3             or str(cmd[0]).lower() not in ("cmd", "cmd.exe") or str(cmd[1]).lower() != "/c":
        return cmd
    q = lambda a: '"%s"' % a if (not a or _CMD_SPECIAL & set(a)) else a
    return 'cmd /d /s /c "%s"' % " ".join(q(str(a)) for a in cmd[2:])


def console_python(py=None):
    """T-434: o launcher roda em pythonw.exe; os passos da montagem usam o python.exe da mesma instalacao (o launcher os
    abre sem janela e le a saida). Um pythonw filho cujos filhos nao tem saida ligada fica com sys.stderr = None e quebra
    no primeiro sys.stderr.write (VM limpa, 02/11: 'Gerar o codigo das SPUs' parava com codigo 1 e sem mensagem)."""
    p = Path(py or sys.executable)
    if p.name.lower() == "pythonw.exe" and p.with_name("python.exe").is_file():
        return str(p.with_name("python.exe"))
    return str(p)


def step_env(step, game_dir, base=None, root=ROOT):
    """Ambiente de um passo: o do processo + o 'env' do passo com {game} = pasta do jogo do usuario. O build usa
    PORT_ICON_PNG = <jogo>\\PS3_GAME\\ICON0.PNG (icone do PSASBR.exe vindo do disco DELE; sem ele o SHA muda)."""
    env = dict(os.environ if base is None else base)
    # UTF-8 sempre: com outro idioma do Windows o lifter quebra ao gravar o travessao dos comentarios. O work/ oficial foi
    # gerado em cp1252 (travessao = 0x97): so os comentarios diferem do que o kit gera, o codigo e' o mesmo (T-368)
    env.setdefault("PYTHONUTF8", "1")
    # T-161 (LBP1): a receita do trem (T-162) acha as ferramentas portateis por estas pastas (sem PATH, sem winget):
    # PORT_LLVM/bin/clang-cl.exe, PORT_MSVC/env.bat, PORT_NINJA/ninja.exe, PORT_CMAKE/bin/cmake.exe
    # So a pasta portatil que esta PRONTA: num PC com o VS/LLVM do sistema (os portateis nem sao baixados) a receita usa
    # os do sistema; passar a pasta vazia a faria procurar um env.bat que nao existe.
    for k, mod in (("PORT_LLVM", llvm_portable), ("PORT_MSVC", msvc_portable), ("PORT_NINJA", ninja_portable),
                   ("PORT_CMAKE", cmake_portable)):
        d = mod.default_dir(env)
        if d and k not in env and mod.is_ready(d):
            env[k] = d
    # T-878: a pasta da versao digital nao tem PS3_GAME (PARAM.SFO, ICON0.PNG e USRDIR ficam na raiz)
    flat = bool(game_dir) and not (Path(game_dir) / "PS3_GAME").is_dir() and (Path(game_dir) / "PARAM.SFO").is_file()
    for k, v in (step.get("env") or {}).items():   # {py} (T-569): o python.exe do launcher (o roteiro do ninja usa)
        if flat:
            v = v.replace("{game}\\PS3_GAME\\", "{game}\\")
        env[k] = v.replace("{game}", str(game_dir or "")).replace("{root}", str(root)).replace("{py}", console_python())
    return env


# T-253: a impressao digital da montagem (gen/impressao.json da receita). O que decide o online e o mesmo lift e os mesmos
# nativos de SPU (licao do All-Stars, T-634): diferente da referencia = AVISO; so o SHA do exe diferente = INFO (T-251).
IMPRESSAO_IGUAL = "Montagem igual à referência (mesmo código do jogo traduzido): joga online com quem tem a mesma versão do kit."
IMPRESSAO_DIFERENTE = ("AVISO: a montagem saiu diferente da referência em {lista}: o online com quem tem a referência pode "
                       "dessincronizar. Clique em Relatar problema.")


def impressao(root=ROOT, tr=lambda s: s):
    """(nivel, linhas): nivel None (sem montagem), 'INFO' ou 'AVISO'; a 1a linha e a frase, o resto e tecnico."""
    try:
        d = json.loads((Path(root) / "build" / "gen" / "impressao.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, []
    h = d.get("hashes") or {}
    nat = sorted(k for k in h if k.startswith("nativo_") or k == "lacos_spluid")
    nat_sha = hashlib.sha256("".join(f"{k}={h[k]};" for k in nat).encode()).hexdigest() if nat else "?"
    dif = d.get("diferencas") or []
    linhas = [tr(IMPRESSAO_DIFERENTE).format(lista=", ".join(dif)) if dif else tr(IMPRESSAO_IGUAL),
              f"kit {d.get('versao_kit') or '?'}, trem {d.get('trem') or '?'} (ps3recomp {d.get('ps3recomp') or '?'}, "
              f"lbp-ps3 {d.get('lbp-ps3') or '?'})",
              f"lift PPU {h.get('lift_ppu', '?')[:16]}, arvore SPU {h.get('arvore_spu', '?')[:16]}, nativos SPU "
              f"{nat_sha[:16]} ({len(nat)}; lacos do spluid: {d.get('lacos') or '?'})",
              f"exe {str(d.get('exe') or '?')[:16]} (referencia {str(d.get('exe_referencia') or '?')[:16]}; muda com o compilador)"]
    return ("AVISO" if dif else "INFO"), linhas


def check_exe(exe_path, ref=None, hasher=sha256_file):
    ref = ref or reference()
    if not Path(exe_path).is_file():
        return False, [f"ERRO: nao achei {exe_path} (o build terminou?)"]
    sha = hasher(exe_path)
    if not ref.get("exe_reprodutivel", True):
        return True, [f"INFO: exe gerado (SHA {sha[:16]}...). A versao de referencia ainda nao e "
                      "reprodutivel, entao o SHA nao pode ser comparado nesta versao do kit."]
    if sha == ref["exe_sha256"]:
        return True, [f"OK: o seu {Path(exe_path).name} e IGUAL ao de referencia."]
    # T-251 (02/12): "mesma build" = mesma versao do kit (codigo + receita); o SHA muda com o compilador do PC
    return True, [f"INFO: exe montado com a versao {_versao_kit()} do kit (SHA {sha[:16]}...; o PC de referencia deu "
                  f"{ref['exe_sha256'][:16]}...). O SHA muda com a versao do compilador; joga online com quem tem a mesma versao do kit."]


def _versao_kit():
    try:
        return json.loads((Path(__file__).parent / "release.json").read_text(encoding="utf-8")).get("version") or "?"
    except (OSError, ValueError):
        return "?"


# ---------------------------------------------------------------- aba (b): opcoes de PC

# idioma do sistema do PS3 (CELL_SYSUTIL_LANG_*, libs/system/cellSysutil.h; claude-int #4538: 2 = frances, 3 = espanhol).
# Sem a chave o port usa 1 (ingles EUA). Disco 1.00 (claude-int #4597): ingles, espanhol e frances; o texto em portugues
# vem com o conteudo do update 1.12 (o RPCS3 de referencia, que tem o 1.12, mostra PT-BR); no 1.00 o PT-BR cai no ingles.
# T-258 (lbp-imagem-t170 no 83790fd7, coord 02/12): 7 = texto e narracao em portugues (de Portugal); 17 cai no ingles.
GAME_LANGS = {"Inglês (EUA)": "1", "Espanhol": "3", "Francês": "2", "Português (Portugal)": "7"}
GAME_LANGS_ANTIGOS = {"Português (Brasil)": "Português (Portugal)"}     # ini de antes da T-258

# T-908: [controles] jogador1..4 (valor no ini -> nome na tela); o cellPad aceita os mesmos valores
PLAYER_DEVICES = {"auto": "Automático", "teclado": "Teclado", "controle1": "Controle 1", "controle2": "Controle 2",
                  "controle3": "Controle 3", "controle4": "Controle 4"}

# T-851/T-911: "Carregamento rapido". O padrao (nao/sim) e decisao do usuario: trocar so esta linha.
CARGA_RAPIDA_PADRAO = "sim"
CARGA_RAPIDA_ENV = {"PORT_LOAD_FAST": "1", "LWCOND_REAL": "1"}

# chave do ini -> (rotulo, valores possiveis, padrao, variavel que o port ja le hoje ou None = 'em breve')
try:                                                    # T-182: "1080p (1,5x)" atras de identidade.RECURSOS["res_1080p"]
    from identidade import RECURSOS as _REC
    _RES_1080P = bool(_REC.get("res_1080p"))
except Exception:
    _RES_1080P = False

SETTINGS = [
    # Graficos (docs/OPCOES_PC.md + coordenador #4387). Sem limite de fps (coordenador 20/10): a logica e por quadro; 120 aceleraria e 30 deixaria a luta em camera lenta.
    ("video", "resolucao_interna", "Resolução interna",
     ["720p (1x)", "1440p (2x)", "4K (3x)"] + (["1080p (1,5x)"] if _RES_1080P else []), "720p (1x)", "RSX_RES_SCALE"),
    ("video", "modo_janela", "Janela / sem borda / tela cheia", ["janela", "sem_borda", "tela_cheia"], "janela", "PORT_WINDOW"),
    ("video", "vsync", "VSync", ["0", "1"], "0", "RSX_VSYNC"),
    # T-587 (09/11): limite de fps = o relogio de vblank do port (RSX_FPS_LIMIT). A logica e por quadro: 120/144
    # aceleram a luta e 30 a deixa em camera lenta (o launcher avisa); no online/LAN o jogo fica sempre em 60 (play_env).
    ("video", "limite_fps", "Limite de fps", ["60", "30"], "60", "RSX_FPS_LIMIT"),
    # T-690/T-688: taxa nativa. O port precisa de DUAS chaves iguais: PORT_LOGIC_HZ (logica) e RSX_FPS_LIMIT (relogio);
    # so uma delas = jogo acelerado ou quadro repetido. settings_env poe as duas, sempre com o mesmo valor.
    # 13/11: o 144 SAIU. 26/11 (T-949): o 120 deixa de ser experimental ("testado o suficiente");
    # ficam o aviso de camera lenta (PC que nao sustenta 120) e a regra do online (mesma Taxa; IP do amigo = 60).
    ("video", "taxa", "Taxa de atualização", ["60", "120"], "60", "PORT_LOGIC_HZ"),
    # na_tela = overlay de fps/frametime do claude-gpu (T-260, F9 alterna no jogo); o titulo da janela sempre mostra o fps
    # overlay do claude-gpu (#4749): RSX_OVERLAY=1 so fps | 2 fps + grafico | 3 completo; RSX_OVERLAY_POS = canto
    ("video", "mostrar_fps", "Mostrar fps", ["titulo", "so_fps", "fps_grafico", "completo"], "titulo", "RSX_OVERLAY"),
    ("video", "posicao_fps", "Canto do fps na tela", ["tl", "tr", "bl", "br"], "tl", "RSX_OVERLAY_POS"),
    # T-728 (14/11): painel de rede (ping e conexao) na partida online, ligado/desligado e canto como o fps.
    # O runtime (T-712) le RSX_NET_OVERLAY / RSX_NET_OVERLAY_POS, senao port_settings.ini [video] mostrar_rede/posicao_rede.
    ("video", "mostrar_rede", "Mostrar rede (ping e conexão)", ["nao", "sim"], "nao", "RSX_NET_OVERLAY"),
    ("video", "posicao_rede", "Canto da rede na tela", ["tl", "tr", "bl", "br"], "tr", "RSX_NET_OVERLAY_POS"),
    # T-731: aviso de troféu estilo PS3 (T-729). O runtime lê RSX_TROPHY_NOTICE=0|1, senão port_settings.ini [video] avisos_trofeu
    ("video", "avisos_trofeu", "Avisos de troféu", ["sim", "nao"], "sim", "RSX_TROPHY_NOTICE"),
    ("video", "anisotropia", "Filtro anisotrópico", ["desligado", "4x", "8x", "16x"], "desligado", "RSX_ANISO"),
    ("video", "antisserrilhado", "Antisserrilhado", ["desligado", "FXAA"], "desligado", "RSX_FXAA"),
    ("video", "nitidez", "Nitidez", ["0", "25", "50", "75", "100"], "0", "RSX_SHARPEN"),     # CAS em %
    # T-752 (Vulkan V5): d3d12 = padrao = sem a chave; vulkan cai sozinho para o D3D12 se nao subir (main.cpp)
    # T-850 (18/11): oculto até a seleção Vulkan estar integrada; manter o código para a frente própria.
    # ("video", "backend", "Backend gráfico", ["d3d12", "vulkan"], "d3d12", "RSX_BACKEND"),
    # Abertura e carregamento (T-846, pedido do usuario: grupo proprio, pagina Carregamento; docs/CARGA_RAPIDA.md)
    # T-911 (issue #7): o runtime (PORT_SKIP_INTRO=1, game_hacks.cpp) troca a tela de carga do boot (aviso + logos) pela tela
    # de carga simples do jogo: a abertura nao roda e o PRESS START vem quando a carga acaba (versao desconhecida = abertura
    # normal). So local, antes de qualquer rede: o online nao muda. Padrao desligado.
    # Ate a T-846 a chave ficava em [video] pular_abertura: load_settings le de la se [carga] ainda nao existe (MOVED).
    # v0.6 (24/11): UMA opcao de abertura. Desligada (padrao) = como no PS3: avisos, logos e o filme de abertura
    # (PORT_INTRO_MOVIE=1: main.cpp poe SAIL_SKIP_MOVIES=0; o filme toca pelo FFmpeg do kit, T-903). Ligada = direto ao
    # PRESS START (PORT_SKIP_INTRO=1, T-911), sem o filme do boot; o filme do titulo parado toca nos dois casos (o
    # PORT_INTRO_MOVIE=1 vai sempre). O 'Pular o filme de abertura' ([carga] pular_filme) saiu: ver
    # RETIRED (migracao) em load_settings.
    ("carga", "pular_abertura", "Pular a abertura (direto ao PRESS START)", ["nao", "sim"], "nao", "PORT_SKIP_INTRO"),
    # T-846: PORT_LOAD_FAST=1 encurta o sono de 10 ms da fila de carga do jogo FORA da luta (game_hacks.cpp).
    # T-851/T-911: junto vai LWCOND_REAL=1 (lwcond de verdade no runtime, T-643; o stub dormia 1 ms a cada espera das threads
    # de disco do jogo): carga da luta 19-23 s -> 3-4 s, PRESS START 4,8 s. O padrao da opcao e CARGA_RAPIDA_PADRAO.
    ("carga", "carga_rapida", "Carregamento rápido", ["nao", "sim"], CARGA_RAPIDA_PADRAO, "PORT_LOAD_FAST"),
    # T-846: guarda o cache de disco do jogo (user\cache\<tag>) entre partidas se o jogo fechou direito (marca gravada
    # pelo runtime no fechamento, PS3_HDD1_CLEAN_MARK); sem a marca apaga como sempre (T-219). launch_game cuida disso.
    ("carga", "guardar_cache", "Guardar cache entre partidas", ["nao", "sim"], "nao", "PS3_HDD1_CLEAN_MARK"),
    # Controles / audio / sistema
    # tipo de controle (claude-int T-273): auto = DS4/DualSense por HID primeiro, Xbox/XInput nas portas que sobrarem
    ("controles", "tipo", "Tipo de controle", ["auto", "ds4", "ds5", "xbox"], "auto", "PAD_TYPE"),
    ("controles", "keymap", "Arquivo de teclas (teclado)", None, "", "PAD_KEYMAP_FILE"),
    # T-916 (25/11, pedido de um jogador) + T-926: os icones de botao do PS3 no jogo viram as teclas do teclado ou os
    # botoes do controle do Xbox 360. auto = segue o ultimo usado (teclado = as teclas, controle XInput = Xbox 360,
    # DualShock/DualSense = os do PS3); teclado / xbox / playstation = sempre esses. Era [controles] icones_teclado
    # (liga/desliga): MOVED + LEGACY levam o valor antigo. O runtime le direto do ini (o F3 grava la). Sem chave no env.
    ("controles", "icones", "Ícones de botão no jogo", ["auto", "teclado", "xbox", "playstation"], "auto", "RSX_BTN_ICONS"),
    # T-924 (25/11): o teclado com DOIS mapas, como um jogo de PC: nos menus, na pausa e na tela de resultado as
    # setas/WASD navegam, Enter confirma, Esc volta e Tab e o START (o espaco nao confirma); na luta, o mapa de luta de
    # sempre. desliga = o mapa de luta em tudo (como antes). O cellPad le direto do ini (o F3 grava la); sem chave no env.
    ("controles", "teclado_menu", "Teclado no menu", ["liga", "desliga"], "liga", "PAD_KB_MENU"),
    # T-946 (26/11): nem todo mundo quer o mouse/teclado sempre mexendo no menu. mouse_menus: desliga = o mouse nao
    # seleciona nem clica nada no jogo e o cursor fica escondido (rsx_host_mouse.h). teclado_sempre: desliga = como antes
    # da T-931 (com controle no jogador 1, o teclado so comanda se for de um jogador). Padrao liga; sem chave = liga. O
    # runtime le direto do ini e o F3 (Controles > Teclado e mouse) grava la, na hora; sem chave no env.
    # T-953 (27/11): o padrao do mouse_menus passa a ser DESLIGADO enquanto o mouse e polido. Como a v0.6.1
    # gravava todas as chaves ao salvar, um "liga" so vale com mouse_menus_escolha = sim (MOUSE_CHOSEN; o F3 grava igual).
    ("controles", "mouse_menus", "Mouse nos menus", ["liga", "desliga"], "desliga", None),
    ("controles", "teclado_sempre", "Teclado sempre nos menus", ["liga", "desliga"], "liga", None),
    # T-908 (24/11): quem e o jogador 1..4. auto = como sempre, mas um controle so vira jogador quando e USADO
    # (um parado ou virtual, do Parsec/Steam, nao segura o P1); teclado / controleN = escolha fixa (controleN = o
    # N-esimo controle conectado). O cellPad le direto o port_settings.ini; o F3 (Controles > Jogadores) grava as mesmas
    # chaves. Sem variavel de ambiente.
    *[("controles", f"jogador{n}", f"Jogador {n}", list(PLAYER_DEVICES), "auto", None) for n in range(1, 5)],
    # T-936 (revisao T-933 L21 26/11): o 'Som: ligado/mudo' saiu; o Volume virou uma barra de 0 a 100 (0 = mudo).
    # Migracao: [audio] som = mudo (do launcher antigo ou do F3, que ainda grava assim) vira volume 0 em load_settings.
    # 0 = PORT_AUDIO_VOLUME=0 (silencio no cellAudio; o F3 ainda pode subir o volume no jogo, o PORT_AUDIO_MUTE=1 nao deixava).
    ("audio", "volume", "Volume", [str(n) for n in range(0, 101, 5)], "100", "PORT_AUDIO_VOLUME"),   # claude-int #4709
    ("idioma", "jogo", "Idioma do jogo", list(GAME_LANGS), "Inglês (EUA)", "PS3_SYSTEM_LANG"),
    # nick do online (20/10): o runtime le PS3_NP_ONLINE_ID (np_psnr.c); sala e IP ficam no menu F3
    ("online", "nick", "Seu apelido", None, "", "PS3_NP_ONLINE_ID"),
    # T-411: botao 'Jogar online' do launcher (launcher/online.py). So entram no jogo pelo botao: settings_env ignora
    ("online", "amigo_ip", "IP do amigo", None, "", "PS3_NET_LAN_PEERS"),
    ("online", "meu_ip", "Meu IP", None, "", "PS3_NET_LAN_IP"),
    # T-621: servidor de salas (host:porta); vazio = salas da rede (LAN/Radmin) como antes. So o botao online usa
    ("online", "servidor_salas", "Servidor de salas", None, "", "PORT_SALAS"),
    # LBP1 (T-161): IP do host do online (Radmin 26.x.x.x, tambem no proprio host; 127.0.0.1 so no laboratorio). So o JOGAR ONLINE usa (online.lbp_env)
    ("online", "host_ip", "IP do host", None, "", "PORT_LBP_HOST"),
    # T-168: apelido do amigo em cujo jogo entrar (liga PS3_ONLINE_JOIN no runtime). So o JOGAR ONLINE usa.
    ("online", "join", "Entrar no jogo de", None, "", "PS3_ONLINE_JOIN"),
    # T-742 (15/11, fantasma do respawn 60x120 da T-740): liga o log de diagnostico do online na proxima partida
    # (NET_DIAG_ENV). Nao muda o jogo: so escreve mais no user\logs\last_run.log, que o jogador manda pelo Relatar problema
    ("online", "log_diag", "Log de diagnóstico do online", ["nao", "sim"], "nao", "PORT_NET_DIAG"),
]

# T-742: as chaves do log de diagnostico (todas so escrevem no log): pacotes da rede com os 48 primeiros bytes (sysNet.c),
# fila de eventos a cada 20 mil eventos (sys_event.c), contadores da IA por Hz (ia_hz.cpp, a 60 so conta), regras da
# partida (game_hacks.cpp) e o estado da sala (PORT_LAN_LOG, que o jogo com apelido ja liga)
NET_DIAG_ENV = {"PS3_NET_TRACE": "1", "PS3_NET_DUMP": "48", "PS3_EVQSTAT": "20000", "PORT_IA_HZ_STATS": "1",
                "PORT_MATCH_LOG": "1", "PORT_LAN_LOG": "1",
                "PORT_RESPAWN_LOG": "1"}   # T-740: morte/renascimento por slot (respawn_trace.cpp; exe sem ele ignora)


def valid_nick(nick):
    """Mesma regra do runtime (np_psnr.c clean_online_id): 3 a 16 letras, digitos, - ou _, comecando por letra."""
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{2,15}", nick or ""))

# nome legivel de cada valor na tela (o ini guarda o valor interno; T-267). O que nao estiver aqui aparece como esta.
OPT_LABELS = {
    ("video", "modo_janela"): {"janela": "Janela", "sem_borda": "Sem borda", "tela_cheia": "Tela cheia"},
    ("video", "vsync"): {"0": "Desligado", "1": "Ligado"},
    ("video", "limite_fps"): {"60": "60 (padrão)", "30": "30 (luta em câmera lenta)"},
    ("video", "taxa"): {"60": "60 (padrão, igual ao PS3)", "120": "120 (mais fluido)"},
    ("video", "mostrar_fps"): {"titulo": "Só no título da janela", "so_fps": "Na tela: só fps",
                               "fps_grafico": "Na tela: fps + gráfico", "completo": "Na tela: completo"},
    ("video", "posicao_fps"): {"tl": "Superior esquerdo", "tr": "Superior direito", "bl": "Inferior esquerdo",
                               "br": "Inferior direito"},
    ("video", "mostrar_rede"): {"nao": "Desligado", "sim": "Ligado"},
    ("online", "log_diag"): {"nao": "Desligado", "sim": "Ligado"},
    ("video", "posicao_rede"): {"tl": "Superior esquerdo", "tr": "Superior direito", "bl": "Inferior esquerdo",
                                "br": "Inferior direito"},
    ("video", "avisos_trofeu"): {"sim": "Ligado", "nao": "Desligado"},
    ("carga", "pular_abertura"): {"nao": "Desligado", "sim": "Ligado"},
    ("carga", "carga_rapida"): {"nao": "Desligado", "sim": "Ligado"},
    ("carga", "guardar_cache"): {"nao": "Desligado", "sim": "Ligado"},
    ("video", "anisotropia"): {"desligado": "Desligado"},
    ("video", "antisserrilhado"): {"desligado": "Desligado"},
    ("video", "nitidez"): {"0": "Desligada"},
    ("video", "backend"): {"d3d12": "Direct3D 12 (padrão)", "vulkan": "Vulkan (experimental)"},
    ("controles", "tipo"): {"auto": "Automático", "ds4": "DualShock 4", "ds5": "DualSense (PS5)", "xbox": "Xbox / XInput"},
    ("controles", "icones"): {"auto": "Automático (o último usado)", "teclado": "Sempre as teclas",
                              "xbox": "Sempre os botões do Xbox 360", "playstation": "Sempre os botões do PS3"},
    ("controles", "teclado_menu"): {"liga": "Enter confirma, Esc volta", "desliga": "Igual à luta"},   # T-924
    ("controles", "mouse_menus"): {"liga": "Ligado", "desliga": "Desligado"},       # T-946
    ("controles", "teclado_sempre"): {"liga": "Ligado", "desliga": "Desligado"},    # T-946
    **{("controles", f"jogador{n}"): PLAYER_DEVICES for n in range(1, 5)},   # T-908
    # idioma do jogo: o ini guarda o proprio nome; o rotulo traduzido (em ingles "French") precisa voltar a ele (T-365)
    ("idioma", "jogo"): {n: n for n in GAME_LANGS},
}


def display_value(sec, key, value, t=lambda s: s):
    return t(OPT_LABELS.get((sec, key), {}).get(value, value))


def stored_value(sec, key, label, t=lambda s: s):
    for v, lbl in OPT_LABELS.get((sec, key), {}).items():
        if label in (lbl, t(lbl)):
            return v
    return label


# T-905: o RSX_RES_SCALE do port aceita meios (1,5 = 1080p de 720p: 1920x1080 exato); o exe sem a T-905 le "1.5" como 1
# (720p), igual a antes, ate ser montado de novo
# 4K (3x) cai a ~14,6 fps no LBP (30/11): sai da lista de escolha, mas quem ja tem a opcao salva continua com ela
# (load_settings/settings_env nao mudam) e a ve na lista enquanto estiver escolhida.
RES_HIDDEN = {"4K (3x)"}


def visible_opts(sec, key, opts, current=None):
    if (sec, key) != ("video", "resolucao_interna") or not opts:
        return opts
    return [o for o in opts if o not in RES_HIDDEN or o == current]


RES_SCALE = {"720p (1x)": None, "1440p (2x)": "2", "4K (3x)": "3", "1080p (1,5x)": "1.5"}


# valores do ini de versoes anteriores -> atuais (o 'na_tela' de antes era o painel completo)
LEGACY = {("video", "limite_fps"): {"120": "60", "144": "60"},   # T-690: 120/144 aceleravam a luta; cai para 60 (a Taxa de atualizacao e o caminho)
          ("video", "taxa"): {"144": "60"},   # 13/11: o 144 saiu da v0.4.6; ini com 144 volta para 60 ao abrir

          ("video", "mostrar_fps"): {"na_tela": "completo", "nao": "titulo"}, ("video", "antisserrilhado"): {"SMAA": "FXAA"},
          ("controles", "icones"): {"liga": "teclado", "desliga": "playstation"}}   # T-926: valores do icones_teclado
OVERLAY_MODES = {"so_fps": "1", "fps_grafico": "2", "completo": "3"}


_WRITE_LOCK = threading.Lock()


def atomic_write(path, text, tries=10):
    """Grava o texto inteiro ou nada: escreve num .tmp ao lado e troca (um ini/json pela metade quebra o launcher).
    T-671: .tmp de nome unico (mkstemp) e uma gravacao por vez no processo: duas threads salvando o launcher.json se
    atropelavam no mesmo .tmp (PermissionError/FileNotFoundError); o replace espera o antivirus/indexador por instantes."""
    path = Path(path)
    guard_real_user_write(path)                         # T-921
    with _WRITE_LOCK:
        fd, name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
        tmp = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            for i in range(tries):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError:
                    if i == tries - 1:
                        raise
                    time.sleep(0.05)
        except OSError:                             # T-514: sem permissao nao deixa o .tmp para tras
            try:
                tmp.unlink()
            except OSError:
                pass
            raise


def kill_tree(pid):
    """T-671: fecha um processo e os filhos dele (cmd -> ninja -> clang-cl) ao fechar o launcher no meio da montagem."""
    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        pass


def single_instance(name=None, wait=1.5):
    """T-671: um launcher por vez nesta pasta do kit (dois montavam no mesmo build/ e um desfazia a atualizacao do outro).
    Devolve o handle do mutex (guardar ate o fim) ou None se outro launcher desta pasta esta aberto depois de 'wait' s
    (o relancar depois de uma atualizacao espera o antigo fechar). Fora do Windows: sempre deixa abrir."""
    if os.name != "nt":
        return True
    import ctypes
    import hashlib
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    name = name or "LBPPortLauncher_" + hashlib.sha1(str(ROOT).lower().encode("utf-8")).hexdigest()[:16]
    end = time.time() + wait
    while True:
        h = k.CreateMutexW(None, False, name)
        if h and ctypes.get_last_error() != 183:     # 183 = ERROR_ALREADY_EXISTS
            return h
        if h:
            k.CloseHandle(h)
        if time.time() >= end:
            return None
        time.sleep(0.25)


def release_instance(h):
    if os.name == "nt" and h and h is not True:
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle(h)


# T-846: opcoes que mudaram de secao no ini -> onde ficavam antes. load_settings le o lugar antigo enquanto o novo nao
# existe (o valor salvo do usuario continua valendo) e save_settings apaga a chave antiga ao gravar a nova.
MOVED = {("carga", "pular_abertura"): ("video", "pular_abertura"),
         ("controles", "icones"): ("controles", "icones_teclado")}   # T-926: a opcao dos icones ganhou o Xbox 360

# v0.6: opcoes que SAIRAM do launcher. save_settings apaga a chave do ini. Migracao do 'Pular o filme de abertura':
# quem tinha o filme pulado (pular_filme=sim) e a abertura normal passa a ter 'Pular a abertura' ligado (o filme segue
# pulado; os avisos e logos tambem passam a ser pulados). Quem ja tinha 'Pular a abertura' ligado nao muda.
RETIRED = (("carga", "pular_filme"),
           ("audio", "som"))     # T-936: som = mudo vira volume 0 (load_settings); a chave sai do ini ao salvar


MOUSE_KEY = ("controles", "mouse_menus")
MOUSE_CHOSEN = ("controles", "mouse_menus_escolha")     # T-953: marca de que o "liga" foi escolhido de proposito
CHOSEN_YES = ("sim", "liga", "1", "on")


def load_settings(path=None):
    path = path or SETTINGS_FILE
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(path, encoding="utf-8-sig")                 # T-514: o Bloco de Notas pode gravar com BOM
    except (configparser.Error, OSError, UnicodeError):      # ini quebrado: abre com os padroes (nao apaga o arquivo)
        cp = configparser.ConfigParser(interpolation=None)
    vals = {}
    for sec, key, _lbl, _opts, default, _env in SETTINGS:
        old = MOVED.get((sec, key))
        if old and not cp.has_option(sec, key) and cp.has_option(*old):
            default = cp.get(*old)
        v = cp.get(sec, key, fallback=default)
        vals[(sec, key)] = LEGACY.get((sec, key), {}).get(v, v)
    if vals.get(MOUSE_KEY) == "liga" and cp.get(*MOUSE_CHOSEN, fallback="").strip().lower() not in CHOSEN_YES:
        vals[MOUSE_KEY] = "desliga"                         # T-953: "liga" gravado sozinho pela v0.6.1, nao escolhido
    if cp.get("carga", "pular_filme", fallback="nao").strip() == "sim":     # RETIRED: o filme continua pulado
        vals[("carga", "pular_abertura")] = "sim"
    if cp.get("audio", "som", fallback="ligado").strip() == "mudo":         # RETIRED (T-936): o mudo continua mudo
        vals[("audio", "volume")] = "0"
    return vals


def merge_settings(loaded, mine, disk):
    """Vale a ULTIMA mudanca (coordenador #4717): o menu F3 do jogo grava no mesmo port_settings.ini. Ao salvar, o
    launcher grava so o que o usuario mudou nele desde que abriu (mine != loaded); o resto fica como esta no disco."""
    return {k: (mine[k] if mine.get(k) != loaded.get(k) else disk.get(k, mine[k])) for k in mine}


def save_settings(vals, path=None, extra=None):
    """Grava as opcoes do launcher PRESERVANDO o resto do ini (secoes/chaves do F3 e do cellPad, ex. [controle]).
    extra = {secao: {chave: valor}} para gravar junto (a pagina Controles)."""
    path = path or SETTINGS_FILE
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    if Path(path).is_file():
        try:
            cp.read(path, encoding="utf-8-sig")             # T-514: com BOM o parse falhava e o [controle]/apelido sumia
        except (configparser.Error, UnicodeError):
            cp = configparser.ConfigParser(interpolation=None); cp.optionxform = str
    for sec, items in (extra or {}).items():
        if cp.has_section(sec):
            cp.remove_section(sec)
        cp.add_section(sec)
        for k, v in items.items():
            cp.set(sec, k, str(v))
    for sec, key, _lbl, _opts, default, _env in SETTINGS:
        if not cp.has_section(sec):
            cp.add_section(sec)
        cp.set(sec, key, str(vals.get((sec, key), default)))
    if vals.get(MOUSE_KEY) == "liga":                       # T-953: so chega "liga" aqui se foi escolhido (load_settings)
        cp.set(*MOUSE_CHOSEN, "sim")
    for old in list(MOVED.values()) + list(RETIRED):        # T-846: a chave antiga sai (o valor ja foi para a nova)
        if cp.has_section(old[0]):
            cp.remove_option(*old)
    buf = io.StringIO()
    buf.write("; Opcoes do port (launcher T-257). As marcadas 'em breve' ainda nao sao lidas pelo jogo.\n")
    cp.write(buf)
    atomic_write(path, buf.getvalue())


LOGIC_HZ = ("120",)                    # T-690: o que liga PORT_LOGIC_HZ (+ RSX_FPS_LIMIT igual); 60 = sem as chaves
                                       # (13/11: o 144 saiu; so o 120, fora do experimental desde a T-949)
FPS_LIMITS = ("30",)      # T-587: o que gera RSX_FPS_LIMIT (60 = sem a chave)


# LBP1 (T-161): opcoes do All-Stars que nao valem no LBP (taxa/limite da luta, cargas, avisos de trofeu, rede da LAN,
# mouse/teclado de menu, jogadores do F3). Ficam no SETTINGS (o launcher.py ainda le as chaves), mas nao aparecem na tela
# e nao geram variavel no JOGAR.
HIDDEN_SETTINGS = {("video", "limite_fps"), ("video", "taxa"), ("video", "mostrar_rede"), ("video", "posicao_rede"),
                   ("video", "avisos_trofeu"), ("carga", "pular_abertura"), ("carga", "carga_rapida"),
                   ("carga", "guardar_cache"), ("controles", "icones"), ("controles", "teclado_menu"),
                   ("controles", "mouse_menus"), ("controles", "teclado_sempre"),
                   *[("controles", f"jogador{n}") for n in range(1, 5)],
                   ("online", "amigo_ip"), ("online", "meu_ip"), ("online", "servidor_salas"), ("online", "log_diag"),
                   ("online", "host_ip"), ("online", "join")}


# T-182 (item 3 de 30/11): a linha "Jogadores" fica pronta mas ESCONDIDA (identidade.RECURSOS["jogadores"] = False) ate o
# lbp-online entregar o PAD_JOGADORES no runtime (T-186). O formato do valor ainda NAO existe: esta funcao devolve {} e
# so passa a gerar a variavel quando PAD_JOGADORES_FORMATO for preenchido com o formato real (ex.: o texto que o cellPad.c
# vier a ler). Enquanto isso o ini [controles] jogador1..4 continua gravado e nada vai ao jogo.
PAD_JOGADORES_FORMATO = None


def pad_jogadores_env(vals):
    if not PAD_JOGADORES_FORMATO:
        return {}
    return {"PAD_JOGADORES": PAD_JOGADORES_FORMATO(vals)}


def settings_env(vals):
    """Traduz o ini para as variaveis que o port ja le (as 'em breve' nao geram nada)."""
    env = {}
    for sec, key, _lbl, _opts, default, var in SETTINGS:
        if (sec, key) in HIDDEN_SETTINGS:
            continue
        v = str(vals.get((sec, key), default))
        if var == "PS3_SYSTEM_LANG":
            v = GAME_LANGS_ANTIGOS.get(v, v)
        if var == "RSX_RES_SCALE" and RES_SCALE.get(v):
            env[var] = RES_SCALE[v]
        elif var == "RSX_ANISO" and v.endswith("x"):
            env[var] = v[:-1]          # T-258 (claude-gpu): RSX_ANISO=4/8/16; desligado = nao define
        elif var == "PORT_LOGIC_HZ" and v in LOGIC_HZ:
            env[var] = v
        elif var == "RSX_FPS_LIMIT" and v in FPS_LIMITS:
            env[var] = v               # T-587: 60 = padrao = sem a chave (o port fica em 59,94 Hz como sempre)
        elif var == "RSX_VSYNC":
            env[var] = "1" if v == "1" else "0"
        elif var == "PAD_KEYMAP_FILE" and v:
            env[var] = v
        elif var == "PAD_TYPE":
            pass                       # T-929: o tipo so da nome aos botoes; o PAD_TYPE filtrava os controles e um
                                       # DualSense ligado depois de escolher "Xbox" nao aparecia no jogo
        elif var == "PS3_NP_ONLINE_ID" and valid_nick(v):
            env[var] = v
        elif var == "PORT_AUDIO_VOLUME":
            env["PORT_AUDIO_MUTE"] = "0"   # T-936: o mudo e o volume 0 (o F3 consegue subir; com MUTE=1 nao)
            if v.isdigit() and v != "100":
                env[var] = v           # % linear no mixer (claude-int, T-191); 100 = padrao = sem a chave
        elif var == "RSX_OVERLAY" and v in OVERLAY_MODES:
            env[var] = OVERLAY_MODES[v]
        elif var == "RSX_OVERLAY_POS" and v in ("tr", "bl", "br"):
            env[var] = v               # tl = padrao = sem a chave
        elif var == "PORT_NET_DIAG" and v == "sim":
            env.update(NET_DIAG_ENV)   # T-742: nao = sem nenhuma (o PORT_NET_DIAG em si o exe nao le)
        elif var == "RSX_NET_OVERLAY" and v == "sim":
            env[var] = "1"             # nao = sem a chave (o ini decide; o F3 grava la)
        elif var == "RSX_NET_OVERLAY_POS" and v in ("tl", "bl", "br"):
            env[var] = v               # tr = padrao = sem a chave
        elif var == "RSX_TROPHY_NOTICE" and v == "nao":
            env[var] = "0"             # sim = padrao = sem a chave (o ini decide; o F3 grava la)
        elif var == "PORT_SKIP_INTRO":
            # v0.6: o filme fica sempre LIGADO no exe (PORT_INTRO_MOVIE=1, T-903): toca na abertura normal e no titulo
            # parado. Ligada, o PORT_SKIP_INTRO=1 (T-911) nao roda a abertura: o boot abre a tela de carga simples
            # (tabela por versao no exe; versao desconhecida = abertura normal) e cai no PRESS START; o filme do boot
            # e pulado e o do titulo parado continua igual (docs/CARGA_RAPIDA.md).
            env["PORT_INTRO_MOVIE"] = "1"
            if v == "sim":
                env[var] = "1"
        elif var == "PORT_LOAD_FAST" and v == "sim":
            env.update(CARGA_RAPIDA_ENV)   # T-846 + T-851: nao = sem as chaves (carga como no PS3)
        elif var == "RSX_FXAA" and v == "FXAA":
            env[var] = "1"
        elif var == "RSX_SHARPEN" and v.isdigit() and v != "0":
            env[var] = v
        elif var == "PS3_SYSTEM_LANG" and v in GAME_LANGS and v != default:
            env[var] = GAME_LANGS[v]   # padrao (ingles EUA) = sem a chave, como o port ja faz
        elif var == "PORT_WINDOW" and v != "janela":
            env[var] = v               # T-262: sem_borda / tela_cheia (janela = nao define)
        elif var == "RSX_BACKEND" and v == "vulkan":
            env[var] = v               # T-752: d3d12 = padrao = sem a chave
    if "PORT_LOGIC_HZ" in env:
        env["RSX_FPS_LIMIT"] = env["PORT_LOGIC_HZ"]   # T-690: sempre o par, e a taxa vence o "Limite de fps" antigo
    return env


def exe_reads(exe_path, names, reader=None):
    """Quais variaveis o exe realmente le: o nome aparece como texto no exe (getenv("RSX_ANISO")). Assim uma opcao
    so aparece 'ativo' quando o build instalado tem a chave (#4518: o ANISO aparecia ativo num exe sem ele).
    T-520: le so as secoes de dados do exe (os textos ficam no .rdata, ~2 MB), nao os ~190 MB de codigo: 0,01 s em vez
    de 0,9 s por chamada, e a janela abria com 4 chamadas."""
    try:
        if reader:
            data = _pe_data(reader(exe_path))
        else:
            with open(exe_path, "rb") as f:
                data = _pe_data_file(f)
    except OSError:
        return set()
    return {n for n in names if n and n.encode() + b"\0" in data}


_SCN_CODE = 0x20          # IMAGE_SCN_CNT_CODE


def _pe_sections(head):
    """[(inicio, tamanho, e_codigo)] das secoes de um PE (cabecalho em 'head'); None se nao for um PE."""
    if len(head) < 0x40 or head[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", head, 0x3C)[0]
    if pe + 24 > len(head) or head[pe:pe + 4] != b"PE\0\0":
        return None
    n, opt = struct.unpack_from("<H", head, pe + 6)[0], struct.unpack_from("<H", head, pe + 20)[0]
    base = pe + 24 + opt
    if base + 40 * n > len(head):
        return None
    out = []
    for i in range(n):
        _nm, _vs, _va, size, off = struct.unpack_from("<8sIIII", head, base + 40 * i)
        flags = struct.unpack_from("<I", head, base + 40 * i + 36)[0]
        out.append((off, size, bool(flags & _SCN_CODE)))
    return out


def _pe_data(data):
    if not isinstance(data, (bytes, bytearray)):      # reader de teste que devolve um conjunto de nomes
        return data
    secs = _pe_sections(data[:65536])
    if not secs:
        return data                                   # nao e PE (ou e estranho): procura no arquivo inteiro
    return b"\0".join(data[o:o + s] for o, s, code in secs if not code)


def _pe_data_file(f):
    head = f.read(65536)
    secs = _pe_sections(head)
    if not secs:
        return head + f.read()
    parts = []
    for o, s, code in secs:
        if not code:
            f.seek(o)
            parts.append(f.read(s))
    return b"\0".join(parts)


def option_state(var, supported):
    """'ativo' | 'próximo build' (o port ja tem, o exe instalado nao) | 'em breve' (o port ainda nao le).
    supported=None = sem exe para conferir (PC do amigo antes de compilar): vale o que o port tem."""
    if not var:
        return "em breve"
    if supported is None or var in supported:
        return "ativo"
    return "próximo build"


# ---------------------------------------------------------------- aba (c): jogar

LAN_COMMON = {"PS3_NET_ONLINE": "1", "PORT_LAN_LOG": "1", "PORT_LAN_UI_MODE": "8",
              "PORT_LAN_FORCE_ADMIT": "", "PORT_LAN_S204": ""}
LAN_HOST = {"PS3_NP_ONLINE_ID": "asbrA", "PORT_LAN": "host", "PORT_LAN_AT": "225", "PORT_LAN_FLAG_EARLY": "1",
            "PORT_LAN_JOIN": "",
            "PAD_SCRIPT": "100:0x0008,105:0x0008,185:0x2000,192:0x4000,320:0x4000,330:0x4000,345:0x0008,"
                          "360:0x0008,375:0x4000,390:0x4000,405:0x4000,420:0x0008"}
LAN_JOIN = {"PS3_NP_ONLINE_ID": "asbrB", "PORT_LAN": "join", "PORT_LAN_AT": "245", "PORT_LAN_FLAG_EARLY": "",
            "PORT_LAN_JOIN": "asbrA", "PORT_LAN_JOIN_AT": "265",
            "PAD_SCRIPT": "100:0x0008,105:0x0008,185:0x2000,192:0x4000,320:0x4000,330:0x4000"}


# variaveis de controle que so a LAN roteirizada (LAN_HOST/LAN_JOIN) ou um .bat de captura usam
INHERITED_DROP = tuple(sorted(({k for d in (LAN_HOST, LAN_JOIN, LAN_COMMON) for k in d}
                               - {"PS3_NET_ONLINE", "PS3_NP_ONLINE_ID", "PORT_LAN_LOG"})
                              | {"PS3_NET_LAN_IP", "PS3_NET_LAN_PEERS", "PORT_GOTO_LEVEL", "PORT_GOTO_PLAYERS",
                                 "PORT_GOTO_FLIPS", "RSX_CAP_AT", "RSX_CAP_MS", "RSX_CAP_DIR", "RSX_CAP_BBONLY"}))


def valid_lan_ip(ip):
    """IPv4 com 4 numeros 0-255 em ASCII, sem zero a esquerda (codex #7953: '²' passava no isdigit e quebrava o int;
    '26.020.030.040' era aceito sem normalizar). Nunca levanta excecao."""
    parts = (ip or "").strip().split(".")
    return len(parts) == 4 and all(re.fullmatch(r"0|[1-9][0-9]{0,2}", p) and int(p) <= 255 for p in parts)


def play_env(game_dir, vals, lan=None, root=ROOT, update_dir=None, ui_lang="en", extra_env=None, tag=None):
    """Variaveis do jogo (as mesmas do 'Jogar port all star.bat' e do 'Jogar LAN.bat'), com a pasta do jogo DO usuario.

    lan = None (sozinho) ou {'papel': 'host'|'join', 'meu_ip': ..., 'amigo_ip': ...}.
    extra_env/tag (T-411): variaveis a mais e o nome do cache (o 'Jogar online' passa online.env e 'launcher-online').
    """
    # mesmas do 'Jogar port all star.bat' antigo. Sem SPURS_JOB_LANES=3 desde a T26: a piscada foi corrigida no
    # exe (mascara de prioridade da job chain; build-local 4f3f5e65, ORIGEM.txt)
    # LBP1 (T-161): o jogo mora no HDD0 (titulo HG): o exe deriva /app_home de PS3_HDD0_ROOT, entao nada de PS3_VFS_ROOT.
    # user/hdd0 = espelho da pasta do jogo da pessoa (lbp_hdd0.mirror, feito no launch_game); saves e output ficam la.
    # T-182: sem PS3_SAVEDATA_PERSIST: o run.ps1 do usuario nao o poe e o save dele persiste (e o cellSaveData.c:928 so o usa
    # para a pasta ./gamedata do All-Stars)
    env = {"PS3_HDD0_ROOT": str(Path(root) / "user" / "hdd0"),
           "PS3_TITLE": "LittleBigPlanet",
           # o menu F3 do jogo grava no MESMO ini que o launcher le (vale a ultima mudanca, #4717)
           "PORT_SETTINGS_INI": str(Path(root) / "port_settings.ini"),
           "PORT_UI_LANG": "pt" if ui_lang == "pt" else "en"}
    env.update(settings_env(vals))
    # T39b (lbp-paralelo, decisao do lbp-coord 02/12): lote de 3072 draws, sem corte no meio do quadro (o corte a 2048 dava
    # 4-8 quadros de 42-54 ms em First Steps; com 3072 nenhum, docs/T35_ABLACOES.md 15.2). A capacidade 3072 ja esta no exe;
    # a chave so muda onde o quadro e cortado (commit e VRAM iguais). EXCECAO documentada a T-182 (padroes moram no exe):
    # o exe da pre-release nao muda. Depois dela a chave vai para o main.cpp/EXE_DEFAULT_KEYS e SAI daqui.
    env["RSX_BATCH_DRAWS"] = "3072"
    # T-179: sozinho, a rede do port so sobe se a pessoa pos um IP no Avancado da pagina Online. So o apelido salvo nao liga
    # nada (antes ligava, T-392). A porta 3658 abre ate sem isto (PS3_NET_SOCKETS): quem a prende no loopback e o runtime.
    if env.get("PS3_NP_ONLINE_ID"):
        meu, amigo = (str(vals.get(("online", k), "") or "").strip() for k in ("meu_ip", "amigo_ip"))
        if valid_lan_ip(meu):
            env["PS3_NET_ONLINE"] = "1"
            env["PORT_LAN_LOG"] = "1"
            env["PS3_NET_LAN_IP"] = meu
        if valid_lan_ip(amigo) and amigo != meu:
            env["PS3_NET_LAN_PEERS"] = amigo
    # (All-Stars T-300: PORT_UPDATE_DIR do update 1.12; no LBP1 o update ja esta na pasta do jogo/HDD0)
    # T-276 (online igual ao All-Stars, so JOGAR): apelido automatico ([online] nick valido, senao o usuario do Windows,
    # senao Jogador + 4 digitos fixos deste PC) e o python do kit para o jogo rodar o online_direto.py depois do F2
    if not env.get("PS3_NP_ONLINE_ID"):
        env["PS3_NP_ONLINE_ID"] = auto_nick(vals)
    env["PORT_PY"] = str(direct_play_target(root)[0])
    # lbp-online (02/12): o socket do F2 > Procurar salas cai no 127.0.0.1 sem IP (net_bind_guard, sysNet.c) e nao ve o
    # beacon do 26.x. 'auto' = o 1o 26.x, senao a LAN privada (nunca 0.0.0.0). Nao liga o online (PS3_NET_ONLINE fica fora).
    env.setdefault("PS3_NET_LAN_IP", "auto")
    if extra_env:
        env.update(extra_env)
    tag = tag or "launcher-jogo"
    if lan:
        for k in ("meu_ip", "amigo_ip"):
            if not valid_lan_ip(lan.get(k, "")):
                raise ValueError(f"IP invalido: {lan.get(k)!r} (use o IP local, 192.168.x.x)")
        env.update(LAN_COMMON)
        env.update(LAN_HOST if lan["papel"] == "host" else LAN_JOIN)
        env["PS3_NET_LAN_IP"] = lan["meu_ip"].strip()
        env["PS3_NET_LAN_PEERS"] = f"{lan['meu_ip'].strip()},{lan['amigo_ip'].strip()}"
        tag = "launcher-lan-" + lan["papel"]
    # T-702 (13/11): a Taxa vale tambem no online pelo F3 (pares loopback: 60x120 e 120x120 jogam juntos, pelo
    # tempo de jogo; docs em work/runs/claude-online120/desenho.md). So sai onde o exe a recusaria no boot (PORT_LAN /
    # PORT_ONLINE_AUTO / PS3_NET_LAN_PEERS, logic_hz.cpp e main.cpp frame_clock): na LAN roteirizada, com o IP do amigo
    # preenchido e com um extra_env de sessao. Assim o env diz a verdade sobre o que o jogo vai usar.
    if lan or any(env.get(k) for k in ("PORT_LAN", "PORT_ONLINE_AUTO", "PS3_NET_LAN_PEERS")):
        env.pop("RSX_FPS_LIMIT", None)
        env.pop("PORT_LOGIC_HZ", None)    # T-690: as duas chaves saem juntas; essa sessao fica em 60
    # cache do jogo limpo a cada vez que você joga (cache.idx truncado trava o boot, T-219); saves em user\saves
    env["PS3_HDD1_ROOT"] = str(Path(root) / "user" / "cache" / tag)
    return env, tag


def update_status(state, root=ROOT, isdir=None, isfile=None):
    """(pasta do update, motivo): a UNICA regra de 'o 1.12 esta configurado', usada pelo JOGAR (play_command) e pelo
    PREPARAR (prep.plan) para nao discordarem (T-665, issue #4: Preparar 'feito' e Jogar 'falta preparar').
    motivo: None (pronto) | 'versao' (Avancado -> Versao = 1.00) | 'pulado' (pulou o update) | 'sem_update' (nunca
    configurou) | 'dir_sumiu' (a pasta salva nao existe mais) | 'elf_falta' (falta work/eboot/EBOOT_01.30.elf).
    isdir/isfile: so para o prep.plan passar as versoes dele (que nao travam em disco de rede)."""
    isdir = isdir or (lambda p: Path(p).is_dir())
    isfile = isfile or (lambda p: Path(p).is_file())
    st = state or {}
    if st.get("versao") == "1.00":
        return None, "versao"
    if st.get("update_pulado"):                        # T-665: o plan ja respeitava; o JOGAR abria o 1.12 mesmo assim
        return None, "pulado"
    upd = st.get("update_dir")
    if not upd:
        return None, "sem_update"
    if not isdir(upd):
        return None, "dir_sumiu"
    if not isfile(Path(root) / "work" / "eboot" / ELF112_DEST.name):
        return None, "elf_falta"
    return upd, None


def update_ready(state, root=ROOT):
    """Pasta do update 1.12 quando o 1.12 esta configurado (pasta salva + ELF do update conferido); senao None.
    state['versao'] == '1.00' (Avancado -> Versao do jogo, T-411) ou update_pulado = o 1.00 do disco mesmo com o
    update pronto. O motivo de None esta em update_status."""
    return update_status(state, root)[0]


def play_problem(root=ROOT, state=None):
    """Por que o JOGAR nao achou o exe, em CODIGO (T-665/T-666): (codigo, detalhe) ou None se play_command acha um exe.
    'dir_sumiu' (detalhe = pasta do update salva que nao existe mais) | 'elf_falta' (falta work/eboot/EBOOT_01.30.elf)
    | 'so_100' (update 1.12 escolhido, so existe o exe do 1.00) | 'so_112' (1.00 escolhido, so existe o exe do 1.12)
    | 'sem_exe' (nada montado; se o Preparar diz que montou, o antivirus pode ter apagado o exe)."""
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    if play_command(root, state)[0]:
        return None
    root = Path(root)
    upd, why = update_status(state, root)
    has112 = any(game_exe(root / d) for d in BUILD112_DIRS)
    has100 = any(game_exe(root / d) for d in BUILD100_DIRS)
    if upd and has100 and not has112:
        return "so_100", None
    if why == "dir_sumiu" and has112:
        return "dir_sumiu", state.get("update_dir")
    if why == "elf_falta" and has112:
        return "elf_falta", str(root / "work" / "eboot" / ELF112_DEST.name)
    if why in ("versao", "pulado") and has112 and not has100:
        return "so_112", None
    return "sem_exe", None


def play_diagnosis(root=ROOT, state=None, t=lambda s: s):
    """O texto de play_problem (T-665), em vez de mandar 'preparar tudo' quando ha exe montado e o problema e outro. None se o
    JOGAR acha o exe ou se nada esta montado ('sem_exe': vale o aviso padrao 'falta preparar')."""
    p = play_problem(root, state)
    if not p or p[0] == "sem_exe":
        return None
    code, detail = p
    if code == "so_100":
        return t("A versão 01.30 está escolhida, mas o único exe montado é o do jogo sem atualização. Clique em PREPARAR O JOGO para montar o exe da 01.30.")
    if code == "dir_sumiu":
        return t("A pasta da versão 01.30 não existe mais: escolha de novo (Preparar, passo do update). O exe do 01.30 já está montado.") + f" ({detail})"
    if code == "elf_falta":
        return t("O exe do 01.30 está montado, mas falta o arquivo da versão 01.30 (work\\eboot\\EBOOT_01.30.elf): refaça o passo do update em Preparar.")
    return t("O exe da 01.30 está montado, mas não é o que está escolhido para jogar. Clique em PREPARAR O JOGO.")


def play_command(root=ROOT, state=None):
    """Executavel do port. build-local primeiro: no PC de desenvolvimento o build/ e o da integracao (muda no meio dos trens e um
    exe aberto trava o link do claude-int, T-170). No PC do amigo so existe o build/ que o kit compilou.
    Com o update 1.12 configurado (T-300) usa SO o exe do 1.12 com o ELF do update; sem esse exe devolve (None, None) e
    nunca abre o 1.00 no lugar (o usuario escolheu o 1.12)."""
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    if update_ready(state, root):
        for d in BUILD112_DIRS:
            exe = game_exe(Path(root) / d)
            if exe:
                return [str(exe), str(Path(root) / "work" / "eboot" / ELF112_DEST.name)], d
        return None, None
    for d in BUILD100_DIRS:
        exe = game_exe(Path(root) / d)
        if exe:
            return [str(exe), str(Path(root) / "work" / "eboot" / "EBOOT_1.00_disc.elf")], d
    return None, None


def exe_missing_lines(root=ROOT, state=None, t=lambda s: s):
    """Linhas do 'Conferir o exe' quando o JOGAR nao acha exe (T-665): qual exe procurou, em que pastas e por que.
    Antes caia no build\\PSASBR.exe do 1.00 mesmo com o update 1.12 escolhido, e em portugues na tela em ingles."""
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    root = Path(root)
    upd, _why = update_status(state, root)
    dirs, ver = (BUILD112_DIRS, "01.30") if upd else (BUILD112_DIRS, "01.30")
    lines = [t("ERRO: não achei o exe do jogo") + f" ({GAME_EXE_NAMES[0]}), {ver}. " + t("Procurei em:")]
    lines += ["    " + str(root / d / GAME_EXE_NAMES[0]) for d in dirs]
    why = play_diagnosis(root, state, t)
    lines.append(why or t("Clique em PREPARAR O JOGO (Preparar) para montar o exe."))
    return lines


# T-510: o exe precisa ser montado de novo depois de uma atualizacao do kit. A marca 'montagem_pendente' (user/launcher.json)
# e gravada quando o update traz src/ ou kit/ e so sai quando a montagem termina; o carimbo ao lado do exe diz de qual
# motor (commits de launcher/referencia.json, os que o kit leva em src/) ele saiu. Sem carimbo ou com outro motor = velho.
STAMP_NAME = "motor_do_kit.txt"


def engine_id(ref=None):
    ref = ref or reference()
    return f"ps3recomp {ref.get('ps3recomp_commit', '?')} lbp-ps3 {ref.get('lbp_ps3_commit', '?')}"


def is_dev(root=ROOT):
    """PC de desenvolvimento (repositorio git): o build/ e o da integracao, nao o do kit; o carimbo nao vale la."""
    return (Path(root) / ".git").exists()


def exe_stale(exe, root=ROOT, state=None, ref=None):
    """True se o exe e de um motor velho e o PREPARAR O JOGO tem que montar de novo (T-510). Copia portatil (sem src/) e
    PC de desenvolvimento so contam a marca; numa instalacao do kit, carimbo ausente ou diferente tambem conta."""
    if not exe:
        return False
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    if state.get("montagem_pendente"):
        return True
    root = Path(root)
    if is_dev(root) or not (root / "src").is_dir():
        return False
    try:
        return (Path(exe).parent / STAMP_NAME).read_text(encoding="utf-8").strip() != engine_id(ref)
    except OSError:
        return True


def stamp_exe(exe, ref=None):
    """Grava o carimbo do motor ao lado do exe recem-montado (fim do PREPARAR O JOGO)."""
    atomic_write(Path(exe).parent / STAMP_NAME, engine_id(ref) + "\n")


def is_portable(root=ROOT):
    """Copia portatil (kit portatil: jogo/exe pronto, sem o repositorio do port)."""
    root = Path(root)
    return (root / "jogo" / GAME_EXE_NAMES[0]).is_file() and not (root / ".git").exists()


def fix_moved_paths(state, root=ROOT):
    """T-673: a pasta do kit foi movida ou renomeada. game_dir/update_dir sao gravados absolutos; o que apontava para
    DENTRO do kit velho (disco/, update/ da copia portatil, user/sony_update/BCUS98472 do update baixado) passa a
    apontar para o mesmo lugar no kit novo. So troca um caminho que nao existe mais, e so por uma pasta que existe e
    tem cara de jogo (PS3_GAME) ou de update (USRDIR). Pasta de fora do kit que sumiu fica como esta. True se mudou."""
    root = Path(root)
    changed = False
    g = state.get("game_dir")
    if g and normalize_game_dir(g) != str(Path(g)):  # T-677: a pasta PS3_GAME salva antes vira a pasta do jogo
        state["game_dir"] = normalize_game_dir(g)
        changed = True
    for key, mark in (("game_dir", "PS3_GAME"), ("update_dir", "USRDIR")):
        old = state.get(key)
        if not old or Path(old).is_dir():
            continue
        parts = Path(old).parts[1:]                 # sem a unidade: o fim do caminho velho dentro do kit novo
        for i in range(len(parts)):
            cand = root.joinpath(*parts[i:])
            if (cand / mark).is_dir() or (key == "game_dir" and is_digital_dir(cand)):   # T-878: digital sem PS3_GAME
                state[key] = str(cand)
                changed = True
                break
    return changed


def portable_setup(state, root=ROOT, copy=shutil.copyfile):
    """O que o Configurar_Launcher.bat fazia (T-411: o launcher e a unica porta de entrada), so na copia portatil:
    ELFs de jogo/ e jogo100/ em work/eboot/ (se faltarem ou mudarem de tamanho) e, se nada foi escolhido,
    pasta do jogo = disco/ e update = update/ (1.12 + DLC por padrao). Devolve True se mudou o estado."""
    root = Path(root)
    if not is_portable(root):
        return False
    for src in (root / "jogo" / ELF112_DEST.name, root / "jogo100" / "EBOOT_1.00_disc.elf"):
        dst = root / "work" / "eboot" / src.name
        try:
            if src.is_file() and (not dst.is_file() or dst.stat().st_size != src.stat().st_size):
                dst.parent.mkdir(parents=True, exist_ok=True)
                copy(src, dst)
        except OSError:
            pass
    changed = False
    for key, d in (("game_dir", root / "disco"), ("update_dir", root / "update")):
        if not state.get(key) and d.is_dir():
            state[key] = str(d)
            changed = True
    return changed


# nomes do exe do jogo (T-285: MyGameRecomp.exe -> PSASBR.exe; a mesma lista de scripts/game_exe_names.txt)
GAME_EXE_NAMES = ("LittleBigPlanet.exe",)          # LBP1 (scripts/game_exe_names.txt)


def game_exe(folder):
    """O exe do jogo MAIS NOVO na pasta (como o run.ps1: durante a troca de nome os dois podem existir)."""
    found = [Path(folder) / n for n in GAME_EXE_NAMES if (Path(folder) / n).is_file()]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def running_games(root=ROOT, build_dir=None):
    """[(pid, caminho)] dos exes do jogo abertos a partir das pastas de build deste port (build-local, build).
    So Windows; fora dele, []. Le os processos pela API (sem PowerShell: rapido)."""
    if os.name != "nt":
        return []
    import ctypes
    import ctypes.wintypes as W
    k, ps = ctypes.windll.kernel32, ctypes.windll.psapi
    arr, need = (W.DWORD * 4096)(), W.DWORD()
    if not ps.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(need)):
        return []
    # T-411: tambem a copia portatil (jogo\, jogo100\ e o build-v112 do Configurar antigo); build-local-v112 fica
    # fora (no PC de desenvolvimento os agentes medem com ele)
    dirs = [str((Path(root) / d)).lower() for d in ("build-local", "build", "build-v112", "jogo", "jogo100")]
    if build_dir is not None:                         # T-848: inclui exatamente o build que o JOGAR escolheu
        dirs = [str(Path(build_dir).resolve()).lower()]
    names = {n.lower() for n in GAME_EXE_NAMES}
    out = []
    for pid in arr[:need.value // ctypes.sizeof(W.DWORD)]:
        h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            buf, n = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
            if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                path = Path(buf.value)
                if path.name.lower() in names and str(path.parent).lower() in dirs:
                    out.append((pid, str(path)))
        finally:
            k.CloseHandle(h)
    return out


def close_games(games, wait_s=15, sleep=None):
    """Encerra os jogos [(pid, caminho)] e espera sumirem (o cmd da vaga devolve a vaga sozinho). True se sumiram."""
    import time
    sleep = sleep or time.sleep
    for pid, _p in games:
        subprocess.run(["taskkill", "/f", "/pid", str(pid)], capture_output=True)
    for _ in range(int(wait_s * 4)):
        alive = {g[0] for g in running_games()}
        if not any(pid in alive for pid, _p in games):
            return True
        sleep(0.25)
    return False


def saves_dir(root=ROOT):
    return Path(root) / "user" / "saves"


def logs_dir(root=ROOT):
    return Path(root) / "user" / "logs"


def last_log(root=ROOT):
    return logs_dir(root) / "last_run.log"


def slot_cmd(action, root=ROOT):
    """No PC de desenvolvimento (onde existe a fila de vagas dos agentes), o jogo pelo launcher pega a vaga 'local' como o
    'Jogar port all star.bat' (prioridade dele, nunca 3 jogos ao mesmo tempo). No PC do amigo nao ha fila (sem
    scripts/gpu.py; o kit nao o leva): None."""
    gpu = Path(root) / "scripts" / "gpu.py"
    if not gpu.is_file():
        return None
    # O .venv do All-Stars nao existe no LBP (30/11: o jogo do launcher rodou 13:41-13:48 SEM a vaga LOCAL e os agentes
    # nao viram): sem .venv usa o Python que roda o launcher (pythonw -> o python.exe irmao, que tem saida ligada).
    py = Path(root) / ".venv" / "Scripts" / "python.exe"
    py = str(py) if py.is_file() else console_python()
    if action == "acquire":
        return [py, str(gpu), "acquire", "local", "--note", "Jogo pelo Launcher", "--minutes", "60", "--wait-min", "2"]
    return [py, str(gpu), "release", "local"]


# ---------------------------------------------------------------- cache de shaders (T-266; interface do claude-gpu #4660)
# <pasta do exe>\shadercache\: shaderlist.bin (programas vistos neste PC), *.dxbc, pipelines.bin. Pronto = existe
# 'ready-<SHA do exe>.txt'. Pre-compilar: 'MyGameRecomp.exe --precompile-shaders <ELF>', stdout com
# '[shc] precompile N/M' a cada passo e '[shc] precompile done M/M (X s)' no fim, codigo 0. So exes que tem a opcao
# (o nome aparece no exe) pre-compilam; nos outros o JOGAR segue como antes.
SHC_FLAG = "--precompile-shaders"
SHC_SOURCE_FLAG = "--shader-source-id"
_SHC_RE = re.compile(r"\[shc\] precompile (?:done )?(\d+)/(\d+)")


def shader_cache_dir(exe):
    return Path(exe).parent / "shadercache"


def _identity_core(identity):
    return {k: v for k, v in identity.items() if k != "translator"}


def _marker_matches(marker, expected):
    try:
        return json.loads(marker.read_text(encoding="utf-8")) == expected
    except (OSError, ValueError):
        return False


def shader_ready_marker(exe, exe_hash, identity=None):
    """Marker name (T-557). With the translator id of the exe ('translator' in the source identity) = ready-<id>.txt:
    any exe whose translator makes the same HLSL/PSO names finds the cache ready. Without it = ready-<SHA do exe>.txt."""
    tid = (identity or {}).get("translator")
    return shader_cache_dir(exe) / (f"ready-{tid}.txt" if tid else f"ready-{exe_hash}.txt")


def shader_cache_ready(exe, hasher=sha256_file, identity=None):
    if identity is None:
        return (shader_cache_dir(exe) / f"ready-{hasher(exe)}.txt").is_file()  # compatibility with exes predating the CFX reader
    marker = shader_ready_marker(exe, None, identity)
    if identity.get("translator"):
        if _marker_matches(marker, identity):
            return True
        # Older marker of THIS exe (ready-<SHA>, identity without 'translator'): this exe prepared the cache, so the
        # translator is the one reported now. Counts as ready and becomes the new marker. Other exes' old markers
        # say nothing about their translator: not ready, runs once.
        legacy = shader_cache_dir(exe) / f"ready-{hasher(exe)}.txt"
        if _marker_matches(legacy, _identity_core(identity)):
            try:
                marker.write_text(json.dumps(identity, ensure_ascii=False, sort_keys=True), encoding="utf-8")
            except OSError:
                pass
            return True
        return False
    return _marker_matches(shader_cache_dir(exe) / f"ready-{hasher(exe)}.txt", identity)   # exe without translator id: as before


def shader_source_identity(cmd, env, cwd, run=subprocess.run):
    """Read hashes/size/version from the user's CFX in RAM, without a D3D device or guest boot."""
    result = run([cmd[0], SHC_SOURCE_FLAG] + list(cmd[1:]), cwd=str(cwd), env=env,
                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                 **HIDDEN_CMD)
    prefix = "[shc] source identity: "
    for line in result.stdout.splitlines() if result.returncode == 0 else ():
        if line.startswith(prefix):
            identity = json.loads(line[len(prefix):])
            if (identity.get("schema") == 1 and identity.get("table") and identity.get("elf_sha256")
                    and identity.get("sources") and "game_version" in identity):
                return identity
    raise RuntimeError("nao foi possivel identificar os shaders do disco/update/DLC; preparo nao confirmado")


def supports_precompile(exe, reader=None):
    return SHC_FLAG in exe_reads(exe, {SHC_FLAG}, reader=reader)


def parse_shc(line):
    """'[shc] precompile 12/80' -> (12, 80); outras linhas -> None."""
    m = _SHC_RE.search(line)
    return (int(m.group(1)), int(m.group(2))) if m else None


# T-567: estimativa da janela de shaders. O exe faz primeiro o tier1 (os PSO observados: 'PSO states observed=P' na linha
# '[shc] game coverage'; o contador vai de 0 a P e cada item e caro) e depois ~43 mil variantes baratas. A conta antiga
# (taxa desde o 1o numero x tudo o que falta) dizia "~40 min" na VM do teste e o jogo ficou jogavel em ~2 min e pronto
# em ~10 (LOG 08/11 19:15). Agora: taxa dos ultimos 60 s, so depois de 15 s de aquecimento da fase, e antes do tier1 so
# o que falta ATE o tier1 (o que o jogador espera de fato).
_SHC_COVER_RE = re.compile(r"PSO states observed=(\d+)")


def parse_shc_tier1_total(line):
    """'[shc] game coverage: ... PSO states observed=2279 ...' -> 2279; outras linhas -> None."""
    m = _SHC_COVER_RE.search(line)
    return int(m.group(1)) if m else None


class ShcEta:
    """Tempo que falta na janela 'Preparando os shaders'. update(n, m, agora) a cada '[shc] precompile N/M',
    tier1_done(agora) na linha '[shc] tier1 done'; estimate(agora) -> (tipo, segundos ou None):
    'tier1' (pode jogar em), 'resto' (depois do tier1), 'total' (exe sem a contagem do tier1), 'quase' (contador ja
    passou do tier1 e o exe ainda termina os kernels), 'calculando' (aquecendo) ou 'pronto'."""
    WARM_S = 15.0         # abrir o device, ler as receitas e os 1os PSO (drivers frios) nao entram na taxa
    WINDOW_S = 60.0       # taxa dos ultimos 60 s: segue as mudancas de ritmo
    MIN_SPAN_S = 5.0
    QUASE_MAX_S = 120.0   # passou do tier1 e o 'tier1 done' nao veio (exe no modo antigo): volta a contar o total

    def __init__(self, now, tier1_total=0):
        self.tier1_total = tier1_total or 0
        self.tier1 = False
        self.t_phase = now
        self.t_quase = None
        self.samples = []
        self.n = self.m = 0

    def update(self, n, m, now):
        self.n, self.m = n, m
        if self.tier1_total and not self.tier1 and n >= self.tier1_total and self.t_quase is None:
            self.t_quase = now
        if now - self.t_phase < self.WARM_S:
            return
        self.samples.append((now, n))
        while len(self.samples) > 2 and now - self.samples[1][0] >= self.WINDOW_S:
            self.samples.pop(0)

    def tier1_done(self, now):
        self.tier1, self.t_phase, self.samples = True, now, []

    def _rate(self):
        if len(self.samples) < 2:
            return 0.0
        (t0, n0), (t1, n1) = self.samples[0], self.samples[-1]
        return (n1 - n0) / (t1 - t0) if t1 - t0 >= self.MIN_SPAN_S and n1 > n0 else 0.0

    def estimate(self, now):
        if self.m and self.n >= self.m:
            return ("pronto", None)
        legacy = self.t_quase is not None and now - self.t_quase > self.QUASE_MAX_S
        if self.tier1 or not self.tier1_total or legacy:
            phase, target = ("resto" if self.tier1 else "total"), self.m
        elif self.n >= self.tier1_total:
            return ("quase", None)
        else:
            phase, target = "tier1", self.tier1_total
        r = self._rate()
        return (phase, (target - self.n) / r) if r > 0 else ("calculando", None)


# T-556: o exe imprime '[shc] tier1 done' quando os shaders e pipelines que o jogo usa de fato estao prontos (os ~2.300 PSO
# observados, ja gravados no pipelines.bin); o resto (as ~43 mil variantes) so evita compilar no meio da partida.
# O launcher guarda isso em 'tier1-<SHA do exe>.txt' (mesmo conteudo do ready-<sha>.txt). O exe grava
# 'precompile-complete.txt' ao acabar com 0 erros; se o launcher estava fechado, a proxima abertura transforma
# tier1 + complete em ready (promote_ready). 'precompile.pid' = o preparo em segundo plano ainda esta rodando.
_SHC_TIER1_RE = re.compile(r"\[shc\] tier1 done")
SHC_COMPLETE = "precompile-complete.txt"
SHC_PID = "precompile.pid"
# T-556 (medido): com o jogo aberto, o preparo com todos os nucleos (nproc-2 compiladores) travou a carga da luta por ~75 s
# (6 de 6 tentativas); com 2 compiladores o jogo nao sentiu nada. O launcher grava este arquivo ao mandar o preparo para
# segundo plano; o exe le (a cada 0,5 s) e passa a usar so esse numero de trabalhadores. Some quando o preparo acaba ou
# quando um preparo em primeiro plano comeca.
SHC_BG_FLAG = "precompile-background.txt"
SHC_BG_WORKERS = 2


def set_background_flag(exe, on):
    f = shader_cache_dir(exe) / SHC_BG_FLAG
    try:
        if on:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(str(SHC_BG_WORKERS), encoding="utf-8")
        elif f.exists():
            f.unlink()
    except OSError:
        pass


def _marker_text(identity):
    return json.dumps(identity, ensure_ascii=False, sort_keys=True) if identity is not None else "ok\n"


def _marker_ok(marker, identity):
    if identity is None:
        return marker.is_file()
    try:
        return json.loads(marker.read_text(encoding="utf-8")) == identity
    except (OSError, ValueError):
        return False


def tier1_marker(exe, hasher=sha256_file):
    return shader_cache_dir(exe) / f"tier1-{hasher(exe)}.txt"


def write_tier1(exe, identity, exe_hash):
    d = shader_cache_dir(exe)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"tier1-{exe_hash}.txt").write_text(_marker_text(identity), encoding="utf-8")


def tier1_ready(exe, hasher=sha256_file, identity=None):
    """Os shaders que o jogo usa ja foram preparados para este exe e estes arquivos do jogo (mesmo que falte o resto)."""
    return _marker_ok(tier1_marker(exe, hasher), identity)


def write_ready(exe, identity, exe_hash):
    d = shader_cache_dir(exe)
    d.mkdir(parents=True, exist_ok=True)
    shader_ready_marker(exe, exe_hash, identity).write_text(_marker_text(identity), encoding="utf-8")   # T-557: ready-<id do tradutor>
    try:
        (d / SHC_PID).unlink()
    except OSError:
        pass


def promote_ready(exe, hasher=sha256_file, identity=None):
    """Um preparo em segundo plano acabou com o launcher fechado: tier1 + 'precompile-complete.txt' (mais novo que o tier1)
    viram o ready-<sha>. True se promoveu."""
    d = shader_cache_dir(exe)
    t1, done = tier1_marker(exe, hasher), d / SHC_COMPLETE
    try:
        if not (t1.is_file() and done.is_file() and done.stat().st_mtime >= t1.stat().st_mtime):
            return False
    except OSError:
        return False
    if not _marker_ok(t1, identity):
        return False
    write_ready(exe, identity, hasher(exe))
    return True


def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k.CloseHandle(ctypes.c_void_p(h))
        return bool(ok) and code.value == 259            # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def precompile_running(exe):
    try:
        return pid_alive(json.loads((shader_cache_dir(exe) / SHC_PID).read_text(encoding="utf-8")).get("pid"))
    except (OSError, ValueError, AttributeError):
        return False


def _write_pid(exe, pid):
    if not isinstance(pid, int):
        return
    d = shader_cache_dir(exe)
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / SHC_PID).write_text(json.dumps({"pid": pid}), encoding="utf-8")
    except OSError:
        pass


def set_low_priority(proc, root_pid=None):
    """Prioridade baixa (IDLE) no processo do preparo e nos filhos: o jogo aberto leva a CPU; o preparo usa o que sobra."""
    pid = root_pid if root_pid is not None else getattr(proc, "pid", None)
    if os.name != "nt" or not isinstance(pid, int):
        return False
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    done = False
    nt = ctypes.windll.ntdll
    for p in _child_pids(pid):
        h = k.OpenProcess(0x0200, False, p)              # PROCESS_SET_INFORMATION
        if h:
            done = bool(k.SetPriorityClass(ctypes.c_void_p(h), 0x40)) or done     # IDLE_PRIORITY_CLASS
            # T-556 (medido): so a CPU nao bastou; o preparo escreve ~30 mil arquivos e o jogo abrindo uma luta le os .psarc
            # do disco. Prioridade de disco muito baixa (ProcessIoPriority=33, 0=very low) e de memoria baixa (ProcessPagePriority=39, 1).
            for info, val in ((33, 0), (39, 1)):
                v = ctypes.c_ulong(val)
                try:
                    nt.NtSetInformationProcess(ctypes.c_void_p(h), info, ctypes.byref(v), 4)
                except (OSError, AttributeError):
                    pass
            k.CloseHandle(ctypes.c_void_p(h))
    return done


def clear_shader_cache(exe, rmtree=shutil.rmtree):
    d = shader_cache_dir(exe)
    if d.exists():
        rmtree(d, ignore_errors=True)
    return d


# control (dict) da pre-compilacao: o launcher le control["proc"] e grava control["action"] = "play" (jogar mesmo
# assim: o jogo compila o resto jogando) ou "cancel"; stop_precompile() mata so o exe (o cmd segue e devolve a vaga).
# O exe grava cada shader na hora (claude-gpu #5407): a proxima rodada so compila o que faltou.


def _child_pids(root_pid):
    """{root_pid} + descendentes (Toolhelp32). No PC de desenvolvimento o exe roda dentro do cmd da vaga."""
    out = {root_pid}
    if os.name != "nt":
        return out
    import ctypes
    import ctypes.wintypes as W

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                    ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", W.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = W.HANDLE
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == W.HANDLE(-1).value:
        return out
    parent = {}
    try:
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            parent[e.th32ProcessID] = e.th32ParentProcessID
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    grew = True
    while grew:
        new = {p for p, pp in parent.items() if pp in out and p not in out}
        out |= new
        grew = bool(new)
    return out


def stop_precompile(control, action, root=ROOT, games=None, kill=None):
    """T-514: mata so o exe da pre-compilacao (o processo dela e os filhos), nao o jogo que o usuario ja tem aberto."""
    control["action"] = action
    proc = control.get("proc")
    mine = _child_pids(proc.pid) if proc is not None else None
    kill = kill or (lambda pid: subprocess.run(["taskkill", "/f", "/pid", str(pid)], capture_output=True))
    for pid, _p in (running_games(root) if games is None else games):
        if mine is None or pid in mine:
            kill(pid)


def _drain(p, log, on_done=None, exe=None):
    """Continua lendo a saida do preparo (para o pipe nao encher) e, ao acabar, chama on_done(rc) (grava o ready se 0)."""
    try:
        for line in p.stdout:
            log.write(line)
        rc = p.wait()
    except (OSError, ValueError):
        rc = -1
    finally:
        try:
            log.close()
        except OSError:
            pass
    if exe is not None:
        set_background_flag(exe, False)
    if on_done:
        on_done(rc)


def precompile_shaders(cmd, env, cwd, progress=None, root=ROOT, popen=subprocess.Popen, control=None, on_tier1=None,
                       on_done=None, background=False):
    """Roda o exe com --precompile-shaders e chama progress(n, m) a cada linha '[shc]'. Log em user\\logs\\shaders.log.
    T-556: on_tier1() na linha '[shc] tier1 done' (control['tier1']=True); se control['action']=='background' (botao
    'Jogar agora') o preparo segue em segundo plano, com prioridade baixa, e esta funcao volta (0) sem esperar o fim;
    on_done(rc) e chamado quando ele acabar. background=True: ja sai assim (retomada: o tier1 ja estava pronto)."""
    logs = logs_dir(root)
    logs.mkdir(parents=True, exist_ok=True)
    pc = [cmd[0], SHC_FLAG] + list(cmd[1:])
    # o --precompile-shaders confere a biblioteca de PSO contra o driver = cria device D3D12: no PC de desenvolvimento tambem
    # passa pela vaga 'local' (claude-otim #5105)
    # em 2o plano NAO: o jogo que abre junto ja pega a vaga, e dois guards pedindo ao mesmo tempo podiam levar uma GPUx (critico)
    pc = (None if background else slot_wrapped(pc, root)) or pc
    log = open(logs / "shaders.log", "a" if background else "w", encoding="utf-8", errors="replace")
    p = popen(pc, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
              encoding="utf-8", errors="replace", **HIDDEN_CMD)
    if control is not None:
        control["proc"] = p
    _write_pid(cmd[0], getattr(p, "pid", None))
    if not background:
        set_background_flag(cmd[0], False)              # um preparo em primeiro plano usa todos os nucleos

    def detach():
        set_background_flag(cmd[0], True)
        set_low_priority(p)
        threading.Thread(target=_drain, args=(p, log, on_done, cmd[0]), daemon=True).start()
        return 0

    if background:
        return detach()
    for line in p.stdout:
        log.write(line)
        nm = parse_shc(line)
        t1n = None if nm else parse_shc_tier1_total(line)
        if t1n and control is not None:
            control["tier1_total"] = t1n                # T-567: a janela estima ate o tier1 (ShcEta)
        if nm and progress:
            progress(*nm)
        if _SHC_TIER1_RE.search(line):
            if control is not None:
                control["tier1"] = True
            if on_tier1:
                on_tier1()
        if control is not None and control.get("action") == "background":
            return detach()
    rc = p.wait()
    log.close()
    return rc


# nem o cmd que segura a vaga nem o exe do jogo precisam de janela de console (aparecia uma janela preta parada);
# a janela do jogo e dele mesmo (T-438)
HIDDEN_CMD = {"creationflags": 0x08000000} if os.name == "nt" else {}    # CREATE_NO_WINDOW
# T-748 (15/11): os passos do Preparar (lift, roteiro do ninja -> clang-cl/lld) rodam em prioridade NORMAL. Antes
# (T-589) era ABAIXO DO NORMAL e no PC de um amigo a montagem demorou bastante (qualquer programa aberto passava na frente).
# O preparo de shaders com o jogo aberto ('Jogar agora') e a ferramenta de shaders do download seguem baixos
# (set_low_priority): ali o que importa e o jogo/a compilacao.
PREP_FLAGS = 0x08000000 if os.name == "nt" else 0    # CREATE_NO_WINDOW (classe normal)


SLOT_GUARD = Path(__file__).with_name("slot_guard.py")


def slot_wrapped(cmd, root=ROOT):
    """Linha de comando que segura a vaga 'local' ENQUANTO O JOGO RODA (claude-otim #4953). O gpu.py grava como dono
    da vaga o 1o processo nao-python acima dele: um cmd que vive o tempo do jogo. None fora do PC de desenvolvimento.
    Dentro do cmd, slot_guard.py abre o jogo na hora, pega a vaga em paralelo, solta so a que pegou e sai com o codigo do
    jogo (revisao do lbp-critico, 30/11)."""
    acq = slot_cmd("acquire", root)
    if not acq:
        return None
    q = lambda v: '"%s"' % v if (" " in v or "&" in v or not v) else v
    inner = [acq[0], str(SLOT_GUARD), acq[1], "Jogo_pelo_Launcher", "--"] + [str(x) for x in cmd]
    return 'cmd /s /c "%s"' % " ".join(map(q, inner))


CLEAN_MARK = "port_fechado_ok.txt"     # T-846: marca de "jogo fechado direito" na raiz do /dev_hdd1 da partida


def clean_disk_caches(root=ROOT, vals=None, skip=(), rmtree=shutil.rmtree):
    """T-279 (lbp-coord 02/12): o /dev_hdd1 de cada partida (user/cache/launcher-*) guarda um output/temp de 1 GiB do
    jogo. O JOGAR so apagava a pasta DAQUELA partida antes de abrir: depois de fechar ficava 1 GiB por pasta (jogo e
    online, 2 GiB no PC do amigo). Apaga as pastas launcher-* (menos as de 'skip', a da partida aberta agora); com
    'guardar o cache' (T-846) ligado nao apaga nada. Devolve as pastas apagadas."""
    if str((vals or {}).get(("carga", "guardar_cache"), "nao")) == "sim":
        return []
    base = Path(root) / "user" / "cache"
    fora = {Path(s).name for s in skip}
    feitas = []
    try:
        pastas = sorted(p for p in base.iterdir() if p.is_dir() and p.name.startswith("launcher-") and p.name not in fora)
    except OSError:
        return []
    for p in pastas:
        rmtree(p, ignore_errors=True)
        feitas.append(p.name)
    return feitas


def keep_disk_cache(hdd, vals, ident):
    """T-846: guarda o cache de disco do jogo (pasta PS3_HDD1_ROOT) desta vez? So com a opcao ligada E a marca que o
    runtime grava ao fechar normal (PS3_HDD1_CLEAN_MARK) com o mesmo jogo/exe (ident). Sem marca = queda, Gerenciador
    de Tarefas ou gravacao em curso no fechamento: apaga como sempre (cache.idx cortado trava o boot, T-219)."""
    if str(vals.get(("carga", "guardar_cache"), "nao")) != "sim":
        return False
    try:
        return (Path(hdd) / CLEAN_MARK).read_text(encoding="utf-8", errors="replace").strip() == ident
    except OSError:
        return False


# T-182 (paridade com o run.ps1 do usuario): os padroes validados do LBP (trem 46) moram DENTRO do exe (src/lbp-ps3/main.cpp,
# "Default for LBP only when unset"). O launcher NUNCA os exporta (a fonte unica e o exe) e tira do ambiente herdado os que
# alguem deixou no terminal, para o JOGAR rodar o que o amigo rodaria. PORT_KEEP_ENV=1 mantem o ambiente herdado (A/B de
# desenvolvimento). test_paridade_env.py confere esta lista contra o main.cpp.
# T-254: PAD_JOGADORES=auto entrou no main.cpp com a T-186 (pad parado nao e jogador); a linha Jogadores do launcher
# (pad_jogadores_env) continua desligada: quando ligar, ela sai desta lista ou o teste de paridade acusa.
EXE_DEFAULT_KEYS = ("GCM_FIFO_SEGMENT", "GCM_FLIP_DONE_AT_FIFO", "GCM_LABEL_CREDIT", "GCM_SEMA_ACQUIRE", "GCM_SEMA_ACQUIRE_MS",
                    "LBP_POOL_ROT", "PAD_JOGADORES", "PORT_GOV", "PPU_BELL_COND", "PPU_USLEEP0", "PPU_VMX_HW", "PS3_NET_SOCKETS", "PS3_VERBOSE",
                    "RSX_CAP_FORMAT", "RSX_DRAW_SCISSOR", "RSX_OFFRT_SLOTS", "RSX_OFFRT_WINDOW", "RSX_TEX_LIMIT",
                    "RSX_ZETA_COLOR_REMAP", "SPURS_EF_ATOMIC", "SPURS_KERN_ASYNC", "SPURS_KERN_EVT", "SPURS_KERN_PAR",
                    "SPURS_LANES", "SPURS_W0_SPUS", "SPU_IB_FAST", "SPU_LKCACHE", "SPU_NATIVE_EP", "SPU_NATIVE_PBU",
                    "SPU_NATIVE_RBGP", "SPU_NATIVE_RS", "SPU_NATIVE_RSV", "SPU_NATIVE_SPL", "SPU_NATIVE_SS")


def merged_play_env(env_add, inherited=None, lan=False):
    """Ambiente efetivo compartilhado por JOGAR e pelas ferramentas do mesmo perfil."""
    env = dict(os.environ if inherited is None else inherited)
    if env.get("PORT_KEEP_ENV") != "1":
        for key in EXE_DEFAULT_KEYS:
            env.pop(key, None)
    if not lan:
        for key in INHERITED_DROP:
            env.pop(key, None)
    for key, value in env_add.items():
        if value == "":
            env.pop(key, None)
        else:
            env[key] = value
    return env


def launch_game(game_dir, vals, lan=None, root=ROOT, popen=subprocess.Popen, rmtree=shutil.rmtree, run=subprocess.run,
                progress=None, only_shaders=False, hasher=sha256_file, reader=None, control=None, state=None,
                extra_env=None, tag=None, log_name=None, on_tier1=None):
    """Abre o jogo. progress(n, m): chamado durante a pre-compilacao de shaders (quando o exe tem a opcao e o cache
    nao esta pronto). only_shaders=True: so (re)compila os shaders, sem abrir o jogo (Avancado -> Recompilar).
    extra_env/tag/log_name (T-411, 'Jogar online'): variaveis a mais, pasta do cache e o log em user/logs/<log_name>."""
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    upd = update_ready(state, root)
    cmd, which = play_command(root, state)
    if not cmd:
        raise FileNotFoundError("nao achei o exe do jogo (LittleBigPlanet.exe): abra o launcher, Opcoes > Preparar, e clique em PREPARAR O JOGO"
                                )
    if exe_stale(cmd[0], root, state):
        raise RuntimeError("o port foi atualizado e o jogo ainda e o do motor antigo: abra o launcher e clique em PREPARAR O JOGO "
                           "para montar de novo")
    ui_lang = state.get("idioma_launcher", "en")
    save_ui_language(ui_lang, Path(root) / "port_settings.ini")
    # T-916/T-926: a lista que o jogo usa para trocar os icones de botao pelas teclas ou pelo Xbox 360 (port_botoes.txt; refeita so quando os
    # arquivos do jogo mudam). Nunca impede o jogo de abrir: sem ela o jogo mostra os botoes do PS3.
    # T-934 (26/11): feita tambem com 'Sempre os botoes do PS3', senao trocar no F3 no meio do jogo nao muda nada.
    env_add, tag = play_env(game_dir, vals, lan, root, update_dir=upd, ui_lang=ui_lang, extra_env=extra_env, tag=tag)
    # LBP1 (T-161): o espelho do HDD0 (rapido depois da 1a vez) e a chave da licenca da pessoa para o data.edat (so na
    # memoria: vai no ambiente do processo do jogo, nunca em arquivo nem no log)
    import lbp_hdd0
    # T-252: a atualizacao baixada da Sony (user/sony_update/NPUA80472, quando o jogo da pessoa nao tem a 01.30) entra por
    # cima do espelho; com a pasta do jogo ja na 01.30 o update e a propria pasta do jogo e nada muda.
    lbp_hdd0.mirror(game_dir, env_add["PS3_HDD0_ROOT"], overlay=upd)
    if "PS3_RIF_KEY" not in env_add:
        rif = digital_rif()
        if rif:
            env_add["PS3_RIF_KEY"] = bytes(rif).hex().upper()
        del rif
    hdd = Path(env_add["PS3_HDD1_ROOT"])
    prepare_exe_hash = hasher(cmd[0])
    # T-846: identidade do cache = exe + pasta do jogo + update/DLC; outro exe ou outro disco = cache novo
    cache_ident = "%s|%s|%s" % (prepare_exe_hash, Path(game_dir), upd or "")
    keep_cache = keep_disk_cache(hdd, vals, cache_ident)
    if hdd.exists() and not keep_cache:
        rmtree(hdd, ignore_errors=True)
    clean_disk_caches(root, vals, skip=[hdd], rmtree=rmtree)   # T-279: o 1 GiB das OUTRAS partidas (jogo x online)
    hdd.mkdir(parents=True, exist_ok=True)
    try:
        (hdd / CLEAN_MARK).unlink()                     # a marca vale UMA partida: se esta cair, a proxima apaga
    except OSError:
        pass
    if str(vals.get(("carga", "guardar_cache"), "nao")) == "sim":
        env_add["PS3_HDD1_CLEAN_MARK"] = str(hdd / CLEAN_MARK)
        env_add["PS3_HDD1_CLEAN_MARK_ID"] = cache_ident
    wd = saves_dir(root)
    wd.mkdir(parents=True, exist_ok=True)
    env = merged_play_env(env_add, lan=bool(lan))
    source_identity = None
    if SHC_SOURCE_FLAG in exe_reads(cmd[0], {SHC_SOURCE_FLAG}, reader=reader):
        source_identity = shader_source_identity(cmd, env, wd)
    if supports_precompile(cmd[0], reader):
        ready = shader_cache_ready(cmd[0], hasher, source_identity)
        if not ready and not only_shaders and promote_ready(cmd[0], hasher, source_identity):
            ready = True                                # um preparo em segundo plano acabou com o launcher fechado (T-556)

        def finish(rc):
            """Preparo em segundo plano terminou: com 0 e o mesmo exe/jogo, grava o ready (o resto fica como estava)."""
            try:
                if rc == 0 and hasher(cmd[0]) == prepare_exe_hash and (
                        source_identity is None or shader_source_identity(cmd, env, wd) == source_identity):
                    write_ready(cmd[0], source_identity, prepare_exe_hash)
            except Exception:                           # nunca derruba o jogo por causa do marcador
                pass

        if not ready and not only_shaders and tier1_ready(cmd[0], hasher, source_identity):
            # T-556: o que o jogo usa ja esta pronto (o preparo foi interrompido depois do tier1): joga ja e o resto continua
            # em segundo plano, a menos que ainda esteja rodando de uma abertura anterior do launcher
            if not precompile_running(cmd[0]):
                control = {} if control is None else control
                precompile_shaders(cmd, env, wd, None, root, popen, control, on_done=finish, background=True)
                control["action"] = "background"
            else:                                       # T-583: a ferramenta do Preparar segue: com o jogo aberto, 2 trabalhadores
                set_background_flag(cmd[0], True)
        elif only_shaders or not ready:
            control = {} if control is None else control
            rc = precompile_shaders(cmd, env, wd, progress, root, popen, control, on_done=finish,
                                    on_tier1=lambda: (write_tier1(cmd[0], source_identity, prepare_exe_hash),
                                                      on_tier1() if on_tier1 else None))
            action = control.get("action")
            if action == "cancel":
                return None, which, tag
            if action not in ("play", "background"):    # 'jogar mesmo assim' segue sem o marcador (recompila depois)
                if rc != 0:
                    raise RuntimeError("a compilacao de shaders falhou: veja user\\logs\\shaders.log")
                if source_identity is not None and shader_source_identity(cmd, env, wd) != source_identity:
                    raise RuntimeError("os arquivos do jogo mudaram durante o preparo; repita a compilacao de shaders")
                if hasher(cmd[0]) != prepare_exe_hash:
                    raise RuntimeError("o executavel mudou durante o preparo; repita a compilacao de shaders")
                # o exe nao grava o marcador (claude-gpu #4885): o launcher grava ao receber codigo 0
                write_ready(cmd[0], source_identity, prepare_exe_hash)
    if only_shaders:
        return None, which, tag
    logs = logs_dir(root)
    logs.mkdir(parents=True, exist_ok=True)
    # o jogo herda o arquivo de log; o launcher fecha a sua copia logo depois de abrir o processo.
    # last_run.log = sempre o da ultima partida (o que o guia manda enviar a quem ajuda).
    # no PC de desenvolvimento o jogo sobe por um cmd que segura a vaga 'local' ate ele fechar (slot_wrapped)
    line = slot_wrapped(cmd, root)
    lg = logs / log_name if log_name else last_log(root)
    if lg.is_file():                                   # guarda o log da partida anterior (o 2o clique apagava o 1o)
        try:
            lg.replace(lg.with_name(lg.stem + ".prev" + lg.suffix))
        except OSError:
            pass
    with open(lg, "w", encoding="utf-8", errors="replace") as out:
        # T-438: sem janela de console tambem no exe direto (PC do usuario); a saida ja vai para o last_run.log.
        # E o mesmo que o jogo ja tinha dentro do cmd escondido da vaga (PC de desenvolvimento).
        proc = popen(line or cmd, cwd=str(wd), env=env, stdout=out, stderr=subprocess.STDOUT, **HIDDEN_CMD)
    return proc, which, tag


# ---------------------------------------------------------------- estado, status e avancado

def save_ui_language(code, path=None):
    """Share the Launcher/F3 language without changing the game's text/voice setting."""
    path = Path(path) if path else SETTINGS_FILE
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        if path.is_file():
            cp.read(path, encoding="utf-8")
        if not cp.has_section("interface"):
            cp.add_section("interface")
        cp.set("interface", "idioma", "pt" if code == "pt" else "en")
        buf = io.StringIO()
        cp.write(buf)
        atomic_write(path, buf.getvalue())
    except (OSError, configparser.Error, UnicodeError):
        return False        # ini quebrado ou sem permissao: nao apaga nada e nao derruba quem chamou (T-365, revisao)
    return True


_STATE_UNREADABLE = set()      # T-679: launcher.json que existia mas estava travado ao abrir (antivirus/OneDrive)


def load_state(path=None, tries=10):
    """T-679: arquivo travado = tenta de novo por ~1 s; ainda travado = {} e o save_state seguinte junta o que estava
    salvo em vez de apagar (antes: game_dir/update_dir/versao sumiam). JSON estragado ou que nao e dict = {} com uma
    copia em launcher.json.ruim (antes: sem rastro; uma lista passava e quebrava depois)."""
    path = Path(path) if path else STATE_FILE
    for i in range(tries):
        try:
            txt = path.read_text(encoding="utf-8-sig")
            break
        except FileNotFoundError:
            return {}
        except OSError:
            if i == tries - 1:
                _STATE_UNREADABLE.add(str(path))
                return {}
            time.sleep(0.1)
    try:
        st = json.loads(txt)
    except ValueError:
        st = None
    if not isinstance(st, dict):
        try:
            shutil.copyfile(path, path.with_name(path.name + ".ruim"))
        except OSError:
            pass
        return {}
    _STATE_UNREADABLE.discard(str(path))
    return st


def save_state(st, path=None):
    path = Path(path) if path else STATE_FILE
    guard_real_user_write(path)                         # T-921: antes do mkdir (nem a pasta user\ nasce num teste)
    if str(path) in _STATE_UNREADABLE:            # T-679: estava travado ao abrir: junta o que ja estava salvo
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            old = None
        if isinstance(old, dict):
            for k, v in old.items():
                st.setdefault(k, v)
            _STATE_UNREADABLE.discard(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(st, ensure_ascii=False, indent=1))


def status(state, root=ROOT, t=lambda s: s):
    """Resumo para a pagina Inicio: o que falta para jogar. t = traducao do launcher (i18n.t)."""
    falta = []
    if not state.get("game_dir") or not is_game_dir(state["game_dir"]):     # T-677: existir nao basta
        falta.append(t("escolher a pasta do jogo"))
    # T-669: a MESMA regra do prep.plan (etapa 'decriptar'): com o 1.12 configurado e o exe do 1.12 montado, o ELF 1.00
    # nao faz falta (copia portatil so 1.12; antes o menu ficava em PREPARAR e o PREPARAR dizia tudo feito)
    has112 = bool(update_status(state, root)[0] and any(game_exe(Path(root) / d) for d in BUILD112_DIRS))
    if not (Path(root) / "work" / "eboot" / ELF_DEST.name).is_file() and not has112:
        falta.append(t("decriptar e conferir o EBOOT (aba Preparar)"))
    if state.get("update_dir") and not (Path(root) / "work" / "eboot" / ELF112_DEST.name).is_file():
        falta.append(t("conferir o ELF da versão 01.30 (aba Preparar)"))
    cmd = play_command(root, state)[0]
    stale = False
    if not cmd:
        falta.append(t("gerar e compilar o port (aba Preparar)"))
    elif exe_stale(cmd[0], root, state):
        stale = True
        falta.append(t("montar o jogo de novo: o port foi atualizado (clique em PREPARAR O JOGO)"))
    if not falta:
        return t("Pronto para jogar."), True
    # T-529: uma frase so, com o nome do botao que esta na tela (antes: 'Falta: decriptar o EBOOT (Setup page); ...')
    if stale:                                      # ja tem exe (1.00 ou 1.12): so falta montar de novo
        return t("Versão nova do port instalada: o jogo é montado de novo uma vez. Clique em MONTAR DE NOVO."), False   # T-666 (item 16)
    why = play_diagnosis(root, state, t) if not cmd else None      # T-665: tem exe montado e o motivo e outro
    if why:
        return why, False
    return t("Falta preparar o jogo com a sua cópia (só na primeira vez). Clique em PREPARAR O JOGO."), False


def windows_lang(get=None):
    """T-529: 'pt' se o Windows esta em portugues (GetUserDefaultUILanguage, idioma primario 0x16), senao 'en'."""
    try:
        if get is None:
            import ctypes
            get = ctypes.windll.kernel32.GetUserDefaultUILanguage
        return "pt" if (int(get()) & 0x3FF) == 0x16 else "en"
    except (AttributeError, OSError, ValueError):
        return "en"


def first_run_setup(vals, state, lang):
    """T-529: a 1a abertura sem o assistente de 5 passos. Idioma do launcher e do jogo = o do Windows; janela, resolucao,
    VSync, controle (deteccao automatica) e perfil ficam no padrao e mudam em Opcoes. Devolve (vals, state)."""
    answers = {"idioma": lang if lang in ("pt", "en") else "en"}
    if answers["idioma"] == "pt":
        answers["idioma_jogo"] = next(k for k, v in GAME_LANGS.items() if v == "7")    # T-258: o portugues do jogo e o 7
    return wizard_apply(vals, state, answers)


def clear_cache(root=ROOT, rmtree=shutil.rmtree):
    d = Path(root) / "user" / "cache"
    if d.exists():
        rmtree(d, ignore_errors=True)
    return d


def ico_from_png(png_bytes):
    """Arquivo .ico com 1 imagem PNG dentro (aceito pelo Windows desde o Vista); a PNG deve ter ate 256x256."""
    w, h = struct.unpack(">II", png_bytes[16:24])
    entry = struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(png_bytes), 6 + 16)
    return struct.pack("<HHH", 0, 1, 1) + entry + png_bytes


def shortcut_icon_path(root=ROOT):
    """Icone do atalho, gerado do ICON0 do jogo DO USUARIO (fica em user\\, nunca no pacote)."""
    return Path(root) / "user" / "lbp.ico"


def window_icon_path(root=ROOT):
    """T-182 (rodada 3): o icone do port para a barra de titulo de TODAS as janelas e dialogos (no lugar da pena do Tk).
    Ordem: user\\lbp.ico (feito do ICON0 do jogo da pessoa), build\\port_icon.ico e jogo\\port_icon.ico (o do exe, feito do
    mesmo ICON0 na montagem). None se nenhum existe (o launcher faz o user\\lbp.ico quando acha o ICON0)."""
    root = Path(root)
    for p in (root / "user" / "lbp.ico", root / "build" / "port_icon.ico", root / "jogo" / "port_icon.ico"):
        if p.is_file():
            return p
    return None


def apply_window_icon(win, root=ROOT):
    """Poe o icone do port na janela/dialogo 'win' (Toplevel). True se pos; nunca levanta (icone nao e motivo para falhar)."""
    p = window_icon_path(root)
    if p is None:
        return False
    try:
        win.iconbitmap(str(p))
    except Exception:                      # tk.TclError: .ico invalido ou janela ja destruida
        return False
    return True


LAUNCHER_EXE = "LBP Launcher.exe"                                # T-632: a entrada unica do kit (desde a 0.4.5)
PLAY_EXES = ()         # ate a 0.4.4 (T-514); o launcher novo apaga
LAUNCHER_EXES = (LAUNCHER_EXE, "Open Launcher.exe", "Abrir Launcher.exe")
OLD_EXES = PLAY_EXES + LAUNCHER_EXES[1:]                          # os exes da raiz que a migracao tira (cleanup.migrate_exes)
GAME_SHORTCUT = {"pt": "Jogar LittleBigPlanet", "en": "Play LittleBigPlanet"}


# CRITICA_T43 (02/12): nomes genericos do Windows. Dois PCs com "User" cairiam na MESMA conta do Refresh do anfitriao.
NICK_GENERICO = {"user", "usuario", "usuário", "admin", "administrator", "administrador", "pc", "owner", "dono", "gamer",
                 "player", "jogador", "guest", "convidado", "default", "windows", "home", "casa", "test", "teste"}


def auto_nick(vals=None, environ=None, evitar=()):
    """T-276: o apelido do online sem campo na tela: [online] nick se valido; senao o usuario do Windows (sem espacos, ate
    16) se valido; senao 'Jogador' + 4 digitos fixos deste PC (o mesmo a cada vez).
    CRITICA_T43: nome generico do Windows (User, Admin...) ou igual a um de 'evitar' (o apelido do anfitriao) = Jogador####."""
    environ = os.environ if environ is None else environ
    fora = {str(e).strip().lower() for e in evitar if e}

    def serve(n, ini=False):
        return valid_nick(n) and n.lower() not in fora and (ini or n.lower() not in NICK_GENERICO)
    v = str((vals or {}).get(("online", "nick"), "") or "").strip()
    if serve(v, ini=True):
        return v
    u = (environ.get("USERNAME") or "").strip().replace(" ", "")[:16]
    if serve(u):
        return u
    import hashlib
    pc = (environ.get("COMPUTERNAME") or "") + "|" + (environ.get("USERNAME") or "")
    return "Jogador" + str(int(hashlib.sha256(pc.encode("utf-8")).hexdigest(), 16) % 10000).zfill(4)


def direct_play_target(root=ROOT, exe=None):
    """T-632: o atalho direto ao jogo, sem exe proprio na raiz: (python.exe, argumentos). O python.exe (com console, que
    mostra o progresso dos shaders) e o irmao do pythonw que roda o launcher; o script e launcher\jogar_direto.py."""
    exe = Path(exe or sys.executable)
    py = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    return py, '"{}" --pause-on-error'.format(Path(root) / "launcher" / "jogar_direto.py")


def game_shortcut_commands(root=ROOT, lang="en", icon=None, desktop=None, exe=None):
    """T-632: Avancado > atalho direto ao jogo, na area de trabalho e na pasta do port. [(comando, .lnk)]."""
    target, args = direct_play_target(root, exe)
    name = GAME_SHORTCUT["pt" if lang == "pt" else "en"]
    return [desktop_shortcut_command(target, name=name, desktop=d, icon=icon, args=args, workdir=root)
            for d in (desktop or desktop_dir(), str(root))]


# ---------------------------------------------------------------- T-904: o atalho 'Jogar LittleBigPlanet' volta (24/11, v0.6)
# Saiu na T-632 (v0.4.5) porque abriam o jogo antes de preparar. Agora o launcher cria SOZINHO, uma vez, so quando a
# preparacao do jogo E a pre-compilacao dos shaders terminaram por completo (direct_play_ready). Continua sendo um .lnk
# (python.exe + jogar_direto.py, direct_play_target): nenhum exe novo na raiz, entao o atualizador antigo (T-632c,
# RAIZ_PULAR) e a migracao dos exes (cleanup.migrate_exes) nao mudam. O jogar_direto confere de novo antes de abrir
# (direct_play_problem): preparacao invalida = abre o launcher em vez do jogo quebrado.
PLAY_SHORTCUT_STATE = "atalho_jogar"        # user\launcher.json: os .lnk que o launcher criou sozinho (nao recria se apagar)


def direct_play_problem(root=ROOT, state=None):
    """T-904: por que o atalho nao pode abrir o jogo agora (codigo) ou None. Barato: nao roda o exe.
    'jogo' (pasta do jogo sumiu ou nao e o jogo) | 'exe' (falta o exe da versao escolhida: play_problem) |
    'motor' (o port foi atualizado e o exe e do motor antigo, T-510)."""
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    game = state.get("game_dir")
    if not game or not Path(game).is_dir() or not is_game_dir(game):
        return "jogo"
    cmd, _which = play_command(root, state)
    if not cmd:
        return "exe"
    if exe_stale(cmd[0], root, state):
        return "motor"
    return None


def direct_play_ready(root=ROOT, state=None, vals=None, run=subprocess.run, hasher=None, reader=None):
    """T-904: (pronto, motivo). Pronto = direct_play_problem None E o cache de shaders completo para este exe + jogo +
    update/DLC (a mesma conta do Jogar em launch_game: ready-<tradutor>, ou o preparo em segundo plano ja terminado).
    motivo: o codigo do direct_play_problem, 'shaders' ou 'erro: ...'. Roda o exe so para ler a identidade (sem jogo)."""
    hasher = hasher or sha256_file
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    p = direct_play_problem(root, state)
    if p:
        return False, p
    try:
        vals = load_settings() if vals is None else vals
        cmd, _which = play_command(root, state)
        if not supports_precompile(cmd[0], reader):
            return True, None                           # exe sem pre-compilacao: nao ha o que esperar
        upd = update_ready(state, root)
        env_add, _tag = play_env(state["game_dir"], vals, None, root, update_dir=upd, ui_lang=state.get("idioma_launcher", "en"))
        env = merged_play_env(env_add)
        ident = None
        if SHC_SOURCE_FLAG in exe_reads(cmd[0], {SHC_SOURCE_FLAG}, reader=reader):
            ident = shader_source_identity(cmd, env, saves_dir(root), run=run)
        if shader_cache_ready(cmd[0], hasher, ident) or promote_ready(cmd[0], hasher, ident):
            return True, None
        return False, "shaders"
    except Exception as e:                              # nunca derruba o launcher: so nao cria o atalho
        return False, f"erro: {type(e).__name__}: {e}"


def auto_play_shortcut(root=ROOT, state=None, lang="en", icon=None, run=subprocess.run, ready=None, desktop=None, exe=None):
    """T-904: cria o atalho 'Jogar LittleBigPlanet' (area de trabalho + pasta do port) UMA vez, quando direct_play_ready.
    Devolve a lista dos .lnk criados ([] = nada feito: ja criou antes, ainda nao esta pronto ou falhou). Grava em
    state[PLAY_SHORTCUT_STATE]; quem chama salva o estado. Se a pessoa apagar o atalho depois, nao recria."""
    if state is None:
        state = load_state() if Path(root) == ROOT else {}
    if state.get(PLAY_SHORTCUT_STATE) or is_dev(Path(root)):
        return []
    ok, _why = (ready or direct_play_ready)(root, state)
    if not ok:
        return []
    made = []
    for cmd, lnk in game_shortcut_commands(root, lang, icon, desktop, exe):
        try:
            r = run(cmd, capture_output=True, text=True, timeout=60, **HIDDEN_CMD)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            made.append(lnk)
    if made:
        state[PLAY_SHORTCUT_STATE] = made
    return made


FOLDER_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
FOLDER_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"
FOLDER_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"


# T-262/T-263 (CRITICA_T41): a pasta do port no OneDrive (Documentos/Area de Trabalho sincronizados) prende arquivos no
# meio da montagem; raiz longa demais faz os caminhos do build passarem do limite do Windows. Sugestao: C:\Jogos.
RAIZ_MAX = 80
AVISO_ONEDRIVE = ("A pasta do port está no OneDrive ({pasta}): a sincronização prende arquivos no meio da montagem e "
                  "enche a sua nuvem. Mova a pasta do port para C:\\Jogos antes de começar.")
RECUSA_LONGA = ("O caminho da pasta do port tem {n} caracteres (o máximo é {max}): os arquivos da montagem passariam do "
                "limite do Windows. Mova a pasta do port para C:\\Jogos e abra o launcher de lá.")


def pasta_do_port(root=None, env=None):
    """(recusa, avisos) da pasta do port: recusa = frase (raiz longa demais) ou None; avisos = frases (OneDrive).
    As frases vem em pt com {pasta}/{n}/{max} ja preenchidos (o i18n traduz o molde antes: use as constantes)."""
    root = Path(root or ROOT)
    env = os.environ if env is None else env
    s = str(root)
    recusa = RECUSA_LONGA.format(n=len(s), max=RAIZ_MAX) if len(s) > RAIZ_MAX else None
    od = [os.path.normcase(os.path.normpath(env[k])) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
          if env.get(k)]
    alvo = os.path.normcase(os.path.normpath(s))
    no_od = any(alvo == d or alvo.startswith(d.rstrip("\\") + "\\") for d in od) or \
        any(p.lower() == "onedrive" or p.lower().startswith("onedrive - ") for p in root.parts)
    return recusa, ([AVISO_ONEDRIVE.format(pasta=s)] if no_od else [])


def known_folder(guid):
    """Pasta conhecida de verdade (SHGetKnownFolderPath): com o OneDrive, Documentos e Area de Trabalho ficam dentro
    dele. None se o Windows nao disser ou a pasta nao existir."""
    try:
        import ctypes
        import uuid

        class _GUID(ctypes.Structure):
            _fields_ = [("b", ctypes.c_ubyte * 16)]
        g = _GUID()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(guid).bytes_le, 16)
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            path = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            if path and os.path.isdir(path):
                return path
    except (AttributeError, OSError, ValueError):
        pass
    return None


def desktop_dir():
    """Area de trabalho de verdade (T-514): com o OneDrive ela vira OneDrive/Desktop (ou Area de Trabalho) e
    ~/Desktop nem existe. Pergunta ao Windows (SHGetKnownFolderPath); sem isso, ~/Desktop."""
    return known_folder(FOLDER_DESKTOP) or os.path.join(os.path.expanduser("~"), "Desktop")


def fixed_drives():
    """T-518: as letras dos discos fixos (HD/SSD internos e externos USB que o Windows ve como fixos), sem CD e rede."""
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        out = []
        for i in range(26):
            if mask & (1 << i):
                letter = chr(65 + i)
                if ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") == 3:     # DRIVE_FIXED
                    out.append(letter)
        return out
    except (AttributeError, OSError):
        return list("CDEFG")


def desktop_shortcut_command(target, name="Jogar LittleBigPlanet", desktop=None, icon=None, args=None, workdir=None):
    """Comando do PowerShell que cria o atalho na area de trabalho (so quando o usuario clica)."""
    desktop = desktop or desktop_dir()
    lnk = os.path.join(desktop, name + ".lnk")
    q = lambda v: str(v).replace("'", "''")
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');$s.TargetPath='{t}';"
          "$s.WorkingDirectory='{w}';").format(lnk=q(lnk), t=q(target), w=q(workdir or Path(target).parent))
    if args:
        ps += "$s.Arguments='{a}';".format(a=q(args))
    if icon and Path(icon).is_file():
        ps += "$s.IconLocation='{i},0';".format(i=q(icon))
    ps += "$s.Save()"
    return ["powershell", "-NoProfile", "-Command", ps], lnk


def play_direct(lan=False, root=ROOT, popen=subprocess.Popen, state=None, vals=None, progress=None):
    """'Jogar LittleBigPlanet.bat': abre com o que esta salvo (pasta do jogo, opcoes e, com lan=True, a LAN salva)."""
    if state is None:
        state = load_state()
        if Path(root) == ROOT and (fix_moved_paths(state, root) | portable_setup(state, root) | mount_game_iso(state)):   # T-673 / T-411 / T-877
            save_state(state)
    vals = load_settings() if vals is None else vals
    game = state.get("game_dir")
    if not game:
        raise FileNotFoundError("abra o Launcher uma vez e escolha a pasta do jogo")
    lan_cfg = None
    if lan:
        lan_cfg = {"papel": state.get("papel", "host"), "meu_ip": state.get("meu_ip", ""), "amigo_ip": state.get("amigo_ip", "")}
    return launch_game(game, vals, lan_cfg, root=root, popen=popen, progress=progress, state=state)


# ---------------------------------------------------------------- assistente de inicio (T-365; refeito na T-878, docs/release/PLANO_v0.6.md)
# Desenho do usuario (24/11): 1 idioma + apelido | 2 onde esta o jogo (disco: pasta ou ISO; digital: PKG + rap) | 3 preset
# de configuracao | botao "Preparar jogo" -> a tela classica do Preparar. Controle e video sairam do assistente (paginas
# Controles e Graficos continuam iguais).

WIZARD_STEPS = ("idioma", "jogo", "preset")
WIZARD_DONE = "assistente_feito"        # chave em user\launcher.json: o assistente ja foi concluido (ou pulado)

# Presets (T-878): SO opcoes que o launcher ja tem (core.SETTINGS); nada de variavel nova. Tabela em docs/ASSISTENTE_INICIO.md.
# 1080p (1,5x) e lida pelo exe desde a T-905 (RES_SCALE "1.5"); o 'mediano' e 1080p com filtros (pedido do usuario,
# coordenador 24/11, depois da T-905).
# 'fraco' = o mais leve (o padrao do port: 720p, sem filtros, medido a ~49 fps com a CPU a 50%).
PRESET_KEYS = (("video", "resolucao_interna"), ("video", "anisotropia"), ("video", "antisserrilhado"), ("video", "nitidez"),
               ("carga", "carga_rapida"), ("carga", "guardar_cache"), ("video", "taxa"))   # T-922: taxa no preset
PERFIS = {
    "fraco": {("video", "resolucao_interna"): "720p (1x)", ("video", "anisotropia"): "desligado",
              ("video", "antisserrilhado"): "desligado", ("video", "nitidez"): "0",
              ("carga", "carga_rapida"): "sim", ("carga", "guardar_cache"): "nao", ("video", "taxa"): "60"},
    "mediano": {("video", "resolucao_interna"): "720p (1x)",     # T-182: o runtime le RSX_RES_SCALE com atoi (1,5 vira 1): 1080p fora
                ("video", "anisotropia"): "8x",
                ("video", "antisserrilhado"): "FXAA", ("video", "nitidez"): "25",
                ("carga", "carga_rapida"): "sim", ("carga", "guardar_cache"): "sim", ("video", "taxa"): "60"},
    "forte": {("video", "resolucao_interna"): "1440p (2x)", ("video", "anisotropia"): "16x",   # T-944 (26/11): 1440p
              ("video", "antisserrilhado"): "FXAA", ("video", "nitidez"): "50",
              ("carga", "carga_rapida"): "sim", ("carga", "guardar_cache"): "sim",
              ("video", "taxa"): "60"},    # T-182: o LBP nao tem taxa de 120 (a opcao e escondida); o forte tambem fica em 60
}
PERFIL_PERSONALIZADO = "personalizado"
PERFIL_LEGADO = {"normal": "mediano"}     # perfil gravado antes da T-878 (o 'normal' era 720p + anisotropia 4x)
PERFIL_PADRAO = "mediano"


def needs_setup(state=None, state_path=None, settings_path=None):
    """Primeira vez? So quando nao ha configuracao nenhuma (nem user\\launcher.json nem port_settings.ini) e o
    assistente nao foi concluido/pulado. Quem ja usava o launcher nao ve o assistente; 'Refazer' fica em Avancado."""
    st = load_state(state_path) if state is None else state
    if st.get(WIZARD_DONE):
        return False
    return not (Path(state_path or STATE_FILE).is_file() or Path(settings_path or SETTINGS_FILE).is_file())


def apply_profile(vals, name, keep=()):
    """Copia de vals com o perfil aplicado. keep = chaves (sec, key) que o usuario escolheu na mao e o perfil respeita."""
    out = dict(vals)
    for k, v in PERFIS[PERFIL_LEGADO.get(name, name)].items():
        if k not in keep:
            out[k] = v
    return out


def profile_of(vals):
    """Preset que bate exatamente com vals nas opcoes do preset, ou None (personalizado)."""
    for name, opts in PERFIS.items():
        if all(vals.get(k) == v for k, v in opts.items()):
            return name
    return None


def wizard_apply(vals, state, answers, defaults=None):
    """Resultado do assistente (puro, sem tela): devolve (vals, state) novos.

    answers: idioma (do launcher, 'pt'|'en'), idioma_jogo (nome em GAME_LANGS), nick (apelido do online; vazio = o padrao
    de hoje, sem apelido; invalido e ignorado), game_dir (pasta do disco ou a raiz da ISO montada), game_iso (ISO do disco,
    ou None/'' para pasta), perfil ('fraco'|'mediano'|'forte'|'personalizado') e custom ({(sec, key): valor} da janela
    Personalizado). Ainda aceita as respostas do assistente antigo (modo_janela, resolucao_interna, vsync, tipo).
    """
    defaults = defaults or {(s, k): d for s, k, _l, _o, d, _v in SETTINGS}
    vals, state = dict(vals), dict(state)
    if answers.get("idioma") in ("pt", "en"):
        state["idioma_launcher"] = answers["idioma"]
    if answers.get("game_dir") is not None:
        state["game_dir"] = answers["game_dir"].strip()
    if "game_iso" in answers:
        if answers["game_iso"]:
            state["game_iso"] = str(answers["game_iso"]).strip()
        else:
            state.pop("game_iso", None)
    if answers.get("fonte") in ("disco", "digital"):        # T-878: versao do jogo (digital = NPUA80316 + .rap, digital.py)
        if state.get("fonte_jogo", "disco") != answers["fonte"]:
            # trocou disco <-> digital: a atualizacao de um nao serve ao outro (o runtime confere o codigo) e a digital
            # so roda na 1.12; o Preparar acha ou baixa a certa de novo
            for k in ("update_dir", "update_pulado", "update_perguntado", "jogo_ok"):
                state.pop(k, None)
        if answers["fonte"] == "digital":
            state.pop("update_pulado", None)
            if state.get("versao") == "1.00":
                state.pop("versao", None)
        state["fonte_jogo"] = answers["fonte"]
    if answers.get("idioma_jogo") in GAME_LANGS:
        vals[("idioma", "jogo")] = answers["idioma_jogo"]
    nick =(answers.get("nick") or "").strip()
    if nick and valid_nick(nick):
        vals[("online", "nick")] = nick
    chosen = {("video", "modo_janela"): answers.get("modo_janela"), ("video", "resolucao_interna"): answers.get("resolucao_interna"),
              ("video", "vsync"): answers.get("vsync"), ("controles", "tipo"): answers.get("tipo")}
    for (sec, key), v in chosen.items():
        opts = next(o for s, k, _l, o, _d, _v in SETTINGS if (s, k) == (sec, key))
        if v is not None and v in opts:
            vals[(sec, key)] = v
    keep = {("video", "resolucao_interna")} if answers.get("resolucao_tocada") else set()   # assistente antigo
    name = PERFIL_LEGADO.get(answers.get("perfil"), answers.get("perfil"))   # None = sem preset escolhido: nao aplica
    if name in PERFIS:
        vals = apply_profile(vals, name, keep)
        state["perfil"] = name
    elif name == PERFIL_PERSONALIZADO:
        for (sec, key), v in (answers.get("custom") or {}).items():
            opts = next((o for s, k, _l, o, _d, _v in SETTINGS if (s, k) == (sec, key)), None)
            if opts and v in opts:
                vals[(sec, key)] = v
        state["perfil"] = PERFIL_PERSONALIZADO
    state[WIZARD_DONE] = True
    return vals, state


def check_game_rows(game_dir, ref=None, hasher=sha256_file, key=None):
    """O mesmo que check_game, mas estruturado para a tela traduzir (T-365): (ok, [(ok_da_linha, chave_pt, {campos})]).
    A chave e o texto em portugues que passa por t(); os campos entram com str.format depois da traducao.
    T-877: game_dir pode ser um arquivo .iso (lido sem montar; key = chave do disco para a ISO cifrada)."""
    if iso.is_iso_path(game_dir):
        return check_iso_rows(game_dir, ref, key)
    ref = ref or reference()
    try:
        sfo, eboot = find_game_files(game_dir)
        info = parse_sfo(sfo)
        return _check_rows(info, lambda: hasher(eboot), ref)
    except (OSError, ValueError, KeyError, struct.error) as e:       # SFO truncado, EBOOT travado, pasta errada...
        return False, [(False, "Não consegui ler o jogo nesta pasta: {erro}", dict(erro=str(e)))]


def _check_rows(info, eboot_sha, ref):
    title_id, ver = info.get("TITLE_ID", "?"), info.get("APP_VER", info.get("VERSION", "?"))
    rows = [(True, "Jogo: {title}  |  código {id}  |  versão {ver}", dict(title=info.get("TITLE", "?"), id=title_id, ver=ver))]
    ok = True
    if title_id != ref["title_id"]:
        ok = False
        rows.append((False, "O código é {id}; este port é do {ref} (jogo digital americano).", dict(id=title_id, ref=ref["title_id"])))
    sha = eboot_sha()
    if sha == ref["eboot_sha256"]:
        rows.append((True, "EBOOT.BIN igual ao da versão 01.30 usado no port.", {}))
    else:
        ok = False
        rows.append((False, "EBOOT.BIN diferente da versão 01.30 (SHA {sha}...). Escolha a pasta do jogo "
                            "digital com a 01.30 instalada.", dict(sha=sha[:16])))
    return ok, rows


# estado de uma ISO conferida (check_iso): 'aberta' = pode montar ja; 'chave' = cifrada, falta a chave; 'chave_errada';
# 'decifrar' = cifrada com a chave certa: o launcher cria a copia decifrada antes de montar
ISO_OPEN, ISO_NEEDS_KEY, ISO_BAD_KEY, ISO_DECRYPT = "aberta", "chave", "chave_errada", "decifrar"


def check_iso(path, ref=None, key=None):
    """T-877: confere a ISO do disco sem montar. Devolve (ok, linhas, estado ISO_*). A chave so fica na memoria."""
    ref = ref or reference()
    rows = [(True, "ISO: {nome} ({gb} GB)", dict(nome=Path(path).name, gb=f"{Path(path).stat().st_size / 2**30:.1f}"))]
    try:
        with iso.Iso(path, key=key) as im:
            encrypted = im.needs_key()
            if encrypted and im.key is None:
                rows.append((False, "Esta ISO está criptografada. Escolha o arquivo .dkey do SEU disco (ou digite a chave "
                                    "de 32 caracteres). O launcher não busca nem cria chaves.", {}))
                return False, rows, ISO_NEEDS_KEY
            if encrypted and not im.key_ok():
                rows.append((False, "A chave não abre esta ISO (é de outro disco ou está errada).", {}))
                return False, rows, ISO_BAD_KEY
            sfo = im.read_file("PS3_GAME/PARAM.SFO")
            ok, more = _check_rows(parse_sfo_bytes(sfo), lambda: im.sha256("PS3_GAME/USRDIR/EBOOT.BIN"), ref)
            rows += more
            if ok and encrypted:
                rows.append((True, "ISO criptografada: com a chave, o launcher cria uma cópia decifrada ({gb} GB) e usa ela.",
                             dict(gb=f"{im.size / 2**30:.1f}")))
            return ok, rows, (ISO_DECRYPT if encrypted else ISO_OPEN)
    except FileNotFoundError as e:
        rows.append((False, "Esta ISO não tem o jogo do PS3 (falta {arq}).", dict(arq=str(e).replace("nao achei ", "").replace(" na ISO", ""))))
    except (OSError, ValueError, KeyError, struct.error) as e:
        rows.append((False, "Não consegui ler a ISO: {erro}", dict(erro=str(e))))
    return False, rows, None


def check_iso_rows(path, ref=None, key=None):
    ok, rows, _state = check_iso(path, ref, key)
    return ok, rows


def mount_game_iso(state, mounter=iso.mount):
    """T-877: o jogo e uma ISO (state['game_iso']): monta pelo Windows (so leitura) e aponta game_dir para a unidade.
    So mexe se a ISO existe e a pasta atual nao e o jogo (ISO desmontada depois de reiniciar, letra trocada). True se mudou."""
    p = state.get("game_iso")
    if not p or not Path(p).is_file():
        return False
    g = state.get("game_dir")
    if g and Path(g).is_dir() and is_game_dir(g):
        return False
    try:
        root = mounter(p)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    if is_game_dir(root) and root != g:
        state["game_dir"] = root
        return True
    return False


# ---------------------------------------------------------------- instalar o que falta (T-366, docs/META_RELEASE_v0.2.md B)
# So fontes OFICIAIS pelo winget (repositorio 'winget' da Microsoft), so os 4 componentes do check_tools, nunca nada do jogo.
# O botao mostra lista, tamanho e origem e pede confirmacao ANTES; aceitar a instalacao aceita os termos de licenca de cada
# pacote (--accept-package-agreements): o texto da confirmacao diz isso. O tamanho e' aproximado (o winget mostra o real).

VCREDIST_NAME = "Runtime C++ da Microsoft (x64)"
TOOL_PACKAGES = {
    # T-569: primeiro o runtime C++ (MSVCP140/VCRUNTIME140, ~25 MB): o jogo e o PSASBR-shaders.exe precisam dele para abrir
    # e, com as pecas portateis no lugar do VS, nada mais o instala. A ferramenta de shaders espera por ele.
    # T-161 (LBP1): sem winget. O instalador oficial (aka.ms) com a assinatura Microsoft conferida, em silencio
    # (launcher/vcredist.py); o winget so como plano B (PORT_VCREDIST_WINGET=1).
    VCREDIST_NAME: {"id": "Runtime C++ (instalador oficial)", "size": "~25 MB", "origin": "Microsoft (aka.ms, assinado)",
                    "need_gb": 0.1, "url": "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist",
                    "portable": "vcredist", "winget_id": "Microsoft.VCRedist.2015+.x64", "winget_size": "~25 MB",
                    "winget_origin": "Microsoft (winget)", "winget_need_gb": 0.1},
    # T-569: no lugar do VS Build Tools, so as pecas do MSVC (CRT) e do Windows SDK que o build usa (launcher/
    # msvc_portable.py, a ideia do xwin): baixadas direto do servidor do Visual Studio, cada arquivo conferido pelo SHA-256
    # do catalogo da Microsoft, ~0,1 GB de download (~0,4 GB no disco) em %LOCALAPPDATA%\LBPPort\MSVC. Sem o msiexec:
    # as tabelas da MSI pelo msi.dll e as .cab pelo expand.exe. O build.bat pula o vcvars quando
    # elas existem. A licenca (a do VS Build Tools) aparece na confirmacao. Plano B: o VS Build Tools pelo winget se as
    # pecas falharem, ou sempre com PORT_MSVC_WINGET=1.
    "Visual Studio Build Tools (C++ x64)": {
        "id": "MSVC/SDK portáteis", "size": "~0,4 GB no disco (baixa ~0,1 GB)",
        "origin": "Microsoft (servidor do Visual Studio)", "need_gb": 1.5,
        "url": "https://visualstudio.microsoft.com/downloads/", "portable": "msvc", "license": msvc_portable.LICENSE_URL,
        "winget_id": "Microsoft.VisualStudio.BuildTools", "winget_size": "~3 GB", "winget_origin": "Microsoft (winget)",
        "winget_need_gb": 3,
        # T-548 (08/11): so as 2 pecas que o build usa (compilador/CRT x64 e o Windows SDK 26100), sem a carga inteira
        # nem o recomendado (antes ~8 GB). O build.bat acha o VS pelo vswhere -requires VC.Tools.x86.x64. Tamanho estimado.
        # --passive mostra a barra do proprio instalador, --wait espera acabar
        "override": ("--passive --wait --norestart --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 "
                     "--add Microsoft.VisualStudio.Component.Windows11SDK.26100")},
    # T-552: o LLVM portatil enxuto (launcher/llvm_portable.py, docs/LLVM_MINIMO.md): so o que o build usa, ~0,25 GB no
    # disco em %LOCALAPPDATA%\LBPPort\LLVM, tirado do .tar.xz do release oficial no GitHub e conferido pelo SHA-256
    # publicado. O download (~1 GB) passa pelo disco e e' apagado no fim (need_gb conta os dois). Plano B: o pacote
    # completo do winget (LLVM.LLVM, medido 3,75 GB na VM de 28/10) se o portatil falhar, ou sempre com PORT_LLVM_WINGET=1.
    "LLVM (clang-cl)": {"id": f"LLVM portátil {llvm_portable.VERSION}", "size": "~0,25 GB no disco (baixa ~1 GB)",
                        "origin": "LLVM Project (release oficial no GitHub)", "need_gb": 1.5,
                        "url": "https://github.com/llvm/llvm-project/releases", "portable": "llvm",
                        "winget_id": "LLVM.LLVM", "winget_size": "~4 GB", "winget_origin": "LLVM Project (winget)",
                        "winget_need_gb": 4},
    # T-161 (LBP1): o CMake portatil (launcher/cmake_portable.py, zip oficial da Kitware no GitHub com SHA-256 fixado)
    # em %LOCALAPPDATA%\LBPPort\CMake; o winget so como plano B (PORT_CMAKE_WINGET=1).
    "CMake": {"id": f"CMake portátil {cmake_portable.VERSION}", "size": "~0,1 GB no disco (baixa ~52 MB)",
              "origin": "Kitware (release oficial no GitHub)", "need_gb": 0.3, "url": "https://cmake.org/download/",
              "portable": "cmake", "winget_id": "Kitware.CMake", "winget_size": "~40 MB", "winget_origin": "Kitware (winget)",
              "winget_need_gb": 0.5},
    # T-161 (LBP1): o Ninja portatil (launcher/ninja_portable.py, zip oficial do GitHub com SHA-256 fixado) em
    # %LOCALAPPDATA%\LBPPort\Ninja; o winget so como plano B (PORT_NINJA_WINGET=1).
    "Ninja": {"id": f"Ninja portátil {ninja_portable.VERSION}", "size": "~0,3 MB", "origin": "Ninja (release oficial no GitHub)",
              "need_gb": 0.1, "url": "https://github.com/ninja-build/ninja/releases", "portable": "ninja",
              "winget_id": "Ninja-build.Ninja", "winget_size": "~1 MB", "winget_origin": "Ninja (winget)", "winget_need_gb": 0.1},
}


# T-434: o RPCS3 (passo de decriptar) precisa do runtime C++ da Microsoft; num Windows novo ele nao abre
# ("CONCRT140.dll / MSVCP140.dll nao foi encontrado", visto na VM limpa em 02/11). Pacote oficial, so pelo winget.
VCREDIST_ID = "Microsoft.VCRedist.2015+.x64"
VCREDIST_DLLS = ("msvcp140.dll", "concrt140.dll", "vcruntime140.dll", "vcruntime140_1.dll")


def vcredist_ok(sysdir=None, exists=os.path.exists):
    """True se o runtime C++ x64 (2015-2022) esta instalado (as DLLs que o RPCS3 pede em System32)."""
    sysdir = sysdir or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    return all(exists(os.path.join(sysdir, d)) for d in VCREDIST_DLLS)


def vcredist_command(winget):
    return [winget, "install", "--id", VCREDIST_ID, "--exact", "--source", "winget",
            "--accept-package-agreements", "--accept-source-agreements", "--silent"]


def winget_path(which=shutil.which):
    """Caminho do winget ou None (sem ele o launcher so mostra os links oficiais)."""
    return which("winget")


def missing_tools(tools=None, state=None):
    """Nomes (de TOOL_PACKAGES) que o check_tools marcou como faltando."""
    tools = check_tools(state=state) if tools is None else tools
    return [name for name, ok, _tip in tools if not ok and name in TOOL_PACKAGES]


LLVM_PORTABLE_SCRIPT = str(Path(__file__).resolve().parent / "llvm_portable.py")
MSVC_PORTABLE_SCRIPT = str(Path(__file__).resolve().parent / "msvc_portable.py")
NINJA_PORTABLE_SCRIPT = str(Path(__file__).resolve().parent / "ninja_portable.py")
VCREDIST_SCRIPT = str(Path(__file__).resolve().parent / "vcredist.py")
CMAKE_PORTABLE_SCRIPT = str(Path(__file__).resolve().parent / "cmake_portable.py")
# tipo de pacote portatil -> (script deste launcher, variavel que volta ao winget, linha do plano B, aviso quando falha)
PORTABLE = {
    "llvm": (LLVM_PORTABLE_SCRIPT, "PORT_LLVM_WINGET",
             "(se o LLVM portátil falhar: o pacote completo do LLVM pelo winget, ~4 GB)",
             "     O LLVM portátil não deu certo; tentando o pacote completo do LLVM pelo winget."),
    "msvc": (MSVC_PORTABLE_SCRIPT, "PORT_MSVC_WINGET",
             "(se as peças portáteis falharem: o Visual Studio Build Tools pelo winget, ~3 GB)",
             "     As peças portáteis do MSVC não deram certo; tentando o Visual Studio Build Tools pelo winget."),
    "ninja": (NINJA_PORTABLE_SCRIPT, "PORT_NINJA_WINGET",
              "(se o Ninja portátil falhar: o Ninja pelo winget)",
              "     O Ninja portátil não deu certo; tentando o Ninja pelo winget."),
    "cmake": (CMAKE_PORTABLE_SCRIPT, "PORT_CMAKE_WINGET",
              "(se o CMake portátil falhar: o CMake pelo winget)",
              "     O CMake portátil não deu certo; tentando o CMake pelo winget."),
    "vcredist": (VCREDIST_SCRIPT, "PORT_VCREDIST_WINGET",
                 "(se o instalador oficial falhar: o runtime C++ pelo winget)",
                 "     O instalador oficial do runtime C++ não deu certo; tentando pelo winget."),
}


def _portable(p, env=None):
    """O pacote usa a versao portatil (T-552 LLVM, T-569 MSVC/SDK)? PORT_LLVM_WINGET=1 / PORT_MSVC_WINGET=1 voltam ao
    pacote completo do winget."""
    env = os.environ if env is None else env
    kind = p.get("portable")
    return bool(kind) and env.get(PORTABLE[kind][1]) != "1"


def winget_command(pkg_id, winget, override=None):
    """Comando do winget: id exato, fonte 'winget', nada alem do pacote oficial."""
    cmd = [winget, "install", "--id", pkg_id, "--exact", "--source", "winget",
           "--accept-package-agreements", "--accept-source-agreements"]
    return cmd + (["--override", override] if override else ["--silent"])


def install_command(name, winget, env=None):
    """Comando de um componente: o winget ou, para o LLVM, o llvm_portable.py deste launcher (que so baixa do release
    oficial no GitHub e confere o SHA-256 publicado antes de extrair)."""
    p = TOOL_PACKAGES[name]
    if _portable(p, env):
        return [sys.executable, "-u", PORTABLE[p["portable"]][0], "instalar"]
    return winget_command(p.get("winget_id", p["id"]), winget, p.get("override"))


def install_plan(missing, winget, env=None):
    """[{nome, id, origem, tamanho, url, need_gb, cmd, fallback}] na ordem do TOOL_PACKAGES. cmd None quando nao ha
    winget (sem ele o launcher nao pede confirmacao e so mostra os links oficiais; o LLVM portatil segue a mesma regra).
    fallback: o comando do winget (pacote completo do LLVM) que entra se o LLVM portatil falhar."""
    plan = []
    for name in TOOL_PACKAGES:
        if name in missing:
            p = TOOL_PACKAGES[name]
            port = _portable(p, env)
            if p.get("portable") and not port:
                pid, origin, size, need = p["winget_id"], p["winget_origin"], p["winget_size"], p["winget_need_gb"]
            else:
                pid, origin, size, need = p["id"], p["origin"], p["size"], p.get("need_gb", 0)
            plan.append({"nome": name, "id": pid, "origem": origin, "tamanho": size, "url": p["url"], "need_gb": need,
                         # T-161 (LBP1): o portatil nao precisa do winget (so o plano B precisa)
                         "cmd": install_command(name, winget, env) if (winget or port) else None,
                         "fallback": winget_command(p["winget_id"], winget, p.get("override")) if winget and port else None,
                         "fallback_gb": p["winget_need_gb"] if port else 0,
                         "tipo": p["portable"] if port else None, "licenca": p.get("license") if port else None,
                         "versao": llvm_portable.VERSION if port and p["portable"] == "llvm" else None})
    return plan


def precisa_winget(plan):
    """T-236: algum programa do plano so instala pelo winget? (todos os do kit tem instalacao propria; sem winget so se
    perde o plano B). Usa o 'cmd' que o install_plan ja deixa vazio quando nao ha como."""
    return any(not p["cmd"] for p in plan)


def format_plan(plan, t=lambda s: s, note=None):
    """Linhas da confirmacao: o que sera instalado, de onde vem e quanto baixa."""
    out = []
    for s in plan:
        shown = dict(s, origem=t(s["origem"]), tamanho=t(s["tamanho"]))
        if s.get("versao"):
            shown["id"] = t("LLVM portátil {versao}").format(versao=s["versao"])
        elif s.get("tipo"):
            shown["id"] = t(s["id"])
        out.append(t("  - {nome}: {id}  [origem: {origem}; tamanho: {tamanho}]").format(**shown))
        if s.get("licenca"):                              # T-569: a licenca da Microsoft na tela, antes do aceite
            out.append("    " + t("licença (aceita ao instalar): {url}").format(url=s["licenca"]))
        if s.get("fallback"):                             # T-552: o plano B aparece ANTES da confirmacao
            out.append("    " + t(PORTABLE[s.get("tipo") or "llvm"][2]))
    if any(s["nome"].startswith("Visual Studio") for s in plan):
        note = vs_note() if note is None else note
        if note:                                          # T-519: quem tem o VS 2022 entende por que vem outro
            out.append("    " + t(note[0]).format(**note[1]))
    return out


def refresh_path_from_registry(environ=None, reader=None):
    """Depois de instalar programas, o PATH deste processo esta velho (o winget grava no registro, nao aqui): junta ao PATH
    as pastas novas de HKLM e HKCU, sem repetir nem tirar nada. Visto na VM limpa (T-366): o CMake instalado aparecia como 'ainda falta'.
    reader() devolve a lista de valores Path do registro (so para teste); fora do Windows nao faz nada."""
    environ = os.environ if environ is None else environ
    if reader is None:
        if sys.platform != "win32":
            return environ.get("PATH", "")
        def reader():
            import winreg
            vals = []
            for root, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                              (winreg.HKEY_CURRENT_USER, "Environment")):
                try:
                    with winreg.OpenKey(root, sub) as k:
                        vals.append(winreg.QueryValueEx(k, "Path")[0])
                except OSError:
                    pass
            return vals
    atual = [x for x in environ.get("PATH", "").split(os.pathsep) if x]
    vistos = {x.lower().rstrip("\\") for x in atual}
    for val in reader():
        for pasta in os.path.expandvars(val).split(os.pathsep):
            if pasta and pasta.lower().rstrip("\\") not in vistos:
                atual.append(pasta)
                vistos.add(pasta.lower().rstrip("\\"))
    environ["PATH"] = os.pathsep.join(atual)
    return environ["PATH"]


def _free_gb(disk_usage=shutil.disk_usage):
    """(disco, GB livres) do disco onde o winget instala (o do sistema); None se nao der para medir."""
    disco = os.environ.get("SystemDrive", "C:") + "\\"
    try:
        return disco, disk_usage(disco).free / 1e9
    except OSError:
        return None


INSTALL_TIMEOUT_MIN = {"Visual Studio Build Tools (C++ x64)": 120, "LLVM (clang-cl)": 90}   # T-521; os outros: 15
# T-552: o LLVM portatil baixa ~1 GB (um segundo clique continua de onde parou); 90 min cabe ~1,5 Mbit/s.
_SPIN = re.compile(r"^[\s\-\\|/]*$")                   # o giro - \ | / do winget
_BAR = re.compile("[▀-▟]" r"|\d+(\.\d+)?\s*[KMG]B\s*/\s*\d")    # blocos da barra ou "12 MB / 300"


def run_live(cmd, log, name="", t=lambda s: s, timeout_min=15, popen=subprocess.Popen, clock=time.monotonic,
             beat_s=60, bar_s=15):
    """T-521: roda o winget mostrando a saida AO VIVO (antes so aparecia no fim, e o VS leva dezenas de minutos),
    um 'ainda instalando X... N min' a cada beat_s e para depois de timeout_min. Devolve o codigo de saida
    (-3 = passou do tempo). As barras de progresso do winget (redesenhadas com CR) saem no maximo a cada bar_s."""
    import queue
    p = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    q = queue.Queue()

    def reader():
        try:
            for line in p.stdout:
                q.put(line)
        finally:
            q.put(None)
    threading.Thread(target=reader, daemon=True).start()
    start = last_beat = clock()
    last_bar = -1e9
    done_reading = False
    while True:
        try:
            line = q.get(timeout=1)
        except queue.Empty:
            line = ""
        if line is None:
            done_reading = True
        elif line:
            ln = line.rstrip()
            now = clock()
            if ln.strip() and not _SPIN.match(ln):
                if _BAR.search(ln):
                    if now - last_bar >= bar_s:
                        log("     " + ln.strip())
                        last_bar = now
                else:
                    log("     " + ln)
        now = clock()
        if done_reading and p.poll() is not None:
            return p.returncode
        if done_reading:
            try:
                return p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        if now - start > timeout_min * 60:
            p.kill()
            log(t("     {nome}: passou de {m} min sem terminar; parei. Clique de novo para tentar outra vez.").format(
                nome=name, m=timeout_min))
            return -3
        if now - last_beat >= beat_s:
            last_beat = now
            log(t("     ainda instalando {nome}... {m} min").format(nome=name, m=int((now - start) // 60)))


def _run_install_cmd(cmd, name, run, log, t):
    """Roda um comando de instalacao e devolve o codigo (-1 = nem abriu). run None = ao vivo (run_live)."""
    try:
        if run is None:                                     # T-521: ao vivo, com aviso a cada minuto e tempo limite
            return run_live(cmd, log, name, t, INSTALL_TIMEOUT_MIN.get(name, 15))
        # T-434: sem janela de console (do pythonw saia uma janela preta vazia por cima do launcher, escondendo o UAC)
        p = run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in (p.stdout or "").splitlines():
            if line.strip():
                log("     " + line.rstrip())
        return p.returncode
    except OSError as e:
        log(t("     erro ao rodar o winget: {erro}").format(erro=e))
        return -1


def install_missing(plan, simulate=True, run=None, log=print, progress=None, recheck=None, t=lambda s: s,
                    disk_usage=shutil.disk_usage):
    """Roda (ou, com simulate=True, so MOSTRA) os comandos do plano, um por componente, e confere de novo no fim.

    log(texto) recebe cada linha (t traduz os textos fixos); progress(i, n, nome) avisa o passo atual. Devolve {resultados: [(nome, rc|None)], faltando: [...]}.
    Falha de um componente nao impede os outros (o resumo diz quais falharam). simulate: nada e executado (rc None).
    Antes de instalar confere o espaco livre no disco do sistema (need_gb de cada componente): sem espaco, para com a mensagem
    (quanto falta e onde) e devolve sem_espaco=True; nada e' instalado pela metade (v0.3, a VM de 28/10 ficou sem disco no LLVM)."""
    recheck = recheck or check_tools
    results, recusados = [], []
    n = len(plan)
    free = None if simulate else _free_gb(disk_usage)
    if free:
        todo = [st for st in plan if st["cmd"]]
        total = sum(st.get("need_gb", 0) for st in todo)
        if total > free[1]:
            log(t("  Pouco espaço livre em {disco}: instalar tudo precisa de ~{precisa} GB e há só {livre} GB "
                  "(faltam ~{falta} GB). Libere espaço e clique de novo; nada foi instalado.").format(
                disco=free[0], precisa=f"{total:.1f}", livre=f"{free[1]:.1f}", falta=f"{total - free[1]:.1f}"))
            return {"resultados": [(st["nome"], -2) for st in todo], "faltando": [st["nome"] for st in todo], "sem_espaco": True}
    for i, step in enumerate(plan, 1):
        if progress:
            progress(i, n, step["nome"])
        if not step["cmd"]:
            log(t("  {nome}: sem winget; baixe do site oficial: {url}").format(nome=step["nome"], url=step["url"]))
            results.append((step["nome"], None))
            continue
        shown = " ".join(f'"{c}"' if " " in c else c for c in step["cmd"])
        if simulate:
            log(t("  SIMULAR ({i}/{n}) {cmd}").format(i=i, n=n, cmd=shown))
            results.append((step["nome"], None))
            continue
        free = _free_gb(disk_usage)
        if free and step.get("need_gb", 0) > free[1]:        # o disco encheu no meio (o instalador anterior comeu o espaco)
            log(t("  Pouco espaço livre em {disco}: {nome} precisa de ~{precisa} GB e há só {livre} GB "
                  "(faltam ~{falta} GB). Libere espaço e clique de novo; o resto não foi instalado.").format(
                disco=free[0], nome=step["nome"], precisa=f"{step['need_gb']:.1f}", livre=f"{free[1]:.1f}",
                falta=f"{step['need_gb'] - free[1]:.1f}"))
            results.append((step["nome"], -2))
            refresh_path_from_registry()
            return {"resultados": results, "faltando": missing_tools(recheck()), "sem_espaco": True}
        log(f"  ({i}/{n}) {step['nome']}: {shown}")
        rc = _run_install_cmd(step["cmd"], step["nome"], run, log, t)
        if rc == vcredist.RC_UAC and step.get("tipo") == "vcredist":   # T-236: recusado; o winget pediria a mesma permissao
            log(t("  A permissão do Windows foi recusada: {nome} não foi instalado.").format(nome=step["nome"]))
            recusados.append(step["nome"])
        elif rc != 0 and step.get("fallback"):              # T-552/T-569: o portatil falhou -> o pacote completo do winget
            log(t(PORTABLE[step.get("tipo") or "llvm"][3]))
            free = _free_gb(disk_usage)
            if free and step.get("fallback_gb", 0) > free[1]:
                log(t("  Pouco espaço livre em {disco}: {nome} precisa de ~{precisa} GB e há só {livre} GB "
                      "(faltam ~{falta} GB). Libere espaço e clique de novo; o resto não foi instalado.").format(
                    disco=free[0], nome=step["nome"], precisa=f"{step['fallback_gb']:.1f}", livre=f"{free[1]:.1f}",
                    falta=f"{step['fallback_gb'] - free[1]:.1f}"))
            else:
                log("  " + " ".join(f'"{c}"' if " " in c else c for c in step["fallback"]))
                rc = _run_install_cmd(step["fallback"], step["nome"], run, log, t)
        results.append((step["nome"], rc))
    if not simulate:
        refresh_path_from_registry()
    missing = [] if simulate else missing_tools(recheck())
    return {"resultados": results, "faltando": missing, "recusados": [x for x in recusados if x in missing]}


def install_main(argv=None, which=shutil.which, tools=None, out=print, run=subprocess.run, recheck=None):
    """python launcher/core.py instalar [--simular | --confirmo]
    --simular: mostra o plano e os comandos, sem instalar. --confirmo: instala DE VERDADE (so para o teste em Windows limpo,
    T-366; o aviso de baixar/instalar/aceitar licencas e' o proprio argumento). Sem nenhum dos dois, so mostra o plano e sai com 2.
    Codigo de saida: 0 = nada falta (ou simulado), 1 = ainda falta algo depois de instalar, 2 = nada foi feito."""
    argv = list(sys.argv[2:] if argv is None else argv)
    simulate = "--simular" in argv
    missing = missing_tools(tools)
    if not missing:
        out("Nada falta: todas as ferramentas ja estao no PC.")
        return 0
    plan = install_plan(missing, winget_path(which))
    out("Vai instalar (so fontes oficiais, via winget):")
    for ln in format_plan(plan):
        out(ln)
    if "--confirmo" in argv and not simulate:
        res = install_missing(plan, simulate=False, run=run, log=out, recheck=recheck)
        if res["faltando"]:
            out("Ainda falta: " + ", ".join(res["faltando"]))
            return 1
        out("Tudo pronto para compilar.")
        return 0
    if not simulate:
        out("Isto baixa e instala programas e aceita os termos de licenca de cada um. Rode com --simular para so ver os comandos "
            "(ou --confirmo para instalar de verdade).")
        return 2
    install_missing(plan, simulate=True, log=out)
    return 0


if __name__ == "__main__" and sys.argv[1:2] == ["instalar"]:
    sys.exit(install_main())
