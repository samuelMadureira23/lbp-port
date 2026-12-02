"""T-401: a aba Preparar em 1 botão (PREPARAR O JOGO). Aqui só a lógica, sem tela, para testar:
- acha sozinho o RPCS3 (pasta com rpcs3.exe), o jogo (config/games.yml do RPCS3 ou varredura curta) e a atualização 1.12
  (dev_hdd0/game/BCUS98472 do RPCS3);
- diz o estado de cada etapa (feito / automático / pergunta / pulado) e qual é a próxima;
- tempos e tamanhos MEDIDOS (não chutados), com a origem anotada.
A tela (launcher.py) chama plan() e faz a 1ª etapa não feita; depois chama plan() de novo. Nada é baixado nem instalado
aqui; a instalação continua no core.install_missing, com a confirmação de sempre.
"""
import os
import re
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

import core
import iso

TITLE = "NPUA80472"        # LBP1 (T-161): o jogo digital, em dev_hdd0/game do RPCS3
STEPS = ("jogo", "decriptar", "update", "programas", "montar")

# Medido no PC de desenvolvimento em 28/10 00:33-00:54 (claude-leve, kit ponta a ponta T-368; logs
# work/runs/leve-t368-e2e-*.log): 1.00 = loader 1 s + PPU 51 s + SPU 48 s + compilar 512 s; 1.12 = 2 + 57 + 12 + 458 s.
# Num PC mais fraco leva mais; a tela mostra "~N min neste PC de referência" e grava o tempo real do usuário.
# T-558: com o update o preparo monta SÓ a 1.12, que soma o passo lift_spu_comum (jobs SPU + áudio do ELF 1.00): 41 s
# medidos em 08/11 (kit v0.4.2 do zero, work/runs/claude-prep/t558/depois.log; o lift_spu inteiro do 1.00 levou 47,5 s).
SECONDS_100 = 1 + 51 + 48 + 512
# T-236: segundos de cada etapa da receita, MEDIDOS no PC de referencia (receita/referencia.json "tempo_s"; teste compara).
ETAPAS_S = {"conferir": 0, "lift_ppu": 85, "spu_base": 35, "nativos": 2, "arvore_spu": 38, "configurar": 5, "compilar": 320}
SECONDS_112 = sum(ETAPAS_S.values())
ETAPA_NOME = {"conferir": "conferindo o jogo e as ferramentas", "lift_ppu": "traduzindo o código do jogo",
              "spu_base": "lendo os programas do jogo", "nativos": "preparando as partes nativas",
              "arvore_spu": "traduzindo os programas do jogo", "configurar": "preparando a compilação",
              "compilar": "compilando"}
ETAPA_ERRO = {
    "conferir": "A montagem não começou: falta um arquivo do jogo, do port ou uma ferramenta, ou um deles não é o esperado.",
    "lift_ppu": "A montagem parou ao traduzir o código do jogo.",
    "spu_base": "A montagem parou ao ler os programas do jogo.",
    "nativos": "A montagem parou ao preparar as partes nativas.",
    "arvore_spu": "A montagem parou ao traduzir os programas do jogo.",
    "configurar": "A montagem parou ao preparar a compilação.",
    "compilar": "A montagem parou ao compilar o jogo."}
# T-248: causa conhecida (marca causa=<id> que a receita poe no motivo; montar_trem.CAUSAS) -> frase com o que fazer
CAUSA_FRASE = {
    "pasta_com_acento": "O caminho da pasta do jogo tem acento ou letra especial e a montagem não aceitou. Mova a pasta "
                        "para um caminho sem acento (por exemplo C:\\Jogos\\LBP) e clique em Tentar de novo.",
    "pasta_movida": "A pasta do jogo mudou de lugar depois da última montagem. Clique em Tentar de novo: a compilação "
                    "recomeça nesta pasta.",
    "disco_cheio": "Acabou o espaço no disco durante a montagem. Libere espaço e clique em Tentar de novo."}


def causa_frase(motivo):
    """A frase da causa conhecida no motivo do RESULT de erro, ou None."""
    m = re.search(r"\bcausa=(\w+)", motivo or "")
    return CAUSA_FRASE.get(m.group(1)) if m else None


# Medido em 29/10 com du: build/ 989 MB + work/recompiled_1.00 529 MB; build-v112 997 MB + recompiled_1.12 592 MB.
# T-558: a 1.12 sozinha soma o work/spu comum (jobs + áudio, 0,03 GB): cabe no arredondamento de GB_112.
# LBP1 (T-236): GB_112 = a pasta build\ que o PREPARAR do Z1 deixou (01/12, du: 1.291 MB; o gerado fica dentro dela).
GB_100, GB_112 = 1.5, 1.3
# Programas: os tamanhos medidos na VM limpa (T-388, 28/10: VS Build Tools ~7 GB, LLVM 3,75 GB) já estão no
# core.install_plan / need_gb (VS 8, LLVM 4, CMake 0,5, Ninja 0,1); aqui só se soma.


