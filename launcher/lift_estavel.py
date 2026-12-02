"""T-735 (docs/ATUALIZACAO_RAPIDA.md §4-C, passos P1 e P2): o PREPARAR nao recompila o codigo do jogo que nao mudou.

P1 - datas estaveis. Antes dos passos de lift, guarda o SHA-256 e a data de cada arquivo das pastas de saida que podem ser
     regravadas; depois deles, o arquivo de conteudo IGUAL volta a data antiga (os.utime). Para o ninja/CMake e como se o
     lift nao tivesse tocado nele. Compara com o que JA ESTA NO DISCO antes de sobrescrever (nao depende de manifesto de
     uma versao anterior): vale ja na 1a atualizacao de uma instalacao que nunca teve este arquivo. Devolver a data
     IMEDIATAMENTE anterior e sempre seguro: e o estado que o ninja ja viu (nunca se devolve uma data mais velha que essa).
P2 - carimbo por passo. Carimbo = SHA-256 de: versao deste esquema (VERSAO), versao do Python, definicao do passo (sem
     nome/dica), variaveis de ambiente que mudam a saida, todos os arquivos de entrada (os {root}\\... do comando que nao
     sao saida de lift + as 'entradas' do kit_pipeline.json), as secoes 'carimbo_json' do kit_pipeline.json e o CONTEUDO das
     saidas dos passos de que ele 'depende'. O passo so e pulado se o carimbo e igual ao da ultima montagem que terminou
     bem E as saidas estao como ela deixou (mesma lista, tamanho e data). Na duvida, refaz: sem estado, estado de outro
     esquema, montagem anterior parada no meio, entrada faltando, saida mexida, PORT_FORCAR_LIFT=1.
     'junto': passos que so valem juntos (o picar apaga a saida grande do lift PPU; o nids copia para dentro da saida do
     lift PPU 1.00): se um roda, o outro tambem.
Estado (fica so nesta maquina; nenhum conteudo do jogo, so caminhos, tamanhos, datas e SHA-256): work/lift_estado.json.
Uso solto (diagnostico): python lift_estavel.py plano [--root <pasta do port>] [--versao 112]
"""
import hashlib
import json
import os
import platform
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSAO = 1                          # suba para forcar refazer todos os lifts em todas as instalacoes (carimbo velho = refaz)
ESTADO_REL = "work/lift_estado.json"
FORCAR_ENV = "PORT_FORCAR_LIFT"
ENV_SAIDA = ("KIT_SPU_TAIL", "PYTHONUTF8", "PYTHONHASHSEED")    # mudam o que o lift grava
TEXTO = ("nome", "dica", "pendente")                             # so texto: nao entra no carimbo
PULA_DIRS = {"__pycache__"}
PULA_SUF = (".pyc", ".pyo")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def norm(rel):
    """'\\work\\spu\\lifted\\' -> 'work/spu/lifted'."""
    return str(rel).replace("\\", "/").strip("/")


def under(rel, dirs):
    return any(rel == d or rel.startswith(d + "/") for d in dirs)


def files(root, rel):
    """{caminho relativo: (tamanho, mtime_ns)} do arquivo ou de tudo sob a pasta (sem __pycache__/.pyc). Nao existe = {}."""
    rel = norm(rel)
    base = Path(root) / rel
    out = {}
    try:
        if base.is_file():
            st = base.stat()
            return {rel: (st.st_size, st.st_mtime_ns)}
    except OSError:
        return out
    for dp, dns, fns in os.walk(base):
        dns[:] = sorted(d for d in dns if d not in PULA_DIRS)
        sub = os.path.relpath(dp, base).replace("\\", "/")
        pre = rel if sub == "." else rel + "/" + sub
        for fn in fns:
            if fn.endswith(PULA_SUF):
                continue
            try:
                st = os.stat(os.path.join(dp, fn))
            except OSError:
                continue
            out[pre + "/" + fn] = (st.st_size, st.st_mtime_ns)
    return out


