"""统一 SQLite 存储层。

取代原项目的「新闻进 SQLite + 其他写 TXT」混合方案，所有抓取结果统一落库。

设计要点：

* 单文件数据库（默认 ``data/toolkit.db``），WAL 模式提升并发读写。
* ``news`` 表以 ``(game, url)`` 唯一索引实现去重与幂等 upsert。
* 其余实体（posts / weibo / tutorial / images）各有独立表，schema 稳定。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .exceptions import StorageError
from .models import (
    EventAsset,
    EventChapter,
    EventMeta,
    ImageItem,
    NewsItem,
    PostItem,
    TutorialItem,
    WeiboItem,
)
from .paths import get_path_manager

#: 当前数据库 schema 版本（通过 SQLite ``PRAGMA user_version`` 持久化）
SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS news (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    game          TEXT    NOT NULL,
    info_id       INTEGER NOT NULL,
    title         TEXT    NOT NULL DEFAULT '',
    start_time    TEXT    NOT NULL DEFAULT '',
    category      TEXT    NOT NULL DEFAULT '',
    intro         TEXT    NOT NULL DEFAULT '',
    poster_url    TEXT    NOT NULL DEFAULT '',
    url           TEXT    NOT NULL,
    raw           TEXT    NOT NULL DEFAULT '{}',
    created_at    TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE (game, url)
);
CREATE INDEX IF NOT EXISTS idx_news_game_time ON news (game, start_time DESC);
CREATE INDEX IF NOT EXISTS idx_news_info_id   ON news (game, info_id);

CREATE TABLE IF NOT EXISTS posts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id     TEXT    NOT NULL UNIQUE,
    title       TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL DEFAULT '',
    url         TEXT    NOT NULL DEFAULT '',
    content     TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS weibo (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id     TEXT    NOT NULL UNIQUE,
    text        TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL DEFAULT '',
    url         TEXT    NOT NULL DEFAULT '',
    reposts     INTEGER NOT NULL DEFAULT 0,
    comments    INTEGER NOT NULL DEFAULT 0,
    attitudes   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tutorial (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id  TEXT    NOT NULL,
    name          TEXT    NOT NULL DEFAULT '',
    lang          TEXT    NOT NULL DEFAULT '',
    UNIQUE (character_id, lang)
);

CREATE TABLE IF NOT EXISTS images (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id  TEXT    NOT NULL DEFAULT '',
    name          TEXT    NOT NULL DEFAULT '',
    image_url     TEXT    NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS event_chapters (
    event_id    TEXT    NOT NULL,
    chapter_id  INTEGER NOT NULL,
    title       TEXT    NOT NULL DEFAULT '',
    open_time   INTEGER NOT NULL DEFAULT 0,
    show_time   INTEGER NOT NULL DEFAULT 0,
    state       TEXT    NOT NULL DEFAULT 'locked',
    raw         TEXT    NOT NULL DEFAULT '[]',
    fetched_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (event_id, chapter_id)
);

CREATE TABLE IF NOT EXISTS event_meta (
    event_id                TEXT    PRIMARY KEY,
    source                  TEXT    NOT NULL DEFAULT 'legacy',
    fetched_at              TEXT    NOT NULL DEFAULT '',
    guide                   TEXT    NOT NULL DEFAULT '',
    role_bound              INTEGER NOT NULL DEFAULT 0,
    bound_uid               TEXT    NOT NULL DEFAULT '',
    bound_region            TEXT    NOT NULL DEFAULT '',
    event_ended             INTEGER NOT NULL DEFAULT 0,
    chapter_data_version    TEXT    NOT NULL DEFAULT '',
    chapter_prop_version    TEXT    NOT NULL DEFAULT '',
    next_open_at            INTEGER NOT NULL DEFAULT 0,
    notices                 TEXT    NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS event_assets (
    event_id      TEXT    NOT NULL,
    chapter_id    INTEGER NOT NULL,
    asset_key     TEXT    NOT NULL,
    kind          TEXT    NOT NULL DEFAULT '',
    url           TEXT    NOT NULL DEFAULT '',
    local_path    TEXT    NOT NULL DEFAULT '',
    sha256        TEXT    NOT NULL DEFAULT '',
    bytes         INTEGER NOT NULL DEFAULT 0,
    downloaded_at TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (event_id, chapter_id, asset_key)
);
"""


