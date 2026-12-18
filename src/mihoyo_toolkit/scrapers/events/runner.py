"""活动抓取结果的持久化：资源下载 → 文件输出 → SQLite。"""

from __future__ import annotations

import glob
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...core.models import EventAsset, EventChapter, EventMeta
from ...core.paths import get_path_manager
from ...core.storage import Storage
from ...utils.backup_manager import backup_manager
from ...utils.fsio import atomic_write_text
from ...utils.logger import get_module_logger
from .base import EventSnapshot, EventSpec
from .downloader import AssetDownloader
from .writers import render_html, render_text, write_meta, write_raw

logger = get_module_logger("events")


@dataclass(slots=True)
class EventRepairReport:
    """活动资源元数据显式修复的结果。"""

    checked: int = 0
    updated: int = 0
    missing_files: list[str] = field(default_factory=list)
    backup_path: Path | None = None


def result_dir(event_id: str) -> Path:
    """``data/results/events/<id>``。"""
    return get_path_manager().results / "events" / event_id


def persist_snapshot(
    spec: EventSpec,
    snapshot: EventSnapshot,
    payloads: dict[str, Any],
    *,
    on_progress: Callable[[str], None] | None = None,
) -> None:
    """按「下载 → 写文件 → 落库」顺序持久化。"""
    paths = get_path_manager()
    out_dir = result_dir(spec.id)

    with Storage() as store:
        existing_assets = store.load_event_assets(spec.id)

    if spec.download:
        report = AssetDownloader(paths.data).download(
            spec.id,
            snapshot.chapters,
            existing_assets=existing_assets,
            on_progress=on_progress,
        )
        if report.failed:
            logger.warning("有 %d 个资源下载失败", len(report.failed))
    _preserve_existing_metadata(snapshot, existing_assets, paths.data)

    write_raw(out_dir, payloads)
    write_meta(out_dir, snapshot)
    atomic_write_text(out_dir / "album.txt", render_text(snapshot))
    atomic_write_text(
        out_dir / "album.html",
        render_html(snapshot, data_root=paths.data, out_dir=out_dir),
    )

    with Storage() as store:
        chapter_count, asset_count = store.replace_event_snapshot(
            spec.id, snapshot.meta, snapshot.chapters
        )
    logger.info(
        "活动 %s 快照已落库：章节 %d，资源 %d",
        spec.id,
        chapter_count,
        asset_count,
    )


def _preserve_existing_metadata(
    snapshot: EventSnapshot,
    existing_assets: list[EventAsset],
    data_root: Path,
) -> None:
    """下载失败/禁用下载时保留同一 URL 且本地文件仍存在的旧元数据。"""
    root = data_root.resolve()
    by_key = {
        (asset.chapter_id, asset.key): asset
        for asset in existing_assets
        if asset.local_path and asset.url
    }
    for chapter in snapshot.chapters:
        for asset in chapter.assets:
            if asset.local_path and asset.sha256:
                continue
            previous = by_key.get((asset.chapter_id, asset.key))
            if previous is None or previous.url != asset.url:
                continue
            target = (root / previous.local_path).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                continue
            asset.local_path = previous.local_path
            asset.sha256 = previous.sha256
            asset.bytes = previous.bytes or target.stat().st_size


def load_snapshot_from_db(event_id: str) -> EventSnapshot | None:
    """从 SQLite 还原快照（旧库缺少 ``event_meta`` 时回退读取 ``meta.json``）。"""
    with Storage() as store:
        chapters = store.load_event_chapters(event_id)
        assets = store.load_event_assets(event_id)
        meta = store.load_event_meta(event_id)
    if meta is None and not chapters and not assets:
        return None

    by_chapter: dict[int, list[EventAsset]] = {}
    for asset in assets:
        by_chapter.setdefault(asset.chapter_id, []).append(asset)
    for chapter in chapters:
        chapter.assets = sorted(by_chapter.get(chapter.chapter_id, []), key=lambda a: a.key)

    return EventSnapshot(meta=meta or _load_legacy_meta(event_id, chapters), chapters=chapters)