def _load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class Lifts:
    """Uma montagem: inicio() antes do 1o passo; para cada passo precisa(st) -> (rodar?, motivo) e, se rodou, rodou(st);
    fim(ok) antes de compilar (ou no erro, com ok=False). Passo sem 'saidas' (o build) sempre roda e nao entra aqui."""

    def __init__(self, root, steps, env=None, pipeline=None, python_id=None):
        self.root = Path(root)
        self.env = os.environ if env is None else env
        self.pipeline = pipeline if pipeline is not None else _load_json(HERE / "kit_pipeline.json")
        self.steps = [s for s in steps if s.get("saidas") and s.get("cmd") and not s.get("pendente")
                      and not str(s.get("id", "")).startswith("build")]
        self.by_id = {s["id"]: s for s in self.steps}
        self.junto = {sid: set() for sid in self.by_id}         # 'junto' vale nos dois sentidos
        for s in self.steps:
            for j in s.get("junto") or []:
                if j in self.by_id:
                    self.junto[s["id"]].add(j)
                    self.junto[j].add(s["id"])
        # saidas de TODOS os passos conhecidos (1.00 e 1.12): um caminho do comando dentro delas e gerado, nao entrada
        todos = list(self.pipeline.get("steps") or []) + list(steps)
        self.gerado = sorted({norm(d) for s in todos for d in (s.get("saidas") or [])})
        self.force = str(self.env.get(FORCAR_ENV, "")).strip() not in ("", "0")
        self.python_id = python_id or f"{sys.version} {platform.machine()}"
        self.path = self.root / ESTADO_REL
        self.old = _load_json(self.path) if self.path.is_file() else {}
        self.cache = {}
        for k, v in (self.old.get("hashes") or {}).items():
            if isinstance(v, list) and len(v) == 3:
                self.cache[k] = (int(v[0]), int(v[1]), str(v[2]))
        self._memo = {}                 # SHA das entradas nesta montagem (relido se tamanho/data mudarem)
        self.previsto, self.antes = {}, None
        self.ran, self.skipped = [], []
        self.ativo = False

    # ------------------------------------------------------------------ hash
    def _sha_saida(self, rel, size, mtime):
        """SHA de um arquivo de saida, pelo cache (mesmo tamanho e data = mesmo conteudo, a regra do ninja)."""
        c = self.cache.get(rel)
        if c and c[0] == size and c[1] == mtime:
            return c[2]
        h = sha256_file(self.root / rel)
        self.cache[rel] = (size, mtime, h)
        return h

    def _sha_entrada(self, rel, size, mtime):
        """Entrada: sempre lida inteira na 1a vez de cada montagem (nada de cache entre montagens)."""
        c = self._memo.get(rel)
        if c and c[0] == size and c[1] == mtime:
            return c[2]
        h = sha256_file(self.root / rel)
        self._memo[rel] = (size, mtime, h)
        return h

    def saidas(self, st):
        return [norm(d) for d in st.get("saidas") or []]

    def listing(self, st):
        out = {}
        for d in self.saidas(st):
            out.update(files(self.root, d))
        return out

    def entradas(self, st):
        """Caminhos relativos lidos pelo passo: os {root}\\... do comando fora das saidas + as 'entradas' declaradas."""
        out = []
        for tok in st.get("cmd") or []:
            if isinstance(tok, str) and tok.startswith("{root}"):
                rel = norm(tok[len("{root}"):])
                if rel and not under(rel, self.gerado) and rel not in out:
                    out.append(rel)
        for e in st.get("entradas") or []:
            if norm(e) not in out:
                out.append(norm(e))
        return out

    def carimbo(self, st):
        """SHA-256 de tudo que o passo le (ver o topo). None = falta uma entrada (nao da para carimbar: refaz)."""
        h = hashlib.sha256()

        def put(*parts):
            for p in parts:
                h.update(str(p).encode("utf-8", "surrogateescape"))
                h.update(b"\0")
        put("versao", VERSAO, self.python_id)
        put("passo", json.dumps({k: v for k, v in st.items() if k not in TEXTO}, sort_keys=True, ensure_ascii=False))
        for k in ENV_SAIDA:
            put("env", k, self.env.get(k, ""))
        for k in st.get("carimbo_json") or []:
            put("json", k, json.dumps(self.pipeline.get(k), sort_keys=True, ensure_ascii=False))
        for rel in self.entradas(st):
            if any(c in rel for c in "*?["):
                achados = sorted(norm(p.relative_to(self.root).as_posix()) for p in self.root.glob(rel))
                put("glob", rel, len(achados))
                for a in achados:
                    for f, (size, mt) in sorted(files(self.root, a).items()):
                        put(f, self._sha_entrada(f, size, mt))
                continue
            if not (self.root / rel).exists():
                return None
            fs = files(self.root, rel)
            put("entrada", rel, len(fs))
            for f, (size, mt) in sorted(fs.items()):
                put(f, self._sha_entrada(f, size, mt))
        for dep in st.get("depende") or []:
            d = self.by_id.get(dep)
            if d is None:                           # passo de outra versao (fora desta montagem)
                continue
            fs = self.listing(d)
            put("depende", dep, len(fs))
            for f, (size, mt) in sorted(fs.items()):
                put(f, self._sha_saida(f, size, mt))
        return h.hexdigest()

    # ------------------------------------------------------------------ decisao
    def motivo(self, st):
        """Por que o passo tem de rodar (texto) ou None se pode pular. So o proprio passo (sem 'junto')."""
        if self.force:
            return FORCAR_ENV + "=1"
        if self.old.get("versao") != VERSAO:
            return "sem carimbo (primeira vez)"
        if self.old.get("em_andamento"):
            return "a montagem anterior parou no meio"
        rec = (self.old.get("passos") or {}).get(st["id"])
        if not isinstance(rec, dict):
            return "sem carimbo deste passo"
        c = self.carimbo(st)
        if c is None:
            return "falta uma entrada"
        if c != rec.get("carimbo"):
            return "as entradas mudaram"
        cur = self.listing(st)
        if not cur:
            return "faltam as saidas"
        if {k: list(v) for k, v in cur.items()} != rec.get("saidas"):
            return "as saidas mudaram ou faltam"
        return None

    def plano(self):
        """{id: motivo ou None} sem rodar nada. Com 'junto', os dois rodam; com 'depende', o de baixo PODE rodar (so roda
        de verdade se a saida do de cima mudar: precisa() decide na hora)."""
        m = {s["id"]: self.motivo(s) for s in self.steps}
        mudou = True
        while mudou:
            mudou = False
            for s in self.steps:
                if m[s["id"]]:
                    continue
                j = next((j for j in sorted(self.junto[s["id"]]) if m.get(j)), None)
                d = next((d for d in s.get("depende") or [] if m.get(d)), None)
                if j or d:
                    m[s["id"]] = f"roda junto com: {j}" if j else f"pode mudar com: {d}"
                    mudou = True
        return m

    def inicio(self):
        """Decide o que pode rodar e guarda o disco de antes (P1) so dessas pastas. Devolve o plano."""
        self.previsto = self.plano()
        roda = [s for s in self.steps if self.previsto.get(s["id"])]
        if not roda:
            return self.previsto
        self.antes = {}
        for s in roda:
            for rel, (size, mt) in self.listing(s).items():
                if rel not in self.antes:
                    self.antes[rel] = (size, mt, self._sha_saida(rel, size, mt))
        self.ativo = True
        self._salvar(em_andamento=True, passos=self.old.get("passos") if self.old.get("versao") == VERSAO else {})
        return self.previsto

    def precisa(self, st):
        """(True, motivo) = rodar agora; (False, None) = pular (igual a ultima montagem). Fora do plano: sempre roda."""
        sid = st.get("id")
        if sid not in self.by_id:
            return True, None
        if not self.previsto.get(sid):
            self.skipped.append(sid)
            return False, None
        j = next((j for j in sorted(self.junto[sid]) if j in self.ran), None)
        if j:
            return True, f"roda junto com: {j}"
        mot = self.motivo(st)                       # de novo: o 'depende' agora ve a saida nova do passo de cima
        if mot:
            return True, mot
        j = next((j for j in sorted(self.junto[sid]) if j not in self.ran and self.motivo(self.by_id[j])), None)
        if j:
            return True, f"roda junto com: {j}"
        self.skipped.append(sid)
        return False, None

    def rodou(self, st):
        if st.get("id") in self.by_id and st["id"] not in self.ran:
            self.ran.append(st["id"])

    def fim(self, ok=True):
        """P1: devolve a data antiga aos arquivos de conteudo igual. P2: com ok, grava o carimbo dos passos que rodaram.
        Com ok=False (um lift falhou) so devolve as datas: o estado fica 'em andamento' e a proxima montagem refaz tudo."""
        res = dict(rodaram=len(self.ran), pulados=len(self.skipped), data_mantida=0, mudaram=0, novos=0, sumiram=0)
        if not self.ativo:
            return res
        self.ativo = False
        agora = {}
        for d in sorted({d for s in self.steps if self.previsto.get(s["id"]) for d in self.saidas(s)}):
            agora.update(files(self.root, d))
        for rel, (size, mt) in agora.items():
            old = self.antes.get(rel)
            if old is None:
                res["novos"] += 1
            elif size == old[0] and mt == old[1]:
                res["data_mantida"] += 1                        # nao foi regravado
            elif size == old[0] and self._sha_saida(rel, size, mt) == old[2]:
                try:
                    p = self.root / rel
                    os.utime(p, ns=(os.stat(p).st_atime_ns, old[1]))
                    self.cache[rel] = old
                    res["data_mantida"] += 1
                except OSError:
                    res["mudaram"] += 1
            else:
                res["mudaram"] += 1
        res["sumiram"] = len(set(self.antes) - set(agora))
        if ok:
            passos = dict(self.old.get("passos") or {}) if self.old.get("versao") == VERSAO else {}
            for sid in self.ran:
                st = self.by_id[sid]
                c = self.carimbo(st)
                if c is None:
                    passos.pop(sid, None)
                else:
                    passos[sid] = {"carimbo": c, "saidas": {k: list(v) for k, v in self.listing(st).items()}}
            self._salvar(em_andamento=False, passos=passos)
        return res

    def _salvar(self, em_andamento, passos):
        hashes = {k: list(v) for k, v in sorted(self.cache.items()) if (self.root / k).is_file()}
        data = {"versao": VERSAO, "em_andamento": bool(em_andamento), "passos": passos or {}, "hashes": hashes}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass                                       # sem estado gravado: a proxima montagem refaz (seguro)