class Storage:
    """SQLite 存储门面。

    作为上下文管理器使用::

        with Storage() as store:
            new = store.upsert_news("genshin", items)
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path = Path(db_path) if db_path else get_path_manager().db
        self._conn: sqlite3.Connection | None = None

    # ------------------------------------------------------------------ #
    #  连接管理
    # ------------------------------------------------------------------ #
    @property
    def db_path(self) -> Path:
        return self._db_path

    def connect(self) -> sqlite3.Connection:
        """建立连接并初始化 schema（幂等）。"""
        if self._conn is not None:
            return self._conn
        conn: sqlite3.Connection | None = None
        db_existed = self._db_path.is_file()
        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            table_names = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            current_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if (
                db_existed
                and table_names
                and current_version < SCHEMA_VERSION
                and self._db_path.resolve() == get_path_manager().db.resolve()
            ):
                # 迁移旧库前先做在线备份；备份失败将阻止 schema 变更。
                from ..utils.backup_manager import backup_manager

                backup_manager.backup_database()
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(_SCHEMA)
            if current_version < SCHEMA_VERSION:
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()
        except sqlite3.Error as exc:  # pragma: no cover - 环境相关
            if conn is not None:
                conn.close()
            raise StorageError(f"初始化数据库失败: {self._db_path}", detail=str(exc)) from exc
        except Exception:
            if conn is not None:
                conn.close()
            raise
        self._conn = conn
        return conn

    def close(self) -> None:
        """关闭连接。"""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Storage:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def _cursor(self) -> Iterator[sqlite3.Cursor]:
        conn = self.connect()
        cur = conn.cursor()
        try:
            yield cur
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise StorageError("数据库操作失败", detail=str(exc)) from exc
        finally:
            cur.close()

    # ------------------------------------------------------------------ #
    #  新闻
    # ------------------------------------------------------------------ #
    def upsert_news(self, game: str, items: Iterable[NewsItem]) -> int:
        """批量写入新闻，返回新增条数（按 (game, url) 去重）。"""
        rows = [
            (
                game,
                item.iInfoId,
                item.sTitle,
                item.dtStartTime,
                item.sCategoryName,
                item.sIntro,
                item.poster_url,
                item.url,
                json.dumps(item.raw, ensure_ascii=False),
            )
            for item in items
        ]
        if not rows:
            return 0
        with self._cursor() as cur:
            cur.executemany(
                """
                INSERT OR IGNORE INTO news
                    (game, info_id, title, start_time, category, intro, poster_url, url, raw)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            # ``INSERT OR IGNORE`` 下 executemany 的 rowcount 即真实新增行数，
            # 无需再比较前后 COUNT(*)（省掉两次全表扫描）。
            return max(cur.rowcount, 0)

    def get_existing_urls(self, game: str) -> set[str]:
        """获取指定游戏已存在的 URL 集合（用于增量抓取终止判断）。"""
        with self._cursor() as cur:
            cur.execute("SELECT url FROM news WHERE game = ?", (game,))
            return {row["url"] for row in cur.fetchall()}

    def get_existing_info_ids(self, game: str) -> set[int]:
        """获取指定游戏已存在的 iInfoId 集合。"""
        with self._cursor() as cur:
            cur.execute("SELECT info_id FROM news WHERE game = ?", (game,))
            return {row["info_id"] for row in cur.fetchall()}

    def count_news(self, game: str | None = None) -> int:
        """统计新闻条数；game 为 None 时统计全部。"""
        with self._cursor() as cur:
            if game is None:
                cur.execute("SELECT COUNT(*) AS n FROM news")
            else:
                cur.execute("SELECT COUNT(*) AS n FROM news WHERE game = ?", (game,))
            return int(cur.fetchone()["n"])

    def count_all(self) -> dict[str, int]:
        """按游戏统计新闻条数，返回 {game: count}。"""
        with self._cursor() as cur:
            cur.execute("SELECT game, COUNT(*) AS n FROM news GROUP BY game")
            return {row["game"]: int(row["n"]) for row in cur.fetchall()}

    def query_news(
        self,
        game: str | None = None,
        *,
        limit: int | None = None,
        ascending: bool = False,
    ) -> list[NewsItem]:
        """查询新闻，默认按时间倒序。"""
        order = "ASC" if ascending else "DESC"
        sql = "SELECT * FROM news"
        params: list[Any] = []
        if game is not None:
            sql += " WHERE game = ?"
            params.append(game)
        sql += f" ORDER BY start_time {order}, info_id {order}"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_news(row) for row in cur.fetchall()]

    @staticmethod
    def _row_to_news(row: sqlite3.Row) -> NewsItem:
        try:
            raw = json.loads(row["raw"]) if row["raw"] else {}
        except json.JSONDecodeError:
            raw = {}
        return NewsItem(
            game=row["game"],
            iInfoId=row["info_id"],
            sTitle=row["title"],
            dtStartTime=row["start_time"],
            sCategoryName=row["category"],
            sIntro=row["intro"],
            poster_url=row["poster_url"],
            url=row["url"],
            raw=raw,
        )

    # ------------------------------------------------------------------ #
    #  通用实体写入（posts / weibo / tutorial / images）
    # ------------------------------------------------------------------ #
    def upsert_posts(self, items: Iterable[PostItem]) -> int:
        """写入米游社用户发帖，返回新增条数。"""
        rows = [(i.post_id, i.title, i.created_at, i.url, i.content) for i in items]
        return self._upsert_generic(
            "INSERT OR IGNORE INTO posts (post_id, title, created_at, url, content)"
            " VALUES (?, ?, ?, ?, ?)",
            rows,
            "posts",
        )

    def upsert_weibo(self, items: Iterable[WeiboItem]) -> int:
        """写入微博帖子，返回新增条数。"""
        rows = [
            (i.post_id, i.text, i.created_at, i.url, i.reposts, i.comments, i.attitudes)
            for i in items
        ]
        return self._upsert_generic(
            "INSERT OR IGNORE INTO weibo"
            " (post_id, text, created_at, url, reposts, comments, attitudes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
            "weibo",
        )

    def upsert_tutorial(self, items: Iterable[TutorialItem]) -> int:
        """写入教程角色数据，返回新增条数。"""
        rows = [(i.character_id, i.name, i.lang) for i in items]
        return self._upsert_generic(
            "INSERT OR IGNORE INTO tutorial (character_id, name, lang) VALUES (?, ?, ?)",
            rows,
            "tutorial",
        )

    def upsert_images(self, items: Iterable[ImageItem]) -> int:
        """写入图鉴图片链接，返回新增条数。"""
        rows = [(i.character_id, i.name, i.image_url) for i in items]
        return self._upsert_generic(
            "INSERT OR IGNORE INTO images (character_id, name, image_url) VALUES (?, ?, ?)",
            rows,
            "images",
        )

    # ------------------------------------------------------------------ #
    #  活动页（event_chapters / event_assets）
    # ------------------------------------------------------------------ #
    def replace_event_snapshot(
        self,
        event_id: str,
        meta: EventMeta,
        chapters: Iterable[EventChapter],
    ) -> tuple[int, int]:
        """在单个事务内以本次快照完整替换某活动的章节与资源。

        与旧的逐行 upsert 不同：快照中已不存在的章节/资源会被删除，避免旧数据
        在离线导出时重新出现；事件级 meta 也一并写入 ``event_meta``。
        """
        chapter_list = list(chapters)
        chapter_rows = [
            (
                event_id,
                chapter.chapter_id,
                chapter.title,
                chapter.open_time,
                chapter.show_time,
                chapter.state,
                json.dumps(chapter.raw, ensure_ascii=False),
            )
            for chapter in chapter_list
        ]
        asset_rows = [
            (
                event_id,
                asset.chapter_id,
                asset.key,
                asset.kind,
                asset.url,
                asset.local_path,
                asset.sha256,
                asset.bytes,
            )
            for chapter in chapter_list
            for asset in chapter.assets
        ]
        meta_row = (
            event_id,
            meta.source,
            meta.fetched_at,
            meta.guide,
            int(meta.role_bound),
            meta.bound_uid,
            meta.bound_region,
            int(meta.event_ended),
            meta.chapter_data_version,
            meta.chapter_prop_version,
            meta.next_open_at,
            json.dumps(meta.notices, ensure_ascii=False),
        )
        with self._cursor() as cur:
            cur.execute("DELETE FROM event_assets WHERE event_id = ?", (event_id,))
            cur.execute("DELETE FROM event_chapters WHERE event_id = ?", (event_id,))
            if chapter_rows:
                cur.executemany(
                    """
                    INSERT INTO event_chapters
                        (event_id, chapter_id, title, open_time, show_time, state, raw)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    chapter_rows,
                )
            if asset_rows:
                cur.executemany(
                    """
                    INSERT INTO event_assets
                        (event_id, chapter_id, asset_key, kind, url, local_path,
                         sha256, bytes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    asset_rows,
                )
            cur.execute(
                """
                INSERT INTO event_meta
                    (event_id, source, fetched_at, guide, role_bound, bound_uid,
                     bound_region, event_ended, chapter_data_version,
                     chapter_prop_version, next_open_at, notices)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    source               = excluded.source,
                    fetched_at           = excluded.fetched_at,
                    guide                = excluded.guide,
                    role_bound           = excluded.role_bound,
                    bound_uid            = excluded.bound_uid,
                    bound_region         = excluded.bound_region,
                    event_ended          = excluded.event_ended,
                    chapter_data_version = excluded.chapter_data_version,
                    chapter_prop_version = excluded.chapter_prop_version,
                    next_open_at         = excluded.next_open_at,
                    notices              = excluded.notices
                """,
                meta_row,
            )
        return len(chapter_rows), len(asset_rows)

    def load_event_meta(self, event_id: str) -> EventMeta | None:
        """读取事件级元信息；旧库尚未迁移出记录时返回 None。"""
        with self._cursor() as cur:
            cur.execute("SELECT * FROM event_meta WHERE event_id = ?", (event_id,))
            row = cur.fetchone()
        if row is None:
            return None
        try:
            notices = json.loads(row["notices"] or "[]")
        except ValueError:
            notices = []
        if not isinstance(notices, list):
            notices = []
        return EventMeta(
            event_id=event_id,
            source=str(row["source"]),  # type: ignore[arg-type]
            fetched_at=str(row["fetched_at"] or ""),
            guide=str(row["guide"] or ""),
            role_bound=bool(row["role_bound"]),
            bound_uid=str(row["bound_uid"] or ""),
            bound_region=str(row["bound_region"] or ""),
            event_ended=bool(row["event_ended"]),
            chapter_data_version=str(row["chapter_data_version"] or ""),
            chapter_prop_version=str(row["chapter_prop_version"] or ""),
            notices=[item for item in notices if isinstance(item, dict)],
            next_open_at=int(row["next_open_at"] or 0),
        )

    def list_event_ids(self) -> list[str]:
        """返回数据库中出现过的全部活动 ID（含只有旧章节/资源的记录）。"""
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT event_id FROM event_meta
                UNION
                SELECT DISTINCT event_id FROM event_chapters
                UNION
                SELECT DISTINCT event_id FROM event_assets
                ORDER BY event_id
                """
            )
            return [str(row["event_id"]) for row in cur.fetchall()]

    def update_event_asset_file(
        self,
        event_id: str,
        chapter_id: int,
        asset_key: str,
        *,
        local_path: str,
        sha256: str,
        byte_count: int,
    ) -> bool:
        """修复活动资源的本地路径/哈希/字节数（显式数据修复命令使用）。"""
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE event_assets
                   SET local_path = ?, sha256 = ?, bytes = ?
                 WHERE event_id = ? AND chapter_id = ? AND asset_key = ?
                """,
                (local_path, sha256, byte_count, event_id, chapter_id, asset_key),
            )
            return cur.rowcount > 0

    def upsert_event_chapters(self, event_id: str, chapters: Iterable[EventChapter]) -> int:
        """写入活动章节，返回新增条数（按 ``(event_id, chapter_id)`` 去重）。"""
        rows = [
            (
                event_id,
                chapter.chapter_id,
                chapter.title,
                chapter.open_time,
                chapter.show_time,
                chapter.state,
                json.dumps(chapter.raw, ensure_ascii=False),
            )
            for chapter in chapters
        ]
        if not rows:
            return 0
        with self._cursor() as cur:
            cur.execute("SELECT chapter_id FROM event_chapters WHERE event_id = ?", (event_id,))
            existing = {int(row["chapter_id"]) for row in cur.fetchall()}
            cur.executemany(
                """
                INSERT INTO event_chapters
                    (event_id, chapter_id, title, open_time, show_time, state, raw)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id, chapter_id) DO UPDATE SET
                    title      = excluded.title,
                    open_time  = excluded.open_time,
                    show_time  = excluded.show_time,
                    state      = excluded.state,
                    raw        = excluded.raw,
                    fetched_at = datetime('now','localtime')
                """,
                rows,
            )
            return sum(1 for row in rows if row[1] not in existing)

    def upsert_event_assets(self, event_id: str, assets: Iterable[EventAsset]) -> int:
        """写入活动资源，返回新增条数（按 ``(event_id, chapter_id, asset_key)`` 去重）。"""
        rows = [
            (
                event_id,
                asset.chapter_id,
                asset.key,
                asset.kind,
                asset.url,
                asset.local_path,
                asset.sha256,
                asset.bytes,
            )
            for asset in assets
        ]
        if not rows:
            return 0
        with self._cursor() as cur:
            cur.execute(
                "SELECT chapter_id, asset_key FROM event_assets WHERE event_id = ?",
                (event_id,),
            )
            existing = {(int(row["chapter_id"]), str(row["asset_key"])) for row in cur.fetchall()}
            cur.executemany(
                """
                INSERT INTO event_assets
                    (event_id, chapter_id, asset_key, kind, url, local_path, sha256, bytes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id, chapter_id, asset_key) DO UPDATE SET
                    kind          = excluded.kind,
                    url           = excluded.url,
                    local_path    = excluded.local_path,
                    sha256        = excluded.sha256,
                    bytes         = excluded.bytes,
                    downloaded_at = datetime('now','localtime')
                """,
                rows,
            )
            return sum(1 for row in rows if (row[1], row[2]) not in existing)

    def load_event_chapters(self, event_id: str) -> list[EventChapter]:
        """读取活动的全部章节（按 chapter_id 升序）。"""
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM event_chapters WHERE event_id = ? ORDER BY chapter_id",
                (event_id,),
            )
            rows = cur.fetchall()
        chapters: list[EventChapter] = []
        for row in rows:
            try:
                raw = json.loads(row["raw"] or "[]")
            except ValueError:
                raw = []
            chapters.append(
                EventChapter(
                    event_id=event_id,
                    chapter_id=int(row["chapter_id"]),
                    title=str(row["title"]),
                    open_time=int(row["open_time"]),
                    show_time=int(row["show_time"]),
                    state=str(row["state"]),  # type: ignore[arg-type]
                    raw=[item for item in raw if isinstance(item, dict)]
                    if isinstance(raw, list)
                    else [],
                )
            )
        return chapters

    def load_event_assets(self, event_id: str) -> list[EventAsset]:
        """读取活动的全部资源（按章节、资源键排序）。"""
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM event_assets WHERE event_id = ? ORDER BY chapter_id, asset_key",
                (event_id,),
            )
            rows = cur.fetchall()
        return [
            EventAsset(
                key=str(row["asset_key"]),
                url=str(row["url"]),
                kind=str(row["kind"]),  # type: ignore[arg-type]
                chapter_id=int(row["chapter_id"]),
                local_path=str(row["local_path"]),
                sha256=str(row["sha256"]),
                bytes=int(row["bytes"]),
            )
            for row in rows
        ]

    def query_posts(self, *, limit: int | None = None, ascending: bool = False) -> list[PostItem]:
        """查询米游社用户发帖，默认按时间倒序。"""
        order = "ASC" if ascending else "DESC"
        sql = f"SELECT * FROM posts ORDER BY created_at {order}"
        if limit is not None:
            sql += " LIMIT ?"
        with self._cursor() as cur:
            cur.execute(sql, (limit,) if limit is not None else ())
            return [
                PostItem(
                    post_id=row["post_id"],
                    title=row["title"],
                    created_at=row["created_at"],
                    url=row["url"],
                    content=row["content"],
                )
                for row in cur.fetchall()
            ]

    def query_weibo(self, *, limit: int | None = None, ascending: bool = False) -> list[WeiboItem]:
        """查询微博帖子，默认按时间倒序。"""
        order = "ASC" if ascending else "DESC"
        sql = f"SELECT * FROM weibo ORDER BY created_at {order}"
        if limit is not None:
            sql += " LIMIT ?"
        with self._cursor() as cur:
            cur.execute(sql, (limit,) if limit is not None else ())
            return [
                WeiboItem(
                    post_id=row["post_id"],
                    text=row["text"],
                    created_at=row["created_at"],
                    url=row["url"],
                    reposts=row["reposts"],
                    comments=row["comments"],
                    attitudes=row["attitudes"],
                )
                for row in cur.fetchall()
            ]

    def query_images(self) -> list[ImageItem]:
        """查询图鉴图片链接。"""
        with self._cursor() as cur:
            cur.execute("SELECT * FROM images ORDER BY character_id, id")
            return [
                ImageItem(
                    character_id=row["character_id"],
                    name=row["name"],
                    image_url=row["image_url"],
                )
                for row in cur.fetchall()
            ]

    def get_existing_post_ids(self) -> set[str]:
        """获取已存在的发帖 ID 集合（用于增量终止判断）。"""
        with self._cursor() as cur:
            cur.execute("SELECT post_id FROM posts")
            return {row["post_id"] for row in cur.fetchall()}

    def get_existing_weibo_ids(self) -> set[str]:
        """获取已存在的微博 ID 集合（用于增量终止判断）。"""
        with self._cursor() as cur:
            cur.execute("SELECT post_id FROM weibo")
            return {row["post_id"] for row in cur.fetchall()}

    def _upsert_generic(self, sql: str, rows: list[tuple[Any, ...]], table: str) -> int:
        if not rows:
            return 0
        with self._cursor() as cur:
            cur.executemany(sql, rows)
            # 同 upsert_news：INSERT OR IGNORE 的 rowcount 即新增行数
            return max(cur.rowcount, 0)

    def _count_table(self, table: str, where: str = "", params: tuple[Any, ...] = ()) -> int:
        # table 仅来自内部常量，无注入风险
        sql = f"SELECT COUNT(*) AS n FROM {table}"
        if where:
            sql += f" WHERE {where}"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return int(cur.fetchone()["n"])

    def count_table(self, table: str) -> int:
        """统计任意已知表的行数。"""
        if table not in {
            "news",
            "posts",
            "weibo",
            "tutorial",
            "images",
            "event_chapters",
            "event_assets",
        }:
            raise StorageError(f"未知表名: {table}")
        return self._count_table(table)

    # ------------------------------------------------------------------ #
    #  维护
    # ------------------------------------------------------------------ #
    def vacuum(self) -> None:
        """压缩数据库文件。"""
        conn = self.connect()
        conn.execute("VACUUM")
        conn.commit()

    def clear(self, game: str | None = None) -> int:
        """清空新闻（可指定 game），返回删除条数。"""
        before = self.count_news(game)
        with self._cursor() as cur:
            if game is None:
                cur.execute("DELETE FROM news")
            else:
                cur.execute("DELETE FROM news WHERE game = ?", (game,))
        return before


__all__ = ["Storage"]
