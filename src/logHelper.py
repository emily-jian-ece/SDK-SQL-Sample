from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional


_LOG_NAME_DATE_RE = re.compile(r"^(?P<prefix>.+)-(?P<ymd>\d{4}-\d{2}-\d{2})\.log$")
_DEFAULT_LOG_DIR = Path("logs")
_DEFAULT_LOG_FILE_PREFIX = "app"


def _today_ymd() -> str:
    return date.today().isoformat()


def _safe_mkdir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _cleanup_old_daily_logs(log_dir: Path, *, prefix: str, keep_files: int) -> None:
    """只保留最近 keep_files 個日誌檔（依檔名日期排序），只處理符合 {prefix}-YYYY-MM-DD.log。"""
    if keep_files <= 0:
        return
    keep_files = int(keep_files)
    if not log_dir.exists():
        return

    candidates: list[Path] = []
    for p in log_dir.iterdir():
        if not p.is_file():
            continue
        m = _LOG_NAME_DATE_RE.match(p.name)
        if not m or m.group("prefix") != prefix:
            continue
        try:
            date.fromisoformat(m.group("ymd"))
        except ValueError:
            continue
        candidates.append(p)

    candidates.sort(key=lambda x: x.name, reverse=True)
    for p in candidates[keep_files:]:
        try:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        except Exception:
            pass


@dataclass(frozen=True)
class LogConfig:
    log_dir: Path
    prefix: str = "app"
    keep_files: int = 5
    level: int = logging.INFO


class DailyFileHandler(logging.Handler):
    """每天一個檔案：{prefix}-YYYY-MM-DD.log，跨日自動切換並清理舊檔。"""

    def __init__(self, cfg: LogConfig):
        super().__init__(level=cfg.level)
        self._cfg = cfg
        self._current_ymd: Optional[str] = None
        self._fh: Optional[logging.FileHandler] = None
        _safe_mkdir(self._cfg.log_dir)
        _cleanup_old_daily_logs(self._cfg.log_dir, prefix=self._cfg.prefix, keep_files=self._cfg.keep_files)

    def _ensure_file(self) -> None:
        ymd = _today_ymd()
        if self._fh is not None and self._current_ymd == ymd:
            return

        if self._fh is not None:
            try:
                self._fh.close()
            finally:
                self._fh = None

        _safe_mkdir(self._cfg.log_dir)
        _cleanup_old_daily_logs(self._cfg.log_dir, prefix=self._cfg.prefix, keep_files=self._cfg.keep_files)

        log_path = self._cfg.log_dir / f"{self._cfg.prefix}-{ymd}.log"
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setLevel(self.level)
        if self.formatter is not None:
            fh.setFormatter(self.formatter)
        self._fh = fh
        self._current_ymd = ymd

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._ensure_file()
            if self._fh is None:
                return
            self._fh.emit(record)
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        try:
            if self._fh is not None:
                self._fh.close()
        finally:
            self._fh = None
            self._current_ymd = None
            super().close()


def setup_daily_file_logging(
    *,
    log_dir: str | os.PathLike[str] | None = None,
    filename_prefix: str = _DEFAULT_LOG_FILE_PREFIX,
    level: int = logging.INFO,
    keep_files: int = 5,
    with_console: bool = True,
) -> None:

    if log_dir is None:
        log_dir = os.getenv("LOG_DIR") or str(_DEFAULT_LOG_DIR)

    dir_path = Path(log_dir).expanduser()
    dir_path.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level)

    marker = f"DailyFileHandler:{dir_path.resolve()}:{filename_prefix}:{keep_files}"
    for h in root.handlers:
        if getattr(h, "_daily_marker", None) == marker:
            return

    fmt = logging.Formatter(
        fmt="%(asctime)s %(levelname)s %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = DailyFileHandler(
        LogConfig(
            log_dir=dir_path,
            prefix=filename_prefix,
            keep_files=keep_files,
            level=level,
        )
    )
    setattr(file_handler, "_daily_marker", marker)
    file_handler.setFormatter(fmt)
    file_handler.setLevel(level)
    root.addHandler(file_handler)

    if with_console:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        stream_handler.setLevel(level)
        setattr(stream_handler, "_daily_marker", marker + ":console")
        root.addHandler(stream_handler)
