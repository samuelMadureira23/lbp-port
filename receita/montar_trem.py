#!/usr/bin/env python3
"""T-162: monta o LittleBigPlanet.exe do port a partir do ELF decriptado da PESSOA, numa pasta limpa, num comando so.

  python <raiz>\\receita\\montar_trem.py --elf <EBOOT_01.30.elf> --jogo <dev_hdd0\\game\\NPUA80472> --raiz <pasta do port>
                                       --out <pasta do build> [--jobs N] [--gen <pasta>] [--sdk D] [--port D]

Etapas (cada uma grava <gen>/<etapa>.ok com a chave das entradas; rodar de novo pula o que ja esta igual):
  1 conferir    ELF (SHA-256 da 01.30), patch.sdat no USRDIR, ferramentas (LLVM, MSVC/SDK, CMake, Ninja)
  2 lift_ppu    ppu_loader + gen_imports + find_functions + ppu_lifter (o lift PPU, ~2-4 min)
  3 spu_base    lbp_relift_spu.py: imagens SPU, blobs crus e plugins FMOD do ELF; jobmods do patch.sdat
  4 nativos     spu_job_native.py: as 6 unidades nativas da T-156/T-154 (ss rbgp rs pbu rsv ep) no runtime/spu do SDK
  5 arvore_spu  relift_spu_tree.py: jobmods com os ganchos nativos, fuse uma vez, tail
  6 configurar  CMake + Ninja com clang-cl (sem PPU cache: build limpo)
  7 compilar    ninja -> <out>/LittleBigPlanet.exe; SHA-256 conferido com receita/referencia.json

Ferramentas: PORT_LLVM (bin/clang-cl.exe ...), PORT_MSVC (env.bat), PORT_CMAKE (bin/cmake.exe), PORT_NINJA (ninja.exe),
como o launcher passa (lbp-3d #1517). Sem elas: LLVM em C:\\Program Files\\LLVM e o vcvars64 do VS (maquina de dev).
Saida para o launcher: linhas "ETAPA i/N nome (~X min)", as do ninja "[n/total]", e no fim
"RESULT: ok exe=<caminho> sha256=<hex>" ou "RESULT: erro etapa=<nome> motivo=<frase>" (codigo 0 / 1).
So stdlib do Python >= 3.10. O codigo gerado do jogo fica em <gen> (padrao <out>/gen): nunca versionar nem publicar.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ELF_SHA = "686ad6a29d92cf71e7eca9a18765018580a0a3baa89e2f6b24c76c1a98c70ab9"   # NPUA80472 01.30 (T-014)
CODE_END = "0x74B21C"                                                           # fim dos stubs de import da 01.30
# T-156 §6 / T-154: unidades nativas (jobmod pelo conteudo, entrada, funcoes); o gancho entra pelo lifter por sha256.
NATIVOS = [
    ("ss", "f7f42f0bd13a_e2AF8", "0x5620", ["--funcs", "auto", "--code-end", "0x717C"], "softskin (jobmod f7f42f0bd13a), the job main."),
    ("rbgp", "c1ecf087d744_e5410", "0x81E0", ["--funcs", "0x4120-0x43A0,0x43A0-0x4450,0x4550-0x4640,0x4640-0x6980,"
     "0x6980-0x71A0,0x71A0-0x81E0,0x81E0-0x8A40,0x9240-0x92E0,0x92E0-0x9320,0x9320-0x9398,0x9398-0x9410"],
     "renderbasegetprimitives (jobmod c1ecf087d744), the per-object pass."),
    ("rs", "146d60914024_e4690", "0x81E8", ["--funcs", "auto"], "readshape (jobmod 146d60914024_e4690), the job main."),
    ("pbu", "0973140b5612_e3130", "0x6CC8", ["--funcs", "auto"], "pbodyupdate (jobmod 0973140b5612_e3130), the job main."),
    ("rsv", "31ead9e4773b_e5E58", "0x9648", ["--funcs", "auto"], "resolve (jobmod 31ead9e4773b_e5E58), the job main."),
    ("ep", "c41769bc52d5_e1FF0", "0x5300", ["--funcs", "auto"], "endpoints (jobmod c41769bc52d5_e1FF0), the job main."),
    ("spl", "a091e6316980_eC798", "0x10488", ["--funcs", "auto"],
     "spluid (jobmod a091e6316980), the job main; variant 3 = variant 1 + the T-098 hand-written loops."),
]
# T-165/T-231: a variante 3 do spl chama os lacos a mao da T-098 (runtime/spu/spu_native_spluid.h). O arquivo leva palavras
# do jogo e fica fora do git: o spluid_gen.py o refaz no PC da pessoa, do jogo dela, e o SHA e conferido com a referencia.
LACOS = "spu_native_spluid.h"
ETAPAS = [("conferir", 0), ("lift_ppu", 3), ("spu_base", 2), ("nativos", 1), ("arvore_spu", 2),
          ("configurar", 1), ("compilar", 25)]


class Erro(Exception):
    pass


def sha_file(p, n=None):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:n] if n else h.hexdigest()


def sha_tree(d, skip_ext=(".log",)):
    """SHA-256 de uma arvore (caminho relativo + conteudo), para a referencia e o pular-etapa."""
    h = hashlib.sha256()
    for root, dirs, files in os.walk(d):
        dirs.sort()
        for f in sorted(files):
            if f.endswith(skip_ext):
                continue
            p = os.path.join(root, f)
            h.update(os.path.relpath(p, d).replace("\\", "/").encode() + b"\0")
            h.update(sha_file(p).encode())
    return h.hexdigest()


def sha_tools(sdk, nomes):
    h = hashlib.sha256(b"utf8")          # chave das etapas: muda se o modo de texto muda (PYTHONUTF8)
    for n in nomes:
        h.update(n.encode() + sha_file(os.path.join(sdk, "tools", n)).encode())
    return h.hexdigest()[:16]


# T-248: causas conhecidas achadas em qualquer linha da saida; o launcher troca a frase generica pela da causa
CAUSAS = (("pasta_com_acento", ("invalid escape sequence",)),
          ("pasta_movida", ("is different than the directory", "does not match the source")),
          ("disco_cheio", ("no space on device", "no space left on device", "there is not enough space on the disk")))


def causa_da(linha):
    l = linha.lower()
    return next((c for c, ps in CAUSAS if any(x in l for x in ps)), None)


def run(cmd, log, env=None, cwd=None, mostra=None):
    """Roda e guarda a saida em <log>; 'mostra' = prefixos de linha que vao para a tela (ninja: '[')."""
    # PYTHONUTF8=1 sempre (lbp-3d #1565, licao T-368 do All-Stars): o lifter grava texto no encoding padrao do Python;
    # sem isso o lift sai em cp1252/cp932 conforme o idioma do Windows e o SHA do lift muda de PC para PC.
    env = dict(env or os.environ, PYTHONUTF8="1")
    with open(log, "a", encoding="utf-8", errors="replace") as lf:
        lf.write("+ " + " ".join(cmd) + "\n")
        lf.flush()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=cwd,
                             text=True, encoding="utf-8", errors="replace")
        ult, causa = [], None
        for l in p.stdout:
            lf.write(l)
            causa = causa or causa_da(l)
            ult = (ult + [l.rstrip()])[-20:]
            if mostra and l.startswith(mostra):
                print(l.rstrip(), flush=True)
        rc = p.wait()
    if rc != 0:
        raise Erro(f"{os.path.basename(cmd[1] if cmd[0] == sys.executable else cmd[0])} saiu com {rc} "
                   f"(ultima linha: {ult[-1] if ult else '-'}; log {log})" + (f" causa={causa}" if causa else ""))


GB_POR_JOB, GB_FOLGA = 2.11, 1.5     # T-233: pico de um clang-cl (medida do All-Stars, T-596) e o que sobra para o Windows


def ram_livre_gb():
    """RAM fisica livre em GB (None se o Windows nao disser)."""
    try:
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_uint32), ("carga", ctypes.c_uint32)] +                        [(k, ctypes.c_uint64) for k in ("total", "livre", "pt", "pl", "vt", "vl", "x")]
        m = M()
        m.n = ctypes.sizeof(M)
        return m.livre / 2 ** 30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    except (AttributeError, OSError):
        return None


def jobs_auto(cpus, livre):
    """Quantos compiladores ao mesmo tempo: CPUs - 1, limitado pela RAM livre. Sem leitura da RAM: no maximo 2."""
    n = max(1, (cpus or 2) - 1)
    return min(n, 2) if livre is None else max(1, min(n, int((livre - GB_FOLGA) / GB_POR_JOB)))


def usrdirs(jogo, update=None):
    """T-268: os USRDIR que a receita le. Com o update baixado a parte (user/sony_update/NPUA80472, o amigo sem a 01.30
    na pasta do jogo), o dele vem primeiro (patch.sdat da 01.30) e o do jogo depois (data.farc e mapas da 01.00)."""
    out = []
    for d in (update, jogo):
        if not d:
            continue
        u = os.path.join(os.path.abspath(d), "USRDIR")
        if os.path.isdir(u) and os.path.normcase(u) not in map(os.path.normcase, out):
            out.append(u)
    return out or [os.path.join(os.path.abspath(jogo), "USRDIR")]


def patch_cifrado(usrdir):
    """T-269: o patch.sdat ainda como veio na PKG da Sony (SDATA, comeca com NPD). O launcher decifra ao instalar e antes
    de montar; sem isso o extract_jobmods acha 0 modulos (VM 02/12 07:56)."""
    try:
        with open(os.path.join(usrdir, "patch.sdat"), "rb") as f:
            return f.read(3) == b"NPD"
    except OSError:
        return False


def usrdir_do_patch(dirs):
    """O primeiro USRDIR com o patch.sdat (o da 01.30), ou None."""
    return next((u for u in dirs if os.path.isfile(os.path.join(u, "patch.sdat"))), None)


class Ctx:
    def __init__(s, a):
        s.a = a
        s.raiz = os.path.abspath(a.raiz)
        s.sdk = os.path.abspath(a.sdk or os.path.join(s.raiz, "src", "ps3recomp"))
        s.port = os.path.abspath(a.port or os.path.join(s.raiz, "src", "lbp-ps3"))
        s.out = os.path.abspath(a.out)
        s.gen = os.path.abspath(a.gen or os.path.join(s.out, "gen"))
        s.elf = os.path.abspath(a.elf)
        s.lacos = os.path.abspath(a.lacos) if a.lacos else None
        s.usrdirs = usrdirs(a.jogo, getattr(a, "update", None))      # T-268: o update baixado primeiro, depois o jogo
        s.usrdir = usrdir_do_patch(s.usrdirs) or s.usrdirs[-1]
        s.tools = os.path.join(s.sdk, "tools")
        s.ppu = os.path.join(s.gen, "ppu")
        s.spuw = os.path.join(s.gen, "spu_work")
        s.spu = os.path.join(s.gen, "spu")
        s.logs = os.path.join(s.gen, "logs")
        s.ref = {}
        s.digital, s.etapa_hashes = {}, {}      # T-253: hashes de toda a montagem / da etapa em curso (vao no .ok)
        rp = os.path.join(HERE, "referencia.json")
        if os.path.exists(rp):
            s.ref = json.load(open(rp, encoding="utf-8"))

    def ok_path(s, et):
        return os.path.join(s.gen, et + ".ok")

    def feito(s, et, chave):
        p = s.ok_path(et)
        if not os.path.exists(p):
            return False
        linhas = open(p, encoding="utf-8").read().splitlines()
        if not linhas or linhas[0].strip() != chave:
            return False
        if len(linhas) > 1:                     # T-253: os hashes que a etapa conferiu quando rodou
            try:
                s.digital.update(json.loads(linhas[1]))
            except ValueError:
                pass
        return True

    def marca(s, et, chave):
        open(s.ok_path(et), "w", encoding="utf-8").write(chave + "\n" + json.dumps(s.etapa_hashes) + "\n")

    def confere_ref(s, nome, valor):
        s.digital[nome] = s.etapa_hashes[nome] = valor
        esperado = s.ref.get(nome)
        if esperado and esperado != valor:
            raise Erro(f"{nome} = {valor[:16]}..., a referencia diz {esperado[:16]}... (ferramenta ou entrada diferente)")


def toolchain():
    """Pastas das ferramentas: as portateis do launcher (PORT_*) ou as da maquina de dev."""
    llvm = os.environ.get("PORT_LLVM") or r"C:\Program Files\LLVM"
    msvc_env = os.path.join(os.environ["PORT_MSVC"], "env.bat") if os.environ.get("PORT_MSVC") else None
    if not msvc_env:
        vs = os.environ.get("PORT_VCVARS64") or \
            r"C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
        msvc_env = vs
    cmake = os.path.join(os.environ["PORT_CMAKE"], "bin", "cmake.exe") if os.environ.get("PORT_CMAKE") else \
        shutil.which("cmake") or r"C:\Program Files\CMake\bin\cmake.exe"
    ninja = os.path.join(os.environ["PORT_NINJA"], "ninja.exe") if os.environ.get("PORT_NINJA") else shutil.which("ninja")
    return dict(llvm=llvm, env=msvc_env, cmake=cmake, ninja=ninja)


def etapa_conferir(c):
    if not os.path.isfile(c.elf):
        raise Erro(f"nao achei o ELF {c.elf}")
    s = sha_file(c.elf)
    if s != ELF_SHA:
        raise Erro(f"o ELF nao e o da 01.30 decriptado (SHA-256 {s[:16]}..., esperado {ELF_SHA[:16]}...)")
    if not usrdir_do_patch(c.usrdirs):
        raise Erro(f"nao achei patch.sdat em {' nem em '.join(c.usrdirs)} (o update 01.30 do jogo)")
    if patch_cifrado(c.usrdir):
        raise Erro(f"o patch.sdat em {c.usrdir} ainda esta cifrado como veio da Sony (NPD); o launcher decifra ao montar")
    for d in (c.sdk, c.port):
        if not os.path.isfile(os.path.join(d, "CMakeLists.txt")):
            raise Erro(f"fonte faltando: {d}")
    t = toolchain()
    for nome, p in (("clang-cl", os.path.join(t["llvm"], "bin", "clang-cl.exe")),
                    ("lld-link", os.path.join(t["llvm"], "bin", "lld-link.exe")),
                    ("MSVC/SDK", t["env"]), ("CMake", t["cmake"]), ("Ninja", t["ninja"])):
        if not p or not os.path.isfile(p):
            raise Erro(f"ferramenta faltando: {nome} ({p})")
    print(f"   ELF 01.30 ok; jogo {' + '.join(c.usrdirs)}; LLVM {t['llvm']}", flush=True)


def etapa_lift_ppu(c):
    nomes = ["ppu_loader.py", "gen_imports.py", "find_functions.py", "ppu_lifter.py", "ppu_disasm.py"]
    chave = f"elf={ELF_SHA[:16]} tools={sha_tools(c.sdk, nomes)}"
    if c.feito("lift_ppu", chave) and os.path.isfile(os.path.join(c.ppu, "ppu_recomp.h")):
        return "pulada (igual)"
    shutil.rmtree(c.ppu, ignore_errors=True)
    A = os.path.join(c.ppu, "analysis")
    os.makedirs(A)
    py, T, L = sys.executable, c.tools, os.path.join(c.logs, "lift_ppu.log")
    run([py, os.path.join(T, "ppu_loader.py"), c.elf, "-o", A + os.sep], L)
    run([py, os.path.join(T, "gen_imports.py"), c.elf, "-o", os.path.join(A, "imports.json")], L)
    run([py, os.path.join(T, "find_functions.py"), c.elf, "--seed-json", os.path.join(A, "EBOOT.functions.json"),
         "--output", os.path.join(A, "functions.json")], L)
    stubs = [int(x["stub"], 16) for x in json.load(open(os.path.join(A, "imports.json")))]
    if max(stubs) + 0x20 != int(CODE_END, 16):
        raise Erro(f"os stubs de import terminam em {max(stubs) + 0x20:#x}, nao em {CODE_END}")
    run([py, os.path.join(T, "ppu_lifter.py"), c.elf, "--functions", os.path.join(A, "functions.json"),
         "--hle-stubs", os.path.join(A, "imports.json"), "--code-end", CODE_END, "--chunks", "32",
         "--jobs", str(c.a.jobs or max(1, min(8, (os.cpu_count() or 2) - 1))), "-o", c.ppu], L)
    h = sha_tree(c.ppu, skip_ext=(".log", ".json", ".txt"))
    print(f"   lift PPU sha256 {h[:16]}", flush=True)
    c.confere_ref("lift_ppu", h)
    c.marca("lift_ppu", chave)


def etapa_spu_base(c):
    nomes = ["lbp_relift_spu.py", "spu_lifter.py", "extract_jobmods.py", "extract_spu_images.py",
             "build_spu_workloads.py", "rebase_spu_elf.py", "lift_jobmods.py", "spu_elf.py"]
    chave = f"elf={ELF_SHA[:16]} sdat={sha_file(os.path.join(c.usrdir, 'patch.sdat'), 16)} tools={sha_tools(c.sdk, nomes)}"
    if c.feito("spu_base", chave) and os.path.isdir(os.path.join(c.spuw, "lifted")):
        return "pulada (igual)"
    shutil.rmtree(c.spuw, ignore_errors=True)
    os.makedirs(c.spuw)
    run([sys.executable, os.path.join(c.tools, "lbp_relift_spu.py"), "--elf", c.elf]
        + [x for u in c.usrdirs for x in ("--usrdir", u)] + [
         "--work", c.spuw], os.path.join(c.logs, "spu_base.log"))
    n = len([f for f in os.listdir(os.path.join(c.spuw, "jobmods")) if f.endswith(".bin")])
    if n != 46:
        raise Erro(f"o patch.sdat deu {n} jobmods (a 01.30 tem 46)")
    c.marca("spu_base", chave)


def etapa_nativos(c):
    od = os.path.join(c.sdk, "runtime", "spu")
    nomes = ["spu_job_native.py", "spu_lifter.py"]
    lacos = os.path.join(od, LACOS)
    if c.lacos and os.path.abspath(c.lacos) != os.path.abspath(lacos):
        shutil.copyfile(c.lacos, lacos)
    elif not c.lacos:
        # T-231: sem o arquivo dado a mao, os lacos saem do jogo da pessoa (nada do jogo vem na receita)
        import spluid_gen
        jm = "jobmod_a091e6316980_eC798"
        spluid_gen.arquivo(os.path.join(c.spuw, "jobmods", jm + ".bin"),
                           os.path.join(c.spuw, "lifted", "jobmods", jm, "spu_recomp.c"),
                           os.path.join(HERE, "spluid_molde.h.in"), lacos)
    tem_lacos = os.path.isfile(lacos)
    if tem_lacos:
        c.confere_ref("lacos_spluid", sha_file(lacos))
    chave = f"sdat={sha_file(os.path.join(c.usrdir, 'patch.sdat'), 16)} tools={sha_tools(c.sdk, nomes)} "             f"lacos={sha_file(lacos, 16) if tem_lacos else '-'}"
    if c.feito("nativos", chave) and all(os.path.isfile(os.path.join(od, f"spu_native_{n[0]}.h")) for n in NATIVOS):
        return "pulada (igual)"
    L = os.path.join(c.logs, "nativos.log")
    for nome, jm, entry, funcs, desc in NATIVOS:
        out = os.path.join(od, f"spu_native_{nome}.h")
        ref = f"nativo_{nome}"
        if nome == "spl":
            if tem_lacos:
                prom = ["--promote", "0,24,0L", "--loops", f"{lacos},spu_spluid_"]
            else:
                prom, ref = ["--promote", "0,24,0"], "nativo_spl_sem_lacos"
                desc = desc.replace("variant 1 + the T-098 hand-written loops", "variant 1 (built without the loops)")
                print(f"  aviso: sem {LACOS} (fora do git): spl variante 3 = variante 1", flush=True)
        else:
            prom = ["--promote", "0,24,-1"]
        run([sys.executable, os.path.join(c.tools, "spu_job_native.py"),
             "--bin", os.path.join(c.spuw, "jobmods", f"jobmod_{jm}.bin"), "--base", "0x4000",
             "--lifter", os.path.join(c.tools, "spu_lifter.py"), "--name", nome, "--entry", entry] + funcs +
            prom + ["--desc", desc, "--out", out], L)
        c.confere_ref(ref, sha_file(out))
    c.marca("nativos", chave)


def etapa_arvore_spu(c):
    chave = f"base={open(c.ok_path('spu_base')).read().strip()} nat={open(c.ok_path('nativos')).read().strip()} " \
            f"tools={sha_tools(c.sdk, ['relift_spu_tree.py', 'lift_jobmods.py', 'spu_lifter.py', 'spu_c_passes.py'])}"
    if c.feito("arvore_spu", chave) and os.path.isdir(c.spu):
        return "pulada (igual)"
    shutil.rmtree(c.spu, ignore_errors=True)     # fuse nao e idempotente: sempre de uma base nova
    run([sys.executable, os.path.join(c.tools, "relift_spu_tree.py"), "--sdk", c.sdk,
         "--jobmods", os.path.join(c.spuw, "jobmods"), "--base", os.path.join(c.spuw, "lifted"), "--out", c.spu],
        os.path.join(c.logs, "arvore_spu.log"))
    h = sha_tree(c.spu, skip_ext=(".log", ".json"))
    print(f"   arvore SPU sha256 {h[:16]}", flush=True)
    c.confere_ref("arvore_spu", h)
    c.marca("arvore_spu", chave)


def ambiente(bat):
    """O ambiente depois do env.bat (portatil ou vcvars64), lido em UTF-16 (cmd /u): nenhum caminho passa pela pagina de
    codigo do cmd (T-236: com acento ou cirilico no usuario/pasta, o .bat que a receita gravava nao achava nada)."""
    p = subprocess.run(f'cmd /u /d /v:off /s /c ""{bat}" >nul && set"', stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)   # o vcvars escreve no stderr em OEM: misturado, desalinha o UTF-16
    if p.returncode != 0:
        raise Erro(f"o ambiente do MSVC saiu com {p.returncode} ({bat})")
    env = dict(l.split("=", 1) for l in p.stdout.decode("utf-16-le", "replace").splitlines() if "=" in l[1:])
    if not env.get("INCLUDE"):
        raise Erro(f"o ambiente do MSVC nao trouxe o INCLUDE ({bat})")
    return env


def rodar_com_env(c, t, nome, args, mostra=None):
    """Roda args com o INCLUDE/LIB do MSVC, direto (sem .bat e sem shell)."""
    run(args, os.path.join(c.logs, nome + ".log"), env=ambiente(t["env"]), mostra=mostra)


def limpar_cache_movido(out, port):
    """T-248: CMakeCache.txt de outra pasta (o kit foi movido) faz o cmake recusar; apaga so ele e o CMakeFiles."""
    cache = os.path.join(out, "CMakeCache.txt")
    if not os.path.isfile(cache):
        return None
    v = {}
    for l in open(cache, encoding="utf-8", errors="replace"):
        k, _, val = l.strip().partition("=")
        if k.split(":")[0] in ("CMAKE_CACHEFILE_DIR", "CMAKE_HOME_DIRECTORY"):
            v[k.split(":")[0]] = val
    mesma = lambda a, b: os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))
    if mesma(v.get("CMAKE_CACHEFILE_DIR", out), out) and mesma(v.get("CMAKE_HOME_DIRECTORY", port), port):
        return None
    os.remove(cache)
    shutil.rmtree(os.path.join(out, "CMakeFiles"), ignore_errors=True)
    return f"build de outra pasta ({v.get('CMAKE_CACHEFILE_DIR', '?')}): CMakeCache.txt e CMakeFiles apagados"


def etapa_configurar(c):
    t = toolchain()
    aviso = limpar_cache_movido(c.out, c.port)
    if aviso:
        print("   " + aviso, flush=True)
    ll = t["llvm"].replace("\\", "/")
    args = [t["cmake"], "-B", c.out, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
            f"-DCMAKE_MAKE_PROGRAM={t['ninja']}",
            f"-DCMAKE_C_COMPILER={ll}/bin/clang-cl.exe", f"-DCMAKE_CXX_COMPILER={ll}/bin/clang-cl.exe",
            f"-DCMAKE_LINKER={ll}/bin/lld-link.exe", f"-DCMAKE_AR={ll}/bin/llvm-lib.exe",
            f"-DCMAKE_RC_COMPILER={ll}/bin/llvm-rc.exe", f"-DCMAKE_MT={ll}/bin/llvm-mt.exe",
            f"-DPS3RECOMP_DIR={c.sdk}", f"-DRECOMP_DIR={c.ppu}", f"-DSPU_DIR={c.spu}",
            "-DCMAKE_EXE_LINKER_FLAGS=/MAP /Brepro", "-DPORT_PPU_CACHE=OFF",
            # T-247: o .rc direto no llvm-rc (pasta do kit com acento quebrava o cmake_llvm_rc; o .res nao muda)
            "-DCMAKE_PROJECT_INCLUDE=" + os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                      "rc_direto.cmake").replace("\\", "/"),
            c.port]
    rodar_com_env(c, t, "configurar", args)


def etapa_compilar(c):
    t = toolchain()
    livre = ram_livre_gb()
    jobs = c.a.jobs or jobs_auto(os.cpu_count(), livre)
    print(f"   compilando com -j {jobs} (RAM livre {livre or 0:.1f} GB, {os.cpu_count()} CPUs)", flush=True)
    rodar_com_env(c, t, "compilar", [t["ninja"], "-C", c.out, "-j", str(jobs), "LittleBigPlanet"], mostra="[")
    exe = os.path.join(c.out, "LittleBigPlanet.exe")
    if not os.path.isfile(exe):
        raise Erro("o ninja terminou sem o LittleBigPlanet.exe")
    s = sha_file(exe)
    esp = c.ref.get("exe")
    if esp and esp != s:
        # lift e arvore iguais a referencia (conferidos acima) e exe diferente = toolchain diferente: so informa (T-251)
        print(f"   exe sha256 {s[:16]}... (o PC de referencia deu {esp[:16]}...; muda com a versao de LLVM/MSVC/SDK, nao e erro)",
              flush=True)
    return s


def impressao(c, exe_sha):
    """T-253: o que decide o online (mesmo lift e mesmos nativos de SPU), o codigo de onde saiu e o exe; vai para
    gen/impressao.json, que o launcher mostra no relatorio e no Avancado. O SHA do exe so informa (T-251)."""
    d = {k: c.ref.get(k, "") for k in ("trem", "ps3recomp", "lbp-ps3")}
    try:
        d["versao_kit"] = json.load(open(os.path.join(HERE, "..", "launcher", "release.json"), encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        d["versao_kit"] = ""
    d["hashes"] = dict(sorted(c.digital.items()))
    d["lacos"] = "com" if "lacos_spluid" in c.digital else "sem" if "nativo_spl_sem_lacos" in c.digital else "?"
    d["diferencas"] = sorted(k for k, v in c.digital.items() if c.ref.get(k) and c.ref[k] != v)
    d["exe"], d["exe_referencia"] = exe_sha, c.ref.get("exe", "")
    with open(os.path.join(c.gen, "impressao.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    return d


def linha_impressao(imp):
    """A linha do log; com os lacos, o hash deles (T-259: a VM so via 'lacos com')."""
    h = imp["hashes"]
    lacos = imp["lacos"] + (" " + h["lacos_spluid"][:8] if imp["lacos"] == "com" and h.get("lacos_spluid") else "")
    return (f"   impressao: trem {imp['trem']}, lift PPU {h.get('lift_ppu', '?')[:16]}, arvore SPU "
            f"{h.get('arvore_spu', '?')[:16]}, lacos {lacos}, diferencas {imp['diferencas'] or 'nenhuma'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--jogo", required=True, help="pasta do jogo instalado (dev_hdd0/game/NPUA80472, com USRDIR)")
    ap.add_argument("--update", default="", help="T-268: pasta do update 01.30 baixado a parte (com USRDIR); vazio = no jogo")
    ap.add_argument("--raiz", required=True, help="pasta do port (src/ps3recomp, src/lbp-ps3, receita)")
    ap.add_argument("--out", required=True, help="pasta do build (o exe sai aqui)")
    ap.add_argument("--lacos", help=f"{LACOS} (lacos a mao da T-098, fora do git); padrao: o do SDK, se houver")
    ap.add_argument("--jobs", type=int, default=0, help="0 = pelas CPUs e pela RAM livre na hora de compilar (T-233)")
    ap.add_argument("--gen", help="codigo gerado (padrao <out>/gen)")
    ap.add_argument("--sdk", help="ps3recomp (padrao <raiz>/src/ps3recomp)")
    ap.add_argument("--port", help="lbp-ps3 (padrao <raiz>/src/lbp-ps3)")
    a = ap.parse_args()
    for st in (sys.stdout, sys.stderr):
        st.reconfigure(encoding="utf-8", errors="replace")
    c = Ctx(a)
    os.makedirs(c.logs, exist_ok=True)
    fns = dict(conferir=etapa_conferir, lift_ppu=etapa_lift_ppu, spu_base=etapa_spu_base, nativos=etapa_nativos,
               arvore_spu=etapa_arvore_spu, configurar=etapa_configurar, compilar=etapa_compilar)
    t0, tempos, sha = time.time(), {}, None
    for i, (nome, minutos) in enumerate(ETAPAS, 1):
        print(f"ETAPA {i}/{len(ETAPAS)} {nome} (~{minutos} min)", flush=True)
        ti = time.time()
        c.etapa_hashes = {}
        try:
            r = fns[nome](c)
        except Erro as e:
            print(f"RESULT: erro etapa={nome} motivo={e}", flush=True)
            return 1
        except Exception as e:    # noqa: BLE001 -- o launcher precisa de uma linha RESULT sempre
            print(f"RESULT: erro etapa={nome} motivo={type(e).__name__}: {e}", flush=True)
            return 1
        tempos[nome] = round(time.time() - ti)
        if nome == "compilar":
            sha = r
        elif isinstance(r, str):
            print(f"   {r}", flush=True)
    json.dump(dict(tempos_s=tempos, total_s=round(time.time() - t0), exe_sha256=sha),
              open(os.path.join(c.gen, "tempos.json"), "w"), indent=1)
    print(f"   tempos (s): {tempos}, total {round(time.time() - t0)}", flush=True)
    print(linha_impressao(impressao(c, sha)), flush=True)
    print(f"RESULT: ok exe={os.path.join(c.out, 'LittleBigPlanet.exe')} sha256={sha}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
