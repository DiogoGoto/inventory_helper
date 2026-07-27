from __future__ import annotations

import json
import logging
import os
import queue
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import dotenv
import PySimpleGUI as psg

try:
    import serial
    from serial.tools import list_ports
except Exception:  # pragma: no cover - optional dependency
    serial = None
    list_ports = None

from inventory_scanner.info_requester import InfoRequester
from inventory_scanner.scanner import DigiKeyBarcodeData, Scanner


DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)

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


def _extract_field_value(raw_text: str, field_id: str) -> str:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return ""

    normalized = DigiKeyBarcodeData.from_raw_text(cleaned).raw_text if False else cleaned
    try:
        normalized = DigiKeyBarcodeData.from_raw_text(cleaned).raw_text
    except Exception:
        normalized = cleaned

    normalized = normalized.replace("\x04", "")
    normalized = normalized.replace("\r", "").replace("\n", "")
    segments = [segment for segment in normalized.split("\x1d") if segment]
    for segment in segments:
        if segment.startswith(field_id):
            value = segment[len(field_id):].strip()
            if value:
                return value

    return ""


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

    if isinstance(product_info, dict):
        return _to_serializable(product_info)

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


def _refresh_serial_port_selector(window: psg.Window, selected_port: str | None = None) -> str:
    ports = _list_serial_ports()
    if selected_port and selected_port not in ports:
        ports = [selected_port] + ports

    if not ports:
        window["-COM-PORT-"].update(values=[""], value="")
        return ""

    chosen = selected_port or ports[0]
    window["-COM-PORT-"].update(values=ports, value=chosen)
    return chosen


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


def _create_window() -> psg.Window:
    psg.theme("DarkGrey13")
    layout = [
        [psg.Text("Inventory Scanner", font=("Segoe UI", 24, "bold"), pad=(0, (0, 8)))],
        [psg.Text("Scan or type a manufacturer or DigiKey part number", pad=(0, (0, 8)))],
        [psg.Text("Single-field workflow: keyboard entry or scanner input both resolve through the DigiKey part number", key="-HELP-", text_color="light green", pad=(0, (0, 6)))],
        [
            psg.InputText(
                key="-PART-",
                size=(50, 2),
                font=("Segoe UI", 18),
                enable_events=True,
                tooltip="Supports keyboard entry and scanner input",
            ),
            psg.Button("Scan", key="-SUBMIT-", size=(10, 2), bind_return_key=True, button_color=("white", "#2f6fed")),
        ],
        [
            psg.Text("COM port", pad=(0, (0, 4))),
            psg.Combo(values=[], key="-COM-PORT-", size=(16, 1), enable_events=True),
            psg.Checkbox("Read from serial scanner", key="-SERIAL-ENABLED-", default=True, enable_events=True),
            psg.Button("Refresh", key="-REFRESH-PORTS-", size=(8, 1)),
        ],
        [psg.Text("Press Enter to submit. Scanner input is decoded automatically.", text_color="gray", pad=(0, (0, 8)))],
        [
            psg.Column(
                [
                    [psg.Frame(
                        "Product Details",
                        [
                            [psg.Text("No scan yet", key="-TITLE-", font=("Segoe UI", 20, "bold"))],
                            [psg.Text("Scan a part number to begin", key="-STATUS-", text_color="light gray")],
                            [psg.Multiline("", key="-DETAILS-", expand_x=True, expand_y=True, size=(90, 18), disabled=True)],
                        ],
                        expand_x=True,
                        expand_y=True,
                        size=(900, 420),
                    )],
                ],
                expand_x=True,
                expand_y=True,
            ),
            psg.Column(
                [
                    [psg.Frame(
                        "Recent Scans",
                        [
                            [psg.Listbox(values=[], key="-HISTORY-", select_mode=psg.LISTBOX_SELECT_MODE_SINGLE, size=(30, 12), enable_events=True)],
                        ],
                        expand_x=True,
                    )],
                ],
                expand_x=True,
            ),
        ],
    ]
    return psg.Window("Inventory Scanner", layout, resizable=True, finalize=True, size=(1400, 850))


def _format_product_details(product_info: dict[str, Any] | None, raw_text: str, barcode_data: DigiKeyBarcodeData | None = None) -> str:
    product_info_dict = normalize_product_info(product_info)
    if not product_info_dict:
        return "No product data available yet."

    category = product_info_dict.get("category") or {}
    barcode_supplier = barcode_data.supplier_part_number if barcode_data is not None else None
    barcode_digikey = barcode_data.digikey_part_number if barcode_data is not None else None
    lines = [
        f"Manufacturer part: {product_info_dict.get('manufacturer_product_number') or barcode_supplier or raw_text}",
        f"DigiKey part: {product_info_dict.get('digi_key_part_number') or barcode_digikey or 'n/a'}",
        f"Category: {category.get('Name') or 'n/a'}",
        f"Product URL: {product_info_dict.get('product_url') or 'n/a'}",
        f"Datasheet: {product_info_dict.get('datasheet_url') or 'n/a'}",
        f"Photo: {product_info_dict.get('photo_url') or 'n/a'}",
        "",
        "Barcode data:",
    ]

    if barcode_data is not None:
        lines.append(f"- Raw: {barcode_data.raw_text[:80]}{'...' if len(barcode_data.raw_text) > 80 else ''}")
        lines.append(f"- Supplier part: {barcode_data.supplier_part_number or 'n/a'}")
        lines.append(f"- DigiKey part: {barcode_data.digikey_part_number or 'n/a'}")
        lines.append(f"- Quantity: {barcode_data.quantity or 'n/a'}")
        lines.append(f"- Country: {barcode_data.country_of_origin or 'n/a'}")

    lines.extend(["", "Parameters:"])

    for parameter in product_info_dict.get("parameters", []) or []:
        lines.append(
            f"- {parameter.get('ParameterText', '')}: {parameter.get('ValueText') or parameter.get('Value') or 'n/a'}"
        )

    if not product_info_dict.get("parameters"):
        lines.append("- No parameters returned")

    return "\n".join(lines)


