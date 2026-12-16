"""Panel preview file (PySide6): kode + syntax highlight, gambar, PDF, tabel CSV."""

import io
import os
import re
import csv
from pathlib import Path

from PySide6.QtCore import Qt, QRect, QSize, Signal, QUrl, QTimer
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPixmap, QImage, QSyntaxHighlighter,
    QTextCharFormat, QKeySequence, QShortcut, QDesktopServices, QTextCursor,
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QPlainTextEdit,
    QLabel, QSizePolicy, QTableWidgetItem,
)
from qfluentwidgets import (
    PushButton, TransparentToolButton, StrongBodyLabel, CaptionLabel,
    FluentIcon as FIF, TableWidget, SmoothScrollArea, BodyLabel,
)

from .constants import (
    MAX_PREVIEW_BYTES,
    LANG_KEYWORDS,
    EXT_TO_LANG,
    CODE_EXTS,
    IMAGE_EXTS_NATIVE,
    IMAGE_EXTS_PILLOW,
    TABLE_EXTS,
    PDF_EXTS,
)
from .utils import open_with_default_app


# QtPdf di-import lazy: modul ini hanya ikut pada build Full
_QTPDF_CLASS = None
_QTPDF_CHECKED = False


def _get_pdf_document_class():
    global _QTPDF_CLASS, _QTPDF_CHECKED
    if not _QTPDF_CHECKED:
        _QTPDF_CHECKED = True
        try:
            from PySide6.QtPdf import QPdfDocument as _Doc
            _QTPDF_CLASS = _Doc
        except Exception:
            _QTPDF_CLASS = None
    return _QTPDF_CLASS


# ============================================================
# Code editor + line numbers + syntax highlighter
# ============================================================

