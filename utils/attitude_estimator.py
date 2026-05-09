#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Attitude Estimator Module
Implements EKF with static/dynamic detection and complementary filter for attitude estimation
"""

import numpy as np
import math
import time

class AttitudeEstimator:
    """
    姿态估计器类
    实现EKF和互补滤波算法，支持动静态判断和参数调整
    """
    
    def __init__(self, filter_type='ekf', dt=0.005):
        """
        初始化姿态估计器
        
        Args:
            filter_type: 滤波器类型 ('ekf')
            dt: 默认采样时间间隔 (秒)，用于固定200Hz模式
        """
        self.filter_type = filter_type
        self.dt = dt
        self.last_timestamp = None
        
        # 初始化姿态角 (roll, pitch, yaw) 单位: 弧度
        self.roll = 0.0
        self.pitch = 0.0
        self.yaw = 0.0
        
        # 初始化EKF参数
        self._init_ekf()
        
        # 初始化动静态判断参数
        self.is_static = True
        self.was_static = True  # 跟踪上一次状态
        self.accel_variance_threshold = 0.02  # 高阈值保证静态稳定
        self.gyro_variance_threshold = 0.1  # 增大阈值，更严格判定动态
        self.buffer_size = 8  # 平衡窗口大小和动态响应速度
        self.min_buffer_size = 5  # 平衡最小缓冲区大小和动态响应速度
        self.accel_buffer = []  # 加速度数据缓冲区
        self.gyro_buffer = []  # 陀螺仪数据缓冲区
        
        # 实时零偏估计 (静态时估计陀螺仪零偏)
        self.gyro_bias_buffer = []  # 静态时收集陀螺仪数据
        self.gyro_bias_window = 50  # 零偏估计窗口大小
        self.estimated_gyro_bias = np.array([0.0, 0.0, 0.0])  # 估计的陀螺仪零偏
        self.bias_update_rate = 0.1  # 零偏更新速率
        
        # 静态时四元数滑动平均滤波 (提高静态精度)
        self.quat_buffer = []  # 四元数缓冲区
        self.quat_buffer_size = 20  # 缓冲区大小
        self.smoothed_quaternion = np.array([1.0, 0.0, 0.0, 0.0])  # 平滑后的四元数
        
        # 独立的Yaw积分（避免Gimbal Lock问题）
        self.yaw_integrated = 0.0  # 独立的Yaw积分值
        
        # 初始化互补滤波参数（优化后关闭，减少漂移）
        self.complementary_alpha = 0.0  # 关闭互补滤波，完全信任EKF输出
        
        # 初始化历史数据用于互补滤波
        self.prev_filtered_roll = 0.0
        self.prev_filtered_pitch = 0.0
        self.prev_filtered_yaw = 0.0
        
        # 四元数版本的互补滤波状态
        self.q_cf = np.array([1.0, 0.0, 0.0, 0.0])  # [w, x, y, z]
        
        # 融合权重 (EKF权重)
        self.ekf_weight = 0.95
        
        # 欧拉角解算顺序 (默认ZYX，用于XY显示)
        self.euler_order = "ZYX"
        
        # 奇异点检测参数
        self.singularity_threshold_deg = 70.0  # 奇异点阈值(度)
        self.singularity_hysteresis_deg = 3.0
        self.use_quaternion_output = False
        self.in_singularity_zone = False
        self.singularity_counter = 0
        self.singularity_frames_required = 5
        
        self.current_quaternion = np.array([1.0, 0.0, 0.0, 0.0])
        
        # 姿态角零位偏移（用于相对角度）
        self.roll_offset = 0.0
        self.pitch_offset = 0.0
        self.yaw_offset = 0.0
        self.quaternion_offset = np.array([1.0, 0.0, 0.0, 0.0])
        
        # 初始化磁力计数据
        self.last_mag_data = [0.0, 0.0, 0.0]
        self.mag_update_time = 0
        
        # 初始化校准参数
        self.calibration_mode = False
        self.calibration_data = {
            'accel': [],
            'gyro': []
        }
        self.calibration_samples = 2000  # 10秒 @ 200Hz
        self.calibration_offset = {
            'accel': [0.0, 0.0, 0.0],
            'gyro': [0.0, 0.0, 0.0]
        }
        
    def _init_ekf(self):
        """
        初始化EKF参数
        """
        # 状态向量: [q0, q1, q2, q3, gyro_bias_x, gyro_bias_y, gyro_bias_z]
        self.x = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        
        # 状态协方差矩阵
        self.P = np.diag([0.01, 0.01, 0.01, 0.01, 0.1, 0.1, 0.1])
        
        # 过程噪声协方差矩阵 - 增大Q值，减少陀螺仪积分依赖
        self.Q = np.diag([0.001, 0.001, 0.001, 0.001, 0.001, 0.001, 0.001])
        
        # 测量噪声协方差矩阵 - 极大R值，完全信任陀螺仪
        self.R_acc = np.eye(3) * 500.0  # 极大降低加速度计权重
        self.R_mag = np.eye(3) * 100.0  # 极大降低磁力计权重，减少漂移
        
        # 静态时陀螺仪缩放因子 (tuning_script可调)
        self.static_gyro_scale = 0.2  # 保留20%陀螺仪贡献，平衡漂移抑制与响应速度
    
    def _quaternion_to_euler(self, q):
        """
        将四元数转换为欧拉角
        
        Args:
            q: 四元数 [w, x, y, z]
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        w, x, y, z = q
        
        roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x**2 + y**2))
        pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y**2 + z**2))
        
        return roll, pitch, yaw
    
    def _normalize_vector(self, v):
        """
        归一化向量
        """
        norm = np.linalg.norm(v)
        if norm > 0.0001:  # 增加阈值，减少计算
            return v / norm
        return v
    
    def update(self, accel, gyro, mag=None, timestamp=None):
        """
        更新姿态估计 (时间戳驱动)
        
        Args:
            accel: 加速度计数据 [x, y, z]
            gyro: 陀螺仪数据 [x, y, z]
            mag: 磁力计数据 [x, y, z] (可选，25Hz更新)
            timestamp: 时间戳 (datetime对象或float，秒)
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        # 计算实际dt
        dt = self.dt
        if timestamp is not None:
            if self.last_timestamp is not None:
                if isinstance(timestamp, (int, float)):
                    dt = timestamp - self.last_timestamp
                else:
                    dt = (timestamp - self.last_timestamp).total_seconds()
            
            # 更新last_timestamp
            if isinstance(timestamp, (int, float)):
                self.last_timestamp = timestamp
            else:
                self.last_timestamp = timestamp
        
        # 保存磁力计数据（如果有）
        if mag is not None and np.linalg.norm(mag) > 0.1:
            self.last_mag_data = mag
            self.mag_update_time = time.time()
        
        # 校准模式：收集数据
        if self.calibration_mode:
            if len(self.calibration_data['accel']) < self.calibration_samples:
                self.calibration_data['accel'].append(accel)
            if len(self.calibration_data['gyro']) < self.calibration_samples:
                self.calibration_data['gyro'].append(gyro)
            
            if len(self.calibration_data['accel']) % 200 == 0:
                progress = min(len(self.calibration_data['accel']), len(self.calibration_data['gyro']))
                percentage = (progress / self.calibration_samples) * 100
                print(f"校准进度: {percentage:.1f}% ({progress}/{self.calibration_samples})")
            
            return self.roll, self.pitch, self.yaw
        
        # 正常模式：应用校准偏移
        accel_calibrated, gyro_calibrated = self._apply_calibration(accel, gyro)
        
        # 将陀螺仪数据从度/秒转换为弧度/秒
        gyro_rad = np.array(gyro_calibrated) * np.pi / 180.0
        
        # 动静态判断
        self._detect_static_dynamic(accel_calibrated, gyro_rad.tolist())
        
        # EKF预测步骤（使用实际dt）
        self._predict_ekf(gyro_rad.tolist(), dt)
        
        # EKF更新步骤（加速度计）- 始终使用，但根据动态调整权重
        if self.is_static:
            self._update_ekf_accel(accel_calibrated, R_acc_override=0.5)  # 静态强修正
        else:
            self._update_ekf_accel(accel_calibrated, R_acc_override=10.0)  # 动态适度修正
        
        # 获取EKF四元数
        q_ekf = self.x[0:4]
        
        # 直接使用EKF四元数（关闭四元数互补滤波，避免漂移）
        # q_cf = self._apply_complementary_filter(gyro_rad.tolist(), accel_calibrated, dt)
        # q_fused = self._quat_slerp(q_cf, q_ekf, self.ekf_weight)
        
        # 更新当前四元数
        self.current_quaternion = q_ekf.copy()
        
        # 从融合后的四元数转换为欧拉角 (只在输出时转换)
        roll, pitch, yaw = self._quat_to_euler(q_ekf)
        
        self.roll = roll
        self.pitch = pitch
        self.yaw = yaw
        
        return self.roll, self.pitch, self.yaw
    
    def predict(self, gyro, dt=None, timestamp=None, accel=None):
        """
        EKF预测步骤 - 200Hz调用
        
        Args:
            gyro: 陀螺仪数据 [x, y, z] (度/秒)
            dt: 时间间隔 (秒)，如果提供timestamp则自动计算
            timestamp: 时间戳 (可选)
            accel: 加速度计数据 [x, y, z] (可选，用于动静态判断和修正)
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        # 计算dt
        if dt is None:
            if timestamp is not None:
                if self.last_timestamp is not None:
                    if isinstance(timestamp, (int, float)):
                        dt = timestamp - self.last_timestamp
                    else:
                        dt = (timestamp - self.last_timestamp).total_seconds()
                else:
                    dt = self.dt
                
                if isinstance(timestamp, (int, float)):
                    self.last_timestamp = timestamp
                else:
                    self.last_timestamp = timestamp
        
        # 将陀螺仪数据从度/秒转换为弧度/秒
        gyro_rad = np.array(gyro) * np.pi / 180.0
        
        # 应用校准
        _, gyro_calibrated = self._apply_calibration([0,0,0], gyro_rad.tolist())
        
        # 动静态判断
        if accel is not None:
            accel_calibrated, _ = self._apply_calibration(accel, [0,0,0])
            self._detect_static_dynamic(accel_calibrated, gyro_calibrated)
        else:
            accel_dummy = [0, 0, 1]
            self._detect_static_dynamic(accel_dummy, gyro_calibrated)
        
        # EKF预测
        self._predict_ekf(gyro_calibrated, dt)
        
        # 检查是否接近奇异点（万向锁）
        q = self.x[0:4]
        # 计算当前pitch（使用XZY顺序的公式）
        pitch_current = math.asin(max(-1.0, min(1.0, 2 * (q[0]*q[2] - q[3]*q[1]))))
        pitch_deg = abs(math.degrees(pitch_current))
        
        # 在pitch接近90°时（±60°范围内），使用渐进式加速度计修正
        SINGULARITY_THRESHOLD = 60.0  # 度
        TRANSITION_WIDTH = 30.0  # 度，过渡区域宽度
        
        # 如果提供了加速度计数据，执行加速度计更新
        if accel is not None:
            accel_calibrated, _ = self._apply_calibration(accel, [0,0,0])
            
            # 计算渐进式权重因子
            if pitch_deg > SINGULARITY_THRESHOLD:
                # 超出奇异点阈值，使用最小修正权重
                weight_factor = 0.1  # 10%的修正强度
            else:
                # 在过渡区域内使用渐进式权重
                distance_to_singularity = max(0, pitch_deg - (SINGULARITY_THRESHOLD - TRANSITION_WIDTH))
                weight_factor = min(1.0, distance_to_singularity / TRANSITION_WIDTH)
                # 确保权重不会完全为0
                weight_factor = max(0.1, weight_factor)
            
            # 根据权重调整修正强度
            if self.is_static:
                # 静态时基础修正强度
                base_R_acc = 5.0
                adjusted_R_acc = base_R_acc / weight_factor
                self._update_ekf_accel(accel_calibrated, R_acc_override=adjusted_R_acc)
            else:
                # 动态时基础修正强度
                base_R_acc = 50.0
                adjusted_R_acc = base_R_acc / weight_factor
                self._update_ekf_accel(accel_calibrated, R_acc_override=adjusted_R_acc)
        
        # 更新当前四元数
        self.current_quaternion = self.x[0:4].copy()
        
        # 从融合后的四元数转换为欧拉角 (只在输出时转换)
        roll, pitch, yaw = self._quat_to_euler(self.x[0:4])
        
        self.roll, self.pitch, self.yaw = roll, pitch, yaw
        return roll, pitch, yaw
    
    def update_measurement(self, accel, mag=None):
        """
        EKF测量更新步骤 - 25Hz调用
        
        Args:
            accel: 加速度计数据 [x, y, z]
            mag: 磁力计数据 [x, y, z] (可选)
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        # 应用校准
        accel_calibrated, _ = self._apply_calibration(accel, [0,0,0])
        
        # EKF磁力计更新
        if mag is not None and np.linalg.norm(mag) > 0.1:
            self._update_ekf_mag(mag)
        
        # 更新当前四元数
        self.current_quaternion = self.x[0:4].copy()
        
        # 从融合后的四元数转换为欧拉角 (只在输出时转换)
        roll, pitch, yaw = self._quat_to_euler(self.x[0:4])
        
        self.roll, self.pitch, self.yaw = roll, pitch, yaw
        return roll, pitch, yaw
    
    def reset_timestamp(self):
        """重置时间戳"""
        self.last_timestamp = None
    
    def _predict_ekf(self, gyro, dt):
        """
        EKF预测步骤 - 使用陀螺仪积分
        """
        q = self.x[0:4]
        
        self.was_static = self.is_static
        
        # 状态切换时重置积分Yaw
        if self.is_static and not self.was_static:
            # 从静态变为动态时，重置积分Yaw为当前四元数的Yaw
            self.yaw_integrated = math.atan2(2 * (q[0]*q[3] + q[1]*q[2]), 1 - 2 * (q[2]**2 + q[3]**2))
        
        # 使用实时估计的零偏 + EKF内部零偏
        gyro_bias = self.x[4:7] + self.estimated_gyro_bias
        
        # 静态时缩小陀螺仪数据以减少漂移，但仍更新四元数以避免gimbal lock
        if self.is_static:
            gyro_corrected = (np.array(gyro) - gyro_bias) * self.static_gyro_scale
        else:
            gyro_corrected = np.array(gyro) - gyro_bias
        
        omega = np.array([0, gyro_corrected[0], gyro_corrected[1], gyro_corrected[2]])
        omega_norm = np.linalg.norm(omega[1:4])
        if omega_norm > 0.0001:
            theta = omega_norm * dt
            axis = omega[1:4] / omega_norm
            q_delta = np.array([math.cos(theta/2), 
                               axis[0] * math.sin(theta/2), 
                               axis[1] * math.sin(theta/2), 
                               axis[2] * math.sin(theta/2)])
            q_pred = self._quaternion_multiply(q, q_delta)
        else:
            q_dot = 0.5 * np.array(self._quaternion_multiply(q, omega))
            q_pred = q + q_dot * dt
        q_pred = self._normalize_vector(q_pred)
        
        self.x[0:4] = q_pred
        
        F = np.eye(7)
        F[0:4, 4:7] = -0.5 * self._quaternion_derivative_wrt_gyro_bias(q, dt)
        
        self.P = F @ self.P @ F.T + self.Q
    
    def _update_ekf_accel(self, accel, R_acc_override=None):
        """
        EKF加速度计更新步骤
        """
        # 归一化加速度数据（EKF测量模型假设归一化的重力方向）
        accel = np.array(accel)
        accel_norm = np.linalg.norm(accel)
        if accel_norm > 0.1:
            accel = accel / accel_norm
        else:
            return  # 加速度太小，跳过更新
        
        q_pred = self.x[0:4]
        q0, q1, q2, q3 = q_pred
        
        accel_pred = np.array([
            2 * (q1*q3 - q0*q2),
            2 * (q0*q1 + q2*q3),
            q0*q0 - q1*q1 - q2*q2 + q3*q3
        ])
        
        y_accel = accel - accel_pred
        
        H_accel = np.zeros((3, 7))
        H_accel[0, 0] = -2 * q2
        H_accel[0, 1] = 2 * q3
        H_accel[0, 2] = -2 * q0
        H_accel[0, 3] = 2 * q1
        H_accel[1, 0] = 2 * q1
        H_accel[1, 1] = 2 * q0
        H_accel[1, 2] = 2 * q3
        H_accel[1, 3] = 2 * q2
        H_accel[2, 0] = 2 * q0
        H_accel[2, 1] = -2 * q1
        H_accel[2, 2] = -2 * q2
        H_accel[2, 3] = 2 * q3
        
        R_acc = R_acc_override if R_acc_override is not None else self.R_acc
        S = H_accel @ self.P @ H_accel.T + R_acc
        K = self.P @ H_accel.T @ np.linalg.inv(S)
        
        self.x = self.x + K @ y_accel
        self.x[0:4] = self._normalize_vector(self.x[0:4])
        self.P = (np.eye(7) - K @ H_accel) @ self.P
    
    def _update_ekf_mag(self, mag):
        """
        EKF磁力计更新步骤 - 当前禁用
        """
        pass
    
    def _detect_static_dynamic(self, accel, gyro):
        """
        检测系统是静态还是动态
        """
        # gyro已经是弧度/秒，不需要再转换
        gyro_rad = np.array(gyro)
        
        # 添加数据到滑动窗口
        self.accel_buffer.append(accel)
        self.gyro_buffer.append(gyro_rad.tolist())
        
        # 保持窗口大小
        if len(self.accel_buffer) > self.buffer_size:
            self.accel_buffer.pop(0)
        if len(self.gyro_buffer) > self.buffer_size:
            self.gyro_buffer.pop(0)
        
        # 基于方差计算判断动静态
        if len(self.accel_buffer) >= self.min_buffer_size and len(self.gyro_buffer) >= self.min_buffer_size:
            # 计算加速度方差
            accel_sum = [0.0, 0.0, 0.0]
            accel_sq_sum = [0.0, 0.0, 0.0]
            for a in self.accel_buffer:
                for i in range(3):
                    accel_sum[i] += a[i]
                    accel_sq_sum[i] += a[i] * a[i]
            
            n = len(self.accel_buffer)
            accel_variance = 0.0
            for i in range(3):
                mean = accel_sum[i] / n
                variance = accel_sq_sum[i] / n - mean * mean
                accel_variance += variance
            accel_variance /= 3
            
            # 计算陀螺仪方差
            gyro_sum = [0.0, 0.0, 0.0]
            gyro_sq_sum = [0.0, 0.0, 0.0]
            for g in self.gyro_buffer:
                for i in range(3):
                    gyro_sum[i] += g[i]
                    gyro_sq_sum[i] += g[i] * g[i]
            
            n = len(self.gyro_buffer)
            gyro_variance = 0.0
            for i in range(3):
                mean = gyro_sum[i] / n
                variance = gyro_sq_sum[i] / n - mean * mean
                gyro_variance += variance
            gyro_variance /= 3
            
            # 判断是否为静态 - 使用简单阈值
            gyro_avg = np.abs(np.array(gyro_sum) / n)
            gyro_max = np.max(gyro_avg)
            
            # 阈值判断： gyro < 0.12 rad/s (约6.9°/s) 视为静止
            # 调整阈值以更好地适应实际应用场景
            if gyro_max > 0.12:
                self.is_static = False
                # 动态时清空零偏缓冲区，防止动态数据污染
                self.gyro_bias_buffer = []
            else:
                self.is_static = True
                # 静态时估计陀螺仪零偏
                self.gyro_bias_buffer.append(gyro_rad.tolist())
                if len(self.gyro_bias_buffer) > self.gyro_bias_window:
                    self.gyro_bias_buffer.pop(0)
                if len(self.gyro_bias_buffer) >= 20:
                    new_bias = np.mean(np.array(self.gyro_bias_buffer), axis=0)
                    self.estimated_gyro_bias = (1 - self.bias_update_rate) * self.estimated_gyro_bias + self.bias_update_rate * new_bias
    
    def _quaternion_multiply(self, q1, q2):
        """
        四元数乘法
        
        Args:
            q1: 四元数 [w1, x1, y1, z1]
            q2: 四元数 [w2, x2, y2, z2]
        
        Returns:
            乘积四元数
        """
        w1, x1, y1, z1 = q1
        w2, x2, y2, z2 = q2
        
        return [
            w1*w2 - x1*x2 - y1*y2 - z1*z2,
            w1*x2 + x1*w2 + y1*z2 - z1*y2,
            w1*y2 - x1*z2 + y1*w2 + z1*x2,
            w1*z2 + x1*y2 - y1*x2 + z1*w2
        ]
    
    def _quaternion_derivative_wrt_gyro_bias(self, q, dt):
        """
        计算四元数对陀螺仪偏置的导数
        
        Args:
            q: 四元数 [w, x, y, z]
            dt: 时间步长
        
        Returns:
            导数矩阵 (4x3)
        """
        w, x, y, z = q
        
        dq_dbias = np.array([
            [-x*dt/2, -y*dt/2, -z*dt/2],
            [w*dt/2, -z*dt/2, y*dt/2],
            [z*dt/2, w*dt/2, -x*dt/2],
            [-y*dt/2, x*dt/2, w*dt/2]
        ])
        
        return dq_dbias
    
    def _apply_complementary_filter(self, gyro, accel, dt):
        """
        四元数版本的互补滤波
        1. 使用陀螺仪积分更新四元数
        2. 使用加速度计修正四元数
        
        Args:
            gyro: 陀螺仪数据 [x, y, z] (弧度/秒)
            accel: 加速度计数据 [x, y, z]
            dt: 时间间隔
        
        Returns:
            四元数 [w, x, y, z]
        """
        alpha = 0.98
        
        # 1. 陀螺仪四元数积分
        omega_norm = np.linalg.norm(gyro)
        if omega_norm > 0.0001:
            theta = omega_norm * dt
            axis = np.array(gyro) / omega_norm
            dq = np.array([
                math.cos(theta / 2),
                axis[0] * math.sin(theta / 2),
                axis[1] * math.sin(theta / 2),
                axis[2] * math.sin(theta / 2)
            ])
        else:
            dq = np.array([1.0, 0.0, 0.0, 0.0])
        
        self.q_cf = self._quat_multiply(self.q_cf, dq)
        self.q_cf = self.q_cf / np.linalg.norm(self.q_cf)
        
        # 2. 加速度计修正 (在四元数空间修正，避免欧拉角万向锁)
        accel_norm = np.linalg.norm(accel)
        if accel_norm > 0.1:
            accel_normalized = np.array(accel) / accel_norm
            g_world = np.array([0, 0, 1])
            
            # 当前四元数对应的重力方向
            R = self._quat_to_rotm(self.q_cf)
            g_measured = R.T @ g_world
            
            # 计算误差向量
            error = np.cross(g_measured, accel_normalized)
            
            # 转换为四元数误差
            error_theta = error * (1 - alpha) * 2 * dt
            error_norm = np.linalg.norm(error_theta)
            if error_norm > 0.0001:
                axis = error_theta / error_norm
                dq_corr = np.array([
                    math.cos(error_norm / 2),
                    axis[0] * math.sin(error_norm / 2),
                    axis[1] * math.sin(error_norm / 2),
                    axis[2] * math.sin(error_norm / 2)
                ])
            else:
                dq_corr = np.array([1.0, 0.0, 0.0, 0.0])
            
            # 在四元数空间应用修正
            self.q_cf = self._quat_multiply(dq_corr, self.q_cf)
            self.q_cf = self.q_cf / np.linalg.norm(self.q_cf)
        
        return self.q_cf
    
    def _quat_to_rotm(self, q):
        """
        四元数转旋转矩阵
        
        Args:
            q: 四元数 [w, x, y, z]
        
        Returns:
            3x3 旋转矩阵
        """
        w, x, y, z = q
        
        return np.array([
            [1 - 2*(y**2 + z**2), 2*(x*y - w*z), 2*(x*z + w*y)],
            [2*(x*y + w*z), 1 - 2*(x**2 + z**2), 2*(y*z - w*x)],
            [2*(x*z - w*y), 2*(y*z + w*x), 1 - 2*(x**2 + y**2)]
        ])
    
    def _normalize_angle(self, angle):
        """
        归一化角度到 [-π, π] 范围
        """
        while angle > math.pi:
            angle -= 2 * math.pi
        while angle < -math.pi:
            angle += 2 * math.pi
        return angle
    
    def get_attitude(self):
        """
        获取当前姿态
        
        Returns:
            如果在奇异区域: (quaternion, None, None) - 返回四元数
            否则: (roll, pitch, yaw) - 返回欧拉角(弧度)
        """
        roll_rad = math.radians(self.roll) if isinstance(self.roll, (int, float)) else self.roll
        pitch_rad = math.radians(self.pitch) if isinstance(self.pitch, (int, float)) else self.pitch
        yaw_rad = math.radians(self.yaw) if isinstance(self.yaw, (int, float)) else self.yaw
        
        return roll_rad, pitch_rad, yaw_rad
    
    def _check_singularity(self):
        """
        检查是否进入奇异区域
        
        ZYX顺序欧拉角的奇异点在 pitch = ±90°
        返回: True 如果进入奇异区域
        """
        roll_deg = abs(self.roll) if isinstance(self.roll, (int, float)) else abs(math.degrees(self.roll) if hasattr(self, 'roll') else 0)
        pitch_deg = abs(self.pitch) if isinstance(self.pitch, (int, float)) else abs(math.degrees(self.pitch) if hasattr(self, 'pitch') else 0)
        yaw_deg = abs(self.yaw) if isinstance(self.yaw, (int, float)) else abs(math.degrees(self.yaw) if hasattr(self, 'yaw') else 0)
        
        threshold = self.singularity_threshold_deg
        
        roll_in_zone = roll_deg > (90 - threshold + 90)
        pitch_in_zone = pitch_deg > threshold
        yaw_in_zone = yaw_deg > (90 - threshold + 90)
        
        return roll_in_zone or pitch_in_zone or yaw_in_zone
    
    def _update_singularity_state(self):
        """
        更新奇异点状态
        """
        in_zone = self._check_singularity()
        
        if in_zone:
            self.singularity_counter += 1
            if self.singularity_counter >= self.singularity_frames_required:
                self.in_singularity_zone = True
                self.use_quaternion_output = True
        else:
            self.singularity_counter = max(0, self.singularity_counter - 1)
            if self.singularity_counter == 0:
                self.in_singularity_zone = False
                self.use_quaternion_output = False
    
    def get_quaternion(self):
        """
        获取当前四元数
        
        Returns:
            四元数 [w, x, y, z]
        """
        return self.current_quaternion.copy()
    
    def get_quaternion_output(self):
        """
        获取输出（自动判断是否使用四元数）
        
        Returns:
            dict: {
                'use_quaternion': bool,
                'roll': float (弧度),
                'pitch': float (弧度),
                'yaw': float (弧度),
                'quaternion': np.array [w, x, y, z]
            }
        """
        self._update_singularity_state()
        
        result = {
            'use_quaternion': self.use_quaternion_output,
            'in_singularity_zone': self.in_singularity_zone,
            'roll': self.roll,
            'pitch': self.pitch,
            'yaw': self.yaw,
            'quaternion': self.current_quaternion.copy(),
            'roll_deg': math.degrees(self.roll),
            'pitch_deg': math.degrees(self.pitch),
            'yaw_deg': math.degrees(self.yaw)
        }
        
        return result
    
    def get_attitude_deg(self):
        """
        获取当前姿态角 (角度)
        
        Returns:
            roll, pitch, yaw (角度)
        """
        return math.degrees(self.roll), math.degrees(self.pitch), math.degrees(self.yaw)
    
    def start_calibration(self):
        """
        开始校准过程
        """
        self.calibration_mode = True
        self.calibration_data = {
            'accel': [],
            'gyro': []
        }
        print(f"开始校准，请保持设备静止10秒，将采集{self.calibration_samples}组数据...")
    
    def stop_calibration(self):
        """
        停止校准过程并计算校准偏移
        
        Returns:
            bool: 校准是否成功
        """
        self.calibration_mode = False
        
        # 检查是否采集了足够的数据
        if len(self.calibration_data['accel']) >= self.calibration_samples and len(self.calibration_data['gyro']) >= self.calibration_samples:
            # 计算加速度计偏移（静态时Z轴应为1g）
            accel_data = np.array(self.calibration_data['accel'])
            accel_offset = np.mean(accel_data, axis=0)
            accel_offset[2] -= 1.0  # Z轴应减去1g
            self.calibration_offset['accel'] = accel_offset.tolist()
            
            # 计算陀螺仪零偏
            gyro_data = np.array(self.calibration_data['gyro'])
            gyro_offset = np.mean(gyro_data, axis=0)
            self.calibration_offset['gyro'] = gyro_offset.tolist()
            
            print(f"校准完成！")
            print(f"加速度计偏移: {self.calibration_offset['accel']}")
            print(f"陀螺仪零偏: {self.calibration_offset['gyro']}")
            return True
        else:
            print(f"校准失败：数据不足。期望{self.calibration_samples}组，实际accel={len(self.calibration_data['accel'])}，gyro={len(self.calibration_data['gyro'])}")
            return False
    
    def _apply_calibration(self, accel, gyro):
        """
        应用校准偏移到传感器数据
        
        Args:
            accel: 原始加速度计数据 [x, y, z]
            gyro: 原始陀螺仪数据 [x, y, z]
        
        Returns:
            tuple: 校准后的加速度计和陀螺仪数据
        """
        # 应用加速度计偏移
        accel_calibrated = [
            accel[0] - self.calibration_offset['accel'][0],
            accel[1] - self.calibration_offset['accel'][1],
            accel[2] - self.calibration_offset['accel'][2]
        ]
        
        # 应用陀螺仪零偏
        gyro_calibrated = [
            gyro[0] - self.calibration_offset['gyro'][0],
            gyro[1] - self.calibration_offset['gyro'][1],
            gyro[2] - self.calibration_offset['gyro'][2]
        ]
        
        return accel_calibrated, gyro_calibrated
    
    def _quat_slerp(self, q1, q2, t):
        """
        四元数球面线性插值 (SLERP)
        
        Args:
            q1: 起始四元数 [w, x, y, z]
            q2: 结束四元数 [w, x, y, z]
            t: 插值参数 [0, 1]
        
        Returns:
            插值后的四元数
        """
        q1 = np.array(q1) / np.linalg.norm(q1)
        q2 = np.array(q2) / np.linalg.norm(q2)
        
        dot = np.dot(q1, q2)
        
        if dot < 0:
            q2 = -q2
            dot = -dot
        
        if dot > 0.9995:
            q = q1 + t * (q2 - q1)
            return q / np.linalg.norm(q)
        
        theta_0 = math.acos(dot)
        theta = theta_0 * t
        
        q2_orthogonal = q2 - q1 * dot
        q2_orthogonal = q2_orthogonal / np.linalg.norm(q2_orthogonal)
        
        q = q1 * math.cos(theta) + q2_orthogonal * math.sin(theta)
        return q / np.linalg.norm(q)
    
    def _quat_multiply(self, q1, q2):
        """
        四元数乘法
        
        Args:
            q1: 四元数 [w, x, y, z]
            q2: 四元数 [w, x, y, z]
        
        Returns:
            乘积四元数
        """
        w1, x1, y1, z1 = q1
        w2, x2, y2, z2 = q2
        
        return np.array([
            w1*w2 - x1*x2 - y1*y2 - z1*z2,
            w1*x2 + x1*w2 + y1*z2 - z1*y2,
            w1*y2 - x1*z2 + y1*w2 + z1*x2,
            w1*z2 + x1*y2 - y1*x2 + z1*w2
        ])
    
    def _quat_to_euler(self, q):
        """
        四元数转欧拉角 (根据self.euler_order选择顺序)
        
        Args:
            q: 四元数 [w, x, y, z]
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        order = self.euler_order
        
        if order == "ZYX":
            return self._quat_to_euler_zyx(q)
        elif order == "XYZ":
            return self._quat_to_euler_xyz(q)
        elif order == "XZY":
            return self._quat_to_euler_xzy(q)
        elif order == "YZX":
            return self._quat_to_euler_yzx(q)
        elif order == "YXZ":
            return self._quat_to_euler_yxz(q)
        elif order == "ZXY":
            return self._quat_to_euler_zxy(q)
        else:
            return self._quat_to_euler_zyx(q)
    
    def set_euler_order(self, order):
        """
        设置欧拉角解算顺序
        
        Args:
            order: 欧拉角顺序字符串，如 "ZYX", "XZY", "YXZ" 等
        """
        valid_orders = ["ZYX", "XYZ", "XZY", "YZX", "YXZ", "ZXY"]
        if order in valid_orders:
            self.euler_order = order
    
    def set_zero_point(self):
        """
        设置当前姿态为零点，之后输出的角度为相对角度
        """
        self.roll_offset = self.roll
        self.pitch_offset = self.pitch
        self.yaw_offset = self.yaw
        self.quaternion_offset = self.current_quaternion.copy()
    
    def get_attitude_with_offset(self):
        """
        获取带零位偏移的姿态角（相对角度），静态时使用平滑后的四元数
        
        Returns:
            roll, pitch, yaw (弧度)
        """
        # 先更新quat_buffer（调用get_quaternion_with_offset）
        q = self.get_quaternion_with_offset()
        
        # 如果静态且缓冲区足够大，使用平滑后的四元数
        if self.is_static and len(self.quat_buffer) >= 10:
            roll, pitch, yaw = self._quat_to_euler(self.smoothed_quaternion)
            return roll - self.roll_offset, pitch - self.pitch_offset, yaw - self.yaw_offset
        else:
            return self.roll - self.roll_offset, self.pitch - self.pitch_offset, self.yaw - self.yaw_offset
    
    def get_quaternion_with_offset(self):
        """
        获取带零位偏移的四元数（静态时进行滑动平均滤波）
        
        Returns:
            quaternion [w, x, y, z]
        """
        q = self.current_quaternion.copy()
        
        # 静态时进行四元数滑动平均滤波
        if self.is_static:
            self.quat_buffer.append(q)
            if len(self.quat_buffer) > self.quat_buffer_size:
                self.quat_buffer.pop(0)
            
            if len(self.quat_buffer) >= 10:
                # 对四元数进行平均（注意符号一致性）
                avg_q = np.mean(self.quat_buffer, axis=0)
                # 确保四元数符号一致
                for i in range(len(self.quat_buffer)):
                    if np.dot(self.quat_buffer[i], avg_q) < 0:
                        self.quat_buffer[i] = -self.quat_buffer[i]
                avg_q = np.mean(self.quat_buffer, axis=0)
                self.smoothed_quaternion = avg_q / np.linalg.norm(avg_q)
                return self.smoothed_quaternion.copy()
        else:
            # 动态时清空缓冲区
            self.quat_buffer = []
            self.smoothed_quaternion = q
        
        return q
    
    def _quat_to_euler_xyz(self, q):
        """四元数转欧拉角 (XYZ顺序: roll->pitch->yaw) - 万向锁在pitch=±90°"""
        w, x, y, z = q
        roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x**2 + y**2))
        pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y**2 + z**2))
        return roll, pitch, yaw
    
    def _quat_to_euler_xzy(self, q):
        """四元数转欧拉角 (XZY顺序: roll->yaw->pitch) - 万向锁在yaw=±90°"""
        w, x, y, z = q
        roll = math.atan2(2 * (w * x - y * z), 1 - 2 * (x**2 + z**2))
        yaw = math.asin(max(-1.0, min(1.0, 2 * (w * z + x * y))))
        pitch = math.atan2(2 * (w * y + z * x), 1 - 2 * (y**2 + z**2))
        return roll, pitch, yaw
    
    def _quat_to_euler_yxz(self, q):
        """四元数转欧拉角 (YXZ顺序: pitch->roll->yaw) - 万向锁在roll=±90°"""
        w, x, y, z = q
        pitch = math.atan2(2 * (w * y + x * z), 1 - 2 * (y**2 + z**2))
        roll = math.asin(max(-1.0, min(1.0, 2 * (w * x - y * z))))
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (x**2 + y**2))
        return roll, pitch, yaw
    
    def _quat_to_euler_yzx(self, q):
        """四元数转欧拉角 (YZX顺序: pitch->yaw->roll) - 万向锁在yaw=±90°"""
        w, x, y, z = q
        pitch = math.atan2(2 * (w * y - x * z), 1 - 2 * (y**2 + z**2))
        yaw = math.asin(max(-1.0, min(1.0, 2 * (w * z + x * y))))
        roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x**2 + y**2))
        return roll, pitch, yaw
    
    def _quat_to_euler_zyx(self, q):
        """四元数转欧拉角 (ZYX顺序: yaw->pitch->roll) - 万向锁在pitch=±90°"""
        w, x, y, z = q
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y**2 + z**2))
        pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - x * z))))
        roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x**2 + y**2))
        return roll, pitch, yaw
    
    def _quat_to_euler_zxy(self, q):
        """四元数转欧拉角 (ZXY顺序: yaw->roll->pitch) - 万向锁在roll=±90°"""
        w, x, y, z = q
        yaw = math.atan2(2 * (w * z - x * y), 1 - 2 * (y**2 + z**2))
        roll = math.asin(max(-1.0, min(1.0, 2 * (w * x + y * z))))
        pitch = math.atan2(2 * (w * y + x * z), 1 - 2 * (x**2 + z**2))
        return roll, pitch, yaw