def _home(env=None):
    env = env or os.environ
    return Path(env.get("USERPROFILE") or Path.home())


ONEDRIVE_ENV = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
ONEDRIVE_SUB = ("Documents", "Documentos", "Desktop", "Área de Trabalho", "Downloads")
USER_DEPTH = 3     # T-518: ...\OneDrive\Documentos\Emuladores\rpcs3 = 3 niveis abaixo do Documentos


def search_roots(env=None, drives=None, known=None):
    """Onde procurar o RPCS3 e o jogo: [(pasta, profundidade)]. Pastas do usuario (as conhecidas do Windows, que com o
    OneDrive ficam dentro dele, e as do OneDrive) com 3 niveis; a pasta do usuario e a raiz de TODOS os discos fixos
    com 2 (para ser rapido). T-518: antes era so C:..G: e o OneDrive ficava de fora."""
    env = env or os.environ
    h = _home(env)
    if known is None:
        known = [core.known_folder(g) for g in (core.FOLDER_DOCUMENTS, core.FOLDER_DESKTOP, core.FOLDER_DOWNLOADS)]
    user = [Path(k) for k in known if k]
    for var in ONEDRIVE_ENV:
        od = env.get(var)
        if od:
            user += [Path(od) / sub for sub in ONEDRIVE_SUB] + [Path(od)]
    user += [h / "Documents", h / "Desktop", h / "Downloads"]
    roots = [(u, USER_DEPTH) for u in user] + [(h, 2), (Path(r"C:\Program Files"), 2), (Path(r"C:\Games"), 2)]
    for d in (drives if drives is not None else core.fixed_drives()):
        roots.append((Path(f"{d}:\\"), 2))
    seen, out = set(), []
    for r, depth in roots:
        k = str(r).lower().rstrip("\\/")
        if k not in seen:
            seen.add(k)
            out.append((r, depth))
    return out


def _roots(roots, depth):
    """Aceita [pasta] (com a profundidade padrao) ou [(pasta, profundidade)]."""
    for r in roots if roots is not None else search_roots():
        yield (r if isinstance(r, tuple) else (r, depth))


def _isfile(p):
    """is_file que não quebra em pasta protegida (Python 3.11 levanta OSError, ex. D:/WpSystem)."""
    try:
        return Path(p).is_file()
    except OSError:
        return False


def _isdir(p):
    try:
        return Path(p).is_dir()
    except OSError:
        return False


def _children(p, depth):
    """p e as subpastas até 'depth' níveis (ignora o que não dá para ler)."""
    out, level = [p], [p]
    for _ in range(depth):
        nxt = []
        for d in level:
            try:
                nxt += [c for c in d.iterdir() if not c.name.startswith(("$", ".")) and _isdir(c)]
            except OSError:
                pass
        out += nxt
        level = nxt
    return out


def find_rpcs3(roots=None, depth=2):
    """Pastas do RPCS3 (com rpcs3.exe), na ordem em que aparecem."""
    found = []
    for r, dep in _roots(roots, depth):
        if not _isdir(r):
            continue
        for d in _children(r, dep):
            if _isfile(d / "rpcs3.exe") and d not in found:
                found.append(d)
    return found


def games_yml(rpcs3_dir):
    """config/games.yml (ou games.yml) do RPCS3: {código: pasta}."""
    out = {}
    for f in (Path(rpcs3_dir) / "config" / "games.yml", Path(rpcs3_dir) / "games.yml"):
        try:
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                k, sep, v = line.partition(":")
                if sep and k.strip() and not line.startswith((" ", "#")):
                    out[k.strip()] = v.strip().strip("'\"")
        except OSError:
            continue
    return out


is_game_dir = core.is_game_dir      # T-677: a mesma regra do menu (core.status)


def hdd0_dirs(rpcs3_dir):
    """LBP1 (T-161): o dev_hdd0 do RPCS3: o do config/vfs.yml ('/dev_hdd0/: ...', $(EmulatorDir) = a pasta do RPCS3) e o
    padrao <rpcs3>/dev_hdd0."""
    r = Path(rpcs3_dir)
    out = []
    for f in (r / "config" / "vfs.yml", r / "vfs.yml"):
        try:
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                k, sep, v = line.partition(": ")
                if sep and k.strip().strip("'\"") == "/dev_hdd0/":
                    v = v.strip().strip("'\"").replace("$(EmulatorDir)", str(r) + os.sep)
                    if v:
                        out.append(Path(v))
        except OSError:
            continue
    out.append(r / "dev_hdd0")
    seen, uniq = set(), []
    for d in out:
        k = str(d).lower().rstrip("\/")
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    return uniq


