import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from threading import Lock
from datetime import datetime,timezone
from pathlib import Path

from app.core.config import get_settings

SECRET_PATTERN=re.compile(r"(sk-[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._-]+|api[_-]?key\s*[=:]\s*\S+)",re.IGNORECASE)
MAX_BACKUP_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_BACKUP_DATABASE_BYTES = 2 * 1024 * 1024 * 1024
_restore_lock = Lock()


def _db_path()->Path:return get_settings().data_dir/"yantu.db"


def create_backup()->Path:
    settings=get_settings();backup_dir=settings.data_dir/"backups";backup_dir.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S");target=backup_dir/f"yantu-backup-{stamp}.zip"
    with tempfile.TemporaryDirectory(prefix="yantu-backup-") as tmp:
        snapshot=Path(tmp)/"yantu.db";source=sqlite3.connect(_db_path());destination=sqlite3.connect(snapshot)
        try:source.backup(destination)
        finally:destination.close();source.close()
        manifest={"format":"yantu-backup-v1","created_at":datetime.now(timezone.utc).isoformat(),"database":"yantu.db","secrets_included":False}
        (Path(tmp)/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
        with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot,"yantu.db");archive.write(Path(tmp)/"manifest.json","manifest.json")
    return target


def restore_backup(path:Path)->dict[str,str]:
    if not _restore_lock.acquire(blocking=False):
        raise ValueError("已有数据恢复任务正在执行")
    try:
        return _restore_backup_locked(path)
    finally:
        _restore_lock.release()


def _restore_backup_locked(path: Path) -> dict[str, str]:
    settings = get_settings()
    backup_root = (settings.data_dir / "backups").resolve()
    resolved = path.resolve()
    if not resolved.is_relative_to(backup_root):raise ValueError("只能恢复研途智航备份目录中的文件")
    if not resolved.is_file():raise ValueError("备份文件不存在")
    if resolved.stat().st_size > MAX_BACKUP_ARCHIVE_BYTES:raise ValueError("备份文件超过大小限制")
    with zipfile.ZipFile(resolved) as archive:
        names=set(archive.namelist())
        if {"manifest.json","yantu.db"}-names:raise ValueError("备份缺少清单或数据库")
        database_entry = archive.getinfo("yantu.db")
        if database_entry.file_size > MAX_BACKUP_DATABASE_BYTES:raise ValueError("备份数据库超过大小限制")
        if database_entry.compress_size and database_entry.file_size / database_entry.compress_size > 200:
            raise ValueError("备份压缩比异常")
        manifest=json.loads(archive.read("manifest.json"))
        if manifest.get("format")!="yantu-backup-v1":raise ValueError("不支持的备份格式")
        with tempfile.TemporaryDirectory(prefix="yantu-restore-") as tmp:
            restored=Path(tmp)/"yantu.db";restored.write_bytes(archive.read("yantu.db"))
            check=sqlite3.connect(restored)
            try:
                integrity=check.execute("PRAGMA integrity_check").fetchone()[0]
                if integrity!="ok":raise ValueError(f"数据库完整性校验失败：{integrity}")
            finally:check.close()
            safety=create_backup();shutil.copy2(restored,_db_path())
    return {"status":"restored","safety_backup":str(safety)}


def create_diagnostic_bundle(diagnostics:dict[str,object])->Path:
    settings=get_settings();target_dir=settings.data_dir/"diagnostics";target_dir.mkdir(parents=True,exist_ok=True)
    target=target_dir/f"yantu-diagnostics-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("diagnostics.json",json.dumps(diagnostics,ensure_ascii=False,indent=2,default=str))
        log_dir=settings.data_dir/"logs"
        if log_dir.exists():
            for path in log_dir.glob("*.log"):
                redacted=SECRET_PATTERN.sub("[REDACTED]",path.read_text(encoding="utf-8",errors="replace")[-200_000:])
                archive.writestr(f"logs/{path.name}",redacted)
    return target
