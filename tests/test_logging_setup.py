"""Tests for rotating file logging setup."""

from __future__ import annotations

import logging
from pathlib import Path

from lumina_control import logging_setup


def test_setup_logging_creates_file_and_records_debug(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(logging_setup, "resolve_log_dir", lambda: tmp_path)
    monkeypatch.setattr(logging_setup, "_LOG_PATH", None)

    log_file = logging_setup.setup_logging(console_debug=False)
    assert log_file == tmp_path / "lumina_control.log"

    test_logger = logging.getLogger("lumina_control.test_probe")
    test_logger.debug("probe-debug-entry")

    # Flush handlers before reading
    for h in logging.getLogger().handlers:
        h.flush()

    content = log_file.read_text(encoding="utf-8")
    assert "Lumina Control v" in content
    assert "probe-debug-entry" in content
