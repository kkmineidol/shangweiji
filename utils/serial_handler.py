#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Serial Handler for Sensor Data
Handles serial communication and data parsing
"""
import serial
import threading
import os
from PyQt5.QtCore import QObject, pyqtSignal, QThread

class SerialHandler(QObject):
    """
    Serial Handler Class
    """
    data_received = pyqtSignal(str)
    connection_status_changed = pyqtSignal(bool)
    error_occurred = pyqtSignal(str)
    
    def __init__(self):
        super().__init__()
        self.serial_port = None
        self.baudrate = 115200
        self.timeout = 0.1
    
    @property
    def is_connected(self):
        """
        Check if serial port is connected
        """
        return self.serial_port is not None and self.serial_port.is_open
    
    def connect(self, port, baudrate=115200):
        """
        Connect to serial port
        """
        try:
            self.serial_port = serial.Serial(
                port=port,
                baudrate=baudrate,
                timeout=self.timeout
            )
            self.connection_status_changed.emit(True)
            return True
        except Exception as e:
            error_msg = f"Error connecting to serial port: {e}"
            print(error_msg)
            self.error_occurred.emit(error_msg)
            return False
    
    def disconnect(self):
        """
        Disconnect serial port
        """
        if self.serial_port and self.serial_port.is_open:
            try:
                self.serial_port.close()
            except:
                pass
        self.serial_port = None
        self.connection_status_changed.emit(False)
    
    def write(self, data):
        """
        Send data to serial port
        """
        if self.serial_port and self.serial_port.is_open:
            try:
                if isinstance(data, str):
                    data = data.encode('utf-8')
                self.serial_port.write(data)
                return True
            except Exception as e:
                error_msg = f"Error writing to serial port: {e}"
                print(error_msg)
                self.error_occurred.emit(error_msg)
                return False
        return False
    
    def send_attitude_format(self, format_value):
        """
        Send attitude output format to ESP32S3
        """
        cmd = f"SET_FORMAT:{format_value}\n"
        return self.write(cmd)
    
    def send_mode_command(self, mode_name):
        """
        Send mode switch command to ESP32S3
        """
        cmd = f"SET_MODE:{mode_name}\n"
        return self.write(cmd)
    
    def send_calibrate_command(self):
        """
        Send calibrate command to ESP32S3
        """
        cmd = "SET_CALIBRATE:1\n"
        return self.write(cmd)
    
    def send_get_mode_command(self):
        """
        Send get mode command to ESP32S3
        """
        cmd = "GET_MODE\n"
        return self.write(cmd)
    
    def send_cal_mode_command(self, mode):
        """
        Send calibration mode command to ESP32S3
        """
        cmd = f"CAL_MODE:{mode}\n"
        return self.write(cmd)
    
    def read_line(self):
        """
        Read one line of data
        """
        if self.serial_port and self.serial_port.is_open:
            try:
                line = self.serial_port.readline().decode('utf-8', errors='replace')
                # 可选调试输出：设置环境变量 SERIAL_DEBUG=1 将打印每次读取的原始行
                try:
                    if os.getenv('SERIAL_DEBUG') == '1':
                        print(f"[SERIAL_DEBUG] read_line -> {repr(line)}")
                except Exception:
                    pass
                return line
            except Exception as e:
                # 忽略句柄无效错误，因为这通常是由于串口已关闭导致的
                if "句柄无效" not in str(e):
                    error_msg = f"Error reading serial port: {e}"
                    print(error_msg)
                    self.error_occurred.emit(error_msg)
                return ""
        return ""
    
    def get_available_ports(self):
        """
        Get list of available serial ports
        """
        import serial.tools.list_ports
        ports = []
        try:
            for port in serial.tools.list_ports.comports():
                ports.append(port.device)
        except:
            pass
        return ports
    
    def parse_sensor_data(self, data_str):
        """
        Parse sensor data
        Supports multiple data formats
        """
        parsed_data = {}
        stripped = data_str.strip()

        # 可选解析调试输出
        try:
            if os.getenv('SERIAL_DEBUG') == '1':
                print(f"[SERIAL_DEBUG] parse_sensor_data input -> {repr(stripped)}")
        except Exception:
            pass

        # Try MODE_CONFIRMED format parsing
        if stripped.startswith('MODE_CONFIRMED:'):
            try:
                import json
                json_part = stripped.split('MODE_CONFIRMED:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    parsed_data = {
                        'MODE_CONFIRMED': True,
                        'mode': json_data.get('mode', 0),
                        'name': json_data.get('name', 'AUTO'),
                        'cal_mode': json_data.get('cal_mode', 0),
                        'cal_name': json_data.get('cal_name', 'XY')
                    }
                    return parsed_data
            except Exception as e:
                pass
        
        # Try MODE_QUEUED format parsing
        if stripped.startswith('MODE_QUEUED:'):
            try:
                import json
                json_part = stripped.split('MODE_QUEUED:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    parsed_data = {
                        'MODE_QUEUED': True,
                        'mode': json_data.get('mode', 0),
                        'message': json_data.get('message', '')
                    }
                    return parsed_data
            except Exception as e:
                pass
        
        # Try MODE_CANCEL format parsing
        if stripped.startswith('MODE_CANCEL:'):
            try:
                import json
                json_part = stripped.split('MODE_CANCEL:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    parsed_data = {
                        'MODE_CANCEL': True,
                        'reason': json_data.get('reason', '')
                    }
                    return parsed_data
            except Exception as e:
                pass
        
        # Try MODE_ERROR format parsing
        if stripped.startswith('MODE_ERROR:'):
            try:
                import json
                json_part = stripped.split('MODE_ERROR:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    parsed_data = {
                        'MODE_ERROR': True,
                        'error': json_data.get('error', '')
                    }
                    return parsed_data
            except Exception as e:
                pass
        
        # Try CALIBRATE format parsing
        if stripped.startswith('CALIBRATE:'):
            try:
                import json
                json_part = stripped.split('CALIBRATE:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    parsed_data = {
                        'CALIBRATE': True,
                        'status': json_data.get('status', ''),
                        'message': json_data.get('message', ''),
                        'reason': json_data.get('reason', ''),
                        'temperature': json_data.get('temperature', 0),
                        'error': json_data.get('error', '')
                    }
                    return parsed_data
            except Exception as e:
                pass
        
        # Try CAL_MODE_CONFIRMED format parsing
        if stripped.startswith('CAL_MODE_CONFIRMED:'):
            try:
                import json
                json_part = stripped.split('CAL_MODE_CONFIRMED:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    parsed_data = {
                        'CAL_MODE_CONFIRMED': True,
                        'mode': json_data.get('mode', 0),
                        'name': json_data.get('name', 'XY')
                    }
                    return parsed_data
            except Exception as e:
                pass
        
        # Try SENSOR format parsing (new primary format)
        if stripped.startswith('SENSOR:'):
            try:
                import json
                # Extract JSON part
                json_part = stripped.split('SENSOR:', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    
                    # Field name mapping for SENSOR format (updated with quaternion support)
                    field_mapping = {
                        'ax': 'ACC_X',
                        'ay': 'ACC_Y',
                        'az': 'ACC_Z',
                        'gx': 'GYRO_X',
                        'gy': 'GYRO_Y',
                        'gz': 'GYRO_Z',
                        'mx': 'MAG_X',
                        'my': 'MAG_Y',
                        'mz': 'MAG_Z',
                        'roll': 'ROLL',
                        'pitch': 'PITCH',
                        'yaw': 'YAW',
                        'qw': 'QUAT_W',
                        'qx': 'QUAT_X',
                        'qy': 'QUAT_Y',
                        'qz': 'QUAT_Z'
                    }
                    
                    for key, value in json_data.items():
                        if key in field_mapping:
                            mapped_key = field_mapping[key]
                            if isinstance(value, (int, float)):
                                parsed_data[mapped_key] = float(value)
                    
                    if parsed_data:  # Only return if we actually parsed something
                        try:
                            if os.getenv('SERIAL_DEBUG') == '1':
                                print(f"[SERIAL_DEBUG] SENSOR parsed -> {parsed_data}")
                        except Exception:
                            pass
                        return parsed_data
            except Exception as e:
                pass  # SENSOR parsing failed, try other formats
        
        # Try BMP_DATA format parsing
        if stripped.startswith('BMP_DATA,'):
            try:
                import json
                # Extract JSON part
                json_part = stripped.split('BMP_DATA,', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    
                    # Field name mapping for MAG_BMP_DATA
                    field_mapping = {
                        'temperature': 'TEMP',
                        'pressure': 'PRESSURE',
                        'depth': 'DEPTH',
                        'mag_x': 'MAG_X',
                        'mag_y': 'MAG_Y',
                        'mag_z': 'MAG_Z',
                        'mx': 'MAG_X',
                        'my': 'MAG_Y',
                        'mz': 'MAG_Z'
                    }
                    
                    for key, value in json_data.items():
                        if key in field_mapping:
                            mapped_key = field_mapping[key]
                            if isinstance(value, (int, float)):
                                parsed_data[mapped_key] = float(value)
                    
                    if parsed_data:  # Only return if we actually parsed something
                        try:
                            if os.getenv('SERIAL_DEBUG') == '1':
                                print(f"[SERIAL_DEBUG] MAG_BMP_DATA parsed -> {parsed_data}")
                        except Exception:
                            pass
                        return parsed_data
            except Exception as e:
                pass  # MAG_BMP_DATA parsing failed, try other formats
        
        # Try ICM_DATA format parsing
        if stripped.startswith('ICM_DATA,'):
            try:
                import json
                # Extract JSON part
                json_part = stripped.split('ICM_DATA,', 1)[1]
                if json_part.strip().startswith('{') and json_part.strip().endswith('}'):
                    json_data = json.loads(json_part.strip())
                    
                    # Field name mapping for ICM_DATA
                    field_mapping = {
                        'accel_x': 'ACC_X',
                        'accel_y': 'ACC_Y',
                        'accel_z': 'ACC_Z',
                        'gyro_x': 'GYRO_X',
                        'gyro_y': 'GYRO_Y',
                        'gyro_z': 'GYRO_Z'
                    }
                    
                    for key, value in json_data.items():
                        if key in field_mapping:
                            mapped_key = field_mapping[key]
                            if isinstance(value, (int, float)):
                                parsed_data[mapped_key] = float(value)
                    
                    if parsed_data:  # Only return if we actually parsed something
                        try:
                            if os.getenv('SERIAL_DEBUG') == '1':
                                print(f"[SERIAL_DEBUG] ICM_DATA parsed -> {parsed_data}")
                        except Exception:
                            pass
                        return parsed_data
            except Exception as e:
                pass  # ICM_DATA parsing failed, try other formats
        
        # Try RAW format parsing
        if data_str.strip().startswith('RAW,'):
            try:
                # Split data by commas
                parts = data_str.strip().split(',')
                if len(parts) >= 12:
                    # RAW format: RAW,temperature,pressure,depth,accel_x,accel_y,accel_z,gyro_x,gyro_y,gyro_z,mag_x,mag_y,mag_z
                    # Field mapping based on ESP32S3 sensor_data_t structure
                    field_names = ['TEMP', 'PRESSURE', 'DEPTH', 'ACC_X', 'ACC_Y', 'ACC_Z', 'GYRO_X', 'GYRO_Y', 'GYRO_Z', 'MAG_X', 'MAG_Y', 'MAG_Z']
                    
                    # Start from index 1 to skip 'RAW' prefix
                    for i, field_name in enumerate(field_names):
                        if i + 1 < len(parts):
                            try:
                                parsed_data[field_name] = float(parts[i + 1])
                            except:
                                pass
                    
                    # Validate temperature value
                    if 'TEMP' in parsed_data:
                        temp_value = parsed_data['TEMP']
                        # Check if temperature is within reasonable range (-40 to 125 degrees)
                        if temp_value < -40 or temp_value > 125:
                            # If temperature is out of range, check if it's actually accelerometer data
                            # This could happen if the data format is different than expected
                            if 'ACC_X' in parsed_data and abs(parsed_data['ACC_X']) < 20:
                                # Swap fields if accelerometer data is within reasonable range
                                # This handles the case where data format is RAW,accel_x,accel_y,accel_z,...
                                if len(parts) >= 13:
                                    try:
                                        # Re-map fields with corrected order
                                        parsed_data['ACC_X'] = float(parts[1])
                                        parsed_data['ACC_Y'] = float(parts[2])
                                        parsed_data['ACC_Z'] = float(parts[3])
                                        parsed_data['GYRO_X'] = float(parts[4])
                                        parsed_data['GYRO_Y'] = float(parts[5])
                                        parsed_data['GYRO_Z'] = float(parts[6])
                                        parsed_data['MAG_X'] = float(parts[7])
                                        parsed_data['MAG_Y'] = float(parts[8])
                                        parsed_data['MAG_Z'] = float(parts[9])
                                        parsed_data['TEMP'] = float(parts[10])
                                        parsed_data['PRESSURE'] = float(parts[11])
                                        parsed_data['DEPTH'] = float(parts[12])
                                    except:
                                        pass
                    
                    return parsed_data
            except:
                pass  # RAW parsing failed, try other formats
        
        # Try JSON format parsing
        json_parsed = False
        try:
            import json
            # Handle SERIAL_DATA prefix
            if data_str.strip().startswith('SERIAL_DATA,'):
                data_str = data_str.strip().split('SERIAL_DATA,', 1)[1]
            
            if data_str.strip().startswith('{') and data_str.strip().endswith('}'):
                json_data = json.loads(data_str.strip())
                
                # Field name mapping: map ESP32S3 lowercase field names to uppercase
                field_mapping = {
                    'temperature': 'TEMP',
                    'pressure': 'PRESSURE',
                    'depth': 'DEPTH',
                    'accel_x': 'ACC_X',
                    'accel_y': 'ACC_Y',
                    'accel_z': 'ACC_Z',
                    'gyro_x': 'GYRO_X',
                    'gyro_y': 'GYRO_Y',
                    'gyro_z': 'GYRO_Z',
                    'mag_x': 'MAG_X',
                    'mag_y': 'MAG_Y',
                    'mag_z': 'MAG_Z',
                    'roll': 'ROLL',
                    'pitch': 'PITCH',
                    'yaw': 'YAW'
                }
                
                for key, value in json_data.items():
                    # Use mapped field name if available, otherwise use original (uppercase)
                    mapped_key = field_mapping.get(key, key.upper())
                    if isinstance(value, (int, float)):
                        parsed_data[mapped_key] = float(value)
                    else:
                        parsed_data[mapped_key] = str(value)
                json_parsed = True
        except:
            pass  # Not JSON format, try other methods
        
        # If JSON parsing failed, try other formats
        if not json_parsed:
            try:
                # Handle comma-separated key-value pairs
                pairs = data_str.strip().split(',')
                for pair in pairs:
                    if ':' in pair:
                        key_value = pair.split(':', 1)
                        if len(key_value) == 2:
                            key = key_value[0].strip().upper()
                            value = key_value[1].strip()
                            try:
                                parsed_data[key] = float(value)
                            except:
                                parsed_data[key] = value
            except:
                pass
        
        # If there's pressure data but no depth data, calculate depth from pressure
        if 'PRESSURE' in parsed_data and 'DEPTH' not in parsed_data:
            try:
                pressure = parsed_data['PRESSURE']
                # Depth calculation formula: depth = (atmospheric_pressure - pressure) / 10
                # Atmospheric pressure: 1013.25 hPa
                atmospheric_pressure = 1013.25
                depth = (atmospheric_pressure - pressure) / 10
                # Ensure depth is not negative
                depth = max(0, depth)
                # Round to one decimal place for 0.1m precision
                depth = round(depth, 1)
                parsed_data['DEPTH'] = depth
            except:
                pass
        
        return parsed_data

class SerialReaderThread(QThread):
    """
    Serial Reader Thread Class
    """
    data_received = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    
    def __init__(self, serial_handler):
        super().__init__()
        self.serial_handler = serial_handler
        self.running = False
    
    def run(self):
        """
        Reading loop
        """
        self.running = True
        try:
            if os.getenv('SERIAL_DEBUG') == '1':
                print("[SERIAL_DEBUG] SerialReaderThread started")
        except Exception:
            pass
        while self.running:
            # 检查串口是否打开
            if not self.serial_handler.serial_port or not self.serial_handler.serial_port.is_open:
                break
                
            try:
                line = self.serial_handler.read_line()
                try:
                    if line and os.getenv('SERIAL_DEBUG') == '1':
                        print(f"[SERIAL_DEBUG] SerialReaderThread got line: {repr(line)}")
                except Exception:
                    pass
                if line:
                    self.data_received.emit(line)
            except Exception as e:
                # 忽略句柄无效错误，因为这通常是由于串口已关闭导致的
                if "句柄无效" not in str(e):
                    self.error_occurred.emit(str(e))
                break
    
    def stop(self):
        """
        Stop reading thread
        """
        self.running = False
        # 不等待线程结束，让线程自然退出
        # self.wait(timeout=1.0)