def onde_procurei(roots=None):
    """T-236: as pastas que a busca olhou (as que existem), para a tela dizer onde procurou."""
    out = []
    for r, _ in _roots(roots, 2):
        if _isdir(r) and not any(Path(o) in Path(r).parents for o in out):
            out.append(str(r))
    return [o for o in out if not any(Path(x) in Path(o).parents and len(Path(x).parts) > 1 for x in out)]


def find_game(rpcs3_dirs, roots=None, depth=2):
    """Pasta do jogo: 1º o dev_hdd0/game/NPUA80472 do RPCS3 (LBP1 digital, T-161), depois a que o RPCS3 conhece
    (games.yml), depois uma varredura curta das pastas comuns (pasta NPUA80472 instalada de um .pkg, por exemplo)."""
    for r in rpcs3_dirs:
        for h in hdd0_dirs(r):
            p = h / "game" / TITLE
            if _isdir(p) and is_game_dir(p):
                return p
    for r in rpcs3_dirs:
        p = games_yml(r).get(TITLE)
        if p and _isdir(p) and is_game_dir(p):
            return Path(p)
    for r, dep in _roots(roots, depth):
        if not _isdir(r):
            continue
        for d in _children(r, dep):
            # T-236: um dev_hdd0 sem o rpcs3.exe ao lado (copiado do PS3 ou de outro PC); so nas pastas ja olhadas
            for p in (d / "game" / TITLE if d.name.lower() == "dev_hdd0" else d / "dev_hdd0" / "game" / TITLE,):
                if _isfile(p / "PARAM.SFO") and is_game_dir(p):
                    return p
            if (_isfile(d / "PS3_GAME" / "PARAM.SFO") or (d.name.upper() == TITLE and _isfile(d / "PARAM.SFO")))                     and is_game_dir(d):
                return d
    return None


ISO_MIN_BYTES = 1 << 30            # a ISO do disco tem ~6 GB; abaixo de 1 GB nao e ela (nem abre o arquivo)


def iso_title(path):
    """T-877: codigo do jogo dentro de uma ISO (PARAM.SFO), sem montar. ISO cifrada com o SFO fechado = o nome do
    arquivo decide (redump: '...(USA)...'). None se nao parece o disco."""
    try:
        with iso.Iso(path) as im:
            try:
                return core.parse_sfo_bytes(im.read_file("PS3_GAME/PARAM.SFO")).get("TITLE_ID")
            except (OSError, ValueError):
                if im.lookup("PS3_GAME/USRDIR/EBOOT.BIN") is not None and re.search(r"all.?stars", Path(path).name, re.I):
                    return TITLE
    except (OSError, ValueError, struct.error):
        pass
    return None


def find_game_iso(roots=None, depth=2):
    """T-877: a ISO do disco (BCUS98472) nas mesmas pastas da busca da pasta do jogo. Devolve Path ou None."""
    for r, dep in _roots(roots, depth):
        if not _isdir(r):
            continue
        for d in _children(r, dep):
            try:
                isos = [c for c in d.iterdir() if c.suffix.lower() == ".iso" and _isfile(c)]
            except OSError:
                continue
            for c in sorted(isos):
                try:
                    if c.stat().st_size >= ISO_MIN_BYTES and iso_title(c) == TITLE:
                        return c
                except OSError:
                    continue
    return None


def find_update(rpcs3_dirs):
    """Pasta da atualização instalada no RPCS3 (dev_hdd0/game/<código> com PARAM.SFO). No LBP1 = a própria pasta do jogo."""
    for r in rpcs3_dirs:
        for h in hdd0_dirs(r):
            d = h / "game" / TITLE
            if _isfile(d / "PARAM.SFO") and _isfile(d / "USRDIR" / "EBOOT.BIN"):
                return d
    return None


