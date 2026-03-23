import numpy as np
from datetime import datetime
from pathlib import Path
import math
import logging
import traceback
logger = logging.getLogger()

#Time Units for conversion
US = "microseconds"
""" Microseconds """
MICROSECONDS = "microseconds"
""" Microseconds """

S = "seconds"
""" Seconds """
SECONDS = "seconds"
""" Seconds """

MS = "milliseconds"
""" Milliseconds """
MILLISECONDS = "milliseconds"
""" Milliseconds """

NS = "nanoseconds"
""" Nanoseconds """
NANOSECONDS = "nanoseconds"
""" Nanoseconds """

MAX = "max"
""" Maximum integration time """

MIN = "min"
""" Minimum integration time """

#Useful function for converting times

def convert_time(value: float|int, input_unit: str, target_unit: str) -> float|int:
    """
    Converts a time value from one unit to another.

    Args:
        value (float|int): The time value to be converted.
        input_unit (str): The unit of the input time value.
        target_unit (str): The unit to which the time value should be converted.

    Returns:
        float|int: The converted time value.

    Raises:
        None

    Examples:
        >>> convert_time(1000, "milliseconds", "seconds")
        1.0
        >>> convert_time(1, "seconds", "milliseconds")
        1000.0
    """
    if input_unit == target_unit:
        return value
    unit_dict = {"seconds": 1, "milliseconds": 1e3, "microseconds": 1e6, "nanoseconds": 1e9}
    result = value * unit_dict[target_unit] / unit_dict[input_unit]
    return result

