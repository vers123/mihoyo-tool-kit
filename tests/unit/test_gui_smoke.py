"""GUI 冒烟测试（offscreen 平台）。

覆盖 v2 声明的 GUI 关键路径，作为 ``gui/`` 的回归护栏：

* 导航由 CLI 命令注册表派生，50 条命令恰好各有一个页面入口；
* 主窗口可构建，标题带版本号，导航项与页面一一对应；
* 主题调色板与样式表可用，系统深浅色探测不抛异常；
* ``TaskController`` 能把任务放到后台线程执行并回传结果；
* 协作式取消可中断长任务。

CI 环境没有显示设备，统一使用 Qt ``offscreen`` 平台插件；若运行环境缺少 Qt 依赖
（例如 ubuntu 未装 ``libegl1``，``import PySide6`` 会抛 ImportError），整个模块跳过
而不是失败 —— 注意 pytest 8.2 起 ``importorskip`` 不再吞掉这类 ImportError，故这里
显式捕获。
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable

import pytest

# offscreen 必须在导入 PySide6 / 创建 QApplication 之前设置
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except ImportError as exc:  # pragma: no cover - 取决于运行环境
    pytest.skip(f"PySide6 不可用：{exc}", allow_module_level=True)

from mihoyo_toolkit import __version__
from mihoyo_toolkit.cli.registry import CommandRegistry, registry
from mihoyo_toolkit.core.exceptions import GuiError
from mihoyo_toolkit.gui import MainWindow, theme
from mihoyo_toolkit.gui.controllers import TaskController
from mihoyo_toolkit.gui.nav import build_nav
from mihoyo_toolkit.gui.widgets import LogViewer
from mihoyo_toolkit.gui.workers import _SignalStream
from mihoyo_toolkit.utils import har_site_status

#: 等待后台线程信号的最长秒数
TIMEOUT_SECONDS = 20.0


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    """创建（或复用）QApplication；平台插件不可用时跳过整个模块。"""
    try:
        app = QApplication.instance() or QApplication([])
    except Exception as exc:  # pragma: no cover - 取决于运行环境
        pytest.skip(f"Qt 平台不可用：{exc}")
    return app  # type: ignore[no-any-return]


def _spin_until(qt_app: QApplication, predicate: Callable[[], bool]) -> bool:
    """自旋事件循环直到条件成立或超时。"""
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        qt_app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qt_app.processEvents()
    return predicate()


# ---------------------------------------------------------------------- #
#  导航：由命令注册表派生（无需 Qt 平台）
# ---------------------------------------------------------------------- #
def test_nav_entries_cover_registry_exactly() -> None:
    """每条注册命令恰好被一个页面负责，标题与顺序取自注册表。"""
    entries = build_nav()
    covered = [key for entry in entries for key in entry.commands]
    expected = [cmd.key for cmd in registry.all()]

    assert sorted(covered) == sorted(expected)
    assert len(covered) == len(set(covered))

    groups = list(registry.by_group())
    assert entries[0].title == groups[0]
    assert "TXT 过滤" in [entry.title for entry in entries]


def test_build_nav_rejects_unmapped_group() -> None:
    """注册表出现未登记的分组时抛出 GuiError，而不是静默少一个入口。"""
    reg = CommandRegistry()
    reg.register(key="unknown.thing", label="未知命令", description="", group="未知分组")(
        lambda: None
    )

    with pytest.raises(GuiError):
        build_nav(reg)


# ---------------------------------------------------------------------- #
#  Qt 相关
# ---------------------------------------------------------------------- #
def test_main_window_builds_and_matches_nav(qt_app: QApplication) -> None:
    """主窗口可构建，导航项与页面栈一一对应，切换导航会切页。"""
    window = MainWindow()
    try:
        assert __version__ in window.windowTitle()
        assert window.nav_list.count() == len(window.nav_entries)
        assert window.content_stack.count() == window.nav_list.count()
        assert window.content_stack.currentIndex() == 0

        window.nav_list.setCurrentRow(3)
        assert window.content_stack.currentIndex() == 3
        assert window.statusBar().currentMessage() == f"当前：{window.nav_entries[3].title}"
    finally:
        window.close()


def test_theme_palettes_and_stylesheet(qt_app: QApplication) -> None:
    """浅色 / 深色调色板与样式表可用，系统主题探测返回布尔值。"""
    assert theme.LIGHT is not theme.DARK
    assert theme.app_stylesheet()
    assert isinstance(theme.detect_system_dark(), bool)

    theme.apply_to_application(qt_app)
    window = MainWindow()
    try:
        window.apply_theme()
    finally:
        window.close()


def test_har_page_shows_site_urls_and_opens_page(qt_app: QApplication, monkeypatch) -> None:
    """HAR 页面展示各站点页面地址，选中行后可打开该地址。"""
    from mihoyo_toolkit.gui.pages import har as har_page

    opened: list[str] = []

    class _FakeDesktopServices:
        @staticmethod
        def openUrl(url) -> None:
            opened.append(url.toString())

    monkeypatch.setattr(har_page, "QDesktopServices", _FakeDesktopServices)

    page = har_page.HarPage()
    try:
        assert page.table_model.rowCount() == len(har_site_status())
        page.table.setCurrentIndex(page.table_model.index(0, 0))
        page._open_site_page()
    finally:
        page.deleteLater()

    assert opened and opened[0].startswith("https://")


def test_events_page_table_selection_and_refresh(qt_app: QApplication) -> None:
    """活动页表格可按行选择活动，并能刷新回配置对应的清单。"""
    from mihoyo_toolkit.gui.pages.events import EventRow, EventsPage

    page = EventsPage()
    try:
        assert page.table_model is page.event_model
        assert page.event_model.columnCount() == len(EventsPage.HEADERS)
        page.event_model.set_rows(
            [
                EventRow(
                    event_id="e-demo",
                    enabled=True,
                    parser="album",
                    source="browser",
                    fetched_at="2026-12-08 01:00:00",
                    chapters=2,
                    assets=3,
                    next_open="-",
                    page_url="https://example.com",
                )
            ]
        )
        page.table.selectRow(0)
        assert page._selected_event_ids() == ["e-demo"]
        page._refresh_list()
        assert page.event_model.rowCount() == 0
    finally:
        page.deleteLater()


def test_worker_runs_task_in_background(qt_app: QApplication) -> None:
    """TaskController 在后台线程执行任务并回传返回值。"""
    controller = TaskController()
    results: list[object] = []
    controller.finished.connect(results.append)

    assert controller.run(lambda: 41 + 1, label="冒烟") is True
    assert _spin_until(qt_app, lambda: not controller.is_running)
    assert results == [42]


def test_worker_cooperative_cancellation(qt_app: QApplication) -> None:
    """协作式取消：请求中断后长任务以 cancelled 信号结束。"""
    controller = TaskController()
    cancelled: list[bool] = []
    controller.cancelled.connect(lambda: cancelled.append(True))

    def _long_task() -> None:
        for _ in range(2000):
            print("tick")
            time.sleep(0.005)

    assert controller.run(_long_task, label="可取消") is True
    controller.stop()

    assert _spin_until(qt_app, lambda: bool(cancelled))
    assert _spin_until(qt_app, lambda: not controller.is_running)


def test_signal_stream_separates_progress_and_log_lines() -> None:
    """回车输出作为进度更新，普通换行仍作为日志行。"""
    messages: list[str] = []
    progress: list[str] = []
    stream = _SignalStream(messages.append, progress.append, lambda: False)

    stream.write("\r微博抓取：5%")
    stream.flush()
    stream.write("\r微博抓取：6%\r微博抓取：7%")
    stream.flush()
    stream.write("第一行\r\n第二行\n")
    stream.flush()

    assert progress == ["微博抓取：5%", "微博抓取：6%", "微博抓取：7%"]
    assert messages == ["第一行", "第二行"]


def test_log_viewer_replaces_progress_line(qt_app: QApplication, monkeypatch) -> None:
    """连续进度刷新只显示一行，且不会写入持久化 GUI 日志。"""
    from mihoyo_toolkit.gui import widgets

    persisted: list[str] = []
    monkeypatch.setattr(widgets, "append_gui_log", persisted.append)
    viewer = LogViewer()

    viewer.append_log("开始抓取")
    viewer.update_progress("微博抓取：5%")
    viewer.update_progress("微博抓取：6%")
    viewer.append_log("抓取完成")

    assert viewer.toPlainText().splitlines() == [
        "开始抓取",
        "微博抓取：6%",
        "抓取完成",
    ]
    assert persisted == ["开始抓取", "抓取完成"]


# ---------------------------------------------------------------------- #
#  首页与主题切换
# ---------------------------------------------------------------------- #
def test_home_is_first_page_and_has_cards(qt_app: QApplication) -> None:
    """首页固定为第 0 页，卡片数量 = 除首页外的导航项数量。"""
    from mihoyo_toolkit.gui.pages.home import HomeCard, HomePage

    window = MainWindow()
    try:
        assert window.nav_entries[0].title == "首页"
        assert isinstance(window._pages[0], HomePage)

        home = window._pages[0]
        assert isinstance(home, HomePage)
        cards = home.findChildren(HomeCard)
        assert len(cards) == len(window.nav_entries) - 1
        assert all(card.isVisible() or card.parent() is not None for card in cards)
    finally:
        window.close()


def test_home_card_click_navigates(qt_app: QApplication) -> None:
    """点击首页卡片跳转到对应导航行。"""
    from mihoyo_toolkit.gui.pages.home import HomeCard, HomePage

    window = MainWindow()
    try:
        home = window._pages[0]
        assert isinstance(home, HomePage)
        window.select_page(0)
        assert window.content_stack.currentIndex() == 0

        cards = home.findChildren(HomeCard)
        assert cards
        cards[0].clicked.emit()

        assert window.content_stack.currentIndex() == 1
    finally:
        window.close()


def test_theme_segments_switch_mode(qt_app: QApplication, tmp_path) -> None:
    """点击顶栏主题分段切换模式、刷新调色板并写入状态文件。"""
    from mihoyo_toolkit.gui import ui_state

    window = MainWindow()
    try:
        dark_button = window._theme_buttons["dark"]
        dark_button.click()

        assert theme.current_mode() == "dark"
        assert theme.current() is theme.DARK
        assert ui_state.load_theme_mode() == "dark"

        window._theme_buttons["light"].click()
        assert theme.current_mode() == "light"
        assert theme.current() is theme.LIGHT
    finally:
        theme.set_mode(theme.DEFAULT_MODE)
        window.close()


def test_theme_switch_defers_log_rerender(qt_app: QApplication, monkeypatch) -> None:
    """切主题时日志重着色延后执行，点击立即返回。"""
    window = MainWindow()
    calls: list[int] = []
    monkeypatch.setattr(window, "apply_theme", lambda: calls.append(1))
    theme.set_mode("light")

    try:
        window._theme_buttons["dark"].click()
        assert calls == []  # 同步路径不做日志重绘

        qt_app.processEvents()
        assert calls == [1]
    finally:
        theme.set_mode(theme.DEFAULT_MODE)
        window.close()


def test_theme_switch_same_mode_is_noop(qt_app: QApplication, monkeypatch) -> None:
    """重复点击当前主题不做任何重绘。"""
    window = MainWindow()
    calls: list[str] = []
    monkeypatch.setattr(theme, "apply_to_application", lambda *a, **k: calls.append("apply"))
    theme.set_mode("light")

    try:
        window._on_theme_mode("light")
        assert calls == []
    finally:
        theme.set_mode(theme.DEFAULT_MODE)
        window.close()