# Textos fixos dos motivos (o launcher os passa por i18n.t; 'roda junto com: <passo>' traduz so a parte antes do ':').
MOTIVOS = (FORCAR_ENV + "=1", "sem carimbo (primeira vez)", "a montagem anterior parou no meio", "sem carimbo deste passo",
           "falta uma entrada", "as entradas mudaram", "faltam as saidas", "as saidas mudaram ou faltam", "roda junto com",
           "pode mudar com")


def motivo_texto(motivo, t=lambda s: s):
    head, sep, tail = str(motivo or "").partition(": ")
    return t(head) + sep + tail


# Uma linha para o log do launcher (passa por i18n.t; os campos sao os do fim()).
RESUMO = ("  Código gerado: {rodaram} passo(s) rodaram, {pulados} pulado(s); {data_mantida} arquivo(s) iguais mantiveram a "
          "data (não recompilam), {mudaram} mudaram, {novos} novo(s), {sumiram} saíram.")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="T-735: o que o PREPARAR refaria (lifts) e por que")
    ap.add_argument("acao", choices=("plano",))
    ap.add_argument("--root", default=str(HERE.parent))
    ap.add_argument("--versao", default="112", choices=("100", "112"))
    a = ap.parse_args(argv)
    pipe = _load_json(HERE / "kit_pipeline.json")
    vs = (a.versao,)
    steps = [s for s in pipe.get("steps", []) if s.get("versao", "100") in vs
             and not (s.get("pula_com") and s["pula_com"] in vs)]            # a mesma regra do core.pipeline_steps
    lf = Lifts(a.root, steps, pipeline=pipe)
    for sid, mot in lf.plano().items():
        print(f"{sid:16s} {'REFAZ: ' + mot if mot else 'pula (igual a ultima montagem)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
