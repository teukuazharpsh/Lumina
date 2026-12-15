"""Helper pemilih tanggal berbasis qfluentwidgets.CalendarPicker."""

from PySide6.QtCore import QDate
from qfluentwidgets import CalendarPicker


def parse_date_text(text: str):
    """'dd/MM/yyyy' -> QDate | None."""
    try:
        parts = (text or '').strip().split('/')
        if len(parts) == 3:
            d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
            qd = QDate(y, m, d)
            if qd.isValid():
                return qd
    except Exception:
        pass
    return None


def create_date_picker(initial_text: str = '', default_offset: int = 0) -> CalendarPicker:
    picker = CalendarPicker()
    try:
        picker.setDateFormat('dd/MM/yyyy')
    except Exception:
        pass
    qd = parse_date_text(initial_text)
    if qd is None:
        qd = QDate.currentDate().addDays(default_offset)
    try:
        picker.setDate(qd)
    except Exception:
        pass
    return picker


def set_picker_date(picker, qdate: QDate):
    try:
        picker.setDate(qdate)
    except Exception:
        pass


def picker_text(picker) -> str:
    try:
        d = picker.getDate()
        if d is not None and d.isValid():
            return d.toString('dd/MM/yyyy')
    except Exception:
        pass
    return QDate.currentDate().toString('dd/MM/yyyy')
