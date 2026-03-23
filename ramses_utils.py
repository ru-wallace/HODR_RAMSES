    
from pathlib import Path
from dotenv import load_dotenv
import traceback
import itertools
import os, sys
import serial
import serial.tools.list_ports as serialist
import pandas as pd
from datetime import datetime
from time import sleep, time
import numpy as np
from enum import StrEnum, Flag
import json
import threading
import queue

BAUDRATE = 9600
BYTESIZE = 8
PARITY = 'N'
TIMEOUT = 1 # seconds
XONXOFF = True

class DeviceTypes(Flag):
    MicroFlu = 2
    IOM = 4
    COM = 8
    IPS = 9
    SAMIP = 10
    SCM = 12
    SAM = 16
    DFM = 20
    ADM = 24


def write(ser:serial.Serial, message:str|bytes):
    if isinstance(message, str):
        message = bytes.fromhex(message)
    ser.write(message)

def read(ser:serial.Serial, num_bytes:int=None, timeout_s:int=0.5, wait_for_data:bool=False):



    received_bytes = b''

    start = datetime.now()
    start_time = time()
    new_received = False
    while (datetime.now() - start).seconds < timeout_s:
        new_received = False
        while ser.in_waiting:
            new_received = True
            
            received_bytes += ser.read(ser.in_waiting)
            if num_bytes is not None and len(received_bytes) >= num_bytes:
                return received_bytes
            sleep(0.2)
        if new_received and wait_for_data:
            parsed = parse_serial_data(received_bytes, ips_chan=None)
            if parsed is not None and "integration_time" in parsed:
                break
        sleep(0.1)

    if len(received_bytes) == 0:
        return None
    
    #print(f"Received {len(received_bytes)} bytes from {ser.port}")
    return received_bytes



def poll_ips_device(ser:serial.Serial, ips_chan:str):
    message = f'23 {ips_chan} 00 80 B0 00 00 01'
    write(ser, message)
    response = read(ser, 50)
    if response is not None and len(response) > 0:
        rxBytes = format_binary_data(response)
        if rxBytes[4] == 255:
            sn = f'{rxBytes[8]:02X}{rxBytes[7]:02X}'
            dev_type = DeviceTypes(rxBytes[8] >> 3)
            return {"port": ser.port, "serial_number": sn, "device_type": dev_type, "ips_chan": ips_chan}
    return None

def  scan() -> list[dict]:
    devices = []
    for port in serialist.comports():
        if not port.device.startswith('/dev/ttyUSB'):
            continue
        print(f"Scanning port: {port.device}")
        with serial.Serial(port=port.device, baudrate=BAUDRATE, bytesize=BYTESIZE, parity=PARITY, timeout=TIMEOUT, xonxoff=XONXOFF) as ser:
            

            ser.flush()
            ser.reset_input_buffer()
            ser.reset_output_buffer()
            initial_ips_chan = "00"
            device = poll_ips_device(ser, initial_ips_chan)
            if device is not None:
                #print(json.dumps(device, indent=4))
                print(f"Found device on port {ser.port} with serial number {device['serial_number']} and type {device['device_type']}")
                if device["device_type"] == DeviceTypes.IPS:
                    for ips_chan in ['02', '04', '06', '08']:
                        device = poll_ips_device(ser, ips_chan)
                        if device is not None:
                            devices.append(device)
                else:
                    devices.append(device)
    return devices


def format_binary_data(data:bytes)-> bytes:
        data = data.replace(b'@g', b'\x13') # 0x40 0x67 -> 0x13 Xoff
        data = data.replace(b'@f', b'\x11') # 0x40 0x66 -> 0x11 Xon
        data = data.replace(b'@e', b'#') # 0x40 0x65 -> 0x23 #
        data = data.replace(b'@d', b'@') # 0x40 0x64 -> 0x40 @
        return data

def get_corrected_integration_time_ms(time_ms):
    possible_times = np.power(2, np.arange(2, 14))
    return possible_times[np.argmin(np.abs(possible_times - time_ms))]
    

def get_integration_time_code(time_ms):
    code = int(np.log2(time_ms)-1)
    
    return code
    

def int_time_code_to_hex(code):
    return f'{code:02x}'

def parse_header_segment(segment:bytes):
    return {
        "package_type": "header",
        "serial_number": f'{segment[8]:02X}{segment[7]:02X}',
        "device_type": DeviceTypes(segment[8] >> 3).name,
        "firmware": f'{segment[10]:x}.{segment[9]:02x}'
    }

def parse_SAM_data_segment(segment:bytes):

    sam_dict = {
        "package_type": "SAM_data"
    }


    data_section = segment[7:]

    if segment[4] == 0x07:

        sam_dict.update({
            "package_type": "SAM_header",
            "integration_time": 2 * 2**int(segment[7])
        })
    
    data = []
    for x in range(0, len(data_section)-2, 2):
        num = int.from_bytes(data_section[x:x+2], 'little') 
        data.append(num)

    sam_dict["data"] = data

    return sam_dict

def parse_IP_data_segment(segment:bytes):
    return {
        "package_type": "IP_data",
        "x": segment[11],
        "y": segment[12]
    }

def parse_serial_data(data:bytes, ips_chan:str=None):
    """ Parse the serial data and return a dictionary with the data.
        The data is split into segments by the '#' character.
        The first segment is the header and the rest are the data segments.
        Segments are identified as follows:
        If the byte at index 4 is 255, the segment is a header.
        If the byte at index 4 is 254, the segment is an error message.
        If the byte at index 4 is 0x30 or 0x00 the segment is SAM data 
            - the header segment of the SAM data has 0x07 at the byte at index 4
            - the byte at index 7 of a SAM header can be processed to gives the integration time of the data
            - (2* (2^byte7)) = integration time in ms
        If the byte at index 3 is 0x20, the segment is IP (inclination and pressure data)

    """
    split_data = [b'#' + x for x in data.split(b'#')][1:]
    formatted_data = [format_binary_data(x) for x in split_data]
    parsed_data = {"data": []}
    for i, segment in enumerate(formatted_data):
        
        if ips_chan is not None and (segment[1] & 0b1111) != int(ips_chan): # Check the data is from this device
                continue
        
        if segment[4] == 255:
            header = parse_header_segment(segment)
            parsed_data.update({
                "device_type": header["device_type"],
                "serial_number": header["serial_number"],
                "firmware": header["firmware"]
            })
            
        elif segment[4] == 254:
            print(f"Error segment {i}: {segment}")

        if segment[3] == 0x30 or segment[3] == 0x00:
            sam_data = parse_SAM_data_segment(segment)
            #print(f"SAM data segment {i}: \n{sam_data}")
            parsed_data["data"].extend(sam_data["data"])
            if "integration_time" in sam_data:
                parsed_data["integration_time"] = sam_data["integration_time"]
            
        elif segment[3] == 0x20:
            ip_data = parse_IP_data_segment(segment)
            parsed_data["ip"] = {
                "x": ip_data["x"],
                "y": ip_data["y"]
            }

    return parsed_data


if __name__ == "__main__":

    # Example usage
    print("Scanning for devices...")
    dev_list = scan()

    for i, dev in enumerate(dev_list):
        print(f"Device {i}:")
        for key, value in dev.items():
            print(f"\t{key}: {value}")
