# Inventory Scanner

Inventory Scanner is a desktop tool for electronics inventory management. It solves a simple but real problem: when you receive reels of SMD components (resistors, capacitors, ICs, etc.), each reel has a small Data Matrix barcode that encodes part numbers, quantities, and lot info in an ISO/IEC 15434 format. Manually transcribing these is slow and error-prone.
What it does:

    1. Decodes Data Matrix barcodes — from photos (using zxing-cpp, OpenCV, or pylibdmtx) or from a physical serial barcode scanner plugged into a COM port.
    2. Looks up full product details via the DigiKey API — manufacturer part number, category, datasheet, parameters (resistance, tolerance, package, etc.).
    3. Runs as a checkout-style GUI — type or scan a part number, instantly see product details, scan history accumulates in a side panel.
    4. Detects and merges duplicates — if the same reel is scanned twice, it identifies the duplicate, lets you merge them, and sums quantities.
    5. Exports to Google Sheets — validated scan data gets pushed to a spreadsheet for tracking or handoff to procurement/inventory systems.

## Quick Start

```bash
# Clone and enter the project
git clone <repo-url> && cd inventory_helper

# Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env   # then fill in CLIENT_ID and CLIENT_SECRET
```

## Running the App

```bash
# Launch the GUI
python -m inventory_scanner.ui
```

## CLI Tools

```bash
# Decode barcodes from photos
python -m inventory_scanner.photo_scanner photo1.jpg photo2.png

# Look up product info from saved barcode JSON
python -m inventory_scanner.info_requester data/*.json

# Export results to Google Sheets
python -m inventory_scanner.gsheets_integration

# Find and merge duplicate scans
python -m inventory_scanner.product_info_validator
```

## Environment Variables

Create a `.env` file in the project root:

```
CLIENT_ID=your_digikey_client_id
CLIENT_SECRET=your_digikey_client_secret
```

Google Sheets export also requires a service account credentials JSON file (update the path in `gsheets_integration.py`).

## Running Tests

```bash
python -m pytest tests/
```
