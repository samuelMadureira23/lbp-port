"""T-878 etapa 2 (All-Stars), adaptado ao LBP1 na T-161: versão digital americana (NPUA80472, PKG da PSN) com a licença (.rap) DA PRÓPRIA PESSOA.

Regra (vale acima de tudo): o launcher só usa o .rap ou o código que a pessoa fornece. Nunca busca, gera ou contorna
licença. O .rap, a chave que sai dele e o ELF digital nunca vão para log, relatório, hub, doc, commit ou print.
O código digitado e o arquivo escolhido ficam só na memória até a pessoa avançar; aí o .rap é guardado na pasta
user/licenca do port (no PC dela, como o RPCS3 guarda em exdata), porque o preparo precisa dele de novo.

O que a pessoa entrega (docs/VERSAO_DIGITAL.md §1):
- a pasta do jogo instalado no RPCS3 (dev_hdd0/game/NPUA80472), o .rap é achado em dev_hdd0/home/*/exdata;
- ou o .pkg base da PSN; o launcher instala (extrai) numa pasta escolhida.
Conferência: PARAM.SFO com TITLE_ID NPUA80472, EBOOT NPDRM com o content id do jogo, e o .rap abre o EBOOT e dá o
ELF esperado (01.30, SHA-256 no ELF_SHA). Só então o assistente avança.
"""
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rap as rapmod  # noqa: E402
import selfdec  # noqa: E402
import sony_update  # noqa: E402

# LBP1 (T-161): o LittleBigPlanet digital americano (PSN, titulo HG instalado em dev_hdd0/game/NPUA80472). O port roda a
# 01.30 (a atualizacao instala DENTRO da mesma pasta): ELF SHA-256 686ad6a2... (scripts/build.bat, docs/BOOT_PRONTIDAO_LBP1.md).
TITLE = "NPUA80472"
CONTENT_ID = "UP9000-NPUA80472_00-GLITTLEBIG000001"
# SHA-256 do ELF: conferência de que a licença abriu o EBOOT certo (só a 01.30 é suportada)
ELF_SHA = {"686ad6a29d92cf71e7eca9a18765018580a0a3baa89e2f6b24c76c1a98c70ab9": "01.30"}
PKG_EXT = ".pkg"
RAP_EXT = ".rap"

# estado da conferência (check): o que o assistente faz a seguir
OK, NEEDS_RAP, BAD_RAP, INSTALL = "ok", "licenca", "licenca_errada", "instalar"


class DigitalError(ValueError):
    pass


def parse_rap_code(text):
    """O código da licença digitado: 32 caracteres 0-9/A-F (espaços e traços são ignorados) -> 16 bytes."""
    s = re.sub(r"[\s\-:]", "", str(text or ""))
    if not re.fullmatch(r"[0-9A-Fa-f]{32}", s):
        raise DigitalError("o código da licença tem 32 caracteres (0-9 e A-F)")
    return bytes.fromhex(s)


def read_rap(path):
    try:
        return rapmod.read_rap(path)
    except (OSError, rapmod.RapError) as e:
        raise DigitalError(str(e)) from None


def is_pkg_path(p):
    return bool(p) and str(p).lower().endswith(PKG_EXT) and Path(p).is_file()


def find_rap(path):
    """O .rap DA PESSOA que já está no PC, perto do jogo que ela escolheu: ao lado do .pkg / na pasta do jogo / na
    pasta de cima, ou no exdata do RPCS3 (dev_hdd0/home/<usuário>/exdata). Só o arquivo com o nome do content id
    deste jogo. Não procura em outro lugar e não baixa nada. None se não houver."""
    p = Path(path)
    want = (CONTENT_ID + RAP_EXT).lower()
    places = [p.parent] if p.is_file() else [p, p.parent]
    for up in [p] + list(p.parents):
        if up.name.lower() == "dev_hdd0":
            places += sorted(d / "exdata" for d in (up / "home").glob("*") if d.is_dir())
            break
    for d in places:
        try:
            for f in d.iterdir():
                if f.name.lower() == want and f.is_file():
                    return f
        except OSError:
            continue
    return None


class _Folder:
    """Pasta do jogo digital instalado (PARAM.SFO e USRDIR na raiz, sem PS3_GAME)."""

    def __init__(self, path):
        self.path = Path(path)
        base = self.path / "PS3_GAME" if (self.path / "PS3_GAME").is_dir() else self.path
        self.base = base

    def read(self, rel):
        f = self.base / rel
        if not f.is_file():
            raise FileNotFoundError(rel)
        return f.read_bytes()


class _Pkg:
    """O .pkg base, lido sem extrair (só PARAM.SFO e EBOOT.BIN)."""

    def __init__(self, path):
        try:
            self.pkg = sony_update.PkgFile(path)
        except sony_update.UpdateError as e:
            raise DigitalError(str(e)) from None
        self.content_id = self.pkg.content_id.upper()
        self.items = {n.lower(): (o, s) for n, o, s, d in self.pkg.items() if not d}
        self.size = sum(s for _o, s in self.items.values())

    def read(self, rel):
        it = self.items.get(rel.lower())
        if it is None:
            raise FileNotFoundError(rel)
        with open(self.pkg.path, "rb") as f:
            return self.pkg._read(f, it[0], it[1])


def open_source(path):
    return _Pkg(path) if is_pkg_path(path) else _Folder(path)


