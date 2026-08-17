from __future__ import annotations

import json
import logging
import os
import queue
import sys
import threading
import dataclasses
from datetime import datetime
from pathlib import Path
from typing import Any

import dotenv

try:
    import serial
    from serial.tools import list_ports
except Exception:  # pragma: no cover - optional dependency
    serial = None
    list_ports = None

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QPalette, QColor, QFont, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QStatusBar,
    QCheckBox,
    QComboBox,
    QFrame,
    QTextEdit,
    QDialog,
    QDialogButtonBox,
    QSpinBox,
    QMessageBox,
)

from inventory_scanner.info_requester import InfoRequester
from inventory_scanner.scanner import DigiKeyBarcodeData, Scanner
from inventory_scanner.database import Database


DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)


# ---------------------------------------------------------------------------
# Helper functions (unchanged signatures — tests depend on these)
# ---------------------------------------------------------------------------
def parse_input_text(raw_text: str) -> DigiKeyBarcodeData:
    raw_text = (raw_text or "").strip()
    if not raw_text:
        return DigiKeyBarcodeData(raw_text="")

    try:
        return DigiKeyBarcodeData.from_raw_text(raw_text)
    except Exception as exc:  # pragma: no cover - defensive fallback
        logging.warning("Falling back to plain text barcode parsing: %s", exc)
        return DigiKeyBarcodeData(raw_text=raw_text)


def _to_serializable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, dict):
        return {str(key): _to_serializable(item) for key, item in value.items()}

    if hasattr(value, "__dict__"):
        return {str(key): _to_serializable(item) for key, item in vars(value).items() if not key.startswith("_")}

    if isinstance(value, (list, tuple, set)):
        return [_to_serializable(item) for item in value]

    return str(value)


def resolve_lookup_part_number(raw_text: str, barcode_data: DigiKeyBarcodeData | None = None) -> str:
    barcode_data = barcode_data or parse_input_text(raw_text)
    candidate = (barcode_data.digikey_part_number or "").strip()
    if candidate:
        logging.debug("Resolved lookup part number from data_matrix data: %s", candidate)
        return candidate

    try:
        candidate = DigiKeyBarcodeData.from_raw_text(raw_text).digikey_part_number
    except Exception:
        candidate = None
        logging.warning("Failed to extract Digi-Key part number from raw text: %s", raw_text)
    if candidate:
        logging.debug("Resolved lookup from data matrix data: %s", candidate)
        return candidate

    cleaned = (raw_text or "").strip()
    if cleaned:
        logging.debug("Resolved lookup part number from cleaned raw text: %s", cleaned)
        return cleaned
    return ""


def normalize_product_info(product_info: Any) -> dict[str, Any]:
    if product_info is None:
        return {}
    return _to_serializable(product_info)


def build_scan_payload(raw_text: str, product_info: dict[str, Any] | None) -> dict[str, Any]:
    barcode_data = parse_input_text(raw_text)
    product_info_dict = normalize_product_info(product_info)
    payload = {
        "barcode_data": {
            "raw_text": barcode_data.raw_text,
            "iso_15434_header": barcode_data.iso_15434_header,
            "format_code": barcode_data.format_code,
            "customer_part_number": barcode_data.customer_part_number,
            "supplier_part_number": barcode_data.supplier_part_number,
            "digikey_part_number": barcode_data.digikey_part_number,
            "purchase_order": barcode_data.purchase_order,
            "sales_order_number": barcode_data.sales_order_number,
            "invoice_number": barcode_data.invoice_number,
            "date_code": barcode_data.date_code,
            "lot_code": barcode_data.lot_code,
            "packing_list_number": barcode_data.packing_list_number,
            "country_of_origin": barcode_data.country_of_origin,
            "quantity": barcode_data.quantity or 1,
            "label_type": barcode_data.label_type,
            "part_id": barcode_data.part_id,
            "not_used": barcode_data.not_used,
            "barcode_padding": barcode_data.barcode_padding,
            "extra_fields": barcode_data.extra_fields,
        },
        "product_info": product_info_dict,
    }

    if product_info_dict:
        payload["barcode_data"]["digikey_part_number"] = product_info_dict.get("digi_key_part_number") or payload["barcode_data"]["digikey_part_number"]
        payload["barcode_data"]["supplier_part_number"] = product_info_dict.get("manufacturer_product_number") or payload["barcode_data"]["supplier_part_number"]

    if not payload["barcode_data"]["digikey_part_number"]:
        payload["barcode_data"]["digikey_part_number"] = resolve_lookup_part_number(raw_text, barcode_data)

    return payload


