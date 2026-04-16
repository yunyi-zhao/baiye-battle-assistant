"""
自动更新模块。

启动时检查GitHub Releases最新版本：
1. 请求 GitHub API 获取最新 release 信息
2. 比较版本号（语义化版本 x.y.z）
3. 如果有新版本，弹窗提示用户是否更新
4. 用户确认后下载新exe并替换当前程序

设计要点：
- 更新检查在后台线程中进行，不阻塞UI
- 下载进度在弹窗中显示
- 下载完成后提示用户重启
- 网络错误静默处理（不影响正常使用）
"""

import json
import os
import sys
import tempfile
import shutil
import logging
from pathlib import Path
from typing import Optional
from urllib.request import urlopen, Request
from urllib.error import URLError

from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QProgressBar,
    QPushButton, QHBoxLayout, QMessageBox
)

logger = logging.getLogger(__name__)


class UpdateChecker(QThread):
    """后台线程检查更新"""
    update_available = pyqtSignal(str, str, str)  # (new_version, download_url, release_notes)
    check_failed = pyqtSignal()  # 检查失败（静默）
    no_update = pyqtSignal()  # 已是最新

    def __init__(self, current_version: str, api_url: str):
        super().__init__()
        self.current_version = current_version
        self.api_url = api_url

    def run(self):
        """请求GitHub API检查最新版本"""
        try:
            req = Request(self.api_url, headers={"User-Agent": "BaiyeBattleAssistant"})
            with urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())

            latest_version = data.get("tag_name", "").lstrip("v")
            if not latest_version:
                self.check_failed.emit()
                return

            # 比较版本号
            if self._is_newer(latest_version, self.current_version):
                # 查找Windows exe资产
                download_url = ""
                for asset in data.get("assets", []):
                    name = asset.get("name", "").lower()
                    if name.endswith(".exe") and ("win" in name or "client" in name or "助手" in name):
                        download_url = asset.get("browser_download_url", "")
                        break

                if not download_url and data.get("assets"):
                    # 如果没找到明确的exe，取第一个exe
                    for asset in data.get("assets", []):
                        if asset.get("name", "").lower().endswith(".exe"):
                            download_url = asset.get("browser_download_url", "")
                            break

                release_notes = data.get("body", "")[:500]  # 截取前500字符
                self.update_available.emit(latest_version, download_url, release_notes)
            else:
                self.no_update.emit()

        except Exception as e:
            logger.debug("检查更新失败（不影响使用）: %s", e)
            self.check_failed.emit()

    @staticmethod
    def _is_newer(latest: str, current: str) -> bool:
        """语义化版本比较"""
        try:
            latest_parts = [int(x) for x in latest.split(".")]
            current_parts = [int(x) for x in current.split(".")]
            return latest_parts > current_parts
        except (ValueError, AttributeError):
            return False


class UpdateDownloader(QThread):
    """后台线程下载更新"""
    progress = pyqtSignal(int)  # 下载进度百分比
    finished = pyqtSignal(str)  # 下载完成，参数为保存路径
    error = pyqtSignal(str)  # 下载失败

    def __init__(self, url: str, save_path: str):
        super().__init__()
        self.url = url
        self.save_path = save_path

    def run(self):
        try:
            req = Request(self.url, headers={"User-Agent": "BaiyeBattleAssistant"})
            with urlopen(req, timeout=60) as resp:
                total = int(resp.headers.get("Content-Length", 0))
                downloaded = 0
                chunk_size = 65536

                with open(self.save_path, "wb") as f:
                    while True:
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            self.progress.emit(int(downloaded * 100 / total))

            self.finished.emit(self.save_path)
        except Exception as e:
            self.error.emit(str(e))


class UpdateDialog(QDialog):
    """更新提示弹窗，含下载进度"""
    def __init__(self, new_version: str, download_url: str, release_notes: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("发现新版本")
        self.setFixedSize(400, 250)
        self.download_url = download_url
        self.new_version = new_version

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"发现新版本: v{new_version}"))
        if release_notes:
            notes_label = QLabel(release_notes[:200])
            notes_label.setWordWrap(True)
            notes_label.setStyleSheet("color: #888;")
            layout.addWidget(notes_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("")
        layout.addWidget(self.status_label)

        btn_layout = QHBoxLayout()
        self.update_btn = QPushButton("立即更新")
        self.update_btn.clicked.connect(self._start_download)
        self.skip_btn = QPushButton("跳过")
        self.skip_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.update_btn)
        btn_layout.addWidget(self.skip_btn)
        layout.addLayout(btn_layout)

        self._downloader = None

    def _start_download(self):
        if not self.download_url:
            self.status_label.setText("未找到下载链接，请手动更新")
            return

        self.update_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_label.setText("下载中...")

        # 下载到临时目录
        current_exe = sys.executable
        save_dir = Path(current_exe).parent
        save_path = str(save_dir / f"百业战助手_v{self.new_version}.exe")

        self._downloader = UpdateDownloader(self.download_url, save_path)
        self._downloader.progress.connect(self.progress_bar.setValue)
        self._downloader.finished.connect(self._on_download_finished)
        self._downloader.error.connect(self._on_download_error)
        self._downloader.start()

    def _on_download_finished(self, path: str):
        self.status_label.setText(f"下载完成: {path}")
        self.progress_bar.setValue(100)
        QMessageBox.information(self, "更新完成",
            f"新版本已下载到:\n{path}\n\n请关闭当前程序后运行新版本。")
        self.accept()

    def _on_download_error(self, error: str):
        self.status_label.setText(f"下载失败: {error}")
        self.update_btn.setEnabled(True)


def check_for_updates(parent=None) -> UpdateChecker:
    """
    启动后台更新检查。返回 UpdateChecker 线程对象。
    调用方连接其信号来处理结果。
    """
    from app.version import VERSION, GITHUB_API_URL

    checker = UpdateChecker(VERSION, GITHUB_API_URL)

    def on_update_available(new_ver, url, notes):
        dialog = UpdateDialog(new_ver, url, notes, parent)
        dialog.exec()

    checker.update_available.connect(on_update_available)
    checker.start()
    return checker