def _load_legacy_meta(event_id: str, chapters: list[EventChapter]) -> EventMeta:
    meta_path = result_dir(event_id) / "meta.json"
    data: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("meta.json 读取失败: %s", meta_path)
    raw_source = str(data.get("source") or "legacy")
    source = raw_source if raw_source in {"browser", "http", "har", "legacy"} else "legacy"
    return EventMeta(
        event_id=event_id,
        source=source,  # type: ignore[arg-type]
        fetched_at=str(data.get("fetched_at") or ""),
        guide=str(data.get("guide") or ""),
        role_bound=bool(data.get("role_bound")),
        bound_uid=str(data.get("bound_uid") or ""),
        bound_region=str(data.get("bound_region") or ""),
        event_ended=bool(data.get("event_ended")),
        chapter_data_version=str(data.get("chapter_data_version") or ""),
        chapter_prop_version=str(data.get("chapter_prop_version") or ""),
        notices=[item for item in (data.get("notices") or []) if isinstance(item, dict)],
        next_open_at=min(
            (
                chapter.open_time
                for chapter in chapters
                if chapter.state == "locked" and chapter.open_time
            ),
            default=0,
        ),
    )


def export_event(event_id: str) -> list[Path]:
    """离线重新生成 TXT / HTML（不联网）。"""
    snapshot = load_snapshot_from_db(event_id)
    if snapshot is None:
        return []
    paths = get_path_manager()
    out_dir = result_dir(event_id)
    return [
        write_meta(out_dir, snapshot),
        atomic_write_text(out_dir / "album.txt", render_text(snapshot)),
        atomic_write_text(
            out_dir / "album.html",
            render_html(snapshot, data_root=paths.data, out_dir=out_dir),
        ),
    ]


def repair_event_data(*, backup: bool = True) -> EventRepairReport:
    """显式修复活动资源元数据：缺失/错误哈希、字节数、可定位的本地路径。

    默认先通过在线备份 API 备份数据库，再按本地文件重新计算 SHA-256。
    不联网、不改变章节与资源快照，也不删除任何文件。
    """
    paths = get_path_manager()
    report = EventRepairReport()
    if backup and paths.db.is_file():
        info = backup_manager.backup_database()
        report.backup_path = info.filepath if info is not None else None

    data_root = paths.data.resolve()
    with Storage() as store:
        for event_id in store.list_event_ids():
            for asset in store.load_event_assets(event_id):
                report.checked += 1
                target = _resolvable_existing_file(data_root, asset.local_path)
                if target is None:
                    target = _discover_asset_file(data_root, event_id, asset.chapter_id, asset.key)
                if target is None:
                    report.missing_files.append(f"{event_id}/{asset.chapter_id}/{asset.key}")
                    continue
                digest = _sha256_file(target)
                byte_count = target.stat().st_size
                relative = target.relative_to(data_root).as_posix()
                if (
                    asset.local_path != relative
                    or asset.sha256 != digest
                    or asset.bytes != byte_count
                ):
                    store.update_event_asset_file(
                        event_id,
                        asset.chapter_id,
                        asset.key,
                        local_path=relative,
                        sha256=digest,
                        byte_count=byte_count,
                    )
                    report.updated += 1
    logger.info(
        "活动数据修复完成：检查 %d 条，更新 %d 条，缺失文件 %d 条",
        report.checked,
        report.updated,
        len(report.missing_files),
    )
    return report


def _resolvable_existing_file(data_root: Path, local_path: str) -> Path | None:
    if not local_path:
        return None
    target = (data_root / local_path).resolve()
    if not target.is_relative_to(data_root) or not target.is_file():
        return None
    return target


def _discover_asset_file(
    data_root: Path,
    event_id: str,
    chapter_id: int,
    asset_key: str,
) -> Path | None:
    folder = data_root / "assets" / "events" / event_id / str(chapter_id)
    if not folder.is_dir():
        return None
    matches = [path for path in folder.glob(f"{glob.escape(asset_key)}.*") if path.is_file()]
    return matches[0] if len(matches) == 1 else None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


__all__ = [
    "EventRepairReport",
    "export_event",
    "load_snapshot_from_db",
    "persist_snapshot",
    "repair_event_data",
    "result_dir",
]
