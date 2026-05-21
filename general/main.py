"""Sample 正式入口：只負責啟動 NeoEdgeX SDK。"""

from __future__ import annotations
import neoedgex
from src.app import SamplePgSingleInsertApp

if __name__ == "__main__":
    neoedgex.new(SamplePgSingleInsertApp()).run()