# Inventory Manager UI Specification

## Goal
Create a fast, checkout-style inventory scanning interface for the Inventory Scanner app. The UI should feel like a point-of-sale workstation: efficient, dense, and operational rather than decorative.

The app should support a user scanning or typing a manufacturer part number or DigiKey part number, immediately showing product details pulled from DigiKey, and keeping a compact record of previously scanned items.

## Primary Workflow
1. User enters or scans a manufacturer part number or DigiKey part number.
2. The app looks up the product.
3. The main product panel updates with the scanned item and DigiKey information.
4. The scan is added to a compact history list of previously scanned items.

## Information Architecture
The screen should contain three main areas:

### 1. Scan/Input Area
This is the primary interaction zone and should be the most visually prominent element on the screen.

Include:
- A large text input for manufacturer part number and/or DigiKey part number.
- A clear submit action such as a Scan, Search, or Add button.
- Optional shortcut support for Enter to submit.
- A visible hint that barcode/scanner input is supported.

Behavior:
- The cursor should default to this field on load.
- After a successful scan, the field should clear automatically.
- If the lookup fails, show a clear error state without losing the typed value.

### 2. Product Details Area
This is the main content panel and should show the details of the most recently scanned product.

Include:
- Manufacturer part number
- DigiKey part number
- Product title or description
- Manufacturer name
- Category
- Pricing or packaging details if available
- Key DigiKey metadata retrieved from the website
- A compact list of parameters and values
- Product image if available
- Datasheet link or action

Behavior:
- The panel should update immediately when a new item is scanned.
- Use a strong visual hierarchy so the part number and product title are easy to read first.
- If data is missing, show a neutral placeholder rather than leaving blank gaps.

### 3. Previous Scans Summary Area
This area should show previously scanned items in a compact form, not full details.

Include:
- Recent scanned part number
- Short product name or category
- Small status indicator if needed
- Timestamp or relative time if useful

Behavior:
- Keep the list small and readable.
- Most recent scans should appear at the top.
- Clicking an item may restore it to the main details panel.
- Avoid duplicating the full product panel here; this is only a summary strip or list.

## Suggested Layout
Use a checkout/terminal-inspired layout with a strong central workflow.

Recommended structure:
- Top bar: app title, connection/status indicator, and optional user actions
- Left or top primary zone: scan input
- Center: product detail panel
- Right or bottom: recent scans summary

For a desktop-first implementation, a two-column layout works well:
- Left column: scan input plus recent scans summary
- Right column: large product details panel

For a point-of-sale feel, the product details panel should occupy most of the available space.

## Visual Style
The interface should feel like a modern checkout terminal.

Direction:
- Clean, operational, and highly legible
- Dark or neutral theme is acceptable if it improves focus
- Use strong contrast and clear spacing
- Prioritize speed of use over ornamental design
- Use subtle separators, cards, and scan-focused highlights

Avoid:
- Generic dashboard clutter
- Decorative gradients that reduce readability
- Tiny text for important identifiers
- Overly soft consumer-app styling

## Component Ideas
Suggested UI components:
- Search/input box with large type
- Action button or scan trigger
- Product information card
- Parameters table or key-value list
- Recent scans list with compact rows
- Status badges for lookup success or failure
- Error banner or inline validation message

## Data Display Rules
When showing product data:
- Prefer labels and values in a two-column key/value format for dense data
- Format technical fields consistently
- Separate DigiKey data from locally derived or scanned data if both exist
- Use abbreviations carefully; do not hide important identifiers
- Show units with values where appropriate

## Empty and Error States
The UI should explicitly handle:
- Empty state before the first scan
- Lookup in progress
- Successful lookup
- Lookup failure
- Missing DigiKey fields
- Previously scanned items list empty

Empty state guidance:
- Show a short prompt such as "Scan a part number to begin"
- Keep the main panel visually ready for data

Error state guidance:
- Explain what failed in a single sentence
- Keep the input focused so the user can retry quickly
- Preserve the last entered value