def plan(state, root=None, missing=None, tools_plan=None, exe_for=None, estimar=None):
    """Estado de cada etapa: lista de dicts {id, estado, ...}. estado:
    'feito' | 'auto' (o botão faz sozinho) | 'pergunta' (precisa de uma resposta) | 'pulado'.
    missing = core.missing_tools(); tools_plan = core.install_plan(...) (para somar GB); exe_for(versao) -> exe ou None.
    estimar(root, versoes, state) -> dict (T-735) ou None: o tempo de montar DE NOVO (padrão: estimar_na_tela)."""
    root = Path(root or core.ROOT)
    st = state or {}
    elf100 = root / "work" / "eboot" / core.ELF_DEST.name
    elf112 = root / "work" / "eboot" / core.ELF112_DEST.name
    game = st.get("game_dir")
    if exe_for is None:
        # T-510: exe de motor velho (update do kit com src/ novo, ou a marca montagem_pendente) = falta montar
        raw_for = lambda v: _exe(root, v)
        exe_for = lambda v: (lambda e: e if e and not core.exe_stale(e, root, st) else None)(raw_for(v))
    else:
        raw_for = exe_for
    out = []
    # Pronto = existe o exe que o JOGAR (core.play_command) vai abrir. Com o 1.12 configurado (pasta + ELF do update) ele
    # abre SÓ o build do 1.12: o 1.00 (ELF, exe) e os programas de montar não fazem falta. É o caso da cópia portátil
    # (build-v112 = jogo/, sem build/ nem ELF 1.00 em work/eboot; coordenador #7805).
    # T-558: Avançado -> Versão do jogo = 1.00 (core.update_ready) abre o 1.00 mesmo com o update pronto: aí o 1.00 é que falta.
    upd = st.get("update_dir")
    disc = st.get("versao") == "1.00"
    # T-665: a MESMA regra do JOGAR (core.update_status): pasta do update existe + ELF do update conferido, sem pular e sem 1.00
    cfg112 = core.update_status(st, root, _isdir, _isfile)[0] is not None
    has112 = bool(cfg112 and raw_for("112"))                # existe (mesmo velho): o 1.00 continua sem fazer falta
    play112 = bool(has112 and exe_for("112"))
    built = bool(game and Path(game).is_dir() and (has112 or (not cfg112 and elf100.is_file() and raw_for("100"))))
    # 1 jogo (ja montado = o jogo ja foi conferido antes; nao relê o EBOOT.BIN)
    # T-677: 'ja montado' so vale para uma pasta que E o jogo (antes qualquer pasta que existisse virava 'feito')
    if game and Path(game).is_dir() and (st.get("jogo_ok") == str(game) or (built and is_game_dir(game))):
        out.append(dict(id="jogo", estado="feito", pasta=game))
    elif game and Path(game).is_dir():
        out.append(dict(id="jogo", estado="auto", pasta=game))
    else:
        out.append(dict(id="jogo", estado="pergunta", pasta=None))
    # 2 decriptar (EBOOT do disco). T-878: a versao digital nao usa o 1.00 (o port roda a 1.12, e as pecas de SPU saem do
    # ELF 1.12 desde a etapa 4): o EBOOT dela e lido com a licenca na etapa da atualizacao.
    dig = bool(game and core.is_digital_dir(game))
    if elf100.is_file() or has112 or dig:
        out.append(dict(id="decriptar", estado="feito"))
    else:
        # T-437: o launcher decripta o EBOOT.BIN sozinho (selfdec); o .elf do RPCS3 só entra como plano B
        elf = core.default_elf_for(game) if game else None
        own = bool(game and core.eboot_bin_for(game))
        out.append(dict(id="decriptar", estado="auto" if (own or elf) else "pergunta", elf=str(elf) if elf else None,
                        propria=own))
    # 3 atualização 1.12 + DLC (antes de montar: monta uma vez só)
    if st.get("update_pulado") and not dig:                 # T-878: a digital so roda na 1.12 (nao tem como pular)
        out.append(dict(id="update", estado="pulado"))
    elif elf112.is_file() and upd and _isdir(upd):          # T-665: pasta do update que sumiu nao e 'feito' (o JOGAR nao a acha)
        out.append(dict(id="update", estado="feito", pasta=upd))
    elif upd and (core.eboot_bin_for(upd, update=True) or core.default_elf112_for(upd)):
        elf = core.default_elf112_for(upd)
        out.append(dict(id="update", estado="auto", pasta=upd, elf=str(elf) if elf else None,
                        propria=bool(core.eboot_bin_for(upd, update=True))))
    else:
        out.append(dict(id="update", estado="pergunta", pasta=upd))
    # 5 montar (gerar + compilar + conferir o exe); calculado antes do 4: sem nada a montar, os programas não fazem falta
    # 'pulado' vence um ELF 1.12 que sobrou (codex T-404 #7738). T-558: com o update o JOGAR abre só o 1.12, então só ele é
    # montado (do 1.00 ele usa só os jobs SPU e o áudio: o passo lift_spu_comum do kit_pipeline.json); antes montava os dois.
    want112 = out[2]["estado"] in ("feito", "auto") and not disc
    vers = ("112",) if want112 else ("100",)
    if has112:
        falta = [] if play112 else ["112"]
    else:
        falta = [v for v in vers if not exe_for(v)]
    stale = [v for v in falta if raw_for(v)]                 # T-510: tem exe, mas de um motor velho
    # 4 programas para montar
    miss = list(missing or []) if falta else []
    gb = sum(float(p.get("need_gb") or 0) for p in (tools_plan or []) if isinstance(p, dict)) if falta else 0
    # T-586: o nome que o plano mostra = o que vai ser instalado (com as pecas portateis, "MSVC/SDK portáteis", nao o VS)
    nomes = [p.get("id") if p.get("tipo") else p.get("nome") for p in (tools_plan or [])
             if isinstance(p, dict) and p.get("nome") in miss]
    out.append(dict(id="programas", estado="pergunta" if miss else "feito", faltam=miss, gb=gb,
                    nomes=nomes if len(nomes) == len(miss) else list(miss)))
    jobs = jobs_previstos() if falta else None             # T-260
    secs = segundos_montar(falta, st, jobs)
    gbm = sum(GB_100 if v == "100" else GB_112 for v in falta)
    mont = dict(id="montar", estado="feito" if not falta else "auto", versoes=falta, alvo=list(vers), segundos=secs, gb=gbm,
                motor_novo=bool(stale), jobs=jobs, poucos_jobs=memoria_limita(jobs))
    if stale and stale == falta:
        # T-735 (P4): montar DE NOVO (update do kit) nao e o preparo do zero: o tempo sai do que esta sujo de verdade
        try:
            est = (estimar or estimar_na_tela)(root, tuple(stale), st)
        except Exception:                                   # a estimativa nunca para a tela: fica a do preparo inteiro
            est = None
        if est:
            mont.update(segundos=est["segundos"], gb=0, caso=est["caso"], estimativa=est)
    out.append(mont)
    return out


