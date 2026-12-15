"""Dialog popup kalender interaktif untuk memilih tanggal deadline."""

import calendar
import datetime

import tkinter as tk


class CalendarDialog(tk.Toplevel):
    """Dialog popup kalender interaktif untuk memilih tanggal deadline."""
    def __init__(self, parent, target_var: tk.StringVar, initial_date: str = ''):
        super().__init__(parent)
        self.target_var = target_var
        self.title("📅 Pilih Tanggal Deadline")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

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

    def _build_ui(self):
        self.configure(bg='#f0f2f5')

        # Header Navigator Bulan & Tahun
        header = tk.Frame(self, bg='#1e293b', padx=8, pady=8)
        header.pack(fill='x')

        btn_style = {'bg': '#334155', 'fg': '#ffffff', 'activebackground': '#0284c7', 'activeforeground': '#ffffff',
                     'relief': 'flat', 'font': ('Segoe UI', 9, 'bold'), 'padx': 6, 'pady': 2, 'cursor': 'hand2'}

        tk.Button(header, text='«', command=self._prev_year, **btn_style).pack(side='left', padx=2)
        tk.Button(header, text='‹', command=self._prev_month, **btn_style).pack(side='left', padx=2)

        self.lbl_month_year = tk.Label(header, text='', bg='#1e293b', fg='#f8fafc', font=('Segoe UI', 11, 'bold'))
        self.lbl_month_year.pack(side='left', expand=True, fill='x', padx=4)

        tk.Button(header, text='›', command=self._next_month, **btn_style).pack(side='right', padx=2)
        tk.Button(header, text='»', command=self._next_year, **btn_style).pack(side='right', padx=2)

        # Header Nama Hari
        days_header = tk.Frame(self, bg='#e2e8f0', padx=6, pady=4)
        days_header.pack(fill='x')

        day_names = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min']
        for i, dname in enumerate(day_names):
            fg = '#dc2626' if i == 6 else ('#d97706' if i == 5 else '#334155')
            lbl = tk.Label(days_header, text=dname, width=4, font=('Segoe UI', 9, 'bold'), bg='#e2e8f0', fg=fg)
            lbl.grid(row=0, column=i, padx=3, pady=2)

        # Grid Tanggal
        self.grid_frame = tk.Frame(self, bg='#ffffff', padx=6, pady=6)
        self.grid_frame.pack(fill='both', expand=True)

        # Bottom Shortcut Buttons
        btm = tk.Frame(self, bg='#f1f5f9', padx=8, pady=8)
        btm.pack(fill='x')

        quick_style = {'font': ('Segoe UI', 8), 'padx': 4, 'pady': 2, 'cursor': 'hand2'}
        tk.Button(btm, text='Hari Ini', command=lambda: self._select_offset(0), **quick_style).pack(side='left', padx=2)
        tk.Button(btm, text='Besok', command=lambda: self._select_offset(1), **quick_style).pack(side='left', padx=2)
        tk.Button(btm, text='+3 Hr', command=lambda: self._select_offset(3), **quick_style).pack(side='left', padx=2)
        tk.Button(btm, text='+7 Hr', command=lambda: self._select_offset(7), **quick_style).pack(side='left', padx=2)
        tk.Button(btm, text='+14 Hr', command=lambda: self._select_offset(14), **quick_style).pack(side='left', padx=2)
        tk.Button(btm, text='Tutup', command=self.destroy, bg='#e2e8f0', **quick_style).pack(side='right', padx=2)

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
        for widget in self.grid_frame.winfo_children():
            widget.destroy()

        m_name = self.months_id[self.curr_month]
        self.lbl_month_year.config(text=f"{m_name} {self.curr_year}")

        cal = calendar.monthcalendar(self.curr_year, self.curr_month)
        today = datetime.date.today()

        for r, week in enumerate(cal):
            for c, day in enumerate(week):
                if day == 0:
                    lbl = tk.Label(self.grid_frame, text='', width=4, height=1, bg='#ffffff')
                    lbl.grid(row=r, column=c, padx=3, pady=2)
                else:
                    is_today = (day == today.day and self.curr_month == today.month and self.curr_year == today.year)
                    is_selected = (day == self.selected_day and hasattr(self, 'selected_day') and self.selected_day > 0)

                    if is_selected:
                        bg_col = '#0284c7'
                        fg_col = '#ffffff'
                        relief_style = 'solid'
                    elif is_today:
                        bg_col = '#e0f2fe'
                        fg_col = '#0369a1'
                        relief_style = 'groove'
                    else:
                        bg_col = '#f8fafc'
                        fg_col = '#dc2626' if c == 6 else ('#d97706' if c == 5 else '#1e293b')
                        relief_style = 'flat'

                    btn = tk.Button(
                        self.grid_frame,
                        text=str(day),
                        width=4,
                        relief=relief_style,
                        bg=bg_col,
                        fg=fg_col,
                        font=('Segoe UI', 9, 'bold' if (is_today or is_selected) else 'normal'),
                        activebackground='#0ea5e9',
                        activeforeground='#ffffff',
                        cursor='hand2',
                        command=lambda d=day: self._apply_date(d, self.curr_month, self.curr_year)
                    )
                    btn.grid(row=r, column=c, padx=3, pady=2)
