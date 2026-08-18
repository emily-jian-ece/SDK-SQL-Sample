"""本機 Mock 入口：用 mock-config.json 模擬訊息來源，跑 SamplePgSingleInsertApp。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("DB_SCHEMA_PATH", str((_ROOT / "db_schema.json").resolve()))

import neoedgex
from neoedgex import mock
from src.app import SamplePgSingleInsertApp


if __name__ == "__main__":
    config = mock.load_config(Path(__file__).with_name("mock-config.json"))
    neoedgex.new(SamplePgSingleInsertApp()).enable_mock(config).run()