def _exe(root, v):
    dirs = core.BUILD100_DIRS if v == "100" else core.BUILD112_DIRS
    for d in dirs:
        e = core.game_exe(Path(root) / d)
        if e:
            return e
    return None


def next_step(steps):
    """A 1ª etapa que ainda falta (auto ou pergunta), ou None se está tudo pronto."""
    return next((s for s in steps if s["estado"] in ("auto", "pergunta")), None)


# T-260: o compilar depende de quantos compiladores rodam juntos (-j). A receita escolhe pelas CPUs e pela RAM livre
# (jobs_auto, T-233; a mesma conta aqui, o teste compara). O PC de referencia mediu os 320 s com -j 8. Com menos
# compiladores o compilar cresce por (j_medido / j_agora) ** 0.85: na VM de 02/12 o -j 1 levou 1717 s (a conta da 1872 s).
# Com mais compiladores a estimativa nao encolhe (fica a medida: CPU com nucleo logico nao escala igual).
GB_POR_JOB, GB_FOLGA = 2.11, 1.5
JOBS_REF, JOBS_EXP = 8, 0.85
JOBS_LINE = re.compile(r"^\s*compilando com -j (\d+)\b")


def ram_livre_gb():
    """RAM fisica livre em GB (None se o Windows nao disser)."""
    try:
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_uint32), ("carga", ctypes.c_uint32)] + \
                       [(k, ctypes.c_uint64) for k in ("total", "livre", "pt", "pl", "vt", "vl", "x")]
        m = M()
        m.n = ctypes.sizeof(M)
        return m.livre / 2 ** 30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    except (AttributeError, OSError):
        return None


def jobs_previstos(cpus=None, livre=False):
    """Quantos compiladores a receita vai usar (a mesma conta do jobs_auto dela). livre=False: le a RAM agora."""
    cpus = os.cpu_count() if cpus is None else cpus
    livre = ram_livre_gb() if livre is False else livre
    n = max(1, (cpus or 2) - 1)
    return min(n, 2) if livre is None else max(1, min(n, int((livre - GB_FOLGA) / GB_POR_JOB)))


def memoria_limita(jobs):
    """T-260: o -j ficou abaixo do que as CPUs dariam (e do -j de referencia) por falta de RAM livre agora."""
    return bool(jobs) and jobs < min(JOBS_REF, max(1, (os.cpu_count() or 2) - 1))


def _com_jobs(secs, j_medido, jobs):
    """Os segundos medidos com j_medido compiladores, refeitos para 'jobs' (so cresce; ver JOBS_EXP)."""
    if not jobs or not j_medido or jobs >= j_medido:
        return secs
    comp = secs * ETAPAS_S["compilar"] / SECONDS_112
    return int(round(secs - comp + comp * (j_medido / jobs) ** JOBS_EXP))


def segundos_montar(versoes, state=None, jobs=None):
    """T-236: o tempo que ESTE PC levou na ultima montagem inteira; sem ele, o medido no PC de referencia.
    T-260: refeito para os compiladores (-j) que a receita vai usar agora (jobs; None = sem ajuste)."""
    if not versoes:
        return 0
    st = state or {}
    ref = sum(SECONDS_100 if v == "100" else _com_jobs(SECONDS_112, JOBS_REF, jobs) for v in versoes)
    med = st.get("montar_segundos_medido")
    if type(med) is int and med > 0 and "112" in versoes:
        jm = st.get("montar_jobs_medido")
        if type(jm) is int and jm > 0:
            return _com_jobs(med, jm, jobs)
        return max(med, ref) if jobs and jobs < JOBS_REF else med     # medida antiga, sem o -j: nao promete menos
    return ref


