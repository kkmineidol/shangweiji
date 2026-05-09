"""
CH340 Serial Monitor Application
A PyQt-based serial monitor for CH340 devices with sensor data visualization
"""

import sys
from PyQt5.QtWidgets import QApplication
from main_window import MainWindow


def main():
    # 设置高DPI缩放支持
    import os
    os.environ['QT_AUTO_SCREEN_SCALE_FACTOR'] = '1'
    
    app = QApplication(sys.argv)
    
    # 设置应用程序字体以改善渲染
    from PyQt5.QtGui import QFont
    font = QFont()
    font.setPointSize(9)
    font.setFamily("Microsoft YaHei")
    app.setFont(font)
    
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()