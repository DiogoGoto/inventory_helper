import unittest

import pandas as pd

from inventory_scanner.info_requester import DigiKeyProductInfo
from inventory_scanner.product_info_validator import look_for_duplicates


class ProductInfoValidatorTests(unittest.TestCase):
    def test_look_for_duplicates_groups_all_occurrences_of_the_same_key(self) -> None:
        product_infos = pd.Series(
            [
                DigiKeyProductInfo(
                    digi_key_part_number="PART-1",
                    manufacturer_product_number="MFG-1",
                    product_url="",
                    datasheet_url="",
                    photo_url="",
                    category=None,
                    parameters=[],
                ),
                DigiKeyProductInfo(
                    digi_key_part_number="PART-1",
                    manufacturer_product_number="MFG-1",
                    product_url="",
                    datasheet_url="",
                    photo_url="",
                    category=None,
                    parameters=[],
                ),
                DigiKeyProductInfo(
                    digi_key_part_number="PART-1",
                    manufacturer_product_number="MFG-1",
                    product_url="",
                    datasheet_url="",
                    photo_url="",
                    category=None,
                    parameters=[],
                ),
            ],
            index=[10, 11, 12],
        )

        duplicate_groups = look_for_duplicates(product_infos)

        self.assertEqual(duplicate_groups, [[10, 11, 12]])


if __name__ == "__main__":
    unittest.main()