def save_scan_result(payload: dict[str, Any], output_dir: Path | None = None) -> Path:
    output_dir = output_dir or DEFAULT_DATA_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = output_dir / f"{timestamp}.product_info.json"
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    return output_path


def _list_serial_ports() -> list[str]:
    if serial is None or list_ports is None:
        return []

    try:
        return [port.device for port in list_ports.comports() if getattr(port, "device", None)]
    except Exception as exc:  # pragma: no cover - defensive fallback
        logging.warning("Unable to enumerate serial ports: %s", exc)
        return []


class SerialInputReader(threading.Thread):
    def __init__(self, port: str, baud_rate: int, incoming_queue: queue.Queue[str], stop_event: threading.Event):
        super().__init__(daemon=True)
        self.port = port
        self.baud_rate = baud_rate
        self.incoming_queue = incoming_queue
        self.stop_event = stop_event
        self.scanner = Scanner(port, baud_rate=baud_rate)

    def run(self) -> None:
        if serial is None:
            self.incoming_queue.put("pyserial is not installed")
            return

        try:
            while not self.stop_event.is_set():
                try:
                    barcode_data = self.scanner.read_barcode()
                except Exception as exc:  # pragma: no cover - runtime-only
                    logging.warning("Serial read failed for %s: %s", self.port, exc)
                    break

                if barcode_data is None:
                    continue

                payload = barcode_data.raw_text
                if payload:
                    self.incoming_queue.put(payload)
        except Exception as exc:  # pragma: no cover - runtime-only
            self.incoming_queue.put(f"Serial connection failed: {exc}")
            logging.warning("Unable to read from serial port %s: %s", self.port, exc)
        finally:
            try:
                self.scanner.serial.close()
            except Exception:
                pass

    def stop(self) -> None:
        self.stop_event.set()

    def change_port(self, new_port: str) -> None:
        self.scanner.change_port(new_port)
        self.port = new_port


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def _lookup_product(part_number: str, provider: str = "digikey") -> dict[str, Any] | None:
    logging.debug("Looking up product for part number: %s (provider: %s)", part_number, provider)

    if provider == "mouser":
        api_key = os.getenv("MOUSER_API_KEY")
        if not api_key:
            return None
        from inventory_scanner.mouser_requester import MouserRequester
        requester = MouserRequester(api_key)
        return requester.get_product_info(part_number)

    # Default: DigiKey
    client_id = os.getenv("CLIENT_ID")
    client_secret = os.getenv("CLIENT_SECRET")
    if not client_id or not client_secret:
        return None

    requester = InfoRequester(client_id, client_secret)
    return requester.get_product_info(part_number)