## Interaction Details
- Pressing Enter should submit the current value.
- A successful scan should add the item to the recent scans area.
- Re-scanning an existing item should move it to the top rather than creating duplicates if possible and it should update the quantity field with the sum of the current scan and previous entry.
- Recent scans should stay compact and never overwhelm the product area.

## Accessibility and Usability
- Keep text readable at a distance
- Preserve 2d barcode-first workflow
- Use clear focus states
- Do not rely on color alone for status
- Make important identifiers selectable and easy to copy

## Implementation Notes for an AI Builder
If another AI implements this UI, it should:
- Build a desktop-oriented interface first
- Treat the scan input as the primary action
- Make the product details panel the dominant content area
- Keep the previous scans section compact and secondary
- Use the existing DigiKey lookup workflow as the source of truth for product data
- Preserve the checkout-style feel with efficient spacing and minimal visual noise

## Acceptance Criteria
The UI is successful if it:
- Lets the user scan or enter a manufacturer part number or DigiKey part number
- Shows the scanned product and DigiKey data clearly
- Keeps a compact history of previously scanned items
- Feels like a checkout interface rather than a generic admin dashboard
- Remains usable and fast for repeated scanning

## Input considerations
The input is a very important ascpect of this ui. It must be able to handle both a user typing with the keyboard only the part number or a barcode scanner typing the data out of a data matrix. Also the input should only be one field as having to switch fields to use the barcode scanner and the keyboard would be annoying

below is an example of what the barcode scanner is going to return and this output has to be the decoded beforing used for the part lookup. After it has been decode by the scanner module then use the attribute digi key part number for the part number using digi key api

```python
"[\>\u241e06\u241dPR62\u241d1PPNM0603E2502BST5\u241d30PPNM0603-25KBCT-ND\u241dK\u241d1K99694212\u241d10K127167818\u241d9D2613\u241d1T201507-2\u241d11K1\u241d4LUS\u241dQ2\u241d11ZPICK\u241d12Z2120387\u241d13Z999999\u241d20Z00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000\u241e\u2404"
```

Some details about the barcode scanner
- the barcode contains a lot more data than just the part number it contains all the field and the `scanner.py` module along with it's decoding logic
- the barcode data contains some invisble character that normal keyboards are able to type so the input should be able to handle those charcters as they are the separator

## data handling considerations
to move the data around in the ui code it should the data classes build in the other modules 


## Outputs
After each scan and the product information is retrieved the data should be stored as json file for easy access in the future
the json file should contain:
- barcode data
    - raw text
    - iso_15434_header
    - customer_part_number
    - supplier_part_number
    - digikey_part_number
    - purchase_order
    - sales_order_number
    - invoice_number
    - date_code
    - lot_code
    - packing_list_number
    - country_of_origin
    - quantity
    - label_type
    - part_id
    - not_used
    - barcode_padding
    - extra_fields
- product_info
    - digi_key_part_number
    - manufacturer_product_number
    - product_url
    - datasheet_url
    - photo_url
    - category
        - CategoryId
        - ParentId
        - Name
    - parameters (this is a list of multiple parameters)
        - ParameterId
        - ParameterText
        - ParameterType
        - ValueId
        - ValueText
        - Value

