"""
Main Window for CH340 Serial Monitor
Implements the GUI interface for the serial monitor application
"""

import sys
import time
import os
import requests
import asyncio
import json
import math
from datetime import datetime
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QComboBox, QCheckBox, QTextEdit, QGridLayout, 
    QGroupBox, QApplication, QMessageBox, QFrame, QLineEdit
)
from PyQt5.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt5.QtGui import QFont, QPalette, QColor, QPixmap, QIcon
from PyQt5.QtCore import Qt, QTimer, QSize
from utils.serial_handler import SerialHandler, SerialReaderThread
from utils.data_logger import DataLogger
from utils.attitude_estimator import AttitudeEstimator
try:
    import websockets
except ImportError:
    websockets = None


# WebSocket客户端线程类
class WebSocketClientThread(QThread):
    # 自定义信号
    data_received = pyqtSignal(str)  # 接收原始数据
    connection_status_changed = pyqtSignal(bool)  # 连接状态变化
    error_occurred = pyqtSignal(str)  # 错误信息
    info_message = pyqtSignal(str)  # 一般信息
    
    def __init__(self, websocket_url):
        super().__init__()
        self.websocket_url = websocket_url
        self.is_connected = False
        self.stop_flag = False
        self.loop = None
        
    def run(self):
        # 创建新的事件循环
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.connect_websocket())
        except Exception as e:
            self.error_occurred.emit(f"WebSocket连接异常: {str(e)}")
        finally:
            self.loop.close()
    
    async def connect_websocket(self):
        """连接WebSocket服务器"""
        reconnect_count = 0
        max_reconnect_attempts = 3  # 最大重连次数为3次
        first_connection = True  # 标记是否是首次连接
        
        while not self.stop_flag:
            try:
                self.info_message.emit(f"正在尝试连接到: {self.websocket_url}")
                
                # 使用更简单的连接方式，避免参数不兼容
                websocket = await websockets.connect(self.websocket_url)
                
                self.is_connected = True
                self.connection_status_changed.emit(True)
                reconnect_count = 0  # 重置重连计数
                first_connection = False  # 已成功连接过
                
                self.info_message.emit(f"WebSocket连接成功: {self.websocket_url}")
                
                # 持续监听消息
                try:
                    async for message in websocket:
                        if self.stop_flag:
                            break
                        self.data_received.emit(message)
                except Exception as e:
                    self.error_occurred.emit(f"接收消息时出错: {str(e)}")
                finally:
                    await websocket.close()
                        
            except ConnectionRefusedError as e:
                self.error_occurred.emit(f"连接被拒绝: {str(e)}")
                if not self.stop_flag:
                    if first_connection:
                        self.is_connected = False
                        self.connection_status_changed.emit(False)
                        first_connection = False
                        await asyncio.sleep(2)
                    else:
                        reconnect_count += 1
                        if reconnect_count <= max_reconnect_attempts:
                            self.error_occurred.emit(f"连接被拒绝 (尝试重连 {reconnect_count}/{max_reconnect_attempts})")
                            self.is_connected = False
                            self.connection_status_changed.emit(False)
                            await asyncio.sleep(2)
                        else:
                            self.error_occurred.emit(f"连接被拒绝 (已达到最大重连次数)")
                            self.is_connected = False
                            self.connection_status_changed.emit(False)
                            break
            except asyncio.TimeoutError as e:
                self.error_occurred.emit(f"连接超时: {str(e)}")
                if not self.stop_flag:
                    if first_connection:
                        self.is_connected = False
                        self.connection_status_changed.emit(False)
                        first_connection = False
                        await asyncio.sleep(2)
                    else:
                        reconnect_count += 1
                        if reconnect_count <= max_reconnect_attempts:
                            self.error_occurred.emit(f"连接超时 (尝试重连 {reconnect_count}/{max_reconnect_attempts})")
                            self.is_connected = False
                            self.connection_status_changed.emit(False)
                            await asyncio.sleep(2)
                        else:
                            self.error_occurred.emit(f"连接超时 (已达到最大重连次数)")
                            self.is_connected = False
                            self.connection_status_changed.emit(False)
                            break
            except Exception as e:
                self.error_occurred.emit(f"WebSocket连接错误: {str(e)}")
                if not self.stop_flag:
                    if first_connection:
                        self.is_connected = False
                        self.connection_status_changed.emit(False)
                        first_connection = False
                        await asyncio.sleep(2)
                    else:
                        reconnect_count += 1
                        if reconnect_count <= max_reconnect_attempts:
                            self.error_occurred.emit(f"WebSocket连接错误 (尝试重连 {reconnect_count}/{max_reconnect_attempts}): {str(e)}")
                            self.is_connected = False
                            self.connection_status_changed.emit(False)
                            await asyncio.sleep(2)
                        else:
                            self.error_occurred.emit(f"WebSocket连接错误 (已达到最大重连次数): {str(e)}")
                            self.is_connected = False
                            self.connection_status_changed.emit(False)
                            break
                else:
                    self.is_connected = False
                    self.connection_status_changed.emit(False)
                    break
    
    def stop(self):
        """停止WebSocket连接"""
        self.stop_flag = True
        if self.loop:
            # 在事件循环中安全地关闭连接
            asyncio.run_coroutine_threadsafe(self.close_websocket(), self.loop)
    
    async def close_websocket(self):
        """关闭WebSocket连接"""
        pass  # 实际上会在run循环中检测stop_flag来断开连接