# ---------------------------------------------------------------------------
# Edit dialog
# ---------------------------------------------------------------------------
class EditDialog(QDialog):
    def __init__(self, parent: QWidget, entry: dict[str, Any]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Scan")
        self.resize(600, 400)
        self.entry = entry
        self.product_info: dict[str, Any] = dict(entry.get("product_info") or {})

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        grid = QGridLayout()
        grid.setSpacing(6)

        fields = [
            ("Part Number:", entry.get("part_number", "")),
            ("Raw Text:", entry.get("raw_text", "")),
            ("Provider:", entry.get("provider", "")),
            ("Supplier:", entry.get("supplier", "")),
            ("Category:", entry.get("category", "")),
        ]
        self._read_only_fields: list[QLineEdit] = []
        for i, (label, value) in enumerate(fields):
            lbl = QLabel(label)
            lbl.setFont(QFont("Helvetica", 10, QFont.Bold))
            grid.addWidget(lbl, i, 0)
            line = QLineEdit(value)
            line.setReadOnly(True)
            line.setFont(QFont("Consolas", 10))
            grid.addWidget(line, i, 1)
            self._read_only_fields.append(line)

        layout.addLayout(grid)

        # Editable product info fields
        edit_label = QLabel("Editable Fields")
        edit_label.setFont(QFont("Helvetica", 10, QFont.Bold))
        layout.addWidget(edit_label)

        edit_grid = QGridLayout()
        edit_grid.setSpacing(6)

        self.edit_manufacturer = QLineEdit(self.product_info.get("manufacturer_product_number", ""))
        self.edit_digikey = QLineEdit(self.product_info.get("digi_key_part_number", ""))
        self.edit_product_url = QLineEdit(self.product_info.get("product_url", ""))
        self.edit_datasheet = QLineEdit(self.product_info.get("datasheet_url", ""))

        edit_rows = [
            ("Manufacturer Part:", self.edit_manufacturer),
            ("DigiKey Part:", self.edit_digikey),
            ("Product URL:", self.edit_product_url),
            ("Datasheet:", self.edit_datasheet),
        ]
        for i, (label_text, field) in enumerate(edit_rows):
            lbl = QLabel(label_text)
            lbl.setFont(QFont("Helvetica", 10))
            edit_grid.addWidget(lbl, i, 0)
            field.setFont(QFont("Consolas", 10))
            edit_grid.addWidget(field, i, 1)

        layout.addLayout(edit_grid)

        # Quantity on hand
        qty_row = QHBoxLayout()
        qty_lbl = QLabel("Quantity on Hand:")
        qty_lbl.setFont(QFont("Helvetica", 10, QFont.Bold))
        qty_row.addWidget(qty_lbl)
        self.qty_spin = QSpinBox()
        self.qty_spin.setRange(0, 999999)
        self.qty_spin.setValue(entry.get("quantity_on_hand", 0))
        self.qty_spin.setFont(QFont("Consolas", 10))
        qty_row.addWidget(self.qty_spin)
        qty_row.addStretch()
        layout.addLayout(qty_row)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_updated_data(self) -> tuple[dict[str, Any], int]:
        self.product_info["manufacturer_product_number"] = self.edit_manufacturer.text()
        self.product_info["digi_key_part_number"] = self.edit_digikey.text()
        self.product_info["product_url"] = self.edit_product_url.text()
        self.product_info["datasheet_url"] = self.edit_datasheet.text()
        return self.product_info, self.qty_spin.value()


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class InventoryWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Inventory Scanner")
        self.resize(1200, 880)

        self.history: list[dict[str, Any]] = []
        self.db = Database()
        self.serial_queue: queue.Queue[str] = queue.Queue()
        self.serial_thread: SerialInputReader | None = None
        self.serial_stop_event = threading.Event()

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top bar (green, controls) ---
        top_bar = QFrame()
        top_bar.setObjectName("topbar")
        top_bar.setStyleSheet(
            "#topbar { background-color: #dcecd7; }"
            "#topbar QLabel { color: #333333; }"
        )
        top_bar_layout = QHBoxLayout(top_bar)
        top_bar_layout.setContentsMargins(12, 10, 12, 10)
        top_bar_layout.setSpacing(10)

        top_bar_layout.addWidget(QLabel("COM port"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(140)
        self.port_combo.currentTextChanged.connect(self._on_port_changed)
        top_bar_layout.addWidget(self.port_combo)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self._on_refresh_ports)
        top_bar_layout.addWidget(self.refresh_btn)

        self.serial_checkbox = QCheckBox("Serial scanner")
        self.serial_checkbox.setChecked(True)
        self.serial_checkbox.stateChanged.connect(self._on_serial_toggle)
        top_bar_layout.addWidget(self.serial_checkbox)

        top_bar_layout.addWidget(QLabel("Provider"))
        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["digikey", "mouser"])
        self.provider_combo.setMinimumWidth(100)
        top_bar_layout.addWidget(self.provider_combo)

        top_bar_layout.addStretch()

        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setFont(QFont("Helvetica", 10, QFont.Bold))
        self.scan_btn.clicked.connect(self._on_submit)
        top_bar_layout.addWidget(self.scan_btn)

        root_layout.addWidget(top_bar)

        # --- Content ---
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(12, 12, 12, 12)
        content_layout.setSpacing(8)
        root_layout.addWidget(content, stretch=1)

        # Input row
        input_row = QHBoxLayout()
        self.part_input = QLineEdit()
        self.part_input.setPlaceholderText("Scan or type a part number...")
        self.part_input.setFont(QFont("Helvetica", 14))
        self.part_input.setMinimumHeight(40)
        self.part_input.returnPressed.connect(self._on_submit)
        input_row.addWidget(self.part_input, stretch=1)

        content_layout.addLayout(input_row)

        # Scan history table
        self.history_table = QTableWidget(0, 5)
        self.history_table.setHorizontalHeaderLabels(["Name", "Supplier", "Qty", "Time", "Actions"])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.history_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.history_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.history_table.setColumnWidth(2, 80)
        self.history_table.setColumnWidth(3, 100)
        self.history_table.setColumnWidth(4, 180)
        self.history_table.setFixedHeight(180)
        self.history_table.itemSelectionChanged.connect(self._on_history_selected)
        content_layout.addWidget(self.history_table)

        # Raw data display
        self.raw_data = QTextEdit()
        self.raw_data.setReadOnly(True)
        self.raw_data.setFont(QFont("Consolas", 11))
        self.raw_data.setPlaceholderText("No scan yet.\nScan a part number to begin.")
        content_layout.addWidget(self.raw_data, stretch=1)

        # Export row
        export_row = QHBoxLayout()
        self.export_btn = QPushButton("Export to XLSX")
        self.export_btn.clicked.connect(self._on_export_xlsx)
        export_row.addWidget(self.export_btn)
        export_row.addStretch()
        content_layout.addLayout(export_row)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready")

        # Serial queue polling
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll_serial_queue)
        self._poll_timer.start(100)

        # Init
        self._refresh_ports()
        self._load_history_from_db()

    # -- Helpers -----------------------------------------------------------
    def _set_status(self, text: str) -> None:
        self.status_bar.showMessage(text)

    def _load_history_from_db(self) -> None:
        self.history = self.db.load_history(limit=50)
        self._refresh_history_table()

    def _update_raw_data(self, product_info: dict[str, Any], barcode_data: Any = None) -> None:
        blob = {}
        if barcode_data:
            if hasattr(barcode_data, "__dataclass_fields__"):
                blob["barcode_data"] = dataclasses.asdict(barcode_data)
            elif isinstance(barcode_data, dict):
                blob["barcode_data"] = barcode_data
        if product_info:
            blob["product_info"] = product_info
        self.raw_data.setPlainText(json.dumps(blob, indent=2) if blob else "")

    def _clear_raw_data(self) -> None:
        self.raw_data.setPlainText("")

    def _refresh_ports(self) -> None:
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        ports = _list_serial_ports()
        if ports:
            self.port_combo.addItems(ports)
        self.port_combo.blockSignals(False)

    def _refresh_history_table(self) -> None:
        self.history_table.setRowCount(len(self.history))
        for row_idx, entry in enumerate(self.history):
            barcode_data = entry.get("barcode_data") or {}
            product_info = entry.get("product_info") or {}
            part = product_info.get("manufacturer_product_number") or entry.get("raw_text", "")
            supplier = barcode_data.get("supplier_part_number", "") if isinstance(barcode_data, dict) else (barcode_data.supplier_part_number if barcode_data else "")
            qty = str(entry.get("quantity_on_hand", 0))
            self.history_table.setItem(row_idx, 0, QTableWidgetItem(part))
            self.history_table.setItem(row_idx, 1, QTableWidgetItem(supplier))
            self.history_table.setItem(row_idx, 2, QTableWidgetItem(qty))
            self.history_table.setItem(row_idx, 3, QTableWidgetItem(entry.get("timestamp", "")))

            # Actions widget
            actions = QWidget()
            actions_layout = QHBoxLayout(actions)
            actions_layout.setContentsMargins(4, 2, 4, 2)
            actions_layout.setSpacing(4)

            product_url = entry.get("product_url", "") or product_info.get("product_url", "")
            scan_id = entry.get("id")
            is_db_entry = scan_id is not None

            if product_url:
                link_btn = QPushButton("Link")
                link_btn.setFixedHeight(24)
                link_btn.clicked.connect(lambda _, url=product_url: QDesktopServices.openUrl(QUrl(url)))
                actions_layout.addWidget(link_btn)

            if is_db_entry:
                edit_btn = QPushButton("Edit")
                edit_btn.setFixedHeight(24)
                edit_btn.clicked.connect(lambda _, idx=row_idx: self._on_edit_row(idx))
                actions_layout.addWidget(edit_btn)

                del_btn = QPushButton("Delete")
                del_btn.setFixedHeight(24)
                del_btn.clicked.connect(lambda _, idx=row_idx: self._on_delete_row(idx))
                actions_layout.addWidget(del_btn)

            actions_layout.addStretch()
            self.history_table.setCellWidget(row_idx, 4, actions)

    # -- Event handlers ----------------------------------------------------
    def _on_submit(self) -> None:
        query = self.part_input.text().strip()
        if not query:
            self._set_status("Enter a part number to search")
            return

        barcode_data = parse_input_text(query)
        lookup_part_number = resolve_lookup_part_number(query, barcode_data)
        self._set_status("Looking up product...")
        QApplication.processEvents()

        try:
            product_info = _lookup_product(lookup_part_number, self.provider_combo.currentText())
        except Exception as exc:  # pragma: no cover - UI feedback path
            product_info = None
            self._set_status(f"Lookup failed: {exc}")

        if product_info is None:
            self._update_raw_data({}, barcode_data)
            self._set_status(f"Lookup failed: {lookup_part_number or query}")
            return

        payload = build_scan_payload(query, product_info)
        save_scan_result(payload, Path("data/scanned_results"))

        provider = self.provider_combo.currentText()
        self.db.save_scan(raw_text=query, provider=provider, barcode_data=barcode_data, product_info=normalize_product_info(product_info))
        self._load_history_from_db()

        product_info_dict = normalize_product_info(product_info)
        self._update_raw_data(product_info_dict, barcode_data)
        self._refresh_history_table()
        self._set_status(f"Lookup complete: {product_info_dict.get('manufacturer_product_number') or query}")
        self.part_input.clear()
        self.part_input.setFocus()

    def _on_history_selected(self) -> None:
        rows = self.history_table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        if 0 <= row < len(self.history):
            entry = self.history[row]
            product_info_dict = entry.get("product_info") or {}
            barcode_data = entry.get("barcode_data")
            self._update_raw_data(product_info_dict, barcode_data)
            self._set_status(f"Viewing: {entry.get('raw_text', '')}")

    def _on_refresh_ports(self) -> None:
        self._refresh_ports()
        self._set_status("Ports refreshed")

    def _on_edit_row(self, row_idx: int) -> None:
        if row_idx >= len(self.history):
            return
        entry = self.history[row_idx]
        dlg = EditDialog(self, entry)
        if dlg.exec() == QDialog.Accepted:
            updated_info, qty = dlg.get_updated_data()
            scan_id = entry.get("id")
            if scan_id is not None:
                self.db.update_scan(scan_id, updated_info, qty)
                self._load_history_from_db()
                self._set_status(f"Updated scan #{scan_id}")

    def _on_delete_row(self, row_idx: int) -> None:
        if row_idx >= len(self.history):
            return
        entry = self.history[row_idx]
        scan_id = entry.get("id")
        if scan_id is None:
            return
        part = entry.get("part_number") or entry.get("raw_text", "")
        reply = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Delete scan for \"{part}\"?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.db.delete_scan(scan_id)
            self._load_history_from_db()
            self._set_status(f"Deleted scan #{scan_id}")

    def _on_port_changed(self, _text: str) -> None:
        self._restart_serial()

    def _on_serial_toggle(self, _state: int) -> None:
        self._restart_serial()

    def _restart_serial(self) -> None:
        if self.serial_thread is not None and self.serial_thread.is_alive():
            self.serial_stop_event.set()
            self.serial_thread.stop()
            self.serial_thread.join(timeout=0.5)
            self.serial_thread = None

        port = self.port_combo.currentText().strip()
        serial_enabled = self.serial_checkbox.isChecked()

        if serial_enabled and port:
            self.serial_stop_event = threading.Event()
            self.serial_thread = SerialInputReader(port, 9600, self.serial_queue, self.serial_stop_event)
            self.serial_thread.start()
            self._set_status(f"Listening on {port}")
        elif serial_enabled:
            self._set_status("Select a COM port to listen for serial scanner input")

    def _on_export_xlsx(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Export to XLSX", "", "Excel Files (*.xlsx)")
        if not path:
            return
        self._set_status("Exporting to XLSX...")
        QApplication.processEvents()
        try:
            self._export_xlsx(path)
            self._set_status(f"Exported to {path}")
        except Exception as exc:
            self._set_status(f"Export failed: {exc}")

    def _export_rows(self) -> list[dict[str, Any]]:
        rows = self.db.load_history(limit=10000)
        export = []
        for entry in rows:
            pi = entry.get("product_info") or {}
            bd = entry.get("barcode_data") or {}
            export.append({
                "Name": pi.get("manufacturer_product_number") or entry.get("raw_text", ""),
                "Supplier": bd.get("supplier_part_number", "") if isinstance(bd, dict) else "",
                "Qty on Hand": entry.get("quantity_on_hand", 0),
                "Provider": entry.get("provider", ""),
                "Category": entry.get("category", ""),
                "Product URL": entry.get("product_url", ""),
                "Timestamp": entry.get("timestamp", ""),
                "Raw Data": json.dumps(entry.get("raw_data", {}), ensure_ascii=False),
            })
        return export

    def _export_xlsx(self, path: str) -> None:
        from openpyxl import Workbook
        rows = self._export_rows()
        wb = Workbook()
        ws = wb.active
        ws.title = "Scans"
        if rows:
            ws.append(list(rows[0].keys()))
            for row in rows:
                ws.append(list(row.values()))
        wb.save(path)

    def _poll_serial_queue(self) -> None:
        while True:
            try:
                payload = self.serial_queue.get_nowait()
            except queue.Empty:
                break

            if not payload:
                continue

            if isinstance(payload, str) and payload.startswith("Serial connection failed"):
                self._set_status(payload)
                continue

            if isinstance(payload, str) and payload.startswith("pyserial"):
                self._set_status(payload)
                continue

            self.part_input.setText(payload)
            self._set_status("Serial scanner input received")
            self._on_submit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.serial_thread is not None and self.serial_thread.is_alive():
            self.serial_stop_event.set()
            self.serial_thread.stop()
            self.serial_thread.join(timeout=0.5)
        event.accept()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def run() -> None:
    dotenv.load_dotenv()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(240, 240, 240))
    palette.setColor(QPalette.Base, QColor(255, 255, 255))
    palette.setColor(QPalette.Text, QColor(0, 0, 0))
    palette.setColor(QPalette.Button, QColor(240, 240, 240))
    palette.setColor(QPalette.ButtonText, QColor(0, 0, 0))
    app.setPalette(palette)

    window = InventoryWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    run()