ex: 
```json
{
    "barcode_data": {
        "raw_text": "[)>\u241e06\u241dPR53,\u2420R54,\u2420R58,\u2420R59\u241d1PRT0603BRE075KL\u241d30P13-RT0603BRE075KLCT-ND\u241dK\u241d1K99694212\u241d10K127167818\u241d9D2609\u241d1T18P0250442\u241d11K1\u241d4LTW\u241dQ5\u241d11ZPICK\u241d12Z12705352\u241d13Z999999\u241d20Z00000000000000000000000000000000000000000000000000000000000000000000000\u241e\u2404",
        "iso_15434_header": "[)>",
        "format_code": "06",
        "customer_part_number": "R53,\u2420R54,\u2420R58,\u2420R59",
        "supplier_part_number": "RT0603BRE075KL",
        "digikey_part_number": "13-RT0603BRE075KLCT-ND",
        "purchase_order": null,
        "sales_order_number": "99694212",
        "invoice_number": "127167818",
        "date_code": "2609",
        "lot_code": "18P0250442",
        "packing_list_number": "1",
        "country_of_origin": "TW",
        "quantity": 5,
        "label_type": "PICK",
        "part_id": "12705352",
        "not_used": "999999",
        "barcode_padding": "00000000000000000000000000000000000000000000000000000000000000000000000",
        "extra_fields": {}
    },
    "product_info": {
        "digi_key_part_number": "13-RT0603BRE075KLCT-ND",
        "manufacturer_product_number": "RT0603BRE075KL",
        "product_url": "https://www.digikey.com/en/products/detail/yageo/RT0603BRE075KL/7708365",
        "datasheet_url": "https://yageogroup.com/content/datasheet/asset/file/PYU-RT_1-TO-0-01_ROHS_L",
        "photo_url": "https://mm.digikey.com/Volume0/opasdata/d220001/medias/images/4839/RT-Series-Chip-Resistor.jpg",
        "category": {
            "CategoryId": 2,
            "ParentId": 0,
            "Name": "Resistors"
        },
        "parameters": [
            {
                "ParameterId": 2085,
                "ParameterText": "Resistance",
                "ParameterType": "UnitOfMeasure",
                "ValueId": "5 kOhms",
                "ValueText": "5 kOhms",
                "Value": 5000.0
            },
            {
                "ParameterId": 3,
                "ParameterText": "Tolerance",
                "ParameterType": "String",
                "ValueId": "731",
                "ValueText": "\u00b10.1%",
                "Value": 0.1
            },
            {
                "ParameterId": 2,
                "ParameterText": "Power (Watts)",
                "ParameterType": "String",
                "ValueId": "14064",
                "ValueText": "0.1W, 1/10W",
                "Value": 0.1
            },
            {
                "ParameterId": 174,
                "ParameterText": "Composition",
                "ParameterType": "String",
                "ValueId": "411766",
                "ValueText": "Thin Film",
                "Value": null
            },
            {
                "ParameterId": 5,
                "ParameterText": "Features",
                "ParameterType": "String",
                "ValueId": "1",
                "ValueText": "-",
                "Value": null
            },
            {
                "ParameterId": 17,
                "ParameterText": "Temperature Coefficient",
                "ParameterType": "String",
                "ValueId": "2617",
                "ValueText": "\u00b150ppm/\u00b0C",
                "Value": 50.0
            },
            {
                "ParameterId": 252,
                "ParameterText": "Operating Temperature",
                "ParameterType": "String",
                "ValueId": "242934",
                "ValueText": "-55\u00b0C ~ 155\u00b0C",
                "Value": null
            },
            {
                "ParameterId": 16,
                "ParameterText": "Package / Case",
                "ParameterType": "String",
                "ValueId": "39246",
                "ValueText": "0603 (1608 Metric)",
                "Value": 603.0
            },
            {
                "ParameterId": 1291,
                "ParameterText": "Supplier Device Package",
                "ParameterType": "String",
                "ValueId": "39245",
                "ValueText": "0603",
                "Value": null
            },
            {
                "ParameterId": 46,
                "ParameterText": "Size / Dimension",
                "ParameterType": "String",
                "ValueId": "7802",
                "ValueText": "0.063\" L x 0.031\" W (1.60mm x 0.80mm)",
                "Value": null
            },
            {
                "ParameterId": 1500,
                "ParameterText": "Height - Seated (Max)",
                "ParameterType": "String",
                "ValueId": "5314",
                "ValueText": "0.022\" (0.55mm)",
                "Value": null
            },
            {
                "ParameterId": 1127,
                "ParameterText": "Number of Terminations",
                "ParameterType": "Double",
                "ValueId": "2",
                "ValueText": "2",
                "Value": null
            },
            {
                "ParameterId": 1531,
                "ParameterText": "Failure Rate",
                "ParameterType": "String",
                "ValueId": "1",
                "ValueText": "-",
                "Value": null
            }
        ]
    }
}
```
