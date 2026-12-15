"""Dialog popup kalender interaktif untuk memilih tanggal deadline."""

import calendar
import datetime

import tkinter as tk

from .theme import LIGHT


class CalendarDialog(tk.Toplevel):
    """Dialog popup kalender interaktif untuk memilih tanggal deadline."""
    def __init__(self, parent, target_var: tk.StringVar, initial_date: str = ''):
        super().__init__(parent)
        self.target_var = target_var
        self.title('Pilih Tanggal Deadline')
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        # Ambil token tema dari parent terdekat (fallback LIGHT)
        self._t = LIGHT
        w = parent
        while w is not None:
            tok = getattr(w, '_tokens', None)
            if isinstance(tok, dict) and 'accent' in tok:
                self._t = tok
                break
            w = getattr(w, 'master', None)
        self.configure(bg=self._t['bg'])

        today = datetime.date.today()
        self.curr_year = today.year
        self.curr_month = today.month
        self.selected_day = today.day

        if initial_date:
            try:
                parts = initial_date.strip().split('/')
                if len(parts) == 3:
                    d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
                    if 1900 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31:
                        self.curr_year = y
                        self.curr_month = m
                        self.selected_day = d
            except Exception:
                pass

        self.months_id = [
            '', 'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
            'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'
        ]

        self._build_ui()
        self._render_calendar()

        # Posisi di tengah parent window
        self.update_idletasks()
        try:
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            w = self.winfo_width()
            h = self.winfo_height()
            x = px + max(0, (pw - w) // 2)
            y = py + max(0, (ph - h) // 2)
            self.geometry(f"+{x}+{y}")
        except Exception:
            pass

    def _btn(self, parent, text, command, primary=False, danger=False, width=None, **kw):
        t = self._t
        if primary:
            bg, fg, active_bg = t['accent'], t['accent_fg'], t['accent_hover']
        elif danger:
            bg, fg, active_bg = t['surface'], t['danger'], t['danger_bg']
        else:
            bg, fg, active_bg = t['surface_alt'], t['text'], t['accent_soft']
        btn = tk.Button(
            parent, text=text, command=command,
            bg=bg, fg=fg, activebackground=active_bg, activeforeground=fg,
            relief='flat', bd=0, highlightthickness=0,
            font=('Segoe UI', 9, 'bold' if primary else 'normal'),
            padx=10, pady=4, cursor='hand2',
        )
        if width is not None:
            btn.configure(width=width)
        return btn

    def _build_ui(self):
        t = self._t

        # Header Navigator Bulan & Tahun
        header = tk.Frame(self, bg=t['surface'], padx=10, pady=10)
        header.pack(fill='x')

        self._btn(header, '<', self._prev_month, width=3).pack(side='left', padx=2)
        self._btn(header, '<<', self._prev_year, width=3).pack(side='left', padx=2)

        self.lbl_month_year = tk.Label(
            header, text='', bg=t['surface'], fg=t['text'],
            font=('Segoe UI', 12, 'bold'))
        self.lbl_month_year.pack(side='left', expand=True, fill='x', padx=6)

        self._btn(header, '>>', self._next_year, width=3).pack(side='right', padx=2)
        self._btn(header, '>', self._next_month, width=3).pack(side='right', padx=2)

        # Header Nama Hari
        days_header = tk.Frame(self, bg=t['surface'], padx=8, pady=4)
        days_header.pack(fill='x')

        day_names = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min']
        for i, dname in enumerate(day_names):
            fg = t['danger'] if i == 6 else (t['text_secondary'] if i == 5 else t['text_muted'])
            lbl = tk.Label(days_header, text=dname, width=4,
                           font=('Segoe UI', 9, 'bold'), bg=t['surface'], fg=fg)
            lbl.grid(row=0, column=i, padx=3, pady=2)

        # Grid Tanggal
        self.grid_frame = tk.Frame(
            self, bg=t['surface'], padx=8, pady=8,
            highlightbackground=t['border'], highlightthickness=1)
        self.grid_frame.pack(fill='both', expand=True, padx=10, pady=(0, 6))

        # Bottom Shortcut Buttons
        btm = tk.Frame(self, bg=t['bg'], padx=10, pady=8)
        btm.pack(fill='x')

        self._btn(btm, 'Hari Ini', lambda: self._select_offset(0)).pack(side='left', padx=2)
        self._btn(btm, 'Besok', lambda: self._select_offset(1)).pack(side='left', padx=2)
        self._btn(btm, '+3 Hari', lambda: self._select_offset(3)).pack(side='left', padx=2)
        self._btn(btm, '+7 Hari', lambda: self._select_offset(7)).pack(side='left', padx=2)
        self._btn(btm, '+14 Hari', lambda: self._select_offset(14)).pack(side='left', padx=2)
        self._btn(btm, 'Tutup', self.destroy).pack(side='right', padx=2)

    def _prev_month(self):
        if self.curr_month == 1:
            self.curr_month = 12
            self.curr_year -= 1
        else:
            self.curr_month -= 1
        self._render_calendar()

    def _next_month(self):
        if self.curr_month == 12:
            self.curr_month = 1
            self.curr_year += 1
        else:
            self.curr_month += 1
        self._render_calendar()

    def _prev_year(self):
        self.curr_year -= 1
        self._render_calendar()

    def _next_year(self):
        self.curr_year += 1
        self._render_calendar()

    def _select_offset(self, days: int):
        target = datetime.date.today() + datetime.timedelta(days=days)
        self._apply_date(target.day, target.month, target.year)

    def _apply_date(self, d: int, m: int, y: int):
        self.target_var.set(f"{d:02d}/{m:02d}/{y}")
        self.destroy()

    def _render_calendar(self):
        t = self._t
        for widget in self.grid_frame.winfo_children():
            widget.destroy()

        m_name = self.months_id[self.curr_month]
        self.lbl_month_year.config(text=f"{m_name} {self.curr_year}")

        cal = calendar.monthcalendar(self.curr_year, self.curr_month)
        today = datetime.date.today()

        for r, week in enumerate(cal):
            for c, day in enumerate(week):
                if day == 0:
                    lbl = tk.Label(self.grid_frame, text='', width=4, height=1, bg=t['surface'])
                    lbl.grid(row=r, column=c, padx=3, pady=2)
                else:
                    is_today = (day == today.day and self.curr_month == today.month and self.curr_year == today.year)
                    is_selected = (day == self.selected_day and self.selected_day > 0)

                    if is_selected:
                        bg_col, fg_col = t['accent'], t['accent_fg']
                    elif is_today:
                        bg_col, fg_col = t['accent_soft'], t['accent']
                    else:
                        bg_col = t['surface']
                        fg_col = t['danger'] if c == 6 else (t['text_secondary'] if c == 5 else t['text'])

                    btn = tk.Button(
                        self.grid_frame,
                        text=str(day),
                        width=4,
                        relief='flat',
                        bd=0,
                        highlightthickness=0,
                        bg=bg_col,
                        fg=fg_col,
                        activebackground=t['accent_soft'],
                        activeforeground=t['accent'],
                        font=('Segoe UI', 9, 'bold' if (is_today or is_selected) else 'normal'),
                        cursor='hand2',
                        command=lambda d=day: self._apply_date(d, self.curr_month, self.curr_year)
                    )
                    btn.grid(row=r, column=c, padx=3, pady=2)
