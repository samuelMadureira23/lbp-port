"""Passo 'lift_spu' do kit (T-257/T-262): gera o codigo das SPUs a partir do ELF do PROPRIO jogo do amigo.

Prova (19/10, claude-ciclo + claude-lifter #4451): com o spu_lifter do ps3recomp 3557fed5, os 3 jobs (6/6 arquivos)
e as 3 imagens embutidas + spu_workloads.c (7/7) saem iguais byte a byte ao work/spu/lifted de referencia.

1. jobs SPURS: fatias do ELF (offset = EA - 0x10000, tamanho = sizeBinary) -> .bin -> wrap_spu_elf.py -> .elf ->
   spu_lifter.py --auto-functions;
2. imagens embutidas (work/spu/images, do passo spu_images): build_spu_workloads.py com a lista de funcoes extras
   da spu_0001 (enderecos achados em execucao; metadado nosso, kit/spu_0001_extra.txt);
3. kit/jobmods_register.c (escrito a mao) vai para work/spu/lifted.

Os enderecos ficam na tabela 'spu_jobs' do kit_pipeline.json, com chave = SHA-256 do ELF (AGENTS.md secao 7).
Uso: python kit_spu.py --root <pasta do port> --tools <tools/ do ps3recomp 3557fed5> [--work <pasta work>]

1.12 (T-300, --version 112; roda DEPOIS do 1.00): claude-lifter T-264 provou que os 3 jobs SPU, o modulo WWS e os 5
jobmods do audio sao iguais byte a byte no 1.12 (so mudam de EA) e que a spu_0000/spu_0002 tem a LS igual (fingerprint
novo). Entao: os jobs vem do work/spu/lifted (1.00), as 3 imagens embutidas sao liftadas do ELF do update
(work/spu/images_v112, passo spu_images_112) com a lista de funcoes extras da spu_0001 do 1.12 (kit/spu_0001_112_extra.txt,
226 de 231 mapeadas por assinatura; as 4 sem mapa o interpretador cobre) e o audio (work/spu/lifted_rt) e o mesmo.

T-558 (--comum, so com --version 100): so o que o 1.12 reaproveita do 1.00 = os 3 jobs + jobmods_register.c em
work/spu/lifted e o audio em work/spu/lifted_rt (bytes do ELF 1.00, tabela por SHA). Pula as 3 imagens do 1.00
(build_spu_workloads + gancho acha-ou-insere), que so o build do 1.00 usa. E o passo 'lift_spu_comum' do kit_pipeline.json,
que roda no lugar do 'lift_spu' quando o preparo monta so o 1.12.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# T-423: entradas extras dos 5 jobmods do SCREAM ({nome: "0xA,0xB"}), achadas pelo [spu-ifb] em execucao
JOBMOD_EXTRA = HERE.parent / "kit" / "jobmod_extra.json"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- gancho acha-ou-insere (T-342/T-368) ------------------------------------------------------------------------------
# O work/ oficial tem, na spu_0000 (Renderer), um gancho nativo no inicio da folha "acha ou insere" (spu_hle_findins.h do
# runtime). O lifter fixo do kit (3557fed5) e' anterior ao gancho, entao o kit insere o MESMO texto depois do lift. A folha
# e' achada pela ASSINATURA (as 43 palavras do cabecalho do runtime, fonte unica), nunca por endereco. Sem o cabecalho do
# runtime (SDK sem o gancho) nada e' inserido; o `#if __has_include` do texto tambem deixa o arquivo compilar sem ele.
FINDINS_HEADER = "src/ps3recomp/runtime/spu/spu_hle_findins.h"
FINDINS_TOP = (b'#if defined(__has_include)\n'
               b'#if __has_include("spu_hle_findins.h")   /* T-342: native HLE, found by code signature */\n'
               b'#include "spu_hle_findins.h"\n'
               b'#define SPU_HLE_FINDINS_HOOKED 1\n'
               b'#endif\n'
               b'#endif\n')
FINDINS_CALL = (b'#ifdef SPU_HLE_FINDINS_HOOKED   /* native HLE: spu_hle_findins.h (code signature) */\n'
                b'    if (spu_hle_findins_on()) { spu_hle_findins(ctx); SPU_RET(ctx); }\n'
                b'#endif\n')


def findins_signature(root):
    """As palavras (SPU_HLE_FINDINS_SIG) do cabecalho do runtime do pacote, ou None se o SDK nao tem o gancho."""
    p = Path(root) / FINDINS_HEADER
    try:
        src = p.read_text(encoding="utf-8")
        body = src[src.index("SPU_HLE_FINDINS_SIG["):]
        body = body[body.index("{") + 1: body.index("};")]
    except (OSError, ValueError):
        return None
    return [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{8})", body)] or None


def elf_ls_find(elf_path, words):
    """Enderecos da LS (ELF32 BE da imagem SPU) onde as palavras de instrucao aparecem em sequencia."""
    data = Path(elf_path).read_bytes()
    pat = b"".join(struct.pack(">I", w) for w in words)
    phoff, phentsize, phnum = struct.unpack_from(">I", data, 0x1C)[0], *struct.unpack_from(">HH", data, 0x2A)
    found = []
    for i in range(phnum):
        p_type, p_off, p_vaddr, _pa, p_filesz = struct.unpack_from(">IIIII", data, phoff + i * phentsize)
        if p_type != 1:
            continue
        seg, at = data[p_off:p_off + p_filesz], 0
        while True:
            at = seg.find(pat, at)
            if at < 0:
                break
            if at % 4 == 0:
                found.append(p_vaddr + at)
            at += 4
    return found


def install_findins(root, images_dir, lifted_dir):
    """Poe o gancho na funcao cuja entrada bate com a assinatura. Devolve a lista [(imagem, endereco)] (vazia = nada)."""
    words = findins_signature(root)
    if not words:
        print("gancho acha-ou-insere: o SDK do pacote nao tem spu_hle_findins.h; nada inserido")
        return []
    done = []
    for elf in sorted(Path(images_dir).glob("spu_000*_at_*.elf")):
        for addr in elf_ls_find(elf, words):
            c = Path(lifted_dir) / elf.stem / "spu_recomp.c"
            text = c.read_bytes()
            head = f"void {elf.stem}_spu_func_{addr:08X}(spu_context* ctx) {{\n".encode()
            if FINDINS_CALL in text:
                continue
            if text.count(head) != 1 or text.count(b'#include "spu_helpers.h"\n') != 1:
                sys.exit(f"ERRO: gancho acha-ou-insere: nao achei a funcao 0x{addr:X} em {c}")
            text = text.replace(b'#include "spu_helpers.h"\n', b'#include "spu_helpers.h"\n' + FINDINS_TOP)
            text = text.replace(head, head + FINDINS_CALL)
            c.write_bytes(text)
            done.append((elf.stem, addr))
            print(f"gancho acha-ou-insere: {elf.stem} funcao 0x{addr:X}")
    return done


# ---- gancho do ptrsort (T-445, claude-perf; no kit pela T-477) -------------------------------------------------------
# A arvore oficial tem na spu_0000 (Renderer) o gancho do ordenador nativo (spu_hle_ptrsort.h, padrao desligado), posto
# pelo work/runs/claude-perf/t445/patch_ptrsort.py. A entrada e' achada pela ASSINATURA + hash da familia do cabecalho do
# runtime (fonte unica), nunca por endereco. Sem o cabecalho (SDK sem o gancho) nada e' inserido.
PTRSORT_HEADER = "src/ps3recomp/runtime/spu/spu_hle_ptrsort.h"
PTRSORT_TOP = (b'#if defined(__has_include)\n'
               b'#if __has_include("spu_hle_ptrsort.h")   /* T-445: native HLE, found by code signature */\n'
               b'#include "spu_hle_ptrsort.h"\n'
               b'#define SPU_HLE_PTRSORT_HOOKED 1\n'
               b'#endif\n'
               b'#endif\n')
PTRSORT_CALL = (b'#ifdef SPU_HLE_PTRSORT_HOOKED   /* native HLE: spu_hle_ptrsort.h (code signature + family hash) */\n'
                b'    if (spu_hle_ptrsort_on() && spu_hle_ptrsort(ctx)) { SPU_RET(ctx); }\n'
                b'#endif\n')


def ptrsort_signature(root):
    """(palavras, bytes antes, tamanho, sha256 da familia) do cabecalho do runtime, ou None."""
    try:
        hdr = (Path(root) / PTRSORT_HEADER).read_text(encoding="utf-8")
        body = hdr[hdr.index("SPU_HLE_PTRSORT_SIG["):]
        words = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{8})", body[body.index("{") + 1: body.index("};")])]
        val = lambda n: re.search(r"#define\s+SPU_HLE_PTRSORT_FAMILY_%s\s+(\S+)" % n, hdr).group(1)
        return words, int(val("BEFORE"), 0), int(val("LEN"), 0), val("SHA256").strip('"')
    except (OSError, ValueError, AttributeError):
        return None


def ptrsort_find(elf_path, sig):
    words, before, length, digest = sig
    data = Path(elf_path).read_bytes()
    pat = b"".join(struct.pack(">I", w) for w in words)
    phoff, phnum = struct.unpack_from(">I", data, 0x1C)[0], struct.unpack_from(">H", data, 0x2C)[0]
    found = []
    for i in range(phnum):
        p_type, off, vaddr, _, filesz = struct.unpack_from(">IIIII", data, phoff + 32 * i)
        if p_type != 1:
            continue
        seg = data[off: off + filesz]
        k = seg.find(pat)
        while k >= 0:
            if k % 4 == 0 and k >= before and hashlib.sha256(seg[k - before: k - before + length]).hexdigest() == digest:
                found.append(vaddr + k)
            k = seg.find(pat, k + 1)
    return found


def install_ptrsort(root, images_dir, lifted_dir):
    sig = ptrsort_signature(root)
    if not sig:
        print("gancho ptrsort: o SDK do pacote nao tem spu_hle_ptrsort.h; nada inserido")
        return []
    done = []
    for elf in sorted(Path(images_dir).glob("spu_000*_at_*.elf")):
        for addr in ptrsort_find(elf, sig):
            c = Path(lifted_dir) / elf.stem / "spu_recomp.c"
            text = c.read_bytes()
            head = f"void {elf.stem}_spu_func_{addr:08X}(spu_context* ctx) {{\n".encode()
            if PTRSORT_CALL in text:
                continue
            if text.count(head) != 1 or text.count(b'#include "spu_helpers.h"\n') != 1:
                sys.exit(f"ERRO: gancho ptrsort: nao achei a funcao 0x{addr:X} em {c}")
            text = text.replace(b'#include "spu_helpers.h"\n', b'#include "spu_helpers.h"\n' + PTRSORT_TOP)
            c.write_bytes(text.replace(head, head + PTRSORT_CALL))
            done.append((elf.stem, addr))
            print(f"gancho ptrsort: {elf.stem} funcao 0x{addr:X}")
    return done


# ---- ganchos do MP3 nativo (T-453) -----------------------------------------------------------------------------------
# O runtime tem um decodificador MP3 nativo (spu_hle_mp3.h, minimp3) para os jobmods do SCREAM, ligado so com
# SPU_HLE_MP3=1. As 2 funcoes (parser de quadro e decodificador) sao achadas pelas ASSINATURAS COM MASCARA do cabecalho do
# runtime (fonte unica), nos .bin dos jobmods, nunca por endereco. Sem o cabecalho (SDK sem o gancho) nada e' inserido.
MP3_HEADER = "src/ps3recomp/runtime/spu/spu_hle_mp3.h"
MP3_TOP = (b'#if defined(__has_include)\n'
           b'#if __has_include("spu_hle_mp3.h")   /* T-453: native MP3 frame decoder, found by code signature */\n'
           b'#include "spu_hle_mp3.h"\n'
           b'#define SPU_HLE_MP3_HOOKED 1\n'
           b'#endif\n'
           b'#endif\n')
MP3_CALLS = {
    "DEC": "    if (spu_hle_mp3_on() && spu_hle_mp3_decode(ctx, {fn})) {{ SPU_RET(ctx); }}\n",
    "PARSE": "    if (spu_hle_mp3_on()) spu_hle_mp3_parse_enter(ctx);\n",
}


def mp3_signatures(root):
    """{"DEC": (sig, mask), "PARSE": (sig, mask)} do cabecalho do runtime do pacote, ou None se o SDK nao tem o gancho."""
    try:
        src = (Path(root) / MP3_HEADER).read_text(encoding="utf-8")
    except OSError:
        return None

    def arr(name):
        body = src[src.index(name + "["):]
        body = body[body.index("{") + 1: body.index("};")]
        return [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{8})", body)]
    try:
        sigs = {k: (arr(f"SPU_HLE_MP3_{k}_SIG"), arr(f"SPU_HLE_MP3_{k}_MASK")) for k in MP3_CALLS}
    except ValueError:
        return None
    return sigs if all(s and len(s) == len(m) for s, m in sigs.values()) else None


def masked_find(words, sig, mask):
    """Indices (em palavras) onde a sequencia bate com sig nos bits de mask."""
    n, first = len(sig), sig[0] & mask[0]
    return [i for i in range(len(words) - n + 1)
            if (words[i] & mask[0]) == first and all((words[i + k] & mask[k]) == (sig[k] & mask[k]) for k in range(1, n))]


def install_mp3(root, jobmods_dir, lifted_dir):
    """Poe os 2 ganchos do MP3 nativo (tambem nas copias _z do gemeo) em cada jobmod cuja LS tem as assinaturas.
    Os jobmods comecam na LS 0x4000. Devolve [(jobmod, "DEC"/"PARSE", endereco, sufixo)] (vazia = nada)."""
    sigs = mp3_signatures(root)
    if not sigs:
        print("ganchos do MP3 nativo: o SDK do pacote nao tem spu_hle_mp3.h; nada inserido")
        return []
    done = []
    for b in sorted(Path(jobmods_dir).glob("jobmod_*.bin")):
        data = b.read_bytes()
        words = list(struct.unpack_from(f">{len(data) // 4}I", data))
        hits = [(k, 0x4000 + 4 * i) for k, (s, m) in sigs.items() for i in masked_find(words, s, m)]
        if not hits:
            continue
        c = Path(lifted_dir) / b.stem / "spu_recomp.c"
        text = c.read_bytes()
        if b"SPU_HLE_MP3_HOOKED" in text:
            continue
        inc = b'#include "spu_helpers.h"\n'
        if text.count(inc) != 1:
            sys.exit(f"ERRO: ganchos do MP3: include de spu_helpers.h nao achado uma vez em {c}")
        text = text.replace(inc, inc + MP3_TOP)
        for k, addr in hits:
            for suf in ("", "_z"):
                fn = f"{b.stem}_spu_func_{addr:08X}{suf}"
                head = f"void {fn}(spu_context* ctx) {{\n".encode()
                if suf and text.count(head) == 0:
                    continue     # lift sem o gemeo
                if text.count(head) != 1:
                    sys.exit(f"ERRO: ganchos do MP3: nao achei a funcao {fn} em {c}")
                call = ("#ifdef SPU_HLE_MP3_HOOKED   /* native HLE: spu_hle_mp3.h (code signature) */\n"
                        + MP3_CALLS[k].format(fn=fn) + "#endif\n").encode()
                text = text.replace(head, head + call)
                done.append((b.stem, k, addr, suf))
        c.write_bytes(text)
        print(f"ganchos do MP3 nativo: {b.stem} " + ", ".join(f"{k} 0x{a:X}{s}" for j, k, a, s in done if j == b.stem))
    return done


# ---- ganchos das 4 folhas do SCREAM (T-485) -----------------------------------------------------------------------
# O runtime tem ADPCM, resample, mix4 e mono nativos (spu_hle_scream.h/.c, nucleos do Codex), ligados so com
# SPU_HLE_SCREAM=1. Cada folha e' achada pelas 8 palavras de entrada E pelo SHA-256 da familia (a entrada do resample
# tambem abre uma variante em outros 3 jobmods, que a familia exclui), nos .bin dos jobmods, nunca por endereco.
# Sem o cabecalho (SDK sem o gancho) nada e' inserido. O texto e' o mesmo que o spu_lifter.py novo (HLE_LEAVES) emite.
SCREAM_HEADER = "src/ps3recomp/runtime/spu/spu_hle_scream.h"
SCREAM_LEAVES = ("ADPCM", "RESAMPLE", "MIX4", "MONO")
SCREAM_TOP = (b'#if defined(__has_include)\n'
              b'#if __has_include("spu_hle_scream.h")   /* T-485: native SCREAM leaves, found by code signature */\n'
              b'#include "spu_hle_scream.h"\n'
              b'#define SPU_HLE_SCREAM_HOOKED 1\n'
              b'#endif\n'
              b'#endif\n')


def scream_signatures(root, header=None):
    """{leaf: (palavras, bytes antes, tamanho, sha256 da familia)} do cabecalho do runtime, ou None."""
    try:
        hdr = Path(header or Path(root) / SCREAM_HEADER).read_text(encoding="utf-8")
        out = {}
        for k in SCREAM_LEAVES:
            body = hdr[hdr.index(f"SPU_HLE_SCREAM_{k}_SIG["):]
            words = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{8})", body[body.index("{") + 1: body.index("};")])]
            val = lambda n: re.search(r"#define\s+SPU_HLE_SCREAM_%s_FAMILY_%s\s+(\S+)" % (k, n), hdr).group(1)
            out[k] = (words, int(val("BEFORE"), 0), int(val("LEN"), 0), val("SHA256").strip('"'))
        return out
    except (OSError, ValueError, AttributeError):
        return None


def install_scream(root, jobmods_dir, lifted_dir, header=None):
    """Poe os ganchos das 4 folhas (tambem nas copias _z do gemeo) em cada jobmod cuja LS tem a folha com a familia
    certa. Os jobmods comecam na LS 0x4000. Devolve [(jobmod, folha, endereco, sufixo)] (vazia = nada)."""
    sigs = scream_signatures(root, header)
    if not sigs:
        print("ganchos do SCREAM nativo: o SDK do pacote nao tem spu_hle_scream.h; nada inserido")
        return []
    done = []
    for b in sorted(Path(jobmods_dir).glob("jobmod_*.bin")):
        data = b.read_bytes()
        hits = []
        for k, (words, before, length, digest) in sigs.items():
            pat = b"".join(struct.pack(">I", w) for w in words)
            i = data.find(pat)
            while i >= 0:
                if i % 4 == 0 and i >= before and \
                        hashlib.sha256(data[i - before: i - before + length]).hexdigest() == digest:
                    hits.append((k, 0x4000 + i))
                i = data.find(pat, i + 1)
        if not hits:
            continue
        c = Path(lifted_dir) / b.stem / "spu_recomp.c"
        text = c.read_bytes()
        if b"SPU_HLE_SCREAM_HOOKED" in text:
            continue
        inc = b'#include "spu_helpers.h"\n'
        if text.count(inc) != 1:
            sys.exit(f"ERRO: ganchos do SCREAM: include de spu_helpers.h nao achado uma vez em {c}")
        text = text.replace(inc, inc + SCREAM_TOP)
        for k, addr in hits:
            for suf in ("", "_z"):
                fn = f"{b.stem}_spu_func_{addr:08X}{suf}"
                head = f"void {fn}(spu_context* ctx) {{\n".encode()
                if suf and text.count(head) == 0:
                    continue     # lift sem o gemeo
                if text.count(head) != 1:
                    sys.exit(f"ERRO: ganchos do SCREAM: nao achei a funcao {fn} em {c}")
                call = ("#ifdef SPU_HLE_SCREAM_HOOKED   /* native HLE: spu_hle_scream.h (code signature + family hash) */\n"
                        f"    if (spu_hle_scream_on() && spu_hle_scream_{k.lower()}(ctx)) {{ SPU_RET(ctx); }}\n"
                        "#endif\n").encode()
                text = text.replace(head, head + call)
                done.append((b.stem, k, addr, suf))
        c.write_bytes(text)
        print(f"ganchos do SCREAM nativo: {b.stem} " + ", ".join(f"{k} 0x{a:X}{s}" for j, k, a, s in done if j == b.stem))
    return done


def console_python(py=None):
    """T-434: o launcher roda este script com pythonw.exe; um filho pythonw sem saida ligada fica com sys.stderr = None e o
    spu_lifter quebra no sys.stderr.write (visto na VM limpa: 'Gerar o codigo das SPUs' parava com codigo 1 e sem mensagem).
    Os filhos usam o python.exe da mesma instalacao (sem janela, ver run())."""
    p = Path(py or sys.executable)
    if p.name.lower() == "pythonw.exe" and p.with_name("python.exe").is_file():
        return str(p.with_name("python.exe"))
    return str(p)


# ---- passe tail (T-477) -----------------------------------------------------------------------------------------------
# A arvore oficial (work/spu/lifted_v112 e lifted_rt) passa, depois do lift, pelo spu_c_passes.py --pass tail (T-457:
# chamada de cauda direta entre blocos SPU, em vez de voltar ao SPU_DRAIN). O lifter fixo do kit nao conhece o passe, entao
# o kit roda o MESMO script do SDK do pacote (fonte unica) nas mesmas pastas. Desligar: --no-tail ou KIT_SPU_TAIL=0 (o
# codigo sai sem a cauda; o decspin do 1.12 fica, como na oficial). Em tempo de execucao, SPU_TAIL=0 tambem volta ao trampolim. SDK sem o script: nao faz nada.
TAIL_PASS = "src/ps3recomp/tools/spu_c_passes.py"


def tail_wanted(no_tail=False):
    return not no_tail and os.environ.get("KIT_SPU_TAIL", "1").strip() != "0"


def apply_tail(root, py, *trees, passes=("tail",)):
    tool = Path(root) / TAIL_PASS
    if not tool.is_file():
        print("AVISO: SDK sem o", TAIL_PASS, "- o codigo das SPUs fica sem o passe tail", flush=True)
        return False
    run([py, tool, *[x for p in passes for x in ("--pass", p)], *trees], tool.parent.parent)
    return True


def run(cmd, cwd, popen=subprocess.Popen):
    """Roda um passo e repassa a saida dele (stdout+stderr) linha a linha para o log do launcher."""
    print(">>>", " ".join(str(c) for c in cmd[:6]), "..." if len(cmd) > 6 else "", flush=True)
    p = popen([str(c) for c in cmd], cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
              text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for line in p.stdout:
        print("    " + line.rstrip(), flush=True)
    rc = p.wait()
    if rc != 0:
        sys.exit(f"ERRO (codigo {rc}) em: {cmd[1]}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--tools", required=True, help="pasta tools/ do ps3recomp 3557fed5")
    ap.add_argument("--work", help="pasta work (padrao: <root>/work)")
    ap.add_argument("--tools-rt", help="pasta tools/ do ps3recomp fdffa4a3 com o patch do kit (audio, lifted_rt)")
    ap.add_argument("--tools-rt-twin", help="pasta tools/ do ps3recomp 21f296a9 com o patch do kit: refaz os 5 jobmods do SCREAM "
                                            "com o gemeo AVX-512 (--avx512-twin), como o lifted_rt oficial desde a T43 (T-368)")
    ap.add_argument("--version", choices=("100", "112"), default="100", help="112 = update 1.12 (depois do 1.00)")
    ap.add_argument("--comum", action="store_true", help="T-558: so os jobs e o audio que o 1.12 reaproveita "
                                                          "(sem as 3 imagens do 1.00); so com --version 100")
    ap.add_argument("--no-tail", action="store_true", help="sem o passe tail (T-477) no lifted_rt/lifted_v112; "
                                                             "o mesmo que KIT_SPU_TAIL=0")
    a = ap.parse_args(argv)
    root, tools = Path(a.root), Path(a.tools)
    work = Path(a.work) if a.work else root / "work"
    kit = root / "kit"
    if a.comum and a.version != "100":
        sys.exit("ERRO: --comum vale so com --version 100 (o que o 1.12 reaproveita do 1.00).")
    if a.version == "112":
        lift_112(root, tools, work, kit, console_python())
        # decspin (T-457, laco de espera do Edge nos job_edgegeom*) sempre, como na oficial; o tail so com a chave
        apply_tail(root, console_python(), work / "spu" / "lifted_v112",
                   passes=("decspin", "tail") if tail_wanted(a.no_tail) else ("decspin",))
        return
    data, esha, moved = spu_source(root, a.comum)
    table = json.loads((HERE / "kit_pipeline.json").read_text(encoding="utf-8"))["spu_jobs"]
    jobs_dir, lifted = work / "spu" / "jobs", work / "spu" / "lifted"
    jobs_dir.mkdir(parents=True, exist_ok=True); lifted.mkdir(parents=True, exist_ok=True)
    py = console_python()
    for j in table[esha]:
        ea, size = int(j["ea"], 16), j["size"]
        base = jobs_dir / f"{j['name']}_{ea:X}"         # o nome segue o do 1.00 tambem vindo do 1.12 (mesma saida)
        blob = piece(data, j, moved)
        base.with_suffix(".bin").write_bytes(blob)
        run([py, tools / "wrap_spu_elf.py", base.with_suffix(".bin"), "--entry", "0x0", "--base", "0x0",
             "--out", base.with_suffix(".elf")], tools.parent)
        run([py, tools / "spu_lifter.py", "--auto-functions", base.with_suffix(".elf"), "--symbol-prefix", j["name"] + "_",
             "-o", lifted / j["name"]], tools.parent)
    if not a.comum:     # as 3 imagens do 1.00: so o build do 1.00 usa (o 1.12 lifta as do update, T-558)
        extra = (kit / "spu_0001_extra.txt").read_text().strip()
        run([py, tools / "build_spu_workloads.py", "--images", work / "spu" / "images", "--lifted", lifted,
             "--out", lifted / "spu_workloads.c", "--register-fn", "port_spu_register_all", "--constructor",
             "--title", "allstars", "--extra-funcs", "spu_0001_at_00B61480=" + extra, "--relift"], tools.parent)
        install_findins(root, work / "spu" / "images", lifted)
    shutil.copyfile(kit / "jobmods_register.c", lifted / "jobmods_register.c")
    print("OK: codigo das SPUs gerado em", lifted)
    if a.tools_rt:
        lift_rt(Path(a.tools_rt), data, esha, work, kit, py, Path(a.tools_rt_twin) if a.tools_rt_twin else None, moved)
        if tail_wanted(a.no_tail):      # o lifted_rt (audio) e' o mesmo no 1.00 e no 1.12; o work/spu/lifted (1.00) fica sem
            apply_tail(root, py, work / "spu" / "lifted_rt")


def spu_source(root, comum):
    """De onde saem os bytes dos jobs SPURS e do audio: (dados do ELF, SHA do 1.00 cujas tabelas valem, {nome: EA}).
    Normal: o ELF 1.00 de disco (moved vazio). T-878 etapa 4 (versao digital, sem o disco): so para o --comum, o ELF do
    update 1.12, de disco ou digital, onde as mesmas 9 pecas estao byte a byte em outros enderecos (spu_fonte_112;
    prova: work/runs/t878d/prova_pecas_spu.out). Cada peca vinda do 1.12 e conferida pelo SHA-256 antes de usar."""
    pipe = json.loads((HERE / "kit_pipeline.json").read_text(encoding="utf-8"))
    elf100 = root / "work" / "eboot" / "EBOOT_1.00_disc.elf"
    esha = sha256(elf100) if elf100.is_file() else None
    if esha in pipe["spu_jobs"]:
        return elf100.read_bytes(), esha, {}
    elf112 = root / "work" / "eboot" / "EBOOT_1.12_update.elf"
    if comum and elf112.is_file():
        src = pipe.get("spu_fonte_112", {}).get(sha256(elf112))
        if src:
            return elf112.read_bytes(), src["tabela"], src
    if esha:
        sys.exit(f"ERRO: ELF {esha[:16]}... sem tabela de jobs SPU (so o disco 1.00 e suportado nesta versao do kit).")
    sys.exit("ERRO: falta o ELF do jogo (work/eboot): o 1.00 de disco ou, para o 1.12, o do update conferido.")


def piece(data, j, moved):
    """Os bytes crus de uma peca (offset no arquivo = EA - 0x10000). Vinda do 1.12, o EA e o SHA-256 vem de spu_fonte_112."""
    m = (moved.get("pecas") or {}).get(j["name"]) if moved else None
    ea = int((m or j)["ea"], 16)
    blob = data[ea - 0x10000: ea - 0x10000 + j["size"]]
    if len(blob) != j["size"]:
        sys.exit(f"ERRO: ELF curto para {j['name']}")
    if m and hashlib.sha256(blob).hexdigest() != m["sha256"]:
        sys.exit(f"ERRO: a peca {j['name']} do ELF 1.12 nao confere (outra versao do jogo?)")
    return blob


JOBS_100 = ("job_edgegeom", "job_edgegeom2", "job_jq", "jobmods_register.c")


def lift_112(root, tools, work, kit, py):
    """Codigo das SPUs do 1.12 em work/spu/lifted_v112 (ver o topo do arquivo)."""
    elf = root / "work" / "eboot" / "EBOOT_1.12_update.elf"
    ref = json.loads((HERE / "referencia.json").read_text(encoding="utf-8"))
    ok = {ref["elf112_sha256"], ref.get("elf112_sha256_digital")} - {None}   # T-878: o 1.12 digital e' o mesmo programa
    if not elf.is_file() or sha256(elf) not in ok:
        sys.exit("ERRO: confira antes o ELF do update 1.12 (aba Preparar).")
    lifted100, images, lifted = work / "spu" / "lifted", work / "spu" / "images_v112", work / "spu" / "lifted_v112"
    missing = [n for n in JOBS_100 if not (lifted100 / n).exists()]
    if missing:
        sys.exit(f"ERRO: gere antes o codigo das SPUs do 1.00 (faltam {', '.join(missing)} em {lifted100}).")
    img1 = sorted(images.glob("spu_0001_at_*.elf"))
    if len(sorted(images.glob("spu_000*_at_*.elf"))) != 3 or len(img1) != 1:
        sys.exit(f"ERRO: faltam as 3 imagens SPU do 1.12 em {images} (passo spu_images_112).")
    lifted.mkdir(parents=True, exist_ok=True)
    extra = (kit / "spu_0001_112_extra.txt").read_text().strip()
    run([py, tools / "build_spu_workloads.py", "--images", images, "--lifted", lifted,
         "--out", lifted / "spu_workloads.c", "--register-fn", "port_spu_register_all", "--constructor",
         "--title", "allstars", "--extra-funcs", img1[0].stem + "=" + extra, "--relift"], tools.parent)
    install_findins(root, images, lifted)
    install_ptrsort(root, images, lifted)
    for n in JOBS_100:
        src, dst = lifted100 / n, lifted / n
        if src.is_dir():
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
        else:
            shutil.copyfile(src, dst)
    print("OK: codigo das SPUs do 1.12 gerado em", lifted)


INC_RE = re.compile(r'#include\s+"(?:\.\./)+runtime/spu/([A-Za-z0-9_]+\.h)"')


def lift_rt_twin(tools, jobs, out, py):
    """Os 5 jobmods do SCREAM com o gemeo AVX-512 (T-368). Receita da T42/T43 (claude-perf): lift_jobmods do 21f296a9 + as
    linhas de CODE_END do kit, --avx512-twin, includes sem o caminho da maquina (o mesmo que build_spu_workloads faz) e
    troca SO das pastas jobmod_* (o manifesto, o dispatcher e os registros ficam os do lift sem gemeo)."""
    tmp = jobs / "_twin"
    shutil.rmtree(tmp, ignore_errors=True)
    extra = json.loads(JOBMOD_EXTRA.read_text(encoding="utf-8")) if JOBMOD_EXTRA.is_file() else {}
    extra = {k: v for k, v in extra.items() if not k.startswith("_")}
    if not extra:
        run([py, tools / "lift_jobmods.py", "--jobmods", jobs / "jobmods", "--out", tmp, "--register", tmp / "_reg.c",
             "--avx512-twin"], tools.parent)
    # T-423: entradas extras POR modulo (alvos de chamada indireta que caiam no interpretador). O lift_jobmods so as
    # aceita pela variavel LBP_JOBMOD_EXTRA_FUNCS, que vale para todos os modulos do lote; por isso cada modulo vai
    # sozinho, com a sua lista (todos comecam na LS 0x4000, entao o mesmo endereco e outra coisa em outro modulo).
    for b in (sorted((jobs / "jobmods").glob("*.bin")) if extra else []):
        one = tmp / "_in" / b.stem
        one.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(b, one / b.name)
        os.environ["LBP_JOBMOD_EXTRA_FUNCS"] = extra.get(b.stem, "")
        try:
            run([py, tools / "lift_jobmods.py", "--jobmods", one, "--out", tmp, "--register", tmp / f"_reg_{b.stem}.c",
                 "--avx512-twin"], tools.parent)
        finally:
            os.environ.pop("LBP_JOBMOD_EXTRA_FUNCS", None)
    n = 0
    for d in sorted(tmp.glob("jobmod_*")):
        for f in ("spu_recomp.c", "spu_recomp.h"):
            txt = (d / f).read_text(encoding="utf-8", errors="ignore")
            (d / f).write_text(INC_RE.sub(r'#include "\1"', txt), encoding="utf-8", newline="\n")
        shutil.rmtree(out / d.name, ignore_errors=True)
        shutil.copytree(d, out / d.name)
        n += 1
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"OK: {n} jobmods do audio refeitos com o gemeo AVX-512")


def lift_rt(tools, data, esha, work, kit, py, tools_twin=None, moved=None):
    """Audio (work/spu/lifted_rt; claude-rt 14/10): o modulo de politica WWS e os 5 jobmods do SCREAM sao bytes crus
    do proprio ELF (achado do claude-ciclo 20/10: sem .sdat e sem chave). Lifter fdffa4a3 + kit/rt_lift_jobmods.patch;
    os 2 registros foram escritos a mao. Prova: 14/14 arquivos iguais ao work/spu/lifted_rt."""
    table = json.loads((HERE / "kit_pipeline.json").read_text(encoding="utf-8"))["spu_rt"][esha]
    jobs, out = work / "spu" / "jobs_rt", work / "spu" / "lifted_rt"
    (jobs / "jobmods").mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    for j in table:
        blob = piece(data, j, moved)
        dest = (jobs / "jobmods" if j["name"].startswith("jobmod_") else jobs) / (j["name"] + ".bin")
        dest.write_bytes(blob)
        if "base" in j:      # modulo de politica: ELF proprio + lift com as entradas extras
            elf = dest.with_suffix(".elf")
            run([py, tools / "wrap_spu_elf.py", dest, "--entry", j["base"], "--base", j["base"], "--out", elf], tools.parent)
            run([py, tools / "spu_lifter.py", "--auto-functions", elf, "--symbol-prefix", j["name"] + "_",
                 "--extra-funcs", j["extra"], "-o", out / j["name"]], tools.parent)
    run([py, tools / "lift_jobmods.py", "--jobmods", jobs / "jobmods", "--out", out,
         "--register", out / "jobmods_rt_register.c"], tools.parent)
    if tools_twin:
        lift_rt_twin(tools_twin, jobs, out, py)
    for f in ("jobmods_rt_register.c", "rt_register.c"):
        shutil.copyfile(kit / f, out / f)
    install_mp3(kit.parent, jobs / "jobmods", out)
    install_scream(kit.parent, jobs / "jobmods", out)
    print("OK: codigo do audio (SPU) gerado em", out)


if __name__ == "__main__":
    main()
