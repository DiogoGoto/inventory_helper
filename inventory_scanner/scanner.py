import logging
import serial as s

from inventory_scanner.photo_scanner import DigiKeyBarcodeData, _decode_serial_payload


class Scanner:
   def __init__(self, port: str, baud_rate: int = 115200):
      self.port = port
      self.baud_rate = baud_rate
      self.serial = s.Serial(port, baudrate=self.baud_rate, timeout=1)

   def change_port(self, new_port: str, baud_rate: int | None = None) -> None:
      """Change the serial port for the scanner."""
      if getattr(self.serial, "is_open", False):
         self.serial.close()
      self.port = new_port
      self.baud_rate = baud_rate or self.baud_rate
      self.serial = s.Serial(new_port, baudrate=self.baud_rate, timeout=1)
      logging.info(f"Changed scanner port to {new_port}")

   def read_barcode(self) -> DigiKeyBarcodeData | None:
      try:
         data = _decode_serial_payload(self.serial.readline())
         logging.debug(f"Read from scanner: {data}")
         if data:
            return DigiKeyBarcodeData.from_raw_text(data)
      except Exception as e:
         logging.error(f"Error reading barcode from {self.port}: {e}")
      return None

def run_scanner(port: str) -> None:
    """Run the scanner in a loop, reading barcodes from the serial port."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    scanner = Scanner(port)
    print(f"Listening for barcodes on {port}...")
    try:
        while True:
            barcode_data = scanner.read_barcode()
            if barcode_data:
                logging.info(f"Decoded barcode: {barcode_data.raw_text}")
                logging.info(f"Parsed data: {barcode_data}")
    except KeyboardInterrupt:
        print("Exiting scanner.")

    finally:
        scanner.serial.close()
        logging.info("Scanner closed.")
if __name__ == "__main__":
      run_scanner("COM3")


