# -*- coding: utf-8 -*-
"""Большое переднее окно для живой проверки потери опоры."""
import sys

sys.path.insert(0, r'C:\pylib')

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

app = QApplication([])
window = QWidget()
window.setWindowTitle('DummyCover')
window.setGeometry(600, 100, 1100, 850)
window.show()
QTimer.singleShot(40000, app.quit)
app.exec()
