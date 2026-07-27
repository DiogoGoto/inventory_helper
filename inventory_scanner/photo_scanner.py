"""Utilities for detecting and decoding Data Matrix symbols in photos.

The module keeps the dependency surface optional:
- OpenCV can be used when `cv2` is installed.
- `pylibdmtx` can be used when OpenCV is unavailable.

Both backends are tried across a small set of image variants so the decoder
has a better chance of finding a symbol in a noisy photo.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import logging
from pathlib import Path
from typing import Iterable, Sequence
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


@dataclass(frozen=True, slots=True)
class DataMatrixResult:
   """A decoded Data Matrix symbol found in an image."""

   text: str
   symbology: str = "Data Matrix"
   source: str = "unknown"
   corners: tuple[tuple[float, float], ...] | None = None
   data: DigiKeyBarcodeData | None = None


def _decode_serial_payload(raw_bytes: bytes | bytearray | str) -> str:
   if isinstance(raw_bytes, str):
      return raw_bytes.strip("\r\n")

   text = raw_bytes.decode("utf-8", errors="replace")
   return text.rstrip("\r\n")


def decode_datamatrix_from_photo(image_path: str | Path) -> list[DataMatrixResult]:
   """Find and decode one or more Data Matrix symbols from a photo.

   Parameters
   ----------
   image_path:
      File path to a photo containing a Data Matrix symbol.

   Returns
   -------
   list[DataMatrixResult]
      Decoded symbols in the order they were found.

   Raises
   ------
   FileNotFoundError
      If the image file does not exist.
   RuntimeError
      If neither supported backend is installed or nothing can decode the photo.
   """

   path = Path(image_path)
   if not path.is_file():
      raise FileNotFoundError(f"Image not found: {path}")

   zxingcpp_results = _decode_with_zxingcpp(path)
   if zxingcpp_results:
      return zxingcpp_results

   opencv_results = _decode_with_opencv(path)
   if opencv_results:
      return opencv_results

   pylibdmtx_results = _decode_with_pylibdmtx(path)
   if pylibdmtx_results:
      return pylibdmtx_results

   raise RuntimeError(
      "No Data Matrix code could be decoded. Install OpenCV with the barcode module "
      "or pylibdmtx, then try a clearer image or a tighter crop."
   )


def _decode_with_zxingcpp(image_path: Path) -> list[DataMatrixResult]:
   zxingcpp = _optional_import("zxingcpp")
   if zxingcpp is None:
      return []

   pil_image = _load_pillow_image(image_path)
   if pil_image is None:
      return []

   numpy_module = _optional_import("numpy")
   if numpy_module is None:
      return []

   image = numpy_module.array(pil_image.convert("RGB"))
   results: list[DataMatrixResult] = []
   seen: set[str] = set()

   for variant in _zxingcpp_variants(image, numpy_module):
      for barcode in zxingcpp.read_barcodes(variant):
         if str(barcode.format) != "Data Matrix":
            continue

         payload = barcode.text.strip()
         if not payload or payload in seen:
            continue

         seen.add(payload)
         parsed_data = DigiKeyBarcodeData.from_raw_text(payload)
         results.append(
            DataMatrixResult(
               text=payload,
               symbology=str(barcode.format),
               source="zxing-cpp",
               corners=_zxingcpp_corners(barcode.position),
               data=parsed_data,
            )
         )

      if results:
         return results

   return results


def _decode_with_opencv(image_path: Path) -> list[DataMatrixResult]:
   cv2 = _optional_import("cv2")
   if cv2 is None:
      return []

   barcode_namespace = getattr(cv2, "barcode", None)
   detector_class = getattr(barcode_namespace, "BarcodeDetector", None)
   if detector_class is None:
      return []

   image = cv2.imread(str(image_path))
   if image is None:
      return []

   detector = detector_class()
   results: list[DataMatrixResult] = []
   seen: set[str] = set()

   for variant in _opencv_variants(cv2, image):
      results.extend(
         _extract_opencv_results(
            detector=detector,
            image=variant,
            seen=seen,
         )
      )
      if results:
         return results

   return results


def _extract_opencv_results(*, detector, image, seen: set[str]) -> list[DataMatrixResult]:
   results: list[DataMatrixResult] = []

   if hasattr(detector, "detectAndDecodeMulti"):
      ok, decoded_info, decoded_type, points = detector.detectAndDecodeMulti(image)
      if ok and decoded_info:
         for index, text in enumerate(decoded_info):
            normalized = text.strip() if isinstance(text, str) else ""
            if not normalized or normalized in seen:
               continue
            seen.add(normalized)
            parsed_data = DigiKeyBarcodeData.from_raw_text(normalized)
            results.append(
               DataMatrixResult(
                  text=normalized,
                  symbology=_symbology_at(decoded_type, index),
                  source="opencv",
                  corners=_points_at(points, index),
                  data=parsed_data,
               )
            )

   if results:
      return results

   if hasattr(detector, "detectAndDecode"):
      decoded_text, points, _straight_code = detector.detectAndDecode(image)
      normalized = decoded_text.strip() if isinstance(decoded_text, str) else ""
      if normalized and normalized not in seen:
         seen.add(normalized)
         results.append(
            DataMatrixResult(
               text=normalized,
               symbology="Data Matrix",
               source="opencv",
               corners=_points_to_tuple(points),
               data=DigiKeyBarcodeData.from_raw_text(normalized),
            )
         )

   return results


def _decode_with_pylibdmtx(image_path: Path) -> list[DataMatrixResult]:
   decode = _optional_import("pylibdmtx.pylibdmtx", "decode")
   if decode is None:
      return []

   pil_image = _load_pillow_image(image_path)
   if pil_image is None:
      return []

   results: list[DataMatrixResult] = []
   for item in decode(pil_image):
      payload = item.data.decode("utf-8", errors="replace").strip()
      if not payload:
         continue
      results.append(
         DataMatrixResult(
            text=payload,
            symbology="Data Matrix",
            source="pylibdmtx",
            corners=_pylibdmtx_corners(item),
            data=DigiKeyBarcodeData.from_raw_text(payload),
         )
      )

   return results


def _zxingcpp_variants(image, numpy_module) -> Iterable:
   """Yield a few image variants for zxing-cpp."""

   yield image
   yield numpy_module.ascontiguousarray(image)
   yield numpy_module.ascontiguousarray(numpy_module.flip(image, axis=1))
   yield numpy_module.ascontiguousarray(numpy_module.flip(image, axis=0))

   gray = numpy_module.asarray(image.mean(axis=2), dtype=numpy_module.uint8)
   yield gray


def _zxingcpp_corners(position) -> tuple[tuple[float, float], ...] | None:
   try:
      return (
         (float(position.top_left.x), float(position.top_left.y)),
         (float(position.top_right.x), float(position.top_right.y)),
         (float(position.bottom_right.x), float(position.bottom_right.y)),
         (float(position.bottom_left.x), float(position.bottom_left.y)),
      )
   except Exception:
      return None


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
   return value.translate(
      {
         ord("\u241d"): "\x1d",
         ord("\u241e"): "\x1e",
         ord("\u2404"): "\x04",
      }
   )


def _opencv_variants(cv2, image) -> Iterable:
   """Yield a small set of image variants for harder photos."""

   yield image

   gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
   yield gray

   blurred = cv2.GaussianBlur(gray, (5, 5), 0)
   yield cv2.adaptiveThreshold(
      blurred,
      255,
      cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
      cv2.THRESH_BINARY,
      31,
      11,
   )
   yield cv2.equalizeHist(gray)

   for rotation_code in (
      cv2.ROTATE_90_CLOCKWISE,
      cv2.ROTATE_180,
      cv2.ROTATE_90_COUNTERCLOCKWISE,
   ):
      rotated = cv2.rotate(image, rotation_code)
      yield rotated
      yield cv2.cvtColor(rotated, cv2.COLOR_BGR2GRAY)


def _points_to_tuple(points) -> tuple[tuple[float, float], ...] | None:
   if points is None:
      return None

   try:
      return tuple((float(x), float(y)) for x, y in points[0])
   except Exception:
      return None


def _points_at(points, index: int) -> tuple[tuple[float, float], ...] | None:
   if points is None:
      return None

   try:
      return tuple((float(x), float(y)) for x, y in points[index])
   except Exception:
      return None


def _symbology_at(decoded_type: Sequence[str] | str | None, index: int) -> str:
   if isinstance(decoded_type, str):
      return decoded_type or "Data Matrix"

   try:
      value = decoded_type[index]
   except Exception:
      return "Data Matrix"

   return value or "Data Matrix"


def _pylibdmtx_corners(item) -> tuple[tuple[float, float], ...] | None:
   rect = getattr(item, "rect", None)
   if rect is None:
      return None

   x, y, width, height = rect
   return (
      (float(x), float(y)),
      (float(x + width), float(y)),
      (float(x + width), float(y + height)),
      (float(x), float(y + height)),
   )


def _load_pillow_image(image_path: Path):
   image_open = _optional_import("PIL.Image", "open")
   if image_open is None:
      return None

   return image_open(image_path)


def _optional_import(module_name: str, attribute: str | None = None):
   try:
      module = __import__(module_name, fromlist=[attribute] if attribute else [])
   except Exception:
      return None

   if attribute is None:
      return module

   return getattr(module, attribute, None)


class ArgsNamespace(argparse.Namespace):
   input: list[Path]
   output_folder: Path

def parse_args() -> ArgsNamespace:
    parser = argparse.ArgumentParser(description="Decode Data Matrix symbols from a photo.")
    parser.add_argument("input",type=Path,nargs="+", help="Path to the image file to scan")
    parser.add_argument("-o", "--output_folder",type=Path, default=Path("data"), help="Optional output file to write JSON results (default: stdout)")

    return parser.parse_args(namespace=ArgsNamespace())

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

def main() -> int:
    """Simple CLI entry point for manual use."""


    import json

    args = parse_args()

    if type(args.input) != list:
        args.input = list(args.input)

    input_paths = expand_input_paths(args.input, {"jpg", "jpeg", "png", "bmp", "tiff"})
   

    for input_path in input_paths:
        try:
            results = decode_datamatrix_from_photo(input_path)
        except Exception as e:
            print(f"Error decoding {input_path}: {e}")
            continue
        args.output_folder.mkdir(parents=True, exist_ok=True)
        output_file = args.output_folder / f"{input_path.stem}.json"
        with open(output_file, "w") as f:
            json.dump([asdict(result) for result in results], f, indent=2)




if __name__ == "__main__":
   main()
