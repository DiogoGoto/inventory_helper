import requests
import json
import logging
import argparse
from pathlib import Path
from inventory_scanner.photo_scanner import DigiKeyBarcodeData, expand_input_paths
import dataclasses as dc
import enum
import re
import time
import dotenv
import os

@dc.dataclass
class Category:
    CategoryId: int
    ParentId: int
    Name: str

    def __str__(self):
        return json.dumps(dc.asdict(self), indent=4)

    def get(self, key: str, default=None):
            return getattr(self, key, default)

@dc.dataclass
class DigiKeyParameter:
    ParameterId: str
    ParameterText: str
    ParameterType: str
    ValueId: str
    ValueText: str
    Value: float | None = None

    def __post_init__(self):
        try:
            self.Value = convert_parameter_to_numerical(self)
        except Exception as e:
            logging.error(f"Error converting parameter {self.ParameterId}: {e}")
            self.Value = None

    def __str__(self):
        return json.dumps(dc.asdict(self), indent=4)

    def get(self, key: str, default=None):
            return getattr(self, key, default)


@dc.dataclass
class DigiKeyProductInfo:
    digi_key_part_number: str
    manufacturer_product_number: str
    product_url: str
    datasheet_url: str
    photo_url: str
    category: Category
    parameters: list[DigiKeyParameter]

    def __str__(self):
            return json.dumps(dc.asdict(self), indent=4)

    def get(self, key: str, default=None):
        return getattr(self, key, default)

    def to_dict(self):
        return dc.asdict(self)


class NumericalParameters(enum.IntEnum):
    TOLERANCE = 3
    POWER = 2
    PACKAGE = 16
    RESISTANCE = 2085
    TEMPERATURE_COEFFICIENT = 17
    # THIS IS NOT A COMPLETE ENUM, ADD MORE AS NEEDED
    # CAPACITANCE = ...
    # INDUCTANCE = ...
    # CURRENT = ...
    @classmethod
    def as_name_list(cls) -> list[str]:
        return [param.name for param in cls]
    
    @classmethod
    def as_value_list(cls) -> list[int]:
        return [param.value for param in cls]


class InfoRequester:
    def __init__(self, client_id: str, client_secret: str):

        self.client_id = client_id
        self.client_secret = client_secret
        self.bearer_token = self.get_bearer_token()

    def get_bearer_token(self) -> str:
        data = {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'client_credentials',
        }

        response = requests.post('https://api.digikey.com/v1/oauth2/token', data=data)
        response_data = response.json()
        return response_data['access_token']

    def get_product_info(self, product_id: str) -> dict:
        headers = {
            'accept': 'application/json',
            'Authorization': f'Bearer {self.bearer_token}',
            'X-DIGIKEY-Client-Id': self.client_id,
            'X-DIGIKEY-Locale-Currency': 'CAD',
        }

        response = requests.get(f'https://api.digikey.com/products/v4/search/{product_id}/productdetails', headers=headers)
        product_data = response.json()
        product_data = parse_product_data(product_id, product_data)
        return product_data



def parse_product_data(digikey_part_number :str ,product_data: dict) -> DigiKeyProductInfo:
    product_data = product_data.get('Product', {})

    category_data = product_data.get('Category', {})
    category = Category(
        CategoryId=category_data.get('CategoryId', 0),
        ParentId=category_data.get('ParentId', 0),
        Name=category_data.get('Name', '')
    )

    parameters = [
        DigiKeyParameter(
            ParameterId=param.get('ParameterId', ''),
            ParameterText=param.get('ParameterText', ''),
            ParameterType=param.get('ParameterType', ''),
            ValueId=param.get('ValueId', ''),
            ValueText=param.get('ValueText', '')
        )
        for param in product_data.get('Parameters', [])
    ]

    return DigiKeyProductInfo(
        digi_key_part_number=digikey_part_number,
        manufacturer_product_number=product_data.get('ManufacturerProductNumber', ''),
        product_url=product_data.get('ProductUrl', ''),
        datasheet_url=product_data.get('DatasheetUrl', ''),
        photo_url=product_data.get('PhotoUrl', ''),
        category=category,
        parameters=parameters
    )

def convert_SI_to_float(value: str) -> float:
    """
    Convert a string with an SI prefix to a float.
    E.g., "1k" -> 1000.0, "2.2M" -> 2200000.0, "2.5 kOhms" -> 2500.0
    """
    si_prefixes = {
        'p': 1e-12,
        'n': 1e-9,
        'u': 1e-6,
        'm': 1e-3,
        '': 1,
        'k': 1e3,
        'M': 1e6,
        'G': 1e9,
        'T': 1e12
    }

    match = re.search(r'(?P<number>-?\d+(?:\.\d+)?|\d+/\d+)\s*(?P<prefix>[pnumkMGT]?)', value.strip())
    if not match:
        raise ValueError(f"Invalid SI value: {value}")

    numeric_part = match.group('number')
    prefix = match.group('prefix')

    if '/' in numeric_part:
        numerator, denominator = numeric_part.split('/', 1)
        numeric_value = float(numerator) / float(denominator)
    else:
        numeric_value = float(numeric_part)

    try:
        return numeric_value * si_prefixes[prefix]
    except ValueError:
        raise ValueError(f"Invalid numeric part: {numeric_part}")

