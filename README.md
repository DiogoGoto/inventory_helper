# Inventory Scanner

Desktop app for scanning electronic component barcodes (Data Matrix), looking up product details via the DigiKey API, and exporting results to Google Sheets.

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
