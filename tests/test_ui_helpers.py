import json
import tempfile
import unittest
from pathlib import Path

from inventory_scanner.info_requester import Category, DigiKeyParameter, DigiKeyProductInfo
from inventory_scanner.scanner import _decode_serial_payload
from inventory_scanner.ui import build_scan_payload, parse_input_text, resolve_lookup_part_number, save_scan_result


class UiHelpersTests(unittest.TestCase):
    def test_build_scan_payload_includes_product_info(self) -> None:
        payload = build_scan_payload(
            "RT0603BRE075KL",
            {
                "digi_key_part_number": "13-RT0603BRE075KLCT-ND",
                "manufacturer_product_number": "RT0603BRE075KL",
                "product_url": "https://example.com/product",
                "datasheet_url": "https://example.com/datasheet",
                "photo_url": "https://example.com/photo",
                "category": {"CategoryId": 2, "ParentId": 0, "Name": "Resistors"},
                "parameters": [],
            },
        )

        self.assertEqual(payload["barcode_data"]["raw_text"], "RT0603BRE075KL")
        self.assertEqual(payload["product_info"]["digi_key_part_number"], "13-RT0603BRE075KLCT-ND")
        self.assertEqual(payload["product_info"]["manufacturer_product_number"], "RT0603BRE075KL")

    def test_parse_input_text_uses_barcode_payload(self) -> None:
        barcode_data = parse_input_text("[)>\x1e06\x1dP1\x1d1PTEST123\x04")

        self.assertEqual(barcode_data.raw_text, "[)>\x1e06\x1dP1\x1d1PTEST123\x04")
        self.assertEqual(barcode_data.customer_part_number, "1")
        self.assertEqual(barcode_data.supplier_part_number, "TEST123")

    def test_resolve_lookup_part_number_prefers_barcode_digikey_value(self) -> None:
        sample = "[)>\u241e06\u241dPR62\u241d1PPNM0603E2502BST5\u241d30PPNM0603-25KBCT-ND\u241dK\u241d1K99694212\u241d10K127167818\u241d9D2613\u241d1T201507-2\u241d11K1\u241d4LUS\u241dQ2\u241d11ZPICK\u241d12Z2120387\u241d13Z999999\u241d20Z00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000\u241e\u2404"
        barcode_data = parse_input_text(sample)
        self.assertEqual(resolve_lookup_part_number(sample, barcode_data), "PNM0603-25KBCT-ND")

    def test_resolve_lookup_part_number_uses_typed_digikey_part_number(self) -> None:
        barcode_data = parse_input_text("13-RT0603BRE075KLCT-ND")
        self.assertEqual(resolve_lookup_part_number("13-RT0603BRE075KLCT-ND", barcode_data), "13-RT0603BRE075KLCT-ND")

    def test_build_scan_payload_converts_dataclass_product_info(self) -> None:
        product_info = DigiKeyProductInfo(
            digi_key_part_number="13-TEST",
            manufacturer_product_number="MFG-TEST",
            product_url="https://example.com/product",
            datasheet_url="https://example.com/datasheet",
            photo_url="https://example.com/photo",
            category=Category(CategoryId=2, ParentId=0, Name="Resistors"),
            parameters=[DigiKeyParameter(ParameterId="3", ParameterText="Tolerance", ParameterType="String", ValueId="731", ValueText="±0.1%")],
        )

        payload = build_scan_payload("TEST123", product_info)

        self.assertEqual(payload["product_info"]["manufacturer_product_number"], "MFG-TEST")
        self.assertEqual(payload["product_info"]["category"]["Name"], "Resistors")
        self.assertEqual(payload["product_info"]["parameters"][0]["ParameterText"], "Tolerance")

    def test_save_scan_result_writes_json(self) -> None:
        payload = build_scan_payload("TEST123", None)

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_path = save_scan_result(payload, Path(tmp_dir))
            self.assertTrue(output_path.exists())

            with output_path.open("r", encoding="utf-8") as handle:
                written_payload = json.load(handle)

            self.assertEqual(written_payload["barcode_data"]["raw_text"], "TEST123")
            self.assertEqual(written_payload["barcode_data"]["quantity"], 1)

    def test_decode_serial_payload_preserves_control_characters(self) -> None:
        payload = b"[)>\x1e06\x1dP1\x1d1PTEST123\x04\r\n"
        self.assertEqual(_decode_serial_payload(payload), "[)>\x1e06\x1dP1\x1d1PTEST123\x04")


if __name__ == "__main__":
    unittest.main()