class MainWindow(QMainWindow):
    """
    主窗口类，实现CH340串口监控界面
    """
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CH340串口上位机")
        self.setGeometry(100, 100, 1200, 800)
        
        # 设置窗口图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(script_dir, "resources", "app_icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        
        # Modern Minimalist：高级灰 × 暖白底 ×  burnt orange 点睛
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f5f5f0;
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
            }
            QLabel {
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                color: #1a1a2e;
            }
            QPushButton {
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
            }
            QComboBox {
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                border: 1px solid #d1d5db;
                border-radius: 8px;
                padding: 4px 8px;
                background-color: #ffffff;
                color: #1a1a2e;
            }
            QComboBox QAbstractItemView {
                background-color: #ffffff;
                color: #1a1a2e;
                selection-background-color: #2d3748;
                border: 1px solid #d1d5db;
            }
            QCheckBox {
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                spacing: 8px;
                color: #1a1a2e;
            }
            QGroupBox {
                font-weight: bold;
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                border: 1px solid #e5e7eb;
                border-radius: 12px;
                margin-top: 1ex;
                padding-top: 10px;
                background-color: #ffffff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 14px;
                padding: 0 8px 0 8px;
                font-size: 12pt;
                font-weight: bold;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                color: #2d3748;
            }
            QTextEdit {
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Consolas", "Courier New", monospace;
                border: 1px solid #d1d5db;
                border-radius: 8px;
                background-color: #fafaf8;
                color: #1a1a2e;
            }
        """)

        # 初始化组件
        self.serial_handler = SerialHandler()
        self.data_logger = DataLogger()
        self.reader_thread = None
        
        # 初始化姿态估计器
        self.attitude_estimator = AttitudeEstimator(filter_type='ekf', dt=0.005)  # 200Hz采样率
        self.attitude_estimator.set_euler_order("XZY")  # 默认XY显示，使用XZY顺序避免yaw万向锁
        
        # 初始化时间戳跟踪
        self.last_process_time = None
        
        # 是否直接输出原始传感器数据（不应用任何滤波/温度补偿/姿态融合）
        # 如果为 True，系统将跳过 AttitudeEstimator 的所有处理，直接显示并记录原始 ACC/GYRO/MAG 数据
        self.raw_sensor_output = False
        
        # 是否禁用上位机姿态解算（使用ESP32S3提供的姿态数据）
        # 如果为 True，系统将不进行姿态解算，直接使用串口传来的ROLL/PITCH/YAW数据
        self.disable_attitude_estimation = True
        
        # 当前设备模式
        self.current_device_mode = 'AUTO'
        self.MODE_LIST = ['AUTO', 'I2C_SLAVE', 'PURE']
        
        # 模式切换防抖动和超时检查
        self.mode_debounce_timer = QTimer()
        self.mode_debounce_timer.setSingleShot(True)
        self.mode_debounce_timer.timeout.connect(self._send_mode_command_after_debounce)
        self.mode_timeout_timer = QTimer()
        self.mode_timeout_timer.setSingleShot(True)
        self.mode_timeout_timer.timeout.connect(self._on_mode_timeout)
        self.pending_mode = None
        self.previous_mode = 'AUTO'
        self.mode_switching = False
        
        # 姿态输出模式
        self.attitude_output_mode = "XY"
        self.CAL_MODE_LIST = ['XY', 'XZ', 'YZ']
        
        # 姿态输出模式切换防抖动和超时检查
        self.cal_mode_debounce_timer = QTimer()
        self.cal_mode_debounce_timer.setSingleShot(True)
        self.cal_mode_debounce_timer.timeout.connect(self._send_cal_mode_command_after_debounce)
        self.cal_mode_timeout_timer = QTimer()
        self.cal_mode_timeout_timer.setSingleShot(True)
        self.cal_mode_timeout_timer.timeout.connect(self._on_cal_mode_timeout)
        self.pending_cal_mode = None
        self.previous_cal_mode = 'XY'
        self.cal_mode_switching = False
        
        # 串口数据显示模式
        self.show_serial_data = False
        
        # 数据缓冲和限流机制
        self.sensor_data_buffer = None  # 存储最新的传感器数据
        self.last_sensor_data = {}  # 存储上次显示的数据，用于脏标记
        self.display_update_timer = QTimer()  # 定时更新显示
        self.display_update_timer.timeout.connect(self.update_display_from_buffer)
        self.display_update_interval = 8  # 120Hz刷新率（约8ms）
        self.display_update_timer.setInterval(self.display_update_interval)
        
        # 双包数据合并缓冲区（用于合并 ICM_DATA 和 MAG_BMP_DATA）
        self.icm_data_buffer = None  # 存储 ICM_DATA
        self.mag_bmp_data_buffer = None  # 存储 MAG_BMP_DATA
        self.last_data_merge_time = 0  # 上次合并数据的时间戳
        
        # 数据分析器相关
        self.analyzer_process = None
        self.analyzer_output_file = None
        
        # 追踪当前连接类型
        self.current_connection_type = 'SERIAL'  # 默认为串口连接
        
        # 是否正在处理WebSocket连接
        self.processing_websocket_connection = False
        
        # WebSocket相关属性
        self.websocket_thread = None
        self.websocket_client = None
        
        # 创建图例区域
        self.legend_frame = None
        
        # 单位状态变量
        self.acc_unit = "g"        # "g" 或 "m/s²"
        self.gyro_unit = "dps"     # "dps" 或 "rad/s"
        self.mag_unit = "uT"       # "uT" 或 "mG"
        self.angle_unit = "deg"    # "deg" 或 "rad"
        
        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 顶部控制面板
        self.create_top_control_panel(layout)
        
        # 创建传感器数据显示区域
        self.create_sensor_display_area(layout)
        
        # 初始化传感器数据与UI标签映射（在UI标签创建完成后）
        self.sensor_mappings = {
            'ACC_X': self.acc_x_label,
            'ACC_Y': self.acc_y_label,
            'ACC_Z': self.acc_z_label,
            'GYRO_X': self.gyro_x_label,
            'GYRO_Y': self.gyro_y_label,
            'GYRO_Z': self.gyro_z_label,
            'MAG_X': self.mag_x_label,
            'MAG_Y': self.mag_y_label,
            'MAG_Z': self.mag_z_label,
            'ROLL': self.roll_label,
            'PITCH': self.pitch_label,
            'YAW': self.yaw_label,
            'QUAT_W': self.quat_w_label,
            'QUAT_X': self.quat_x_label,
            'QUAT_Y': self.quat_y_label,
            'QUAT_Z': self.quat_z_label,
            'TEMP': self.temp_label,
            'PRESSURE': self.pressure_label,
            'DEPTH': self.depth_label
        }
        
        # 底部配置区域
        self.create_bottom_config_area(layout)
        
        # 日志显示区域
        self.create_log_display(layout)
        
        # 连接信号
        self.connect_signals()
        
        # 初始化模式
        self.current_mode = 'USART'  # 默认为USART模式
        
        # 日期天气时间显示区域（直接放在底部）
        self.create_datetime_weather_display(parent_layout=layout)
        
        # 更新端口列表
        self.update_port_list()
        
        # 定时器用于定期更新端口列表
        self.port_refresh_timer = QTimer()
        self.port_refresh_timer.timeout.connect(self.update_port_list)
        self.port_refresh_timer.start(2000)  # 每2秒更新一次
    
    def create_top_control_panel(self, parent_layout):
        """创建顶部控制面板"""
        # 创建一个主水平布局来包含两个部分
        main_control_layout = QHBoxLayout()
        
        # 左侧：主要串口控制组
        control_group = QGroupBox("串口控制")
        control_layout = QHBoxLayout(control_group)
        
        # 创建一个水平布局放置左侧控件（端口、波特率、连接按钮）
        left_controls_layout = QHBoxLayout()
        
        # 端口选择
        port_label = QLabel("端口:")
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(120)
        
        # 波特率选择
        baud_label = QLabel("波特率:")
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["1200", "2400", "4800", "9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"])
        self.baud_combo.setCurrentText("115200")
        # 当波特率改变时，同步更新上传速率下拉框
        self.baud_combo.currentTextChanged.connect(self.on_baud_rate_changed)
        
        # 连接按钮
        self.connect_btn = QPushButton("")  # 空文本，只显示图标
        self.connect_btn.clicked.connect(self.toggle_connection)
        
        # 加载连接图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        connect_path = os.path.join(script_dir, "resources", "connect.png")
        try:
            connect_pixmap = QPixmap(connect_path)
            if connect_pixmap and not connect_pixmap.isNull():
                scaled_connect_pixmap = connect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.connect_btn.setIcon(QIcon(scaled_connect_pixmap))
                self.connect_btn.setIconSize(QSize(30, 30))
        except:
            pass  # 如果图标加载失败，不设置图标
        
        self.connect_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d3748;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 20px;
                font-weight: bold;
                font-size: 12pt;
                min-width: 40px;
                min-height: 40px;
            }
            QPushButton:hover {
                background-color: rgba(45, 55, 72, 60);
            }
            QPushButton:pressed {
                background-color: rgba(45, 55, 72, 120);
            }
        """)
        
        # 将左侧控件添加到左侧布局
        left_controls_layout.addWidget(port_label)
        left_controls_layout.addWidget(self.port_combo)
        left_controls_layout.addWidget(baud_label)
        left_controls_layout.addWidget(self.baud_combo)
        left_controls_layout.addWidget(self.connect_btn)
        
        # STA/AP/USART模式切换开关
        sta_ap_usart_layout = QHBoxLayout()
        
        # 创建模式选择容器，包含每个模式的开关和状态指示器
        mode_container = QWidget()
        mode_layout = QHBoxLayout(mode_container)
        mode_layout.setSpacing(10)
        
        # STA模式容器
        sta_container = QWidget()
        sta_layout = QVBoxLayout(sta_container)
        sta_layout.setAlignment(Qt.AlignCenter)
        sta_layout.setSpacing(2)
        
        # STA状态指示器
        self.sta_status_indicator = QLabel()
        self.sta_status_indicator.setFixedSize(12, 12)
        self.sta_status_indicator.setStyleSheet(
            "border-radius: 6px;"  # 半径为6的圆形
            "background-color: #EF4444;"  # 默认为红色（未连接）
        )
        
        # STA模式开关
        self.sta_switch = QPushButton("STA")
        self.sta_switch.setCheckable(True)
        self.sta_switch.setStyleSheet("""
            QPushButton {
                background-color: #e5e7eb;
                border: 2px solid #d1d5db;
                border-radius: 12px;
                color: #6b7280;
                font-weight: bold;
                width: 50px;
                height: 25px;
            }
            QPushButton:checked {
                background-color: #2d3748;
                border: 2px solid #2d3748;
                color: white;
            }
        """)

        sta_layout.addWidget(self.sta_status_indicator)
        sta_layout.addWidget(self.sta_switch)

        # AP模式容器
        ap_container = QWidget()
        ap_layout = QVBoxLayout(ap_container)
        ap_layout.setAlignment(Qt.AlignCenter)
        ap_layout.setSpacing(2)
        
        # AP状态指示器
        self.ap_status_indicator = QLabel()
        self.ap_status_indicator.setFixedSize(12, 12)
        self.ap_status_indicator.setStyleSheet(
            "border-radius: 6px;"  # 半径为6的圆形
            "background-color: #EF4444;"  # 默认为红色（未连接）
        )
        
        # AP模式开关
        self.ap_switch = QPushButton("AP")
        self.ap_switch.setCheckable(True)
        self.ap_switch.setStyleSheet("""
            QPushButton {
                background-color: #e5e7eb;
                border: 2px solid #d1d5db;
                border-radius: 12px;
                color: #6b7280;
                font-weight: bold;
                width: 50px;
                height: 25px;
            }
            QPushButton:checked {
                background-color: #2d3748;
                border: 2px solid #2d3748;
                color: white;
            }
        """)

        ap_layout.addWidget(self.ap_status_indicator)
        ap_layout.addWidget(self.ap_switch)
        
        # USART模式容器
        usart_container = QWidget()
        usart_layout = QVBoxLayout(usart_container)
        usart_layout.setAlignment(Qt.AlignCenter)
        usart_layout.setSpacing(2)
        
        # USART状态指示器
        self.usart_status_indicator = QLabel()
        self.usart_status_indicator.setFixedSize(12, 12)
        self.usart_status_indicator.setStyleSheet(
            "border-radius: 6px;"  # 半径为6的圆形
            "background-color: #EF4444;"  # 默认为红色（未连接）
        )
        
        # USART模式开关
        self.usart_switch = QPushButton("USART")
        self.usart_switch.setCheckable(True)
        self.usart_switch.setStyleSheet("""
            QPushButton {
                background-color: #e5e7eb;
                border: 2px solid #d1d5db;
                border-radius: 12px;
                color: #6b7280;
                font-weight: bold;
                width: 60px;
                height: 25px;
            }
            QPushButton:checked {
                background-color: #2d3748;
                border: 2px solid #2d3748;
                color: white;
            }
        """)

        usart_layout.addWidget(self.usart_status_indicator)
        usart_layout.addWidget(self.usart_switch)

        # 将模式容器添加到布局
        mode_layout.addWidget(sta_container)
        mode_layout.addWidget(ap_container)
        mode_layout.addWidget(usart_container)
        
        # 确保三个开关互斥
        self.sta_switch.clicked.connect(self.on_mode_switch_clicked)
        self.ap_switch.clicked.connect(self.on_mode_switch_clicked)
        self.usart_switch.clicked.connect(self.on_mode_switch_clicked)
        
        # 默认选择USART模式
        self.usart_switch.setChecked(True)
        self.update_mode_status_indicators()
        
        # 将开关添加到右侧布局
        sta_ap_usart_layout.addWidget(QLabel("模式:"))
        sta_ap_usart_layout.addWidget(mode_container)
        
        # 将左侧控件和右侧模式选择控件添加到主控件布局
        control_layout.addLayout(left_controls_layout)  # 左侧控件
        control_layout.addStretch(1)  # 伸缩项，占据剩余空间
        control_layout.addLayout(sta_ap_usart_layout)  # 右侧模式选择
        
        # 右侧：网络设置面板
        network_settings_widget = QWidget()
        network_settings_widget.setFixedWidth(250)  # 设置固定宽度
        network_settings_layout = QVBoxLayout(network_settings_widget)
        network_settings_layout.setContentsMargins(10, 5, 10, 5)  # 设置边距
        
        # 为STA模式添加IP地址输入框
        self.ip_input = QLineEdit()
        self.ip_input.setPlaceholderText("请输入IP地址")
        self.ip_input.setVisible(False)  # 初始隐藏
        self.ip_input.setMinimumWidth(150)
        self.ip_input.setMaximumWidth(200)
        # 绑定回车键事件到连接操作
        self.ip_input.returnPressed.connect(self.toggle_connection)
        ip_layout = QHBoxLayout()
        ip_layout.addWidget(QLabel("IP地址:"))
        ip_layout.addWidget(self.ip_input)
        
        # 为WebSocket模式添加WebSocket URL输入框
        self.websocket_url_input = QLineEdit()
        self.websocket_url_input.setPlaceholderText("ws://192.168.1.100:8080/ws")
        self.websocket_url_input.setVisible(False)  # 初始隐藏
        self.websocket_url_input.setMinimumWidth(150)
        self.websocket_url_input.setMaximumWidth(200)
        websocket_layout = QHBoxLayout()
        websocket_layout.addWidget(QLabel("WS URL:"))
        websocket_layout.addWidget(self.websocket_url_input)
        
        # 为AP模式添加控件
        self.ssid_input = QLineEdit()
        self.ssid_input.setPlaceholderText("网络名称(SSID)")
        self.ssid_input.setVisible(False)  # 初始隐藏
        self.ssid_input.setMinimumWidth(150)
        self.ssid_input.setMaximumWidth(200)
        ssid_layout = QHBoxLayout()
        ssid_layout.addWidget(QLabel("SSID:"))
        ssid_layout.addWidget(self.ssid_input)
        
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("密码")
        self.password_input.setVisible(False)  # 初始隐藏
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setMinimumWidth(150)
        self.password_input.setMaximumWidth(200)
        password_layout = QHBoxLayout()
        password_layout.addWidget(QLabel("密码:"))
        password_layout.addWidget(self.password_input)
        
        self.scan_network_btn = QPushButton("扫描网络")
        self.scan_network_btn.setVisible(False)  # 初始隐藏
        self.scan_network_btn.setMinimumWidth(100)
        self.scan_network_btn.clicked.connect(self.scan_networks)
        
        # 添加WebSocket连接按钮
        self.websocket_connect_btn = QPushButton("WebSocket连接")
        self.websocket_connect_btn.setVisible(False)  # 初始隐藏
        self.websocket_connect_btn.setMinimumWidth(100)
        self.websocket_connect_btn.clicked.connect(self.toggle_websocket_connection)
        
        # 将控件添加到网络设置面板
        network_settings_layout.addLayout(ip_layout)
        network_settings_layout.addLayout(websocket_layout)
        network_settings_layout.addLayout(ssid_layout)
        network_settings_layout.addLayout(password_layout)
        network_settings_layout.addWidget(self.scan_network_btn)
        network_settings_layout.addWidget(self.websocket_connect_btn)
        
        # 将左右两部分添加到主布局
        main_control_layout.addWidget(control_group)
        main_control_layout.addWidget(network_settings_widget)
        
        # 将主布局添加到父布局
        parent_layout.addLayout(main_control_layout)
    
    def create_sensor_display_area(self, parent_layout):
        """创建传感器数据显示区域"""
        # 自定义传感器组，重写resizeEvent以跟踪大小变化
        class SensorGroupBox(QGroupBox):
            def __init__(self, title=""):
                super().__init__(title)
                self.main_window = None
            
            def resizeEvent(self, event):
                super().resizeEvent(event)
                if self.main_window:
                    self.main_window.update_recording_indicator_position(self)
        
        sensor_group = SensorGroupBox("传感器数据")
        sensor_group.main_window = self  # 保存对主窗口的引用
        sensor_layout = QGridLayout(sensor_group)
        
        # 创建录制状态指示器
        self.recording_indicator = QLabel(sensor_group)  # 将指示器作为传感器组的子控件
        self.recording_indicator.setFixedSize(16, 16)
        self.recording_indicator.setStyleSheet(
            "border-radius: 8px;"
            "background-color: #EF4444;"
            "border: 2px solid #2d3748;"
        )
        self.recording_indicator.hide()  # 初始隐藏
        
        # 使用QTimer创建呼吸灯效果
        self.breathing_timer = QTimer()
        self.breathing_timer.timeout.connect(self.update_breathing_effect)
        self.breathing_state = 0  # 控制呼吸灯状态
        
        # ACC组
        acc_group = QGroupBox("加速度计 (ACC)")
        acc_main_layout = QVBoxLayout(acc_group)
        acc_main_layout.setContentsMargins(5, 5, 5, 5)
        
        acc_top_layout = QHBoxLayout()
        acc_top_layout.addStretch()
        self.acc_unit_symbol_label = QLabel("g")
        self.acc_unit_symbol_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        acc_top_layout.addWidget(self.acc_unit_symbol_label)
        acc_main_layout.addLayout(acc_top_layout)
        
        acc_layout = QGridLayout()
        acc_main_layout.addLayout(acc_layout)
        
        # 添加X、Y、Z轴图标
        x_axis_icon = QLabel()
        x_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        y_axis_icon = QLabel()
        y_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        z_axis_icon = QLabel()
        z_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        
        # 加载X轴图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        x_axis_path = os.path.join(script_dir, "resources", "x轴.png")
        try:
            x_pixmap = QPixmap(x_axis_path)
            if x_pixmap and not x_pixmap.isNull():
                scaled_x_pixmap = x_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                x_axis_icon.setPixmap(scaled_x_pixmap)
            else:
                x_axis_icon.setText("X")
                x_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            x_axis_icon.setText("X")
            x_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Y轴图标
        y_axis_path = os.path.join(script_dir, "resources", "y轴.png")
        try:
            y_pixmap = QPixmap(y_axis_path)
            if y_pixmap and not y_pixmap.isNull():
                scaled_y_pixmap = y_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                y_axis_icon.setPixmap(scaled_y_pixmap)
            else:
                y_axis_icon.setText("Y")
                y_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            y_axis_icon.setText("Y")
            y_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Z轴图标
        z_axis_path = os.path.join(script_dir, "resources", "Z轴缩放.png")
        try:
            z_pixmap = QPixmap(z_axis_path)
            if z_pixmap and not z_pixmap.isNull():
                scaled_z_pixmap = z_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                z_axis_icon.setPixmap(scaled_z_pixmap)
            else:
                z_axis_icon.setText("Z")
                z_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            z_axis_icon.setText("Z")
            z_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 创建传感器值标签
        self.acc_x_label = self.create_sensor_label("")
        self.acc_y_label = self.create_sensor_label("")
        self.acc_z_label = self.create_sensor_label("")
        
        # 布局安排：图标和标签在上，数值在下
        acc_x_widget = QWidget()
        acc_x_layout = QVBoxLayout(acc_x_widget)
        acc_x_layout.addWidget(x_axis_icon, 0, Qt.AlignCenter)
        acc_x_layout.addWidget(QLabel("ACC_X"), 0, Qt.AlignCenter)
        acc_layout.addWidget(acc_x_widget, 0, 0)
        acc_layout.addWidget(self.acc_x_label, 1, 0)
        
        acc_y_widget = QWidget()
        acc_y_layout = QVBoxLayout(acc_y_widget)
        acc_y_layout.addWidget(y_axis_icon, 0, Qt.AlignCenter)
        acc_y_layout.addWidget(QLabel("ACC_Y"), 0, Qt.AlignCenter)
        acc_layout.addWidget(acc_y_widget, 0, 1)
        acc_layout.addWidget(self.acc_y_label, 1, 1)
        
        acc_z_widget = QWidget()
        acc_z_layout = QVBoxLayout(acc_z_widget)
        acc_z_layout.addWidget(z_axis_icon, 0, Qt.AlignCenter)
        acc_z_layout.addWidget(QLabel("ACC_Z"), 0, Qt.AlignCenter)
        acc_layout.addWidget(acc_z_widget, 0, 2)
        acc_layout.addWidget(self.acc_z_label, 1, 2)
        
        self.acc_unit_name_label = QLabel("重力加速度")
        self.acc_unit_name_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.acc_unit_name_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        acc_layout.addWidget(self.acc_unit_name_label, 2, 0, 1, 3)
        
        # GYRO组
        gyro_group = QGroupBox("陀螺仪 (GYRO)")
        gyro_main_layout = QVBoxLayout(gyro_group)
        gyro_main_layout.setContentsMargins(5, 5, 5, 5)
        
        gyro_top_layout = QHBoxLayout()
        gyro_top_layout.addStretch()
        self.gyro_unit_symbol_label = QLabel("°/s")
        self.gyro_unit_symbol_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        gyro_top_layout.addWidget(self.gyro_unit_symbol_label)
        gyro_main_layout.addLayout(gyro_top_layout)
        
        gyro_layout = QGridLayout()
        gyro_main_layout.addLayout(gyro_layout)
        
        # 添加X、Y、Z轴图标
        x_axis_icon = QLabel()
        x_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        y_axis_icon = QLabel()
        y_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        z_axis_icon = QLabel()
        z_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        
        # 加载X轴图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        x_axis_path = os.path.join(script_dir, "resources", "x轴.png")
        try:
            x_pixmap = QPixmap(x_axis_path)
            if x_pixmap and not x_pixmap.isNull():
                scaled_x_pixmap = x_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                x_axis_icon.setPixmap(scaled_x_pixmap)
            else:
                x_axis_icon.setText("X")
                x_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            x_axis_icon.setText("X")
            x_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Y轴图标
        y_axis_path = os.path.join(script_dir, "resources", "y轴.png")
        try:
            y_pixmap = QPixmap(y_axis_path)
            if y_pixmap and not y_pixmap.isNull():
                scaled_y_pixmap = y_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                y_axis_icon.setPixmap(scaled_y_pixmap)
            else:
                y_axis_icon.setText("Y")
                y_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            y_axis_icon.setText("Y")
            y_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Z轴图标
        z_axis_path = os.path.join(script_dir, "resources", "Z轴缩放.png")
        try:
            z_pixmap = QPixmap(z_axis_path)
            if z_pixmap and not z_pixmap.isNull():
                scaled_z_pixmap = z_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                z_axis_icon.setPixmap(scaled_z_pixmap)
            else:
                z_axis_icon.setText("Z")
                z_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            z_axis_icon.setText("Z")
            z_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 创建传感器值标签
        self.gyro_x_label = self.create_sensor_label("")
        self.gyro_y_label = self.create_sensor_label("")
        self.gyro_z_label = self.create_sensor_label("")
        
        # 布局安排：图标和标签在上，数值在下
        gyro_x_widget = QWidget()
        gyro_x_layout = QVBoxLayout(gyro_x_widget)
        gyro_x_layout.addWidget(x_axis_icon, 0, Qt.AlignCenter)
        gyro_x_layout.addWidget(QLabel("GYRO_X"), 0, Qt.AlignCenter)
        gyro_layout.addWidget(gyro_x_widget, 0, 0)
        gyro_layout.addWidget(self.gyro_x_label, 1, 0)
        
        gyro_y_widget = QWidget()
        gyro_y_layout = QVBoxLayout(gyro_y_widget)
        gyro_y_layout.addWidget(y_axis_icon, 0, Qt.AlignCenter)
        gyro_y_layout.addWidget(QLabel("GYRO_Y"), 0, Qt.AlignCenter)
        gyro_layout.addWidget(gyro_y_widget, 0, 1)
        gyro_layout.addWidget(self.gyro_y_label, 1, 1)
        
        gyro_z_widget = QWidget()
        gyro_z_layout = QVBoxLayout(gyro_z_widget)
        gyro_z_layout.addWidget(z_axis_icon, 0, Qt.AlignCenter)
        gyro_z_layout.addWidget(QLabel("GYRO_Z"), 0, Qt.AlignCenter)
        gyro_layout.addWidget(gyro_z_widget, 0, 2)
        gyro_layout.addWidget(self.gyro_z_label, 1, 2)
        
        self.gyro_unit_name_label = QLabel("角速度")
        self.gyro_unit_name_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.gyro_unit_name_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        gyro_layout.addWidget(self.gyro_unit_name_label, 2, 0, 1, 3)
        
        # MAG组
        mag_group = QGroupBox("磁力计 (MAG)")
        mag_main_layout = QVBoxLayout(mag_group)
        mag_main_layout.setContentsMargins(5, 5, 5, 5)
        
        mag_top_layout = QHBoxLayout()
        mag_top_layout.addStretch()
        self.mag_unit_symbol_label = QLabel("μT")
        self.mag_unit_symbol_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        mag_top_layout.addWidget(self.mag_unit_symbol_label)
        mag_main_layout.addLayout(mag_top_layout)
        
        mag_layout = QGridLayout()
        mag_main_layout.addLayout(mag_layout)
        
        # 添加X、Y、Z轴图标
        x_axis_icon = QLabel()
        x_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        y_axis_icon = QLabel()
        y_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        z_axis_icon = QLabel()
        z_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        
        # 加载X轴图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        x_axis_path = os.path.join(script_dir, "resources", "x轴.png")
        try:
            x_pixmap = QPixmap(x_axis_path)
            if x_pixmap and not x_pixmap.isNull():
                scaled_x_pixmap = x_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                x_axis_icon.setPixmap(scaled_x_pixmap)
            else:
                x_axis_icon.setText("X")
                x_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            x_axis_icon.setText("X")
            x_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Y轴图标
        y_axis_path = os.path.join(script_dir, "resources", "y轴.png")
        try:
            y_pixmap = QPixmap(y_axis_path)
            if y_pixmap and not y_pixmap.isNull():
                scaled_y_pixmap = y_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                y_axis_icon.setPixmap(scaled_y_pixmap)
            else:
                y_axis_icon.setText("Y")
                y_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            y_axis_icon.setText("Y")
            y_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Z轴图标
        z_axis_path = os.path.join(script_dir, "resources", "Z轴缩放.png")
        try:
            z_pixmap = QPixmap(z_axis_path)
            if z_pixmap and not z_pixmap.isNull():
                scaled_z_pixmap = z_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                z_axis_icon.setPixmap(scaled_z_pixmap)
            else:
                z_axis_icon.setText("Z")
                z_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            z_axis_icon.setText("Z")
            z_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 创建传感器值标签
        self.mag_x_label = self.create_sensor_label("")
        self.mag_y_label = self.create_sensor_label("")
        self.mag_z_label = self.create_sensor_label("")
        
        # 布局安排：图标和标签在上，数值在下
        mag_x_widget = QWidget()
        mag_x_layout = QVBoxLayout(mag_x_widget)
        mag_x_layout.addWidget(x_axis_icon, 0, Qt.AlignCenter)
        mag_x_layout.addWidget(QLabel("MAG_X"), 0, Qt.AlignCenter)
        mag_layout.addWidget(mag_x_widget, 0, 0)
        mag_layout.addWidget(self.mag_x_label, 1, 0)
        
        mag_y_widget = QWidget()
        mag_y_layout = QVBoxLayout(mag_y_widget)
        mag_y_layout.addWidget(y_axis_icon, 0, Qt.AlignCenter)
        mag_y_layout.addWidget(QLabel("MAG_Y"), 0, Qt.AlignCenter)
        mag_layout.addWidget(mag_y_widget, 0, 1)
        mag_layout.addWidget(self.mag_y_label, 1, 1)
        
        mag_z_widget = QWidget()
        mag_z_layout = QVBoxLayout(mag_z_widget)
        mag_z_layout.addWidget(z_axis_icon, 0, Qt.AlignCenter)
        mag_z_layout.addWidget(QLabel("MAG_Z"), 0, Qt.AlignCenter)
        mag_layout.addWidget(mag_z_widget, 0, 2)
        mag_layout.addWidget(self.mag_z_label, 1, 2)
        
        self.mag_unit_name_label = QLabel("磁感应强度")
        self.mag_unit_name_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.mag_unit_name_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        mag_layout.addWidget(self.mag_unit_name_label, 2, 0, 1, 3)
        
        # ANGLE组
        angle_group = QGroupBox("姿态角 (ANGLE)")
        angle_main_layout = QVBoxLayout(angle_group)
        angle_main_layout.setContentsMargins(5, 5, 5, 5)
        
        angle_top_layout = QHBoxLayout()
        angle_top_layout.addStretch()
        self.angle_unit_symbol_label = QLabel("°")
        self.angle_unit_symbol_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        angle_top_layout.addWidget(self.angle_unit_symbol_label)
        angle_main_layout.addLayout(angle_top_layout)
        
        angle_layout = QGridLayout()
        angle_main_layout.addLayout(angle_layout)
        
        # 添加X、Y、Z轴图标（分别代表Roll、Pitch、Yaw）
        x_axis_icon = QLabel()
        x_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        y_axis_icon = QLabel()
        y_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        z_axis_icon = QLabel()
        z_axis_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        
        # 加载X轴图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        x_axis_path = os.path.join(script_dir, "resources", "x轴.png")
        try:
            x_pixmap = QPixmap(x_axis_path)
            if x_pixmap and not x_pixmap.isNull():
                scaled_x_pixmap = x_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                x_axis_icon.setPixmap(scaled_x_pixmap)
            else:
                x_axis_icon.setText("X")
                x_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            x_axis_icon.setText("X")
            x_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Y轴图标
        y_axis_path = os.path.join(script_dir, "resources", "y轴.png")
        try:
            y_pixmap = QPixmap(y_axis_path)
            if y_pixmap and not y_pixmap.isNull():
                scaled_y_pixmap = y_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                y_axis_icon.setPixmap(scaled_y_pixmap)
            else:
                y_axis_icon.setText("Y")
                y_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            y_axis_icon.setText("Y")
            y_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Z轴图标
        z_axis_path = os.path.join(script_dir, "resources", "Z轴缩放.png")
        try:
            z_pixmap = QPixmap(z_axis_path)
            if z_pixmap and not z_pixmap.isNull():
                scaled_z_pixmap = z_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                z_axis_icon.setPixmap(scaled_z_pixmap)
            else:
                z_axis_icon.setText("Z")
                z_axis_icon.setAlignment(Qt.AlignCenter)
        except:
            z_axis_icon.setText("Z")
            z_axis_icon.setAlignment(Qt.AlignCenter)
        
        # 创建传感器值标签（分别代表Roll、Pitch、Yaw）
        self.roll_label = self.create_sensor_label("")
        self.pitch_label = self.create_sensor_label("")
        self.yaw_label = self.create_sensor_label("")
        
        # 布局安排：图标和标签在上，数值在下
        roll_widget = QWidget()
        roll_layout = QVBoxLayout(roll_widget)
        roll_layout.addWidget(x_axis_icon, 0, Qt.AlignCenter)
        roll_layout.addWidget(QLabel("ROLL"), 0, Qt.AlignCenter)
        angle_layout.addWidget(roll_widget, 0, 0)
        angle_layout.addWidget(self.roll_label, 1, 0)
        
        pitch_widget = QWidget()
        pitch_layout = QVBoxLayout(pitch_widget)
        pitch_layout.addWidget(y_axis_icon, 0, Qt.AlignCenter)
        pitch_layout.addWidget(QLabel("PITCH"), 0, Qt.AlignCenter)
        angle_layout.addWidget(pitch_widget, 0, 1)
        angle_layout.addWidget(self.pitch_label, 1, 1)
        
        yaw_widget = QWidget()
        yaw_layout = QVBoxLayout(yaw_widget)
        yaw_layout.addWidget(z_axis_icon, 0, Qt.AlignCenter)
        yaw_layout.addWidget(QLabel("YAW"), 0, Qt.AlignCenter)
        angle_layout.addWidget(yaw_widget, 0, 2)
        angle_layout.addWidget(self.yaw_label, 1, 2)
        
        self.angle_unit_name_label = QLabel("角度")
        self.angle_unit_name_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.angle_unit_name_label.setStyleSheet("font-size: 11pt; font-weight: bold; font-family: 'Microsoft YaHei', 'SimHei', 'Segoe UI', Arial, sans-serif; color: #6b7280;")
        angle_layout.addWidget(self.angle_unit_name_label, 2, 0, 1, 3)
        
        # QUAT组 - 四元数显示
        quat_group = QGroupBox("四元数 (QUAT)")
        quat_layout = QGridLayout(quat_group)
        
        # 添加W、X、Y、Z图标（使用环境传感器图标样式40x40）
        w_icon = QLabel()
        w_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        x_icon = QLabel()
        x_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        y_icon = QLabel()
        y_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        z_icon = QLabel()
        z_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        
        # 加载W轴图标
        w_axis_path = os.path.join(script_dir, "resources", "x轴.png")
        try:
            w_pixmap = QPixmap(w_axis_path)
            if w_pixmap and not w_pixmap.isNull():
                scaled_w_pixmap = w_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                w_icon.setPixmap(scaled_w_pixmap)
            else:
                w_icon.setText("W")
                w_icon.setAlignment(Qt.AlignCenter)
        except:
            w_icon.setText("W")
            w_icon.setAlignment(Qt.AlignCenter)
        
        # 加载X轴图标
        x_axis_quat_path = os.path.join(script_dir, "resources", "x轴.png")
        try:
            x_quat_pixmap = QPixmap(x_axis_quat_path)
            if x_quat_pixmap and not x_quat_pixmap.isNull():
                scaled_x_quat_pixmap = x_quat_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                x_icon.setPixmap(scaled_x_quat_pixmap)
            else:
                x_icon.setText("X")
                x_icon.setAlignment(Qt.AlignCenter)
        except:
            x_icon.setText("X")
            x_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Y轴图标
        y_axis_quat_path = os.path.join(script_dir, "resources", "y轴.png")
        try:
            y_quat_pixmap = QPixmap(y_axis_quat_path)
            if y_quat_pixmap and not y_quat_pixmap.isNull():
                scaled_y_quat_pixmap = y_quat_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                y_icon.setPixmap(scaled_y_quat_pixmap)
            else:
                y_icon.setText("Y")
                y_icon.setAlignment(Qt.AlignCenter)
        except:
            y_icon.setText("Y")
            y_icon.setAlignment(Qt.AlignCenter)
        
        # 加载Z轴图标
        z_axis_quat_path = os.path.join(script_dir, "resources", "Z轴缩放.png")
        try:
            z_quat_pixmap = QPixmap(z_axis_quat_path)
            if z_quat_pixmap and not z_quat_pixmap.isNull():
                scaled_z_quat_pixmap = z_quat_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                z_icon.setPixmap(scaled_z_quat_pixmap)
            else:
                z_icon.setText("Z")
                z_icon.setAlignment(Qt.AlignCenter)
        except:
            z_icon.setText("Z")
            z_icon.setAlignment(Qt.AlignCenter)
        
        # 创建四元数值标签
        self.quat_w_label = self.create_sensor_label("")
        self.quat_x_label = self.create_sensor_label("")
        self.quat_y_label = self.create_sensor_label("")
        self.quat_z_label = self.create_sensor_label("")
        
        # 布局安排：图标和标签在上，数值在下，列宽平均分配
        w_widget = QWidget()
        w_layout = QVBoxLayout(w_widget)
        w_layout.addWidget(w_icon, 0, Qt.AlignCenter)
        w_layout.addWidget(QLabel("W"), 0, Qt.AlignCenter)
        quat_layout.addWidget(w_widget, 0, 0)
        quat_layout.addWidget(self.quat_w_label, 1, 0)
        
        x_widget = QWidget()
        x_layout = QVBoxLayout(x_widget)
        x_layout.addWidget(x_icon, 0, Qt.AlignCenter)
        x_layout.addWidget(QLabel("X"), 0, Qt.AlignCenter)
        quat_layout.addWidget(x_widget, 0, 1)
        quat_layout.addWidget(self.quat_x_label, 1, 1)
        
        y_widget = QWidget()
        y_layout = QVBoxLayout(y_widget)
        y_layout.addWidget(y_icon, 0, Qt.AlignCenter)
        y_layout.addWidget(QLabel("Y"), 0, Qt.AlignCenter)
        quat_layout.addWidget(y_widget, 0, 2)
        quat_layout.addWidget(self.quat_y_label, 1, 2)
        
        z_widget = QWidget()
        z_layout = QVBoxLayout(z_widget)
        z_layout.addWidget(z_icon, 0, Qt.AlignCenter)
        z_layout.addWidget(QLabel("Z"), 0, Qt.AlignCenter)
        quat_layout.addWidget(z_widget, 0, 3)
        quat_layout.addWidget(self.quat_z_label, 1, 3)
        
        # 设置列宽平均分配
        for i in range(4):
            quat_layout.setColumnStretch(i, 1)
        
        # ENV组 - 有边框
        env_group = QGroupBox("环境传感器 (ENV)")
        env_layout = QGridLayout(env_group)
        
        # 添加温度、气压、水深图标
        temp_icon = QLabel()
        temp_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        pressure_icon = QLabel()
        pressure_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        depth_icon = QLabel()
        depth_icon.setStyleSheet("background-color: #f5f5f0; border: 1px solid #d1d5db; border-radius: 4px; padding: 2px;")
        
        # 加载温度图标
        script_dir = os.path.dirname(os.path.abspath(__file__))
        temp_path = os.path.join(script_dir, "resources", "温度.png")
        try:
            temp_pixmap = QPixmap(temp_path)
            if temp_pixmap and not temp_pixmap.isNull():
                scaled_temp_pixmap = temp_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                temp_icon.setPixmap(scaled_temp_pixmap)
            else:
                temp_icon.setText("T")
                temp_icon.setAlignment(Qt.AlignCenter)
        except:
            temp_icon.setText("T")
            temp_icon.setAlignment(Qt.AlignCenter)
        
        # 加载气压图标
        pressure_path = os.path.join(script_dir, "resources", "气压.png")
        try:
            pressure_pixmap = QPixmap(pressure_path)
            if pressure_pixmap and not pressure_pixmap.isNull():
                scaled_pressure_pixmap = pressure_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                pressure_icon.setPixmap(scaled_pressure_pixmap)
            else:
                pressure_icon.setText("P")
                pressure_icon.setAlignment(Qt.AlignCenter)
        except:
            pressure_icon.setText("P")
            pressure_icon.setAlignment(Qt.AlignCenter)
        
        # 加载水深图标
        depth_path = os.path.join(script_dir, "resources", "水深.png")
        try:
            depth_pixmap = QPixmap(depth_path)
            if depth_pixmap and not depth_pixmap.isNull():
                scaled_depth_pixmap = depth_pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                depth_icon.setPixmap(scaled_depth_pixmap)
            else:
                depth_icon.setText("D")
                depth_icon.setAlignment(Qt.AlignCenter)
        except:
            depth_icon.setText("D")
            depth_icon.setAlignment(Qt.AlignCenter)
        
        # 创建传感器值标签
        self.temp_label = self.create_sensor_label("")
        self.pressure_label = self.create_sensor_label("")
        self.depth_label = self.create_sensor_label("")
        
        # 布局安排：图标和标签在上，数值在下
        temp_widget = QWidget()
        temp_layout = QVBoxLayout(temp_widget)
        temp_layout.addWidget(temp_icon, 0, Qt.AlignCenter)
        temp_layout.addWidget(QLabel("TEMP"), 0, Qt.AlignCenter)
        env_layout.addWidget(temp_widget, 0, 0)
        env_layout.addWidget(self.temp_label, 1, 0)
        
        pressure_widget = QWidget()
        pressure_layout = QVBoxLayout(pressure_widget)
        pressure_layout.addWidget(pressure_icon, 0, Qt.AlignCenter)
        pressure_layout.addWidget(QLabel("PRESSURE"), 0, Qt.AlignCenter)
        env_layout.addWidget(pressure_widget, 0, 1)
        env_layout.addWidget(self.pressure_label, 1, 1)
        
        depth_widget = QWidget()
        depth_layout = QVBoxLayout(depth_widget)
        depth_layout.addWidget(depth_icon, 0, Qt.AlignCenter)
        depth_layout.addWidget(QLabel("DEPTH"), 0, Qt.AlignCenter)
        env_layout.addWidget(depth_widget, 0, 2)
        env_layout.addWidget(self.depth_label, 1, 2)
        
        # 设置网格布局
        sensor_layout.addWidget(acc_group, 0, 0)
        sensor_layout.addWidget(gyro_group, 0, 1)
        sensor_layout.addWidget(mag_group, 1, 0)
        sensor_layout.addWidget(angle_group, 1, 1)
        sensor_layout.addWidget(quat_group, 0, 2)  # 四元数在右边最上面
        sensor_layout.addWidget(env_group, 1, 2)   # 环境传感器在四元数下面
        
        # 设置列宽均衡（加速度计、陀螺仪、四元数三列宽度相同）
        sensor_layout.setColumnStretch(0, 1)
        sensor_layout.setColumnStretch(1, 1)
        sensor_layout.setColumnStretch(2, 1)
        
        parent_layout.addWidget(sensor_group)
    
    def create_sensor_label(self, prefix):
        """创建传感器数据标签"""
        label = QLabel("0.00")
        label.setStyleSheet("""
            QLabel {
                background-color: #fafaf8;
                border: 1px solid #e5e7eb;
                border-radius: 8px;
                padding: 6px;
                min-width: 60px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-weight: bold;
                font-size: 11pt;
                color: #1a1a2e;
            }
        """)
        return label
    
    def create_bottom_config_area(self, parent_layout):
        """创建底部配置区域"""
        config_group = QGroupBox("配置")
        config_group.setStyleSheet("""
            QGroupBox {
                background-color: #ffffff;
                font-weight: bold;
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                border: 1px solid #e5e7eb;
                border-radius: 12px;
                margin-top: 1ex;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 14px;
                padding: 0 8px 0 8px;
                color: #2d3748;
            }
        """)
        config_layout = QHBoxLayout(config_group)
        
        # 加载背景图片
        script_dir = os.path.dirname(os.path.abspath(__file__))
        self.button_bg_path = os.path.join(script_dir, "resources", "pexels-codioful-7130552.jpg")
        
        # 创建录制按钮容器
        record_container = QWidget()
        record_layout = QHBoxLayout(record_container)  # 改为水平布局
        record_layout.setAlignment(Qt.AlignCenter)
        record_layout.setSpacing(5)  # 设置图标和文字间的间距
        
        # 录制数据按钮（使用图标+文字）
        self.record_button = QPushButton("")  # 空文本，通过子元素显示图标和文字
        self.record_button.setCheckable(True)
        self.record_button.clicked.connect(self.toggle_data_recording)
        
        # 创建图标标签
        self.record_icon_label = QLabel()
        self.record_icon_label.setAlignment(Qt.AlignCenter)
        
        # 创建文字标签
        self.record_text_label = QLabel("录制数据")
        self.record_text_label.setAlignment(Qt.AlignCenter)
        self.record_text_label.setStyleSheet("color: white; font-weight: bold;")
        
        # 加载录制开始和停止图标
        record_start_path = os.path.join(script_dir, "resources", "开启录制.png")
        record_stop_path = os.path.join(script_dir, "resources", "停止.png")
        
        # 尝试加载录制开始图标
        try:
            record_start_pixmap = QPixmap(record_start_path)
            if record_start_pixmap and not record_start_pixmap.isNull():
                scaled_record_start_pixmap = record_start_pixmap.scaled(24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.record_start_icon = QIcon(scaled_record_start_pixmap)
                # 设置初始图标
                self.record_icon_label.setPixmap(scaled_record_start_pixmap)
            else:
                # 如果图标加载失败，使用默认图标
                from PyQt5.QtGui import QPalette
                palette = self.palette()
                color = palette.color(QPalette.ButtonText)
                self.record_start_icon = self.style().standardIcon(self.style().SP_MediaPlay)
                # 设置默认图标
                self.record_icon_label.setText("▶")
        except:
            from PyQt5.QtGui import QPalette
            palette = self.palette()
            color = palette.color(QPalette.ButtonText)
            self.record_start_icon = self.style().standardIcon(self.style().SP_MediaPlay)
            # 设置默认图标
            self.record_icon_label.setText("▶")
        
        # 尝试加载录制停止图标
        try:
            record_stop_pixmap = QPixmap(record_stop_path)
            if record_stop_pixmap and not record_stop_pixmap.isNull():
                scaled_record_stop_pixmap = record_stop_pixmap.scaled(24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.record_stop_icon = QIcon(scaled_record_stop_pixmap)
            else:
                # 如果图标加载失败，使用默认图标
                from PyQt5.QtGui import QPalette
                palette = self.palette()
                color = palette.color(QPalette.ButtonText)
                self.record_stop_icon = self.style().standardIcon(self.style().SP_MediaStop)
        except:
            from PyQt5.QtGui import QPalette
            palette = self.palette()
            color = palette.color(QPalette.ButtonText)
            self.record_stop_icon = self.style().standardIcon(self.style().SP_MediaStop)
        
        # 将图标和文字添加到录制按钮容器
        record_layout.addWidget(self.record_icon_label)
        record_layout.addWidget(self.record_text_label)
        
        # 将容器添加到按钮中
        self.record_button.setLayout(record_layout)
        
        # 设置按钮样式
        self.record_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 10px;
                padding: 8px 15px;
                min-width: 120px;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
            QPushButton:checked {
                border: 2px solid #2d3748;
            }
            QPushButton:checked:hover {
                border: 2px solid #2d3748;
            }
        """)
        
        # 添加到布局
        config_layout.addWidget(self.record_button)
        config_layout.addSpacing(10)  # 增加按钮之间的间距
        
        # 创建校准按钮（使用图标+文字）
        self.calibrate_button = QPushButton("")
        self.calibrate_button.setCheckable(False)  # 校准按钮不需要切换状态
        self.calibrate_button.clicked.connect(self.send_calibrate_command)
        
        # 创建校准按钮容器
        calibrate_container = QWidget()
        calibrate_layout = QHBoxLayout(calibrate_container)
        calibrate_layout.setAlignment(Qt.AlignCenter)
        calibrate_layout.setSpacing(5)  # 设置图标和文字间的间距
        
        # 创建校准图标标签
        self.calibrate_icon_label = QLabel()
        self.calibrate_icon_label.setAlignment(Qt.AlignCenter)
        
        # 创建校准文字标签
        self.calibrate_text_label = QLabel("校准")
        self.calibrate_text_label.setAlignment(Qt.AlignCenter)
        self.calibrate_text_label.setStyleSheet("color: white; font-weight: bold;")
        
        # 加载校准图标
        calibrate_path = os.path.join(script_dir, "resources", "校准.png")
        
        # 尝试加载校准图标
        try:
            calibrate_pixmap = QPixmap(calibrate_path)
            if calibrate_pixmap and not calibrate_pixmap.isNull():
                scaled_calibrate_pixmap = calibrate_pixmap.scaled(20, 20, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.calibrate_icon_label.setPixmap(scaled_calibrate_pixmap)
            else:
                # 如果图标加载失败，使用默认图标
                self.calibrate_icon_label.setText("⚙")
        except:
            self.calibrate_icon_label.setText("⚙")
        
        # 将图标和文字添加到校准按钮容器
        calibrate_layout.addWidget(self.calibrate_icon_label)
        calibrate_layout.addWidget(self.calibrate_text_label)
        
        # 将容器添加到按钮中
        self.calibrate_button.setLayout(calibrate_layout)
        
        # 设置校准按钮样式
        self.calibrate_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 10px;
                padding: 8px 15px;
                min-width: 120px;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
        """)
        
        config_layout.addWidget(self.calibrate_button)
        config_layout.addSpacing(10)  # 增加按钮之间的间距
        
        # 创建单位切换按钮（使用图标+文字）
        self.unit_toggle_button = QPushButton("")
        self.unit_toggle_button.setCheckable(False)  # 单位切换按钮不需要切换状态
        self.unit_toggle_button.clicked.connect(self.toggle_unit_image)
        
        # 创建单位切换按钮容器
        unit_toggle_container = QWidget()
        unit_toggle_layout = QHBoxLayout(unit_toggle_container)
        unit_toggle_layout.setAlignment(Qt.AlignCenter)
        unit_toggle_layout.setSpacing(5)  # 设置图标和文字间的间距
        
        # 创建单位切换图标标签
        self.unit_toggle_icon_label = QLabel()
        self.unit_toggle_icon_label.setAlignment(Qt.AlignCenter)
        
        # 创建单位切换文字标签
        self.unit_toggle_text_label = QLabel("单位切换")
        self.unit_toggle_text_label.setAlignment(Qt.AlignCenter)
        self.unit_toggle_text_label.setStyleSheet("color: white; font-weight: bold;")
        
        # 加载单位切换图标
        unit_toggle_path = os.path.join(script_dir, "resources", "单位切换.png")
        
        # 尝试加载单位切换图标
        try:
            unit_toggle_pixmap = QPixmap(unit_toggle_path)
            if unit_toggle_pixmap and not unit_toggle_pixmap.isNull():
                scaled_unit_toggle_pixmap = unit_toggle_pixmap.scaled(20, 20, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.unit_toggle_icon_label.setPixmap(scaled_unit_toggle_pixmap)
            else:
                # 如果图标加载失败，使用默认图标
                self.unit_toggle_icon_label.setText("🔄")
        except:
            self.unit_toggle_icon_label.setText("🔄")
        
        # 将图标和文字添加到单位切换按钮容器
        unit_toggle_layout.addWidget(self.unit_toggle_icon_label)
        unit_toggle_layout.addWidget(self.unit_toggle_text_label)
        
        # 将容器添加到按钮中
        self.unit_toggle_button.setLayout(unit_toggle_layout)
        
        # 设置单位切换按钮样式
        self.unit_toggle_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 10px;
                padding: 8px 15px;
                min-width: 120px;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
        """)
        
        config_layout.addWidget(self.unit_toggle_button)
        config_layout.addSpacing(10)  # 增加按钮之间的间距
        
        # 姿态输出模式切换按键
        self.cal_mode_button = QPushButton("姿态: XY")
        self.cal_mode_button.clicked.connect(self.on_cal_mode_button_clicked)
        self.cal_mode_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 10px;
                padding: 8px 15px;
                min-width: 120px;
                font-weight: bold;
                color: white;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
        """)
        config_layout.addWidget(self.cal_mode_button)
        
        # 模式切换按键
        self.mode_button = QPushButton("模式: AUTO")
        self.mode_button.clicked.connect(self.on_mode_button_clicked)
        self.mode_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 10px;
                padding: 8px 15px;
                min-width: 120px;
                font-weight: bold;
                color: white;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
        """)
        config_layout.addWidget(self.mode_button)
        
        config_layout.addStretch()
        
        # 串口数据显示按钮（放到最右边）
        self.show_serial_button = QPushButton("打开串口数据")
        self.show_serial_button.clicked.connect(self.on_show_serial_button_clicked)
        self.show_serial_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 10px;
                padding: 8px 15px;
                min-width: 120px;
                font-weight: bold;
                color: white;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
        """)
        config_layout.addWidget(self.show_serial_button)
        
        config_layout.addSpacing(10)  # 增加按钮之间的间距
        
        # 清空按钮（放到最右边）
        self.clear_log_button = QPushButton("清空")
        self.clear_log_button.clicked.connect(self.on_clear_log)
        self.clear_log_button.setStyleSheet("""
            QPushButton {
                border: 1px solid rgba(45, 55, 72, 40);
                border-radius: 5px;
                padding: 5px 15px;
                color: white;
                background-color: #2d3748;
            }
            QPushButton:hover {
                border: 1px solid rgba(45, 55, 72, 80);
            }
            QPushButton:pressed {
                background-color: rgba(0, 0, 0, 50);
            }
        """)
        config_layout.addWidget(self.clear_log_button)
        
        parent_layout.addWidget(config_group)
    
    def create_log_display(self, parent_layout):
        """创建日志显示区域"""
        log_group = QGroupBox("日志")
        log_layout = QVBoxLayout(log_group)
        
        self.log_text = QTextEdit()
        self.log_text.setMaximumHeight(150)
        self.log_text.setReadOnly(True)
        
        log_layout.addWidget(self.log_text)
        parent_layout.addWidget(log_group)
    
    def toggle_unit_image(self):
        """切换单位"""
        if self.acc_unit == "g":
            self.acc_unit = "m/s²"
            self.gyro_unit = "rad/s"
            self.mag_unit = "mG"
            self.angle_unit = "rad"
            self.acc_unit_name_label.setText("加速度")
            self.acc_unit_symbol_label.setText("m/s²")
            self.gyro_unit_name_label.setText("角速度")
            self.gyro_unit_symbol_label.setText("rad/s")
            self.mag_unit_name_label.setText("磁感应强度")
            self.mag_unit_symbol_label.setText("mG")
            self.angle_unit_name_label.setText("弧度")
            self.angle_unit_symbol_label.setText("rad")
            self.log_message("单位已切换: ACC→m/s², GYRO→rad/s, MAG→mG, 角度→rad")
        else:
            self.acc_unit = "g"
            self.gyro_unit = "dps"
            self.mag_unit = "uT"
            self.angle_unit = "deg"
            self.acc_unit_name_label.setText("重力加速度")
            self.acc_unit_symbol_label.setText("g")
            self.gyro_unit_name_label.setText("角速度")
            self.gyro_unit_symbol_label.setText("°/s")
            self.mag_unit_name_label.setText("磁感应强度")
            self.mag_unit_symbol_label.setText("μT")
            self.angle_unit_name_label.setText("角度")
            self.angle_unit_symbol_label.setText("°")
            self.log_message("单位已切换: ACC→g, GYRO→°/s, MAG→μT, 角度→°")
        
        if self.sensor_data_buffer:
            self.update_sensor_display(self.sensor_data_buffer)
    
    def toggle_mode(self, mode):
        """切换STA/AP模式"""
        self.current_mode = mode
        self.log_message(f"模式切换至: {mode}")
    
    def on_mode_switch_clicked(self):
        """处理模式开关点击事件，确保互斥并显示相应的控件"""
        sender = self.sender()
            
        # 取消其他开关的选择状态
        if sender == self.sta_switch:
            # 如果当前不是STA模式，先断开当前连接
            if self.current_mode != 'STA':
                self.disconnect_current_connection()
            
            self.ap_switch.setChecked(False)
            self.usart_switch.setChecked(False)
            self.current_mode = 'STA'
            self.log_message("模式切换至: STA")
            # 显示IP地址输入框
            self.ip_input.setVisible(True)
            self.ssid_input.setVisible(False)
            self.password_input.setVisible(False)
            self.scan_network_btn.setVisible(False)
            self.websocket_url_input.setVisible(False)
            self.websocket_connect_btn.setVisible(False)
        elif sender == self.ap_switch:
            # 如果当前不是AP模式，先断开当前连接
            if self.current_mode != 'AP':
                self.disconnect_current_connection()
            
            self.sta_switch.setChecked(False)
            self.usart_switch.setChecked(False)
            self.current_mode = 'AP'
            self.log_message("模式切换至: AP")
            # 显示SSID、密码输入框和扫描网络按钮
            self.ip_input.setVisible(False)
            self.ssid_input.setVisible(True)
            self.password_input.setVisible(True)
            self.scan_network_btn.setVisible(True)
            self.websocket_url_input.setVisible(False)
            self.websocket_connect_btn.setVisible(False)
        elif sender == self.usart_switch:
            # 如果当前不是USART模式，先断开当前连接
            if self.current_mode != 'USART':
                self.disconnect_current_connection()
            
            self.sta_switch.setChecked(False)
            self.ap_switch.setChecked(False)
            self.current_mode = 'USART'
            self.log_message("模式切换至: USART")
            # 隐藏所有网络相关的输入框
            self.ip_input.setVisible(False)
            self.ssid_input.setVisible(False)
            self.password_input.setVisible(False)
            self.scan_network_btn.setVisible(False)
            self.websocket_url_input.setVisible(False)
            self.websocket_connect_btn.setVisible(False)
        
        # 更新模式状态指示器
        self.update_mode_status_indicators()
            
    
    def scan_networks(self):
        """扫描可用网络"""
        # 这里可以实现网络扫描功能
        # 为了演示，我们显示一个消息框
        QMessageBox.information(self, "扫描网络", "扫描网络功能将在实际应用中实现。\n当前为演示模式。")
    
    def toggle_websocket_connection(self):
        """切换WebSocket连接状态"""
        # 如果有WebSocket线程在运行，先断开连接
        if self.websocket_thread and self.websocket_thread.isRunning():
            self.disconnect_websocket()
            return
        
        # 标记正在处理WebSocket连接
        self.processing_websocket_connection = True
        
        # 尝试连接WebSocket
        websocket_url = self.websocket_url_input.text().strip()
        if not websocket_url:
            # 如果没有直接的WebSocket URL，尝试从IP输入框获取
            ip_address = self.ip_input.text().strip()
            if ip_address:
                # 构造WebSocket URL
                if ip_address.startswith('ws://'):
                    websocket_url = ip_address
                elif ip_address.startswith('http://'):
                    websocket_url = ip_address.replace('http://', 'ws://')
                else:
                    # 假设IP格式为 host:port 或 host
                    websocket_url = f"ws://{ip_address}/ws" if ':' in ip_address else f"ws://{ip_address}:80/ws"
            else:
                websocket_url = "ws://localhost:8080/ws"  # 默认URL
        
        self.log_message(f"准备连接WebSocket，URL: {websocket_url}")
        
        try:
            # 如果当前有串口读取线程在运行，先停止它
            if self.reader_thread and self.reader_thread.isRunning():
                self.reader_thread.stop()
                self.reader_thread.wait(1000)
                if self.reader_thread.isRunning():
                    self.reader_thread.terminate()
                self.reader_thread = None
            
            self.websocket_client = WebSocketClientThread(websocket_url)
            # 使用AutoConnection确保线程安全，避免阻塞
            self.websocket_client.data_received.connect(self.handle_websocket_data_received, Qt.AutoConnection)
            self.websocket_client.connection_status_changed.connect(self.handle_websocket_connection_status_changed)
            self.websocket_client.error_occurred.connect(self.handle_websocket_error_occurred)
            self.websocket_client.info_message.connect(self.handle_websocket_info_message)
            
            self.websocket_thread = self.websocket_client
            self.websocket_thread.start()
            
            self.log_message(f"正在连接WebSocket: {websocket_url}")
        except Exception as e:
            # 连接失败，清除标记
            self.processing_websocket_connection = False
            self.log_message(f"WebSocket连接失败: {str(e)}")
    
    def disconnect_websocket(self):
        """断开WebSocket连接"""
        if self.websocket_thread:
            try:
                self.websocket_client.stop()
                self.websocket_thread.quit()
                self.websocket_thread.wait(1000)  # 等待最多1秒
                if self.websocket_thread.isRunning():
                    self.websocket_thread.terminate()  # 如果还在运行，强制终止
                self.log_message("WebSocket连接已断开")
            except Exception as e:
                self.log_message(f"断开WebSocket连接时出错: {str(e)}")
            
            self.websocket_thread = None
            self.websocket_client = None
            
        # 清除WebSocket连接处理标记
        self.processing_websocket_connection = False
        
        # 清空数据合并缓冲区
        self.icm_data_buffer = None
        self.mag_bmp_data_buffer = None
        
        # 确保串口读取线程也被停止
        if self.reader_thread:
            self.reader_thread.stop()
            self.reader_thread.wait(1000)  # 等待最多1秒
            if self.reader_thread.isRunning():
                self.reader_thread.terminate()  # 如果还在运行，强制终止
            self.reader_thread = None
    
    def handle_websocket_data_received(self, raw_data):
        """处理通过WebSocket接收到的原始数据（支持双包数据合并）"""
        stripped_data = raw_data.strip()
        
        # 解析传感器数据
        parsed_data = self.serial_handler.parse_sensor_data(stripped_data)
        
        if not parsed_data:
            return
        
        # 检查是否为模式确认数据
        if parsed_data.get('MODE_CONFIRMED'):
            self.handle_mode_confirmed(parsed_data)
            return
        
        # 检查是否为模式排队数据
        if parsed_data.get('MODE_QUEUED'):
            mode = parsed_data.get('mode', 0)
            message = parsed_data.get('message', '')
            self.log_message(f"[模式排队] 模式{mode}: {message}")
            return
        
        # 检查是否为模式取消数据
        if parsed_data.get('MODE_CANCEL'):
            reason = parsed_data.get('reason', '')
            self.log_message(f"[模式取消] 原因: {reason}")
            return
        
        # 检查是否为模式错误数据
        if parsed_data.get('MODE_ERROR'):
            error = parsed_data.get('error', '')
            self.log_message(f"[模式错误] {error}")
            return
        
        # 检查是否为校准状态数据
        if parsed_data.get('CALIBRATE'):
            status = parsed_data.get('status', '')
            message = parsed_data.get('message', '')
            reason = parsed_data.get('reason', '')
            temperature = parsed_data.get('temperature', 0)
            error = parsed_data.get('error', '')
            
            if status == 'waiting':
                self.log_message(f"[校准] 等待中: {message}")
            elif status == 'start':
                self.log_message(f"[校准] 开始: {message}")
            elif status == 'done':
                self.log_message(f"[校准] 完成, 温度: {temperature}°C")
            elif status == 'cancelled':
                self.log_message(f"[校准] 已取消, 原因: {reason}")
            elif status == 'error':
                self.log_message(f"[校准] 错误: {error}")
            return
        
        # 检查是否为姿态模式确认数据
        if parsed_data.get('CAL_MODE_CONFIRMED'):
            self.handle_cal_mode_confirmed(parsed_data)
            return
        
        if parsed_data:
            # 检测数据包类型并存储到相应的缓冲区
            if stripped_data.startswith('ICM_DATA,'):
                # ICM_DATA 包：包含加速度计和陀螺仪数据
                self.icm_data_buffer = parsed_data
                
                # 如果未禁用姿态解算，则执行EKF预测步骤
                if not getattr(self, 'disable_attitude_estimation', False):
                    gyro = [parsed_data.get('GYRO_X', 0.0), parsed_data.get('GYRO_Y', 0.0), parsed_data.get('GYRO_Z', 0.0)]
                    # 计算实际时间间隔
                    current_time = time.time()
                    if self.last_process_time is not None:
                        actual_dt = current_time - self.last_process_time
                    else:
                        actual_dt = 0.039  # 默认值
                    self.last_process_time = current_time
                    self.attitude_estimator.predict(gyro, dt=actual_dt)
                
                # 调试：打印陀螺仪积分后的YAW
                yaw_deg = math.degrees(self.attitude_estimator.yaw)
                print(f"[ICM] gyro_z={gyro[2]:.2f} YAW={yaw_deg:.2f}°")
                
                # 获取当前姿态角用于显示（带零位偏移）
                roll, pitch, yaw = self.attitude_estimator.get_attitude_with_offset()
                
                mode = getattr(self, 'attitude_output_mode', 'XY')
                if mode == 'XY':
                    parsed_data['ROLL'] = round(math.degrees(roll), 2)
                    parsed_data['PITCH'] = round(math.degrees(pitch), 2)
                    parsed_data['YAW'] = 0
                elif mode == 'XZ':
                    parsed_data['ROLL'] = round(math.degrees(roll), 2)
                    parsed_data['PITCH'] = 0
                    parsed_data['YAW'] = round(math.degrees(yaw), 2)
                elif mode == 'YZ':
                    parsed_data['ROLL'] = 0
                    parsed_data['PITCH'] = round(math.degrees(pitch), 2)
                    parsed_data['YAW'] = round(math.degrees(yaw), 2)
                
                # 获取四元数用于显示
                quaternion = self.attitude_estimator.get_quaternion_with_offset()
                parsed_data['QUAT_W'] = round(quaternion[0], 4)
                parsed_data['QUAT_X'] = round(quaternion[1], 4)
                parsed_data['QUAT_Y'] = round(quaternion[2], 4)
                parsed_data['QUAT_Z'] = round(quaternion[3], 4)
                
                # 更新缓冲区用于显示
                self.sensor_data_buffer = parsed_data

                # 处理单个传感器数据
                self._process_single_sensor_data()
            elif stripped_data.startswith('BMP_DATA,'):
                # BMP_DATA 包：包含温度、气压、深度和磁力计数据
                self.mag_bmp_data_buffer = parsed_data
                # 处理单个传感器数据
                self._process_single_sensor_data()
            else:
                # 其他格式（如 RAW、JSON 等），直接更新缓冲区
                self.sensor_data_buffer = parsed_data
                
                # 如果正在记录数据，则保存
                if self.data_logger.is_recording:
                    self.data_logger.log_data(parsed_data)
    
    def handle_websocket_connection_status_changed(self, connected):
        """处理WebSocket连接状态变化"""
        if connected:
            # 加载断开连接图标
            script_dir = os.path.dirname(os.path.abspath(__file__))
            disconnect_path = os.path.join(script_dir, "resources", "断开链接.png")
            try:
                disconnect_pixmap = QPixmap(disconnect_path)
                if disconnect_pixmap and not disconnect_pixmap.isNull():
                    scaled_disconnect_pixmap = disconnect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    self.websocket_connect_btn.setIcon(QIcon(scaled_disconnect_pixmap))
                    self.websocket_connect_btn.setIconSize(QSize(30, 30))
                self.websocket_connect_btn.setText("断开连接")
            except:
                self.websocket_connect_btn.setText("断开WebSocket")
            
            # 如果当前是STA模式，也要更新主连接按钮的图标
            if self.current_mode == 'STA':
                try:
                    disconnect_pixmap = QPixmap(disconnect_path)
                    if disconnect_pixmap and not disconnect_pixmap.isNull():
                        scaled_disconnect_pixmap = disconnect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                        self.connect_btn.setIcon(QIcon(scaled_disconnect_pixmap))
                        self.connect_btn.setIconSize(QSize(30, 30))
                except:
                    pass
                
            # 记录WebSocket连接成功
            self.log_message("STA模式：WebSocket连接成功")
            
            # 连接成功，清除处理标记
            self.processing_websocket_connection = False
            
            # 启动显示更新定时器
            self.display_update_timer.start()
        else:
            # 加载连接图标
            script_dir = os.path.dirname(os.path.abspath(__file__))
            connect_path = os.path.join(script_dir, "resources", "connect.png")
            try:
                connect_pixmap = QPixmap(connect_path)
                if connect_pixmap and not connect_pixmap.isNull():
                    scaled_connect_pixmap = connect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    self.websocket_connect_btn.setIcon(QIcon(scaled_connect_pixmap))
                    self.websocket_connect_btn.setIconSize(QSize(30, 30))
                self.websocket_connect_btn.setText("WebSocket连接")
            except:
                self.websocket_connect_btn.setText("WebSocket连接")
            
            # 如果当前是STA模式，也要更新主连接按钮的图标
            if self.current_mode == 'STA':
                try:
                    connect_pixmap = QPixmap(connect_path)
                    if connect_pixmap and not connect_pixmap.isNull():
                        scaled_connect_pixmap = connect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                        self.connect_btn.setIcon(QIcon(scaled_connect_pixmap))
                        self.connect_btn.setIconSize(QSize(30, 30))
                except:
                    pass
            
            # 记录WebSocket连接断开
            self.log_message("STA模式：WebSocket连接断开")
            
            # 连接断开，清除处理标记
            self.processing_websocket_connection = False
            
            # 停止显示更新定时器
            self.display_update_timer.stop()
        
        # 更新模式状态指示器
        self.update_mode_status_indicators()
    
    def handle_websocket_error_occurred(self, error_msg):
        """处理WebSocket错误"""
        self.log_message(f"WebSocket错误: {error_msg}")
        
        # 连接错误，清除处理标记
        self.processing_websocket_connection = False
        
        # 更新模式状态指示器
        self.update_mode_status_indicators()
    
    def handle_websocket_info_message(self, info_msg):
        """处理WebSocket一般信息"""
        self.log_message(info_msg)
    
    def update_mode_status_indicators(self):
        """更新各模式的状态指示器显示"""
        # USART模式状态
        if self.current_connection_type == 'SERIAL' and self.serial_handler.is_connected:
            self.usart_status_indicator.setStyleSheet(
                "border-radius: 6px;"  # 半径为6的圆形
                "background-color: #2d3748;"  # 绿色表示已连接
            )
        else:
            self.usart_status_indicator.setStyleSheet(
                "border-radius: 6px;"  # 半径为6的圆形
                "background-color: #EF4444;"  # 红色表示未连接
            )

        # STA模式状态
        if self.current_connection_type == 'WEBSOCKET' and self.current_mode == 'STA' and self.websocket_thread and self.websocket_thread.isRunning():
            self.sta_status_indicator.setStyleSheet(
                "border-radius: 6px;"  # 半径为6的圆形
                "background-color: #2d3748;"  # 绿色表示已连接
            )
        else:
            self.sta_status_indicator.setStyleSheet(
                "border-radius: 6px;"  # 半径为6的圆形
                "background-color: #EF4444;"  # 红色表示未连接
            )

        # AP模式状态
        # 这里可以根据AP模式的连接状态更新
        # 暂时设为红色（未连接）
        self.ap_status_indicator.setStyleSheet(
            "border-radius: 6px;"  # 半径为6的圆形
            "background-color: #EF4444;"  # 红色表示未连接
        )
    
    def on_upload_rate_changed(self, value):
        """当上传速率下拉框改变时更新波特率设置"""
        # 根据上传速率设置对应的波特率
        rate_mapping = {
            "1k": "1200",
            "2k": "2400",
            "5k": "4800",
            "10k": "9600",
            "100k": "115200",
            "500k": "460800",
            "1m": "921600"
        }
        if value in rate_mapping:
            baud_rate = rate_mapping[value]
            self.baud_combo.setCurrentText(baud_rate)
            self.log_message(f"上传速率已设置为: {value} (对应波特率: {baud_rate})")
        else:
            self.log_message(f"上传速率已设置为: {value}")
    
    def on_attitude_output_changed(self, value):
        """当姿态输出选择改变时更新解算顺序（已废弃，改用按钮）"""
        pass
    
    def on_cal_mode_button_clicked(self):
        """姿态输出模式切换按键点击事件"""
        if self.cal_mode_switching:
            self.log_message("姿态模式切换中，请稍候...")
            return
        
        self.cal_mode_debounce_timer.stop()
        
        if self.pending_cal_mode is not None:
            current_index = self.CAL_MODE_LIST.index(self.pending_cal_mode)
        else:
            current_index = self.CAL_MODE_LIST.index(self.attitude_output_mode)
        
        next_index = (current_index + 1) % len(self.CAL_MODE_LIST)
        next_mode = self.CAL_MODE_LIST[next_index]
        
        if self.pending_cal_mode is None:
            self.previous_cal_mode = self.attitude_output_mode
        
        self.pending_cal_mode = next_mode
        self.attitude_output_mode = next_mode
        
        self.cal_mode_button.setText(f"姿态: {next_mode}")
        self.log_message(f"准备切换姿态模式: {next_mode} (1.5秒内无操作才生效)")
        
        self.cal_mode_debounce_timer.start(1500)
    
    def _send_cal_mode_command_after_debounce(self):
        """防抖动结束后发送姿态模式切换命令"""
        if self.pending_cal_mode is None:
            return
        
        if not self.serial_handler.is_connected:
            self.log_message("未连接设备，无法发送姿态模式切换命令")
            self.cal_mode_button.setText(f"姿态: {self.attitude_output_mode}")
            self.pending_cal_mode = None
            return
        
        self.cal_mode_switching = True
        self.serial_handler.send_cal_mode_command(self.pending_cal_mode)
        self.log_message(f"已发送姿态模式切换命令: CAL_MODE:{self.pending_cal_mode}")
        
        euler_order_mapping = {
            "XY": "XZY",
            "XZ": "ZYX",
            "YZ": "YZX"
        }
        euler_order = euler_order_mapping.get(self.pending_cal_mode, "XZY")
        self.attitude_estimator.set_euler_order(euler_order)
        
        self.cal_mode_timeout_timer.start(5000)
    
    def _on_cal_mode_timeout(self):
        """姿态模式切换超时处理"""
        if self.cal_mode_switching:
            self.log_message(f"姿态模式切换超时，恢复到: {self.previous_cal_mode}")
            self.attitude_output_mode = self.previous_cal_mode
            self.cal_mode_button.setText(f"姿态: {self.previous_cal_mode}")
            self.cal_mode_switching = False
            self.pending_cal_mode = None
            
            euler_order_mapping = {
                "XY": "XZY",
                "XZ": "ZYX",
                "YZ": "YZX"
            }
            euler_order = euler_order_mapping.get(self.previous_cal_mode, "XZY")
            self.attitude_estimator.set_euler_order(euler_order)
    
    def handle_cal_mode_confirmed(self, mode_data):
        """处理姿态模式确认"""
        mode = mode_data.get('name', 'XY')
        
        self.cal_mode_timeout_timer.stop()
        self.cal_mode_switching = False
        self.pending_cal_mode = None
        
        self.attitude_output_mode = mode
        self.cal_mode_button.setText(f"姿态: {mode}")
        
        euler_order_mapping = {
            "XY": "XZY",
            "XZ": "ZYX",
            "YZ": "YZX"
        }
        euler_order = euler_order_mapping.get(mode, "XZY")
        self.attitude_estimator.set_euler_order(euler_order)
        
        self.log_message(f"姿态模式已切换至: {mode}")
    
    def on_show_serial_button_clicked(self):
        """串口数据显示按钮点击事件"""
        if not self.show_serial_data:
            self.show_serial_data = True
            self.log_text.setReadOnly(False)
            self.show_serial_button.setText("关闭串口数据")
            self.log_message("串口数据显示已开启")
        else:
            self.show_serial_data = False
            self.log_text.setReadOnly(True)
            self.show_serial_button.setText("打开串口数据")
            self.log_message("串口数据显示已关闭")
    
    def on_mode_button_clicked(self):
        """模式切换按键点击事件"""
        if self.mode_switching:
            self.log_message("模式切换中，请稍候...")
            return
        
        self.mode_debounce_timer.stop()
        
        if self.pending_mode is not None:
            current_index = self.MODE_LIST.index(self.pending_mode)
        else:
            current_index = self.MODE_LIST.index(self.current_device_mode)
        
        next_index = (current_index + 1) % len(self.MODE_LIST)
        next_mode = self.MODE_LIST[next_index]
        
        if self.pending_mode is None:
            self.previous_mode = self.current_device_mode
        
        self.pending_mode = next_mode
        
        self.mode_button.setText(f"模式: {next_mode}")
        
        self.mode_debounce_timer.start(1500)
    
    def _send_mode_command_after_debounce(self):
        """防抖动结束后发送模式切换命令"""
        if self.pending_mode is None:
            return
        
        if not self.serial_handler.is_connected:
            self.log_message("未连接设备，无法发送模式切换命令")
            self.mode_button.setText(f"模式: {self.current_device_mode}")
            self.pending_mode = None
            return
        
        self.mode_switching = True
        self.log_message(f"正在切换模式: {self.pending_mode}")
        self.serial_handler.send_mode_command(self.pending_mode)
        
        self.mode_timeout_timer.start(5000)
    
    def _on_mode_timeout(self):
        """模式切换超时处理"""
        if self.mode_switching:
            self.log_message(f"模式切换超时，恢复到: {self.previous_mode}")
            self.current_device_mode = self.previous_mode
            self.mode_button.setText(f"模式: {self.previous_mode}")
            self.mode_switching = False
            self.pending_mode = None
            
            self.mode_indicator.setText(self.previous_mode)
            self.mode_indicator.show()
    
    def handle_mode_confirmed(self, mode_data):
        """处理模式确认"""
        mode_name = mode_data.get('name', 'AUTO')
        cal_mode = mode_data.get('cal_mode', 0)
        cal_name = mode_data.get('cal_name', 'XY')
        
        self.mode_timeout_timer.stop()
        self.mode_switching = False
        self.pending_mode = None
        
        self.current_device_mode = mode_name
        self.mode_button.setText(f"模式: {mode_name}")
        
        if mode_name == 'PURE':
            self.disable_attitude_estimation = False
            self.log_message(f"模式已切换至: {mode_name} (已启用上位机姿态解算)")
        else:
            self.disable_attitude_estimation = True
            self.log_message(f"模式已切换至: {mode_name}")
        
        self.mode_indicator.setText(mode_name)
        self.mode_indicator.show()
        
        if cal_name in ['XY', 'XZ', 'YZ']:
            self.attitude_output_mode = cal_name
            self.cal_mode_button.setText(f"姿态: {cal_name}")
            
            euler_order_mapping = {
                "XY": "XZY",
                "XZ": "ZYX",
                "YZ": "YZX"
            }
            euler_order = euler_order_mapping.get(cal_name, "XZY")
            self.attitude_estimator.set_euler_order(euler_order)
            
            self.log_message(f"姿态模式: {cal_name}")
    
    def calculate_euler_from_quaternion(self, quat_data):
        """
        从四元数计算欧拉角（根据当前XY/XZ/YZ模式）
        
        Args:
            quat_data: 包含 QUAT_W, QUAT_X, QUAT_Y, QUAT_Z 的字典
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        q = [
            quat_data.get('QUAT_W', 1.0),
            quat_data.get('QUAT_X', 0.0),
            quat_data.get('QUAT_Y', 0.0),
            quat_data.get('QUAT_Z', 0.0)
        ]
        
        mode = getattr(self, 'attitude_output_mode', 'XY')
        euler_order_mapping = {
            "XY": "XZY",
            "XZ": "ZYX",
            "YZ": "YZX"
        }
        euler_order = euler_order_mapping.get(mode, "XZY")
        
        original_order = self.attitude_estimator.euler_order
        self.attitude_estimator.set_euler_order(euler_order)
        roll, pitch, yaw = self.attitude_estimator._quat_to_euler(q)
        self.attitude_estimator.set_euler_order(original_order)
        
        return roll, pitch, yaw
    
    def on_clear_log(self):
        """清空日志显示"""
        self.log_text.clear()
    
    def on_baud_rate_changed(self, value):
        """当波特率下拉框改变时更新上传速率设置"""
        # 根据波特率设置对应的上传速率
        reverse_rate_mapping = {
            "1200": "1k",
            "2400": "2k",
            "4800": "5k",
            "9600": "10k",
            "115200": "100k",
            "460800": "500k",
            "921600": "1m"
        }
        if value in reverse_rate_mapping:
            upload_rate = reverse_rate_mapping[value]
            self.upload_rate_combo.setCurrentText(upload_rate)
            self.log_message(f"波特率已设置为: {value} (对应上传速率: {upload_rate})")
        else:
            self.log_message(f"波特率已设置为: {value}")
    
    def connect_signals(self):
        # 连接信号，使用AutoConnection确保线程安全
        self.serial_handler.data_received.connect(self.handle_data_received, Qt.AutoConnection)
        self.serial_handler.connection_status_changed.connect(self.handle_connection_status_changed)
        self.serial_handler.error_occurred.connect(self.handle_error_occurred)
                
        # 为WebSocket客户端连接状态变化信号连接到相应处理函数
        # 注意：这里我们将在创建websocket_client时连接此信号
    
    def update_port_list(self):
        """更新可用端口列表"""
        current_port = self.port_combo.currentText()
        available_ports = self.serial_handler.get_available_ports()
        
        self.port_combo.clear()
        if available_ports:
            self.port_combo.addItems(available_ports)
            # 尝试恢复之前的选中项
            if current_port in available_ports:
                self.port_combo.setCurrentText(current_port)
            else:
                self.port_combo.setCurrentIndex(0)
        else:
            self.port_combo.addItem("无可用端口")
    
    def toggle_connection(self):
        """切换连接状态"""
        if self.current_mode == 'STA':
            # 在STA模式下，根据IP地址决定连接方式
            ip_address = self.ip_input.text().strip()
            if ip_address:
                # 构造WebSocket URL
                if ip_address.startswith('ws://') or ip_address.startswith('http://'):
                    ws_url = ip_address.replace('http://', 'ws://')
                elif ':' in ip_address and any(c.isdigit() for c in ip_address.split(':')[-1]):
                    # 如果IP地址包含端口号
                    ws_url = f"ws://{ip_address}/ws"
                else:
                    # 对于普通IP地址，默认使用80端口
                    ws_url = f"ws://{ip_address}:80/ws"
                
                self.websocket_url_input.setText(ws_url)
                self.current_connection_type = 'WEBSOCKET'  # 设置当前连接类型为WebSocket
                self.log_message(f"正在通过WebSocket连接到: {ws_url}")
                self.toggle_websocket_connection()
        else:
            # 点击连接按钮时自动切换到USART模式
            self.usart_switch.setChecked(True)
            self.sta_switch.setChecked(False)
            self.ap_switch.setChecked(False)
            self.current_mode = 'USART'
            self.log_message("模式切换至: USART")
            
            # 在切换到USART模式前，断开当前可能存在的WebSocket连接
            if self.current_connection_type == 'WEBSOCKET':
                # 如果当前是WebSocket连接，断开WebSocket
                self.disconnect_websocket()
                self.current_connection_type = 'SERIAL'  # 设置当前连接类型为串口
            elif self.serial_handler.is_connected:
                # 如果当前是串口连接，断开串口
                self.disconnect_serial()
            else:
                # 设置当前连接类型为串口，然后连接
                self.current_connection_type = 'SERIAL'
                self.connect_serial()
    
    def connect_serial(self):
        """连接串口"""
        port = self.port_combo.currentText()
        if "无可用端口" in port:
            QMessageBox.warning(self, "警告", "没有可用的串口，请检查设备连接！")
            return
        
        try:
            baudrate = int(self.baud_combo.currentText())
        except ValueError:
            QMessageBox.warning(self, "警告", "无效的波特率设置！")
            return
        
        if self.serial_handler.connect(port, baudrate):
            # 启动读取线程，使用AutoConnection确保线程安全
            self.reader_thread = SerialReaderThread(self.serial_handler)
            self.reader_thread.data_received.connect(self.handle_raw_data_received, Qt.AutoConnection)
            self.reader_thread.error_occurred.connect(self.handle_error_occurred)
            self.reader_thread.start()
            
            self.log_message(f"已连接到 {port} @ {baudrate}")
            
            # 发送当前姿态输出格式到ESP32S3
            current_format = getattr(self, 'attitude_output_mode', 'XY')
            self.serial_handler.send_attitude_format(current_format)
            self.log_message(f"已发送姿态格式: {current_format}")
            
            # 发送获取当前模式命令
            self.serial_handler.send_get_mode_command()
            self.log_message("已发送获取模式命令: GET_MODE")
            
            # 启动显示更新定时器
            self.display_update_timer.start()
    
    def disconnect_serial(self):
        """断开串口连接"""
        if self.reader_thread:
            self.reader_thread.stop()
            # 不等待线程结束，让线程自然退出
            # self.reader_thread.wait()
            self.reader_thread = None
        
        self.serial_handler.disconnect()
        self.log_message("已断开串口连接")
        
        # 清空数据合并缓冲区
        self.icm_data_buffer = None
        self.mag_bmp_data_buffer = None
        
        # 停止显示更新定时器
        self.display_update_timer.stop()
        
        # 停止数据记录
        if self.data_logger.is_recording:
            self.data_logger.stop_logging()
            self.record_button.setIcon(self.record_start_icon)
            self.record_button.setChecked(False)
    
    def disconnect_current_connection(self):
        """断开当前连接（串口或WebSocket）"""
        if self.current_connection_type == 'WEBSOCKET':
            self.disconnect_websocket()
        else:
            self.disconnect_serial()
    
    def handle_connection_status_changed(self, connected):
        """处理串口连接状态变化"""
        # 如果当前正在处理WebSocket连接，则忽略串口连接状态变化
        if self.processing_websocket_connection and self.current_connection_type == 'WEBSOCKET':
            return
        
        if connected:
            # 加载断开连接图标
            script_dir = os.path.dirname(os.path.abspath(__file__))
            disconnect_path = os.path.join(script_dir, "resources", "断开链接.png")
            try:
                disconnect_pixmap = QPixmap(disconnect_path)
                if disconnect_pixmap and not disconnect_pixmap.isNull():
                    scaled_disconnect_pixmap = disconnect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    self.connect_btn.setIcon(QIcon(scaled_disconnect_pixmap))
                    self.connect_btn.setIconSize(QSize(30, 30))
            except:
                pass  # 如果图标加载失败，不设置图标
            
            self.connect_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    color: white;
                    border: none;
                    padding: 8px 16px;
                    border-radius: 20px;
                    font-weight: bold;
                    font-size: 12pt;
                    min-width: 40px;
                    min-height: 40px;
                }
                QPushButton:hover {
                    background-color: rgba(45, 55, 72, 60);
                }
                QPushButton:pressed {
                    background-color: rgba(45, 55, 72, 120);
                }
            """)
        else:
            # 加载连接图标
            script_dir = os.path.dirname(os.path.abspath(__file__))
            connect_path = os.path.join(script_dir, "resources", "connect.png")
            try:
                connect_pixmap = QPixmap(connect_path)
                if connect_pixmap and not connect_pixmap.isNull():
                    scaled_connect_pixmap = connect_pixmap.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    self.connect_btn.setIcon(QIcon(scaled_connect_pixmap))
                    self.connect_btn.setIconSize(QSize(30, 30))
            except:
                pass  # 如果图标加载失败，不设置图标
            
            self.connect_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    color: white;
                    border: none;
                    padding: 8px 16px;
                    border-radius: 20px;
                    font-weight: bold;
                    font-size: 12pt;
                    min-width: 40px;
                    min-height: 40px;
                }
                QPushButton:hover {
                    background-color: rgba(45, 55, 72, 60);
                }
                QPushButton:pressed {
                    background-color: rgba(45, 55, 72, 120);
                }
            """)
    
    def handle_raw_data_received(self, raw_data):
        """处理接收到的原始数据（支持双包数据合并）"""
        # 显示串口数据（如果开启）
        if getattr(self, 'show_serial_data', False):
            try:
                from datetime import datetime
                timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                self.log_text.append(f"[{timestamp}] {raw_data.strip()}")
            except:
                pass
        
        # 解析传感器数据
        stripped_data = raw_data.strip()
        parsed_data = self.serial_handler.parse_sensor_data(stripped_data)
        
        if not parsed_data:
            return
        
        # 检查是否为模式确认数据
        if parsed_data.get('MODE_CONFIRMED'):
            self.handle_mode_confirmed(parsed_data)
            return
        
        # 检查是否为模式排队数据
        if parsed_data.get('MODE_QUEUED'):
            mode = parsed_data.get('mode', 0)
            message = parsed_data.get('message', '')
            self.log_message(f"[模式排队] 模式{mode}: {message}")
            return
        
        # 检查是否为模式取消数据
        if parsed_data.get('MODE_CANCEL'):
            reason = parsed_data.get('reason', '')
            self.log_message(f"[模式取消] 原因: {reason}")
            return
        
        # 检查是否为模式错误数据
        if parsed_data.get('MODE_ERROR'):
            error = parsed_data.get('error', '')
            self.log_message(f"[模式错误] {error}")
            return
        
        # 检查是否为校准状态数据
        if parsed_data.get('CALIBRATE'):
            status = parsed_data.get('status', '')
            message = parsed_data.get('message', '')
            reason = parsed_data.get('reason', '')
            temperature = parsed_data.get('temperature', 0)
            error = parsed_data.get('error', '')
            
            if status == 'waiting':
                self.log_message(f"[校准] 等待中: {message}")
            elif status == 'start':
                self.log_message(f"[校准] 开始: {message}")
            elif status == 'done':
                self.log_message(f"[校准] 完成, 温度: {temperature}°C")
            elif status == 'cancelled':
                self.log_message(f"[校准] 已取消, 原因: {reason}")
            elif status == 'error':
                self.log_message(f"[校准] 错误: {error}")
            return
        
        # 检查是否为姿态模式确认数据
        if parsed_data.get('CAL_MODE_CONFIRMED'):
            self.handle_cal_mode_confirmed(parsed_data)
            return
        
        # 检测数据包类型并存储到相应的缓冲区
        if stripped_data.startswith('SENSOR:'):
            # SENSOR 格式：包含所有传感器数据，直接处理
            self._process_complete_sensor_data(parsed_data)
        elif stripped_data.startswith('ICM_DATA,'):
            # ICM_DATA 包：包含加速度计和陀螺仪数据
            self.icm_data_buffer = parsed_data
            # 处理单个传感器数据
            self._process_single_sensor_data()
        elif stripped_data.startswith('BMP_DATA,'):
            # BMP_DATA 包：包含温度、气压、深度和磁力计数据
            self.mag_bmp_data_buffer = parsed_data
            # 处理单个传感器数据
            self._process_single_sensor_data()
        else:
            # 其他格式（如 RAW、JSON 等），直接处理
            self._process_complete_sensor_data(parsed_data)
    
    def _process_single_sensor_data(self):
        """处理单个传感器数据包（ICM_DATA 或 BMP_DATA）"""
        if self.icm_data_buffer is not None:
            self.sensor_data_buffer = self.icm_data_buffer
            self._process_complete_sensor_data(self.icm_data_buffer)
            self.icm_data_buffer = None

        if self.mag_bmp_data_buffer is not None:
            self.sensor_data_buffer = self.mag_bmp_data_buffer
            self._process_complete_sensor_data(self.mag_bmp_data_buffer)
            self.mag_bmp_data_buffer = None
    
    def _process_complete_sensor_data(self, parsed_data):
        """处理完整的传感器数据（姿态估计、更新缓冲区等）"""
        accel = [parsed_data.get('ACC_X', 0.0), parsed_data.get('ACC_Y', 0.0), parsed_data.get('ACC_Z', 0.0)]
        gyro = [parsed_data.get('GYRO_X', 0.0), parsed_data.get('GYRO_Y', 0.0), parsed_data.get('GYRO_Z', 0.0)]
        mag = [parsed_data.get('MAG_X', 0.0), parsed_data.get('MAG_Y', 0.0), parsed_data.get('MAG_Z', 0.0)]
        
        if getattr(self, 'disable_attitude_estimation', False):
            has_quaternion = all(key in parsed_data for key in ['QUAT_W', 'QUAT_X', 'QUAT_Y', 'QUAT_Z'])
            
            if has_quaternion:
                roll, pitch, yaw = self.calculate_euler_from_quaternion(parsed_data)
                
                mode = getattr(self, 'attitude_output_mode', 'XY')
                if mode == 'XY':
                    parsed_data['ROLL'] = round(math.degrees(roll), 2)
                    parsed_data['PITCH'] = round(math.degrees(pitch), 2)
                    parsed_data['YAW'] = 0
                elif mode == 'XZ':
                    parsed_data['ROLL'] = round(math.degrees(roll), 2)
                    parsed_data['PITCH'] = 0
                    parsed_data['YAW'] = round(math.degrees(yaw), 2)
                elif mode == 'YZ':
                    parsed_data['ROLL'] = 0
                    parsed_data['PITCH'] = round(math.degrees(pitch), 2)
                    parsed_data['YAW'] = round(math.degrees(yaw), 2)
            
            self.sensor_data_buffer = parsed_data
            if self.data_logger.is_recording:
                self.data_logger.log_data(parsed_data)
            return
        
        if getattr(self, 'raw_sensor_output', False):
            self.sensor_data_buffer = parsed_data
            if self.data_logger.is_recording:
                self.data_logger.log_data(parsed_data)
            return

        roll, pitch, yaw = self.attitude_estimator.update_measurement(accel, mag)
        
        current_time = time.time()
        if self.last_process_time is not None:
            actual_dt = current_time - self.last_process_time
        else:
            actual_dt = 0.039
        self.last_process_time = current_time
        self.attitude_estimator.predict(gyro, dt=actual_dt)
        
        roll, pitch, yaw = self.attitude_estimator.get_attitude_with_offset()
        
        mode = getattr(self, 'attitude_output_mode', 'XY')
        if mode == 'XY':
            parsed_data['ROLL'] = round(math.degrees(roll), 2)
            parsed_data['PITCH'] = round(math.degrees(pitch), 2)
            parsed_data['YAW'] = 0
        elif mode == 'XZ':
            parsed_data['ROLL'] = round(math.degrees(roll), 2)
            parsed_data['PITCH'] = 0
            parsed_data['YAW'] = round(math.degrees(yaw), 2)
        elif mode == 'YZ':
            parsed_data['ROLL'] = 0
            parsed_data['PITCH'] = round(math.degrees(pitch), 2)
            parsed_data['YAW'] = round(math.degrees(yaw), 2)
        
        quaternion = self.attitude_estimator.get_quaternion_with_offset()
        parsed_data['QUAT_W'] = round(quaternion[0], 4)
        parsed_data['QUAT_X'] = round(quaternion[1], 4)
        parsed_data['QUAT_Y'] = round(quaternion[2], 4)
        parsed_data['QUAT_Z'] = round(quaternion[3], 4)
 
        self.sensor_data_buffer = parsed_data

        if self.data_logger.is_recording:
            self.data_logger.log_data(parsed_data)
    
    def handle_data_received(self, data_str):
        """处理接收到的数据"""
        # 此方法保留用于兼容性，实际使用handle_raw_data_received
        pass
    
    def handle_error_occurred(self, error_msg):
        """处理串口错误发生"""
        # 如果当前是WebSocket连接，这个错误可能不适用
        if self.current_connection_type == 'WEBSOCKET':
            # 对于WebSocket连接，串口错误可能不重要
            self.log_message(f"串口错误（当前为WebSocket连接）: {error_msg}")
        else:
            self.log_message(f"串口错误: {error_msg}")
            QMessageBox.critical(self, "串口错误", error_msg)
    
    def update_sensor_display(self, sensor_data):
        """更新传感器数据显示"""
        import math
        for key, label in self.sensor_mappings.items():
            if key in sensor_data:
                current_value = sensor_data[key]
                try:
                    current_value = float(current_value)
                    
                    display_value = current_value
                    
                    if key.startswith('ACC_'):
                        if self.acc_unit == "m/s²":
                            display_value = current_value * 9.80665
                    elif key.startswith('GYRO_'):
                        if self.gyro_unit == "rad/s":
                            display_value = current_value * (math.pi / 180.0)
                    elif key.startswith('MAG_'):
                        if self.mag_unit == "mG":
                            display_value = current_value * 10.0
                    elif key in ['ROLL', 'PITCH', 'YAW']:
                        if self.angle_unit == "rad":
                            display_value = current_value * (math.pi / 180.0)
                    
                    if key.startswith('QUAT_'):
                        format_str = "{:.4f}"
                        threshold = 0.0001
                    else:
                        format_str = "{:.2f}"
                        threshold = 0.01
                    
                    if key not in self.last_sensor_data or abs(current_value - self.last_sensor_data.get(key, 0)) >= threshold:
                        label.setText(format_str.format(display_value))
                        self.last_sensor_data[key] = current_value
                except (ValueError, TypeError):
                    label.setText(str(current_value))
                    self.last_sensor_data[key] = current_value
    
    def update_display_from_buffer(self):
        """从缓冲区更新显示（定时调用）"""
        if self.sensor_data_buffer:
            self.update_sensor_display(self.sensor_data_buffer)
    
    def start_data_analyzer(self):
        """启动数据分析器"""
        import subprocess
        import datetime
        import os
        
        try:
            # 生成输出文件名
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            self.analyzer_output_file = f"sensor_data_{timestamp}.csv"
            
            # 构建命令
            script_path = os.path.join(os.path.dirname(__file__), "data_analyzer.py")
            port = self.port_combo.currentText()
            baudrate = self.baud_combo.currentText()
            
            # 启动数据分析器进程
            command = [
                "python", script_path,
                "--port", port,
                "--baudrate", baudrate,
                "--output", self.analyzer_output_file
            ]
            
            self.log_message(f"启动数据分析器: {' '.join(command)}")
            
            # 启动进程
            self.analyzer_process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            self.log_message("数据分析器已启动")
        except Exception as e:
            self.log_message(f"启动数据分析器失败: {e}")
    
    def stop_data_analyzer(self):
        """停止数据分析器"""
        try:
            if self.analyzer_process:
                self.log_message("停止数据分析器")
                self.analyzer_process.terminate()
                try:
                    self.analyzer_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.analyzer_process.kill()
                self.analyzer_process = None
                
                # 分析数据
                if self.analyzer_output_file:
                    self.log_message(f"分析数据文件: {self.analyzer_output_file}")
                    # 这里可以添加分析结果的处理逻辑
        except Exception as e:
            self.log_message(f"停止数据分析器失败: {e}")
    
    def toggle_data_recording(self):
        """切换数据记录状态"""
        if not self.data_logger.is_recording:
            if self.data_logger.start_logging():
                self.log_message("开始记录数据")
                # 启动数据分析器
                self.start_data_analyzer()
                # 切换到停止图标
                if hasattr(self, 'record_stop_icon'):
                    self.record_icon_label.setPixmap(self.record_stop_icon.pixmap(24, 24))
                else:
                    self.record_icon_label.setText("■")  # 停止符号
                self.record_text_label.setText("停止录制")  # 更新文字
                self.record_button.setChecked(True)
                # 显示录制指示器
                self.recording_indicator.show()
                # 启动呼吸灯效果
                self.breathing_timer.start(500)  # 每500毫秒切换一次亮度
            else:
                self.record_button.setChecked(False)  # 复位按钮
                QMessageBox.critical(self, "错误", "无法开始数据记录！")
        else:
            self.data_logger.stop_logging()
            # 停止数据分析器
            self.stop_data_analyzer()
            self.log_message("停止记录数据")
            # 切换到开始图标
            if hasattr(self, 'record_start_icon'):
                self.record_icon_label.setPixmap(self.record_start_icon.pixmap(24, 24))
            else:
                self.record_icon_label.setText("▶")  # 开始符号
            self.record_text_label.setText("录制数据")  # 更新文字
            self.record_button.setChecked(False)
            # 隐藏录制指示器
            self.recording_indicator.hide()
            # 停止呼吸灯效果
            self.breathing_timer.stop()
            # 恢复初始颜色
            self.recording_indicator.setStyleSheet(
                "border-radius: 8px;"
                "background-color: #EF4444;"
                "border: 2px solid #2d3748;"
            )
    
    def update_recording_indicator_position(self, sensor_group):
        """更新录制指示器位置到传感器组的右上角"""
        # 获取传感器组的尺寸
        group_width = sensor_group.width()
        group_height = sensor_group.height()
        
        # 计算指示器位置（右上角，留出适当边距）
        indicator_x = group_width - self.recording_indicator.width() - 10
        indicator_y = 10
        
        # 移动指示器到计算出的位置
        self.recording_indicator.move(indicator_x, indicator_y)
    
    def update_breathing_effect(self):
        """更新呼吸灯效果"""
        # 在两种透明度之间切换，创建呼吸灯效果
        if self.breathing_state == 0:
            # 较亮的红色
            self.recording_indicator.setStyleSheet(
                "border-radius: 8px;"  # 半径为8的圆形
                "background-color: rgb(239, 68, 68);"
                "border: 2px solid #2d3748;"
            )
            self.breathing_state = 1
        else:
            # 较暗的红色
            self.recording_indicator.setStyleSheet(
                "border-radius: 8px;"
                "background-color: rgb(185, 28, 28);"
                "border: 2px solid #2d3748;"
            )
            self.breathing_state = 0
    
    def send_calibrate_command(self):
        """发送校准命令给下位机"""
        if self.serial_handler.is_connected:
            self.serial_handler.send_calibrate_command()
            self.log_message("已发送校准命令: SET_CALIBRATE:1")
        else:
            self.log_message("未连接设备，无法发送校准命令")
        
        # 同时设置上位机零点
        self.attitude_estimator.set_zero_point()
        self.log_message(f"上位机零点已设置: R={math.degrees(self.attitude_estimator.roll):.2f}° P={math.degrees(self.attitude_estimator.pitch):.2f}° Y={math.degrees(self.attitude_estimator.yaw):.2f}°")
    
    def send_zero_calibrate_command(self):
        """发送清零校准命令"""
        if self.serial_handler.is_connected:
            self.serial_handler.send_command("zero_calibrate")
            self.log_message("发送清零校准命令")
        else:
            QMessageBox.warning(self, "警告", "请先连接设备！")
    
    def log_message(self, message):
        """记录消息到日志区域"""
        timestamp = time.strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
    
    def create_datetime_weather_display(self, parent_layout):
        """创建日期、天气、时间显示区域"""
        
        info_group = QGroupBox("系统信息")
        info_group.setStyleSheet("""
            QGroupBox {
                background-color: #ffffff;
                font-weight: bold;
                font-size: 12pt;
                font-family: "Segoe UI", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
                border: 1px solid #e5e7eb;
                border-radius: 12px;
                margin-top: 1ex;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 14px;
                padding: 0 8px 0 8px;
                color: #2d3748;
            }
        """)
        info_layout = QHBoxLayout(info_group)
        info_layout.setAlignment(Qt.AlignLeft)
        info_layout.setContentsMargins(10, 5, 10, 5)
        
        self.date_label = QLabel()
        self.date_label.setStyleSheet("font-size: 10pt; font-weight: bold; color: #1a1a2e;")

        self.time_label = QLabel()
        self.time_label.setStyleSheet("font-size: 10pt; font-weight: bold; color: #1a1a2e;")

        self.weather_label = QLabel("正在获取天气...")
        self.weather_label.setStyleSheet("font-size: 10pt; font-weight: bold; color: #1a1a2e;")
        
        date_layout = QHBoxLayout()
        date_layout.addWidget(QLabel("日期:"))
        date_layout.addWidget(self.date_label)
        date_layout.setSpacing(3)
        date_layout.setContentsMargins(0, 0, 0, 0)
        
        time_layout = QHBoxLayout()
        time_layout.addWidget(QLabel("时间:"))
        time_layout.addWidget(self.time_label)
        time_layout.setSpacing(3)
        time_layout.setContentsMargins(0, 0, 0, 0)
        
        weather_layout = QHBoxLayout()
        weather_layout.addWidget(QLabel("天气:"))
        weather_layout.addWidget(self.weather_label)
        weather_layout.setSpacing(3)
        weather_layout.setContentsMargins(0, 0, 0, 0)
        
        info_layout.addLayout(date_layout)
        info_layout.addSpacing(10)
        info_layout.addLayout(time_layout)
        info_layout.addSpacing(10)
        info_layout.addLayout(weather_layout)
        
        info_layout.addStretch()
        
        self.mode_indicator = QLabel("")
        self.mode_indicator.setStyleSheet("""
            QLabel {
                background-color: #2d3748;
                color: white;
                font-weight: bold;
                font-size: 11pt;
                padding: 5px 15px;
                border-radius: 8px;
            }
        """)
        self.mode_indicator.setText("AUTO")
        self.mode_indicator.show()
        info_layout.addWidget(self.mode_indicator)
        
        parent_layout.addWidget(info_group)
        
        # 初始化时间和日期显示
        self.update_datetime()
        
        # 启动定时器更新时间和日期
        self.datetime_timer = QTimer()
        self.datetime_timer.timeout.connect(self.update_datetime)
        self.datetime_timer.start(1000)  # 每秒更新一次
        
        # 启动天气更新定时器（每10分钟更新一次）
        self.weather_timer = QTimer()
        self.weather_timer.timeout.connect(self.update_weather)
        self.weather_timer.start(600000)  # 每10分钟更新一次
        
        # 初始获取天气
        self.update_weather()
    
    def update_datetime(self):
        """更新日期和时间显示"""
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d %A")
        time_str = now.strftime("%H:%M:%S")
        
        self.date_label.setText(date_str)
        self.time_label.setText(time_str)
    
    def update_weather(self):
        """更新天气信息"""
        try:
            # 使用更简单的天气API
            import urllib.request
            import json
            
            # 尝试使用wttr.in服务
            url = 'http://wttr.in/?format=3'
            req = urllib.request.Request(url, headers={'User-Agent': 'curl/7.68.0'})
            response = urllib.request.urlopen(req, timeout=15)
            weather_data = response.read().decode('utf-8').strip()
            
            # 如果返回的是有效天气数据，则显示
            if weather_data and len(weather_data) > 1:
                self.weather_label.setText(weather_data)
            else:
                raise Exception("天气数据无效")
        except Exception as e:
            # 如果网络请求失败，显示本地时间作为备用
            now = datetime.now()
            self.weather_label.setText(f"天气获取中... - {now.strftime('%m-%d')} ({now.strftime('%H:%M')})")
    
    def closeEvent(self, event):
        """关闭事件处理"""
        # 断开连接
        if self.serial_handler.is_connected:
            self.disconnect_serial()
        
        # 停止定时器
        self.port_refresh_timer.stop()
        self.datetime_timer.stop()
        self.weather_timer.stop()
        
        event.accept()


if __name__ == "__main__":
    import time
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())