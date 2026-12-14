"""Portable offline backups of the review workspace."""

from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from tempfile import TemporaryDirectory
from typing import BinaryIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile
from zlib import error as DecompressionError


DATABASES = ("library.sqlite3", "workflow.sqlite3")
MANIFEST = "reviewdesk-backup.json"
ORIGINAL = re.compile(r"originals/[0-9a-f]{32}")
MAX_MANIFEST_SIZE = 16 * 1024 * 1024
# Fields present before later metadata, mail, and finalized-review migrations.
CORE_SCHEMA = {
    "library.sqlite3": {"manuscripts": {"id", "title", "status"},
                        "files": {"id", "manuscript_id", "name", "size", "sha256"},
                        "pages": {"file_id", "page", "text"},
                        "annotations": {"id", "manuscript_id", "file_id", "page"}},
    "workflow.sqlite3": {"settings": {"id", "data"},
                         "jobs": {"id", "manuscript_id", "file_id", "state"},
                         "artifacts": {"id", "manuscript_id", "kind", "data"}},
}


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
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def _file_records(database):
    with closing(_open_database(database)) as connection:
        return {f"originals/{file_id}": {"size": size, "sha256": digest}
                for file_id, size, digest in connection.execute("SELECT id, size, sha256 FROM files")}


def _plain_path(path, predicate):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return predicate(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _database_files(data_dir):
    if not all(_plain_path(data_dir / name, stat.S_ISREG) for name in DATABASES):
        raise BackupError("数据目录缺少 ReviewDesk 数据库，请选择包含两个数据库的工作区。")


def _validated_index(data_dir):
    _database_files(data_dir)
    for name, schema in CORE_SCHEMA.items():
        with closing(_open_database(data_dir / name)) as connection:
            _check_database(connection)
            for table, required in schema.items():
                columns = {row[0] for row in connection.execute("""
                    SELECT columns.name FROM sqlite_master, pragma_table_info(sqlite_master.name) AS columns
                    WHERE sqlite_master.type = 'table' AND sqlite_master.name = ?
                """, (table,))}
                if not required <= columns:
                    raise BackupError("这个目录中的数据库不是完整的 ReviewDesk 工作区。")
    originals = _file_records(data_dir / DATABASES[0])
    if any(not ORIGINAL.fullmatch(name) for name in originals):
        raise BackupError("附件索引中的文件名无效。")
    return originals


def _original_path(data_dir, name):
    path = data_dir / name
    if not _plain_path(data_dir / "originals", stat.S_ISDIR) or not _plain_path(path, stat.S_ISREG):
        raise BackupError("工作区的原始附件缺失或不可读取。")
    return path


def validate_workspace(data_dir: Path):
    """Verify a workspace and its indexed originals without creating or migrating it."""
    if not _plain_path(data_dir / "originals", stat.S_ISDIR):
        raise BackupError("数据目录缺少 originals 附件文件夹。")
    originals = _validated_index(data_dir)
    for name, expected in originals.items():
        with _original_path(data_dir, name).open("rb") as source:
            if _hash_copy(source) != expected:
                raise BackupError("附件内容与数据库中的校验值不一致。")
    return len(originals)


def _snapshot_databases(data_dir, target_dir):
    _database_files(data_dir)
    for name in DATABASES:
        with closing(_open_database(data_dir / name)) as source, closing(sqlite3.connect(target_dir / name)) as target:
            source.backup(target)
            # Snapshot files are independent of temporary SQLite WAL and SHM files.
            target.execute("PRAGMA journal_mode = DELETE")
    return _validated_index(target_dir)


def create_backup(data_dir: Path, output: Path):
    """Write an exclusive backup file while the caller holds the workspace lock."""
    with TemporaryDirectory(prefix="reviewdesk-snapshot-") as temporary:
        snapshots = Path(temporary)
        originals = _snapshot_databases(data_dir, snapshots)
        entries = {name: snapshots / name for name in DATABASES}
        entries.update({name: _original_path(data_dir, name) for name in originals})
        stream = output.open("xb")
        try:
            with stream, ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=3) as archive:
                manifest = {}
                for name, path in entries.items():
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


def copy_workspace(data_dir: Path, destination: Path):
    """Copy a stable database snapshot and its indexed originals to an unused destination."""
    with stage_workspace(destination, allow_empty=True) as stage:
        originals = _snapshot_databases(data_dir, stage)
        (stage / "originals").mkdir()
        for name, expected in originals.items():
            with _original_path(data_dir, name).open("rb") as source, (stage / name).open("xb") as target:
                if _hash_copy(source, target) != expected:
                    raise BackupError("附件内容与数据库中的校验值不一致，复制未完成。")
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
    if destination and _validated_index(destination) != originals:
        raise BackupError("备份附件与稿件库索引不一致。")
    return len(originals)


def verify_backup(source: Path):
    try:
        with ZipFile(source) as archive:
            return _read_backup(archive)
    except (BadZipFile, UnicodeError, json.JSONDecodeError, RuntimeError, DecompressionError) as error:
        raise BackupError("无法读取备份文件，文件可能未写完或已损坏。") from error


def _destination_info(data_dir, allow_empty):
    try:
        existing = data_dir.lstat()
    except FileNotFoundError:
        return None
    if not allow_empty or not _plain_path(data_dir, stat.S_ISDIR) or any(data_dir.iterdir()):
        raise BackupError("请选择一个尚不存在的目录或空文件夹，工作区不能覆盖或合并。" if allow_empty else
                          "恢复需要一个尚不存在的数据目录，请使用 --data-dir 指定。")
    return existing


@contextmanager
def stage_workspace(data_dir: Path, *, allow_empty=False):
    existing = _destination_info(data_dir, allow_empty)
    data_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="reviewdesk-workspace-", dir=data_dir.parent) as temporary:
        destination = Path(temporary) / "workspace"
        destination.mkdir()
        yield destination
        current = _destination_info(data_dir, allow_empty)
        if (existing is None) != (current is None) or existing is not None and not os.path.samestat(existing, current):
            raise BackupError("目标文件夹在操作期间发生变化，请重新选择。")
        if existing is not None:
            # On Windows, rename cannot replace even an empty directory.
            data_dir.rmdir()
        try:
            destination.rename(data_dir)
        except OSError:
            if existing is not None and not data_dir.exists():
                data_dir.mkdir(exist_ok=True)
            raise


def restore_backup(source: Path | BinaryIO, data_dir: Path, *, allow_empty=False):
    try:
        with stage_workspace(data_dir, allow_empty=allow_empty) as destination:
            with ZipFile(source) as archive:
                return _read_backup(archive, destination)
    except (BadZipFile, UnicodeError, json.JSONDecodeError, RuntimeError, DecompressionError) as error:
        raise BackupError("无法读取备份文件，文件可能未写完或已损坏。") from error
