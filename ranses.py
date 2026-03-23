from pathlib import Path
from dotenv import load_dotenv
import traceback

import serial

import pandas as pd
from datetime import datetime
from time import sleep
import numpy as np
from enum import StrEnum, Flag
import json
import threading
import queue
import ramses_utils as ru
from time import time
from spectrum import Spectrum
import logging

logger = logging.getLogger()

class RamsesSpectrum(Spectrum):
    def __init__(self, data:list[int], integration_time:int, device_type:ru.DeviceTypes, serial_number:str, timestamp:datetime):

        super().__init__(integration_time = integration_time, intensities=np.array(data), timestamp=timestamp)
        self.type = "ramses"
        self.device_type = device_type.name
        self.serial_number = serial_number

    def append_to_file(self, file:Path):
        try:
            timestamp_width = len(self.timestamp.strftime("%Y-%m-%d %H:%M:%S"))
            device_type_width = max(len(self.device_type), len("device_type"))
            serial_number_width = max(len(self.serial_number), len("serial_number"))
            int_time_width = max(len(str(self.integration_time)), len("integration_time_ms"))
            if not file.exists():
                with open(file, "w") as f:
                    pixel_indices = [f"{i:5d}" for i in range(len(self.intensities))]
                    f.write(f"{'timestamp':<{timestamp_width}}, {'device_type':<{device_type_width}}, {'serial_number':<{serial_number_width}}, {'integration_time_ms':<{int_time_width}}, {', '.join(pixel_indices)}\n")

            with open(file, "a") as f:
                intensities = [f"{i:5d}" for i in self.intensities]
                f.write(f"{self.timestamp.strftime('%Y-%m-%d %H:%M:%S'):<{timestamp_width}}, {self.device_type:<{device_type_width}}, {self.serial_number:<{serial_number_width}}, {self.integration_time:<{int_time_width}}, {', '.join(intensities)}\n")
        except Exception as e:
            with open("log.txt", "a") as f:
                f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} Error in append_to_file {file}\n")
                f.write("".join(traceback.format_exception(e)))


class RamsesDevice:
    def __init__(self, serial_number, port, ips_chan:str, device_type:ru.DeviceTypes, serial_instance=None):
        self.serial_number = serial_number
        self.port = port
        self.ips_chan = ips_chan
        self.device_type = device_type
        self.serial_instance = serial_instance
        self.max_integration_time = 8192
        self.processing_capture_queue = threading.Event()
        self.stop_signal = threading.Event()
        self.stopped = threading.Event()



    def set_integration_time_ms(self, time_ms:int):
        """ Set the integration time in milliseconds. The function will round the time to the nearest possible value.
        The function will return the actual integration time set in milliseconds.
        If the time is 0, the device will be set to auto-integration mode."""
        
        time_param_hex = "00"
        if time_ms != 0:
            time_ms = ru.get_corrected_integration_time_ms(time_ms)
            #print(f"Setting integration time to {time_ms}ms")
        
            time_param_code = ru.get_integration_time_code(time_ms)
            time_param_hex = ru.int_time_code_to_hex(time_param_code)
        
        device_code = "30" if self.device_type.name == "SAMIP" else "80"

        command = f'23 {self.ips_chan} 00 {device_code} 78 05 {time_param_hex} 01'

        self.write(command)
        return time_ms

    def start_measurement(self):
        command = f'23 {self.ips_chan} 00 80 A8 00 81 01'
        self.write(command)



    def capture_spectrum(self, int_time_ms:int=None):
        if int_time_ms is not None:
            self.set_integration_time_ms(int_time_ms)
        
        timestamp = datetime.now()
        self.start_measurement()
        # if int_time_ms is not None:
        #     sleep(int_time_ms/1000 + 0.5)

            
        response = self.read(timeout_s=10, wait_for_data=True)
        #print(f"Response:", response)
        if response is None:
            return None
        
        spectrum = RamsesSpectrum(data=response["data"], integration_time=response["integration_time"], device_type=self.device_type, serial_number=self.serial_number, timestamp=timestamp)
        return spectrum
    
    def write(self, data:str|bytes):

        if isinstance(data, str):
            data = bytes.fromhex(data)

        ru.write(self.serial_instance,data)

    def read(self, size:int=None, timeout_s:int=5, wait_for_data:bool=False):
        message = ru.read(self.serial_instance, size, timeout_s, wait_for_data=wait_for_data)
        if message is None:
            return None
        parsed_message = ru.parse_serial_data(message, ips_chan=self.ips_chan)
        return parsed_message
    