def convert_percentage_to_float(value: str) -> float:
    match = re.search(r'-?\d+(?:\.\d+)?', value)
    if not match:
        raise ValueError(f"Invalid percentage value: {value}")
    return float(match.group(0))

def convert_tempco_to_float(value: str) -> float:
    match = re.search(r'-?\d+(?:\.\d+)?', value)
    if not match:
        raise ValueError(f"Invalid temperature coefficient value: {value}")
    return float(match.group(0))

def convert_power_to_float(value: str) -> float:
    match = re.search(r'-?\d+(?:\.\d+)?|\d+/\d+', value)
    if not match:
        raise ValueError(f"Invalid power value: {value}")
    text = match.group(0)
    if '/' in text:
        numerator, denominator = text.split('/', 1)
        return float(numerator) / float(denominator)
    return float(text)

def convert_parameter_to_numerical(parameter: DigiKeyParameter) -> float | None:
    """
    Convert a DigiKeyParameter to a numeric value if applicable.
    """
    parameter_id = int(parameter.ParameterId) if str(parameter.ParameterId).isdigit() else parameter.ParameterId
    if parameter_id not in NumericalParameters.as_value_list():
        return None

    try:
        if parameter_id == NumericalParameters.RESISTANCE.value:
            return convert_SI_to_float(parameter.ValueText)
        if parameter_id == NumericalParameters.TOLERANCE.value:
            return convert_percentage_to_float(parameter.ValueText)
        if parameter_id == NumericalParameters.POWER.value:
            return convert_power_to_float(parameter.ValueText)
        if parameter_id == NumericalParameters.TEMPERATURE_COEFFICIENT.value:
            return convert_tempco_to_float(parameter.ValueText)
        return convert_SI_to_float(parameter.ValueText)
    except ValueError as e:
        logging.error(f"Error converting parameter {parameter.ParameterId}: {e}")
        return None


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
        parameters=parameters,
    )


class ArgsNamespace(argparse.Namespace):
    input_path: list[Path]
    env_path: Path

def parse_args():
    parser = argparse.ArgumentParser(description="Request information from DigiKey API for scanned barcodes.")
    parser.add_argument("input_path",type=Path, nargs="+", help="Path(s) to JSON file(s) containing scanned barcode data.")
    parser.add_argument("--env_path", type=Path, default=Path(".env"), help="Path to the .env file containing API credentials.")
    return parser.parse_args(namespace=ArgsNamespace())

def main():
    args = parse_args()

    dotenv.load_dotenv(args.env_path)
    CLIENT_ID = os.getenv("CLIENT_ID")
    CLIENT_SECRET = os.getenv("CLIENT_SECRET")

    logging.info("Starting to process input files.")

    expanded_input_paths = expand_input_paths(args.input_path, {"json"})
    logging.info(f"number of input paths: {len(expanded_input_paths)}")
    for input_file in expanded_input_paths:
        if not input_file.exists():
            logging.error(f"Input file {input_file} does not exist.")
            continue

        with open(input_file, "r") as f:
            try:
                barcode_data_list = json.load(f)
            except json.JSONDecodeError as e:
                logging.error(f"Failed to decode JSON from {input_file}: {e}")
                continue
        try:
            barcode_data: DigiKeyBarcodeData = DigiKeyBarcodeData(**barcode_data_list[0]["data"])
        except TypeError as e:
            logging.error(f"Invalid barcode data format in {input_file}: {e}")
            continue

        try:
            
            info_requester = InfoRequester(CLIENT_ID, CLIENT_SECRET)
            product_info = info_requester.get_product_info(barcode_data.digikey_part_number)
            logging.info(f"Product info for {barcode_data.digikey_part_number}: {product_info}")
            logging.info("Sleeping for 2 seconds to avoid hitting rate limits.")
            time.sleep(2)  # Sleep for 2 seconds to avoid hitting rate limits
            data_to_save = {
                "barcode_data": dc.asdict(barcode_data),
                "product_info": dc.asdict(product_info)
            }
            with open(input_file.with_suffix('.product_info.json'), "w") as f:
                json.dump(data_to_save, f, indent=4)
        except Exception as e:
            logging.error(f"Error occurred while requesting product info for {barcode_data.digikey_part_number}: {e}")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    main()