def ready(steps):
    return next_step(steps) is None


# T-560: a barra do Montar anda pelo que ja foi feito, nao pelo relogio. Peso de cada passo = os segundos medidos acima
# (o compilar e ~85%); dentro do compilar, a fracao vem das linhas "[n/total]" do ninja. Antes a barra ia pelo tempo
# estimado deste PC de referencia: num PC mais lento ela enchia e ficava parada ("26 min de ~20 min", VM 08/11).
STEP_SECONDS = {"loader": 1, "spu_images": 1, "lift_ppu": 51, "nids": 1, "lift_spu": 48, "build": 512,
                "loader_112": 1, "spu_images_112": 1, "lift_ppu_112": 57, "picar_ppu_112": 11, "lift_spu_comum": 41,
                "lift_spu_112": 12, "build_112": 458, "montar": SECONDS_112}
NINJA_LINE = re.compile(r"^\s*\[(\d+)/(\d+)\]\s+(.*)")
ETAPA_LINE = re.compile(r"^ETAPA (\d+)/(\d+) (\w+)")
RESULT_LINE = re.compile(r"^RESULT: (?:(ok)\b(.*)|erro etapa=(\S+) motivo=(.*))")
NINJA_CMAKE = ("Re-checking globbed directories", "Re-running CMake")     # o "[0/2]" do CMake antes da contagem de verdade


def step_weights(steps, lifts=None, total=None):
    """T-735 (P4): peso de cada passo nesta montagem. Passo de geracao que o carimbo vai pular pesa 0; com 'total' (a
    estimativa da tela), o compilar fica com o resto. Sem nada disso, os segundos medidos (STEP_SECONDS)."""
    w = [STEP_SECONDS.get(s.get("id"), 5) for s in steps]
    previsto = getattr(lifts, "previsto", None) or {}
    for i, s in enumerate(steps):
        if s.get("id") in previsto and not previsto[s["id"]]:
            w[i] = 0
    builds = [i for i, s in enumerate(steps) if str(s.get("id", "")).startswith("build")]
    if total and builds:
        rest = max(BUILD_MIN, int(total) - sum(x for i, x in enumerate(w) if i not in builds))
        for i in builds:
            w[i] = rest / len(builds)
    return w


class BuildProgress:
    """Progresso da montagem: start(i) ao comecar o passo i, line(texto) para cada linha da saida, frac() de 0 a 1,
    remaining() = segundos que faltam (None enquanto nao da para estimar) e files() = (n, total) do ninja.
    weights (T-735): o peso de cada passo nesta montagem (step_weights); skip(i) = passo pulado (peso 0)."""

    def __init__(self, steps, clock=time.time, weights=None):
        self.w = list(weights) if weights and len(weights) == len(steps) else [STEP_SECONDS.get(s.get("id"), 5) for s in steps]
        self.w = self.w or [1]
        self.total = sum(self.w) or 1
        self.clock = clock
        self.t0 = clock()
        self.i, self.step_t0, self.ninja, self.best = 0, self.t0, None, 0.0
        self.receita = [s.get("id") == "montar" for s in steps]   # T-236: anda so pelas ETAPAs e pelo ninja, nunca pelo relogio
        self.etapa, self.etapa_t0, self.result = None, self.t0, None
        self.jobs = None                                        # T-260: o -j que a receita escolheu (vai para o estado)

    def skip(self, i):
        """Passo pulado: some da conta (a barra so anda para a frente: o total diminui, o feito fica)."""
        if 0 <= i < len(self.w) and self.w[i]:
            self.w[i] = 0
            self.total = sum(self.w) or 1

    def start(self, i):
        self.i, self.step_t0, self.ninja, self.best = i, self.clock(), None, 0.0
        self.etapa, self.result = None, None

    def line(self, text):
        r = RESULT_LINE.match((text or "").rstrip())
        if r:                                                   # (estado, etapa, motivo)
            self.result = ("ok", "", "") if r.group(1) else ("erro", r.group(3), r.group(4))
            return False
        j = JOBS_LINE.match(text or "")
        if j:
            self.jobs = int(j.group(1))
            return False
        e = ETAPA_LINE.match(text or "")
        if e:
            self.etapa, self.etapa_t0, self.ninja = (int(e.group(1)), int(e.group(2)), e.group(3)), self.clock(), None
            return False
        m = NINJA_LINE.match(text or "")
        if m and int(m.group(2)) > 0 and not m.group(3).startswith(NINJA_CMAKE):
            self.ninja = (int(m.group(1)), int(m.group(2)))
            return True
        return False

    def files(self):
        return self.ninja

    def na_receita(self):
        return bool(self.receita and self.receita[min(self.i, len(self.receita) - 1)])

    def step_frac(self):
        if self.na_receita():
            nome = self.etapa[2] if self.etapa else ""
            if nome in ETAPAS_S:
                feito = sum(list(ETAPAS_S.values())[:list(ETAPAS_S).index(nome)])
                n = min(1.0, self.ninja[0] / self.ninja[1]) if self.ninja else 0
                self.best = max(self.best, (feito + ETAPAS_S[nome] * n) / SECONDS_112)
            return self.best
        if self.ninja:
            f = min(1.0, self.ninja[0] / self.ninja[1])
        else:
            w = self.w[min(self.i, len(self.w) - 1)]
            # sem contagem: pelo tempo, sem passar de 90% do passo (passo de peso 0 = pulado)
            f = min(0.9, (self.clock() - self.step_t0) / w) if w > 0 else 1.0
        self.best = max(self.best, f)                           # nunca volta (o configure do CMake vem pelo tempo antes)
        return self.best

    def frac(self):
        i = min(self.i, len(self.w) - 1)
        return min(1.0, (sum(self.w[:i]) + self.w[i] * self.step_frac()) / self.total)

    def remaining(self):
        if self.na_receita():                                   # so o que ESTE PC ja compilou diz quanto falta
            el = self.clock() - self.etapa_t0
            if not self.ninja or not self.etapa or self.etapa[2] != "compilar" or el < 30:
                return None
            a, b = self.ninja
            return el * (b - a) / a if a and a >= 0.05 * b else None
        f, el = self.frac(), self.clock() - self.t0
        if f < 0.05 or el < 30:
            return None
        return el * (1 - f) / f