def check(path, rap=None):
    """Confere a fonte digital (pasta ou .pkg) com a licença (16 bytes do .rap, só na memória).
    Devolve (ok, linhas, estado). Linhas = (ok, texto_pt, campos), como core.check_game_rows."""
    import core
    p = Path(path)
    is_pkg = is_pkg_path(p)
    rows = []
    try:
        src = open_source(p)
        if is_pkg:
            rows.append((True, "PKG: {nome} ({gb} GB)", dict(nome=p.name, gb=f"{p.stat().st_size / 2**30:.1f}")))
            if src.content_id != CONTENT_ID:
                rows.append((False, "Este PKG é de outro conteúdo ({cid}); o jogo digital americano é {ref}.",
                             dict(cid=src.content_id, ref=CONTENT_ID)))
                return False, rows, None
        info = core.parse_sfo_bytes(src.read("PARAM.SFO"))
        title_id, ver = info.get("TITLE_ID", "?"), info.get("APP_VER", info.get("VERSION", "?"))
        name = info.get("TITLE") or info.get("TITLE_00") or ""
        if name:                                       # o nome vem do PARAM.SFO do proprio jogo; sem ele, nada de "?"
            rows.append((True, "Jogo: {title}  |  código {id}  |  versão {ver}", dict(title=name, id=title_id, ver=ver)))
        else:
            rows.append((True, "Jogo: código {id}  |  versão {ver}", dict(id=title_id, ver=ver)))
        if title_id != TITLE:
            rows.append((False, "O código é {id}; o LittleBigPlanet digital americano é {ref}.", dict(id=title_id, ref=TITLE)))
            return False, rows, None
        eboot = src.read("USRDIR/EBOOT.BIN")
    except FileNotFoundError as e:
        rows.append((False, "Falta {arq} aqui: escolha a pasta do jogo instalado (NPUA80472) ou o .pkg.", dict(arq=str(e).strip("'"))))
        return False, rows, None
    except (OSError, ValueError, KeyError) as e:
        rows.append((False, "Não consegui ler o jogo: {erro}", dict(erro=str(e))))
        return False, rows, None
    npd = selfdec.npdrm_info(eboot)
    if npd is None or npd[0] != CONTENT_ID:
        rows.append((False, "O EBOOT.BIN não é o do jogo digital americano.", {}))
        return False, rows, None
    if rap is None:
        rows.append((False, "Falta a SUA licença: escolha o arquivo .rap da sua compra (ou digite o código de 32 "
                            "caracteres). O launcher não busca nem cria licenças.", {}))
        return False, rows, NEEDS_RAP
    rif = rapmod.rap_to_rif(rap)
    if not selfdec.license_ok(eboot, rif):
        rows.append((False, "Esta licença não abre o jogo (é de outro jogo, de outra conta ou o código está errado).", {}))
        return False, rows, BAD_RAP
    try:
        sha = hashlib.sha256(selfdec.decrypt_self(eboot, rif=rif)).hexdigest()
    except selfdec.SelfError as e:
        rows.append((False, "Não consegui abrir o EBOOT com a licença: {erro}", dict(erro=str(e))))
        return False, rows, BAD_RAP
    finally:
        del rif
    ver_elf = ELF_SHA.get(sha)
    if ver_elf is None:
        rows.append((False, "O EBOOT abriu, mas não é o esperado (SHA {sha}...). A cópia pode estar incompleta.", dict(sha=sha[:16])))
        return False, rows, None
    rows.append((True, "Licença confere: o EBOOT digital {ver} abriu.", dict(ver=ver_elf)))
    if is_pkg:
        rows.append((True, "O launcher vai instalar o jogo do PKG numa pasta ({gb} GB).", dict(gb=f"{src.size / 2**30:.1f}")))
        return True, rows, INSTALL
    return True, rows, OK


# ------------------------------------------------------------------ guardar a licença e instalar o PKG
def license_dir(root=None):
    """user/licenca do port (root = pasta do port; None = core.USER_DIR, a pasta do usuário que fica ao atualizar)."""
    import core
    return (Path(root) / "user" if root else Path(core.USER_DIR)) / "licenca"


def license_path(root=None):
    return license_dir(root) / (CONTENT_ID + RAP_EXT)


def save_rap(rap, root=None):
    """Guarda o .rap da pessoa em user/licenca (só no PC dela; o relatório de erro não inclui esta pasta)."""
    rap = bytes(rap)
    if len(rap) != 16:
        raise DigitalError("um .rap tem 16 bytes")
    d = license_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    dst = license_path(root)
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_bytes(rap)
    os.replace(tmp, dst)
    return dst


def load_rap(root=None):
    p = license_path(root)
    return read_rap(p) if p.is_file() else None


def install_target(dest_dir):
    return Path(dest_dir) / TITLE


def install_pkg(pkg_path, dest_dir, progress=None, cancel=None):
    """Extrai o .pkg base em <dest_dir>/NPUA80472 (via pasta .partial, renomeada no fim). Cancelar ou erro apagam o
    que foi gravado. Devolve a pasta instalada. O PKG retail é aberto com a chave pública dos PKG; a licença não entra."""
    src = _Pkg(pkg_path)
    final = install_target(dest_dir)
    if final.exists():
        raise DigitalError(f"já existe {final}; escolha outra pasta")
    part = final.with_name(final.name + ".partial")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    done, total = 0, src.size or 1
    try:
        with open(src.pkg.path, "rb") as f:
            for name, doff, dsize, is_dir in src.pkg.items():
                target = sony_update.safe_target(part, name)
                if is_dir:
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(target, "wb") as w:
                    pos = 0
                    while pos < dsize:
                        if cancel and cancel():
                            raise DigitalError("instalação cancelada")
                        n = min(sony_update.CHUNK, dsize - pos)
                        w.write(src.pkg._read(f, doff + pos, n))
                        pos += n
                        done += n
                        if progress:
                            progress(done, total)
        os.replace(part, final)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    return final
