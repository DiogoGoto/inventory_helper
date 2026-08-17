from __future__ import annotations

import logging
import requests


class MouserRequester:
    BASE_URL = "https://api.mouser.com/api/v1"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def get_product_info(self, part_number: str) -> dict | None:
        url = f"{self.BASE_URL}/search/partnumber"
        params = {"apiKey": self.api_key}
        body = {"SearchByPartRequest": {"mouserPartNumber": part_number, "partSearchOptions": ""}}

        try:
            response = requests.post(url, json=body, params=params)
            response.raise_for_status()
        except requests.RequestException as exc:
            logging.warning("Mouser request failed: %s", exc)
            return None

        data = response.json()
        parts = (data.get("SearchResults") or {}).get("Parts") or []
        if not parts:
            return None

        part = parts[0]
        return {
            "source": "mouser",
            "mouser_part_number": part.get("MouserPartNumber", ""),
            "manufacturer_product_number": part.get("ManufacturerPartNumber", ""),
            "manufacturer": part.get("Manufacturer", ""),
            "description": part.get("Description", ""),
            "product_url": part.get("ProductDetailUrl", ""),
            "datasheet_url": part.get("DataSheetUrl", ""),
            "category": {"Name": part.get("Category", "")},
            "parameters": [
                {
                    "ParameterText": attribute.get("AttributeName", ""),
                    "ValueText": attribute.get("AttributeValue", ""),
                }
                for attribute in part.get("ProductAttributes", [])
            ],
            "availability": part.get("AvailabilityInStock", ""),
            "price": part.get("PriceBreaks", [{}])[0].get("Price", "") if part.get("PriceBreaks") else "",
            "min_order_qty": part.get("MinimumOrderQuantity", ""),
            "reeling": part.get("Reeling", False),
            "multi_sim_bom": part.get("MultiSimBom", False),
        }
