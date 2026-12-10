"""Portable offline backups of the review workspace."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile


DATABASES = ("library.sqlite3", "workflow.sqlite3")
MANIFEST = "reviewdesk-backup.json"
ORIGINAL = re.compile(r"originals/[0-9a-f]{32}")
MAX_MANIFEST_SIZE = 16 * 1024 * 1024


class BackupError(ValueError):
    """The workspace could not be backed up or restored safely."""


def _hash_copy(source, target=None):
    digest = sha256()
    size = 0
    while chunk := source.read(1024 * 1024):
        size += len(chunk)
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    return {"size": size, "sha256": digest.hexdigest()}


def _check_database(connection):
    if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise BackupError("工作区数据库未通过完整性检查。")


def _open_database(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def _file_records(database):
    with closing(_open_database(database)) as connection:
        return {f"originals/{file_id}": {"size": size, "sha256": digest}
                for file_id, size, digest in connection.execute("SELECT id, size, sha256 FROM files")}


def create_backup(data_dir: Path, output: Path):
    """Write an exclusive backup file while the caller holds the workspace lock."""
    if not all((data_dir / name).is_file() for name in DATABASES):
        raise BackupError("数据目录缺少 ReviewDesk 数据库，请检查 --data-dir。")
    with TemporaryDirectory(prefix="reviewdesk-snapshot-") as temporary:
        snapshots = Path(temporary)
        for name in DATABASES:
            with closing(_open_database(data_dir / name)) as source, closing(sqlite3.connect(snapshots / name)) as target:
                source.backup(target)
                _check_database(target)
        originals = _file_records(snapshots / DATABASES[0])
        if any(not ORIGINAL.fullmatch(name) for name in originals):
            raise BackupError("附件索引中的文件名无效。")
        entries = {name: snapshots / name for name in DATABASES}
        entries.update({name: data_dir / name for name in originals})
        stream = output.open("xb")
        try:
            with stream, ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=3) as archive:
                manifest = {}
                for name, path in entries.items():
                    if path.is_symlink() or not path.is_file():
                        raise BackupError("原始附件缺失，备份未完成。")
                    with path.open("rb") as source, archive.open(name, "w", force_zip64=True) as target:
                        manifest[name] = _hash_copy(source, target)
                    if name in originals and manifest[name] != originals[name]:
                        raise BackupError("附件内容与数据库校验值不一致，备份未完成。")
                payload = json.dumps({"format": 1, "files": manifest}, ensure_ascii=False).encode()
                if len(payload) > MAX_MANIFEST_SIZE:
                    raise BackupError("备份清单超过大小上限。")
                archive.writestr(MANIFEST, payload)
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    return len(originals)


def _read_backup(archive, destination=None):
    members = archive.infolist()
    names = {member.filename for member in members}
    if (len(names) != len(members) or MANIFEST not in names or not set(DATABASES) <= names
            or any(name not in DATABASES and name != MANIFEST and not ORIGINAL.fullmatch(name) for name in names)):
        raise BackupError("备份含缺失、重复或未知文件。")
    if archive.getinfo(MANIFEST).file_size > MAX_MANIFEST_SIZE:
        raise BackupError("备份清单超过大小上限。")
    origin = json.loads(archive.read(MANIFEST))
    manifest = origin.get("files") if isinstance(origin, dict) and origin.get("format") == 1 else None
    if not isinstance(manifest, dict) or set(manifest) != names - {MANIFEST}:
        raise BackupError("备份清单不完整或版本无法识别。")
    if destination:
        total = sum(member.file_size for member in members)
        if total > shutil.disk_usage(destination).free:
            raise BackupError("恢复目标磁盘空间不足。")
        (destination / "originals").mkdir()
    for name, expected in manifest.items():
        if not isinstance(expected, dict) or archive.getinfo(name).file_size != expected.get("size"):
            raise BackupError("备份文件大小校验失败。")
        with archive.open(name) as source:
            if destination:
                with (destination / name).open("xb") as target:
                    actual = _hash_copy(source, target)
            else:
                actual = _hash_copy(source)
        if actual != expected:
            raise BackupError("备份文件校验值不一致。")
    originals = {name: info for name, info in manifest.items() if name not in DATABASES}
    if destination:
        for name in DATABASES:
            with closing(_open_database(destination / name)) as connection:
                _check_database(connection)
        if _file_records(destination / DATABASES[0]) != originals:
            raise BackupError("备份附件与稿件库索引不一致。")
    return len(originals)


def verify_backup(source: Path):
    try:
        with ZipFile(source) as archive:
            return _read_backup(archive)
    except (BadZipFile, UnicodeError, json.JSONDecodeError) as error:
        raise BackupError("无法读取备份文件，文件可能未写完或已损坏。") from error


def restore_backup(source: Path, data_dir: Path):
    if data_dir.exists():
        raise BackupError("恢复需要一个尚不存在的数据目录，请使用 --data-dir 指定。")
    data_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        with TemporaryDirectory(prefix="reviewdesk-restore-", dir=data_dir.parent) as temporary:
            destination = Path(temporary) / "workspace"
            destination.mkdir()
            with ZipFile(source) as archive:
                count = _read_backup(archive, destination)
            if data_dir.exists():
                raise BackupError("恢复目标已存在，请选择新的数据目录。")
            destination.rename(data_dir)
        return count
    except (BadZipFile, UnicodeError, json.JSONDecodeError) as error:
        raise BackupError("无法读取备份文件，文件可能未写完或已损坏。") from error