def minutes(secs):
    """'~10 min' (arredonda para cima; mínimo 1)."""
    return f"~{max(1, -(-int(secs) // 60))} min"


# ---------------------------------------------------------------- T-735 (P4): quanto o MONTAR DE NOVO leva de verdade
# Tempo de CPU de compilar por objeto (roteiro do ninja, sem PGO; docs/ATUALIZACAO_RAPIDA.md §2.2: PPU 1.541 s/134,
# SPU 235 s/16, runtime+port 180 s/192). So a RAZAO importa: o compilar inteiro deste PC de referencia e o build_112 do
# STEP_SECONDS; uma atualizacao que suja 1/40 da CPU leva ~1/40 dele.
CPU_OBJ = {"ppu": 11.5, "spu": 14.7, "outros": 0.94}
OBJ_TOTAL = {"ppu": 134, "spu": 16, "outros": 192}
BUILD_MIN = 15          # build.bat + roteiro + link mesmo com pouca coisa suja
_EST_CACHE = {}
EST_TTL = 120


def obj_kind(text):
    """'ppu' | 'spu' | 'outros' pelo nome do objeto na linha do ninja."""
    low = str(text).replace("\\", "/").lower()
    if "ppu_recomp_" in low:
        return "ppu"
    if "/spu/lifted" in low or "/lifted_v112/" in low or "/lifted_rt/" in low:
        return "spu"
    return "outros"


