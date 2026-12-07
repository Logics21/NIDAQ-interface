
"""
DAQ_Calibrate.py — Channel View and Calibrate windows
=====================================================
Two windows, opened from the main app's Display Settings bar, or (Calibrate
only) run standalone.

ChannelViewWindow (eye button) — read-only. Every channel's live reading:
    input, custom, counter, output and digital (On/Off). Input rows show a ✔
    when the channel has an error offset. Nothing here changes the data or the
    rig, so it may stay open while recording.

CalibrateWindow (⌖ button) — everything that changes things:
    Input channels:  Ch | Name | Reading | Units | Error Value | Zero | Reset,
                     with Reset All and Save Calibration. Save applies every
                     offset live (even while the DAQ is running) and the window
                     stays open; closing with unsaved offsets asks first.
    Digital outputs: an On/Off toggle per Direction = output line, applied at
                     once. Live only while the main app is acquiring, and greyed
                     out while an app holds the digital bus.
"""

import sys
import os
import numpy as np
import pandas as pd

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QGridLayout, QHBoxLayout,
    QVBoxLayout, QLabel, QPushButton, QMessageBox, QFrame, QSizePolicy
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont

import nidaqmx
from nidaqmx.constants import TerminalConfiguration
from nidaqmx.stream_readers import AnalogMultiChannelReader


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _get_settings_path():
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, 'default_settings.xlsx')


def _clean_device_names(names):
    result = []
    unnamed = 0
    for name in names:
        if pd.isna(name) or str(name).strip() == "":
            result.append("unnamed" if unnamed == 0 else f"unnamed{unnamed}")
            unnamed += 1
        else:
            result.append(str(name))
    return result


def _shorten_channel(ch_str):
    """Convert NI-style digital channel names to a compact form.
    'port0/line0' -> 'P0.0',  'port1/line3' -> 'P1.3'.
    Anything not matching that pattern is returned as-is."""
    import re
    m = re.match('port([0-9]+)/line([0-9]+)', str(ch_str).strip(), re.IGNORECASE)
    if m:
        return f"P{m.group(1)}.{m.group(2)}"
    return str(ch_str)


def _read_settings():
    path = _get_settings_path()
    df = pd.read_excel(path, sheet_name='input_settings')
    if 'Selected Channel' in df.columns:
        df = df[df['Selected Channel'] == 1].reset_index(drop=True)
    for col, default in [('Error', 0.0), ('Mx', 1.0), ('b', 0.0)]:
        if col not in df.columns:
            df[col] = default
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(default).astype(float)
    df["Device Name"] = _clean_device_names(df["Device Name"].tolist())
    selected_daq = df['DAQ'].iloc[0] if len(df) > 0 else ''

    def _load_sheet(sheet, sel=True):
        try:
            s = pd.read_excel(path, sheet_name=sheet)
            if sel and 'Selected Channel' in s.columns:
                s = s[s['Selected Channel'] == 1].reset_index(drop=True)
            s["Device Name"] = _clean_device_names(s["Device Name"].tolist())
            return s
        except Exception:
            return pd.DataFrame(columns=['Channel', 'Device Name', 'Units', 'Selected Channel'])

    custom_df  = _load_sheet('custom_channel_settings')
    output_df  = _load_sheet('output_settings')
    digital_df = _load_sheet('digital_settings')
    if 'Units' not in output_df.columns:
        output_df['Units'] = 'V'

    # Edge counters: PFI rows with Edge Counter ticked. Shown in the scaled
    # unit when one is set, else the measurement's own (counts / Hz).
    counter_df = _load_sheet('counter_settings', sel=False)
    if 'Edge Counter' in counter_df.columns:
        counter_df = counter_df[pd.to_numeric(counter_df['Edge Counter'],
                                              errors='coerce').fillna(0) == 1]
        counter_df = counter_df.reset_index(drop=True)
    else:
        counter_df = counter_df.iloc[0:0]
    if len(counter_df):
        scaled = counter_df.get('Scaled Units', pd.Series([''] * len(counter_df)))
        raw = counter_df.get('Units', pd.Series([''] * len(counter_df)))
        counter_df['Units'] = [str(su).strip() if pd.notna(su) and str(su).strip()
                               else str(r) for su, r in zip(scaled, raw)]

    return df, selected_daq, custom_df, output_df, digital_df, counter_df


