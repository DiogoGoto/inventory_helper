import json 
import shutil
import logging
import pandas as pd
from pathlib import Path
from inventory_scanner.gsheets_integration import build_digikey_product_info
from inventory_scanner.info_requester import Category, DigiKeyParameter, DigiKeyProductInfo
from inventory_scanner.photo_scanner import DigiKeyBarcodeData, expand_input_paths

def load_product_info_from_json(file_path: Path) -> tuple[DigiKeyBarcodeData | None, DigiKeyProductInfo | None]:
    data = json.loads(file_path.read_text())
    try:
        barcode_data = DigiKeyBarcodeData(**data["barcode_data"])
        product_info = build_digikey_product_info(data["product_info"])
        return barcode_data, product_info
    except Exception as e:
        logging.error("Failed to parse product info from %s: %s", file_path, e)
        return None, None

def look_for_duplicates(product_info_list: pd.Series[DigiKeyProductInfo]) -> list[list[int]]:
    grouped_indexes: dict[tuple[str, str], list[int]] = {}
    for index, product_info in product_info_list.items():
        key = (product_info.digi_key_part_number, product_info.manufacturer_product_number)
        grouped_indexes.setdefault(key, []).append(index)

    return [indexes for indexes in grouped_indexes.values() if len(indexes) > 1]

def look_for_missing_fields(product_info_list: pd.Series[DigiKeyProductInfo], barcode_data_list: pd.Series[DigiKeyBarcodeData]) -> list[int]:
    missing_fields = []
    if len(product_info_list) != len(barcode_data_list):
        logging.warning("Product info list and barcode data list have different lengths.")
        raise ValueError("Product info list and barcode data list must have the same length.")
    for barcode_data, product_info in zip(barcode_data_list, product_info_list):
        if not product_info.digi_key_part_number or not product_info.manufacturer_product_number:
            missing_fields.append(product_info_list.index[product_info_list == product_info][0])
        if barcode_data.quantity is None or barcode_data.customer_part_number is None or barcode_data.supplier_part_number is None:
            missing_fields.append(barcode_data_list.index[barcode_data_list == barcode_data][0])
    return missing_fields


def move_rows_to_folder(data_df: pd.DataFrame, row_indexes: list[int], destination_dir: Path, label: str, moved_indexes: set[int]) -> None:
    destination_dir.mkdir(parents=True, exist_ok=True)

    for row_index in row_indexes:
        if row_index in moved_indexes:
            logging.info("Skipping already-processed index %s for %s", row_index, label)
            continue

        row = data_df.loc[row_index]
        logging.warning("%s contains index %s: %s", label, row_index, row["product_info"])
        shutil.move(row["file_path"], destination_dir / row["file_path"].name)
        moved_indexes.add(row_index)

def _row_has_missing_fields(barcode_data: DigiKeyBarcodeData, product_info: DigiKeyProductInfo) -> bool:
    return (
        not product_info.digi_key_part_number
        or not product_info.manufacturer_product_number
        or barcode_data.quantity is None
        or barcode_data.customer_part_number is None
        or barcode_data.supplier_part_number is None
    )


def combine_duplicate_rows(data_df: pd.DataFrame, duplicate_indexes: list[int]) -> dict:
    rows = []
    for row_index in duplicate_indexes:
        row = data_df.loc[row_index]
        if _row_has_missing_fields(row["barcode_data"], row["product_info"]):
            continue
        rows.append(row)

    if not rows:
        return {}

    first_row = rows[0]
    merged_payload = {
        "barcode_data": {
            "raw_text": first_row["barcode_data"].raw_text,
            "iso_15434_header": first_row["barcode_data"].iso_15434_header,
            "format_code": first_row["barcode_data"].format_code,
            "customer_part_number": first_row["barcode_data"].customer_part_number,
            "supplier_part_number": first_row["barcode_data"].supplier_part_number,
            "digikey_part_number": first_row["barcode_data"].digikey_part_number,
            "purchase_order": first_row["barcode_data"].purchase_order,
            "sales_order_number": first_row["barcode_data"].sales_order_number,
            "invoice_number": first_row["barcode_data"].invoice_number,
            "date_code": first_row["barcode_data"].date_code,
            "lot_code": first_row["barcode_data"].lot_code,
            "packing_list_number": first_row["barcode_data"].packing_list_number,
            "country_of_origin": first_row["barcode_data"].country_of_origin,
            "quantity": sum(int(row["barcode_data"].quantity or 0) for row in rows),
            "label_type": first_row["barcode_data"].label_type,
            "part_id": first_row["barcode_data"].part_id,
            "not_used": first_row["barcode_data"].not_used,
            "barcode_padding": first_row["barcode_data"].barcode_padding,
            "extra_fields": first_row["barcode_data"].extra_fields,
        },
        "product_info": {
            "digi_key_part_number": first_row["product_info"].digi_key_part_number,
            "manufacturer_product_number": first_row["product_info"].manufacturer_product_number,
            "product_url": first_row["product_info"].product_url,
            "datasheet_url": first_row["product_info"].datasheet_url,
            "photo_url": first_row["product_info"].photo_url,
            "category": {
                "CategoryId": first_row["product_info"].category.CategoryId if first_row["product_info"].category else None,
                "ParentId": first_row["product_info"].category.ParentId if first_row["product_info"].category else None,
                "Name": first_row["product_info"].category.Name if first_row["product_info"].category else None,
            },
            "parameters": [
                {
                    "ParameterId": parameter.ParameterId,
                    "ParameterText": parameter.ParameterText,
                    "ParameterType": parameter.ParameterType,
                    "ValueId": parameter.ValueId,
                    "ValueText": parameter.ValueText,
                }
                for parameter in first_row["product_info"].parameters
            ],
        },
    }
    return merged_payload


