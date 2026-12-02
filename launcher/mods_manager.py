"""Gerenciador local de mods do launcher (T-848), sem abrir o jogo ou executar código do mod."""
from __future__ import annotations

import ctypes
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys
import tempfile
import zipfile
import uuid

import core
from i18n import t

GENERATED = "juntos_vagas"
RESOURCE_ROOTS = {"characters", "levels", "ui", "sound", "global", "effects", "shaders", "movies", "music"}
RECYCLE_FLAGS = 0x00080000 | 0x00100000 | 0x00000400  # RECYCLEONDELETE | EARLYFAILURE | NOERRORUI
_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def key(name):
    return name.translate(_LOWER)


class ModError(Exception):
    pass


class AlreadyInstalled(ModError):
    def __init__(self, name):
        self.name = name
        super().__init__(name)


def _safe_part(name):
    if (not name or name in (".", "..") or name[-1:] in (".", " ")
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name)
            or re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", name)):
        raise ModError(t("Caminho inválido no mod."))


def _mod_name(name):
    _safe_part(name)
    if name.startswith((".", "_", "-", "#")) or name != name.strip() or key(name) == GENERATED:
        raise ModError(t("Nome de pasta reservado. Escolha outro nome para o mod."))
    return name


def _link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


class Order:
    """Edita só entradas de mods; mantém comentários, entradas desconhecidas, BOM e finais de linha."""
    def __init__(self, folder):
        self.path = Path(folder) / "ordem.txt"
        raw = self.path.read_bytes() if self.path.exists() else b""
        self.bom = raw.startswith(b"\xef\xbb\xbf")
        self.lines = raw.removeprefix(b"\xef\xbb\xbf").decode("utf-8", "surrogateescape").splitlines(keepends=True)
        self.nl = "\r\n" if b"\r\n" in raw else "\n"

    @staticmethod
    def entry(line):
        s = line.strip(" \t\r\n\ufeff")
        if not s or s.startswith("#"):
            return None
        return key(s[1:].strip() if s.startswith("-") else s), s.startswith("-")

    def _append(self, line):
        if self.lines and not self.lines[-1].endswith(("\n", "\r")):
            self.lines[-1] += self.nl
        self.lines.append(line + self.nl)

    def enabled(self, name, on):
        found = False
        for i, line in enumerate(self.lines):
            entry = self.entry(line)
            if entry and entry[0] == key(name):
                indent = line[:len(line) - len(line.lstrip(" \t"))]
                ending = line[len(line.rstrip(" \t\r\n")):]
                self.lines[i] = indent + ("" if on else "-") + name + ending
                found = True
        if not found:
            self._append(("" if on else "-") + name)

    def reorder(self, names):
        pending = iter(names)
        known = {key(n) for n in names}
        result = []
        for line in self.lines:
            entry = self.entry(line)
            if entry and not entry[1] and entry[0] in known:
                name = next(pending, None)
                if name is not None:
                    indent = line[:len(line) - len(line.lstrip(" \t"))]
                    ending = line[len(line.rstrip(" \t\r\n")):]
                    result.append(indent + name + ending)
            else:
                result.append(line)
        self.lines = result
        for name in pending:
            self._append(name)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        raw = (b"\xef\xbb\xbf" if self.bom else b"") + "".join(self.lines).encode("utf-8", "surrogateescape")
        fd, temporary = tempfile.mkstemp(prefix=".ordem-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def recycle(path):
    """IFileOperation: exige Lixeira (FOFX_RECYCLEONDELETE), sem alternativa de apagar definitivamente."""
    if os.name != "nt":
        raise ModError(t("A Lixeira do Windows não está disponível."))
    from ctypes import wintypes as W

    def guid(value):
        return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(value).bytes_le)

    def call(obj, index, args, *values):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        function = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *args)(table[index])
        return function(obj, *values)

    def check(hr):
        if hr < 0:
            raise ModError(t("Não foi possível enviar o mod para a Lixeira.") + f" (0x{hr & 0xffffffff:08X})")

    ole = ctypes.OleDLL("ole32")
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, W.DWORD]
    # OleDLL já levanta OSError se a inicialização COM falhar. O chamador exibe o erro.
    ole.CoInitializeEx(None, 2)
    operation, item = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        ole.CoCreateInstance(guid("3ad05575-8857-4850-9277-11b85bdb8e09"), None, 1,
                             guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8"), ctypes.byref(operation))
        check(call(operation, 5, [W.DWORD], RECYCLE_FLAGS))
        shell = ctypes.OleDLL("shell32")
        shell.SHCreateItemFromParsingName.argtypes = [W.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        shell.SHCreateItemFromParsingName(str(Path(path).resolve()), None,
                                         guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), ctypes.byref(item))
        check(call(operation, 18, [ctypes.c_void_p, ctypes.c_void_p], item, None))
        check(call(operation, 21, []))
        aborted = W.BOOL()
        check(call(operation, 22, [ctypes.POINTER(W.BOOL)], ctypes.byref(aborted)))
        if aborted.value or Path(path).exists():
            raise ModError(t("Não foi possível enviar o mod para a Lixeira."))
    finally:
        if item:
            call(item, 2, [])
        if operation:
            call(operation, 2, [])
        ole.CoUninitialize()


class Manager:
    def __init__(self, build, root=core.ROOT, running=None, recycler=recycle, joiner=None):
        self.root, self.build = Path(root), Path(build).resolve()
        self.folder = self.build / "mods"
        self.running = running or (lambda: core.running_games(self.root, build_dir=self.build))
        self.recycler, self.joiner = recycler, joiner

    @classmethod
    def for_play(cls, state=None, root=core.ROOT):
        cmd, _build = core.play_command(root, state)
        if not cmd:
            raise ModError(t("Prepare o jogo para instalar mods."))
        return cls(Path(cmd[0]).parent, root)

    def writable(self):
        if self.running():
            raise ModError(t("Feche o jogo antes de alterar os mods."))
        # Não seguir atalhos/junções em uma área em que fazemos mudanças.
        if self.folder.exists() and _link(self.folder):
            raise ModError(t("A pasta de mods contém um link. Use uma pasta normal."))

    def list(self):
        if not self.folder.is_dir():
            return []
        names = sorted((p.name for p in self.folder.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))), key=key)
        by_key = {key(n): n for n in names}
        order, disabled = [], set()
        for line in Order(self.folder).lines:
            entry = Order.entry(line)
            if entry:
                name, off = entry
                if off:
                    disabled.add(name)
                elif name in by_key and by_key[name] not in order:
                    order.append(by_key[name])
        order += [n for n in names if n not in order]
        rows = []
        for name in order:
            title = name
            try:
                metadata = json.loads((self.folder / name / "mod.json").read_text(encoding="utf-8-sig"))
                if isinstance(metadata, dict):
                    title = metadata.get("nome") or metadata.get("name") or name
            except (OSError, ValueError):
                pass
            rows.append(dict(id=name, name=str(title), enabled=key(name) not in disabled, generated=key(name) == GENERATED))
        return [r for r in rows if r["enabled"]] + [r for r in rows if not r["enabled"]]

    def _target(self, name):
        if name not in {r["id"] for r in self.list()}:
            raise ModError(t("O mod não foi encontrado. Atualize a lista."))
        path = self.folder / name
        if _link(path):
            raise ModError(t("A pasta de mods contém um link. Use uma pasta normal."))
        return path

    def toggle(self, name):
        self.writable()
        self._target(name)
        row = next(r for r in self.list() if r["id"] == name)
        order = Order(self.folder)
        order.enabled(name, not row["enabled"])
        order.save()
        return self.rebuild()

    def disable_all(self):
        """Volta aos arquivos originais: desliga inclusive a junção gerada, preservando todas as pastas."""
        self.writable()
        order = Order(self.folder)
        for row in self.list():
            order.enabled(row["id"], False)
        if self.folder.exists():
            order.save()
        return self.rebuild()

    def move(self, name, direction):
        self.writable()
        self._target(name)
        names = [r["id"] for r in self.list() if r["enabled"] and not r["generated"]]
        if name not in names:
            return ""
        i = names.index(name)
        j = i + direction
        if 0 <= j < len(names):
            names[i], names[j] = names[j], names[i]
            order = Order(self.folder)
            order.reorder(names)
            order.save()
            return self.rebuild()
        return ""

    def remove(self, name):
        self.writable()
        path = self._target(name)
        self.recycler(path)
        # Uma reinstalação respeita a escolha anterior; a entrada e os comentários ficam intactos.
        return self.rebuild()

    def install(self, source, replace=False):
        self.writable()
        source = Path(source).absolute()
        if source.exists() and _link(source):
            raise ModError(t("O mod contém um link. Use arquivos e pastas normais."))
        source = source.resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".instalar-", dir=self.folder) as tmp:
            stage = Path(tmp) / "mod"
            if source.is_dir():
                name = _mod_name(source.name)
                if source == self.folder or source in self.folder.parents or self.folder in source.parents:
                    raise ModError(t("Escolha uma pasta de mod fora da instalação do jogo."))
                if _link(source):
                    raise ModError(t("O mod contém um link. Use arquivos e pastas normais."))
                for parent, dirs, files in os.walk(source, followlinks=False):
                    for part in dirs + files:
                        _safe_part(part)
                        if _link(Path(parent) / part):
                            raise ModError(t("O mod contém um link. Use arquivos e pastas normais."))
                shutil.copytree(source, stage)
            else:
                if source.suffix.lower() != ".zip":
                    raise ModError(t("Escolha uma pasta ou um arquivo .zip."))
                with zipfile.ZipFile(source) as archive:
                    entries = []
                    seen = set()
                    for info in archive.infolist():
                        raw = info.filename.replace("\\", "/")
                        parts = raw.rstrip("/").split("/")
                        if PureWindowsPath(raw).is_absolute() or PureWindowsPath(raw).drive or raw.startswith("/"):
                            raise ModError(t("Caminho inválido no mod."))
                        for part in parts:
                            _safe_part(part)
                        if stat.S_ISLNK(info.external_attr >> 16):
                            raise ModError(t("O mod contém um link. Use arquivos e pastas normais."))
                        norm = key("/".join(parts))
                        if norm in seen:
                            raise ModError(t("O arquivo .zip contém caminhos repetidos."))
                        seen.add(norm)
                        entries.append((info, parts))
                    if not entries:
                        raise ModError(t("O arquivo .zip está vazio."))
                    # ZIP com uma pasta externa OU conteúdo direto do mod (mod.json/assets na raiz).
                    roots = {p[0] for _i, p in entries}
                    wrapped = (len(roots) == 1 and key(next(iter(roots))) not in RESOURCE_ROOTS
                               and all(len(p) > 1 or i.is_dir() for i, p in entries))
                    name = _mod_name(next(iter(roots)) if wrapped else source.stem)
                    stage.mkdir()
                    for info, parts in entries:
                        parts = parts[1:] if wrapped else parts
                        if not parts:
                            continue
                        dest = stage.joinpath(*parts)
                        if info.is_dir():
                            dest.mkdir(parents=True, exist_ok=True)
                        else:
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            with archive.open(info) as src, dest.open("xb") as dst:
                                shutil.copyfileobj(src, dst)
            self.writable()                 # conferir de novo depois de uma cópia grande
            existing = next((r["id"] for r in self.list() if key(r["id"]) == key(name)), None)
            if existing and not replace:
                raise AlreadyInstalled(existing)
            destination = self.folder / (existing or name)
            if destination.exists():
                self._target(existing or name)
                self.recycler(destination)
            stage.rename(destination)
        return self.rebuild()

    def rebuild(self):
        """Ferramenta é do projeto, nunca do conteúdo de um mod. Na release ela pode não existir."""
        script = self.root / "tools" / "mods" / "juntar_mods.py"
        if self.joiner is not None:
            result = self.joiner(self.folder)
        elif script.is_file():
            spec = importlib.util.spec_from_file_location("_launcher_juntar_mods", script)
            module = importlib.util.module_from_spec(spec)
            old_path = sys.path[:]
            try:
                sys.path.insert(0, str(script.parent))
                spec.loader.exec_module(module)
                result = module.refazer(self.folder, log=lambda _s: None)
            except Exception as error:
                return t("Os mods foram alterados, mas não foi possível juntar os personagens extras.") + f"\n{error}"
            finally:
                sys.path[:] = old_path
        else:
            rows = self.list()
            extras = sum((self.folder / r["id"] / "vaga.json").is_file() or
                         (self.folder / r["id"] / "global/_ps3/player_list.bcsv").is_file()
                         for r in rows if r["enabled"] and not r["generated"])
            if extras >= 2 or any(r["generated"] for r in rows):
                return t("A ferramenta de junção não está neste pacote. Use o Mod Studio para juntar os personagens extras antes de jogar.")
            return ""
        if result and result.get("erro"):
            return t("Os mods foram alterados, mas não foi possível juntar os personagens extras.") + "\n" + result["erro"]
        return "\n".join(result.get("avisos", [])) if result else ""
