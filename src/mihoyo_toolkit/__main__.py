"""双模式入口：交互菜单 / 非交互参数 / GUI。

* ``mihoyo-toolkit``            → :func:`main`（无参数时进入交互菜单）
* ``mihoyo-toolkit-gui``        → :func:`gui_main`（等价 ``main(["--gui"])``）
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from . import __version__
from .cli import Menu
from .core import Storage, get_path_manager, get_settings
from .exporters import export_news_excel, generate_json_feed, generate_rss_feed
from .scrapers import run_news
from .utils import (
    check_and_migrate,
    format_har_report,
    get_har_welcome_text,
    run_filter,
    setup_console_log,
    setup_logger,
    update_har_files,
)


def _build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        prog="mihoyo-toolkit",
        description="米游社工具箱 —— 米游社 / 微博 / 米哈游四站点新闻数据抓取与提取工具",
    )
    parser.add_argument("--gui", action="store_true", help="启动图形界面")
    parser.add_argument(
        "--fetch",
        choices=["genshin", "genshin_en", "zzz", "starrail", "all"],
        help="非交互抓取新闻（API 直连，不启动浏览器）",
    )
    parser.add_argument("--export-excel", action="store_true", help="导出新闻到 Excel")
    parser.add_argument(
        "--export-feed",
        choices=["rss", "json"],
        help="导出 RSS / JSON Feed",
    )
    parser.add_argument("--count", action="store_true", help="显示 SQLite 各游戏条数")
    parser.add_argument("--filter", action="store_true", help="运行 TXT 过滤")
    parser.add_argument("--migrate", action="store_true", help="运行数据迁移")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="清理缓存（__pycache__ / 构建产物 / 日志 / dev 缓存）",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="配合 --clean 跳过确认（供构建脚本调用）",
    )
    parser.add_argument(
        "--har",
        action="store_true",
        help="检查并更新 HAR 文件（清理旧 HAR，列出各站点当前生效文件）",
    )
    parser.add_argument(
        "--event",
        metavar="ID[,ID...]|all",
        help="实时抓取活动页（config.toml 中的活动 ID，可逗号分隔，或 all）",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="配合 --event：不启动浏览器，仅用 MIHOYO_EVENT_TOKEN 直连接口",
    )
    parser.add_argument(
        "--event-har",
        nargs=2,
        metavar=("ID", "HAR"),
        help="显式离线导入活动 HAR（不联网，不伪装为实时抓取）",
    )
    parser.add_argument(
        "--event-repair",
        action="store_true",
        help="备份数据库后，用本地资源文件修复活动资源元数据",
    )
    parser.add_argument("--version", action="store_true", help="打印版本号")
    return parser


def _cleanup_har_on_startup() -> None:
    """启动时按 ``[har].cleanup_on_startup`` 清理 har/ 下的旧 HAR 文件。"""
    settings = get_settings()
    if not settings.har.cleanup_on_startup:
        return
    report = update_har_files(keep=settings.har.keep_files)
    if report.removed:
        print(
            f"[HAR] 已清理旧 HAR 文件 {len(report.removed)} 个"
            f"（每个目录保留最新 {settings.har.keep_files} 个自动文件及最新手动文件）"
        )


def _run_har_update() -> None:
    """清理旧 HAR 并打印各站点当前生效文件。"""
    report = update_har_files(keep=get_settings().har.keep_files)
    print("\n".join(format_har_report(report)))


def _run_fetch(target: str) -> None:
    """执行新闻抓取：``all`` 时逐站点增量抓取。"""
    games = list(get_settings().sources.news.keys()) if target == "all" else [target]
    for game in games:
        new = run_news(game, incremental=True)
        print(f"[{game}] 新增 {new} 条")


def _run_count() -> None:
    """打印 SQLite 各游戏新闻条数。"""
    with Storage() as store:
        counts = store.count_all()
    if not counts:
        print("[提示] 数据库暂无新闻数据")
        return
    for game, count in counts.items():
        print(f"  {game}: {count}")
    print(f"  合计: {sum(counts.values())}")


def _run_events(target: str, *, use_http: bool = False) -> int:
    """执行实时活动抓取，逐活动输出成功/失败摘要；有失败即返回非 0。"""
    from .core.exceptions import MihoyoError
    from .scrapers.events import format_run_result, run_all_events, run_events

    try:
        if target.strip().lower() == "all":
            batch = run_all_events(use_http=use_http)
            if not batch.results:
                print("[错误] 未配置启用的活动（检查 [[sources.events]].enabled）")
                return 1
        else:
            event_ids = [part.strip() for part in target.split(",") if part.strip()]
            if not event_ids:
                print("[错误] 请提供活动 ID 或 all")
                return 1
            batch = run_events(event_ids, use_http=use_http)
    except MihoyoError as exc:
        print(f"\n[错误] {exc}")
        return 1
    for result in batch.results:
        print(format_run_result(result))
    print(f"[汇总] 成功 {len(batch.snapshots)} 个，失败 {len(batch.failures)} 个")
    return 0 if not batch.failures else 1


def _run_event_har(event_id: str, har_path: str) -> int:
    """显式离线导入 HAR；不联网，时间与来源如实标记。"""
    from .core.exceptions import MihoyoError
    from .scrapers.events import import_event_har, snapshot_summary

    try:
        snapshot = import_event_har(event_id, har_path)
    except MihoyoError as exc:
        print(f"\n[错误] {exc}")
        return 1
    print(f"[离线导入] {snapshot_summary(snapshot)}")
    return 0


def _run_event_repair() -> int:
    """显式修复活动资源元数据（先备份数据库）。"""
    from .core.exceptions import MihoyoError
    from .scrapers.events import repair_event_data

    try:
        report = repair_event_data()
    except MihoyoError as exc:
        print(f"\n[错误] {exc}")
        return 1
    if report.backup_path is not None:
        print(f"[备份] {report.backup_path}")
    print(
        f"[修复] 检查 {report.checked} 条，更新 {report.updated} 条，"
        f"缺失本地文件 {len(report.missing_files)} 条"
    )
    for missing in report.missing_files:
        print(f"  - {missing}")
    return 0 if not report.missing_files else 1


def _dispatch(args: argparse.Namespace) -> int:
    """执行非交互动作（``--version`` 已在 :func:`main` 中零副作用处理）。"""
    if args.gui:
        from .gui import launch_gui  # 延迟导入：仅 GUI 模式需要 Qt 依赖

        launch_gui()
        return 0

    if args.fetch:
        _run_fetch(args.fetch)
        return 0

    if args.export_excel:
        path = export_news_excel()
        print(f"[完成] 已导出 Excel: {get_path_manager().relative(path)}")
        return 0

    if args.export_feed:
        path = generate_rss_feed() if args.export_feed == "rss" else generate_json_feed()
        print(f"[完成] 已导出 Feed: {get_path_manager().relative(path)}")
        return 0

    if args.count:
        _run_count()
        return 0

    if args.filter:
        run_filter()
        return 0

    if args.migrate:
        check_and_migrate()
        print("[完成] 数据迁移检查结束（详情见日志）")
        return 0

    if args.clean:
        from .cli import commands

        commands.system_clean(assume_yes=args.yes)
        return 0

    if args.har:
        _run_har_update()
        return 0

    if args.event_har:
        return _run_event_har(args.event_har[0], args.event_har[1])

    if args.event_repair:
        return _run_event_repair()

    if args.event:
        return _run_events(args.event, use_http=args.http)

    return 0


def _has_action(args: argparse.Namespace) -> bool:
    """是否指定了任意非交互动作。"""
    return bool(
        args.gui
        or args.fetch
        or args.export_excel
        or args.export_feed
        or args.count
        or args.filter
        or args.migrate
        or args.clean
        or args.har
        or args.event_har
        or args.event_repair
        or args.event
    )


def _sweep_temp_on_startup() -> None:
    """清理系统 Temp 下超龄的本项目临时目录（进程被强杀时的兜底）。"""
    from .core.temp import sweep_stale_temp

    try:
        removed = sweep_stale_temp()
    except Exception as exc:  # pragma: no cover - 环境相关，清理失败不应阻塞启动
        print(f"[WARN] 清理临时目录失败: {exc}")
        return
    if removed:
        print(f"[TEMP] 已清理 {removed} 个陈旧临时目录")


def main(argv: Sequence[str] | None = None) -> int:
    """程序主入口，返回退出码。"""
    # 先解析参数：--version / --help 这类纯查询不应创建 data/logs/har 目录，
    # 也不应触发 HAR 清理等副作用
    args = _build_parser().parse_args(argv)

    if args.version:
        # 版本查询零副作用：不装日志、不建目录、不清理 HAR
        print(f"米游社工具箱 v{__version__}")
        return 0

    setup_console_log()
    setup_logger()
    get_path_manager().ensure_dirs()
    _sweep_temp_on_startup()

    # 启动时自动备份并执行无损 schema 迁移；破坏性数据修复由 --event-repair 显式执行。
    try:
        with Storage():
            pass
    except Exception as exc:
        from .core.exceptions import MihoyoError

        message = str(exc) if isinstance(exc, MihoyoError) else f"{type(exc).__name__}: {exc}"
        print(f"[错误] 数据库初始化/迁移失败: {message}")
        return 1

    # GUI 启动时由 gui.launch_gui() 清理（结果写入欢迎弹窗），--har 也会清理一次，
    # 故这两种模式跳过启动清理，避免重复扫描
    if not (args.gui or args.har):
        _cleanup_har_on_startup()

    if _has_action(args):
        return _dispatch(args)

    # 无参数：展示 HAR 指引后进入交互菜单
    print(get_har_welcome_text())
    try:
        input("\n按回车键进入交互菜单...")
    except (EOFError, KeyboardInterrupt):
        print("\n已取消")
        return 0

    from .cli import commands  # noqa: F401  导入以完成命令注册

    Menu().run()
    return 0


def gui_main() -> None:
    """GUI 脚本入口（``[project.gui-scripts]``）。"""
    raise SystemExit(main(["--gui"]))


if __name__ == "__main__":
    raise SystemExit(main())
