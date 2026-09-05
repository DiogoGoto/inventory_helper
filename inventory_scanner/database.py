from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "inventory.db"

_UNPRINTABLE_TRANSLATION = {c: " " for c in range(0x00, 0x20)}
_UNPRINTABLE_TRANSLATION[0x7F] = " "


def _sanitize_text(value: str) -> str:
    """Strip control characters so no non-printable chars reach the DB."""
    return value.translate(_UNPRINTABLE_TRANSLATION)


def _sanitize_json_value(value: Any) -> Any:
    """Recursively strip control characters from JSON-able values."""
    if isinstance(value, str):
        return _sanitize_text(value)
    if isinstance(value, dict):
        return {k: _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(v) for v in value]
    return value


class Database:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_schema()

    # -- connection per thread -----------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(str(self._db_path))
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn = conn
        return conn

    # -- schema --------------------------------------------------------------
    def _init_schema(self) -> None:
        self._conn().executescript(
            """
            CREATE TABLE IF NOT EXISTS scans (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp       TEXT    NOT NULL,
                raw_text        TEXT    NOT NULL,
                provider        TEXT    NOT NULL DEFAULT '',
                part_number     TEXT    NOT NULL DEFAULT '',
                supplier        TEXT    NOT NULL DEFAULT '',
                category        TEXT    NOT NULL DEFAULT '',
                product_url     TEXT    NOT NULL DEFAULT '',
                quantity_on_hand INTEGER NOT NULL DEFAULT 0,
                barcode_json    TEXT    NOT NULL DEFAULT '{}',
                product_json    TEXT    NOT NULL DEFAULT '{}',
                raw_json        TEXT    NOT NULL DEFAULT '{}',
                created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        # Migrate existing DBs that lack new columns
        cursor = self._conn().execute("PRAGMA table_info(scans)")
        existing_cols = {row["name"] for row in cursor.fetchall()}
        if "product_url" not in existing_cols:
            self._conn().execute("ALTER TABLE scans ADD COLUMN product_url TEXT NOT NULL DEFAULT ''")
        if "quantity_on_hand" not in existing_cols:
            self._conn().execute("ALTER TABLE scans ADD COLUMN quantity_on_hand INTEGER NOT NULL DEFAULT 0")
        if "raw_json" not in existing_cols:
            self._conn().execute("ALTER TABLE scans ADD COLUMN raw_json TEXT NOT NULL DEFAULT '{}'")
        self._conn().commit()

    # -- CRUD ----------------------------------------------------------------
    @staticmethod
    def _resolve_part_number(
        product_info: dict[str, Any],
        barcode_data: Any,
        raw_text: str,
    ) -> str:
        def _clean(value: Any) -> str:
            value = value or ""
            s = str(value)
            if not s or s.startswith("[)") or "\x1d" in s:
                return ""
            return s

        pi = product_info or {}

        name = _clean(pi.get("manufacturer_product_number"))
        if not name and barcode_data is not None:
            name = _clean(getattr(barcode_data, "supplier_part_number", ""))
        if not name:
            name = _clean(pi.get("digi_key_part_number"))
        if not name and barcode_data is not None:
            name = _clean(getattr(barcode_data, "digikey_part_number", ""))
        if not name and barcode_data is not None:
            name = _clean(getattr(barcode_data, "customer_part_number", ""))
        return name or raw_text

    def save_scan(
        self,
        raw_text: str,
        provider: str,
        barcode_data: Any,
        product_info: dict[str, Any],
        timestamp: str | None = None,
    ) -> int:
        import dataclasses

        product_info = _sanitize_json_value(product_info) or {}
        if barcode_data is not None:
            barcode_dict = _sanitize_json_value(dataclasses.asdict(barcode_data))
        else:
            barcode_dict = {}

        barcode_json = json.dumps(barcode_dict, ensure_ascii=False)
        product_json = json.dumps(product_info, ensure_ascii=False)

        raw_blob: dict[str, Any] = {}
        if barcode_dict:
            raw_blob["barcode_data"] = barcode_dict
        if product_info:
            raw_blob["product_info"] = product_info
        raw_json = json.dumps(raw_blob, ensure_ascii=False)

        raw_text = _sanitize_text(raw_text)
        part_number = _sanitize_text(self._resolve_part_number(product_info, barcode_data, raw_text))
        supplier = ""
        if barcode_data:
            supplier = _sanitize_text(barcode_data.supplier_part_number or "")
        category = _sanitize_text((product_info.get("category") or {}).get("Name", ""))
        product_url = _sanitize_text(product_info.get("product_url") or "")
        timestamp = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cur = self._conn().execute(
            """
            INSERT INTO scans (timestamp, raw_text, provider, part_number, supplier, category, product_url, barcode_json, product_json, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (timestamp, raw_text, provider, part_number, supplier, category, product_url, barcode_json, product_json, raw_json),
        )
        self._conn().commit()
        return cur.lastrowid  # type: ignore[return-value]

    def update_scan(
        self,
        scan_id: int,
        product_info: dict[str, Any],
        quantity_on_hand: int,
    ) -> bool:
        product_info = _sanitize_json_value(product_info) or {}
        product_json = json.dumps(product_info, ensure_ascii=False)
        part_number = _sanitize_text(self._resolve_part_number(product_info, None, ""))
        category = _sanitize_text((product_info.get("category") or {}).get("Name", ""))
        product_url = _sanitize_text(product_info.get("product_url") or "")
        cur = self._conn().execute(
            """
            UPDATE scans
            SET product_json = ?, part_number = ?, category = ?, product_url = ?, quantity_on_hand = ?
            WHERE id = ?
            """,
            (product_json, part_number, category, product_url, quantity_on_hand, scan_id),
        )
        self._conn().commit()
        return cur.rowcount > 0

    def load_history(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM scans ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        result = []
        for row in rows:
            result.append(self._row_to_dict(row))
        return result

    def get_scan(self, scan_id: int) -> dict[str, Any] | None:
        row = self._conn().execute(
            "SELECT * FROM scans WHERE id = ?", (scan_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_dict(row)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "timestamp": row["timestamp"],
            "raw_text": row["raw_text"],
            "provider": row["provider"],
            "part_number": row["part_number"],
            "supplier": row["supplier"],
            "category": row["category"],
            "product_url": row["product_url"],
            "quantity_on_hand": row["quantity_on_hand"],
            "barcode_data": json.loads(row["barcode_json"]),
            "product_info": json.loads(row["product_json"]),
            "raw_data": json.loads(row["raw_json"]),
        }

    def delete_scan(self, scan_id: int) -> bool:
        cur = self._conn().execute("DELETE FROM scans WHERE id = ?", (scan_id,))
        self._conn().commit()
        return cur.rowcount > 0