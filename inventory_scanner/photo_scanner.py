"""Utilities for parsing decoded Data Matrix payloads.

Provides the ``DigiKeyBarcodeData`` dataclass that understands the
ISO/IEC 15434 field-tagged format used by DigiKey barcode labels, plus
small helpers shared across the rest of the package (serial payload
decoding, path expansion, segment splitting, etc.).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import logging
from pathlib import Path
import json


@dataclass(frozen=True, slots=True)
class DigiKeyBarcodeData:
   """Parsed DigiKey barcode payload from the ISO/IEC 15434 Data Matrix."""

   raw_text: str
   iso_15434_header: str | None = None
   format_code: str | None = None
   customer_part_number: str | None = None
   supplier_part_number: str | None = None
   digikey_part_number: str | None = None
   purchase_order: str | None = None
   sales_order_number: str | None = None
   invoice_number: str | None = None
   date_code: str | None = None
   lot_code: str | None = None
   packing_list_number: str | None = None
   country_of_origin: str | None = None
   quantity: int | None = None
   label_type: str | None = None
   part_id: str | None = None
   not_used: str | None = None
   barcode_padding: str | None = None
   extra_fields: dict[str, str] = field(default_factory=dict)

   @classmethod
   def from_raw_text(cls, raw_text: str) -> "DigiKeyBarcodeData":
      """Parse the DigiKey payload from a decoded Data Matrix string."""

      cleaned = _normalize_iso_control_characters(raw_text).rstrip("\x04")
      segments = [segment for segment in cleaned.split("\x1d") if segment]

      header: str | None = None
      format_code: str | None = None
      field_segments = segments

      if field_segments and field_segments[0].startswith("[)>"):
         header_segment = field_segments.pop(0)
         if "\x1e" in header_segment:
            header, format_code = header_segment.split("\x1e", 1)
         else:
            header = header_segment

      values: dict[str, str] = {}
      extra_fields: dict[str, str] = {}
      for segment in field_segments:
         field_id, value = _split_digikey_segment(segment)
         if field_id is None:
            continue

         if field_id in _DIGIKEY_FIELD_NAMES:
            values[field_id] = value
         else:
            extra_fields[field_id] = value

      return cls(
         raw_text=raw_text,
         iso_15434_header=header,
         format_code=format_code,
         customer_part_number=_empty_to_none(values.get("P")),
         supplier_part_number=_empty_to_none(values.get("1P")),
         digikey_part_number=_empty_to_none(values.get("30P")),
         purchase_order=_empty_to_none(values.get("K")),
         sales_order_number=_empty_to_none(values.get("1K")),
         invoice_number=_empty_to_none(values.get("10K")),
         date_code=_empty_to_none(values.get("9D")),
         lot_code=_empty_to_none(values.get("1T")),
         packing_list_number=_empty_to_none(values.get("11K")),
         country_of_origin=_empty_to_none(values.get("4L")),
         quantity=_parse_quantity(values.get("Q")),
         label_type=_empty_to_none(values.get("11Z")),
         part_id=_empty_to_none(values.get("12Z")),
         not_used=_empty_to_none(values.get("13Z")),
         barcode_padding=_empty_to_none(values.get("20Z")),
         extra_fields=extra_fields,
      )

   def __str__(self) -> str:
      return f"{json.dumps(asdict(self), indent=2)}"


def _decode_serial_payload(raw_bytes: bytes | bytearray | str) -> str:
   if isinstance(raw_bytes, str):
      return raw_bytes.strip("\r\n")

   text = raw_bytes.decode("utf-8", errors="replace")
   return text.rstrip("\r\n")


_DIGIKEY_FIELD_NAMES: dict[str, str] = {
   "P": "customer_part_number",
   "1P": "supplier_part_number",
   "30P": "digikey_part_number",
   "K": "purchase_order",
   "1K": "sales_order_number",
   "10K": "invoice_number",
   "9D": "date_code",
   "1T": "lot_code",
   "11K": "packing_list_number",
   "4L": "country_of_origin",
   "Q": "quantity",
   "11Z": "label_type",
   "12Z": "part_id",
   "13Z": "not_used",
   "20Z": "barcode_padding",
}


_DIGIKEY_FIELD_IDS: tuple[str, ...] = tuple(sorted(_DIGIKEY_FIELD_NAMES, key=len, reverse=True))


def _split_digikey_segment(segment: str) -> tuple[str | None, str]:
   for field_id in _DIGIKEY_FIELD_IDS:
      if segment.startswith(field_id):
         return field_id, segment[len(field_id) :]

   return None, segment


def _empty_to_none(value: str | None) -> str | None:
   if value is None:
      return None

   stripped = value.strip()
   return stripped or None


def _parse_quantity(value: str | None) -> int | None:
   cleaned = _empty_to_none(value)
   if cleaned is None:
      return None

   try:
      return int(cleaned)
   except ValueError:
      return None


def _normalize_iso_control_characters(value: str) -> str:
   value = value.replace("@d029", "\x1d").replace("@d030", "\x1e").replace("@d004", "\x04")
   return value.translate(
      {
         ord("\u241d"): "\x1d",
         ord("\u241e"): "\x1e",
         ord("\u2404"): "\x04",
      }
   )


def expand_input_paths(input_paths: list[Path] | Path, extensions: set[str]) -> list[Path]:
    if not isinstance(input_paths, list):
        input_paths = [input_paths]
    expanded_paths = []
    for path in input_paths:
        path= path.resolve()
        if path.is_dir():
            for ext in extensions:
                expanded_paths.extend(path.glob(f"*.{ext}"))
        elif path.is_file() and path.suffix.lower() in extensions and path.exists():
            expanded_paths.append(path)
        else:
            logging.warning(f"Input path does not exist: {path}")
    expanded_paths = list(set(expanded_paths))
    return expanded_paths
