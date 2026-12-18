"""活动页抓取器的公共类型与解析器注册表。

一个活动页 = 一个 :class:`EventSpec`（配置）+ 一个 :class:`EventParser`（解析）。
新增同类活动只需加一个解析器并注册，无需改动抓取流程。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ...core.config import EventSource
from ...core.exceptions import AuthError, ConfigError, ScraperError
from ...core.models import EventChapter, EventMeta


@dataclass(frozen=True, slots=True)
class EventSnapshot:
    """一次活动抓取的完整结果。"""

    meta: EventMeta
    chapters: list[EventChapter]

    @property
    def asset_count(self) -> int:
        """全部章节的资源总数。"""
        return sum(len(chapter.assets) for chapter in self.chapters)


@dataclass(frozen=True, slots=True)
class EventSpec:
    """活动抓取参数（由配置构建，脱离 pydantic 便于纯函数测试）。"""

    id: str
    url: str
    api_host: str = "act-hk4e-api.mihoyo.com"
    api_base_path: str = "/event/{id}"
    parser: str = "album"
    game: str = "hk4e"
    game_biz: str = "hk4e_cn"
    lang: str = "zh-cn"
    badge_uid: str = ""
    badge_region: str = ""
    download: bool = True

    @classmethod
    def from_source(cls, source: EventSource) -> EventSpec:
        """由配置项构建。"""
        return cls(
            id=source.id,
            url=source.url,
            api_host=source.api_host,
            api_base_path=source.api_base_path,
            parser=source.parser,
            game=source.game,
            game_biz=source.game_biz,
            lang=source.lang,
            badge_uid=source.badge_uid,
            badge_region=source.badge_region,
            download=source.download,
        )

    @property
    def api_root(self) -> str:
        """活动接口根地址（含活动 ID）。"""
        return f"https://{self.api_host}{self.api_base_path.format(id=self.id)}"

    def endpoint(self, path: str) -> str:
        """拼出完整接口 URL（``path`` 可带或不带前导斜杠）。"""
        return f"{self.api_root}/{path.lstrip('/')}"

    def base_params(self) -> dict[str, str]:
        """所有接口共用的 query 参数。"""
        return {"lang": self.lang, "game": self.game, "game_biz": self.game_biz}

    def badge_params(self) -> dict[str, str]:
        """角色校验参数。

        实测（e20261204album）：两者必须成对出现，且 UID 必须是账号真实游戏 UID；
        只传 ``badge_uid`` 或填错 UID 都会返回 ``-100``。任一为空则完全不传。
        """
        if self.badge_uid and self.badge_region:
            return {"badge_uid": self.badge_uid, "badge_region": self.badge_region}
        return {}


@dataclass(frozen=True, slots=True)
class EventRunResult:
    """批量抓取中单个活动的运行结果。"""

    event_id: str
    snapshot: EventSnapshot | None = None
    error_type: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.snapshot is not None and not self.error


@dataclass(frozen=True, slots=True)
class EventBatchResult:
    """一次批量活动抓取的逐活动结果。"""

    results: list[EventRunResult]

    @property
    def snapshots(self) -> list[EventSnapshot]:
        return [result.snapshot for result in self.results if result.snapshot is not None]

    @property
    def failures(self) -> list[EventRunResult]:
        return [result for result in self.results if not result.ok]

    @property
    def ok(self) -> bool:
        return all(result.ok for result in self.results)


def validate_event_payloads(payloads: Mapping[str, Any]) -> None:
    """校验活动接口响应的 retcode；-100 映射为登录错误，其余非 0 为抓取错误。"""
    for key, payload in payloads.items():
        if not isinstance(payload, dict):
            continue
        code = payload.get("retcode")
        if code == 0:
            continue
        message = str(payload.get("message") or "")
        if code == -100:
            raise AuthError(
                f"活动接口返回 -100：{message}",
                detail="登录态失效：请重新获取 e_hk4e_token 并更新 MIHOYO_EVENT_TOKEN",
            )
        raise ScraperError(f"活动接口 {key} 返回 retcode={code}: {message}")


#: 已注册的解析器（名称 → 类）
EVENT_PARSERS: dict[str, type[EventParser]] = {}


class EventParser(ABC):
    """活动接口响应解析器基类。"""

    #: 解析器名，与配置里的 ``parser`` 对应
    name: str = ""
    #: 必须捕获的接口路径（同时作为 payloads 字典的键）
    required_paths: tuple[str, ...] = ("index", "chapter/list")

    @abstractmethod
    def parse(self, event_id: str, payloads: Mapping[str, Any]) -> EventSnapshot:
        """把接口响应解析为 :class:`EventSnapshot`。"""


def register_parser(cls: type[EventParser]) -> type[EventParser]:
    """注册解析器（同名覆盖，便于测试替换）。"""
    if not cls.name:
        raise ConfigError("活动解析器缺少 name")
    EVENT_PARSERS[cls.name] = cls
    return cls


def get_parser(name: str) -> EventParser:
    """按名称实例化解析器；未注册时抛 :class:`ConfigError`。"""
    parser_cls = EVENT_PARSERS.get(name)
    if parser_cls is None:
        known = ", ".join(sorted(EVENT_PARSERS)) or "(无)"
        raise ConfigError(f"未知活动解析器: {name}", detail=f"已注册: {known}")
    return parser_cls()


__all__ = [
    "EVENT_PARSERS",
    "EventBatchResult",
    "EventParser",
    "EventRunResult",
    "EventSnapshot",
    "EventSpec",
    "get_parser",
    "register_parser",
    "validate_event_payloads",
]