class _LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):
        return QSize(self._editor.line_number_width(), 0)

    def paintEvent(self, event):
        self._editor.line_number_paint(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._ln_bg = '#F0F0F1'
        self._ln_fg = '#9DA0A8'
        self._line_area = _LineNumberArea(self)
        self.blockCountChanged.connect(self._update_margin)
        self.updateRequest.connect(self._update_line_area)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self._update_margin(0)

    def line_number_width(self):
        digits = len(str(max(1, self.blockCount())))
        return 14 + self.fontMetrics().horizontalAdvance('9') * digits

    def _update_margin(self, _=0):
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _update_line_area(self, rect, dy):
        if dy:
            self._line_area.scroll(0, dy)
        else:
            self._line_area.update(0, rect.y(), self._line_area.width(), rect.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_area.setGeometry(QRect(cr.left(), cr.top(),
                                          self.line_number_width(), cr.height()))

    def line_number_paint(self, event):
        painter = QPainter(self._line_area)
        painter.fillRect(event.rect(), QColor(self._ln_bg))
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        painter.setPen(QColor(self._ln_fg))
        painter.setFont(self.font())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(
                    0, top, self._line_area.width() - 6, self.fontMetrics().height(),
                    Qt.AlignRight, str(block_number + 1)
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1
        painter.end()

    def set_line_theme(self, bg, fg):
        self._ln_bg = bg
        self._ln_fg = fg
        self._line_area.update()


class Highlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self._rules = []
        self._colors = {}

    def set_colors(self, code_tokens):
        self._colors = {
            k: QColor(v) for k, v in code_tokens.items()
            if isinstance(v, str) and v.startswith('#') and k in (
                'keyword', 'builtin', 'string', 'comment', 'number',
                'function', 'decorator', 'tag', 'attribute')
        }
        self.rehighlight()

    def set_language(self, ext):
        self._rules = []
        lang = EXT_TO_LANG.get(ext)
        if lang and lang in LANG_KEYWORDS:
            self._rules.append((re.compile(LANG_KEYWORDS[lang]['keywords']), 'keyword'))
            self._rules.append((re.compile(LANG_KEYWORDS[lang]['builtins']), 'builtin'))
        self._rules.append((re.compile(r'\b0x[0-9a-fA-F]+\b'), 'number'))
        self._rules.append((re.compile(r'\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b'), 'number'))
        self._rules.append((re.compile(r'\b([A-Za-z_]\w*)\s*(?=\()'), 'function'))
        if ext == '.py':
            self._rules.append((re.compile(r'@\w+(?:\.\w+)*'), 'decorator'))
        if ext == '.md':
            self._rules.append((re.compile(r'^#{1,6}\s.*$'), 'tag'))
        if ext in ('.c', '.cpp', '.cc', '.h', '.hpp', '.ino'):
            self._rules.append((re.compile(r'^\s*#\s*\w+.*$'), 'decorator'))
        if ext == '.json':
            self._rules.append((re.compile(r'"(?:[^"\\]|\\.)*"\s*(?=:)'), 'keyword'))
        # strings & comments diletakkan terakhir supaya menimpa keyword di dalamnya
        if ext == '.py':
            self._rules.append((re.compile(r'#.*$'), 'comment'))
        elif ext in ('.c', '.cpp', '.cc', '.h', '.hpp', '.ino', '.js', '.mjs', '.css'):
            self._rules.append((re.compile(r'//.*$'), 'comment'))
            self._rules.append((re.compile(r'/\*.*?\*/'), 'comment'))
        elif ext in ('.html', '.xml'):
            self._rules.append((re.compile(r'<!--.*?-->'), 'comment'))
        self._rules.append((re.compile(r'"(?:[^"\\]|\\.)*"'), 'string'))
        self._rules.append((re.compile(r"'(?:[^'\\]|\\.)*'"), 'string'))
        self.rehighlight()

    def highlightBlock(self, text):
        for pattern, key in self._rules:
            color = self._colors.get(key)
            if color is None:
                continue
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            for m in pattern.finditer(text):
                start = m.start()
                end = m.end()
                if m.lastindex:
                    start, end = m.start(1), m.end(1)
                self.setFormat(start, end - start, fmt)


# ============================================================
# Scroll area dengan Ctrl+Wheel zoom
# ============================================================

class _ZoomScrollArea(SmoothScrollArea):
    zoomRequested = Signal(int)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.zoomRequested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)


# ============================================================
# Preview Panel
# ============================================================

class PreviewPanel(QWidget):
    """Panel preview file: kode dengan syntax highlighting, gambar, PDF, atau tabel CSV."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._current_path = None
        self._tokens = self.app.theme.tokens()
        self._code_theme = self._tokens['code']

        self._code_font_size = 10
        self._img_pix = None
        self._img_zoom = 1.0
        self._pdf_path = None
        self._pdf_total_pages = 0
        self._pdf_page_idx = 0
        self._pdf_zoom = 1.5
        self._pdf_size_bytes = 0
        self._current_ext = ''

        self._build_ui()
        self._apply_theme_colors()
        try:
            self.app.theme.themeChanged.connect(self._on_theme_changed)
        except Exception:
            pass

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 6)
        layout.setSpacing(6)

        self.header = StrongBodyLabel('Klik file untuk preview', self)
        layout.addWidget(self.header)

        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack, 1)

        # ---- Code view ----
        self.code_page = QWidget(self)
        code_layout = QVBoxLayout(self.code_page)
        code_layout.setContentsMargins(0, 0, 0, 0)
        code_layout.setSpacing(6)

        code_bar = QHBoxLayout()
        code_bar.setSpacing(4)
        self.code_zoom_out_btn = TransparentToolButton(FIF.ZOOM_OUT, self)
        self.code_zoom_out_btn.setToolTip('Perkecil font')
        self.code_zoom_out_btn.clicked.connect(self._code_zoom_out)
        code_bar.addWidget(self.code_zoom_out_btn)
        self.code_font_label = CaptionLabel('10pt', self)
        code_bar.addWidget(self.code_font_label)
        self.code_zoom_in_btn = TransparentToolButton(FIF.ZOOM_IN, self)
        self.code_zoom_in_btn.setToolTip('Perbesar font')
        self.code_zoom_in_btn.clicked.connect(self._code_zoom_in)
        code_bar.addWidget(self.code_zoom_in_btn)
        self.code_reset_btn = PushButton('Reset', self)
        self.code_reset_btn.clicked.connect(self._code_zoom_reset)
        code_bar.addWidget(self.code_reset_btn)
        self.code_path_label = CaptionLabel('', self)
        code_bar.addWidget(self.code_path_label, 1)
        self.code_open_btn = PushButton(FIF.LINK, 'Buka dengan Aplikasi Default', self)
        self.code_open_btn.clicked.connect(self._open_external)
        code_bar.addWidget(self.code_open_btn)
        code_layout.addLayout(code_bar)

        self.editor = CodeEditor(self)
        self.highlighter = Highlighter(self.editor.document())
        code_layout.addWidget(self.editor, 1)
        self.stack.addWidget(self.code_page)

        # ---- Image view ----
        self.image_page = QWidget(self)
        img_layout = QVBoxLayout(self.image_page)
        img_layout.setContentsMargins(0, 0, 0, 0)
        img_layout.setSpacing(6)

        img_bar = QHBoxLayout()
        img_bar.setSpacing(4)
        self.img_zoom_out_btn = TransparentToolButton(FIF.ZOOM_OUT, self)
        self.img_zoom_out_btn.clicked.connect(self._img_zoom_out)
        img_bar.addWidget(self.img_zoom_out_btn)
        self.img_zoom_label = CaptionLabel('100%', self)
        img_bar.addWidget(self.img_zoom_label)
        self.img_zoom_in_btn = TransparentToolButton(FIF.ZOOM_IN, self)
        self.img_zoom_in_btn.clicked.connect(self._img_zoom_in)
        img_bar.addWidget(self.img_zoom_in_btn)
        self.img_fit_btn = PushButton('Fit', self)
        self.img_fit_btn.clicked.connect(self._img_zoom_fit)
        img_bar.addWidget(self.img_fit_btn)
        self.img_100_btn = PushButton('100%', self)
        self.img_100_btn.clicked.connect(self._img_zoom_reset)
        img_bar.addWidget(self.img_100_btn)
        self.img_path_label = CaptionLabel('', self)
        img_bar.addWidget(self.img_path_label, 1)
        self.img_open_btn = PushButton(FIF.LINK, 'Buka dengan Aplikasi Default', self)
        self.img_open_btn.clicked.connect(self._open_external)
        img_bar.addWidget(self.img_open_btn)
        img_layout.addLayout(img_bar)

        self.img_scroll = _ZoomScrollArea(self)
        self.img_scroll.setWidgetResizable(False)
        self.img_scroll.zoomRequested.connect(lambda d: self._img_zoom_in() if d > 0 else self._img_zoom_out())
        self.img_label = QLabel(self)
        self.img_label.setAlignment(Qt.AlignCenter)
        self.img_label.setStyleSheet('background: transparent;')
        self.img_scroll.setWidget(self.img_label)
        img_layout.addWidget(self.img_scroll, 1)
        self.stack.addWidget(self.image_page)

        # ---- Table view ----
        self.table_page = QWidget(self)
        tbl_layout = QVBoxLayout(self.table_page)
        tbl_layout.setContentsMargins(0, 0, 0, 0)
        self.table = TableWidget(self)
        self.table.setEditTriggers(TableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(TableWidget.SelectRows)
        self.table.setSelectionMode(TableWidget.SingleSelection)
        tbl_layout.addWidget(self.table)
        self.stack.addWidget(self.table_page)

        # ---- PDF view ----
        self.pdf_page = QWidget(self)
        pdf_layout = QVBoxLayout(self.pdf_page)
        pdf_layout.setContentsMargins(0, 0, 0, 0)
        pdf_layout.setSpacing(6)

        pdf_bar = QHBoxLayout()
        pdf_bar.setSpacing(4)
        self.pdf_prev_btn = PushButton('Sebelumnya', self)
        self.pdf_prev_btn.clicked.connect(self._pdf_prev)
        pdf_bar.addWidget(self.pdf_prev_btn)
        self.pdf_page_label = CaptionLabel('', self)
        pdf_bar.addWidget(self.pdf_page_label)
        self.pdf_next_btn = PushButton('Berikutnya', self)
        self.pdf_next_btn.clicked.connect(self._pdf_next)
        pdf_bar.addWidget(self.pdf_next_btn)
        pdf_bar.addSpacing(8)
        self.pdf_zoom_out_btn = TransparentToolButton(FIF.ZOOM_OUT, self)
        self.pdf_zoom_out_btn.clicked.connect(self._pdf_zoom_out)
        pdf_bar.addWidget(self.pdf_zoom_out_btn)
        self.pdf_zoom_label = CaptionLabel('150%', self)
        pdf_bar.addWidget(self.pdf_zoom_label)
        self.pdf_zoom_in_btn = TransparentToolButton(FIF.ZOOM_IN, self)
        self.pdf_zoom_in_btn.clicked.connect(self._pdf_zoom_in)
        pdf_bar.addWidget(self.pdf_zoom_in_btn)
        self.pdf_reset_btn = PushButton('100%', self)
        self.pdf_reset_btn.clicked.connect(self._pdf_zoom_reset)
        pdf_bar.addWidget(self.pdf_reset_btn)
        pdf_bar.addStretch(1)
        self.pdf_open_btn = PushButton(FIF.LINK, 'Buka di PDF Reader', self)
        self.pdf_open_btn.clicked.connect(self._open_external)
        pdf_bar.addWidget(self.pdf_open_btn)
        pdf_layout.addLayout(pdf_bar)

        self.pdf_scroll = _ZoomScrollArea(self)
        self.pdf_scroll.setWidgetResizable(False)
        self.pdf_scroll.zoomRequested.connect(lambda d: self._pdf_zoom_in() if d > 0 else self._pdf_zoom_out())
        self.pdf_label = QLabel(self)
        self.pdf_label.setAlignment(Qt.AlignCenter)
        self.pdf_label.setStyleSheet('background: transparent;')
        self.pdf_scroll.setWidget(self.pdf_label)
        pdf_layout.addWidget(self.pdf_scroll, 1)
        self.stack.addWidget(self.pdf_page)

        # ---- Message view ----
        self.msg_page = QWidget(self)
        msg_layout = QVBoxLayout(self.msg_page)
        msg_layout.addStretch(1)
        self.msg_label = BodyLabel('', self)
        self.msg_label.setAlignment(Qt.AlignCenter)
        self.msg_label.setWordWrap(True)
        msg_layout.addWidget(self.msg_label)
        self.msg_open_btn = PushButton(FIF.LINK, 'Buka dengan Aplikasi Default', self)
        self.msg_open_btn.clicked.connect(self._open_external)
        self.msg_open_btn.hide()
        msg_layout.addWidget(self.msg_open_btn, 0, Qt.AlignHCenter)
        msg_layout.addStretch(1)
        self.stack.addWidget(self.msg_page)

        self.footer = CaptionLabel('', self)
        layout.addWidget(self.footer)

        self._show_msg('Pilih file di tree untuk melihat isinya', show_open=False)
        self._apply_theme_colors()
        self._apply_code_font()

        # Shortcut zoom saat editor fokus
        try:
            self._sc_zoom_in = QShortcut(QKeySequence('Ctrl+='), self.editor, activated=self._code_zoom_in)
            self._sc_zoom_out = QShortcut(QKeySequence('Ctrl+-'), self.editor, activated=self._code_zoom_out)
        except Exception:
            pass

    # ---------------- Theme ----------------

    def _on_theme_changed(self, *_):
        self._tokens = self.app.theme.tokens()
        self._code_theme = self._tokens['code']
        self._apply_theme_colors()
        if self._current_path:
            ext = self._current_ext
            if ext in CODE_EXTS or (self.stack.currentWidget() is self.code_page):
                self.highlighter.rehighlight()

    def _apply_theme_colors(self):
        ct = self._code_theme
        self.editor.setStyleSheet(
            f'QPlainTextEdit {{ background-color: {ct["bg"]}; color: {ct["fg"]}; '
            f'border: none; selection-background-color: {ct["select_bg"]}; '
            f'selection-color: {ct["fg"]}; }}'
        )
        self.editor.set_line_theme(ct['lineno_bg'], ct['lineno_fg'])
        self.highlighter.set_colors(ct)

    # ---------------- Helpers ----------------

    def _show_page(self, page):
        self.stack.setCurrentWidget(page)

    @staticmethod
    def _read_text(path):
        for enc in ('utf-8', 'utf-8-sig', 'latin-1'):
            try:
                return Path(path).read_text(encoding=enc), enc
            except (UnicodeDecodeError, ValueError):
                continue
            except OSError:
                return None
        return None

    @staticmethod
    def _fmt_size(size):
        if size < 1024:
            return f'{size} B'
        if size < 1024 * 1024:
            return f'{size / 1024:.1f} KB'
        return f'{size / (1024 * 1024):.1f} MB'

    def _show_msg(self, text, show_open=False):
        self._show_page(self.msg_page)
        self.msg_label.setText(text)
        if show_open:
            self.msg_open_btn.show()
        else:
            self.msg_open_btn.hide()
        self.footer.setText('')

    def _open_external(self):
        if self._current_path:
            open_with_default_app(self._current_path)

    # ---------------- Entry: show_file ----------------

    def show_file(self, path):
        if path == self._current_path:
            return
        self._current_path = path
        name = Path(path).name
        ext = Path(path).suffix.lower()
        self._current_ext = ext
        self.header.setText(name)
        self.code_path_label.setText(str(path))
        self.img_path_label.setText(str(path))
        try:
            size = os.path.getsize(path)
        except OSError:
            self._show_msg('Tidak bisa membaca file.', show_open=False)
            return

        if ext in PDF_EXTS:
            self._load_pdf(path, size)
            return
        if size > MAX_PREVIEW_BYTES:
            self._show_msg(
                f'File terlalu besar untuk preview\n'
                f'({size / 1024:.0f} KB > {MAX_PREVIEW_BYTES // 1024} KB)',
                show_open=True)
            return

        if ext in CODE_EXTS:
            self._load_code(path, ext, size)
        elif ext in IMAGE_EXTS_NATIVE or ext in IMAGE_EXTS_PILLOW:
            self._load_image(path, size)
        elif ext in TABLE_EXTS:
            self._load_table(path, size)
        else:
            self._try_text_fallback(path, ext, size)

    # ---------------- Code ----------------

    def _load_code(self, path, ext, size):
        result = self._read_text(path)
        if result is None:
            self._show_msg('Gagal membaca file.', show_open=True)
            return
        content, enc = result
        self._display_code(content, ext, size, enc)

    def _try_text_fallback(self, path, ext, size):
        result = self._read_text(path)
        if result is not None:
            content, enc = result
            if '\x00' not in content[:8192]:
                self._display_code(content, ext, size, enc)
                return
        self._show_msg(
            f'Preview tidak tersedia untuk tipe {ext or "(tanpa ekstensi)"}',
            show_open=True)

    def _display_code(self, content, ext, size, enc='utf-8'):
        self._show_page(self.code_page)
        self.editor.setPlainText(content)
        self.highlighter.set_language(ext)
        self.highlighter.rehighlight()
        self.editor.moveCursor(QTextCursor.Start)
        line_count = content.count('\n') + (1 if content and not content.endswith('\n') else 0)
        if content and content.endswith('\n'):
            line_count = content.count('\n')
        line_count = max(line_count, 1)
        self.footer.setText(
            f'Baris: {line_count} · Ukuran: {self._fmt_size(size)} · {enc.upper()} · Font: {self._code_font_size}pt')

    def _code_zoom_in(self):
        self._code_font_size = min(32, self._code_font_size + 1)
        self._apply_code_font()

    def _code_zoom_out(self):
        self._code_font_size = max(7, self._code_font_size - 1)
        self._apply_code_font()

    def _code_zoom_reset(self):
        self._code_font_size = 10
        self._apply_code_font()

    def _apply_code_font(self):
        font = QFont('Consolas', self._code_font_size)
        font.setStyleHint(QFont.Monospace)
        self.editor.setFont(font)
        self.code_font_label.setText(f'{self._code_font_size}pt')
        try:
            self.editor._update_margin(0)
        except Exception:
            pass

    # ---------------- Image ----------------

    def _load_image(self, path, size):
        pix = QPixmap(path)
        if pix.isNull():
            self._show_msg('Preview gambar tidak tersedia untuk format ini.', show_open=True)
            return
        self._img_pix = pix
        self._img_zoom = 1.0
        self._show_page(self.image_page)
        self.img_scroll.viewport().update()
        self._img_zoom_fit()
        QTimer.singleShot(0, self._img_zoom_fit)

    def _img_zoom_in(self):
        self._img_zoom = min(5.0, round(self._img_zoom + 0.2, 2))
        self._img_apply_zoom()

    def _img_zoom_out(self):
        self._img_zoom = max(0.1, round(self._img_zoom - 0.2, 2))
        self._img_apply_zoom()

    def _img_zoom_reset(self):
        self._img_zoom = 1.0
        self._img_apply_zoom()

    def _img_zoom_fit(self):
        if self._img_pix is None:
            return
        self._img_zoom = 1.0
        self._img_apply_zoom()
        vp = self.img_scroll.viewport().size()
        ow, oh = self._img_pix.width(), self._img_pix.height()
        if ow > 0 and oh > 0 and vp.width() > 20 and vp.height() > 20:
            scale = min((vp.width() - 20) / ow, (vp.height() - 20) / oh, 1.0)
            self._img_zoom = max(0.1, round(scale, 2))
            self._img_apply_zoom()

    def _img_apply_zoom(self):
        if self._img_pix is None:
            return
        ow, oh = self._img_pix.width(), self._img_pix.height()
        tw = max(1, int(ow * self._img_zoom))
        th = max(1, int(oh * self._img_zoom))
        scaled = self._img_pix.scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.img_label.setPixmap(scaled)
        self.img_label.resize(scaled.size())
        self.img_zoom_label.setText(f'{int(self._img_zoom * 100)}%')
        self.footer.setText(
            f'Gambar: {ow}×{oh} px (Tampil: {tw}×{th}) · Zoom: {int(self._img_zoom * 100)}%')

    # ---------------- PDF (QtPdf) ----------------

    def _load_pdf(self, path, size):
        PdfDocument = _get_pdf_document_class()
        if PdfDocument is None:
            self._show_msg(
                'Preview PDF tidak tersedia pada build ini.\n\n'
                'Gunakan build Full (menyertakan modul QtPdf).',
                show_open=True)
            return
        try:
            doc = PdfDocument()
            doc.load(path)
            if doc.status() != PdfDocument.Status.Ready or doc.pageCount() <= 0:
                try:
                    doc.close()
                except Exception:
                    pass
                self._show_msg('Gagal membuka PDF.', show_open=True)
                return
            total = doc.pageCount()
            try:
                doc.close()
            except Exception:
                pass
        except Exception as e:
            self._show_msg(f'Gagal membuka PDF:\n{e}', show_open=True)
            return

        self._pdf_path = path
        self._pdf_size_bytes = size
        self._pdf_page_idx = 0
        self._pdf_total_pages = total
        self._show_page(self.pdf_page)
        self._pdf_render_current_page()

    def _pdf_render_current_page(self):
        if not self._pdf_path or self._pdf_total_pages == 0:
            return
        PdfDocument = _get_pdf_document_class()
        if PdfDocument is None:
            return
        doc = PdfDocument()
        try:
            doc.load(self._pdf_path)
            if doc.status() != PdfDocument.Status.Ready or doc.pageCount() <= 0:
                raise RuntimeError('Dokumen PDF gagal dimuat')
            if self._pdf_page_idx >= doc.pageCount():
                self._pdf_page_idx = 0
            pt = doc.pagePointSize(self._pdf_page_idx)
            target_w = max(1, int(round(pt.width() * self._pdf_zoom)))
            target_h = max(1, int(round(pt.height() * self._pdf_zoom)))
            image = doc.render(self._pdf_page_idx, QSize(target_w, target_h))
            if image is None or image.isNull():
                raise RuntimeError('Hasil render kosong')
            qpix = QPixmap.fromImage(image)
            self.pdf_label.setPixmap(qpix)
            self.pdf_label.resize(qpix.size())
        except Exception as e:
            self._show_msg(f'Gagal merender halaman PDF:\n{e}', show_open=True)
            return
        finally:
            try:
                doc.close()
            except Exception:
                pass

        idx = self._pdf_page_idx
        total = self._pdf_total_pages
        self.pdf_page_label.setText(f'Halaman {idx + 1} / {total}')
        self.pdf_zoom_label.setText(f'{int(self._pdf_zoom * 100)}%')
        self.pdf_prev_btn.setEnabled(idx > 0)
        self.pdf_next_btn.setEnabled(idx < total - 1)
        self.footer.setText(
            f'PDF: {total} halaman · Zoom: {int(self._pdf_zoom * 100)}% · {self._fmt_size(self._pdf_size_bytes)}')

    def _pdf_zoom_in(self):
        self._pdf_zoom = min(4.0, round(self._pdf_zoom + 0.25, 2))
        self._pdf_render_current_page()

    def _pdf_zoom_out(self):
        self._pdf_zoom = max(0.25, round(self._pdf_zoom - 0.25, 2))
        self._pdf_render_current_page()

    def _pdf_zoom_reset(self):
        self._pdf_zoom = 1.0
        self._pdf_render_current_page()

    def _pdf_prev(self):
        if self._pdf_page_idx > 0:
            self._pdf_page_idx -= 1
            self._pdf_render_current_page()

    def _pdf_next(self):
        if self._pdf_page_idx < self._pdf_total_pages - 1:
            self._pdf_page_idx += 1
            self._pdf_render_current_page()

    # ---------------- CSV Table ----------------

    def _load_table(self, path, size):
        result = self._read_text(path)
        if result is None:
            self._show_msg('Gagal membaca file CSV.', show_open=True)
            return
        content, _enc = result
        rows = list(csv.reader(io.StringIO(content)))
        if not rows:
            self._show_msg('File CSV kosong.')
            return
        header, *data_rows = rows
        ncols = len(header)
        self.table.clear()
        self.table.setColumnCount(ncols)
        self.table.setHorizontalHeaderLabels([h or f'Kolom {i + 1}' for i, h in enumerate(header)])
        self.table.setRowCount(len(data_rows))
        for r, row in enumerate(data_rows):
            for c in range(ncols):
                val = row[c] if c < len(row) else ''
                self.table.setItem(r, c, QTableWidgetItem(val))
        self.table.resizeColumnsToContents()
        self._show_page(self.table_page)
        self.footer.setText(
            f'Tabel: {len(data_rows)} baris × {ncols} kolom · {self._fmt_size(size)}')
