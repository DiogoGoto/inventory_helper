from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "inventory.db"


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
    def save_scan(
        self,
        raw_text: str,
        provider: str,
        barcode_data: Any,
        product_info: dict[str, Any],
    ) -> int:
        import dataclasses

        barcode_json = json.dumps(dataclasses.asdict(barcode_data)) if barcode_data else "{}"
        product_json = json.dumps(product_info, ensure_ascii=False)

        raw_blob: dict[str, Any] = {}
        if barcode_data:
            raw_blob["barcode_data"] = dataclasses.asdict(barcode_data)
        if product_info:
            raw_blob["product_info"] = product_info
        raw_json = json.dumps(raw_blob, ensure_ascii=False)

        part_number = product_info.get("manufacturer_product_number") or raw_text
        supplier = ""
        if barcode_data:
            supplier = barcode_data.supplier_part_number or ""
        category = (product_info.get("category") or {}).get("Name", "")
        product_url = product_info.get("product_url") or ""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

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
        product_json = json.dumps(product_info, ensure_ascii=False)
        part_number = product_info.get("manufacturer_product_number") or ""
        category = (product_info.get("category") or {}).get("Name", "")
        product_url = product_info.get("product_url") or ""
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
