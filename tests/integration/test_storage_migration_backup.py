"""数据库启动迁移与备份测试。"""

from __future__ import annotations

import sqlite3

from mihoyo_toolkit.core.paths import get_path_manager
from mihoyo_toolkit.core.storage import SCHEMA_VERSION, Storage
from mihoyo_toolkit.utils.backup_manager import backup_manager


def test_old_db_is_backed_up_before_schema_migration(tmp_home) -> None:
    db = get_path_manager().db
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    try:
        conn.execute("CREATE TABLE legacy_marker (value TEXT NOT NULL)")
        conn.execute("INSERT INTO legacy_marker VALUES ('keep-me')")
        conn.commit()
    finally:
        conn.close()

    with Storage() as store:
        assert store.count_table("event_assets") == 0
        connection = store.connect()
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        assert version == SCHEMA_VERSION
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {"legacy_marker", "event_meta", "event_chapters", "event_assets"} <= tables
        assert connection.execute("SELECT value FROM legacy_marker").fetchone()[0] == "keep-me"

    backups = backup_manager.list_backups("toolkit.db")
    assert len(backups) == 1
    backup = sqlite3.connect(backups[0].filepath)
    try:
        backup_tables = {
            row[0]
            for row in backup.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "legacy_marker" in backup_tables
        assert "event_meta" not in backup_tables
        assert backup.execute("SELECT value FROM legacy_marker").fetchone()[0] == "keep-me"
    finally:
        backup.close()

    # 已是当前版本时不重复备份
    with Storage() as store:
        assert store.count_table("event_assets") == 0
    assert len(backup_manager.list_backups("toolkit.db")) == 1


def test_fresh_db_does_not_create_migration_backup(tmp_home) -> None:
    with Storage() as store:
        assert store.count_table("event_assets") == 0
    assert backup_manager.list_backups("toolkit.db") == []
