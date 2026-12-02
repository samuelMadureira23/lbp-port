"""T-575: tempo de cada parte do PREPARAR O JOGO, gravado em user\\logs\\preparo_tempos.txt.

Cada linha sai na hora em que a parte acaba (um preparo interrompido ainda deixa o que mediu). Formato:

    === Preparar 2026-11-08 21:40:00 ===
    21:40:03  etapa update                               125.4 s  ok
    21:41:10    update: baixar EP9000-...                 60.2 s
    ...
    21:55:00  total                                      900.0 s  ok

As partes em paralelo (programas, shaders) gravam do mesmo jeito; a escrita e protegida por uma trava.
Nada aqui pode parar o preparo: erro de disco vira silencio.
"""
from __future__ import annotations

import datetime
import threading
import time
from pathlib import Path

ARQUIVO = "preparo_tempos.txt"


class Tempos:
    def __init__(self, path, clock=time.monotonic, now=datetime.datetime.now):
        self.path = Path(path)
        self.clock, self.now = clock, now
        self._lock = threading.Lock()
        self._abertas: dict[str, float] = {}
        self._t0 = None

    # --- escrita
    def _grava(self, texto):
        with self._lock:
            try:
                import core                                    # T-921 (tarde: o core nao importa este modulo)
                core.guard_real_user_write(self.path)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(texto + "\n")
            except OSError:
                pass

    def _linha(self, nome, segundos, extra="", nivel=0):
        nome = "  " * nivel + nome
        linha = f"{self.now():%H:%M:%S}  {nome:<42} {segundos:8.1f} s"
        if extra:
            linha += "  " + extra
        self._grava(linha.rstrip())

    # --- preparo inteiro
    def comeco(self, titulo="Preparar"):
        self._t0 = self.clock()
        self._abertas.clear()
        self._grava(f"=== {titulo} {self.now():%Y-%m-%d %H:%M:%S} ===")

    def fim(self, ok=True, extra=""):
        if self._t0 is None:
            return
        self._linha("total", self.clock() - self._t0, ("ok" if ok else "parou") + (f"  {extra}" if extra else ""))
        self._t0 = None

    # --- partes
    def abre(self, nome):
        self._abertas[nome] = self.clock()

    def fecha(self, nome, ok=True, extra="", nivel=0):
        t0 = self._abertas.pop(nome, None)
        if t0 is None:
            return None
        s = self.clock() - t0
        self._linha(nome, s, (("ok" if ok else "parou") if ok is not None else "") + (f"  {extra}" if extra else ""), nivel)
        return s

    def marca(self, nome, segundos, extra="", nivel=0):
        """Uma duracao ja medida por quem chamou (ex.: a thread dos shaders)."""
        self._linha(nome, segundos, extra, nivel)

    def sequencia(self, grupo, nivel=1):
        return Sequencia(self, grupo, nivel)


class Sequencia:
    """Partes em fila dentro de um grupo: passa('baixar') fecha a anterior e abre a nova. em=<clock> poe a divisa num
    instante ja passado (ex.: o ultimo progresso do download, para separar o download da conferencia do SHA-1)."""

    def __init__(self, tempos: Tempos, grupo: str, nivel=1):
        self.t, self.grupo, self.nivel = tempos, grupo, nivel
        self.atual = None
        self.desde = None

    def passa(self, nome, em=None, extra_anterior=""):
        agora = self.t.clock()
        corte = agora if em is None else min(em, agora)
        if self.desde is not None:
            corte = max(corte, self.desde)                  # a divisa nunca volta antes do comeco da parte atual
        if self.atual is not None:
            self.t.marca(f"{self.grupo}: {self.atual}", corte - self.desde, extra_anterior, self.nivel)
        self.atual, self.desde = nome, corte

    def fecha(self, extra=""):
        if self.atual is not None:
            self.t.marca(f"{self.grupo}: {self.atual}", self.t.clock() - self.desde, extra, self.nivel)
        self.atual = self.desde = None
