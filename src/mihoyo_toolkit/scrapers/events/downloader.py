"""活动资源下载（sha256 去重 + 单线程限速）。

实测资源托管在 ``fastcdn.mihoyo.com`` / ``act.mihoyo.com``，**不需要 Cookie 或 Referer**。
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import httpx

from ...core.models import EventAsset, EventChapter
from ...utils.fsio import atomic_write_bytes
from ...utils.logger import get_module_logger

logger = get_module_logger("events")

DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:160.0) Gecko/20100101 Firefox/160.0"

_CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
}

_URL_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".mp3", ".ogg", ".wav")


@dataclass(slots=True)
class DownloadReport:
    """一次下载的统计。"""

    downloaded: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


class AssetDownloader:
    """把章节资源下载到 ``<data>/assets/events/<event_id>/<chapter_id>/``。"""

    def __init__(
        self,
        data_root: Path,
        *,
        delay: float = 0.2,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._root = Path(data_root)
        self._delay = max(delay, 0.0)
        self._timeout = timeout
        self._client = client

    def download(
        self,
        event_id: str,
        chapters: Sequence[EventChapter],
        existing_assets: Sequence[EventAsset] | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> DownloadReport:
        """下载全部资源并回填 ``local_path`` / ``sha256`` / ``bytes``。"""
        report = DownloadReport()
        by_url: dict[str, tuple[Path, str, int]] = {}
        by_hash: dict[str, Path] = {}
        existing_by_key = {
            (asset.chapter_id, asset.key): asset for asset in (existing_assets or [])
        }
        existing_by_path = {
            asset.local_path: asset
            for asset in (existing_assets or [])
            if asset.local_path and asset.sha256
        }
        owned = self._client is None
        client = self._client or httpx.Client(
            follow_redirects=True,
            trust_env=False,
            headers={"User-Agent": DEFAULT_UA},
        )
        try:
            total = sum(len(chapter.assets) for chapter in chapters)
            done = 0
            for chapter in chapters:
                for asset in chapter.assets:
                    done += 1
                    if on_progress is not None:
                        # 放在 try 外：进度回调触发的取消/中断需要向上传播。
                        on_progress(f"下载资源 {done}/{total}: {asset.key}")
                    used_network = False
                    try:
                        previous = self._previous_asset(asset, existing_by_key, existing_by_path)
                        if previous is None or not self._reuse_previous(
                            asset, previous, by_url, by_hash, report
                        ):
                            used_network = self._fetch_one(
                                client, event_id, asset, by_url, by_hash, report
                            )
                    except Exception as exc:
                        report.failed.append(asset.url)
                        logger.warning("下载资源失败 %s: %s", asset.url, exc)
                    if used_network and self._delay:
                        time.sleep(self._delay)
        finally:
            if owned:
                client.close()
        logger.info(
            "资源下载完成：新增 %d，复用 %d，失败 %d",
            len(report.downloaded),
            len(report.reused),
            len(report.failed),
        )
        return report

    # ------------------------------------------------------------------ #
    #  内部
    # ------------------------------------------------------------------ #
    def _fetch_one(
        self,
        client: httpx.Client,
        event_id: str,
        asset: EventAsset,
        by_url: dict[str, tuple[Path, str, int]],
        by_hash: dict[str, Path],
        report: DownloadReport,
    ) -> bool:
        """下载/复用单个资源；返回是否实际发起了网络请求。"""
        cached = by_url.get(asset.url)
        if cached is not None:
            target, digest, byte_count = cached
            asset.local_path = self._relative(target)
            asset.sha256 = digest
            asset.bytes = byte_count
            report.reused.append(asset.url)
            return False

        response = client.get(asset.url, timeout=self._timeout)
        response.raise_for_status()
        data = response.content
        digest = hashlib.sha256(data).hexdigest()
        asset.sha256 = digest
        asset.bytes = len(data)

        twin = by_hash.get(digest)
        if twin is not None:
            asset.local_path = self._relative(twin)
            by_url[asset.url] = (twin, digest, len(data))
            report.reused.append(asset.url)
            return True

        target = self._target_path(event_id, asset, response.headers.get("content-type", ""))
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            by_hash[digest] = target
            by_url[asset.url] = (target, digest, len(data))
            asset.local_path = self._relative(target)
            report.reused.append(asset.url)
            return True

        atomic_write_bytes(target, data)
        by_hash[digest] = target
        by_url[asset.url] = (target, digest, len(data))
        asset.local_path = self._relative(target)
        report.downloaded.append(asset.url)
        return True

    @staticmethod
    def _previous_asset(
        asset: EventAsset,
        existing_by_key: dict[tuple[int, str], EventAsset],
        existing_by_path: dict[str, EventAsset],
    ) -> EventAsset | None:
        """找到 URL 未变的上次资源记录；哈希缺失时借用同路径记录的元数据。"""
        previous = existing_by_key.get((asset.chapter_id, asset.key))
        if previous is None or previous.url != asset.url:
            return None
        if previous.local_path and not previous.sha256:
            canonical = existing_by_path.get(previous.local_path)
            if canonical is not None:
                return EventAsset(
                    key=previous.key,
                    url=previous.url,
                    kind=previous.kind,
                    chapter_id=previous.chapter_id,
                    local_path=canonical.local_path,
                    sha256=canonical.sha256,
                    bytes=canonical.bytes,
                )
        return previous

    def _reuse_previous(
        self,
        asset: EventAsset,
        previous: EventAsset,
        by_url: dict[str, tuple[Path, str, int]],
        by_hash: dict[str, Path],
        report: DownloadReport,
    ) -> bool:
        """本地文件存在且哈希等于上次记录时跳过网络请求。"""
        if not previous.local_path or not previous.sha256:
            return False
        root = self._root.resolve()
        target = (self._root / previous.local_path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            return False
        try:
            digest = self._sha256_file(target)
        except OSError:
            return False
        if digest != previous.sha256:
            return False
        byte_count = target.stat().st_size
        asset.local_path = self._relative(target)
        asset.sha256 = digest
        asset.bytes = byte_count
        by_url[asset.url] = (target, digest, byte_count)
        by_hash[digest] = target
        report.reused.append(asset.url)
        return True

    @staticmethod
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _target_path(self, event_id: str, asset: EventAsset, content_type: str) -> Path:
        extension = self._extension(content_type, asset.url)
        return (
            self._root
            / "assets"
            / "events"
            / event_id
            / str(asset.chapter_id)
            / f"{asset.key}{extension}"
        )

    def _relative(self, path: Path) -> str:
        """返回相对 ``<data>`` 的路径（存库用，跨平台稳定）。"""
        try:
            return path.relative_to(self._root).as_posix()
        except ValueError:  # pragma: no cover - 目标始终在 data 下
            return path.as_posix()

    @staticmethod
    def _extension(content_type: str, url: str) -> str:
        ctype = (content_type or "").split(";")[0].strip().lower()
        if ctype in _CONTENT_TYPE_EXT:
            return _CONTENT_TYPE_EXT[ctype]
        suffix = Path(urlparse(url).path).suffix.lower()
        if suffix in _URL_EXT:
            return ".jpg" if suffix == ".jpeg" else suffix
        return ".bin"


__all__ = ["AssetDownloader", "DownloadReport"]
