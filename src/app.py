"""Sample 邏輯：NeoEdgeX SDK + PostgreSQL 連線池，逐筆 INSERT。

規格重點：
- 以 msg.to_dict() 讀取 SDK 依 input schema 解碼後的 Python 值
- 不在應用層驗證欄位是否符合 db_schema.json；直接嘗試 INSERT，由 DB 約束決定成敗
- 初始化失敗時 report_error(CodeInitializationError) 後 ctx.stop()
- INSERT 失敗時 rollback，並以 ctx.report_error(CodeProcessError) 回報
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


def _json_safe(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _insert_params(
    data: dict[str, Any],
    direct_cols: tuple[str, ...],
    raw_keys: tuple[str, ...],
) -> tuple[Any, ...]:
    params: tuple[Any, ...] = tuple(data.get(c) for c in direct_cols)
    if raw_keys:
        raw_d = {
            k: _json_safe(data[k])
            for k in raw_keys
            if k in data and data[k] is not None
        }
        raw_param = psycopg2.extras.Json(raw_d) if raw_d else None
        params = (*params, raw_param)
    return params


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
            ctx.report_error(neoedgex.CodeInitializationError, exc)
            ctx.stop()
            return

        minconn = int(os.environ.get("MINCONN") or doc.get("minconn") or 1)
        maxconn = int(os.environ.get("MAXCONN") or doc.get("maxconn") or 5)
        if maxconn < minconn:
            maxconn = minconn

        try:
            pool = SimpleConnectionPool(minconn, maxconn, **db_config)
        except Exception as exc:
            log.error("DB pool init failed: %s", exc)
            ctx.report_error(neoedgex.CodeInitializationError, exc)
            ctx.stop()
            return

        insert_columns: tuple[str, ...] = direct_cols
        if raw_keys:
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

                data = msg.to_dict()
                params = _insert_params(data, direct_cols, raw_keys)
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