def _lookup_product(part_number: str) -> dict[str, Any] | None:
    logging.debug("Looking up product for part number: %s", part_number)
    client_id = os.getenv("CLIENT_ID")
    client_secret = os.getenv("CLIENT_SECRET")
    if not client_id or not client_secret:
        return None

    requester = InfoRequester(client_id, client_secret)
    return requester.get_product_info(part_number)


def _refresh_history(window: psg.Window, history: list[dict[str, Any]]) -> None:
    values = [f"{item['raw_text']} • {item['timestamp']}" for item in history]
    window["-HISTORY-"].update(values=values)


def _submit_query(window: psg.Window, history: list[dict[str, Any]], query: str) -> bool:
    query = (query or "").strip()
    if not query:
        window["-STATUS-"].update("Enter a part number to search")
        return False

    barcode_data = parse_input_text(query)
    lookup_part_number = resolve_lookup_part_number(query, barcode_data)
    window["-STATUS-"].update("Looking up product...")
    window["-HELP-"].update("Resolving lookup through the DigiKey part number")
    window["-PART-"].set_focus()
    window.refresh()

    try:
        product_info = _lookup_product(lookup_part_number)
    except Exception as exc:  # pragma: no cover - UI feedback path
        product_info = None
        window["-STATUS-"].update(f"Lookup failed: {exc}")

    if product_info is None:
        window["-TITLE-"].update(barcode_data.supplier_part_number or lookup_part_number or query)
        window["-DETAILS-"].update(_format_product_details(None, query, barcode_data))
        window["-STATUS-"].update("Lookup failed. The input has been preserved so you can retry.")
        return False

    payload = build_scan_payload(query, product_info)
    save_scan_result(payload, Path("data/scanned_results"))

    entry = {
        "raw_text": query,
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "product_info": normalize_product_info(product_info),
        "barcode_data": barcode_data,
    }
    history[:] = [entry] + history[:7]

    product_info_dict = normalize_product_info(product_info)
    window["-TITLE-"].update(product_info_dict.get("manufacturer_product_number") or barcode_data.supplier_part_number or lookup_part_number or query)
    window["-DETAILS-"].update(_format_product_details(product_info_dict, query, barcode_data))
    window["-STATUS-"].update("Lookup complete")
    window["-HELP-"].update("Ready for the next scan")
    window["-PART-"].update("")
    window["-PART-"].set_focus()
    _refresh_history(window, history)
    return True


def run() -> None:
    dotenv.load_dotenv()
    window = _create_window()
    window["-PART-"].set_focus()
    history: list[dict[str, Any]] = []
    serial_queue: queue.Queue[str] = queue.Queue()
    serial_thread: SerialInputReader | None = None
    serial_stop_event = threading.Event()
    serial_port = ""

    _refresh_serial_port_selector(window)

    while True:
        event, values = window.read(timeout=100)
        if event in (psg.WINDOW_CLOSED, "-QUIT-"):
            break

        if event in {"-SUBMIT-", "\r"}:
            _submit_query(window, history, values.get("-PART-", ""))
            continue

        if event in {"-COM-PORT-", "-REFRESH-PORTS-", "-SERIAL-ENABLED-"}:
            serial_enabled = bool(values.get("-SERIAL-ENABLED-", True))
            serial_port = (values.get("-COM-PORT-", "") or "").strip()
            if event == "-REFRESH-PORTS-" or not serial_port:
                serial_port = _refresh_serial_port_selector(window, serial_port)

            if serial_thread is not None and serial_thread.is_alive():
                serial_stop_event.set()
                serial_thread.stop()
                serial_thread.join(timeout=0.5)
                serial_thread = None

            if serial_enabled and serial_port:
                serial_stop_event = threading.Event()
                serial_thread = SerialInputReader(serial_port, 9600, serial_queue, serial_stop_event)
                serial_thread.start()
                window["-STATUS-"].update(f"Listening on {serial_port}")
            elif serial_enabled:
                window["-STATUS-"].update("Select a COM port to listen for serial scanner input")
            continue

        if event == "-HISTORY-" and values.get("-HISTORY-"):
            selected_text = values["-HISTORY-"][0]
            selected_value = selected_text.split(" • ", 1)[0]
            window["-PART-"].update(selected_value)

        while True:
            try:
                serial_payload = serial_queue.get_nowait()
            except queue.Empty:
                break

            if not serial_payload:
                continue

            if isinstance(serial_payload, str) and serial_payload.startswith("Serial connection failed"):
                window["-STATUS-"].update(serial_payload)
                continue

            if isinstance(serial_payload, str) and serial_payload.startswith("pyserial"):
                window["-STATUS-"].update(serial_payload)
                continue

            window["-PART-"].update(serial_payload)
            window["-STATUS-"].update("Serial scanner input received")
            _submit_query(window, history, serial_payload)

    if serial_thread is not None and serial_thread.is_alive():
        serial_stop_event.set()
        serial_thread.stop()
        serial_thread.join(timeout=0.5)

    window.close()


if __name__ == "__main__":
    run()

