"""
服务端程序入口。

默认启动 PyQt6 GUI 管理界面。
使用 --no-gui 参数可退回纯命令行模式（原有行为）。

用法：
    python -m app.server_main                      # GUI 模式（默认）
    python -m app.server_main --no-gui             # 命令行模式
    python -m app.server_main --no-gui --password PW
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

# 确保项目根目录在 sys.path 中，支持打包后和直接运行两种场景
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="百业战协同助手 - 服务端",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        default=False,
        help="以纯命令行模式启动，不显示 GUI 窗口。",
    )
    parser.add_argument(
        "--password",
        metavar="PASSWORD",
        default=os.environ.get("ROOM_PASSWORD", ""),
        help="设置房间密码（也可通过环境变量 ROOM_PASSWORD 指定）。"
             "留空或不指定则不启用密码保护。仅在 --no-gui 模式下生效。",
    )
    return parser.parse_args()


def _run_cli(room_password: str) -> None:
    """纯命令行模式：直接调用 asyncio 主函数（原有行为）。"""
    from app.version import VERSION
    from server.main import main

    print("=" * 40)
    print(f"  百业战协同助手 - 服务端 v{VERSION}")
    print("=" * 40)
    if room_password:
        print("  [密码保护] 已启用")
    else:
        print("  [密码保护] 未启用（无密码）")
    print("=" * 40)

    try:
        asyncio.run(main(room_password=room_password))
    except KeyboardInterrupt:
        print("\n服务端已停止")


def _run_gui() -> None:
    """GUI 模式：启动 PyQt6 服务端管理界面。"""
    from app.server_gui import run_gui
    run_gui()


if __name__ == "__main__":
    args = _parse_args()

    if args.no_gui:
        _run_cli(room_password=args.password)
    else:
        _run_gui()