def merge_duplicate_group_folder(duplicate_folder: Path, merged_folder: Path) -> None:
    merged_folder.mkdir(parents=True, exist_ok=True)
    json_files = sorted(duplicate_folder.glob("*.json"))
    if not json_files:
        return

    payloads = []
    for json_file in json_files:
        data = json.loads(json_file.read_text(encoding="utf-8"))
        payloads.append(data)

    if not payloads:
        return

    complete_payloads = []
    for payload in payloads:
        barcode_data = DigiKeyBarcodeData(**payload["barcode_data"])
        product_info = build_digikey_product_info(payload["product_info"])
        if not _row_has_missing_fields(barcode_data, product_info):
            complete_payloads.append((payload, barcode_data, product_info))

    if not complete_payloads:
        return

    merged_payload = {
        "barcode_data": {
            "raw_text": complete_payloads[0][1].raw_text,
            "iso_15434_header": complete_payloads[0][1].iso_15434_header,
            "format_code": complete_payloads[0][1].format_code,
            "customer_part_number": complete_payloads[0][1].customer_part_number,
            "supplier_part_number": complete_payloads[0][1].supplier_part_number,
            "digikey_part_number": complete_payloads[0][1].digikey_part_number,
            "purchase_order": complete_payloads[0][1].purchase_order,
            "sales_order_number": complete_payloads[0][1].sales_order_number,
            "invoice_number": complete_payloads[0][1].invoice_number,
            "date_code": complete_payloads[0][1].date_code,
            "lot_code": complete_payloads[0][1].lot_code,
            "packing_list_number": complete_payloads[0][1].packing_list_number,
            "country_of_origin": complete_payloads[0][1].country_of_origin,
            "quantity": sum(int(payload["barcode_data"].get("quantity") or 0) for payload, _, _ in complete_payloads),
            "label_type": complete_payloads[0][1].label_type,
            "part_id": complete_payloads[0][1].part_id,
            "not_used": complete_payloads[0][1].not_used,
            "barcode_padding": complete_payloads[0][1].barcode_padding,
            "extra_fields": complete_payloads[0][1].extra_fields,
        },
        "product_info": complete_payloads[0][0]["product_info"],
    }

    merged_path = merged_folder / f"{duplicate_folder.name}.json"
    merged_path.write_text(json.dumps(merged_payload, indent=2), encoding="utf-8")

    for json_file in json_files:
        json_file.unlink()

def main():
    input_dir = Path("data/scanned_results")
    data = {}
    input_files = expand_input_paths(input_dir, {"product_info.json"})

    for i, file_path in enumerate(input_files):
        barcode_data, product_info = load_product_info_from_json(file_path)
        if barcode_data and product_info:
            data[i] = {
                "barcode_data": barcode_data,
                "product_info": product_info,
                "file_path": file_path
            }
    data_df = pd.DataFrame.from_dict(data, orient="index")

    duplicate_groups = look_for_duplicates(data_df["product_info"])
    missing_fields = look_for_missing_fields(data_df["product_info"], data_df["barcode_data"])

    duplicates_path = input_dir / "duplicates"
    missing_fields_path = input_dir / "missing_fields"
    merged_entries_path = input_dir / "merged_entries"
    duplicates_path.mkdir(exist_ok=True)
    missing_fields_path.mkdir(exist_ok=True)
    merged_entries_path.mkdir(exist_ok=True)

    moved_indexes: set[int] = set()

    for group_index, duplicate_indexes in enumerate(duplicate_groups):
        duplicate_dir = duplicates_path / f"duplicate_{group_index}"
        move_rows_to_folder(data_df, duplicate_indexes, duplicate_dir, f"Duplicate group {group_index}", moved_indexes)

    for index in missing_fields:
        if index in moved_indexes:
            logging.info("Index %s already moved during duplicate handling; skipping missing-fields move", index)
            continue

        logging.warning("Missing fields found at index %s: %s", index, data_df.loc[index, "product_info"])
        move_rows_to_folder(data_df, [index], missing_fields_path, f"Missing fields row {index}", moved_indexes)

    for duplicate_group_folder in sorted(duplicates_path.glob("duplicate_*")):
        merge_duplicate_group_folder(duplicate_group_folder, merged_entries_path)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    main()