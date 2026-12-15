"""Helper kecil untuk Qt: pemanggilan fungsi dari thread lain ke main thread."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFrame


class _UiInvoker(QObject):
    _call = Signal(object)

    def __init__(self):
        super().__init__()
        self._call.connect(self._run)

    def _run(self, fn):
        try:
            fn()
        except Exception:
            pass

    def post(self, fn):
        self._call.emit(fn)


_invoker = None


def init_invoker():
    """Dibuat di main thread setelah QApplication ada."""
    global _invoker
    if _invoker is None:
        _invoker = _UiInvoker()
    return _invoker


def ui_call(fn):
    """Jalankan `fn` di main thread (aman dipanggil dari worker thread)."""
    if _invoker is None:
        fn()
        return
    _invoker.post(fn)


def h_line() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setFrameShadow(QFrame.Plain)
    line.setFixedHeight(1)
    return line


def v_line() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.VLine)
    line.setFrameShadow(QFrame.Plain)
    line.setFixedWidth(1)
    return line
