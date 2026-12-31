"""Feedback log bundler & GitHub Issue helper (with automatic privacy sanitization)."""

from __future__ import annotations

import copy
import json
import logging
import platform
import subprocess
import sys
import urllib.parse
import webbrowser
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__
from .controller import DisplayManager
from .logging_setup import get_log_file_path

_logger = logging.getLogger(__name__)

# Project links
GITHUB_REPO_URL = "https://github.com/Hermi-Mire/lumina_control"
GITHUB_ISSUES_NEW_URL = f"{GITHUB_REPO_URL}/issues/new"
SPONSOR_URL = f"{GITHUB_REPO_URL}#sponsor"
APP_LICENSE = "MIT License"


def sanitize_config_for_feedback(config_dict: dict) -> dict:
    """Redact private webhook tokens while keeping diagnostic parameters intact."""
    cleaned = copy.deepcopy(config_dict)
    ad = cleaned.get("adaptive")
    if isinstance(ad, dict):
        if ad.get("smart_home_webhook_url"):
            ad["smart_home_webhook_url"] = "<REDACTED>"
    return cleaned


def create_feedback_bundle(manager: DisplayManager) -> Path:
    """Bundle logs, fresh diagnostics, and sanitized config.json into a timestamped zip."""
    log_file = get_log_file_path()
    log_dir = log_file.parent
    log_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_path = log_dir / f"LuminaControl_feedback_{ts}.zip"

    diag_text = manager.format_diagnostics()
    sanitized_cfg = sanitize_config_for_feedback(manager.config.to_dict())

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("diagnose_latest.txt", diag_text.encode("utf-8"))
        zf.writestr(
            "config_sanitized.json",
            json.dumps(sanitized_cfg, indent=2, ensure_ascii=False).encode("utf-8"),
        )
        if log_file.exists():
            zf.write(log_file, arcname=log_file.name)
        # Include most recent rotated backup if present
        backup1 = log_dir / f"{log_file.name}.1"
        if backup1.exists():
            zf.write(backup1, arcname=backup1.name)

    _logger.info("Created feedback bundle: %s", zip_path)
    return zip_path


def build_github_issue_url(manager: DisplayManager, bundle_path: Path) -> str:
    """Build a pre-filled GitHub New Issue URL with OS, version, and hardware summary."""
    mons = manager.list_monitors(include_hidden=True)
    mon_lines = [
        f"- {m.raw_name} | GPU: `{m.gpu_name}` | 模式: `{m.active_backend.label}`"
        for m in mons
    ]
    body = (
        f"### 环境信息\n"
        f"- **Lumina Control 版本**: v{__version__}\n"
        f"- **操作系统**: {platform.system()} {platform.version()}\n"
        f"- **显示器拓扑**:\n"
        + ("\n".join(mon_lines) if mon_lines else "- (无)")
        + f"\n\n### 问题描述 / 功能建议\n"
        f"（请在此描述你遇到的问题或建议）\n\n"
        f"### 调试日志附件\n"
        f"> 请将自动为你定位的压缩包 `{bundle_path.name}` 直接拖入此编辑框上传。\n"
    )
    params = urllib.parse.urlencode(
        {
            "title": f"[反馈] v{__version__} - ",
            "body": body,
        }
    )
    return f"{GITHUB_ISSUES_NEW_URL}?{params}"


def reveal_file_in_explorer(path: Path) -> None:
    """Reveal the generated feedback zip in Windows Explorer or macOS Finder."""
    try:
        resolved = str(path.resolve())
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", resolved])
        elif sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{resolved}"])
        else:
            subprocess.Popen(["xdg-open", str(path.resolve().parent)])
    except Exception as exc:
        _logger.warning("Failed to reveal %s in file manager: %r", path, exc)


def open_feedback_issue(manager: DisplayManager) -> tuple[Path, str]:
    """Bundle logs, select the zip in Explorer, and open the pre-filled GitHub Issue page."""
    bundle = create_feedback_bundle(manager)
    url = build_github_issue_url(manager, bundle)
    reveal_file_in_explorer(bundle)
    try:
        webbrowser.open(url)
    except Exception as exc:
        _logger.warning("Failed to open browser for %s: %r", url, exc)
    return bundle, url
