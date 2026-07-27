import logging
import argparse
import math
import gspread
from google.oauth2.service_account import Credentials
from pathlib import Path
import pandas as pd 
import json
import dataclasses as dc
from inventory_scanner.info_requester import Category, DigiKeyParameter, DigiKeyProductInfo, parse_product_data
from inventory_scanner.photo_scanner import DigiKeyBarcodeData, expand_input_paths

@dc.dataclass
class SheetRow:
    digikey_part_number: str
    manufacturer_product_number: str
    product_url: str
    datasheet_url: str
    photo_url: str
    category: Category
    parameters: list[DigiKeyParameter]

    def to_dict(self) ->dict:
        return dc.asdict(self)

    def to_sheet_row(self) -> list:
        expanded_parameters = []
        for param in self.parameters:
            if param.Value:
                expanded_parameters.append(param.ParameterText)
                expanded_parameters.append(param.Value)
        row = [
            self.digikey_part_number,
            self.manufacturer_product_number,
            self.product_url,
            self.datasheet_url,
            self.photo_url,
            self.category.Name if self.category else "",    
        ]
        row.extend(expanded_parameters)
        return row


def build_digikey_product_info(product_info: dict) -> DigiKeyProductInfo:
    parameters = [DigiKeyParameter(**param) for param in product_info.get("parameters", [])]
    category = Category(**product_info.get("category", {})) if product_info.get("category") else None
    return DigiKeyProductInfo(
        digi_key_part_number=product_info.get("digi_key_part_number", ""),
        manufacturer_product_number=product_info.get("manufacturer_product_number", ""),
        product_url=product_info.get("product_url", ""),
        datasheet_url=product_info.get("datasheet_url", ""),
        photo_url=product_info.get("photo_url", ""),
        category=category,
        parameters=parameters
    )


def _sanitize_for_sheet_value(value):
    if value is None:
        return ""

    if isinstance(value, (str, int, bool)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else ""

    try:
        if pd.isna(value):
            return ""
    except Exception:
        pass

    if isinstance(value, (list, tuple)):
        return [_sanitize_for_sheet_value(item) for item in value]

    if isinstance(value, dict):
        return {str(key): _sanitize_for_sheet_value(item) for key, item in value.items()}

    return value

def extract_info_for_gsheet(input_path: Path) -> SheetRow|None:
    data = json.loads(input_path.read_text())
    try:
        barcode_data = DigiKeyBarcodeData(**data["barcode_data"])
        product_info = build_digikey_product_info(data["product_info"])
    except Exception as e:
        logging.error("Failed to parse product info from %s: %s", input_path, e)
        return None
    useful_data = SheetRow(
        digikey_part_number=product_info.digi_key_part_number,
        manufacturer_product_number=product_info.manufacturer_product_number,
        product_url=product_info.product_url,
        datasheet_url=product_info.datasheet_url,
        photo_url=product_info.photo_url,
        category=product_info.category,
        parameters=[param for param in product_info.parameters if param.Value]
    )
    return useful_data



class GSheetsIntegration:
    
    def __init__(self, credentials_path: Path, spreadsheet_name: str):
        self.credentials_path = credentials_path
        self.spreadsheet_name = spreadsheet_name
        self.client = None
        self.spreadsheet = None

    def authenticate(self):
        creds = Credentials.from_service_account_file(self.credentials_path, scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive",])
        self.client = gspread.authorize(creds)
        self.spreadsheet = self.client.open(self.spreadsheet_name)

    def write_df_to_sheet(self, df: pd.DataFrame, worksheet_name: str):
        if self.spreadsheet is None:
            self.authenticate()
            logging.info("Authenticated and opened spreadsheet: %s", self.spreadsheet_name)
        clean_df = df.map(_sanitize_for_sheet_value)
        worksheet = self.spreadsheet.worksheet(worksheet_name)
        worksheet.update([clean_df.columns.values.tolist()] + clean_df.values.tolist())




def main():
    logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(levelname)s - %(message)s")
    input_paths = [Path("data")]
    CREDENTIALS_PATH = Path(r"C:\Projects\Inventory_Scanner\inventory-helper-503616-ecd112f5ae37.json")
    input_paths = expand_input_paths(input_paths, ["product_info.json"])

    spreadsheet_rows = []
    for input_path in input_paths:
        useful_data = extract_info_for_gsheet(input_path)
        if useful_data:
            spreadsheet_rows.append(useful_data)

    colloums = ["digikey_part_number", "manufacturer_product_number", "product_url", "datasheet_url", "photo_url", "category"]
    params_count = max(len(entry.parameters) for entry in spreadsheet_rows) if spreadsheet_rows else 0
    for i in range(1, params_count + 1):
        colloums.append(f"parameter_{i}_name")
        colloums.append(f"parameter_{i}_value")
    data = pd.DataFrame([row.to_sheet_row() for row in spreadsheet_rows],
                        columns=colloums)
    if data.empty:
        logging.warning("No valid product info found to write to Google Sheets.")
        return

    gsheet = GSheetsIntegration(CREDENTIALS_PATH, "Inventory-writer-test")
    gsheet.write_df_to_sheet(data, "Sheet1")

if __name__ == "__main__":
    main()


