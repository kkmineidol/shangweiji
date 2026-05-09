#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Data Logger for Sensor Data
Handles recording and saving sensor data to files
"""
import csv
import os
import time
from datetime import datetime

class DataLogger:
    """
    ????????????????
    """
    def __init__(self):
        self.is_recording = False
        self.log_file = None
        self.csv_writer = None
        self.base_filename = "sensor_data"
        
    def start_logging(self, filename_prefix=None):
        """
        ??????????
        """
        if self.is_recording:
            return False
            
        # ?????????
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if filename_prefix:
            filename = f"{filename_prefix}_{timestamp}.csv"
        else:
            filename = f"{self.base_filename}_{timestamp}.csv"
        
        # ???logs??????
        os.makedirs("logs", exist_ok=True)
        filepath = os.path.join("logs", filename)
        
        try:
            # 创建并打开CSV文件
            self.log_file = open(filepath, "w", newline="", encoding="utf-8")
            self.csv_writer = csv.writer(self.log_file)
            
            # 写入表头（支持新的SENSOR格式）
            self.csv_writer.writerow(["Timestamp", "ACC_X", "ACC_Y", "ACC_Z", "GYRO_X", "GYRO_Y", "GYRO_Z", "MAG_X", "MAG_Y", "MAG_Z", "ROLL", "PITCH", "YAW", "QUAT_W", "QUAT_X", "QUAT_Y", "QUAT_Z", "TEMP", "PRESSURE", "DEPTH"])
            
            self.is_recording = True
            return True
        except Exception as e:
            print(f"Error starting logger: {e}")
            if self.log_file:
                self.log_file.close()
            return False
    
    def stop_logging(self):
        """
        ?????????
        """
        if self.is_recording:
            if self.log_file:
                self.log_file.close()
                self.log_file = None
                self.csv_writer = None
            self.is_recording = False
    
    def log_data(self, sensor_data):
        """
        ?????????????
        """
        if self.is_recording and self.csv_writer:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            
            # ??????????
            row = [
                timestamp,
                sensor_data.get("ACC_X", ""),
                sensor_data.get("ACC_Y", ""),
                sensor_data.get("ACC_Z", ""),
                sensor_data.get("GYRO_X", ""),
                sensor_data.get("GYRO_Y", ""),
                sensor_data.get("GYRO_Z", ""),
                sensor_data.get("MAG_X", ""),
                sensor_data.get("MAG_Y", ""),
                sensor_data.get("MAG_Z", ""),
                sensor_data.get("ROLL", ""),
                sensor_data.get("PITCH", ""),
                sensor_data.get("YAW", ""),
                sensor_data.get("QUAT_W", ""),
                sensor_data.get("QUAT_X", ""),
                sensor_data.get("QUAT_Y", ""),
                sensor_data.get("QUAT_Z", ""),
                sensor_data.get("TEMP", ""),
                sensor_data.get("PRESSURE", ""),
                sensor_data.get("DEPTH", "")
            ]
            
            try:
                self.csv_writer.writerow(row)
                self.log_file.flush()  # ???????????��??
            except Exception as e:
                print(f"Error logging data: {e}")
