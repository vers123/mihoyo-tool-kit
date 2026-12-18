"""活动快照输出：原始 JSON / meta.json / TXT / HTML。"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from ...utils.fsio import atomic_write_text
from .base import EventRunResult, EventSnapshot

_STATE_TEXT = {"open": "已开放", "locked": "未开放"}


def format_ts(timestamp: int) -> str:
    """unix 秒 → 本地时间文本；0 返回空串。"""
    if not timestamp:
        return ""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def snapshot_summary(snapshot: EventSnapshot) -> str:
    """单行活动快照摘要，供 CLI / GUI 任务输出共用。"""
    meta = snapshot.meta
    summary = (
        f"[{meta.event_id}] 来源 {meta.source}，章节 {len(snapshot.chapters)} 个，"
        f"资源 {snapshot.asset_count} 个，抓取时间 {meta.fetched_at or '-'}"
    )
    if meta.next_open_at:
        summary += f"，下次开放 {format_ts(meta.next_open_at)}"
    return summary


def format_run_result(result: EventRunResult) -> str:
    """把单个活动的成功/失败结果格式化为一行日志。"""
    if result.ok and result.snapshot is not None:
        return f"[OK] {snapshot_summary(result.snapshot)}"
    return f"[FAIL] [{result.event_id}] {result.error_type}: {result.error}"


def write_raw(res_dir: Path, payloads: Mapping[str, Any]) -> list[Path]:
    """原样保存接口响应到 ``raw/``（``chapter/list`` → ``chapter_list.json``）。"""
    written: list[Path] = []
    for key, payload in payloads.items():
        if not isinstance(payload, dict):
            continue
        name = key.strip("/").replace("/", "_") or "payload"
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        written.append(atomic_write_text(res_dir / "raw" / f"{name}.json", text))
    return written


def meta_dict(snapshot: EventSnapshot) -> dict[str, Any]:
    """``meta.json`` 的内容。"""
    meta = snapshot.meta
    return {
        "event_id": meta.event_id,
        "source": meta.source,
        "fetched_at": meta.fetched_at,
        "guide": meta.guide,
        "role_bound": meta.role_bound,
        "bound_uid": meta.bound_uid,
        "bound_region": meta.bound_region,
        "event_ended": meta.event_ended,
        "chapter_data_version": meta.chapter_data_version,
        "chapter_prop_version": meta.chapter_prop_version,
        "next_open_at": meta.next_open_at,
        "next_open_at_text": format_ts(meta.next_open_at),
        "notices": meta.notices,
        "chapters": [
            {
                "chapter_id": chapter.chapter_id,
                "title": chapter.title,
                "state": chapter.state,
                "open_time": chapter.open_time,
                "open_time_text": format_ts(chapter.open_time),
                "asset_count": len(chapter.assets),
            }
            for chapter in snapshot.chapters
        ],
    }


def write_meta(res_dir: Path, snapshot: EventSnapshot) -> Path:
    """写出 ``meta.json``。"""
    text = json.dumps(meta_dict(snapshot), ensure_ascii=False, indent=2)
    return atomic_write_text(res_dir / "meta.json", text)


def render_text(snapshot: EventSnapshot) -> str:
    """生成可读的章节清单（TXT）。"""
    meta = snapshot.meta
    lines = [
        f"[活动] {meta.event_id}",
        f"数据来源：{meta.source}",
        f"抓取时间：{meta.fetched_at or '-'}",
        f"状态：role_bound={str(meta.role_bound).lower()}  "
        f"event_ended={str(meta.event_ended).lower()}  "
        f"data_version={meta.chapter_data_version or '-'}",
    ]
    if meta.next_open_at:
        lines.append(f"下次开放：{format_ts(meta.next_open_at)}")
    if meta.notices:
        lines.append("")
        lines.append("公告：")
        lines.extend(f"  - {notice.get('content', '')}" for notice in meta.notices)

    for chapter in snapshot.chapters:
        state = _STATE_TEXT.get(chapter.state, chapter.state)
        opened = format_ts(chapter.open_time)
        title = chapter.title or "（未命名）"
        lines.append("")
        lines.append(f"■ 第 {chapter.chapter_id} 章  {title}（{state}，{opened or '-'}）")
        if chapter.state == "locked":
            lines.append("  内容尚未开放，开放后重新抓取即可")
            continue
        for asset in chapter.assets:
            lines.append(f"  {_asset_label(asset.key)}：{asset.local_path or asset.url}")
        if not chapter.assets:
            lines.append("  （无资源）")
    return "\n".join(lines) + "\n"


def render_html(snapshot: EventSnapshot, *, data_root: Path, out_dir: Path) -> str:
    """生成离线可读的相册页（资源用相对路径引用）。"""
    meta = snapshot.meta
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        f"<title>{meta.event_id}</title>",
        "<style>",
        "body{font-family:system-ui,'Microsoft YaHei',sans-serif;max-width:960px;"
        "margin:0 auto;padding:24px;background:#f6f6f4;color:#222}",
        "h1{font-size:22px}",
        "h2{font-size:18px;margin-top:32px;border-left:4px solid #c9a227;padding-left:8px}",
        ".meta{color:#666;font-size:13px;line-height:1.8}",
        ".notice{background:#fff8e1;border:1px solid #f0e0a0;padding:8px 12px;border-radius:6px}",
        ".locked{color:#999}",
        "figure{margin:12px 0}img{max-width:100%;border-radius:6px;display:block}",
        "figcaption{font-size:12px;color:#888;margin-top:4px}",
        "audio{width:100%;margin:8px 0}",
        "</style></head><body>",
        f"<h1>{meta.event_id}</h1>",
        '<div class="meta">',
        f"数据来源：{_escape(meta.source)}<br>",
        f"抓取时间：{meta.fetched_at or '-'}<br>",
        f"状态：role_bound={str(meta.role_bound).lower()} / "
        f"event_ended={str(meta.event_ended).lower()}",
    ]
    if meta.next_open_at:
        parts.append(f"<br>下次开放：{format_ts(meta.next_open_at)}")
    parts.append("</div>")

    for notice in meta.notices:
        parts.append(f'<p class="notice">{_escape(notice.get("content", ""))}</p>')

    for chapter in snapshot.chapters:
        state = _STATE_TEXT.get(chapter.state, chapter.state)
        opened = format_ts(chapter.open_time)
        title = chapter.title or "（未命名）"
        parts.append(f"<h2>第 {chapter.chapter_id} 章 {_escape(title)}</h2>")
        parts.append(f'<p class="meta">{state} · {opened or "-"}</p>')
        if chapter.state == "locked":
            parts.append('<p class="locked">内容尚未开放，开放后重新抓取即可。</p>')
            continue
        for asset in chapter.assets:
            source = _relative_source(asset.local_path or asset.url, data_root, out_dir)
            if asset.kind == "audio":
                parts.append(f'<audio controls preload="none" src="{_escape(source)}"></audio>')
            else:
                parts.append(
                    f'<figure><img loading="lazy" src="{_escape(source)}"'
                    f' alt="{_escape(asset.key)}">'
                    f"<figcaption>{_escape(_asset_label(asset.key))}</figcaption></figure>"
                )
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def _asset_label(key: str) -> str:
    if key == "icon":
        return "章节图标"
    if key == "home_cover":
        return "首页封面"
    if key == "bgm":
        return "背景音乐"
    if key.startswith("cover_"):
        return "章节封面"
    if key.startswith("content_"):
        return f"正文图 {key.split('_', 1)[1]}"
    return key


def _relative_source(local: str, data_root: Path, out_dir: Path) -> str:
    """把「相对 ``data/`` 的路径」转成相对 HTML 所在目录的链接。"""
    if not local:
        return ""
    target = Path(local)
    if not target.is_absolute():
        target = Path(data_root) / target
    try:
        return Path(os.path.relpath(target, out_dir)).as_posix()
    except ValueError:  # pragma: no cover - 跨盘符
        return target.as_posix()


def _escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


__all__ = [
    "format_ts",
    "format_run_result",
    "meta_dict",
    "render_html",
    "render_text",
    "snapshot_summary",
    "write_meta",
    "write_raw",
]