def open_capture_queue():
    capture_queue = queue.Queue()
    return capture_queue



def process_capture_queue(capture_queue:queue.Queue, device:RamsesDevice, process_function:callable):
    if device.processing_capture_queue.is_set():
        logger.error("Capture queue is already processing")
        return
    

    device.processing_capture_queue.set()
    logger.info(f"{device.serial_number}: Capture queue processing started")
    while True: 
            if device.stop_signal.is_set():
                logger.info(f"{device.serial_number}: Stop signal received.")
                break
            int_time = None
            try:
                int_time = capture_queue.get(timeout=10)
            except queue.Empty:
                continue


            
            if int_time is None:
                try:
                    device.serial_instance.close()
                except:
                    pass
                capture_queue.task_done()
                logger.info(f"{device.serial_number}: Capture queue stopped")
                break
            try:
                if device.serial_instance is None or device.serial_instance.closed:
                    device.serial_instance = serial.Serial(port=device.port, baudrate=9600, bytesize=8, parity='N', timeout=1, xonxoff=True)

                if device.serial_instance.closed:
                    device.serial_instance.open()
                
                device.serial_instance.flush()
                device.serial_instance.reset_input_buffer()
                device.serial_instance.reset_output_buffer()
                with open("log.txt", "a") as f:
                    print(f"Capturing spectrum with integration time {int_time}ms")
                    f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {device.serial_number}: Capturing spectrum with integration time {int_time}ms\n")
                
                start_time = time()
                measurement = device.capture_spectrum(int_time)
                elapsed_time = time() - start_time
                with open("log.txt", "a") as f:
                    print(f"Captured spectrum in {elapsed_time:.2f} seconds")
                    print(f"Captured spectrum: {measurement.serial_number} at {measurement.timestamp}")
                    print(f"Integration time: {measurement.integration_time}ms")
                    f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {device.serial_number}: Spectrum captured - type:{measurement.type}\n")
                process_function(measurement)

                with open("log.txt", "a") as f:
                    f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {device.serial_number}: Spectrum queued\n")
                

            
            except Exception as e:

                with open("log.txt", "a") as f:
                    f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {device.serial_number}: Error in process_capture_queue\n")
                    f.write("".join(traceback.format_exception(e)))
                print("Error in process_capture_queue")
                print(traceback.format_exception(e))
            finally:
                capture_queue.task_done()

    logger.info(f"{device.serial_number}: Capture queue processing stopped")
    try:
        device.serial_instance.close()
    except:
        pass
    device.stopped.set()
    device.processing_capture_queue.clear()


def start_capture_thread(device:RamsesDevice, capture_queue:queue.Queue, process_function:callable):
    capture_thread = threading.Thread(target=process_capture_queue, args=(capture_queue, device, process_function))
    capture_thread.start()
    return capture_thread

def stop_capture_thread(device:RamsesDevice):
    device.stop_signal.set()
    print(f"{device.serial_number}: Stop signal sent - waiting for capture thread to stop")
    device.stopped.wait()
    logger.info(f"{device.serial_number}: Capture thread stopped")
    device.stop_signal.clear()




if __name__ == "__main__":
    
    devices = ru.scan()
    if not devices:
        print("No devices found")
        exit(1)

    print(f"Found {len(devices)} devices:")
    for i, dev in enumerate(devices):
        print(f"Device {i}:")
        for key, value in dev.items():
            print(f"\t{key}: {value}")
    
    print("Using the first device for demonstration.")
    device = RamsesDevice(serial_number=devices[0]["serial_number"], port=devices[0]["port"], ips_chan=devices[0]["ips_chan"], device_type=devices[0]["device_type"])


    capture_queue = open_capture_queue()
    
    def process_function(spectrum):
        print(f"Processed spectrum: {spectrum.serial_number} at {spectrum.timestamp}")
        spectrum.append_to_file(Path("spectrum_data.csv"))

    start_capture_thread(device, capture_queue, process_function)
    
    # Add integration times to the queue
    for int_time in [0, 200, 0, 10, None]:
        capture_queue.put(int_time)
    
    # Wait for the queue to be processed
    capture_queue.join()
    stop_capture_thread(device)
    print("Capture thread stopped. Exiting.")