def _row_device(row, fallback):
    """Device/module a settings row lives on (its own 'DAQ'), else fallback."""
    try:
        v = row.get('DAQ') if hasattr(row, 'get') else row['DAQ']
        s = "" if v is None else str(v).strip()
        if s and s.lower() != 'nan':
            return s
    except Exception:
        pass
    return fallback


def _timing_group(device_name):
    """Timing domain of a device: its chassis for a cDAQ/cRIO module, else the
    device itself. Modules of one chassis share one AI timing engine and so must
    be read in a single task; independent devices each get their own task."""
    name = str(device_name).strip()
    if not name:
        return name
    try:
        dev = nidaqmx.system.Device(name)
        for attr in ("compact_daq_chassis_device", "compact_rio_chassis_device"):
            try:
                chassis = getattr(dev, attr, None)
                if chassis is not None and getattr(chassis, "name", ""):
                    return chassis.name
            except Exception:
                pass
    except Exception:
        pass
    return name


def _as_float(value, default):
    """float(value), or `default` for a blank or non-numeric cell."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return default if np.isnan(f) else f


def _read_live(settings_df, selected_daq, n_avg=200):
    """Quick burst read — returns a list of per-channel float means in
    settings_df row order.

    Channels are grouped by timing domain (chassis) so a single task never spans
    independent devices (which NI-DAQmx forbids); modules of one chassis are read
    together in one synchronized task. Each channel's physical string uses its
    own 'DAQ' (falling back to selected_daq for legacy single-device files)."""
    n_ch = len(settings_df)
    results = [0.0] * n_ch

    rows = list(settings_df.iterrows())
    groups = {}   # timing-group key -> list of global row positions
    for pos, (_, row) in enumerate(rows):
        key = _timing_group(_row_device(row, selected_daq))
        groups.setdefault(key, []).append(pos)

    for _key, positions in groups.items():
        with nidaqmx.Task() as task:
            for pos in positions:
                _, row = rows[pos]
                dev = _row_device(row, selected_daq)
                tc = getattr(TerminalConfiguration,
                             str(row['Terminal Configuration']).upper())
                task.ai_channels.add_ai_voltage_chan(
                    f"{dev}/{row['Channel']}",
                    min_val=float(row['Min']),
                    max_val=float(row['Max']),
                    terminal_config=tc)
            task.timing.cfg_samp_clk_timing(
                1000,
                sample_mode=nidaqmx.constants.AcquisitionType.FINITE,
                samps_per_chan=n_avg)
            buf = np.zeros((len(positions), n_avg), dtype=np.float64)
            AnalogMultiChannelReader(task.in_stream).read_many_sample(
                buf, number_of_samples_per_channel=n_avg, timeout=5.0)
        for k, pos in enumerate(positions):
            results[pos] = float(np.mean(buf[k]))
    return results


# ---------------------------------------------------------------------------
# Shared base
# ---------------------------------------------------------------------------

class _ChannelWindowBase(QMainWindow):
    """Grid, row helpers and live readings shared by the View and Calibrate
    windows. Readings are keyed (kind, idx) with kind one of 'input' |
    'custom' | 'counter' | 'output' | 'digital' and idx the row's index in the
    main app's frame of that kind, so the main app pushes the same calls to
    either window and a window ignores rows it does not show."""

    # Column stretches: Ch | Name | Reading | Units | extra columns...
    _BASE_STRETCH = (0, 3, 2, 1)

    def __init__(self, title, n_extra_cols, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._reading_labels = {}
        self._n_cols = 4 + n_extra_cols

        central = QWidget()
        self.setCentralWidget(central)
        self._outer = QVBoxLayout(central)
        self._outer.setSpacing(4)
        self._outer.setContentsMargins(8, 8, 8, 8)

        grid_widget = QWidget()
        self._grid = QGridLayout(grid_widget)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(3)
        for col in range(self._n_cols):
            stretch = self._BASE_STRETCH[col] if col < len(self._BASE_STRETCH) else 0
            self._grid.setColumnStretch(col, stretch)
        self._outer.addWidget(grid_widget)
        self._grid_row = 0

    # ---- widgets -------------------------------------------------------

    def _section_label(self, text):
        lbl = QLabel(text)
        # Neutral grey rather than the pale blue-grey it used to be, and the same
        # in every theme so the section bands read identically in Light and
        # Instrument. Text is near-black because #2c3e50 on this grey is only
        # about 3.8:1, which is under the 4.5:1 usually wanted for body text.
        lbl.setStyleSheet(
            "background:#c1c1c1; color:#101010; font-weight:bold; padding:2px 4px;"
        )
        lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        return lbl

    def _header_label(self, text):
        lbl = QLabel(f"<b>{text}</b>")
        lbl.setAlignment(Qt.AlignCenter)
        return lbl

    def _reading_label(self):
        lbl = QLabel("—")
        lbl.setFrameStyle(QFrame.Box)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setMinimumWidth(80)
        return lbl

    def _add_section(self, title, count, headers=None):
        """Section band plus a header row (`headers` by column, '' for none)."""
        self._grid.addWidget(self._section_label(f"{title}  ({count})"),
                             self._grid_row, 0, 1, self._n_cols)
        self._grid_row += 1
        headers = dict(headers or {})
        for col in range(self._n_cols):
            self._grid.addWidget(self._header_label(headers.get(col, '')),
                                 self._grid_row, col)
        self._grid_row += 1

    def _add_row(self, kind, i, ch_text, name, units, ch_tip=""):
        """Ch | Name | Reading | Units for one channel; returns its grid row."""
        g, r = self._grid, self._grid_row
        ch_lbl = QLabel(ch_text)
        ch_lbl.setAlignment(Qt.AlignCenter)
        ch_lbl.setStyleSheet("color:#555; font-family:monospace;")
        if ch_tip:
            ch_lbl.setToolTip(ch_tip)
        g.addWidget(ch_lbl, r, 0)
        g.addWidget(QLabel(name), r, 1)
        read_lbl = self._reading_label()
        g.addWidget(read_lbl, r, 2)
        self._reading_labels[(kind, i)] = read_lbl
        g.addWidget(QLabel(units), r, 3)
        self._grid_row += 1
        return r

    def _add_digital_row(self, i, row):
        """A digital line: short channel name (full name on hover), its
        direction in the Units column."""
        return self._add_row('digital', i, _shorten_channel(row.get('Channel', '')),
                             str(row['Device Name']), str(row.get('Direction', '')),
                             ch_tip=str(row.get('Channel', '')))

    # ---- live readings -------------------------------------------------

    def _on_digital_reading(self, idx, on):
        """Hook for a window that keeps per-line state; `on` is a bool."""

    def update_reading(self, kind, idx, value):
        """Called by the main app every frame (digital lines by its poll)."""
        lbl = self._reading_labels.get((kind, idx))
        if lbl is None:
            return
        is_nan = (value != value)   # fastest NaN check
        if kind == 'digital':
            if not is_nan:
                self._on_digital_reading(idx, value >= 0.5)
            if is_nan:
                lbl.setText("—")
                lbl.setStyleSheet("color: #888;")
            elif value >= 0.5:
                lbl.setText("On")
                lbl.setStyleSheet("color: #27ae60; font-weight: bold;")
            else:
                lbl.setText("Off")
                lbl.setStyleSheet("color: #888; font-weight: normal;")
        else:
            lbl.setStyleSheet("color: #d32f2f;" if lbl.property('estimated') else "")
            lbl.setText("—" if is_nan else f"{value:.4f}")


# ---------------------------------------------------------------------------
# ChannelViewWindow — read-only
# ---------------------------------------------------------------------------

class ChannelViewWindow(_ChannelWindowBase):
    """Live readings of every channel. Changes nothing, so it can stay open
    while recording. Input rows carry a ✔ when the channel has an error
    offset; set_errors() keeps that in step with the Calibrate window."""

    def __init__(self, settings_df, custom_df=None, output_df=None,
                 digital_df=None, counter_df=None, parent=None):
        super().__init__("Channels — View", n_extra_cols=1, parent=parent)
        empty = pd.DataFrame()
        self.settings_df = settings_df.copy()
        self.custom_df   = custom_df  if custom_df  is not None else empty
        self.output_df   = output_df  if output_df  is not None else empty
        self.digital_df  = digital_df if digital_df is not None else empty
        # Edge counters; an optional 'Estimated Tip' column marks one that is
        # not read per sample (shown in red, with the tip on hover).
        self.counter_df  = counter_df if counter_df is not None else empty
        self._cal_marks = {}   # input idx -> QLabel "✔"

        if len(self.settings_df):
            self._add_section("Input Channels", len(self.settings_df))
            for i, r in self.settings_df.iterrows():
                grid_row = self._add_row('input', i, str(r.get('Channel', '')),
                                         str(r['Device Name']), str(r.get('Units', '')))
                mark = QLabel()
                mark.setAlignment(Qt.AlignCenter)
                mark.setStyleSheet("color:#27ae60; font-weight:bold; font-size:14px;")
                self._grid.addWidget(mark, grid_row, 4)
                self._cal_marks[i] = mark
            self.set_errors({i: float(e) for i, e in self.settings_df['Error'].items()})

        for kind, title, df in (('custom',  "Custom Channels",  self.custom_df),
                                ('counter', "Counter Channels", self.counter_df),
                                ('output',  "Output Channels",  self.output_df)):
            if not len(df):
                continue
            self._add_section(title, len(df))
            for i, r in df.iterrows():
                self._add_row(kind, i, str(r.get('Channel', r.get('First Channel', ''))),
                              str(r['Device Name']), str(r.get('Units', 'V')))
                tip = r.get('Estimated Tip', '') if kind == 'counter' else ''
                if isinstance(tip, str) and tip:
                    # Read once per frame, not per sample: marked like the
                    # main window's plot lists.
                    lbl = self._reading_labels[(kind, i)]
                    lbl.setProperty('estimated', True)
                    lbl.setToolTip(tip)

        if len(self.digital_df):
            self._add_section("Digital Channels", len(self.digital_df))
            for i, r in self.digital_df.iterrows():
                self._add_digital_row(i, r)

        self.adjustSize()

    def set_errors(self, errors):
        """{input idx: error offset}; a non-zero offset shows the ✔."""
        for idx, err in errors.items():
            mark = self._cal_marks.get(idx)
            if mark is None:
                continue
            calibrated = float(err) != 0.0
            mark.setText("✔" if calibrated else "")
            mark.setToolTip(f"Calibrated (error offset {float(err):.6f})"
                            if calibrated else "")


# ---------------------------------------------------------------------------
# CalibrateWindow — input offsets and digital outputs
# ---------------------------------------------------------------------------

class CalibrateWindow(_ChannelWindowBase):
    """Everything that changes the rig or the data: the error offset of each
    input channel (Zero / Reset, applied by Save Calibration) and an On/Off
    toggle for each digital output line (applied at once).

    Offsets are pending until Save Calibration, which applies them live — even
    while the DAQ is running — and leaves the window open. Closing with pending
    offsets asks before discarding them.
    """

    calibration_saved = pyqtSignal(dict)   # {input idx: error offset}
    closed = pyqtSignal()

    def __init__(self, settings_df, selected_daq, main_app=None,
                 digital_df=None, parent=None):
        super().__init__("Channels — Calibrate / Digital Outputs",
                         n_extra_cols=3, parent=parent)
        self.settings_df  = settings_df.copy()
        self.selected_daq = selected_daq
        self.main_app     = main_app
        dig = digital_df if digital_df is not None else pd.DataFrame()
        # Only output lines can be switched; their original index is kept so
        # the main app's update_reading('digital', i, …) lands on the right row.
        if len(dig) and 'Direction' in dig.columns:
            is_out = dig['Direction'].astype(str).str.strip().str.lower() == 'output'
            self.digital_df = dig[is_out]
        else:
            self.digital_df = dig.iloc[0:0]

        self.No_input = len(self.settings_df)
        self._saved_errors = {i: float(self.settings_df.loc[i, 'Error'])
                              for i in self.settings_df.index}
        self._errors = dict(self._saved_errors)
        self._error_labels = {}

        # Digital-output toggles: idx -> QPushButton, plus the state we believe
        # each line is in. State is refreshed from the live reading pushed in by
        # the main app, so an external writer (an app) can't leave the button
        # lying about the line.
        self._do_buttons = {}
        self._do_states  = {}
        self._do_allowed = False
        self._do_tooltip = "Start the DAQ to switch digital outputs"

        if self.No_input:
            self._add_section("Input Channels", self.No_input, {4: "Error Value"})
            for i, r in self.settings_df.iterrows():
                self._build_input_row(i, r)

        if len(self.digital_df):
            self._add_section("Digital Outputs", len(self.digital_df))
            for i, r in self.digital_df.iterrows():
                self._build_digital_output_row(i, r)

        self._build_buttons()
        self.adjustSize()

    # ---- build ---------------------------------------------------------

    def _build_input_row(self, i, row):
        g = self._grid
        r = self._add_row('input', i, str(row.get('Channel', '')),
                          str(row['Device Name']), str(row.get('Units', '')))
        err_lbl = QLabel(f"{self._errors[i]:.6f}")
        err_lbl.setFrameStyle(QFrame.Box)
        err_lbl.setAlignment(Qt.AlignCenter)
        err_lbl.setMinimumWidth(100)
        g.addWidget(err_lbl, r, 4)
        self._error_labels[i] = err_lbl

        zero_btn = QPushButton("Zero")
        zero_btn.clicked.connect(lambda _, idx=i: self._do_zero(idx))
        g.addWidget(zero_btn, r, 5)

        reset_btn = QPushButton("Reset")
        reset_btn.clicked.connect(lambda _, idx=i: self._do_reset(idx))
        g.addWidget(reset_btn, r, 6)

    def _build_digital_output_row(self, i, row):
        r = self._add_digital_row(i, row)
        btn = QPushButton(self._do_glyph())
        btn.setCheckable(True)
        btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        btn.clicked.connect(lambda _, idx=i: self._toggle_digital_output(idx))
        # Left-aligned so shrinking the box doesn't leave it floating in the
        # middle of a wide cell.
        self._grid.addWidget(btn, r, 4, Qt.AlignLeft | Qt.AlignVCenter)
        self._do_buttons[i] = btn
        self._do_states[i]  = False
        self._refresh_do_button(i)

    def _build_buttons(self):
        """Reset All and Save Calibration — only when there are inputs."""
        if not self.No_input:
            self._save_btn = None
            return
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        reset_all = QPushButton("Reset All")
        reset_all.setMinimumWidth(120)
        reset_all.setFixedHeight(34)
        reset_all.clicked.connect(self._do_reset_all)
        btn_row.addWidget(reset_all)
        self._save_btn = QPushButton("Save Calibration")
        self._save_btn.setMinimumWidth(160)
        self._save_btn.setFixedHeight(34)
        self._save_btn.clicked.connect(self._save_all_calibrations)
        btn_row.addWidget(self._save_btn)
        btn_row.addStretch()
        self._outer.addLayout(btn_row)

    # ---- digital output toggles ---------------------------------------

    # Bottom padding lifts the glyph: Qt centres the font's ascent/descent box,
    # not the visible ink, and the power symbol has no descender. Change the 2px
    # if it looks off-centre in your font.
    _DO_CSS = ("margin:0px; border:1px solid #999; border-radius:3px; "
               "background:transparent; font-weight:bold; padding:0px 0px 2px 0px;")
    _DO_ON_COLOR  = "#27ae60"   # green  = line high
    _DO_OFF_COLOR = "#c0392b"   # red    = line low
    _DO_OFF_GRAY  = "#9a9a9a"   # grey   = not switchable right now
    _do_glyph_cache = None

    @classmethod
    def _do_glyph(cls):
        """The power symbol, or the best substitute the installed fonts have.

        U+23FB is the IEC power glyph but it is missing from some Windows font
        stacks, where it renders as a tofu box. Checking with the actual font
        avoids that, rather than assuming.
        """
        if cls._do_glyph_cache is None:
            from PyQt5.QtGui import QFontMetrics
            fm = QFontMetrics(QApplication.font())
            cls._do_glyph_cache = "\u25cf"          # ● filled circle fallback
            for ch in ("\u23fb", "\u23fc", "\u2b58"):   # ⏻  ⏼  ⭘
                try:
                    if fm.inFont(ch):
                        cls._do_glyph_cache = ch
                        break
                except Exception:
                    pass
        return cls._do_glyph_cache

    def _size_do_buttons(self):
        """Fit each toggle inside its own row, measured after layout.

        Sized against the Reading field actually next to it rather than a probe
        widget: the laid-out height is what decides the row, and it differs from
        a fresh widget's sizeHint under some styles. One pixel under that height
        guarantees the button can never be the tallest thing in the row.
        """
        for idx, btn in self._do_buttons.items():
            ref = self._reading_labels.get(('digital', idx))
            h = ref.height() if ref is not None and ref.height() > 0 else 20
            side = max(12, h - 1)
            f = btn.font()
            f.setPixelSize(max(8, side - 7))   # glyph sits inside the box
            btn.setFont(f)
            btn.setFixedSize(side, side)
            self._refresh_do_button(idx)

    def _refresh_do_button(self, idx):
        """Colour, tooltip and enabled state from the line state + permission."""
        btn = self._do_buttons.get(idx)
        if btn is None:
            return
        on = bool(self._do_states.get(idx))
        btn.blockSignals(True)
        btn.setChecked(on)
        btn.blockSignals(False)
        btn.setEnabled(self._do_allowed)
        if not self._do_allowed:
            color, tip = self._DO_OFF_GRAY, self._do_tooltip
        else:
            color = self._DO_ON_COLOR if on else self._DO_OFF_COLOR
            tip = "On — click to switch off" if on else "Off — click to switch on"
        # setStyleSheet replaces the whole sheet, so the metrics have to be
        # re-stated with the colour.
        btn.setStyleSheet(f"{self._DO_CSS} color:{color};")
        btn.setToolTip(tip)

    def _on_digital_reading(self, idx, on):
        # An output line can also be driven by an app, so trust the reading
        # over what this window last set.
        if idx in self._do_buttons and on != bool(self._do_states.get(idx)):
            self._do_states[idx] = on
            self._refresh_do_button(idx)

    def set_digital_output_allowed(self, allowed: bool, tooltip: str = ""):
        """Called by the main app to gate the digital-output toggles.

        The toggles are live only while the DAQ is acquiring and no app that
        drives the digital bus is open, because a second writer on the same
        line either fails with a reserved-resource error or fights the app
        that owns it.
        """
        self._do_allowed = bool(allowed)
        self._do_tooltip = tooltip or "Start the DAQ to switch digital outputs"
        for idx in self._do_buttons:
            self._refresh_do_button(idx)

    def _toggle_digital_output(self, idx):
        """Drive the line to the opposite of its current state."""
        if not self._do_allowed:
            return
        try:
            row = self.digital_df.loc[idx]
        except Exception:
            return
        target = not bool(self._do_states.get(idx))
        if self._write_digital_output(row, target):
            self._do_states[idx] = target
        self._refresh_do_button(idx)

    def _write_digital_output(self, row, state: bool) -> bool:
        """Write one DO line with a short-lived task — the same pattern the main
        app uses to poll DI lines, so nothing here holds a line open between
        clicks. Returns True on success."""
        ch = str(row.get('Channel', '')).strip()
        if not ch:
            return False
        dev = _row_device(row, self.selected_daq)
        try:
            with nidaqmx.Task() as t:
                t.do_channels.add_do_chan(f"{dev}/{ch}")
                t.write(bool(state))
        except Exception as e:
            QMessageBox.warning(self, "Digital Output Error",
                                f"Could not write {dev}/{ch}:\n{e}")
            return False

        # Keep the main app's cached state (and therefore every window's reading
        # label) in step, and let it remember the line so Stop can clear it.
        app = self.main_app
        if app is not None:
            for meth, args in (('notify_digital_state', (ch, bool(state))),
                               ('register_manual_do',   (ch, bool(state)))):
                fn = getattr(app, meth, None)
                if fn is not None:
                    try:
                        fn(*args)
                    except Exception:
                        pass
        return True

    def all_digital_outputs_off(self, write: bool = True):
        """Drive every output line low and reset the toggles.

        Called by the main app on Stop. `write=False` only resyncs the buttons,
        for when the caller has already cleared the lines itself.
        """
        for idx, row in self.digital_df.iterrows():
            if write and self._do_states.get(idx):
                self._write_digital_output(row, False)
            self._do_states[idx] = False
            self._refresh_do_button(idx)

    # ---- show / close --------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self._size_do_buttons()
        # Ask the main app to (re)apply gating now that this window is visible.
        # Its notifier ignores an invisible window, so anything it sent while the
        # window was still hidden never landed.
        app = self.main_app
        notify = getattr(app, '_notify_cal_window_app_state', None) if app else None
        if notify is not None:
            try:
                notify()
            except Exception:
                pass

    def has_unsaved_changes(self):
        return self._errors != self._saved_errors

    def confirm_discard(self):
        """True when it is fine to close: nothing pending, or the user chose to
        discard it (the pending offsets are then dropped, so a later close does
        not ask again). False when they cancelled."""
        if not self.has_unsaved_changes():
            return True
        reply = QMessageBox.question(
            self, "Unsaved Calibration",
            "Some error offsets have changed but have not been saved.\n\n"
            "Discard these changes?",
            QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Cancel)
        if reply != QMessageBox.Discard:
            return False
        for idx, err in self._saved_errors.items():
            self._set_error(idx, err)
        return True

    def closeEvent(self, event):
        if not self.confirm_discard():
            event.ignore()
            return
        super().closeEvent(event)
        self.closed.emit()

    # ---- calibration actions ------------------------------------------

    def _set_error(self, idx, value):
        self._errors[idx] = float(value)
        self._error_labels[idx].setText(f"{float(value):.6f}")

    def _do_zero(self, idx):
        """Set the offset so this channel reads 0 now.

        Measured without any offset, so zeroing a channel that already has
        one replaces it rather than stacking on it (no Reset needed first).
        """
        val = self._get_uncorrected_reading(idx)
        if val is not None:
            self._set_error(idx, val)

    def _do_reset(self, idx):
        self._set_error(idx, 0.0)

    def _do_reset_all(self):
        """Reset every input channel's error offset to zero."""
        for idx in self._error_labels:
            self._do_reset(idx)

    def _applied_error(self, idx):
        """The offset the running acquisition is subtracting from channel idx
        (b - bias, from the main app's live calibration arrays)."""
        app = self.main_app
        try:
            b = float(self.settings_df.loc[idx, 'b'])
            return b - float(app.calib_bias[list(self.settings_df.index).index(idx)])
        except Exception:
            return float(self._saved_errors.get(idx, 0.0))

    def _get_uncorrected_reading(self, idx):
        """Channel idx in engineering units (Mx·V + b) with no error offset.

        While acquiring: the mean of the last 100 live samples, which already
        have the applied offset taken off, plus that offset back. While
        stopped: a short raw voltage read scaled by the channel's Mx and b.
        """
        app = self.main_app
        if app is not None and getattr(app, 'continue_running', False) \
                and getattr(app, 'total_written', 0) > 0:
            n_avg = min(100, app.total_written)
            return float(np.mean(app.rb_tail(idx, n_avg))) + self._applied_error(idx)
        try:
            volts = _read_live(self.settings_df, self.selected_daq, n_avg=200)
        except Exception as e:
            QMessageBox.warning(self, "DAQ Error", str(e))
            return None
        pos = list(self.settings_df.index).index(idx)
        row = self.settings_df.loc[idx]
        mx = _as_float(row.get('Mx', 1.0), 1.0)
        b = _as_float(row.get('b', 0.0), 0.0)
        return float(volts[pos]) * mx + b

    def _save_all_calibrations(self):
        """Apply every pending error offset immediately; the window stays open."""
        app = self.main_app

        # Push into main-app globals so the live run uses the new offsets
        if app is not None:
            try:
                import __main__ as _m
                for idx, err in self._errors.items():
                    _m.default_settings.loc[idx, 'Error'] = err
                    _m.plot_options.loc[idx, 'Error']      = err
            except Exception:
                pass
            # Rebuild numpy calibration arrays (hot-path in run_task)
            if hasattr(app, 'calib_bias') and hasattr(app, 'calib_mx'):
                try:
                    import __main__ as _m
                    mx   = _m.default_settings['Mx'].to_numpy(dtype='float32')
                    b    = _m.default_settings['b'].to_numpy(dtype='float32')
                    err  = _m.default_settings['Error'].to_numpy(dtype='float32')
                    app.calib_mx   = mx
                    app.calib_bias = b - err
                except Exception:
                    pass

        self._saved_errors = dict(self._errors)
        self.calibration_saved.emit(dict(self._saved_errors))

    def set_calibrate_allowed(self, allowed: bool, tooltip: str = ""):
        """Called by the main app to gate Save Calibration while an app that blocks it is open."""
        if self._save_btn is None:
            return
        self._save_btn.setEnabled(bool(allowed))
        self._save_btn.setToolTip(tooltip)


