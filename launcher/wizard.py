"""Assistente de inicio do launcher (T-365; refeito na T-878 pelo desenho do usuario, docs/release/PLANO_v0.6.md). 3 passos:
1 idioma + apelido | 2 onde esta o jogo (disco americano: pasta ou ISO, T-877; digital americana: PKG + .rap) |
3 preset (PC fraco, mediano, forte ou personalizado) | botao "Preparar jogo" -> a tela classica do Preparar.

Aparece no lugar das paginas quando nao ha configuracao (core.needs_setup) e pode ser refeito em Avancado. A logica
(presets, o que cada resposta grava, conferencia do jogo e da ISO) fica em core.py/iso.py e e testada sem tela; aqui so a
tela. Nada e baixado. A chave do disco (.dkey) so passa pela memoria: nunca vai para log nem para o estado.
Digital (T-878 etapa 2, digital.py): pasta do jogo instalado ou PKG + a licenca (.rap) DA PESSOA. O .rap fica na memoria
ate o "Preparar jogo"; ai vai para user/licenca (no PC dela). Nunca para log, estado, relatorio ou tela.
"""
import configparser
import queue
import shutil
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import core
import digital
import i18n
import identidade
from identidade import K
import iso
import prep
from i18n import t

TITLES = {"idioma": "Idioma e apelido", "jogo": "Onde está o jogo", "preset": "Configuração"}
PRESET_TEXTO = {
    "fraco": ("PC fraco", "Resolução original do jogo (720p), sem filtros e carregamento padrão. É o mais leve que o port oferece."),
    "mediano": ("PC mediano", "720p com filtros bons (anisotrópico 8x, FXAA e nitidez) e o carregamento rápido ligado."),
    "forte": ("PC forte", "1440p (2x), filtros no máximo e o carregamento rápido ligado."),
}
CUSTOM_SECTIONS = ("video", "carga")          # o que a janela Personalizado mostra (paginas Graficos e Carregamento)


ONDE_MAX = 6        # quantas pastas a frase da busca lista


