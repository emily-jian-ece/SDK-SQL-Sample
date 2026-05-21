"""Sample 邏輯：NeoEdgeX SDK + PostgreSQL 連線池，逐筆 INSERT（無 batch/無 timer/無 schema 驗證）。

規格重點：
- 不在應用層檢查 msg.data 是否符合 db_schema.json 或節點 input 定義
- 直接嘗試 INSERT；由 DB 約束（型別/NOT NULL/CHECK/FK/UNIQUE…）決定成功/失敗
- INSERT 失敗時，取 DB 回傳錯誤文字，透過 ctx.report_error 回報給 SDK
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import neoedgex
import psycopg2
import psycopg2.extras
from psycopg2 import sql
from psycopg2.pool import SimpleConnectionPool
from src.logHelper import setup_daily_file_logging

def _load_schema_doc() -> dict[str, Any]:
    default_path = Path("/db_schema.json")
    schema_path = Path(os.environ.get("DB_SCHEMA_PATH", str(default_path))).expanduser().resolve()
    return json.loads(schema_path.read_text(encoding="utf-8"))


def _db_config_from_doc(doc: dict[str, Any]) -> dict[str, Any]:

    def pick(env: str, key: str) -> Any:
        v = os.environ.get(env)
        if v is not None and str(v).strip():
            return v
        return doc.get(key)

    host = pick("DB_HOST", "host")
    port = pick("DB_PORT", "port")
    name = pick("DB_NAME", "name")
    user = pick("DB_USER", "user")
    password = pick("DB_PASSWORD", "password")

    if host is None or port is None or name is None or user is None or password is None:
        raise ValueError("DB connection config is missing (host/port/name/user/password)")

    return {
        "host": host,
        "port": int(port),
        "dbname": name,
        "user": user,
        "password": password,
    }


def _insert_spec_from_doc(doc: dict[str, Any]) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    table = doc.get("table")
    table_name = str(table.get("name")).strip()
    if not table_name:
        raise ValueError("schema doc missing table.name")

    fields = table.get("fields")
    if not isinstance(fields, list) or not fields:
        raise ValueError("schema doc missing table.fields[]")

    direct_cols: list[str] = []
    raw_keys: list[str] = []
    for f in fields:
        if not isinstance(f, dict):
            continue
        k = str(f.get("payload_field") or "").strip()
        if not k:
            continue
        if bool(f.get("store_in_raw_data", False)):
            raw_keys.append(k)
        else:
            direct_cols.append(k)

    return table_name, tuple(direct_cols), tuple(raw_keys)


class SamplePgSingleInsertApp:
    def handle(self, ctx: neoedgex.NodeEnv) -> None:
        log = ctx.logger()
        setup_daily_file_logging(with_console=False)

        try:
            doc = _load_schema_doc()
            db_config = _db_config_from_doc(doc)
            table_name, direct_cols, raw_keys = _insert_spec_from_doc(doc)
        except Exception as exc:
            log.error("initialization error: %s", exc)
            init_code = getattr(neoedgex, "CodeInitializationError", neoedgex.CodeProcessError)
            ctx.report_error(init_code, exc)
            return

        minconn = int(os.environ.get("MINCONN") or doc.get("minconn") or 1)
        maxconn = int(os.environ.get("MAXCONN") or doc.get("maxconn") or 5)
        if maxconn < minconn:
            maxconn = minconn

        try:
            pool = SimpleConnectionPool(minconn, maxconn, **db_config)
        except Exception as exc:
            log.error("DB pool init failed: %s", exc)
            init_code = getattr(neoedgex, "CodeInitializationError", neoedgex.CodeProcessError)
            ctx.report_error(init_code, exc)
            return

        insert_columns: tuple[str, ...] = direct_cols
        raw_data_enabled = bool(raw_keys)
        if raw_data_enabled:
            insert_columns = (*direct_cols, "raw_data")

        insert_sql = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier(table_name),
            sql.SQL(", ").join(sql.Identifier(c) for c in insert_columns),
            sql.SQL(", ").join(sql.Placeholder() for _ in insert_columns),
        )

        try:
            for msg in ctx.messages():
                if ctx.context().is_set():
                    break

                params: tuple[Any, ...] = tuple(msg.data.get(c) for c in direct_cols)
                if raw_data_enabled:
                    raw_d = {k: msg.data.get(k) for k in raw_keys if msg.data.get(k) is not None}
                    raw_param = psycopg2.extras.Json(raw_d) if raw_d else None
                    params = (*params, raw_param)
                conn = pool.getconn()
                try:
                    try:
                        with conn.cursor() as cur:
                            cur.execute(insert_sql, params)
                        conn.commit()
                        log.debug("INSERT success for payload: %s", params)
                    except psycopg2.Error as exc:
                        conn.rollback()
                        log.error("INSERT failed for payload %s: %s", params, exc)
                        ctx.report_error(neoedgex.CodeProcessError, exc)
                finally:
                    pool.putconn(conn)
        finally:
            try:
                pool.closeall()
            except Exception:
                pass
