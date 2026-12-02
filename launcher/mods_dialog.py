"""Janela de mods no tema do launcher; I/O demorado fica fora da thread do Tk."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import zipfile

import identidade
from i18n import t
from mods_manager import AlreadyInstalled, ModError

NOTICE = "Estamos trabalhando na criação e instalação de mods. Aguarde novidades!"
# T-936 (revisao T-933 L32): enquanto for True, o botao do Inicio diz 'Mods (em breve)' e abre so o aviso acima (a janela
# inteira, com a tabela e os botoes apagados, dava a entender que ja funcionava). Quando os mods abrirem, False.
UNDER_CONSTRUCTION = True


class ModSwitch(tk.Canvas):
    """Chavinha por mod; desenhada no próprio Tk, com mouse, Tab e Espaço."""
    def __init__(self, parent, scale, command):
        super().__init__(parent, highlightthickness=0, bd=0, takefocus=True)
        self.S, self.command = scale, command
        self.on, self.enabled, self.selected = False, True, False
        self.bind("<Button-1>", lambda _e: self.invoke())
        self.bind("<space>", lambda _e: self.invoke())
        self.bind("<Return>", lambda _e: self.invoke())
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<FocusIn>", lambda _e: self.draw())
        self.bind("<FocusOut>", lambda _e: self.draw())

    def invoke(self):
        if self.enabled:
            self.focus_set()
            self.command()

    def update_state(self, on, enabled, selected):
        self.on, self.enabled, self.selected = on, enabled, selected
        self.configure(cursor="hand2" if enabled else "arrow", takefocus=enabled)
        self.draw()

    def draw(self):
        self.delete("all")
        bg = identidade.FELTRO_HI if self.selected else identidade.K("#05143a")
        self.configure(bg=bg)
        x, h, w = self.S(9), self.S(20), self.S(40)
        y = max(self.S(3), (self.winfo_height() - h) // 2)
        color = ("#278457" if self.on else "#4d565e") if self.enabled else "#354552"
        self.create_oval(x, y, x + h, y + h, fill=color, outline=color)
        self.create_rectangle(x + h // 2, y, x + w - h // 2, y + h, fill=color, outline=color)
        self.create_oval(x + w - h, y, x + w, y + h, fill=color, outline=color)
        cx = x + w - h // 2 if self.on else x + h // 2
        radius = self.S(7)
        thumb = "#f2f6f4" if self.enabled else "#82929d"
        self.create_oval(cx - radius, y + h // 2 - radius, cx + radius, y + h // 2 + radius,
                         fill=thumb, outline=thumb)
        self.create_text(x + w + self.S(9), y + h // 2, anchor="w", text=t("Ligado") if self.on else t("Desligado"),
                         fill="#ffffff" if self.enabled else "#82929d", font=("Segoe UI", 10))
        if self.focus_get() == self:
            self.create_rectangle(1, 1, max(2, self.winfo_width() - 2), max(2, self.winfo_height() - 2),
                                  outline=identidade.K("#8bbcff"), dash=(2, 2))


class ModsDialog(tk.Toplevel):
    def __init__(self, parent, manager, scale=lambda n: n):
        super().__init__(parent)
        self.manager, self.S = manager, scale
        self.busy = False
        self.was_running = False
        self.results = queue.Queue()
        self.rows = {}
        self.switches = {}
        self.title(t("Mods"))
        self.configure(bg=parent.BG)
        self.transient(parent)
        self.geometry(f"{scale(790)}x{scale(530)}")
        self.minsize(scale(640), scale(440))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())
        box = ttk.Frame(self, padding=scale(20))
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=t("Mods"), foreground=parent.GOLD, font=(identidade.F_TITULO, 20)).pack(anchor="w")
        ttk.Label(box, text=t(NOTICE), style="Muted.TLabel", wraplength=scale(730)).pack(anchor="w", pady=(4, 12))
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(0, 12))
        self.install_folder = ttk.Button(bar, text=t("Instalar pasta..."), command=self.choose_folder)
        self.install_zip = ttk.Button(bar, text=t("Instalar .zip..."), command=self.choose_zip)
        self.install_folder.pack(side="left")
        self.install_zip.pack(side="left", padx=6)
        self.refresh_button = ttk.Button(bar, text=t("Atualizar lista"), command=self.refresh)
        self.refresh_button.pack(side="right")
        ttk.Label(box, text=t("Prioridade: o primeiro mod ligado ganha quando há arquivos repetidos."),
                  style="Muted.TLabel", wraplength=scale(730)).pack(anchor="w", pady=(0, 8))
        table = ttk.Frame(box)
        table.pack(fill="both", expand=True)
        style = ttk.Style(self)
        style.configure("Mods.Treeview", background=parent.BG, fieldbackground=parent.BG, foreground=parent.FG,
                        rowheight=scale(32), font=("Segoe UI", 10), borderwidth=0)
        style.configure("Mods.Treeview.Heading", background=parent.CHIP_BG, foreground=getattr(parent, "CHIP_FG", parent.FG),
                        font=("Segoe UI Semibold", 10))
        style.map("Mods.Treeview", background=[("selected", identidade.FELTRO_HI)], foreground=[("selected", "white")])
        self.tree = ttk.Treeview(table, columns=("on", "name", "folder"), show="headings", selectmode="browse",
                                 style="Mods.Treeview", height=6)
        for col, label, width in (("on", "Estado", 160), ("name", "Nome", 265), ("folder", "Pasta", 190)):
            self.tree.heading(col, text=t(label))
            self.tree.column(col, width=scale(width), minwidth=scale(65), stretch=col != "on")
        self.tree.pack(side="left", fill="both", expand=True)
        self.scroll = ttk.Scrollbar(table, orient="vertical", command=self.scroll_tree)
        self.scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=self.scrolled)
        self.tree.bind("<Configure>", lambda _e: self.after_idle(self.position_switches))
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.controls())
        self.tree.bind("<space>", lambda _e: self.toggle())
        self.empty = ttk.Label(table, text=t("Nenhum mod instalado"), style="Muted.TLabel")
        actions = ttk.Frame(box)
        actions.pack(fill="x", pady=(12, 8))
        self.up = ttk.Button(actions, text=t("Subir"), command=lambda: self.move(-1))
        self.down = ttk.Button(actions, text=t("Descer"), command=lambda: self.move(1))
        self.remove_button = ttk.Button(actions, text=t("Remover..."), command=self.remove)
        for button in (self.up, self.down):
            button.pack(side="left", padx=(0, 6))
        self.original_button = ttk.Button(actions, text=t("Voltar ao original"), command=self.disable_all)
        self.original_button.pack(side="left", padx=(6, 0))
        self.remove_button.pack(side="right")
        self.status = ttk.Label(box, text="", wraplength=scale(730), justify="left", style="Muted.TLabel")
        self.status.pack(fill="x", pady=(4, 6))
        ttk.Button(box, text=t("Fechar"), command=self.close).pack(anchor="e")
        self.refresh()
        self.timer = self.after(600, self.poll_running)
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def selected(self):
        ids = self.tree.selection()
        return self.rows.get(ids[0]) if ids else None

    def scroll_tree(self, *args):
        self.tree.yview(*args)
        self.position_switches()

    def scrolled(self, first, last):
        self.scroll.set(first, last)
        self.after_idle(self.position_switches)

    def position_switches(self):
        for iid, switch in self.switches.items():
            bbox = self.tree.bbox(iid, "on")
            if bbox:
                x, y, width, height = bbox
                switch.place(x=x + 1, y=y + 1, width=width - 2, height=height - 2)
            else:
                switch.place_forget()

    def toggle_row(self, iid):
        self.tree.selection_set(iid)
        self.toggle()

    def refresh(self, selected=None):
        if self.busy:
            return
        selected = selected or (self.selected() or {}).get("id")
        for switch in self.switches.values():
            switch.destroy()
        self.switches = {}
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        try:
            rows = self.manager.list() if self.manager else []
            for i, row in enumerate(rows):
                iid = str(i)
                title = row["name"] + (" · " + t("Automático") if row["generated"] else "")
                state = "● " + t("Ligado") if row["enabled"] else "○ " + t("Desligado")
                self.tree.insert("", "end", iid=iid, values=(state, title, row["id"]))
                self.rows[iid] = row
                self.switches[iid] = ModSwitch(self.tree, self.S, lambda iid=iid: self.toggle_row(iid))
                if row["id"] == selected:
                    self.tree.selection_set(iid)
                    self.tree.see(iid)
            if rows:
                self.empty.place_forget()
            else:
                self.empty.place(relx=0.5, rely=0.5, anchor="center")
        except (OSError, ValueError) as error:
            self.status.configure(text=str(error))
        self.controls()
        self.after_idle(self.position_switches)

    def controls(self):
        running = bool(self.manager and self.manager.running())
        available = bool(self.manager and not self.busy and not running)
        row = self.selected()
        manual = bool(available and row and not row["generated"])
        for widget in (self.install_folder, self.install_zip):
            widget.configure(state="normal" if available else "disabled")
        self.remove_button.configure(state="normal" if manual else "disabled")
        for iid, switch in self.switches.items():
            item = self.rows[iid]
            switch.update_state(item["enabled"], available and not item["generated"], iid in self.tree.selection())
        self.original_button.configure(state="normal" if available and any(r["enabled"] for r in self.rows.values()) else "disabled")
        enabled = [r["id"] for r in self.rows.values() if r["enabled"] and not r["generated"]]
        idx = enabled.index(row["id"]) if row and row["id"] in enabled else -1
        self.up.configure(state="normal" if manual and idx > 0 else "disabled")
        self.down.configure(state="normal" if manual and 0 <= idx < len(enabled) - 1 else "disabled")
        self.refresh_button.configure(state="disabled" if self.busy else "normal")
        if not self.manager:
            self.status.configure(text=t("Prepare o jogo para instalar mods."))
        elif running and not self.busy:
            self.status.configure(text=t("Feche o jogo antes de alterar os mods."))
        elif row and row["generated"] and not self.busy:
            self.status.configure(text=t("Este mod é gerado automaticamente ao juntar os personagens extras."))
        elif self.was_running and not running and not self.busy:
            self.status.configure(text="")
        self.was_running = running

    def poll_running(self):
        self.controls()
        self.timer = self.after(600, self.poll_running)

    def toggle(self):
        row = self.selected()
        if row and not row["generated"]:
            self.run(lambda: self.manager.toggle(row["id"]))

    def move(self, direction):
        row = self.selected()
        if row and not row["generated"]:
            self.run(lambda: self.manager.move(row["id"], direction))

    def disable_all(self):
        self.run(self.manager.disable_all)

    def remove(self):
        row = self.selected()
        if self.busy or not row or row["generated"]:
            return
        if self.master.confirm(t("Remover mod"), t("Enviar '{nome}' para a Lixeira?").format(nome=row["name"]),
                               t("Enviar para a Lixeira"), t("Cancelar")):
            self.run(lambda: self.manager.remove(row["id"]))

    def choose_folder(self):
        source = filedialog.askdirectory(parent=self, title=t("Escolha a pasta do mod"))
        if source:
            self.install(source)

    def choose_zip(self):
        source = filedialog.askopenfilename(parent=self, title=t("Escolha o arquivo .zip do mod"),
                                           filetypes=[("ZIP", "*.zip")])
        if source:
            self.install(source)

    def install(self, source, replace=False):
        self.run(lambda: self.manager.install(source, replace), source=source)

    def run(self, action, source=None):
        if self.busy or not self.manager:
            return
        try:
            self.manager.writable()
        except (ModError, OSError) as error:
            self.status.configure(text=str(error))
            return
        selected = (self.selected() or {}).get("id")
        self.busy = True
        self.status.configure(text=t("Atualizando mods..."))
        self.controls()

        def work():
            try:
                self.results.put((action(), None))
            except Exception as error:
                self.results.put((None, error))

        def poll():
            try:
                warning, error = self.results.get_nowait()
            except queue.Empty:
                self.after(50, poll)
                return
            self.busy = False
            self.refresh(selected)
            if isinstance(error, AlreadyInstalled):
                if self.master.confirm(t("Substituir mod"),
                                       t("'{nome}' já está instalado. Enviar a cópia anterior para a Lixeira e instalar esta?").format(nome=error.name),
                                       t("Substituir"), t("Cancelar")):
                    self.install(source, replace=True)
                else:
                    self.status.configure(text=t("Instalação cancelada."))
            elif error:
                text = t("O arquivo .zip está danificado ou não é compatível.") if isinstance(error, zipfile.BadZipFile) else str(error)
                self.status.configure(text=text)
                messagebox.showerror(t("Mods"), text, parent=self)
            else:
                self.status.configure(text=warning or t("Mods atualizados."))

        threading.Thread(target=work, daemon=True).start()
        self.after(50, poll)

    def close(self):
        if not self.busy:
            self.after_cancel(self.timer)
            self.destroy()