def find_ninja(env=None):
    env = env or os.environ
    w = shutil.which("ninja")
    if w:
        return w
    p = Path(env.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ninja.exe"
    return str(p) if env.get("LOCALAPPDATA") and p.is_file() else None


def ninja_dirty(build_dir, ninja=None, run=None):
    """{'ppu', 'spu', 'outros'}: objetos que o ninja recompilaria agora (ninja -n, nada roda). None sem ninja/build.ninja
    ou se o ninja falhar.
    T-735 (medida do coordenador, 14/11): no build do CMake o 'build.ninja' tem a aresta que o refaz (RERUN_CMAKE) presa ao
    VerifyGlobs, que esta SEMPRE sujo; o 'ninja -n' para nessas 2 linhas ("Re-checking globbed directories", "Re-running
    CMake") e nunca mostra as compilacoes (contava 0 com 3 fontes mudados). Por isso le uma COPIA do manifesto com outro
    nome (-f): sem aresta que gere esse arquivo, o ninja nao tenta refazer o manifesto e simula o 'all' de verdade. Os
    'include' do manifesto sao relativos a pasta do -C e o .ninja_log/.ninja_deps sao os do build (o dry run nao grava)."""
    build_dir = Path(build_dir)
    if not (build_dir / "build.ninja").is_file():
        return None
    exe = ninja or find_ninja()
    if not exe:
        return None
    run = run or subprocess.run
    import tempfile
    try:
        with tempfile.TemporaryDirectory(prefix="t735_seco_") as tmp:
            copia = Path(tmp) / "seco.ninja"
            shutil.copyfile(build_dir / "build.ninja", copia)
            r = run([exe, "-n", "-C", str(build_dir), "-f", str(copia)], capture_output=True, text=True, errors="replace",
                    timeout=60, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out = {"ppu": 0, "spu": 0, "outros": 0}
    for line in (r.stdout or "").splitlines():
        m = NINJA_LINE.match(line)
        if m and m.group(3).startswith("Building"):
            out[obj_kind(m.group(3))] += 1
    return out


def build_seconds(dirty, full=None):
    """Segundos de compilar pela contagem de objetos sujos (ver CPU_OBJ)."""
    full = full or STEP_SECONDS["build_112"]
    cpu = sum(CPU_OBJ[k] * dirty.get(k, 0) for k in CPU_OBJ)
    whole = sum(CPU_OBJ[k] * OBJ_TOTAL[k] for k in CPU_OBJ)
    return int(min(full, max(BUILD_MIN, full * cpu / whole + BUILD_MIN)))


_EST_RODANDO = set()


def estimar_na_tela(root, versoes, state):
    """O que o plan() usa: a conta inteira (hash das entradas dos lifts + ninja -n, 1-4 s) roda numa thread e fica no
    cache; enquanto isso, uma conta rapida sem ler nada (lifts: todos se nao ha carimbo ou se o jogo mudou)."""
    st = state or {}
    if any(s["id"] == "montar" for s in core.pipeline_steps(versions=tuple(versoes))):
        return None              # T-236: o montar de novo da receita nao tem tempo medido: a tela fica sem estimativa
    tipo = st.get("montagem_tipo") or ""
    key = (str(Path(root)), tuple(versoes), tipo)
    hit = _EST_CACHE.get(key)
    if hit and time.time() - hit[0] < EST_TTL:
        return hit[1]
    if key not in _EST_RODANDO:
        _EST_RODANDO.add(key)

        def job():
            try:
                estimar_atualizacao(root, versoes, st)
            except Exception:
                pass
            finally:
                _EST_RODANDO.discard(key)
        threading.Thread(target=job, daemon=True, name="estimar-montagem").start()
    steps = core.pipeline_steps(versions=tuple(versoes))
    gerar = [s["id"] for s in steps if not s["id"].startswith("build")]
    sem_carimbo = not (Path(root) / "work" / "lift_estado.json").is_file()
    plano = {sid: ("?" if (sem_carimbo or tipo == "jogo") else None) for sid in gerar}
    return dict(estimar_atualizacao(root, versoes, st, dirty={"ppu": 0, "spu": 0, "outros": OBJ_TOTAL["outros"]},
                                    lifts_plano=plano, cache=False), contado=False)


def estimar_atualizacao(root, versoes, state, dirty=None, lifts_plano=None, now=None, cache=True):
    """Montar DE NOVO depois de um update: {'segundos', 'caso' ('rapido'|'longo'), 'lifts' (os que refazem), 'sujos'}.
    caso 'longo' = o codigo do jogo muda (updater.rebuild_kind 'jogo', ou objetos PPU sujos): recompila o jogo inteiro."""
    root = Path(root)
    st = state or {}
    tipo = st.get("montagem_tipo") or ""
    key = (str(root), tuple(versoes), tipo)
    now = time.time() if now is None else now
    if cache and dirty is None and lifts_plano is None and key in _EST_CACHE and now - _EST_CACHE[key][0] < EST_TTL:
        return _EST_CACHE[key][1]
    steps = core.pipeline_steps(versions=tuple(versoes))
    if lifts_plano is None:
        try:
            import lift_estavel
            lifts_plano = lift_estavel.Lifts(root, steps, pipeline=core.load_json(core.PIPELINE_FILE)).plano()
        except Exception:                               # na duvida, todos os lifts
            lifts_plano = {s["id"]: "?" for s in steps if not s["id"].startswith("build")}
    lifts = [sid for sid, mot in lifts_plano.items() if mot]
    lift_secs = sum(STEP_SECONDS.get(sid, 5) for sid in lifts)
    build_id = next((s["id"] for s in steps if s["id"].startswith("build")), "build_112")
    full = STEP_SECONDS.get(build_id, STEP_SECONDS["build_112"])
    if dirty is None:
        dirty = ninja_dirty(root / ("build-v112" if build_id == "build_112" else "build"))
    sujos = dict(dirty) if dirty else None
    if tipo == "jogo":
        sujos = dict(sujos or {"outros": OBJ_TOTAL["outros"]}, ppu=OBJ_TOTAL["ppu"], spu=OBJ_TOTAL["spu"])
    elif sujos is None:                                 # sem ninja: so o port (o caso comum de um update de correcao)
        sujos = {"ppu": 0, "spu": 0, "outros": OBJ_TOTAL["outros"]}
    build = build_seconds(sujos, full)
    res = dict(segundos=lift_secs + build, caso="longo" if (tipo == "jogo" or sujos.get("ppu")) else "rapido",
               lifts=lifts, sujos=sujos, contado=dirty is not None)
    if cache:
        _EST_CACHE[key] = (now, res)
    return res