class Wizard(tk.Frame):
    def __init__(self, app, first_run):
        super().__init__(app, bg=app.BG)
        self.app, self.first = app, first_run
        self.step = 0
        v, st = app.vals, app.st
        # 1a vez: nenhum preset marcado (a escolha e obrigatoria); refazer parte do que ja esta salvo
        perfil = None
        if not first_run:
            saved = core.PERFIL_LEGADO.get(st.get("perfil"), st.get("perfil"))
            perfil = saved if saved in core.PERFIS or saved == core.PERFIL_PERSONALIZADO else core.profile_of(v)
        self.base = dict(v)                            # opcoes ao abrir: so o que o assistente muda vai para a tela (finish)
        self.lang0 = i18n.lang()                       # idioma em que a janela foi montada
        nick = v.get(("online", "nick"), "")
        # 1a vez: o idioma em que o launcher abriu (o do Windows, T-529; ingles fora do portugues); refazer: o salvo
        self.ans = {"idioma": i18n.lang(), "idioma_jogo": v[("idioma", "jogo")],
                    "nick": nick if core.valid_nick(nick) else "", "fonte": "digital",   # LBP1 (T-161): so existe o digital NPUA80472
                    "game_dir": st.get("game_iso") or app.game_var.get(), "game_iso": st.get("game_iso"),
                    "perfil": perfil, "custom": None}
        if first_run and self.ans["idioma"] == "pt":   # como a T-529: em portugues, o jogo tambem (o texto PT vem com o 1.12)
            self.ans["idioma_jogo"] = next(k for k, c in core.GAME_LANGS.items() if c == "7")   # T-258
        i18n.set_lang(self.ans["idioma"])
        self.iso_key = None                            # chave do disco (16 bytes) so na memoria
        self.key_src = ""                              # de onde veio a chave (nome do .dkey), para a tela
        self.rap = None                                # licenca digital (16 bytes do .rap) so na memoria
        self.rap_src = ""                              # de onde veio (nome do .rap), para a tela
        self.check_q = queue.Queue()
        self.check_state = None                        # (caminho, ok, linhas ja traduzidas, estado da ISO)
        self.checked_dir = None                        # caminho que passou na conferencia
        self.pending_advance = False
        self.busy = None                               # 'procurar' | 'decifrar' | 'montar' enquanto roda em segundo plano
        self.cancel_flag = False
        self.build()
        self.render()
        self._poll_id = self.after(150, self.poll)

    # ------------------------------------------------------------ moldura
    def build(self):
        app = self.app
        self.head = tk.Frame(self, bg=app.BG)
        self.head.pack(fill="x", padx=app.px(36), pady=(app.px(24), 0))
        self.dots = tk.Canvas(self.head, height=app.px(34), highlightthickness=0, bg=app.BG)
        self.dots.pack(fill="x")
        self.title = tk.Label(self, bg=app.BG, fg=app.GOLD, font=(identidade.F_TITULO, 22), anchor="w")
        self.title.pack(fill="x", padx=app.px(36), pady=(app.px(10), app.px(4)))
        tk.Frame(self, bg=app.LINE, height=1).pack(fill="x", padx=app.px(36))
        # T-434: o rodape entra ANTES do corpo (side=bottom): numa tela baixa (1280x720) o pack corta o corpo, nunca os botoes
        self.foot = tk.Frame(self, bg=app.BG)
        self.foot.pack(side="bottom", fill="x", padx=app.px(36), pady=(app.px(10), app.px(16)))
        tk.Frame(self, bg=app.LINE, height=1).pack(side="bottom", fill="x", padx=app.px(36))
        self.body = tk.Frame(self, bg=app.BG)
        self.body.pack(fill="both", expand=True, padx=app.px(36), pady=app.px(14))

    def render(self):
        app = self.app
        n = len(core.WIZARD_STEPS)
        name = core.WIZARD_STEPS[self.step]
        self.dots.delete("all")
        x0, pitch, radius, y = (app.px(value) for value in (12, 36, 9, 16))
        for i in range(n - 1):
            x = x0 + i * pitch
            self.dots.create_line(x + radius + 2, y, x + pitch - radius - 2, y,
                                  fill=app.GOLD if i < self.step else app.LINE)
        for i in range(n):
            x = x0 + i * pitch
            on, done = i == self.step, i < self.step
            self.dots.create_oval(x - radius, y - radius, x + radius, y + radius,
                                  outline=app.GOLD if on or done else app.LINE_HI,
                                  fill=app.GOLD if on else (app.BG2 if done else app.BG))
            self.dots.create_text(x, y, text=str(i + 1), font=("Segoe UI Semibold", 9),
                                  fill=app.INK if on else (app.GOLD_HI if done else app.MUTED))
        self.dots.create_text(x0 + n * pitch, y, anchor="w", fill=app.MUTED, font=("Segoe UI", 10),
                              text=f"{t('Passo')} {self.step + 1} {t('de')} {n}" + ("" if self.first else "  ·  " + t("Refazer configuração inicial")))
        self.title.configure(text=t(TITLES[name]).upper())
        app.title(t("LittleBigPlanet — port para PC"))
        for w_ in self.body.winfo_children():
            w_.destroy()
        for w_ in self.foot.winfo_children():
            w_.destroy()
        self.result = None
        getattr(self, "step_" + name)(self.body)
        self.footer(name)

    def footer(self, name):
        f = self.foot
        ttk.Button(f, text=t("Pular por agora") if self.first else t("Cancelar"), command=self.skip).pack(side="left")
        last = self.step == len(core.WIZARD_STEPS) - 1
        if last:
            self.finish_btn = ttk.Button(f, text=t("Preparar jogo"), style="Gold.TButton", command=self.finish)
            self.finish_btn.pack(side="right")
            if not self.ans["perfil"]:
                self.finish_btn.state(["disabled"])        # so segue depois de escolher o preset
        else:
            self.next_btn = ttk.Button(f, text=t("Avançar ›"), style="Gold.TButton", command=self.next)
            self.next_btn.pack(side="right")
        if self.step:
            ttk.Button(f, text=t("‹ Voltar"), command=lambda: self.go(-1)).pack(side="right", padx=8)

    def next(self):
        name = core.WIZARD_STEPS[self.step]
        if name == "idioma":
            nick = self.ans["nick"].strip()
            if nick and not core.valid_nick(nick):
                self.nick_msg.configure(text=t("Apelido inválido: use de 3 a 16 letras, números, - ou _, começando por letra. "
                                               "Ou deixe vazio."), fg=K("#ff8a8a"))
                return
        if name == "jogo":
            d = self.ans["game_dir"].strip()
            if self.busy == "procurar":                # T-242: antes o AVANCAR ficava mudo enquanto a busca rodava
                if not d:
                    self.set_check("", None, [(None, t("Ainda estou procurando o seu jogo. Espere um pouco ou escolha a pasta."))])
                    return
                self.larga_busca()
            if self.busy:
                return
            if not d:
                self.set_check(d, False, [(False, self.empty_msg())])
                return
            kv = getattr(self, "key_var", None)
            if kv is not None and kv.get().strip():    # T-912: codigo digitado e nao usado: valida ao avancar
                self.use_typed_key(advance=True)       # aceito: confere e segue; errado: aviso embaixo da caixa
                return
            if d != self.checked_dir:                 # ainda nao conferido: confere e so segue se passar
                self.pending_advance = True
                self.check_game()
                return
            if self.digital():
                if digital.is_pkg_path(d):              # PKG: instala numa pasta e so entao segue
                    self.use_pkg(d)
                    return
            elif iso.is_iso_path(d):                   # ISO: monta (e decifra antes, se for cifrada) e so entao segue
                self.use_iso(d)
                return
            self.ans["game_iso"] = None
        self.go(1)

    def go(self, d):
        self.step = max(0, min(len(core.WIZARD_STEPS) - 1, self.step + d))
        self.render()

    def label(self, parent, text, muted=False, **kw):
        kw.setdefault("wraplength", self.app.px(780))
        kw.setdefault("justify", "left")
        return ttk.Label(parent, text=text, style="Muted.TLabel" if muted else "TLabel", **kw)

    def destroy(self):
        self.cancel_flag = True
        if getattr(self, "_poll_id", None):
            try:
                self.after_cancel(self._poll_id)
            except tk.TclError:
                pass
        super().destroy()

    # ------------------------------------------------------------ 1 idioma + apelido
    def step_idioma(self, f):
        self.label(f, t("Bem-vindo! Vamos deixar o port pronto em 3 passos rápidos."), font=("Segoe UI Semibold", 13)).pack(
            anchor="w", pady=(4, 12))
        grid = ttk.Frame(f)
        grid.pack(anchor="w", pady=6)
        ttk.Label(grid, text=t("Idioma do launcher")).grid(row=0, column=0, sticky="w", padx=(0, 18), pady=8)
        names = list(i18n.LANGS)
        cur = next(n for n in names if i18n.LANGS[n] == self.ans["idioma"])
        var = tk.StringVar(value=cur)
        cb = ttk.Combobox(grid, textvariable=var, values=names, state="readonly", width=46)
        cb.grid(row=0, column=1, sticky="w", pady=8)
        ttk.Label(grid, text=t("Idioma do jogo")).grid(row=1, column=0, sticky="w", padx=(0, 18), pady=8)
        gvar = tk.StringVar(value=t(self.ans["idioma_jogo"]))
        gcb = ttk.Combobox(grid, textvariable=gvar, values=[t(n) for n in core.GAME_LANGS], state="readonly", width=46)
        gcb.grid(row=1, column=1, sticky="w", pady=8)
        gcb.bind("<<ComboboxSelected>>", lambda _e: self.ans.__setitem__(
            "idioma_jogo", next(n for n in core.GAME_LANGS if t(n) == gvar.get())))
        ttk.Label(grid, text=t("Seu apelido")).grid(row=2, column=0, sticky="w", padx=(0, 18), pady=8)
        nvar = tk.StringVar(value=self.ans["nick"])
        ttk.Entry(grid, textvariable=nvar, width=30).grid(row=2, column=1, sticky="w", pady=8)

        def nick_changed(*_):
            self.ans["nick"] = nvar.get()
            self.nick_msg.configure(text=t("O mesmo apelido das salas e do online. Vazio = sem apelido (dá para definir depois no Início)."),
                                    fg=self.app.MUTED)
        nvar.trace_add("write", nick_changed)
        self.nick_msg = tk.Label(grid, text="", bg=self.app.BG, fg=self.app.MUTED, font=("Segoe UI", 10), anchor="w",
                                 justify="left", wraplength=self.app.px(520))
        self.nick_msg.grid(row=3, column=1, sticky="w")
        nick_changed()

        def picked(*_):
            code = i18n.LANGS[var.get()]
            self.ans["idioma"] = code
            i18n.set_lang(code)
            self.render()
        cb.bind("<<ComboboxSelected>>", picked)
        self.label(f, t("Tudo o que você escolher aqui pode ser "
                        "mudado depois nas Opções (página Idioma)."), muted=True).pack(anchor="w", pady=14)

    # ------------------------------------------------------------ 2 onde esta o jogo
    def card(self, parent, value, title, desc, enabled=True):
        app = self.app
        box = tk.Frame(parent, bg=app.BG2, padx=app.px(14), pady=app.px(8))
        box.pack(fill="x", pady=4)
        rb = tk.Radiobutton(box, text=t(title), value=value, variable=self.fonte_var, command=self.pick_source,
                            bg=app.BG2, fg=app.FG if enabled else app.MUTED, selectcolor=app.BG, activebackground=app.BG2,
                            activeforeground=app.GOLD_HI, font=("Segoe UI Semibold", 12), highlightthickness=0, bd=0,
                            disabledforeground=app.MUTED)
        rb.pack(anchor="w")
        if not enabled:
            rb.configure(state="disabled")
        tk.Label(box, text=t(desc), bg=app.BG2, fg=app.MUTED, font=("Segoe UI", 10), justify="left", anchor="w",
                 wraplength=app.px(780)).pack(anchor="w", padx=22)
        return box

    def step_jogo(self, f):
        self.label(f, t("Use o SEU jogo. Nada do jogo vem neste pacote e nada é enviado para fora do seu PC."), muted=True).pack(
            anchor="w", pady=(0, 6))
        self.fonte_var = tk.StringVar(value=self.ans["fonte"])
        # LBP1 (T-161): um jogo so, o LittleBigPlanet digital americano com a atualizacao 01.30
        self.card(f, "digital", "LittleBigPlanet digital americano (NPUA80472, versão 01.30)",
                  "A pasta do jogo instalado (dev_hdd0/game/NPUA80472 do RPCS3 serve; o launcher procura sozinho) ou o "
                  "arquivo PKG da PSN, mais a SUA licença (.rap) da compra (achada sozinha no exdata do RPCS3).")
        self.src_box = ttk.Frame(f)
        self.src_box.pack(fill="x", pady=(8, 0))
        self.pick_source()
        if not self.ans["game_dir"]:                   # LBP1 (T-161): procura sozinho ao abrir a etapa (RPCS3 e pastas comuns)
            self.search()

    def digital(self):
        return self.ans["fonte"] == "digital"

    def empty_msg(self):
        return t("Escolha a pasta do jogo instalado ou o PKG primeiro.") if self.digital() else t("Escolha a pasta ou a ISO do jogo primeiro.")

    def pick_source(self):
        new = self.fonte_var.get()
        if new != self.ans["fonte"]:                   # trocou disco <-> digital: o caminho e a conferencia anteriores nao valem
            self.ans["fonte"] = new
            self.ans["game_dir"], self.ans["game_iso"] = "", None
            self.check_state, self.checked_dir, self.pending_advance = None, None, False
            self.iso_key, self.key_src = None, ""
        for w_ in self.src_box.winfo_children():
            w_.destroy()
        self.path_panel(self.src_box)

    def path_panel(self, f):
        """Caminho + botoes. Disco: Pasta, ISO, Procurar no PC. Digital: Pasta, PKG. A linha da chave/licenca aparece so
        quando a conferencia pede (ISO cifrada; jogo digital sem a licenca ou com a errada)."""
        dig = self.digital()
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.game_var = tk.StringVar(value=self.ans["game_dir"])
        ttk.Entry(row, textvariable=self.game_var, width=56).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text=t("Pasta…"), command=self.pick_game).pack(side="left", padx=(8, 0))
        if dig:
            ttk.Button(row, text=t("PKG…"), command=self.pick_pkg).pack(side="left", padx=(6, 0))
            ttk.Button(row, text=t("Procurar no PC"), command=self.search).pack(side="left", padx=(6, 0))
        else:
            ttk.Button(row, text=t("ISO…"), command=self.pick_iso).pack(side="left", padx=(6, 0))
            ttk.Button(row, text=t("Procurar no PC"), command=self.search).pack(side="left", padx=(6, 0))
        ttk.Button(row, text=t("Conferir"), command=self.check_game).pack(side="left", padx=(6, 0))
        self.game_var.trace_add("write", self.on_game_text)
        self.key_row = ttk.Frame(f)
        line = ttk.Frame(self.key_row)
        line.pack(fill="x")
        ttk.Label(line, text=t("Licença (.rap)") if dig else t("Chave do disco (.dkey)")).pack(side="left")
        self.key_var = tk.StringVar(value="")
        self.key_entry = ttk.Entry(line, textvariable=self.key_var, width=40, show="•")
        self.key_entry.pack(side="left", padx=8)
        self.key_entry.bind("<Return>", lambda _e: self.use_typed_key())
        ttk.Button(line, text=t("Escolher .rap…") if dig else t("Escolher .dkey…"), command=self.pick_key).pack(side="left")
        ttk.Button(line, text=t("Usar o código") if dig else t("Usar a chave"), command=self.use_typed_key).pack(side="left", padx=6)
        # T-912: o aviso do codigo/chave fica embaixo da linha; nao troca a conferencia do jogo nem esconde a linha
        self.key_msg = tk.Label(self.key_row, text="", bg=self.app.BG, fg=self.app.MUTED, font=("Segoe UI", 10), anchor="w",
                                justify="left", wraplength=self.app.px(800))
        self.key_msg.pack(anchor="w", pady=(2, 0))
        self.key_shown_for = None                      # caminho em que a linha ja apareceu: dali ela nao some mais
        self.key_var.trace_add("write", self.on_key_text)
        self.result = tk.Label(f, text="", bg=self.app.BG, fg=self.app.FG, font=("Consolas", 10), anchor="w", justify="left",
                               wraplength=self.app.px(800))
        self.result.pack(anchor="w", pady=(10, 4), fill="x")
        self.progress = ttk.Progressbar(f, mode="determinate", maximum=1000)
        self.cancel_btn = ttk.Button(f, text=t("Cancelar"), command=self.cancel_busy)
        self.show_current_check()

    def pick_game(self):
        if self.digital():
            d = filedialog.askdirectory(title=t("Pasta do jogo instalado (NPUA80472)"))
        else:
            d = core.normalize_game_dir(filedialog.askdirectory(title=t("Pasta do jogo digital (NPUA80472, com USRDIR dentro)")))   # T-677
        if d:
            self.set_path(str(Path(d)))

    def pick_pkg(self):
        p = filedialog.askopenfilename(title=t("PKG do jogo"), filetypes=[(t("Pacote do PS3"), "*.pkg"), (t("Todos os arquivos"), "*.*")])
        if p:
            self.set_path(str(Path(p)))

    def pick_iso(self):
        p = filedialog.askopenfilename(title=t("ISO do disco"), filetypes=[(t("Imagem de disco"), "*.iso"), (t("Todos os arquivos"), "*.*")])
        if p:
            self.set_path(str(Path(p)))

    def set_path(self, p):
        self.larga_busca()
        self.iso_key, self.key_src = None, ""
        self.game_var.set(p)
        if self.digital():
            if self.rap is None:                       # o .rap da pessoa que ja esta perto do jogo (exdata do RPCS3, ao lado do PKG)
                k = digital.find_rap(p)
                if k is not None:
                    try:
                        self.rap, self.rap_src = digital.read_rap(k), k.name
                        self.key_note(t("Licença lida de {arq}.").format(arq=k.name))   # T-261: o campo nao fica vazio
                    except digital.DigitalError:
                        pass
        elif iso.is_iso_path(p):
            k = iso.find_key_file(p)                   # .dkey com o mesmo nome ao lado da ISO (como o redump entrega)
            if k is not None:
                try:
                    self.iso_key, self.key_src = iso.read_key_file(k), k.name
                except (OSError, iso.IsoError):
                    pass
        self.check_game()

    def pick_key(self):
        if self.digital():
            p = filedialog.askopenfilename(title=t("Licença (.rap)"), filetypes=[(t("Licença do PS3"), "*.rap"), (t("Todos os arquivos"), "*.*")])
            if not p:
                return
            try:
                self.rap, self.rap_src = digital.read_rap(p), Path(p).name
            except digital.DigitalError as e:
                self.key_note(t("Não consegui ler a licença: {erro}").format(erro=e), error=True)
                return
            self.key_var.set("")
            self.key_note(t("Licença lida de {arq}.").format(arq=self.rap_src))       # T-261
            self.check_game()
            return
        p = filedialog.askopenfilename(title=t("Chave do disco (.dkey)"), filetypes=[(t("Chave do disco"), "*.dkey *.key"), (t("Todos os arquivos"), "*.*")])
        if not p:
            return
        try:
            self.iso_key, self.key_src = iso.read_key_file(p), Path(p).name
        except (OSError, iso.IsoError) as e:
            self.key_note(t("Não consegui ler a chave: {erro}").format(erro=e), error=True)
            return
        self.key_var.set("")
        self.key_note("")
        self.check_game()

    TYPED = "\0digitado"                               # key_src/rap_src de chave/licenca digitada (nao e nome de arquivo)

    def key_note(self, text, error=False):
        """T-912: aviso da linha da licenca/chave. Nunca troca a conferencia do jogo nem esconde a linha."""
        if getattr(self, "key_msg", None) is not None and self.key_msg.winfo_exists():
            self.key_msg.configure(text=("✖ " + text) if (text and error) else text, fg=K("#ff8a8a") if error else self.app.MUTED)

    def on_key_text(self, *_):
        """Digitando: apaga o aviso antigo; com os 32 caracteres completos, usa o codigo sozinho (terminou de digitar)."""
        raw = self.key_var.get()
        if not raw.strip():
            return
        self.key_note("")
        clean = "".join(ch for ch in raw if ch not in " -\t")
        if len(clean) == 32 and all(ch in "0123456789abcdefABCDEF" for ch in clean):
            self.after_idle(lambda: self.key_var.get().strip() and self.use_typed_key())

    def use_typed_key(self, advance=False):
        """Usa o codigo/chave digitado. Caixa vazia: so lembra o que fazer (sem erro). Devolve True se aceitou."""
        dig = self.digital()
        raw = self.key_var.get()
        if not raw.strip():
            self.key_note(t("Digite o código de 32 caracteres ou escolha o arquivo .rap.") if dig
                          else t("Digite a chave de 32 caracteres ou escolha o arquivo .dkey."))
            return False
        try:
            if dig:
                self.rap, self.rap_src = digital.parse_rap_code(raw), self.TYPED
            else:
                self.iso_key, self.key_src = iso.parse_key(raw), self.TYPED
        except (digital.DigitalError, iso.IsoError):
            self.key_note(t("O código da licença tem 32 caracteres (0-9 e A-F).") if dig
                          else t("A chave tem 32 caracteres (0-9 e A-F)."), error=True)
            return False
        self.key_var.set("")
        self.key_note("")
        self.pending_advance = self.pending_advance or advance
        self.check_game()
        return True

    def on_game_text(self, *_):
        """Texto do caminho mudou: o ✔ da conferencia anterior deixa de valer."""
        novo = self.game_var.get().strip()
        if novo != self.ans["game_dir"]:
            self.larga_busca()
        self.ans["game_dir"] = novo
        if self.check_state and self.check_state[0] != self.ans["game_dir"]:
            self.check_state, self.checked_dir, self.pending_advance = None, None, False
            self.iso_key, self.key_src = None, ""
            self.show_current_check()

    def check_game(self):
        d = self.game_var.get().strip()
        self.ans["game_dir"] = d
        if not d:
            self.pending_advance = False
            self.set_check(d, False, [(False, self.empty_msg())])
            return
        self.set_check(d, None, [(None, t("Conferindo o jogo (lê o EBOOT.BIN, pode levar alguns segundos)..."))])
        key, dig, rap = self.iso_key, self.digital(), self.rap

        def run():
            try:
                if dig:
                    ok, rows, st = digital.check(d, rap)
                elif iso.is_iso_path(d):
                    ok, rows, st = core.check_iso(d, key=key)
                else:
                    (ok, rows), st = core.check_game_rows(d), None
            except Exception as e:                      # nunca deixa o passo preso em 'Conferindo...'
                ok, rows, st = False, [(False, "Não consegui ler o jogo nesta pasta: {erro}", {"erro": f"{type(e).__name__}: {e}"})], None
            self.check_q.put(("check", d, ok, rows, st))
        self.app.bg(run)

    def set_check(self, d, ok, lines, iso_state=None):
        self.check_state = (d, ok, lines, iso_state)
        self.show_current_check()

    def search(self):
        """'Procurar no PC': a mesma busca do Preparar (RPCS3 e pastas comuns) e, se nao achar, diz onde procurou (T-236)."""
        if self.busy:
            return
        self.busy = "procurar"
        self.busca_n = n = getattr(self, "busca_n", 0) + 1
        self.set_check(self.ans["game_dir"], None, [(None, t("Procurando o seu jogo em Documentos, Downloads, Área de Trabalho e nos discos…"))])
        self.update_idletasks()

        def run():
            found, onde, t0 = None, [], time.time()
            try:
                if hasattr(self.app, "_prep_rpcs3"):           # T-236: clicar de novo procura de novo (o RPCS3 pode ser novo)
                    self.app._prep_rpcs3 = None
                found = prep.find_game(self.app.rpcs3_dirs()) if hasattr(self.app, "rpcs3_dirs") else prep.find_game([])
                onde = prep.onde_procurei()
            except Exception:
                found = None
            self.check_q.put(("found", found, onde, time.time() - t0, n))
        self.app.bg(run)

    def poll(self):
        try:
            if not self.winfo_exists():
                return
            while not self.check_q.empty():
                msg = self.check_q.get()
                getattr(self, "on_" + msg[0])(*msg[1:])
        except tk.TclError:
            return
        self._poll_id = self.after(150, self.poll)

    def on_check(self, d, ok, rows, st):
        if d != self.ans["game_dir"]:                  # resposta de um caminho que ja foi trocado
            return
        lines = [(f, t(k).format(**kw)) for f, k, kw in rows]
        if st in (core.ISO_DECRYPT, core.ISO_OPEN) and self.key_src:
            lines.append((True, t("Chave do disco: a digitada.") if self.key_src == self.TYPED
                          else t("Chave lida de {arq}.").format(arq=self.key_src)))
        if st in (digital.OK, digital.INSTALL) and self.rap_src:
            lines.append((True, t("Licença: o código digitado.") if self.rap_src == self.TYPED
                          else t("Licença lida de {arq}.").format(arq=self.rap_src)))
        self.set_check(d, ok, lines, st)
        self.checked_dir = d if ok else None
        if self.pending_advance:
            self.pending_advance = False
            if ok:
                self.next()

    def larga_busca(self):
        """T-242: a escolha da pessoa ganha da busca: o resultado dela, quando chegar, nao vale mais."""
        if self.busy == "procurar":
            self.busy = None

    def on_found(self, found, onde=(), seg=0, n=None):
        if self.busy != "procurar" or (n is not None and n != self.busca_n):
            return
        self.busy = None
        if found:
            self.set_path(str(found))
        else:
            linhas = [(False, t("Procurei às {hora} ({seg} s) e não achei o NPUA80472. Escolha a pasta do jogo instalado ou o PKG.").format(
                hora=time.strftime("%H:%M:%S"), seg=int(seg)))]
            if onde:
                mais = "" if len(onde) <= ONDE_MAX else " " + t("e mais {n}").format(n=len(onde) - ONDE_MAX)
                linhas.append((None, t("Onde procurei: {lista}").format(lista="; ".join(onde[:ONDE_MAX]) + mais)))
            self.set_check(self.ans["game_dir"], False, linhas)

    def show_current_check(self):
        if self.result is None or not self.result.winfo_exists():
            return
        cs = self.check_state
        needs_key = bool(cs and cs[0] == self.ans["game_dir"]
                         and cs[3] in (core.ISO_NEEDS_KEY, core.ISO_BAD_KEY, digital.NEEDS_RAP, digital.BAD_RAP))
        if needs_key:
            self.key_shown_for = self.ans["game_dir"]
        # T-912: a linha nao some. Digital: sempre a mostra (a licenca e sempre pedida; da para trocar arquivo/codigo a
        # qualquer hora). Disco: depois que a ISO pediu a chave, fica enquanto o caminho for o mesmo.
        if needs_key or self.digital() or (self.key_shown_for and self.key_shown_for == self.ans["game_dir"]):
            self.key_row.pack(fill="x", pady=(8, 0), before=self.result)
        else:
            self.key_row.pack_forget()
        if not cs or cs[0] != self.ans["game_dir"]:
            self.result.configure(text="")
            return
        _d, ok, lines, _st = cs
        text = "\n".join(("✔ " if f else "✖ " if f is False else "… ") + s for f, s in lines)
        self.result.configure(text=text, fg=self.app.OK_C if ok else (self.app.FG if ok is None else K("#ff8a8a")))

    # ------------------------------------------------------------ ISO: decifrar (se precisar) e montar
    def use_iso(self, path):
        st = self.check_state[3] if self.check_state else None
        if st == core.ISO_DECRYPT:
            size = Path(path).stat().st_size
            dest_dir = Path(path).parent
            try:
                free = shutil.disk_usage(dest_dir).free
            except OSError:
                free = 0
            if free < size + (1 << 30):
                d = filedialog.askdirectory(title=t("Pasta para a cópia decifrada da ISO ({gb} GB)").format(gb=f"{size / 2**30:.1f}"))
                if not d:
                    return
                dest_dir = Path(d)
            dst = iso.decrypted_copy_path(path, dest_dir)
            if not messagebox.askyesno(t("Criar a cópia decifrada"), t(
                    "A sua ISO está criptografada. O launcher vai criar uma cópia decifrada ({gb} GB) em:\n{dest}\n\n"
                    "A ISO original não muda. Leva alguns minutos. Continuar?").format(gb=f"{size / 2**30:.1f}", dest=dst)):
                return
            self.start_decrypt(path, dst)
            return
        self.start_mount(path)

    def busy_ui(self, on, text=""):
        if on:
            self.progress.pack(fill="x", pady=(4, 0))
            self.cancel_btn.pack(anchor="w", pady=4)
            if getattr(self, "next_btn", None):
                self.next_btn.state(["disabled"])
        else:
            self.progress.pack_forget()
            self.cancel_btn.pack_forget()
            if getattr(self, "next_btn", None):
                self.next_btn.state(["!disabled"])
        if text:
            self.result.configure(text=text, fg=self.app.FG)

    def cancel_busy(self):
        self.cancel_flag = True

    def start_decrypt(self, path, dst):
        self.busy, self.cancel_flag = "decifrar", False
        self.busy_ui(True, "… " + t("Criando a cópia decifrada da ISO…"))
        key = self.iso_key

        def run():
            try:
                with iso.Iso(path, key=key) as im:
                    im.decrypt_to(dst, progress=lambda a, b: self.check_q.put(("progress", a, b)),
                                  cancel=lambda: self.cancel_flag)
                self.check_q.put(("decrypted", path, str(dst), None))
            except InterruptedError:
                self.check_q.put(("decrypted", path, None, t("Cancelado. Nada foi gravado.")))
            except Exception as e:
                self.check_q.put(("decrypted", path, None, f"{type(e).__name__}: {e}"))
        self.app.bg(run)

    def on_progress(self, a, b):
        if self.progress.winfo_exists():
            self.progress.configure(value=int(1000 * a / max(1, b)))
            msg = "Instalando o jogo do PKG… {pct}%" if self.busy == "instalar" else "Criando a cópia decifrada da ISO… {pct}%"
            self.result.configure(text="… " + t(msg).format(pct=100 * a // max(1, b)))

    def on_decrypted(self, src, dst, err):
        self.busy = None
        self.busy_ui(False)
        if err or not dst:
            self.set_check(self.ans["game_dir"], False, [(False, t("Não consegui criar a cópia decifrada: {erro}").format(erro=err))], core.ISO_DECRYPT)
            self.checked_dir = None
            return
        self.iso_key, self.key_src = None, ""          # a chave sai da memoria: a copia ja esta aberta
        self.start_mount(dst)

    def start_mount(self, path):
        self.busy = "montar"
        self.busy_ui(True, "… " + t("Montando a ISO no Windows (só leitura)…"))
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)

        def run():
            try:
                root = iso.mount(path)
                self.check_q.put(("mounted", path, root, None if core.is_game_dir(root) else t("a unidade montada não tem o jogo")))
            except Exception as e:
                self.check_q.put(("mounted", path, None, str(e)))
        self.app.bg(run)

    def on_mounted(self, path, root, err):
        self.busy = None
        try:
            self.progress.stop()
            self.progress.configure(mode="determinate")
        except tk.TclError:
            pass
        self.busy_ui(False)
        if err or not root:
            self.set_check(self.ans["game_dir"], False, [(False, t("O Windows não montou a ISO: {erro}").format(erro=err))])
            self.checked_dir = None
            return
        self.ans["game_iso"], self.ans["mount_root"] = path, root
        self.go(1)

    # ------------------------------------------------------------ digital: instalar o PKG numa pasta
    def use_pkg(self, path):
        size = Path(path).stat().st_size
        d = filedialog.askdirectory(title=t("Pasta onde instalar o jogo ({gb} GB)").format(gb=f"{size / 2**30:.1f}"))
        if not d:
            return
        dest = digital.install_target(d)
        try:
            free = shutil.disk_usage(d).free
        except OSError:
            free = 0
        if free < size + (1 << 30):
            messagebox.showwarning(t("Sem espaço"), t("Falta espaço nessa pasta: o jogo precisa de {gb} GB livres.").format(gb=f"{size / 2**30 + 1:.1f}"))
            return
        if dest.exists():
            messagebox.showwarning(t("Pasta ocupada"), t("Já existe {dest}. Escolha essa pasta com o botão Pasta… ou outra pasta.").format(dest=dest))
            return
        if not messagebox.askyesno(t("Instalar o jogo"), t(
                "O launcher vai instalar o jogo do PKG ({gb} GB) em:\n{dest}\n\nO PKG não muda. Leva alguns minutos. Continuar?").format(
                gb=f"{size / 2**30:.1f}", dest=dest)):
            return
        self.start_install(path, d)

    def start_install(self, path, dest_dir):
        self.busy, self.cancel_flag = "instalar", False
        self.busy_ui(True, "… " + t("Instalando o jogo do PKG… {pct}%").format(pct=0))

        def run():
            try:
                out = digital.install_pkg(path, dest_dir, progress=lambda a, b: self.check_q.put(("progress", a, b)),
                                          cancel=lambda: self.cancel_flag)
                self.check_q.put(("installed", path, str(out), None))
            except digital.DigitalError as e:
                self.check_q.put(("installed", path, None, t("Cancelado. Nada foi gravado.") if self.cancel_flag else str(e)))
            except Exception as e:
                self.check_q.put(("installed", path, None, f"{type(e).__name__}: {e}"))
        self.app.bg(run)

    def on_installed(self, src, out, err):
        self.busy = None
        self.busy_ui(False)
        if err or not out:
            self.set_check(self.ans["game_dir"], False, [(False, t("Não consegui instalar o jogo: {erro}").format(erro=err))], digital.INSTALL)
            self.checked_dir = None
            return
        self.ans["game_dir"], self.ans["game_iso"] = out, None
        self.checked_dir = out
        self.go(1)

    # ------------------------------------------------------------ 3 preset
    def step_preset(self, f):
        app = self.app
        self.label(f, t("Marque o que descreve o seu PC. Só liga opções que o launcher já tem; o jogo em si não muda. "
                        "Tudo pode ser mudado depois nas Opções."), muted=True).pack(anchor="w", pady=(0, 6))
        self.preset_vars = {}
        for name in ("fraco", "mediano", "forte", core.PERFIL_PERSONALIZADO):
            card = tk.Frame(f, bg=app.BG2, padx=app.px(14), pady=app.px(7))
            card.pack(fill="x", pady=4)
            v = tk.IntVar(value=1 if self.ans["perfil"] == name else 0)
            self.preset_vars[name] = v
            title = t("Personalizado") if name == core.PERFIL_PERSONALIZADO else t(PRESET_TEXTO[name][0])
            top = tk.Frame(card, bg=app.BG2)
            top.pack(fill="x")
            tk.Checkbutton(top, text=title, variable=v, command=lambda n=name: self.pick_preset(n), bg=app.BG2, fg=app.FG,
                           selectcolor=app.BG, activebackground=app.BG2, activeforeground=app.GOLD_HI,
                           font=("Segoe UI Semibold", 12), highlightthickness=0, bd=0).pack(side="left")
            if name == core.PERFIL_PERSONALIZADO:
                ttk.Button(top, text=t("Escolher as opções…"), command=self.open_custom).pack(side="left", padx=12)
                desc = t("Abre uma janela com as opções de imagem e de carregamento para você escolher uma por uma.")
            else:
                desc = t(PRESET_TEXTO[name][1])
            tk.Label(card, text=desc, bg=app.BG2, fg=app.MUTED, font=("Segoe UI", 10), justify="left", anchor="w",
                     wraplength=app.px(780)).pack(anchor="w", padx=22)
        box = tk.Frame(f, bg=app.BG)                   # resumo em 2 colunas: em 1 so, a ultima linha saia cortada no rodape
        box.pack(anchor="w", pady=(8, 0), fill="x")
        self.summary = tk.Label(box, text="", bg=app.BG, fg=app.FG, justify="left", anchor="w", font=("Segoe UI", 10),
                                wraplength=app.px(800))
        self.summary.grid(row=0, column=0, columnspan=2, sticky="w")
        self.summary_cols = []
        for c in range(2):
            lab = tk.Label(box, text="", bg=app.BG, fg=app.FG, justify="left", anchor="nw", font=("Segoe UI", 10),
                           wraplength=app.px(390))
            lab.grid(row=1, column=c, sticky="nw", padx=(0, app.px(24)))
            self.summary_cols.append(lab)
        self.show_summary()

    def summary_text(self):
        """Todo o resumo do passo 3 (titulo + as 2 colunas), para os testes."""
        return "\n".join(w.cget("text") for w in [self.summary] + self.summary_cols if w.cget("text"))

    def pick_preset(self, name):
        if not self.preset_vars[name].get():           # desmarcou: nenhum preset (o botao Preparar jogo desliga)
            self.ans["perfil"] = None
        else:
            for n, v in self.preset_vars.items():
                if n != name:
                    v.set(0)
            self.ans["perfil"] = name
            if name == core.PERFIL_PERSONALIZADO and self.ans["custom"] is None:
                self.open_custom()
        self.show_summary()

    def show_summary(self):
        name = self.ans["perfil"]
        if getattr(self, "finish_btn", None) is not None and self.finish_btn.winfo_exists():
            self.finish_btn.state(["!disabled"] if name else ["disabled"])
        for lab in self.summary_cols:
            lab.configure(text="")
        if not name:
            self.summary.configure(text=t("Marque um preset para seguir."))
            return
        vals, _st = self.result_vals()
        keys = core.PRESET_KEYS if name != core.PERFIL_PERSONALIZADO else [
            (s, k) for s, k, _l, o, _d, _v in core.SETTINGS if s in CUSTOM_SECTIONS and o]
        lines = []
        for sec, key, label, _o, _d, _v in core.SETTINGS:
            if (sec, key) in keys:
                lines.append(f"• {t(label)}: {core.display_value(sec, key, vals[(sec, key)], t)}")
        self.summary.configure(text=t("Vai ficar assim:"))
        half = (len(lines) + 1) // 2
        self.summary_cols[0].configure(text="\n".join(lines[:half]))
        self.summary_cols[1].configure(text="\n".join(lines[half:]))

    def open_custom(self):
        """Personalizado: janela com as opcoes de imagem e de carregamento (as mesmas das paginas Graficos e Carregamento)."""
        app = self.app
        cur = dict(self.base)
        cur.update(self.ans["custom"] or {})
        w = tk.Toplevel(self)
        core.apply_window_icon(w)
        w.title(t("Personalizado"))
        w.configure(bg=app.BG)
        w.transient(self.winfo_toplevel())
        if hasattr(app, "dark"):
            try:
                app.dark(w)
            except Exception:
                pass
        box = ttk.Frame(w, padding=app.px(16))
        box.pack(fill="both", expand=True)
        vars_ = {}
        r = 0
        for sec, key, label, opts, _d, _v in core.SETTINGS:
            if sec not in CUSTOM_SECTIONS or not opts:
                continue
            if (sec, key) == ("video", "resolucao_interna"):
                opts = [o for o in opts if o == "720p (1x)" or core.RES_SCALE.get(o)]     # 1080p: o exe ainda nao le
                opts = core.visible_opts(sec, key, opts, cur.get((sec, key)))
            ttk.Label(box, text=t(label)).grid(row=r, column=0, sticky="w", padx=(0, 16), pady=3)
            v = tk.StringVar(value=core.display_value(sec, key, cur.get((sec, key), _d), t))
            ttk.Combobox(box, textvariable=v, values=[core.display_value(sec, key, o, t) for o in opts], state="readonly",
                         width=30).grid(row=r, column=1, sticky="w", pady=3)
            vars_[(sec, key)] = v
            r += 1
        btns = ttk.Frame(box)
        btns.grid(row=r, column=0, columnspan=2, sticky="e", pady=(12, 0))

        def ok():
            self.ans["custom"] = {k: core.stored_value(k[0], k[1], v.get(), t) for k, v in vars_.items()}
            self.ans["perfil"] = core.PERFIL_PERSONALIZADO
            for n, v in self.preset_vars.items():
                v.set(1 if n == core.PERFIL_PERSONALIZADO else 0)
            w.destroy()
            self.show_summary()

        def cancel():
            if self.ans["custom"] is None and self.ans["perfil"] == core.PERFIL_PERSONALIZADO:
                self.ans["perfil"] = None
                self.preset_vars[core.PERFIL_PERSONALIZADO].set(0)
            w.destroy()
            self.show_summary()
        ttk.Button(btns, text=t("Cancelar"), command=cancel).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text=t("OK"), style="Gold.TButton", command=ok).pack(side="right")
        w.protocol("WM_DELETE_WINDOW", cancel)
        self.custom_win = w

    # ------------------------------------------------------------ fim
    def answers(self):
        a = dict(self.ans)
        if a.get("fonte") == "digital":
            a["game_iso"] = None
        if a.get("game_iso"):                          # ISO montada: o jogo e a unidade; a ISO fica para montar de novo
            a["game_dir"] = a.get("mount_root") or a["game_dir"]
        return a

    def result_vals(self):
        return core.wizard_apply(self.app.vals, self.app.st, self.answers())

    def save_language(self, code):
        if not core.save_ui_language(code):
            messagebox.showwarning(t("Idioma"), t("Não consegui gravar o idioma em port_settings.ini (arquivo quebrado ou sem "
                                                  "permissão). O launcher abre no idioma escolhido, mas o jogo pode usar outro."))

    def skip(self):
        """Primeira vez: 'Pular por agora' marca o assistente como feito (nao insiste) e guarda so o idioma e a pasta ja
        conferida; refazer: so cancela."""
        app = self.app
        if self.busy:
            self.cancel_flag = True
            return
        if self.first:
            try:
                app.st[core.WIZARD_DONE] = True
                app.st["idioma_launcher"] = self.ans["idioma"]
                if self.ans["game_dir"].strip() and not self.digital() and not iso.is_iso_path(self.ans["game_dir"]):
                    app.st["game_dir"] = self.ans["game_dir"].strip()
                    app.game_var.set(self.ans["game_dir"].strip())
                core.save_state(app.st)
            except (OSError, configparser.Error) as e:
                messagebox.showerror(t("Não consegui salvar"), str(e))
                return
            self.save_language(self.ans["idioma"])
            app.wizard_closed({"state": app.st, "prepare": False, "skipped": True})
            return
        i18n.set_lang(self.lang0)
        app.wizard_closed(None)

    def finish(self):
        """'Preparar jogo': grava tudo e abre a tela classica do Preparar."""
        app = self.app
        vals, st = self.result_vals()
        try:
            for k, var in app.opt_vars.items():
                if vals[k] != self.base.get(k):                # so o que o assistente mudou: edicoes nao salvas de outras paginas ficam
                    var.set(core.display_value(k[0], k[1], vals[k], t))
            app.game_var.set(st.get("game_dir", ""))
            if self.digital() and self.rap is not None:
                digital.save_rap(self.rap)                     # a licenca da pessoa: user/licenca, no PC dela
                self.rap = None
            app.st.update(st)
            if "game_iso" not in st:
                app.st.pop("game_iso", None)
            if app.save_all() is False:                         # T-514: o save_all ja mostrou o erro; o assistente fica aberto
                return
        except (OSError, configparser.Error) as e:
            messagebox.showerror(t("Não consegui salvar"), str(e))
            return
        if st.get("idioma_launcher") != self.lang0 or i18n.lang() != self.lang0:
            self.save_language(st["idioma_launcher"])
        app.wizard_closed({"vals": vals, "state": st, "prepare": True})
