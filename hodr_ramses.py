"""
hodr_ramses.py

Scans for RAMSES devices, opens a connection to each one, and captures 5 spectra on each

"""

import ramses_utils as ru
import ranses
from spectrum import Spectrum
from pathlib import Path
import serial
import time

start_time = time.time()


DATA_DIR = Path("/home/ru-admin/RAMSES_DATA")


def process_function(spectrum: Spectrum):
    print(f"Processed spectrum: {spectrum.serial_number} at {spectrum.timestamp}. Integration time: {spectrum.integration_time} ms")

    timestamp = spectrum.timestamp.strftime("%Y-%m-%d")
    spectrum.append_to_file(DATA_DIR / f"{timestamp}_trios.csv")



if __name__ == "__main__":

    # Ensure the data directory exists
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    devices = ru.scan()
    print(f"Found {len(devices)} devices: {devices}")

    open_devices = []
    for device in devices:
        new_device = ranses.RamsesDevice(
            serial_number=device["serial_number"],
            port=device["port"],
            ips_chan=device["ips_chan"],
            device_type=device["device_type"]
        )
        open_devices.append(new_device)

        if not new_device.serial_instance or not new_device.serial_instance.is_open:
            new_device.serial_instance = serial.Serial(new_device.port, baudrate=ru.BAUDRATE, bytesize=ru.BYTESIZE, parity=ru.PARITY, timeout=ru.TIMEOUT, xonxoff=ru.XONXOFF)
        #new_device.serial_instance.open()
    for i in range(5):
        for device in open_devices:
            spectrum = device.capture_spectrum(int_time_ms=0)
            process_function(spectrum)

    # Close the serial port
    for device in open_devices:
        device.serial_instance.close()
    #print("Serial port closed.")
    time_taken = time.time() - start_time
    print(f"Total time taken: {time_taken:.2f} seconds")