class Spectrum:
    """
    Represents a spectrum with integration time, wavelengths, intensities, and timestamp.
    """

    def __init__(self, integration_time:int,  intensities:np.ndarray,wavelengths:np.ndarray=None, timestamp:datetime=None, temperature:float|None=None, device_type:str=None, serial_number:str=None) -> None:
        """
        Initializes a Spectrum object.

        Args:
            integration_time (int): The integration time in seconds.
            wavelengths (np.ndarray): An array of wavelengths.
            intensities (np.ndarray): An array of intensities.
            timestamp (datetime, optional): The timestamp of the spectrum. Defaults to None.
        """
        self.type = "ran"
        self.integration_time = integration_time
        
        self.wavelengths = wavelengths
        self.intensities = intensities
        self.timestamp = timestamp if timestamp is not None else datetime.now()
        self.time_str = self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        self.temperature = temperature

        self.device_type = device_type
        self.serial_number = serial_number
        
    def number_saturated(self, max_intensity:float,  wavelength_range:tuple[float,float]=None):
        """
        Returns the number of saturated intensities in the spectrum.

        Args:
            max_intensity (float): The maximum intensity value.

        Returns:
            int: The number of saturated intensities.
        """


        if wavelength_range is None:
            wavelength_range = (0, self.wavelengths.max())
            

        intensities_in_range = self.intensities[(self.wavelengths >= wavelength_range[0]) & (self.wavelengths <= wavelength_range[1])]
        return intensities_in_range[intensities_in_range>=max_intensity].size
    
    def saturation_fraction(self, max_intensity:float, wavelength_range:tuple[float,float]=None):
        """
        Returns the fraction of saturated intensities in the spectrum.

        Args:
            max_intensity (float): The maximum intensity value.
            wavelength_range (tuple[float,float]): Optional range of wavelengths to check between

        Returns:
            float: The saturation fraction.
        """

        if wavelength_range is None:
            wavelength_range = (0, self.wavelengths.max())
        num_saturated = self.number_saturated(max_intensity, wavelength_range)


            
        intensities_in_range = self.intensities[(self.wavelengths >= wavelength_range[0]) & (self.wavelengths <= wavelength_range[1])]

        return num_saturated/intensities_in_range.size



    def append_to_file(self, file:Path):
        """
        Appends the spectrum data to a file.

        Args:
            file (Path): The file to append the data to.
        """
        logger.info(f"Appending spectrum to {file}")
        try:
            timestamp_width = len(self.timestamp.strftime("%Y-%m-%d %H:%M:%S"))
            int_time_width = max(len(str(self.integration_time)), len("integration_time_us"))
            temperature_width = max(len(f"{self.temperature:3.2f}"), len("temperature"))
            max_wl_width = max(len(f"{self.wavelength_at_max():9.3f}"), len("max_wl"))
            
            if not file.exists():
                logger.info(f"Creating file {file}")
                wavelengths = [f"{i:9.3f}" for i in self.wavelengths]
                with open(file, "w") as f:
                    header = f"{'time':<{timestamp_width}}, {'integration_time_us':<{int_time_width}}, {'temperature':<{temperature_width}}, {'max':<{max_wl_width}}, {'max_wl':<{max_wl_width}}, {', '.join(wavelengths)}\n"
                    f.write(header)

            with open(file, "a") as f:
                intensities = [f"{i:9.3f}" for i in self.intensities]
                
                f.write(f"{self.timestamp.strftime('%Y-%m-%d %H:%M:%S'):<{timestamp_width}}, {self.integration_time:{int_time_width}.3f}, {self.temperature:{temperature_width}.3f}, {self.max:9.3f}, {self.wavelength_at_max():{max_wl_width}.3f}, {', '.join(intensities)}\n")
        except Exception as e:
            logger.error(f"Error in append_to_file {file}")
            logger.exception(e)
            with open("log.txt", "a") as f:
                f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} Error in append_to_file {file}\n")
                f.write("".join(traceback.format_exception(e)))

        
        
    @property
    def max(self) -> float:
        """
        Returns the maximum intensity in the spectrum.

        Returns:
            float: The maximum intensity.
        """
        return np.max(self.intensities[2:])

    @property
    def min(self) -> float:
        """
        Returns the minimum intensity in the spectrum.

        Returns:
            float: The minimum intensity.
        """
        return np.min(self.intensities)

    @property
    def integration_time_secs(self) -> float:
        """
        Returns the integration time in seconds.

        Returns:
            float: The integration time in seconds.
        """
        return convert_time(self.integration_time, MICROSECONDS, SECONDS)
    
    def intensity_at_wl(self, wavelength:float) -> float:
        """
        Returns the intensity at a given wavelength.

        Args:
            wavelength (float): The wavelength.

        Returns:
            float: The intensity at the given wavelength.
        """
        idx = np.searchsorted(self.wavelengths, wavelength, side="left")
        
        if idx > 0 and (idx == len(self.wavelengths) or math.fabs(wavelength - self.wavelengths[idx-1]) < math.fabs(wavelength - self.wavelengths[idx])):
            return self.intensities[idx-1]
        else:
            return self.intensities[idx]
        
    def wavelength_at_max(self) -> float:
        """
        Returns the wavelength at which the maximum intensity occurs.

        Returns:
            float: The wavelength at the maximum intensity.
        """
        max_points = np.array([self.wavelengths[np.argmax(self.intensities)]])
        if max_points.size > 1:
            return np.median(max_points)
        else:
            return max_points[0]
    def max_between(self, lower:float|None=None, upper:float|None=None) -> float:
        """
        Returns the maximum intensity between two wavelengths.

        Args:
            lower (float, optional): The lower wavelength. Defaults to None.
            upper (float, optional): The upper wavelength. Defaults to None.

        Returns:
            float: The maximum intensity between the two wavelengths.
        """
        if lower is None:
            lower = self.wavelengths[0]
        if upper is None:
            upper = self.wavelengths[-1]
        lower_idx = np.searchsorted(self.wavelengths, lower, side="left")
        upper_idx = np.searchsorted(self.wavelengths, upper, side="right")
        return np.max(self.intensities[lower_idx:upper_idx])
    
    def remove_wavelengths(self, wavelengths: float|list[float]|np.ndarray[float]):
        
        if isinstance(wavelengths, float):
            wavelengths = [wavelengths]
        rounded_wavelengths = np.round(self.wavelengths, 3)
        rounded_bad_wavelengths = np.round(wavelengths, 3)
        bad_idx = []
        for idx, wl in enumerate(rounded_wavelengths):
            if wl in rounded_bad_wavelengths:
                bad_idx.append(idx)
        
        if len(bad_idx) > 0:
            self.wavelengths = np.delete(self.wavelengths, bad_idx)
            self.intensities = np.delete(self.intensities, bad_idx)
                    
