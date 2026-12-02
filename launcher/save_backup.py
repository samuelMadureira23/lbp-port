"""T-839: backup conferido do perfil usado pelo JOGAR; não interpreta DATA.BIN."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import uuid

import core
from i18n import t

SAVE_NAME = "BCUS98472_SAVEDATA"
SAVE_SUFFIX = Path("dev_hdd0/home/00000001/savedata") / SAVE_NAME


class SaveError(Exception):
    pass


def _normal_path(path):
    """Rejeita links/junções antes de resolver; não segue destino de terceiros."""
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise SaveError(t("A pasta do save ou do backup contém um link. Use uma pasta normal."))
    return path


def profile_path(root=core.ROOT, env=None):
    """Mesmo cwd de launch_game e mesma substituição de raiz do cellSaveData."""
    cwd = Path(core.saves_dir(root)).absolute()
    value = (os.environ if env is None else env).get("PS3_GAMEDATA_ROOT")
    base = Path(value) if value else Path("gamedata")
    if not base.is_absolute():
        base = cwd / base
    return _normal_path(base / SAVE_SUFFIX)


def inventory(folder, require_data=True):
    folder = _normal_path(folder)
    if not folder.is_dir():
        raise SaveError(t("Ainda não há save neste perfil. Abra e feche o jogo primeiro."))
    files, directories = {}, []
    for entry in sorted(folder.rglob("*")):
        _normal_path(entry)
        relative = entry.relative_to(folder).as_posix()
        if entry.is_dir():
            directories.append(relative)
        elif entry.is_file() and stat.S_ISREG(entry.stat().st_mode):
            digest = hashlib.sha256()
            with entry.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            files[relative] = {"size": entry.stat().st_size, "sha256": digest.hexdigest()}
        else:
            raise SaveError(t("O save contém um arquivo não reconhecido."))
    if require_data and "DATA.BIN" not in files:
        raise SaveError(t("Não encontrei DATA.BIN neste perfil."))
    return {"files": files, "directories": directories}


class Store:
    def __init__(self, profile, backups, running):
        self.profile = _normal_path(profile)
        self.backups = _normal_path(backups)
        self.running = running
        if self.profile.name != SAVE_NAME or self.backups == self.profile or (
                self.profile in self.backups.parents or self.backups in self.profile.parents):
            raise SaveError(t("A pasta de backup precisa ficar separada do save."))

    @classmethod
    def for_play(cls, state, vals, root=core.ROOT, inherited=None):
        additions, _ = core.play_env(state.get("game_dir", ""), vals, root=root,
                                     update_dir=core.update_ready(state, root),
                                     ui_lang=state.get("idioma_launcher", "en"))
        env = core.merged_play_env(additions, inherited)
        cmd, _ = core.play_command(root, state)
        build = Path(cmd[0]).parent if cmd else None
        running = lambda: core.running_games(root) or core.running_games(root, build_dir=build)
        return cls(profile_path(root, env), Path(root) / "user/backups/desbloqueios", running)

    def _closed(self):
        if self.running():
            raise SaveError(t("Feche o jogo antes de alterar ou restaurar o save."))
        _normal_path(self.profile)
        _normal_path(self.backups)

    def backup(self, reason="before-unlock", require_data=True):
        self._closed()
        before = inventory(self.profile, require_data=require_data)
        self.backups.mkdir(parents=True, exist_ok=True)
        name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12]
        stage = Path(tempfile.mkdtemp(prefix=".backup-", dir=self.backups))
        try:
            shutil.copytree(self.profile, stage / "save")
            self._closed()
            if (inventory(self.profile, require_data=require_data) != before
                    or inventory(stage / "save", require_data=require_data) != before):
                raise SaveError(t("O save mudou durante a cópia. Nada foi alterado; tente novamente."))
            manifest = {"format": 1, "profile": str(self.profile), "reason": reason,
                        "created_utc": datetime.now(timezone.utc).isoformat(), "inventory": before}
            with (stage / "manifest.json").open("w", encoding="utf-8") as stream:
                json.dump(manifest, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            self.verify(stage, pending=True)
            target = self.backups / name
            stage.rename(target)
            return target
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def verify(self, backup, pending=False):
        backup = _normal_path(backup)
        if backup.parent != self.backups or (backup.name.startswith(".") and not pending):
            raise SaveError(t("Escolha um backup deste perfil."))
        try:
            _normal_path(backup / "manifest.json")
            manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
            expected = manifest["inventory"]
            if manifest["format"] != 1 or os.path.normcase(manifest["profile"]) != os.path.normcase(str(self.profile)):
                raise ValueError("profile/format")
            # Os nomes do manifesto são dados; nunca viram destinos de cópia.
            for name in [*expected["files"], *expected["directories"]]:
                if (not name or "\\" in name or ":" in name or PurePosixPath(name).is_absolute()
                        or any(p in (".", "..") for p in name.split("/"))):
                    raise ValueError("path")
            if inventory(backup / "save", require_data=False) != expected:
                raise ValueError("digest")
            return manifest
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise SaveError(t("O backup não passou na conferência. O save atual foi preservado.")) from error

    def list(self):
        if not self.backups.exists():
            return []
        found = []
        for path in sorted(self.backups.iterdir(), reverse=True):
            if path.is_dir() and not path.name.startswith("."):
                try:
                    manifest = self.verify(path)
                    if "DATA.BIN" in manifest["inventory"]["files"]:
                        found.append((path, manifest))
                except SaveError:
                    continue
        return found

    def restore(self, backup):
        self._closed()
        manifest = self.verify(backup)
        if "DATA.BIN" not in manifest["inventory"]["files"]:
            raise SaveError(t("Este backup contém apenas arquivos de recuperação; escolha um backup completo."))
        # Permite desfazer a restauração; nunca sacrifica o progresso mais recente.
        previous = self.backup("before-restore", require_data=False) if self.profile.exists() else None
        self.profile.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".restore-", dir=self.profile.parent))
        rollback = stage / "previous"
        cleanup = True
        try:
            shutil.copytree(Path(backup) / "save", stage / "save")
            if inventory(stage / "save") != manifest["inventory"]:
                raise SaveError(t("O backup não passou na conferência. O save atual foi preservado."))
            self._closed()
            if ((previous is not None and inventory(self.profile, require_data=False) != self.verify(previous)["inventory"])
                    or (previous is None and self.profile.exists())):
                raise SaveError(t("O save mudou durante a cópia. Nada foi alterado; tente novamente."))
            cleanup = False
            if previous is not None:
                self.profile.rename(rollback)
            try:
                (stage / "save").rename(self.profile)
                if inventory(self.profile) != manifest["inventory"]:
                    raise SaveError(t("O save restaurado não passou na conferência."))
            except Exception:
                try:
                    if self.profile.exists():
                        self.profile.rename(stage / "rejected")
                    if rollback.exists():
                        rollback.rename(self.profile)
                except OSError as recovery:
                    raise SaveError(t("Não foi possível concluir a recuperação automática. Feche o jogo e restaure este backup conferido: {p}").format(p=previous or backup)) from recovery
                cleanup = True
                raise
            cleanup = True
            return previous
        finally:
            # Uma falha do próprio rollback conserva stage/previous para recuperação.
            if cleanup and stage.exists():
                shutil.rmtree(stage)