# ---------------------------------------------------------------------------
# Standalone entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    try:
        (settings_df, selected_daq, _custom_df, _output_df, digital_df,
         _counter_df) = _read_settings()
    except FileNotFoundError:
        QMessageBox.critical(None, "Settings Not Found",
                             "default_settings.xlsx not found.\n"
                             "Run the main application first.")
        sys.exit(1)
    except Exception as e:
        QMessageBox.critical(None, "Settings Error", str(e))
        sys.exit(1)

    try:
        daqList = nidaqmx.system.System().devices.device_names
    except Exception:
        daqList = []

    if not daqList:
        QMessageBox.warning(None, "No DAQ", "No NI-DAQ device detected.")
    else:
        # Check every device referenced by the input channels, not just the first.
        referenced = set()
        try:
            if 'DAQ' in settings_df.columns:
                for v in settings_df['DAQ'].tolist():
                    s = "" if v is None else str(v).strip()
                    if s and s.lower() != 'nan':
                        referenced.add(s)
        except Exception:
            pass
        if not referenced:
            referenced = {selected_daq}
        missing = sorted(d for d in referenced if d not in daqList)
        if missing:
            QMessageBox.warning(None, "DAQ Mismatch",
                                "Settings reference device(s) that are not connected:\n"
                                f"    {', '.join(missing)}\n\n"
                                f"Connected: {', '.join(daqList)}.")

    # Standalone there is no live acquisition, so only the Calibrate window is
    # useful: Zero reads the channels itself. Digital outputs stay greyed out.
    window = CalibrateWindow(settings_df, selected_daq,
                             main_app=None,
                             digital_df=digital_df)
    window.show()
    sys.exit(app.exec_())
