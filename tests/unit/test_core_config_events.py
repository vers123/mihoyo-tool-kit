"""活动页配置（``[[sources.events]]``）解析测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from mihoyo_toolkit.core.config import load_settings
from mihoyo_toolkit.scrapers.events import EventSpec

EVENTS_FRAGMENT = """
[[sources.events]]
id = "e20261204album"
url = "https://act.mihoyo.com/ys/event/e20261204album/index.html"
parser = "album"
badge_uid = "100000001"
badge_region = "cn_gf01"
"""


def test_events_default_empty(settings) -> None:
    assert settings.sources.events == []


def test_events_parsed_from_toml(tmp_home: Path) -> None:
    config = tmp_home / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + EVENTS_FRAGMENT, encoding="utf-8")
    loaded = load_settings(config)
    assert [event.id for event in loaded.sources.events] == ["e20261204album"]
    event = loaded.sources.events[0]
    assert event.parser == "album"
    assert event.api_host == "act-hk4e-api.mihoyo.com"
    assert event.api_base_path == "/event/{id}"
    assert event.game == "hk4e"
    assert event.download is True
    assert event.enabled is True


def test_event_spec_from_source(tmp_home: Path) -> None:
    config = tmp_home / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + EVENTS_FRAGMENT, encoding="utf-8")
    source = load_settings(config).sources.events[0]
    spec = EventSpec.from_source(source)
    assert spec.api_root == ("https://act-hk4e-api.mihoyo.com/event/e20261204album")
    assert spec.endpoint("chapter/list") == (
        "https://act-hk4e-api.mihoyo.com/event/e20261204album/chapter/list"
    )
    assert spec.base_params() == {"lang": "zh-cn", "game": "hk4e", "game_biz": "hk4e_cn"}
    assert spec.badge_params() == {"badge_uid": "100000001", "badge_region": "cn_gf01"}


def test_badge_params_requires_pair() -> None:
    assert EventSpec(id="x", url="y", badge_uid="1", badge_region="").badge_params() == {}
    assert EventSpec(id="x", url="y", badge_uid="", badge_region="cn_gf01").badge_params() == {}
    assert EventSpec(id="x", url="y").badge_params() == {}


def test_event_config_rejects_unsafe_id(tmp_home: Path) -> None:
    config = tmp_home / "config.toml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + EVENTS_FRAGMENT.replace('id = "e20261204album"', 'id = "../escape"'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_settings(config)


def test_event_config_rejects_half_badge_pair(tmp_home: Path) -> None:
    config = tmp_home / "config.toml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + EVENTS_FRAGMENT.replace('badge_region = "cn_gf01"', 'badge_region = ""'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_settings(config)


def test_event_config_rejects_duplicate_ids(tmp_home: Path) -> None:
    config = tmp_home / "config.toml"
    config.write_text(
        config.read_text(encoding="utf-8") + EVENTS_FRAGMENT + EVENTS_FRAGMENT,
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_settings(config)
