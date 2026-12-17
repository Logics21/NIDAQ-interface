
import sys
import math
import threading
import warnings
import numpy as np

from PyQt5.QtWidgets import QApplication
if __name__ == "__main__":
   _standalone_app = QApplication.instance() or QApplication(sys.argv)

import nidaqmx
from nidaqmx.stream_writers import AnalogSingleChannelWriter, AnalogMultiChannelWriter
import nidaqmx.constants as ni

# DAQ_Settings owns the channel-type tables, so the per-type nidaqmx call is
# looked up there instead of assuming every AO channel is a voltage output.
from DAQ_Settings import (add_ao_channel, channel_unit, row_channel_type,
                          timing_group)


# Software-timed fallback: update rate, and how many updates one cycle needs to
# still resemble the requested shape. A QTimer cannot hold better than a few
# hundred Hz on a desktop OS, so anything faster than SW_RATE / SW_MIN_PTS is
# not the waveform the user asked for.
SW_RATE    = 200
SW_MIN_PTS = 10


def _pts(n):
    """Samples per cycle for display: 2048 -> '2,048', 3.91 -> '3.91'."""
    return f"{n:,.0f}" if n >= 100 else f"{n:.3g}"


def _rate(sr):
    """A sample rate for display: 1000000 -> '1,000,000', 1024.5 -> '1024.5'."""
    return f"{sr:,.0f}" if float(sr).is_integer() else f"{sr:g}"


class _HwTimingUnavailable(Exception):
    """Hardware-timed AO could not be started, so the software path should try.

    Raised only for a driver refusal (DaqError). ao_samp_clk_supported says the
    card HAS a sample clock, not that the clock is free: on a cDAQ chassis one
    AO timing engine is shared by every module, so another app holding it makes
    the build fail even though the capability query passed.
    """
try:
    from nidaqmx.errors import DaqError, DaqWarning
except ImportError:      # older nidaqmx layouts
    DaqWarning = Warning

    class DaqError(Exception):
        """Placeholder that nothing raises.

        Deliberately not `Exception`: DaqError gates the fall back from
        hardware- to software-timed output, and aliasing it to Exception would
        make every bug in the build path look like a driver refusal and get
        silently retried on the slow path.
        """

from PyQt5.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit,
                            QPushButton, QComboBox, QRadioButton, QButtonGroup, QWidget,
                            QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
                            QDialogButtonBox, QMessageBox, QCheckBox, QSlider,
                            QSizePolicy, QStyledItemDelegate, QStyle,
                            QStyleOptionViewItem)
from PyQt5.QtCore import QTimer, pyqtSignal, Qt, QSize
from PyQt5.QtGui import QColor, QFontMetrics, QPalette


# Waveform dropdown: items loaded from the settings file carry this role, and
# _WaveformItemDelegate draws a coloured note after their name.
_FROM_SETTINGS_ROLE = Qt.UserRole + 1
_FROM_SETTINGS_TEXT = "(from settings file)"
_FROM_SETTINGS_COLOR = "#1e8449"    # green


class _WaveformItemDelegate(QStyledItemDelegate):
    """Draws the item as usual, then a coloured "(from settings file)" note
    after the name of functions loaded from Settings. The note is painted
    only; the item's text stays the bare name, which is what the code looks
    functions up by."""

    _GAP = 8

    @staticmethod
    def _font(option):
        """The font the popup list actually draws in. On Windows/Fusion the
        combo applies the menu font to its list, which can differ from the
        font carried in the item's style option."""
        return option.widget.font() if option.widget is not None else option.font

    def _note_font(self, option):
        f = self._font(option)
        f.setItalic(True)
        return f

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if not index.data(_FROM_SETTINGS_ROLE):
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else None
        if style is None:
            return
        text_rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, opt.widget)
        name_w = QFontMetrics(self._font(opt)).horizontalAdvance(opt.text)
        painter.save()
        painter.setFont(self._note_font(opt))
        selected = bool(opt.state & QStyle.State_Selected)
        painter.setPen(opt.palette.highlightedText().color() if selected
                       else QColor(_FROM_SETTINGS_COLOR))
        r = text_rect.adjusted(name_w + self._GAP, 0, 0, 0)
        painter.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, _FROM_SETTINGS_TEXT)
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        if index.data(_FROM_SETTINGS_ROLE):
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            name_w = QFontMetrics(self._font(opt)).horizontalAdvance(opt.text)
            note_w = QFontMetrics(self._note_font(opt)).horizontalAdvance(_FROM_SETTINGS_TEXT)
            size = QSize(max(size.width(), name_w + 12) + 2 * self._GAP + note_w,
                         size.height())
        return size


def _fg_settings_path():
    """Resolve the working default_settings.xlsx path (same logic as the apps)."""
    import os
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    elif '__file__' in globals():
        base = os.path.dirname(os.path.abspath(__file__))
    else:
        base = os.getcwd()
    return os.path.join(base, 'default_settings.xlsx')


def _fg_math_ns():
    """numpy-backed namespace for evaluating FG math expressions in t and f."""
    return {
        'pi': np.pi, 'e': np.e, 'tau': 2 * np.pi,
        'sin': np.sin, 'cos': np.cos, 'tan': np.tan,
        'asin': np.arcsin, 'acos': np.arccos, 'atan': np.arctan, 'atan2': np.arctan2,
        'sinh': np.sinh, 'cosh': np.cosh, 'tanh': np.tanh,
        'exp': np.exp, 'log': np.log, 'log10': np.log10, 'log2': np.log2,
        'sqrt': np.sqrt, 'abs': np.abs, 'fabs': np.abs,
        'floor': np.floor, 'ceil': np.ceil, 'pow': np.power, 'power': np.power,
        'sign': np.sign, 'clip': np.clip, 'mod': np.mod,
    }


def _fg_parse_points(text):
    """Parse 'x:y, x:y, …' into a list of (x, y) floats, or None if invalid."""
    text = (text or '').strip()
    if not text:
        return None
    import re
    pts = []
    for p in [s for s in re.split(r'[;,]', text) if s.strip()]:
        if ':' not in p:
            return None
        a, b = p.split(':', 1)
        try:
            pts.append((float(a), float(b)))
        except ValueError:
            return None
    return pts if len(pts) >= 2 else None


# ---------------------------------------------------------------------------
# Per-channel settings  (UI values only — no task handles here)
# ---------------------------------------------------------------------------

class _ChannelState:
   """Stores the waveform settings for one AO channel. Task handles live on
   the dialog, not here."""

   def __init__(self):
       self.waveform_type   = "Sine"
       self.amplitude       = "2.5"
       self.dc_offset       = "2.5"
       self.duty_cycle      = "50"
       self.frequency       = "0.5"
       self.multiplier      = 1        # 1 | 10 | 100 | 1000
       self.custom_points   = None     # list[(x, y)] for the "Custom" waveform
       self.custom_x_unit   = "cycle"   # cycle | % | degree | time  (X axis unit)
       # Frequency-sweep (chirp) mode — applies to Sine/Square/Triangular/Sawtooth
       self.sweep_enabled   = False
       self.sweep_log       = False     # False = linear, True = logarithmic
       self.sweep_f1        = "1"       # start frequency (Hz)
       self.sweep_f2        = "100"     # end frequency (Hz)
       self.sweep_time      = "1.0"     # seconds for one F1→F2 pass
       self.sweep_mode      = "Repeat"  # Repeat | Up-Down | Once
       # "Once" only: the F1->F2 pass has played, so this channel now holds a
       # steady F2. Cleared whenever the user starts the channel.
       self.sweep_holding   = False
       self.is_running      = False    # True while this channel is active


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------

class FunctionGeneratorDialog(QDialog):
   """Multi-channel function generator.

   NI-DAQmx constraint: all AO channels on the same device must share a
   single hardware-timed task.  The dialog therefore manages ONE shared task
   that is rebuilt whenever the set of active channels changes (start /
   stop individual channels or use Start All / Stop All).

   For software-timed (on-demand) devices the same rule holds: a single
   task is used for all active channels, stepped by one QTimer.

   Signals
   -------
   generation_started  emitted when the first channel goes active
   generation_stopped  emitted when the last channel stops
   """

   # Sweep behaviour modes. The "(stop)" variants generate a single pass from
   # a FINITE task and then stop themselves; the others regenerate until Stop
   # is pressed. Plain "Once" sweeps then holds at F2 until Stop: after the
   # pass, _arm_once_hold switches the channel to a steady F2 buffer.
   _SWEEP_MODES      = ("Repeat", "Up-Down", "Once", "Up-Down (stop)", "Once (stop)")
   _SWEEP_STOP_MODES = ("Up-Down (stop)", "Once (stop)")

   generation_started = pyqtSignal()
   generation_stopped = pyqtSignal()
   # Fired from the DAQmx done-event callback, which runs on a driver thread.
   # Qt objects must not be touched there, so the burst teardown is marshalled
   # onto the UI thread through this signal rather than done in the callback.
   burst_finished     = pyqtSignal()

   def __init__(self, selected_daq, default_settings_output, sample_rate,
                ao_sample_rate=None, parent=None, main_window=None):
       super().__init__(parent)
       # Told what every AO channel is driven with (set_output_value /
       # set_output_waveform / release_output), so a channel without readback
       # can be estimated per sample. None when running standalone.
       self._main_window            = main_window
       self.selected_daq            = selected_daq
       self.default_settings_output = default_settings_output
       self.sample_rate             = sample_rate
       self._ao_sample_rate         = ao_sample_rate

       self.setWindowTitle("Function Generator")
       # Title bar: Minimize and ✕ only. Minimize so the window can be put
       # away while channels keep generating (✕ is refused then, see
       # closeEvent); no "?", which does nothing here; no Maximize, since the
       # window has a fixed size.
       self.setWindowFlags(Qt.Window | Qt.WindowTitleHint
                           | Qt.WindowSystemMenuHint
                           | Qt.WindowMinimizeButtonHint
                           | Qt.WindowCloseButtonHint)

       n = max(1, len(default_settings_output))
       self._ch_states: list[_ChannelState] = [_ChannelState() for _ in range(n)]
       self._current_ch = 0
       self._custom_funcs = {}     # name -> {"kind": "waveform"/"math", ...}

       # ---- shared task state ----
       # AO channels may live on different devices/modules, and a single
       # NI-DAQmx AO task cannot span multiple devices, so we build one task
       # per device. _ao_groups holds them; each entry is a dict:
       #   {task, writer, start, count, single, daq}
       # where start/count index into the flat _active_indices / *_waveforms
       # lists (which are ordered by device group).
       self._ao_groups    = []
       self._ao_task      = None   # legacy alias (first group's task or None)
       self._ao_writer    = None   # legacy alias
       self._sw_mode      = False  # True when using software-timed (on-demand) path
       self._sw_timer     = None   # QTimer for software-timed writes
       self._sw_waveforms = []     # list of 1-D arrays, one per active channel
       self._sw_idx       = 0
       self._sw_pass_len  = 0      # samples in one run-once pass (sw path)
       self._active_indices: list[int] = []  # channel indices currently in the task

       self._ct_locked = False   # True while Custom Triggers owns generation

       # ---- burst (run-once) state ----
       # When armed, generation plays the buffer exactly once and stops itself
       # instead of regenerating. The flag is captured at start; toggling the
       # checkbox mid-run must not change what the running task does.
       self._burst_armed   = False
       self._burst_active  = False
       self._burst_done_at = 0.0
       # Devices each get their own task, so a burst spanning two DAQs has two
       # done events. Tearing down on the FIRST would stop the other device
       # mid-generation, so completions are counted and the teardown waits for
       # all of them. The counter is touched from DAQmx driver threads.
       self._burst_lock    = threading.Lock()
       self._burst_pending = 0

       # ---- DC slider state ----
       # The slider is just a nicer way to type into the DC entry; the level is
       # baked into the AO buffer when generation starts, so the slider is
       # disabled while the channel is running.
       # Slider counts per engineering unit. Recomputed per channel by
       # _update_dc_slider_range: a fixed counts-per-volt figure gives a 4-20 mA
       # channel a 20-count slider, so the scale follows the channel's span
       # instead (_DC_SLIDER_COUNTS steps across it, whatever the unit).
       self._dc_slider_scale = 1000.0
       self._dc_sync_guard   = False    # blocks slider <-> entry feedback loops

       self._setup_ui()
       self._load_channel_to_ui(0)

   # ------------------------------------------------------------------
   # UI
   # ------------------------------------------------------------------

   def _setup_ui(self):
       n_ch = len(self._ch_states)
       self.setFixedWidth(560)   # height is fitted to the content below

       layout = QGridLayout(self)
       layout.setVerticalSpacing(4)

       # Row 0 — AO channel selector (multi-channel only)
       if n_ch > 1:
           ch_group = QGroupBox()   # border preserved; no title text
           ch_group_layout = QHBoxLayout(ch_group)
           ch_group_layout.setContentsMargins(4, 0, 4, 0)
           # Natural height only: don't take a share of the dialog's spare
           # vertical space.
           ch_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
           ch_group_layout.setSpacing(12)

           self._ch_radio_group = QButtonGroup(self)
           self._ch_radios: list[QRadioButton] = []

           ch_label = QLabel("Channel:")
           ch_font = ch_label.font()
           ch_font.setBold(True)
           ch_label.setFont(ch_font)
           ch_group_layout.addWidget(ch_label)
           ch_group_layout.addStretch()

           for i in range(n_ch):
               rb = QRadioButton(self._ch_display_name(i))
               rb.setChecked(i == 0)
               self._ch_radio_group.addButton(rb, i)
               ch_group_layout.addWidget(rb)
               self._ch_radios.append(rb)

           self._ch_radio_group.buttonClicked[int].connect(self._on_channel_selected)

           # Wrapped so a bottom margin can separate it from the function row.
           ch_wrap = QWidget()
           ch_wrap_layout = QVBoxLayout(ch_wrap)
           ch_wrap_layout.setContentsMargins(0, 0, 0, 8)
           ch_wrap_layout.addWidget(ch_group)
           layout.addWidget(ch_wrap, 0, 0, 1, 5)

           self.start_all_button = None
       else:
           self._ch_radio_group = None
           self._ch_radios = []
           self.start_all_button = None

       # Rows 1-2 — waveform + amplitude + DC + duty cycle
       r = 1
       layout.addWidget(QLabel("Select Function:"), r, 0, Qt.AlignBottom)
       self.waveform_type_var = QComboBox()
       self._BASE_WAVEFORMS = ["Sine", "Square", "Triangular", "Sawtooth", "DC", "Custom"]
       self._custom_funcs = self._load_custom_functions()
       self.waveform_type_var.setItemDelegate(_WaveformItemDelegate(self.waveform_type_var))
       self._fill_waveform_combo()
       layout.addWidget(self.waveform_type_var, r + 1, 0)

       self._amplitude_label = QLabel(f"Amplitude\n({self._chan_unit()})")
       layout.addWidget(self._amplitude_label, r, 1)
       self.amplitude_entry = QLineEdit("2.5")
       layout.addWidget(self.amplitude_entry, r + 1, 1)

       # "Edit Points…" button shares the amplitude cell; shown only for Custom
       # (where amplitude is meaningless — the points are absolute volts).
       self.edit_points_btn = QPushButton("Edit Points…")
       self.edit_points_btn.clicked.connect(self._open_custom_editor)
       self.edit_points_btn.setVisible(False)
       layout.addWidget(self.edit_points_btn, r + 1, 1)

       self._dc_offset_label = QLabel(f"DC Offset\n({self._chan_unit()})")
       layout.addWidget(self._dc_offset_label, r, 2)
       self.dc_offset_entry = QLineEdit("2.5")
       layout.addWidget(self.dc_offset_entry, r + 1, 2)

       self.duty_cycle_label = QLabel("Duty Cycle\n(%)")
       layout.addWidget(self.duty_cycle_label, r, 3)
       self.duty_cycle_entry = QLineEdit("50")
       layout.addWidget(self.duty_cycle_entry, r + 1, 3)
       # Narrow value columns; the function combo takes the spare width.
       for entry in (self.amplitude_entry, self.dc_offset_entry,
                     self.duty_cycle_entry):
           entry.setMaximumWidth(80)
       layout.setColumnStretch(0, 1)

       # Rows 3-4 — frequency + multiplier (normal) OR sweep controls.
       # Wrapped in a fixed-height container so hiding them doesn't collapse
       # the grid row and shift the waveform/button rows.
       freq_outer = QWidget()
       freq_vbox  = QVBoxLayout(freq_outer)
       # Top margin: a gap between the function row and these headers.
       freq_vbox.setContentsMargins(0, 14, 0, 0)
       freq_vbox.setSpacing(2)

       # Sweep enable checkbox — sits in the function row, after Duty Cycle.
       # Header label on the label row, checkbox on the input row, like the
       # other columns. Clicking the label toggles the checkbox too.
       self.sweep_checkbox = QCheckBox()
       self.sweep_checkbox.toggled.connect(self._on_sweep_toggled)
       self._sweep_label = QLabel("Sweep mode\n(F1 → F2)")
       self._sweep_label.mousePressEvent = (
           lambda e: self.sweep_checkbox.toggle()
           if e.button() == Qt.LeftButton and self.sweep_checkbox.isEnabled()
           else None)
       layout.addWidget(self._sweep_label, r, 4)
       layout.addWidget(self.sweep_checkbox, r + 1, 4)

       # ---- Normal frequency + multiplier (shown when sweep is OFF) ----
       self._normal_freq_widget = QWidget()
       freq_grid  = QGridLayout(self._normal_freq_widget)
       freq_grid.setContentsMargins(0, 0, 0, 0)
       freq_grid.setVerticalSpacing(4)
       freq_grid.setColumnStretch(0, 1)
       freq_grid.setColumnStretch(1, 3)

       self._frequency_label = QLabel("Frequency (Hz):")
       freq_grid.addWidget(self._frequency_label, 0, 0)
       self.frequency_entry = QLineEdit("0.5")
       freq_grid.addWidget(self.frequency_entry, 1, 0)

       self._multiplier_label = QLabel("Multiplier:")
       freq_grid.addWidget(self._multiplier_label, 0, 1)
       self.multiplier_var = QButtonGroup(self)
       radio_container = QWidget()
       radio_layout = QHBoxLayout(radio_container)
       radio_layout.setContentsMargins(0, 0, 0, 0)
       for text, value in [("x1", 1), ("x10", 10), ("x100", 100), ("x1000", 1000)]:
           radio = QRadioButton(text)
           self.multiplier_var.addButton(radio, value)
           radio_layout.addWidget(radio)
           if value == 1:
               radio.setChecked(True)
       self._multiplier_container = radio_container
       freq_grid.addWidget(radio_container, 1, 1)
       freq_vbox.addWidget(self._normal_freq_widget)

       # ---- Sweep controls (shown when sweep is ON) ----
       self._sweep_widget = QWidget()
       sweep_grid = QGridLayout(self._sweep_widget)
       sweep_grid.setContentsMargins(0, 0, 0, 0)
       sweep_grid.setVerticalSpacing(4)

       # Linear / Log progression of the frequency across the sweep.
       self.sweep_type_combo = QComboBox()
       self.sweep_type_combo.addItem("Linear", False)   # data: is log?
       self.sweep_type_combo.addItem("Log", True)
       self.sweep_type_combo.setToolTip(
           "How the frequency moves from F1 to F2:\n"
           "  Linear: the same number of Hz per second throughout.\n"
           "  Log:    the same ratio per second (e.g. octaves per second).")
       sweep_grid.addWidget(QLabel("Sweep:"), 0, 0)
       sweep_grid.addWidget(self.sweep_type_combo, 1, 0)

       sweep_grid.addWidget(QLabel("Freq 1 (Hz):"), 0, 1)
       self.sweep_f1_entry = QLineEdit("1")
       sweep_grid.addWidget(self.sweep_f1_entry, 1, 1)
       sweep_grid.addWidget(QLabel("Freq 2 (Hz):"), 0, 2)
       self.sweep_f2_entry = QLineEdit("100")
       sweep_grid.addWidget(self.sweep_f2_entry, 1, 2)
       sweep_grid.addWidget(QLabel("Duration (s):"), 0, 3)
       self.sweep_time_entry = QLineEdit("1.0")
       self.sweep_time_entry.setToolTip(
           "Time for one F1→F2 sweep. In the F1 → F2 → F1 modes the way\n"
           "back takes the same again, so one full cycle is 2 × Duration.")
       sweep_grid.addWidget(self.sweep_time_entry, 1, 3)
       sweep_grid.addWidget(QLabel("Mode:"), 0, 4)
       self.sweep_mode_combo = QComboBox()
       # Shown text -> internal mode key (the key is what's stored and used).
       for text, key in (("F1 → F2, repeat",       "Repeat"),
                         ("F1 → F2 → F1, repeat",  "Up-Down"),
                         ("F1 → F2, hold",         "Once"),
                         ("F1 → F2, stop",         "Once (stop)"),
                         ("F1 → F2 → F1, stop",    "Up-Down (stop)")):
           self.sweep_mode_combo.addItem(text, key)
       self.sweep_mode_combo.setToolTip(
           "Duration is the time for one F1→F2 sweep; F2→F1 takes the same.\n"
           "\n"
           "Continuous — runs until Stop is pressed:\n"
           "  F1 → F2, repeat:       F1→F2, snap back to F1, repeat.\n"
           "                         One cycle = Duration.\n"
           "  F1 → F2 → F1, repeat:  up and back down, repeat.\n"
           "                         One cycle = 2 × Duration.\n"
           "  F1 → F2, hold:         one F1→F2 sweep, then keeps\n"
           "                         oscillating at F2.\n"
           "\n"
           "Run-once — one pass, then stops and drops to 0\n"
           "(or the channel's nearest limit if 0 is outside its range):\n"
           "  F1 → F2, stop:         takes Duration.\n"
           "  F1 → F2 → F1, stop:    takes 2 × Duration.\n"
           "\n"
           "With several channels started together the pass is set by the\n"
           "\"stop\" channel, and every running channel stops with it."
       )
       sweep_grid.addWidget(self.sweep_mode_combo, 1, 4)
       self._sweep_widget.setVisible(False)
       freq_vbox.addWidget(self._sweep_widget)

       # What the output will really be at the AO sample rate: the frequency
       # after rounding to whole samples per cycle, and how many samples each
       # cycle gets. Updated as the frequency fields change.
       self._freq_info_label = QLabel("")
       freq_vbox.addWidget(self._freq_info_label)

       # ---- DC level slider (shown only for the DC waveform) ----
       # Lives in the space the frequency controls occupy, which is free when
       # DC is selected, so showing it doesn't resize the dialog.
       self._dc_slider_widget = QWidget()
       dc_hbox = QHBoxLayout(self._dc_slider_widget)
       dc_hbox.setContentsMargins(0, 0, 0, 0)
       dc_hbox.setSpacing(6)
       self._dc_slider_min_label = QLabel("")
       self._dc_slider_max_label = QLabel("")
       self.dc_slider = QSlider(Qt.Horizontal)
       self.dc_slider.setTracking(True)
       self.dc_slider.setToolTip(
           "Drag to set the DC output level.\n"
           "Disabled while the channel is generating — stop it to change level."
       )
       dc_hbox.addWidget(self._dc_slider_min_label)
       dc_hbox.addWidget(self.dc_slider, 1)
       dc_hbox.addWidget(self._dc_slider_max_label)
       self._dc_slider_widget.setVisible(False)
       freq_vbox.addWidget(self._dc_slider_widget)
       # Spare height stays below the controls instead of opening gaps
       # between the labels and their fields.
       freq_vbox.addStretch(1)

       # Span 2 grid rows (r+2 and r+3) so the container fills the same space
       layout.addWidget(freq_outer, r + 2, 0, 2, 5)
       self._freq_outer = freq_outer

       # Row 5 — Start / Stop / Close
       self.start_button = QPushButton("▶ Start")
       self.start_button.clicked.connect(self._start_current)

       self.stop_button = QPushButton("■ Stop")
       self.stop_button.clicked.connect(self._stop_current)
       self.stop_button.setEnabled(False)

       # Shown while any channel other than the selected one is generating.
       self.stop_all_button = QPushButton("■ Stop All")
       self.stop_all_button.setToolTip("Stop every running channel.")
       self.stop_all_button.clicked.connect(self._stop_all)
       self.stop_all_button.setVisible(False)

       btn_container = QWidget()
       btn_layout = QHBoxLayout(btn_container)
       # Top margin: a gap between the fields above and the buttons.
       btn_layout.setContentsMargins(0, 14, 0, 0)
       btn_layout.addWidget(self.start_button)
       btn_layout.addWidget(self.stop_button)
       btn_layout.addWidget(self.stop_all_button)
       layout.addWidget(btn_container, r + 4, 0, 1, 5)

       # Fit the height now, while the frequency row (the tallest of the
       # frequency / sweep / DC-slider variants) is the one showing, so the
       # dialog doesn't resize when the waveform or sweep mode changes.
       self.setFixedHeight(layout.minimumSize().height())

       # DC entry <-> slider two-way sync
       self.dc_slider.valueChanged.connect(self._on_dc_slider_changed)
       self.dc_offset_entry.textChanged.connect(self._on_dc_text_changed)
       self.dc_offset_entry.textChanged.connect(self._check_output_range)
       self.amplitude_entry.textChanged.connect(self._check_output_range)
       for e in (self.frequency_entry, self.sweep_f1_entry, self.sweep_f2_entry):
           e.textChanged.connect(self._check_frequency)
       self.multiplier_var.buttonClicked.connect(self._check_frequency)
       self.dc_offset_entry.editingFinished.connect(self._on_dc_editing_finished)
       self._update_dc_slider_range()

       self.waveform_type_var.currentTextChanged.connect(self.on_waveform_select)
       self.on_waveform_select(self.waveform_type_var.currentText())

       self.burst_finished.connect(self._on_burst_finished)

   # ------------------------------------------------------------------
   # Channel switching
   # ------------------------------------------------------------------

   def _save_ui_to_channel(self, ch_idx: int):
       if ch_idx < 0 or ch_idx >= len(self._ch_states):
           return
       s = self._ch_states[ch_idx]
       s.waveform_type = self.waveform_type_var.currentText()
       s.amplitude     = self.amplitude_entry.text()
       s.dc_offset     = self.dc_offset_entry.text()
       s.duty_cycle    = self.duty_cycle_entry.text()
       s.frequency     = self.frequency_entry.text()
       s.multiplier    = self.multiplier_var.checkedId() or 1
       s.sweep_enabled = self.sweep_checkbox.isChecked()
       s.sweep_log     = bool(self.sweep_type_combo.currentData())
       s.sweep_f1      = self.sweep_f1_entry.text()
       s.sweep_f2      = self.sweep_f2_entry.text()
       s.sweep_time    = self.sweep_time_entry.text()
       s.sweep_mode    = self.sweep_mode_combo.currentData()

   def _load_channel_to_ui(self, ch_idx: int):
       if ch_idx < 0 or ch_idx >= len(self._ch_states):
           return
       s = self._ch_states[ch_idx]
       self.waveform_type_var.blockSignals(True)
       self.waveform_type_var.setCurrentText(s.waveform_type)
       self.waveform_type_var.blockSignals(False)
       self.amplitude_entry.setText(s.amplitude)
       self.dc_offset_entry.setText(s.dc_offset)
       self.duty_cycle_entry.setText(s.duty_cycle)
       self.frequency_entry.setText(s.frequency)
       for btn in self.multiplier_var.buttons():
           if self.multiplier_var.id(btn) == s.multiplier:
               btn.setChecked(True)
               break
       # Sweep settings
       self.sweep_checkbox.blockSignals(True)
       self.sweep_checkbox.setChecked(bool(s.sweep_enabled))
       self.sweep_checkbox.blockSignals(False)
       self.sweep_type_combo.setCurrentIndex(1 if s.sweep_log else 0)
       self.sweep_f1_entry.setText(s.sweep_f1)
       self.sweep_f2_entry.setText(s.sweep_f2)
       self.sweep_time_entry.setText(s.sweep_time)
       if s.sweep_mode in self._SWEEP_MODES:
           self.sweep_mode_combo.setCurrentIndex(
               self.sweep_mode_combo.findData(s.sweep_mode))
       self.on_waveform_select(s.waveform_type)
       self._refresh_ui_buttons()

   def _on_channel_selected(self, new_idx: int):
       if new_idx == self._current_ch:
           return
       self._save_ui_to_channel(self._current_ch)
       self._current_ch = new_idx
       self._load_channel_to_ui(new_idx)
       self._update_dc_slider_range()

   def _refresh_ui_buttons(self):
       """Sync Start/Stop and the DC slider with live state, respecting the CT
       lock (while Custom Triggers owns generation, nothing here is usable)."""
       running = self._ch_states[self._current_ch].is_running
       self.start_button.setEnabled(not self._ct_locked and not running)
       self.stop_button.setEnabled(not self._ct_locked and running)
       # Stop All is offered whenever some channel other than the selected
       # one is running (so it's reachable without switching channels); it's
       # hidden only when nothing runs or the selected channel runs alone.
       others_running = any(s.is_running for i, s in enumerate(self._ch_states)
                            if i != self._current_ch)
       self.stop_all_button.setVisible(others_running)
       self.stop_all_button.setEnabled(not self._ct_locked)
       # The DC level is written into the AO buffer at start, so it can only be
       # changed while this channel is stopped.
       self.dc_slider.setEnabled(not self._ct_locked and not running)

   # ------------------------------------------------------------------
   # Waveform helpers
   # ------------------------------------------------------------------

   def on_waveform_select(self, waveform: str):
       spec = getattr(self, "_custom_funcs", {}).get(waveform)
       is_custom_func = spec is not None   # a saved point-waveform or math function

       is_dc     = (waveform == "DC")
       is_custom = (waveform == "Custom")
       is_duty   = (waveform in ("Square", "Sawtooth"))
       is_freq   = (waveform != "DC")

       # Amplitude — hidden for DC, the built-in Custom, and any saved custom
       # function (custom waveforms use absolute-volt points; math functions
       # define volts directly via their expression, so Amplitude doesn't apply).
       amp_visible = not is_dc and not is_custom and not is_custom_func
       self._amplitude_label.setVisible(amp_visible)
       self.amplitude_entry.setVisible(amp_visible)

       # Edit Points button — only for the built-in Custom (shares amplitude cell)
       self.edit_points_btn.setVisible(is_custom)

       # DC offset — meaningless for Custom and for saved custom functions
       # (their output is already absolute volts).
       dc_visible = not is_custom and not is_custom_func
       # For DC the field IS the output level, not an offset on a carrier.
       u = self._chan_unit()
       self._amplitude_label.setText(f"Amplitude\n({u})")
       self._dc_offset_label.setText(f"DC\n({u})" if is_dc else f"DC Offset\n({u})")
       self._dc_offset_label.setVisible(dc_visible)
       self.dc_offset_entry.setVisible(dc_visible)

       # DC level slider — only meaningful for the DC waveform
       self._dc_slider_widget.setVisible(is_dc)
       if is_dc:
           self._update_dc_slider_range()

       # Duty cycle — hidden unless Square / Sawtooth
       self.duty_cycle_label.setVisible(is_duty)
       self.duty_cycle_entry.setVisible(is_duty)

       # Sweep mode applies only to the periodic carrier waveforms.
       can_sweep = waveform in ("Sine", "Square", "Triangular", "Sawtooth")
       self.sweep_checkbox.setVisible(can_sweep)
       self._sweep_label.setVisible(can_sweep)
       sweeping = can_sweep and self.sweep_checkbox.isChecked()

       # Frequency + Multiplier (normal) vs Sweep controls. Keep the outer
       # container visible so the grid row doesn't collapse and shift layout.
       show_normal_freq = is_freq and not sweeping
       self._frequency_label.setVisible(show_normal_freq)
       self.frequency_entry.setVisible(show_normal_freq)
       self._multiplier_label.setVisible(show_normal_freq)
       self._multiplier_container.setVisible(show_normal_freq)
       self._normal_freq_widget.setVisible(show_normal_freq)
       self._sweep_widget.setVisible(sweeping)
       self._freq_outer.setVisible(True)

       # Custom + time(ms): the period comes from the points → lock Frequency.
       self._sync_custom_freq_field()
       self._check_output_range()
       self._check_frequency()

   # ------------------------------------------------------------------
   # Out-of-range warning on Amplitude / DC Offset
   # ------------------------------------------------------------------

   _OUT_OF_RANGE_BG = "#f5b7b1"   # light red

   def _check_output_range(self, _text=None):
       """Turn Amplitude and DC Offset light red, with an explanatory tooltip,
       when the signal they describe goes past the channel's Min/Max. The
       output is clipped to that range when generated (see _build_waveform),
       so this warns about clipping; it doesn't stop anything."""
       if not hasattr(self, "dc_offset_entry"):
           return
       waveform = self.waveform_type_var.currentText()
       entries = []
       try:
           dc = float(self.dc_offset_entry.text())
           if waveform == "DC":
               low = high = dc
               entries = [self.dc_offset_entry]
           elif waveform in ("Sine", "Square", "Triangular", "Sawtooth"):
               amp = abs(float(self.amplitude_entry.text()))
               low, high = dc - amp, dc + amp
               entries = [self.amplitude_entry, self.dc_offset_entry]
       except (TypeError, ValueError):
           entries = []      # unparsable: nothing to judge yet

       mn, mx = self._chan_limits(self._current_ch)
       eps = 1e-9 * max(1.0, abs(mn), abs(mx))
       bad = bool(entries) and (low < mn - eps or high > mx + eps)

       if bad:
           u = self._chan_unit()
           if waveform == "DC":
               what = f"This level ({dc:g} {u})"
           else:
               what = (f"With DC Offset {dc:g} and Amplitude {amp:g}, the "
                       f"signal runs from {low:g} to {high:g} {u}. That")
           tip = (f"{what} is outside this channel's range "
                  f"({mn:g} to {mx:g} {u}, from DAQ Settings).\n"
                  f"The output will be clipped at the limits, so the waveform "
                  f"will be cut off (flat-topped).")
       for entry in (self.amplitude_entry, self.dc_offset_entry):
           if bad and entry in entries:
               pal = entry.palette()
               pal.setColor(QPalette.Base, QColor(self._OUT_OF_RANGE_BG))
               entry.setPalette(pal)
               entry.setToolTip(tip)
           else:
               entry.setPalette(QPalette())   # back to the inherited colours
               entry.setToolTip("")

   # ------------------------------------------------------------------
   # Frequency vs. AO sample rate
   # ------------------------------------------------------------------

   _FREQ_WARN_BG  = "#fad7a0"   # light orange: coarse / shifted
   _FREQ_WARN_FG  = "#b9770e"
   _FREQ_BAD_FG   = "#c0392b"
   _FREQ_INFO_FG  = "#606060"
   _COARSE_PTS    = 10          # fewer samples per cycle than this looks stepped

   def _device_ao_caps(self, dev):
       """(hardware clock supported, max AO rate or None) for `dev`, cached:
       the driver query is too slow to repeat on every keystroke. A failed
       query (no driver, simulated or missing device) reads as a hardware
       clock with no known limit -- the same assumption the start path makes."""
       cache = self.__dict__.setdefault("_ao_caps_cache", {})
       if dev not in cache:
           hw, mx = True, None
           try:
               d = nidaqmx.system.Device(dev)
               try:
                   hw = bool(d.ao_samp_clk_supported)
               except Exception:
                   pass
               try:
                   mx = float(d.ao_max_rate) or None
               except Exception:
                   pass
           except Exception:
               pass
           cache[dev] = (hw, mx)
       return cache[dev]

   def _effective_ao_rate(self, idx):
       """(rate, why) the output of AO row `idx` will really be sampled at:
       the AO sample rate, or the software-timed rate when the card has no
       output clock or can't run the AO rate. `why` is '' for the normal
       hardware-timed case, else a short reason."""
       sr = self._resolve_ao_sample_rate()
       hw, mx = self._device_ao_caps(self._chan_device(idx))
       if not hw:
           return min(SW_RATE, sr), "software-timed: this card has no output clock"
       if mx and sr > mx * (1 + 1e-9):
           return (min(SW_RATE, sr),
                   f"software-timed: {_rate(sr)} S/s is above this card's "
                   f"{_rate(mx)} S/s maximum")
       return sr, ""

   @staticmethod
   def _paint_entry(entry, bg, tip):
       """Light background `bg` (None: inherited colours) and tooltip."""
       if bg:
           pal = entry.palette()
           pal.setColor(QPalette.Base, QColor(bg))
           entry.setPalette(pal)
       else:
           entry.setPalette(QPalette())
       entry.setToolTip(tip)

   def _check_frequency(self, *_args):
       """Show what frequency will really come out and warn when the AO
       sample rate can't draw it: orange when a cycle gets only a few samples
       (stepped shape, frequency shifted by the rounding to whole samples per
       cycle), red at or past half the sample rate, where a sine goes flat
       and everything else aliases or turns into a constant."""
       if not hasattr(self, "_freq_info_label"):
           return
       label = self._freq_info_label
       wt = self.waveform_type_var.currentText()
       sweeping = (self.sweep_checkbox.isChecked()
                   and wt in ("Sine", "Square", "Triangular", "Sawtooth"))
       for e in (self.frequency_entry, self.sweep_f1_entry, self.sweep_f2_entry):
           # The frequency field is locked (with its own tooltip) for a
           # Custom waveform in time mode; leave that tooltip alone.
           if e is self.frequency_entry and not e.isEnabled():
               e.setPalette(QPalette())
           else:
               self._paint_entry(e, None, "")
       if wt == "DC":
           label.setVisible(False)
           return
       label.setVisible(True)

       sr, why = self._effective_ao_rate(self._current_ch)
       nominal = self._resolve_ao_sample_rate()
       rate_txt = f"{_rate(sr)} S/s" + (", software-timed" if why else "")
       level = 0                       # 0 ok, 1 warn, 2 bad
       nyq = sr / 2.0
       hw_ok, mx = self._device_ao_caps(self._chan_device(self._current_ch))
       if not hw_ok:
           advice = ("This card has no output clock, so it is updated by "
                     "software at about {} S/s; use a lower frequency or a "
                     "card with an output clock.".format(SW_RATE))
       elif why:
           advice = (f"Lower AO Sample Rate (Hz) in DAQ Settings → Expert to "
                     f"{_rate(mx)} S/s or less so the card's own clock is used.")
       else:
           advice = ("Raise AO Sample Rate (Hz) in DAQ Settings → Expert, "
                     "or lower the frequency.")

       if sweeping:
           worst = []
           for e in (self.sweep_f1_entry, self.sweep_f2_entry):
               try:
                   f = float(e.text())
               except (TypeError, ValueError):
                   continue
               if f <= 0:
                   continue
               ppc = sr / f
               if f >= nyq:
                   lv, tip = 2, (
                       f"{f:g} Hz is at or above half the sample rate "
                       f"({nyq:g} Hz at {_rate(sr)} S/s).\nThe sweep can't be drawn "
                       f"there: the output folds back to lower frequencies, so "
                       f"it looks as if the sweep turns around early.\n{advice}")
               elif ppc < self._COARSE_PTS:
                   lv, tip = 1, (
                       f"At {_rate(sr)} S/s, {f:g} Hz gets only {ppc:.3g} samples "
                       f"per cycle, so that end of the sweep is coarse and "
                       f"stepped.\n{advice}")
               else:
                   lv, tip = 0, ""
               if lv:
                   self._paint_entry(e, self._OUT_OF_RANGE_BG if lv == 2
                                     else self._FREQ_WARN_BG, tip)
               level = max(level, lv)
               worst.append(f)
           if worst:
               fmax = max(worst)
               text = (f"Highest frequency {fmax:g} Hz: {_pts(sr / fmax)} samples "
                       f"per cycle (limit {nyq:g} Hz at {rate_txt})")
           else:
               text = f"Sample rate: {rate_txt}"
       else:
           try:
               f = float(self.frequency_entry.text()) * (
                   self.multiplier_var.checkedId() or 1)
           except (TypeError, ValueError):
               f = 0.0
           if f <= 0:
               text = f"Sample rate: {rate_txt}"
           else:
               # Same rounding as _build_waveform: whole samples per cycle at
               # the nominal AO rate (the software path resamples that buffer
               # without changing its timing).
               period = max(int(round(nominal / f)), 1)
               actual = (nominal / period
                         if period * max(1, math.ceil(2048 / period)) <= 200_000
                         else f)
               ppc = sr / actual
               shift = abs(actual - f) / f
               if f >= nyq or ppc < 2 or (wt == "Sine" and ppc <= 2):
                   level = 2
                   if abs(ppc - 1) < 1e-4:
                       result = "every sample lands on the same point of the cycle, so the output is a constant"
                   elif wt == "Sine" and abs(ppc - 2) < 1e-4:
                       result = "a sine is sampled only at its zero crossings, so the output is flat"
                   else:
                       result = "the output aliases to a lower frequency and loses its shape"
                   tip = (f"{f:g} Hz is at or above half the sample rate "
                          f"({nyq:g} Hz at {_rate(sr)} S/s): {result}.\n"
                          f"{advice}")
               elif ppc < self._COARSE_PTS or shift > 0.01:
                   level = 1
                   parts = []
                   if ppc < self._COARSE_PTS:
                       parts.append(f"each cycle gets only {ppc:.3g} samples, "
                                    f"so the shape is coarse and stepped")
                   if shift > 0.01:
                       parts.append(f"a cycle has to be a whole number of "
                                    f"samples, so the output is {actual:.4g} Hz, "
                                    f"not {f:g} Hz")
                   tip = (f"At {_rate(sr)} S/s " + "; ".join(parts) + ".\n"
                          + advice)
               else:
                   tip = ""
               if level and self.frequency_entry.isEnabled():
                   self._paint_entry(self.frequency_entry,
                                     self._OUT_OF_RANGE_BG if level == 2
                                     else self._FREQ_WARN_BG, tip)
               text = (f"Actual output: {actual:.4g} Hz ({_pts(ppc)} samples "
                       f"per cycle at {rate_txt})")
       if why and level < 1:
           level = 1
       color = (self._FREQ_BAD_FG, self._FREQ_WARN_FG, self._FREQ_INFO_FG)[
           {2: 0, 1: 1, 0: 2}[level]]
       label.setText(text)
       label.setStyleSheet(f"color: {color};")
       label.setToolTip(
           (f"Running {why}.\n\n" if why else "") +
           "The function generator writes the waveform at the AO sample rate "
           "(DAQ Settings → Expert → AO Sample Rate).\nA cycle must fit a "
           "whole number of samples, and nothing at or above half the rate "
           "can be drawn.")

   # ------------------------------------------------------------------
   # DC level: entry <-> slider sync (applied at next start)
   # ------------------------------------------------------------------

   _DC_SLIDER_COUNTS = 1000.0   # slider steps across a channel's full span

   def _chan_limits(self, idx):
       """(Min, Max) for AO row `idx`, defaulting to 0–5.

       In the unit given by the row's 'Range Unit' — volts for a voltage
       output, amps for a current one.
       """
       try:
           return (float(self.default_settings_output['Min'].iloc[idx]),
                   float(self.default_settings_output['Max'].iloc[idx]))
       except Exception:
           return 0.0, 5.0

   def _dc_channel_limits(self, ch_idx=None):
       """(low, high) for the DC slider and the DC/offset field, in the
       channel's own unit: the channel's Min to its Max, so a bipolar
       (e.g. ±10 V) channel can be set negative."""
       idx = self._current_ch if ch_idx is None else ch_idx
       mn, mx = self._chan_limits(idx)
       lo = mn
       hi = mx
       if hi <= lo:
           hi = lo + 5.0
       return lo, hi

   def _update_dc_slider_range(self):
       """Re-range the slider for the currently selected channel.

       The scale is derived from the span so the handle has the same resolution
       and travel on a 0-5 V channel as on a 4-20 mA one; the step sizes are
       fractions of the span for the same reason.
       """
       lo, hi = self._dc_channel_limits()
       span = hi - lo
       sc = (self._DC_SLIDER_COUNTS / span) if span > 0 else 1.0
       self._dc_slider_scale = sc
       self._dc_sync_guard = True
       try:
           self.dc_slider.setRange(int(round(lo * sc)), int(round(hi * sc)))
           # 0.2% and 2% of full span per arrow key / page key.
           self.dc_slider.setSingleStep(max(1, int(round(0.002 * self._DC_SLIDER_COUNTS))))
           self.dc_slider.setPageStep(max(1, int(round(0.02 * self._DC_SLIDER_COUNTS))))
       finally:
           self._dc_sync_guard = False
       u = self._chan_unit()
       self._dc_slider_min_label.setText(f"{lo:g} {u}")
       self._dc_slider_max_label.setText(f"{hi:g} {u}")
       self._sync_dc_slider_to_entry()

   def _sync_dc_slider_to_entry(self):
       """Move the handle to match the typed level (no output change)."""
       try:
           v = float(self.dc_offset_entry.text())
       except (TypeError, ValueError):
           return
       lo, hi = self._dc_channel_limits()
       pos = int(round(float(np.clip(v, lo, hi)) * self._dc_slider_scale))
       if pos == self.dc_slider.value():
           return
       self._dc_sync_guard = True
       try:
           self.dc_slider.setValue(pos)
       finally:
           self._dc_sync_guard = False

   def _on_dc_text_changed(self, _text=None):
       """Typing a voltage repositions the slider as you type."""
       if self._dc_sync_guard:
           return
       self._sync_dc_slider_to_entry()

   def _on_dc_editing_finished(self):
       """Typed value committed (Enter / focus out) — clamp, store, apply."""
       if self._dc_sync_guard:
           return
       try:
           v = float(self.dc_offset_entry.text())
       except (TypeError, ValueError):
           return
       lo, hi = self._dc_channel_limits()
       self._set_dc_value(float(np.clip(v, lo, hi)))

   def _on_dc_slider_changed(self, pos):
       if self._dc_sync_guard:
           return
       self._set_dc_value(pos / self._dc_slider_scale)

   def _set_dc_value(self, value):
       """Write `value` to the entry, the slider and the channel state. Takes
       effect the next time this channel starts — see _refresh_ui_buttons.

       Formatted with %g rather than a fixed 3 decimals: 0.012 A is a normal
       level on a current output and would round to "0.012", but 20 uA of
       slider resolution would vanish entirely at 3 dp.
       """
       text = f"{value:.6g}" if value else "0"
       self._dc_sync_guard = True
       try:
           if self.dc_offset_entry.text() != text:
               self.dc_offset_entry.setText(text)
           pos = int(round(value * self._dc_slider_scale))
           if self.dc_slider.value() != pos:
               self.dc_slider.setValue(pos)
       finally:
           self._dc_sync_guard = False

       self._ch_states[self._current_ch].dc_offset = text

   def _on_sweep_toggled(self, _checked=None):
       """Sweep checkbox toggled — re-evaluate the frequency/sweep visibility."""
       self.on_waveform_select(self.waveform_type_var.currentText())

   def _time_points(self, waveform_type, state):
       """The points of a waveform whose X is time (ms), else None: the
       built-in Custom in 'time' mode, or a saved point list (Settings -> FG
       Custom Functions) whose X Unit is time. Their span is the period."""
       if waveform_type == "Custom":
           if getattr(state, 'custom_x_unit', 'cycle') == "time":
               return state.custom_points or []
           return None
       spec = getattr(self, "_custom_funcs", {}).get(waveform_type)
       if (spec and spec.get("kind") == "waveform"
               and str(spec.get("x_unit", "")).lower().startswith("time")):
           return spec.get("points") or []
       return None

   def _sync_custom_freq_field(self):
       """For a Custom waveform in 'time (ms)' units the base cycle period is
       set by the points, so the Frequency field is locked (showing the derived
       base rate). The Multiplier stays active so the user can speed the cycle
       up (x1/x10/...) for testing."""
       s = self._ch_states[self._current_ch]
       pts = self._time_points(self.waveform_type_var.currentText(), s)
       if pts is not None:
           if len(pts) >= 2:
               xsp = [float(p[0]) for p in pts]
               span_ms = max(xsp) - min(xsp)
               if span_ms > 0:
                   self.frequency_entry.blockSignals(True)
                   self.frequency_entry.setText(f"{1000.0 / span_ms:g}")
                   self.frequency_entry.blockSignals(False)
           self.frequency_entry.setEnabled(False)
           self.frequency_entry.setToolTip(
               "Base rate set from the time points (period = X span in ms).\n"
               "Use the Multiplier to speed it up."
           )
           self._multiplier_container.setEnabled(True)   # speed-up still allowed
       else:
           self.frequency_entry.setEnabled(True)
           self.frequency_entry.setToolTip("")
           self._multiplier_container.setEnabled(True)

   def _open_custom_editor(self):
       """Open the (x, y) point editor for the current channel's custom waveform."""
       s = self._ch_states[self._current_ch]
       mn, mx = self._chan_limits(self._current_ch)
       try:
           ch_name = str(self.default_settings_output['Channel'].iloc[self._current_ch])
       except Exception:
           ch_name = f"ao{self._current_ch}"

       dlg = _CustomFunctionDialog(s.custom_points,
                                   getattr(s, 'custom_x_unit', 'cycle'),
                                   mn, mx, ch_name, parent=self,
                                   y_unit=self._chan_unit())
       if dlg.exec_() == QDialog.Accepted:
           s.custom_points = dlg.get_points()
           s.custom_x_unit = dlg.get_unit()
           # Reflect time-mode locking of the Frequency field for this channel.
           self._sync_custom_freq_field()
           # If this channel is already generating, apply the new shape now.
           if s.is_running:
               try:
                   # Every other path tears the live task down first; without
                   # it the new task finds the channels reserved.
                   self._teardown_task(zero_outputs=False)
                   self._rebuild_task()
                   self._update_all_radio_labels()
               except Exception as e:
                   print(f"Custom waveform apply failed: {e}")

   def _build_waveform(self, waveform_type, freq, amplitude, dc_offset,
                       min_v, max_v, ao_sample_rate, duty_cycle=50.0,
                       custom_points=None):
       if waveform_type != "DC" and freq > 0.0:
           period_samples = max(int(round(ao_sample_rate / max(freq, 1e-6))), 1)
           n_periods = max(1, int(np.ceil(2048 / period_samples)))
           buf_len = min(period_samples * n_periods, 200_000)
           # Generate at the frequency the buffer can actually hold: a whole
           # number of samples per period. At the requested frequency the
           # buffer would end mid-cycle and jump in phase every time it
           # repeats (100 Hz at 1024 S/s: 200.2 cycles in 2050 samples).
           if period_samples * n_periods <= 200_000:
               freq = ao_sample_rate / period_samples
       else:
           # DC (or freq 0) — a constant needs no long buffer. Keeping it short
           # (~50 ms) means start/stop is responsive instead of lagging a full
           # second behind, and matches the periodic path's buffer size.
           buf_len = max(2048, min(ao_sample_rate // 20, 8192))

       t = np.arange(buf_len, dtype=np.float64) / ao_sample_rate

       if waveform_type == "Sine":
           wv = amplitude * np.sin(2 * np.pi * freq * t) + dc_offset
       elif waveform_type == "Square":
           if freq > 0.0 and period_samples > 1:
               high = max(1, min(period_samples - 1,
                                 int(round(period_samples * duty_cycle / 100.0))))
               one_period = np.empty(period_samples, dtype=np.float64)
               one_period[:high] = amplitude + dc_offset
               one_period[high:] = -amplitude + dc_offset
               wv = np.tile(one_period, n_periods)[:buf_len]
           else:
               wv = np.full(buf_len, dc_offset, dtype=np.float64)
       elif waveform_type == "Triangular":
           saw = (freq * t) - np.floor(0.5 + freq * t)
           wv = amplitude * (4 * np.abs(saw) - 1) + dc_offset
       elif waveform_type == "Sawtooth":
           dc_frac = np.clip(duty_cycle / 100.0, 1e-6, 1.0 - 1e-6)
           phase = (freq * t) % 1.0
           rise  = phase / dc_frac
           fall  = (1.0 - phase) / (1.0 - dc_frac)
           tri   = np.where(phase < dc_frac, rise, fall) * 2.0 - 1.0
           wv    = amplitude * tri + dc_offset
       elif waveform_type == "Custom":
           # User-defined points define ONE cycle, repeated at `freq`.
           # X values are normalized to [0, 1] over the cycle; Y is absolute
           # volts (interpolated linearly between points).
           xs, ys = self._normalized_custom_points(custom_points)
           if xs is not None and freq > 0.0:
               phase = (freq * t) % 1.0
               wv = np.interp(phase, xs, ys)
           elif xs is not None:
               wv = np.full(buf_len, float(ys[0]), dtype=np.float64)   # freq 0 → hold first point
           else:
               wv = np.full(buf_len, dc_offset, dtype=np.float64)      # no points → offset
       elif waveform_type in getattr(self, "_custom_funcs", {}):
           spec = self._custom_funcs[waveform_type]
           if spec["kind"] == "waveform":
               # Saved point list defines ONE cycle, repeated at `freq`; Y is
               # absolute volts (same handling as the built-in "Custom" type).
               xs, ys = self._normalized_custom_points(spec["points"])
               if xs is not None and freq > 0.0:
                   phase = (freq * t) % 1.0
                   wv = np.interp(phase, xs, ys)
               elif xs is not None:
                   wv = np.full(buf_len, float(ys[0]), dtype=np.float64)
               else:
                   wv = np.full(buf_len, dc_offset, dtype=np.float64)
           else:
               # Math function: expression in t (time) and f (frequency) defines
               # the output volts directly (Amplitude / DC offset don't apply).
               try:
                   ns = _fg_math_ns()
                   ns.update({'t': t, 'f': freq})
                   y = eval(spec["expr"].replace('^', '**'), {'__builtins__': {}}, ns)
                   y = np.asarray(y, dtype=np.float64)
                   if y.shape == ():
                       y = np.full(buf_len, float(y), dtype=np.float64)
                   if y.shape != t.shape:
                       y = np.full(buf_len, dc_offset, dtype=np.float64)
                   wv = y
               except Exception as e:
                   print(f"Math function '{waveform_type}' evaluation error: {e}")
                   wv = np.full(buf_len, dc_offset, dtype=np.float64)
       else:
           wv = np.full(buf_len, dc_offset, dtype=np.float64)

       return np.clip(wv, min_v, max_v)

   @staticmethod
   def _normalized_custom_points(custom_points):
       """Return (xs_norm, ys) sorted by x and normalized to [0, 1], or
       (None, None) if there are fewer than two usable points.

       Points that share the same x are kept (in entry order) and turned into
       an (almost) instantaneous vertical jump, so square / step shapes can be
       drawn by entering two points at the same x."""
       if not custom_points or len(custom_points) < 2:
           return None, None
       pts = np.array(custom_points, dtype=np.float64)
       xs, ys = pts[:, 0], pts[:, 1]
       order = np.argsort(xs, kind='stable')   # stable → equal-x keep entry order
       xs, ys = xs[order], ys[order]
       if xs[-1] <= xs[0]:
           return None, None
       # Normalize x to one cycle [0, 1].
       xs = (xs - xs[0]) / (xs[-1] - xs[0])
       # np.interp needs strictly increasing x; nudge any duplicate/decreasing
       # x up by a hair so coincident points become a near-vertical edge
       # instead of being collapsed.
       eps = 1e-9
       for i in range(1, len(xs)):
           if xs[i] <= xs[i - 1]:
               xs[i] = xs[i - 1] + eps
       if xs[-1] <= xs[0]:
           return None, None
       return xs, ys

   @staticmethod
   def _carrier(frac, waveform_type, duty_cycle=50.0):
       """Unit-amplitude carrier (-1..1) as a function of fractional cycle
       phase `frac` in [0,1). Used by the frequency sweep."""
       frac = np.asarray(frac, dtype=np.float64)
       if waveform_type == "Square":
           d = np.clip(duty_cycle / 100.0, 1e-6, 1.0 - 1e-6)
           return np.where(frac < d, 1.0, -1.0)
       if waveform_type == "Triangular":
           return 1.0 - 4.0 * np.abs(frac - 0.5)        # -1 at 0, +1 at 0.5
       if waveform_type == "Sawtooth":
           d = np.clip(duty_cycle / 100.0, 1e-6, 1.0 - 1e-6)
           tri = np.where(frac < d, frac / d, (1.0 - frac) / (1.0 - d))
           return tri * 2.0 - 1.0
       # default: Sine
       return np.sin(2.0 * np.pi * frac)

   def _build_sweep_waveform(self, waveform_type, f1, f2, sweep_time, log, mode,
                             amplitude, dc_offset, min_v, max_v,
                             ao_sample_rate, duty_cycle=50.0):
       """Continuous frequency sweep (chirp) of the carrier, F1→F2 over
       `sweep_time`, with a behavior mode:
         Repeat         — F1→F2 then snap back to F1 and repeat (sawtooth sweep).
         Up-Down        — F1→F2→F1 continuously (triangle sweep, no snap-back).
         Once           — sweep F1→F2 once then hold (oscillating) at F2.
         Up-Down (stop) — one F1→F2→F1 pass, played once by a finite task.
         Once (stop)    — one F1→F2 pass, played once by a finite task.

       The "(stop)" variants build exactly one pass and nothing more. Plain
       "Once" appends a long hold at F2 instead, because a continuously
       regenerating buffer cannot stop -- holding was the closest it could get.
       That hold must NOT be included when the task is finite, or "play this
       once" would play the pass and then sit on F2 for the length of the hold
       (20x the sweep time) before stopping.

       Linear or logarithmic frequency progression."""
       T  = max(float(sweep_time), 1e-3)
       f1 = max(float(f1), 1e-6)
       f2 = max(float(f2), 1e-6)
       sr = float(ao_sample_rate)
       n_up = int(min(max(round(T * sr), 2), 5_000_000))

       # Instantaneous frequency over one F1→F2 pass.
       tau = np.arange(n_up, dtype=np.float64) / n_up      # 0 .. ~1
       if log and abs(f2 - f1) > 1e-9:
           f_up = f1 * np.power(f2 / f1, tau)
       else:
           f_up = f1 + (f2 - f1) * tau

       if mode in ("Up-Down", "Up-Down (stop)"):
           f_inst = np.concatenate([f_up, f_up[::-1]])
       elif mode == "Once (stop)":
           # One pass, no hold -- the finite task provides the ending.
           f_inst = f_up
       elif mode == "Once":
           # Hold (keep oscillating) at F2 after the pass. Buffer regenerates,
           # so the hold is long but finite — it will re-sweep when it loops.
           hold_n = int(min(max(n_up * 20, int(sr * 5)), 5_000_000))
           f_inst = np.concatenate([f_up, np.full(hold_n, f2, dtype=np.float64)])
       else:  # Repeat
           f_inst = f_up

       # Cumulative phase in CYCLES (numerical integral of frequency, dt = 1/sr).
       phase = np.cumsum(f_inst) / sr
       frac = phase - np.floor(phase)
       wv = amplitude * self._carrier(frac, waveform_type, duty_cycle) + dc_offset
       return np.clip(wv, min_v, max_v)

   def _resolve_ao_sample_rate(self):
       if self._ao_sample_rate:
           return int(self._ao_sample_rate)
       try:
           base_sr = int(float(self.sample_rate))
       except Exception:
           base_sr = 10000
       return max(5000, min(100000, base_sr))

   # ------------------------------------------------------------------
   # Public start / stop  (single channel or all)
   # ------------------------------------------------------------------

   def _start_current(self):
       self._save_ui_to_channel(self._current_ch)
       self._set_channel_active(self._current_ch, True)

   def _stop_current(self):
       self._set_channel_active(self._current_ch, False)

   def _start_all(self):
       self._save_ui_to_channel(self._current_ch)
       for i in range(len(self._ch_states)):
           self._ch_states[i].is_running = True   # mark all; task built once below
           self._ch_states[i].sweep_holding = False
       self._rebuild_task()
       self._refresh_ui_buttons()
       self._update_all_radio_labels()
       if any(s.is_running for s in self._ch_states):
           self.generation_started.emit()

   def _stop_all(self):
       self._teardown_task(zero_outputs=True)
       for s in self._ch_states:
           s.is_running = False
       self._refresh_ui_buttons()
       self._update_all_radio_labels()
       self.generation_stopped.emit()

   # ------------------------------------------------------------------
   # Core: mark one channel active/inactive then rebuild the shared task
   # ------------------------------------------------------------------

   def _set_channel_active(self, ch_idx: int, active: bool):
       """Toggle one channel and rebuild the shared task to match."""
       was_any_running = any(s.is_running for s in self._ch_states)

       self._ch_states[ch_idx].is_running = active
       if active:
           self._ch_states[ch_idx].sweep_holding = False

       self._teardown_task(zero_outputs=not active)
       self._rebuild_task()

       self._refresh_ui_buttons()
       # From the result: a failed start rolls is_running back.
       self._update_radio_label(ch_idx, self._ch_states[ch_idx].is_running)

       now_any_running = any(s.is_running for s in self._ch_states)
       if not was_any_running and now_any_running:
           self.generation_started.emit()
       elif was_any_running and not now_any_running:
           self.generation_stopped.emit()

   # ------------------------------------------------------------------
   # Task lifecycle
   # ------------------------------------------------------------------

   def _add_ao_chans(self, task, indices):
       """Add AO row `indices` to `task`, each with its own type and limits.

       The type comes from the row's 'Output Type', so a current-output module
       gets a current channel and its Min/Max are read as amps.
       """
       for idx in indices:
           ch = self.default_settings_output['Channel'].iloc[idx]
           mn, mx = self._chan_limits(idx)
           add_ao_channel(task, f"{self._chan_device(idx)}/{ch}",
                          self._chan_type(idx), min_val=mn, max_val=mx)

   def _chan_type(self, idx):
       """Output type AO row `idx` names ('Voltage', 'Current'), else default."""
       try:
           return row_channel_type(self.default_settings_output.iloc[idx], 'ao')
       except Exception:
           return "Voltage"

   def _chan_unit(self, idx=None):
       """Unit AO row `idx` is commanded in — 'V' or 'A'.

       Derived from the row's output type rather than read from a 'Range Unit'
       cell, so it cannot disagree with the channel the task actually opens.
       Every field that sets a level (amplitude, DC, custom points) is labelled
       from this, because on a current output those numbers are amps.
       """
       return channel_unit(self._chan_type(self._current_ch if idx is None else idx),
                           'ao')

   def _chan_device(self, idx):
       """Device/module that AO row `idx` lives on. Prefers the row's own
       'DAQ' value (so outputs target e.g. cDAQ2Mod2 even when the inputs are
       on cDAQ2Mod1) and falls back to selected_daq for legacy files."""
       try:
           cols = getattr(self.default_settings_output, 'columns', [])
           if 'DAQ' in cols:
               v = self.default_settings_output['DAQ'].iloc[idx]
               s = "" if v is None else str(v).strip()
               if s and s.lower() != 'nan':
                   return s
       except Exception:
           pass
       return self.selected_daq

   def _timing_group(self, device_name):
       """Timing domain a device belongs to — see DAQ_Settings.timing_group.

       All AO modules in one chassis share that chassis' single AO timing
       engine, so they must go in ONE task; a standalone USB/PCIe box is its
       own group. Kept as a method so the call sites below read unchanged.
       """
       return timing_group(device_name)

   def _group_by_device(self, active, waveforms):
       """Reorder (active, waveforms) so channels are grouped by TIMING DOMAIN
       (chassis, not individual module), and return (flat_active, flat_waves,
       slices) where slices is a list of (group_key, start, count) into the
       flat lists. Order within a group, and first-seen group order, are
       preserved.

       NOTE: the group_key is the chassis/standalone-device name and is used
       only to label the task — each channel's physical string is still built
       from its own module via _chan_device(), because a single chassis AO task
       holds fully-qualified per-module channels (e.g. cDAQ2Mod2/ao0)."""
       order = {}
       for pos, idx in enumerate(active):
           key = self._timing_group(self._chan_device(idx))
           order.setdefault(key, []).append(pos)
       flat_active, flat_waves, slices = [], [], []
       for key, poslist in order.items():
           start = len(flat_active)
           for p in poslist:
               flat_active.append(active[p])
               flat_waves.append(waveforms[p])
           slices.append((key, start, len(poslist)))
       return flat_active, flat_waves, slices

   def _close_groups(self):
       """Stop and close every live AO task.

       Stopping a FINITE task that still has samples queued raises DAQmx
       warning 200010 ("stopped before the requested number of samples were
       generated"). Every stop reached from here is one we asked for -- a Stop
       press, a channel change, or teardown at close -- so for the run-once
       modes that warning is pure noise and is suppressed.

       The suppression is scoped to these two calls on purpose. A blanket
       filter would also hide a finite task ending early when nobody asked it
       to, which elsewhere means truncated data.
       """
       for g in self._ao_groups:
           try:
               with warnings.catch_warnings():
                   warnings.filterwarnings("ignore", category=DaqWarning)
                   g["task"].stop()
           except Exception:
               pass
           try:
               g["task"].close()
           except Exception:
               pass
       self._ao_groups = []
       self._ao_task = None
       self._ao_writer = None

   def _teardown_task(self, zero_outputs: bool = True):
       """Stop and close every per-device AO task, optionally setting each
       output to its rest level (0, or the nearest channel limit) first."""
       once = getattr(self, '_once_timer', None)
       if once is not None:
           once.stop()
           self._once_timer = None
       # Stop the software-timed write timer
       if self._sw_timer is not None:
           try:
               self._sw_timer.stop()
               self._sw_timer.deleteLater()
           except Exception:
               pass
           self._sw_timer = None

       if not self._ao_groups:
           self._ao_writer = None
           self._active_indices = []
           return

       active_snapshot = list(self._active_indices)
       try:
           # Stop and close all live tasks first (a hardware-timed task can't
           # switch to on-demand to write zeros, so we close then re-open).
           self._close_groups()

           if zero_outputs and active_snapshot:
               # Group the channels by device and write 0 V to each device's
               # outputs via a fresh on-demand task.
               by_dev = {}
               for idx in active_snapshot:
                   by_dev.setdefault(self._chan_device(idx), []).append(idx)
               for dev, idxs in by_dev.items():
                   # 0 where the channel can reach it, else its nearest
                   # limit (4 on a 4-20 mA output): a 0 outside Min/Max is
                   # refused and would leave the output where it was.
                   rest = [self._rest_level(idx) for idx in idxs]
                   try:
                       with nidaqmx.Task() as zt:
                           self._add_ao_chans(zt, idxs)
                           if len(idxs) == 1:
                               AnalogSingleChannelWriter(zt.out_stream).write_one_sample(rest[0])
                           else:
                               AnalogMultiChannelWriter(zt.out_stream).write_one_sample(
                                   np.asarray(rest, dtype=np.float64))
                       for idx, v in zip(idxs, rest):
                           self._publish_value(idx, v)
                   except Exception as e:
                       print(f"Function generator: could not zero outputs on {dev}: {e}")
                       for idx in idxs:
                           self._publish_release(idx)
           else:
               # Not zeroed: each output holds whatever it was driving.
               for idx in active_snapshot:
                   self._publish_release(idx)
       except Exception as e:
           print(f"Function generator teardown error: {e}")
       finally:
           self._ao_groups    = []
           self._ao_task      = None
           self._ao_writer    = None
           self._sw_waveforms = []
           self._sw_idx       = 0
           self._sw_pass_len  = 0
           self._burst_active = False
           with self._burst_lock:
               self._burst_pending = 0
           self._active_indices = []

   def _rest_level(self, idx):
       """The level a stopped output is set to: 0 clipped into Min..Max."""
       mn, mx = self._chan_limits(idx)
       lo, hi = min(mn, mx), max(mn, mx)
       return float(min(max(0.0, lo), hi))

   def _channel_stops(self, state):
       """True if this channel's sweep mode asks for a single pass."""
       return (bool(getattr(state, 'sweep_enabled', False))
               and getattr(state, 'sweep_mode', '') in self._SWEEP_STOP_MODES
               and getattr(state, 'waveform_type', '') in
               ("Sine", "Square", "Triangular", "Sawtooth"))

   def _burst_stop(self):
       """Stop everything after a run-once pass completes."""
       if not self._burst_active:
           return
       self._burst_active = False
       # A finite task holds its last sample when it ends, which for a sweep is
       # wherever the waveform happened to stop -- not 0 V. Zero explicitly so
       # the channel is left de-commanded rather than parked at some arbitrary
       # mid-waveform level.
       self._teardown_task(zero_outputs=True)
       for st in self._ch_states:
           st.is_running = False
       self._refresh_ui_buttons()
       self._update_all_radio_labels()
       self.generation_stopped.emit()

   def _on_burst_finished(self):
       """UI-thread handler for the done event / software-timed pass end."""
       self._burst_stop()

   def _rebuild_task(self):
       """Build a new shared task for all channels currently marked is_running."""
       active = [i for i, s in enumerate(self._ch_states) if s.is_running]
       if not active:
           return

       # A device gets ONE task, so run-once is all-or-nothing per task: if any
       # active channel asks to stop, the whole task is finite and every
       # channel on it ends together. Erring toward finite rather than
       # continuous keeps the explicit request ("(stop)") from being silently
       # ignored because some other channel happened to be free-running.
       self._burst_armed = any(self._channel_stops(self._ch_states[i])
                               for i in active)

       ao_sample_rate = self._resolve_ao_sample_rate()

       # Build per-channel waveforms (may have different lengths — pad to match)
       raw_waveforms = []
       once_passes = []      # pass times of "Once" sweeps still to play
       periods = []          # each buffer's repeat unit in samples
       for idx in active:
           s = self._ch_states[idx]
           try:
               freq       = max(0.0, float(s.frequency) * (s.multiplier or 1))
               wt         = s.waveform_type
               dc_offset  = float(s.dc_offset)
               amplitude  = float(s.amplitude) if wt != "DC" else 0.0
               duty_cycle = float(np.clip(float(s.duty_cycle), 1.0, 99.0)) \
                            if wt in ("Square", "Sawtooth") else 50.0
               mn, mx = self._chan_limits(idx)
               # Custom waveform in "time (ms)" mode: the entered points define
               # the cycle DURATION directly, so derive the repeat rate from
               # their span and ignore the Frequency field.
               # Also a saved point list whose X Unit is time.
               tpts = self._time_points(wt, s)
               if tpts and len(tpts) >= 2:
                   xspan = [float(p[0]) for p in tpts]
                   span_ms = max(xspan) - min(xspan)
                   if span_ms > 0:
                       freq = (1000.0 / span_ms) * (s.multiplier or 1)
           except Exception as e:
               print(f"Channel {idx}: invalid settings, defaulting to 0 V DC: {e}")
               mn, mx = 0.0, 5.0
               wt, freq, amplitude, dc_offset, duty_cycle = "DC", 0.0, 0.0, 0.0, 50.0

           if (getattr(s, 'sweep_enabled', False)
                   and wt in ("Sine", "Square", "Triangular", "Sawtooth")):
               try:
                   f1 = float(s.sweep_f1); f2 = float(s.sweep_f2)
                   stime = float(s.sweep_time)
               except (TypeError, ValueError):
                   f1, f2, stime = 1.0, 100.0, 1.0
               if s.sweep_mode == "Once" and getattr(s, 'sweep_holding', False):
                   # Pass already played: a plain periodic F2 that can repeat
                   # for ever, instead of a buffer that loops back to F1.
                   wv = self._build_waveform(wt, max(f2, 1e-6), amplitude, dc_offset,
                                             mn, mx, ao_sample_rate, duty_cycle)
                   raw_waveforms.append(wv)
                   periods.append(self._period_of(wt, max(f2, 1e-6), ao_sample_rate, wv))
                   continue
               if s.sweep_mode == "Once":
                   once_passes.append(max(stime, 1e-3))
               wv = self._build_sweep_waveform(
                   wt, f1, f2, stime, bool(s.sweep_log), s.sweep_mode,
                   amplitude, dc_offset, mn, mx, ao_sample_rate, duty_cycle)
               periods.append(len(wv))          # one pass is the repeat unit
           else:
               wv = self._build_waveform(wt, freq, amplitude, dc_offset,
                                         mn, mx, ao_sample_rate, duty_cycle,
                                         custom_points=s.custom_points)
               periods.append(self._period_of(wt, freq, ao_sample_rate, wv))
           raw_waveforms.append(wv)

       # All channels must share the same buffer length in a single task.
       # Pad shorter waveforms by tiling (preserves periodicity perfectly);
       # tiling also truncates anything longer than the target.
       if self._burst_armed:
           # The pass is defined by the channels that asked to stop. Using the
           # longest channel instead would let a slow free-running channel
           # stretch the buffer and make the sweep repeat several times before
           # the task ended -- the opposite of "one pass".
           max_len = max(len(w) for w, idx in zip(raw_waveforms, active)
                         if self._channel_stops(self._ch_states[idx]))
       else:
           max_len = self._shared_buffer_len(raw_waveforms, periods)
       padded = []
       for wv in raw_waveforms:
           if len(wv) == max_len:
               padded.append(wv)
           else:
               reps = int(np.ceil(max_len / len(wv)))
               padded.append(np.tile(wv, reps)[:max_len])

       # Detect whether ALL active devices support hardware-timed AO. If any
       # one doesn't, fall back to the software-timed path for everything.
       hw_timed = True
       try:
           for dev in {self._chan_device(idx) for idx in active}:
               try:
                   if not bool(nidaqmx.system.Device(dev).ao_samp_clk_supported):
                       hw_timed = False
                       break
               except Exception:
                   pass  # assume hw-capable if the query fails
       except Exception:
           hw_timed = True

       if hw_timed:
           try:
               self._rebuild_hw(active, padded, ao_sample_rate, max_len)
               self._arm_once_hold(once_passes)
               return
           except _HwTimingUnavailable as e:
               # The capability query passed but the driver refused. Fall
               # through rather than leaving the user with nothing.
               print(f"Function generator: hardware-timed AO unavailable "
                     f"({e}); falling back to software-timed.")
               self._warn_sw_fallback(active, ao_sample_rate, str(e))
       self._rebuild_sw(active, padded, ao_sample_rate)
       self._arm_once_hold(once_passes)

   def _warn_sw_fallback(self, active, ao_sample_rate, reason):
       """Tell the user, in a window rather than only the Log, that the card
       refused hardware-timed output and the much slower software path is
       running instead. Non-modal, since this runs inside a task rebuild
       (sometimes from a timer), and shown once per rate and reason so a
       rebuild loop doesn't stack windows."""
       key = (ao_sample_rate, reason)
       shown = self.__dict__.setdefault("_sw_fallback_warned", set())
       if key in shown:
           return
       shown.add(key)
       too_fast = []
       for dev in sorted({self._chan_device(i) for i in active}):
           mx = self._device_ao_caps(dev)[1]
           if mx and mx < ao_sample_rate:
               too_fast.append(f"{dev}: at most {_rate(mx)} S/s")
       box = QMessageBox(self)
       box.setIcon(QMessageBox.Warning)
       box.setWindowTitle("Function Generator: Software-Timed Output")
       box.setText(
           f"The card refused hardware-timed output at {_rate(ao_sample_rate)} S/s, "
           f"so the output is running software-timed at about {SW_RATE} S/s "
           f"instead.\n\nThat only draws waveforms faithfully up to about "
           f"{SW_RATE // SW_MIN_PTS} Hz.")
       info = ("Set AO Sample Rate (Hz) in DAQ Settings → Expert to a rate "
               "the card supports, then start again.")
       if too_fast:
           info = ("The AO sample rate is above the card's maximum ("
                   + "; ".join(too_fast) + ").\n\n" + info)
       box.setInformativeText(info)
       box.setDetailedText(f"Driver message: {reason}")
       box.setWindowModality(Qt.NonModal)
       box.setAttribute(Qt.WA_DeleteOnClose)
       box.show()
       self._sw_fallback_box = box

   _SHARED_BUF_MAX = 2_000_000    # samples per channel in one shared buffer

   @staticmethod
   def _period_of(waveform_type, freq, sample_rate, wv):
       """Samples after which `wv` repeats exactly: 1 for a constant, the
       rounded period for a periodic buffer (see _build_waveform), else its
       whole length (no shorter repeat, e.g. a period cut at 200 000)."""
       if len(wv) <= 1 or float(np.ptp(wv)) == 0.0:
           return 1
       if waveform_type == "DC" or freq <= 0.0:
           return len(wv)
       p = max(int(round(sample_rate / max(freq, 1e-6))), 1)
       if p * max(1, int(np.ceil(2048 / p))) > 200_000:
           return len(wv)
       return p

   def _shared_buffer_len(self, waveforms, periods):
       """Buffer length for a continuous run of several channels.

       Each buffer repeats every `periods[i]` samples, so any length that is a
       multiple of all of them (their least common multiple, rounded up to at
       least the longest buffer) lets every channel repeat seamlessly. If that
       would be too large, the longest buffer is used and some channels may
       show a small step each time the shared buffer repeats; the Log says so.
       """
       longest = max(len(w) for w in waveforms)
       n = 1
       for p in periods:
           n = n * p // math.gcd(n, p)
           if n > self._SHARED_BUF_MAX:
               print("Function generator: these channels' cycles share no "
                     "practical common length, so some may show a small step "
                     "each time the output buffer repeats "
                     f"(every {longest / self._resolve_ao_sample_rate():.3g} s). "
                     "Frequencies that divide evenly into the AO sample rate avoid it.")
               return longest
       target = n * max(1, -(-longest // n))     # smallest multiple >= longest
       return target if target <= self._SHARED_BUF_MAX else n

   def _arm_once_hold(self, once_passes):
       """After the longest "Once" pass has played, switch those channels to
       a steady F2. The sweep buffer already holds F2 after its pass, so the
       switch lands inside that hold; it restarts the output task, which
       briefly restarts every running channel from the start of its cycle."""
       if not once_passes or not any(s.is_running for s in self._ch_states):
           return
       timer = QTimer(self)
       timer.setSingleShot(True)
       timer.timeout.connect(self._enter_once_hold)
       timer.start(int(max(once_passes) * 1000) + 250)
       self._once_timer = timer

   def _enter_once_hold(self):
       self._once_timer = None
       changed = False
       for s in self._ch_states:
           if (s.is_running and getattr(s, 'sweep_enabled', False)
                   and s.sweep_mode == "Once" and not s.sweep_holding):
               s.sweep_holding = True
               changed = True
       if changed:
           self._teardown_task(zero_outputs=False)
           self._rebuild_task()
           self._refresh_ui_buttons()
           self._update_all_radio_labels()

   def _rebuild_hw(self, active: list[int], waveforms: list[np.ndarray],
                   ao_sample_rate: int, buf_len: int):
       """Start one hardware-timed task per device for the given channels."""
       flat_active, flat_waves, slices = self._group_by_device(active, waveforms)
       with self._burst_lock:
           self._burst_pending = len(slices) if self._burst_armed else 0
       built = []
       task = None
       try:
           for grp_key, start, count in slices:
               task = nidaqmx.Task()
               self._add_ao_chans(task, flat_active[start:start + count])

               burst = bool(self._burst_armed)
               task.timing.cfg_samp_clk_timing(
                   rate=ao_sample_rate,
                   sample_mode=(ni.AcquisitionType.FINITE if burst
                                else ni.AcquisitionType.CONTINUOUS),
                   samps_per_chan=buf_len
               )
               task.out_stream.regen_mode = (
                   ni.RegenerationMode.DONT_ALLOW_REGENERATION if burst
                   else ni.RegenerationMode.ALLOW_REGENERATION)

               if burst:
                   # Runs on a DAQmx driver thread. Emitting a Qt signal is the
                   # only safe thing to do here -- touching tasks or widgets
                   # from this thread is what makes done-event handlers crash.
                   # The signal is emitted only once every device has finished.
                   def _done_cb(task_handle, status, callback_data):
                       with self._burst_lock:
                           if self._burst_pending <= 0:
                               # Already torn down (manual Stop, or every
                               # device already reported). Without this a late
                               # callback would drive the counter negative and
                               # emit a second, spurious completion.
                               return 0
                           self._burst_pending -= 1
                           last = self._burst_pending == 0
                       if last:
                           self.burst_finished.emit()
                       return 0
                   task.register_done_event(_done_cb)

               if count == 1:
                   writer = AnalogSingleChannelWriter(task.out_stream)
                   writer.write_many_sample(flat_waves[start])
               else:
                   writer = AnalogMultiChannelWriter(task.out_stream)
                   writer.write_many_sample(np.vstack(flat_waves[start:start + count]))

               before = self._output_stamp()
               task.start()
               after = self._output_stamp()
               # The buffer as written is what the card now plays: regenerating
               # when continuous, holding its last sample when finite. It
               # started somewhere inside start(), hence both stamps.
               for k in range(count):
                   self._publish_waveform(flat_active[start + k],
                                          flat_waves[start + k],
                                          ao_sample_rate, repeat=not burst,
                                          started_between=(before, after))
               built.append({"task": task, "writer": writer, "start": start,
                             "count": count, "single": count == 1, "daq": grp_key})
               task = None

           self._ao_groups         = built
           self._ao_task           = built[0]["task"] if built else None
           self._ao_writer         = built[0]["writer"] if built else None
           self._sw_mode           = False
           self._active_indices    = flat_active
           self._burst_active      = bool(self._burst_armed)

           ch_labels = ", ".join(
               f"{self._chan_device(i)}/{self.default_settings_output['Channel'].iloc[i]}"
               for i in flat_active
           )
           print(f"Function generator started (hardware-timed, "
                 f"{ao_sample_rate:g} S/s) — {ch_labels}.")
       except Exception as e:
           # Release everything this attempt reserved before deciding what next:
           # a half-built AO task keeps the timing engine and would make the
           # software fallback fail too.
           if task is not None:
               try:
                   task.close()
               except Exception:
                   pass
           for g in built:
               try:
                   g["task"].close()
               except Exception:
                   pass
           self._ao_groups = []
           if isinstance(e, DaqError):
               # A refusal, not a bug — let the caller try the software path.
               # Channel run flags stay set; that attempt owns them now.
               raise _HwTimingUnavailable(str(e).strip().splitlines()[0]) from e
           print(f"Function generator: failed to start AO task: {e}")
           # Roll back running flags for all channels we tried to start
           for idx in active:
               self._ch_states[idx].is_running = False
           self._active_indices = []

   def _rebuild_sw(self, active: list[int], waveforms: list[np.ndarray],
                   ao_sample_rate: int):
       """Start a software-timed (on-demand) task for the given channels."""
       sw_rate   = min(SW_RATE, ao_sample_rate)
       SW_PERIOD = max(1, int(1000 / sw_rate))

       resampled = []
       for wv in waveforms:
           if ao_sample_rate != sw_rate and len(wv) > 1:
               indices = np.linspace(0, len(wv) - 1,
                                     max(int(len(wv) * sw_rate / ao_sample_rate), 2))
               wv = wv[np.round(indices).astype(int)]
           resampled.append(wv)

       flat_active, flat_waves, slices = self._group_by_device(active, resampled)
       built = []
       task = None
       try:
           for grp_key, start, count in slices:
               task = nidaqmx.Task()
               self._add_ao_chans(task, flat_active[start:start + count])
               writer = (AnalogSingleChannelWriter(task.out_stream) if count == 1
                         else AnalogMultiChannelWriter(task.out_stream))
               task.start()
               built.append({"task": task, "writer": writer, "start": start,
                             "count": count, "single": count == 1, "daq": grp_key})
               task = None

           self._ao_groups      = built
           self._ao_task        = built[0]["task"] if built else None
           self._ao_writer      = built[0]["writer"] if built else None
           self._sw_mode        = True
           self._active_indices = flat_active
           self._sw_waveforms   = flat_waves
           self._sw_idx         = 0
           # One pass == the longest resampled channel. Shorter channels wrap
           # inside it, matching the hardware path where every channel shares
           # one buffer length.
           self._sw_pass_len    = max((len(w) for w in flat_waves), default=0)
           self._burst_active   = bool(self._burst_armed)

           self._sw_timer = QTimer(self)
           self._sw_timer.setInterval(SW_PERIOD)
           self._sw_timer.timeout.connect(self._sw_write_sample)
           self._sw_timer.start()

           ch_labels = ", ".join(
               f"{self._chan_device(i)}/{self.default_settings_output['Channel'].iloc[i]}"
               for i in flat_active
           )
           # Worth stating the ceiling, not just the rate: above
           # sw_rate / SW_MIN_PTS the output is no longer the requested shape.
           print(f"Function generator started (software-timed, ~{sw_rate:g} S/s, "
                 f"faithful to about {sw_rate / SW_MIN_PTS:g} Hz) — {ch_labels}.")
       except Exception as e:
           print(f"Function generator: failed to start AO task (software-timed): {e}")
           if task is not None:
               try:
                   task.close()
               except Exception:
                   pass
           for g in built:
               try:
                   g["task"].close()
               except Exception:
                   pass
           self._ao_groups = []
           for idx in active:
               self._ch_states[idx].is_running = False
           self._active_indices = []

   # ------------------------------------------------------------------
   # Timer callbacks
   # ------------------------------------------------------------------

   def _sw_write_sample(self):
       """Periodic callback — write one sample per active channel, to each
       device's on-demand task separately."""
       if not self._ao_groups:
           return
       try:
           for g in self._ao_groups:
               start, count = g["start"], g["count"]
               if g["single"]:
                   wv = self._sw_waveforms[start]
                   v  = float(wv[self._sw_idx % len(wv)])
                   g["writer"].write_one_sample(v)
                   self._publish_value(self._active_indices[start], v)
               else:
                   vals = np.empty(count, dtype=np.float64)
                   for k in range(count):
                       wv = self._sw_waveforms[start + k]
                       vals[k] = float(wv[self._sw_idx % len(wv)])
                   g["writer"].write_one_sample(vals)
                   for k in range(count):
                       self._publish_value(self._active_indices[start + k],
                                           float(vals[k]))
           self._sw_idx += 1
           # Run-once: the pass ends when the longest channel has played out.
           # Checked AFTER the write so the final sample is actually driven.
           if self._burst_active and self._sw_idx >= self._sw_pass_len:
               self._sw_timer.stop()
               self.burst_finished.emit()
       except Exception as e:
           print(f"Function generator: software-timed write error: {e}")
           # Try to leave the outputs at rest rather than wherever the last
           # write left them; teardown logs it if the device refuses.
           self._teardown_task(zero_outputs=True)
           for s in self._ch_states:
               s.is_running = False
           self._refresh_ui_buttons()
           self._update_all_radio_labels()
           self.generation_stopped.emit()

   # ------------------------------------------------------------------
   # Radio label helpers
   # ------------------------------------------------------------------

   def _ch_display_name(self, idx):
       """Friendly name for an AO channel radio button: the channel's Device
       Name when set, otherwise the physical channel id (e.g. 'ao0')."""
       df = self.default_settings_output
       try:
           nm = df['Device Name'].iloc[idx]
           s = "" if nm is None else str(nm).strip()
           if s and s.lower() != 'nan':
               return s
       except Exception:
           pass
       try:
           return str(df['Channel'].iloc[idx])
       except Exception:
           return f"ao{idx}"

   def _load_custom_functions(self):
       """Read DEFINED FG custom functions from the settings file.

       Returns an ordered dict {name: spec}. Only entries that have a name AND
       usable content are included, so blank/unsaved slots never appear in the
       dropdown. spec is {"kind": "waveform", "points": [...], "x_unit": str}
       or {"kind": "math", "expr": str}."""
       funcs = {}
       try:
           import os
           import pandas as pd
           path = _fg_settings_path()
           if not os.path.isfile(path):
               return funcs
           xls = pd.ExcelFile(path)
           if "app_fg_functions" not in xls.sheet_names:
               return funcs
           df = pd.read_excel(xls, sheet_name="app_fg_functions").fillna("")
           for _, row in df.iterrows():
               name = str(row.get("Name", "")).strip()
               if not name or name in funcs:
                   continue
               kind = str(row.get("Type", "")).strip().lower()
               if kind == "waveform":
                   pts = _fg_parse_points(str(row.get("Points", "")))
                   if pts:
                       funcs[name] = {"kind": "waveform", "points": pts,
                                      "x_unit": str(row.get("X Unit", "")).strip()}
               elif kind == "math":
                   expr = str(row.get("Expression", "")).strip()
                   if expr:
                       funcs[name] = {"kind": "math", "expr": expr}
       except Exception as e:
           print(f"Function generator: could not load custom functions: {e}")
       return funcs

   def _fill_waveform_combo(self):
       """(Re)fill the waveform dropdown: built-ins, then the functions from
       the settings file, which are marked for the "(from settings file)" note."""
       combo = self.waveform_type_var
       combo.clear()
       combo.addItems(self._BASE_WAVEFORMS)
       for name in self._custom_funcs:
           combo.addItem(name)
           combo.setItemData(combo.count() - 1, True, _FROM_SETTINGS_ROLE)
           combo.setItemData(combo.count() - 1, "Saved in DAQ Settings → App "
                             "Settings → FG Custom Functions.", Qt.ToolTipRole)
       # Let the popup grow past the combo's width so the notes aren't cut off.
       view = combo.view()
       view.setMinimumWidth(view.sizeHintForColumn(0) + 2 * view.frameWidth()
                            + view.verticalScrollBar().sizeHint().width())

   def _reload_custom_functions_into_combo(self):
       """Re-read custom functions and refresh the dropdown, preserving the
       current selection when still available. Called when the dialog is shown
       so functions saved in Settings appear without restarting."""
       if not hasattr(self, "waveform_type_var"):
           return
       new = self._load_custom_functions()
       if new == self._custom_funcs:
           return
       self._custom_funcs = new
       cur = self.waveform_type_var.currentText()
       self.waveform_type_var.blockSignals(True)
       self._fill_waveform_combo()
       idx = self.waveform_type_var.findText(cur)
       self.waveform_type_var.setCurrentIndex(idx if idx >= 0 else 0)
       self.waveform_type_var.blockSignals(False)

   def showEvent(self, event):
       super().showEvent(event)
       self._reload_custom_functions_into_combo()

   def _update_radio_label(self, ch_idx: int, running: bool):
       if ch_idx >= len(self._ch_radios):
           return
       self._ch_radios[ch_idx].setText(("▶ " if running else "") + self._ch_display_name(ch_idx))

   def _update_all_radio_labels(self):
       for i, s in enumerate(self._ch_states):
           self._update_radio_label(i, s.is_running)

   # ------------------------------------------------------------------
   # Publishing to the main window
   # ------------------------------------------------------------------

   def _ao_name(self, idx):
       """Full physical name of AO row `idx`, e.g. 'Dev1/ao0'."""
       ch = str(self.default_settings_output['Channel'].iloc[idx]).strip()
       return f"{self._chan_device(idx)}/{ch}"

   def _publish_value(self, idx, value):
       if self._main_window is not None:
           self._main_window.set_output_value(self._ao_name(idx), value)

   def _output_stamp(self):
       """A moment stamp from the main window (None when standalone)."""
       if self._main_window is None:
           return None
       return self._main_window.output_stamp()

   def _publish_waveform(self, idx, samples, rate, repeat, started_between):
       if self._main_window is not None:
           self._main_window.set_output_waveform(self._ao_name(idx), samples,
                                                 rate, repeat, started_between)

   def _publish_release(self, idx):
       if self._main_window is not None:
           self._main_window.release_output(self._ao_name(idx))

   # ------------------------------------------------------------------
   # Public-facing properties
   # ------------------------------------------------------------------

   def lock_for_ct(self, locked: bool):
       """Called by CustomTriggers to take/release ownership of generation."""
       self._ct_locked = locked
       tip = "Custom Triggers controls generation" if locked else ""
       self._refresh_ui_buttons()
       self.start_button.setToolTip(tip)
       self.stop_button.setToolTip(tip)
       self.stop_all_button.setToolTip(tip or "Stop every running channel.")

   @property
   def is_running(self) -> bool:
       return any(s.is_running for s in self._ch_states)

   def safe_close_ao(self):
       self._teardown_task(zero_outputs=True)
       for s in self._ch_states:
           s.is_running = False

   # ------------------------------------------------------------------
   # Close
   # ------------------------------------------------------------------

   def reject(self):
       # Esc. Refused without a message while generating, like ✕ below.
       if self.is_running:
           return
       super().reject()

   def closeEvent(self, event):
       # While a channel is generating the window can be minimized but not
       # closed, so running outputs are never left without a visible way to
       # stop them. (App shutdown stops the outputs first, so it isn't held.)
       if self.is_running:
           event.ignore()
           msg = ("A channel is still generating. Stop it (Stop or Stop All) "
                  "before closing, or minimize the window to keep it running.")
           if self._ct_locked:
               msg = ("Custom Triggers is driving the outputs. Stop it there "
                      "before closing, or minimize this window.")
           QMessageBox.information(self, "Function Generator", msg)
           return
       if self.parent() is None:
           self.safe_close_ao()
           QApplication.instance().quit()
           event.accept()
       else:
           self.hide()
           event.ignore()


# ---------------------------------------------------------------------------
# Custom-function point editor
# ---------------------------------------------------------------------------

class _CustomFunctionDialog(QDialog):
    """Editor for a custom periodic waveform defined by (x, y) points.

    X is the position within one cycle, entered in the chosen unit (cycle /
    % / degree / time-ms); Y is the output voltage. A live preview shows the
    interpolated cycle. Save returns the cleaned point list and the unit.
    """

    _DEFAULT = [(0.0, 0.0), (0.25, 2.5), (0.5, 5.0), (0.75, 2.5), (1.0, 0.0)]

    # unit key -> (axis label, hard X max for zoom; None = unbounded)
    _X_UNITS = {
        "cycle":  ("Cycle (0–1)",      1.0),
        "%":      ("Percent (0–100)",  100.0),
        "degree": ("Degrees (0–360)",  360.0),
        "time":   ("Time (ms)",        None),
    }

    def __init__(self, points, x_unit, min_v, max_v, ch_name, parent=None,
                 y_unit="V", range_text=None):
        super().__init__(parent)
        self.setWindowTitle(f"Custom Function — {ch_name}")
        self._min_v = float(min_v)
        self._max_v = float(max_v)
        # The channel's own unit: the points are absolute output levels, so on a
        # current channel this column is amps, and labelling it volts would
        # invite values three orders of magnitude out.
        self._y_unit = str(y_unit or "V")
        self.resize(660, 400)

        pts = list(points) if points and len(points) >= 2 else list(self._DEFAULT)
        self._points = [(float(x), float(y)) for x, y in pts]

        outer   = QVBoxLayout(self)
        content = QHBoxLayout()
        outer.addLayout(content)

        # ── Left: unit selector + editable points table ──────────────────
        left = QVBoxLayout()

        unit_row = QHBoxLayout()
        unit_row.addWidget(QLabel("X unit:"))
        self.unit_combo = QComboBox()
        self.unit_combo.addItems(list(self._X_UNITS.keys()))
        if x_unit in self._X_UNITS:
            self.unit_combo.setCurrentText(x_unit)
        self.unit_combo.currentTextChanged.connect(lambda *_: self._on_unit_changed())
        unit_row.addWidget(self.unit_combo)
        unit_row.addStretch(1)
        left.addLayout(unit_row)

        left.addWidget(QLabel(
            "Points define one cycle. Two points at the same X make an instant\n"
            "jump (e.g. a square). For cycle/%/degree the cycle repeats at the\n"
            "Frequency setting; for time (ms) the points' span sets the period."
        ))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["X", f"Y ({self._y_unit})"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumWidth(230)
        left.addWidget(self.table)

        row_btns = QHBoxLayout()
        add_btn = QPushButton("Add Row")
        del_btn = QPushButton("Remove Row")
        add_btn.clicked.connect(self._add_row)
        del_btn.clicked.connect(self._remove_row)
        row_btns.addWidget(add_btn)
        row_btns.addWidget(del_btn)
        left.addLayout(row_btns)

        rng = QLabel(range_text if range_text is not None else
                     f"Output is clipped to the channel range: "
                     f"{self._min_v:g} … {self._max_v:g} {self._y_unit}")
        rng.setStyleSheet("color: #666;")
        rng.setWordWrap(True)
        left.addWidget(rng)
        content.addLayout(left)

        # ── Right: live preview (pyqtgraph, light theme) ─────────────────
        self._pg = None
        try:
            import pyqtgraph as pg
            self._pg = pg
            self._plot = pg.PlotWidget()
            self._plot.setBackground('w')                 # light background
            self._plot.setLabel('left', self._y_unit)
            self._plot.showGrid(x=True, y=True, alpha=0.25)
            for ax_name in ('left', 'bottom'):
                ax = self._plot.getAxis(ax_name)
                ax.setPen('#444444')
                try:
                    ax.setTextPen('#444444')              # newer pyqtgraph
                except Exception:
                    pass
            self._plot.addLine(y=self._min_v, pen=pg.mkPen('#888', style=Qt.DashLine))
            self._plot.addLine(y=self._max_v, pen=pg.mkPen('#888', style=Qt.DashLine))
            self._curve = self._plot.plot([], [], pen=pg.mkPen('#2980b9', width=2))
            self._marks = self._plot.plot([], [], pen=None, symbol='o',
                                          symbolBrush='#e74c3c', symbolSize=7)
            content.addWidget(self._plot, 1)
        except Exception:
            self._pg = None
            content.addWidget(QLabel("Preview unavailable\n(pyqtgraph not found)"), 1)

        # ── Bottom: Save / Cancel ─────────────────────────────────────────
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._on_save)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)

        self._populate(self._points)
        self.table.itemChanged.connect(lambda *_: self._refresh_plot())
        self._apply_axis_limits()
        self._refresh_plot()

    # -- axis / unit ----------------------------------------------------
    def get_unit(self):
        return self.unit_combo.currentText()

    def _apply_axis_limits(self):
        """Set the X-axis label and clamp zoom: Y to the channel voltage range,
        X to the unit's max (cycle 1 / % 100 / degree 360); time is unbounded."""
        unit = self.unit_combo.currentText()
        label, xmax = self._X_UNITS.get(unit, ("X", None))
        self.table.setHorizontalHeaderLabels([f"X ({unit})",
                                              f"Y ({self._y_unit})"])
        if self._pg is None:
            return
        self._plot.setLabel('bottom', label)
        vb = self._plot.getViewBox()
        self._plot.setYRange(self._min_v, self._max_v, padding=0.05)
        if xmax is not None:
            self._plot.setXRange(0.0, xmax, padding=0.02)
            vb.setLimits(xMin=0.0, xMax=xmax, yMin=self._min_v, yMax=self._max_v)
        else:
            vb.setLimits(xMin=None, xMax=None, yMin=self._min_v, yMax=self._max_v)
            self._plot.enableAutoRange(axis='x')

    def _on_unit_changed(self):
        self._apply_axis_limits()
        self._refresh_plot()

    # -- table helpers --------------------------------------------------
    def _append_row(self, x=0.0, y=0.0):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(f"{x:g}"))
        self.table.setItem(r, 1, QTableWidgetItem(f"{y:g}"))

    def _populate(self, pts):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for x, y in pts:
            self._append_row(x, y)
        self.table.blockSignals(False)

    def _add_row(self):
        n = self.table.rowCount()
        r = self.table.currentRow()
        if r < 0:
            r = n - 1                      # nothing selected → after the last row
        insert_at = r + 1

        def xval(i):
            it = self.table.item(i, 0) if 0 <= i < self.table.rowCount() else None
            try:
                return float(it.text())
            except (ValueError, AttributeError):
                return None

        x_sel  = xval(r)
        x_next = xval(insert_at)
        if x_sel is not None and x_next is not None:
            nx = (x_sel + x_next) / 2.0    # land between the two neighbours
        elif x_sel is not None:
            nx = x_sel + 0.1
        else:
            nx = 0.0

        self.table.blockSignals(True)
        self.table.insertRow(insert_at)
        self.table.setItem(insert_at, 0, QTableWidgetItem(f"{nx:g}"))
        self.table.setItem(insert_at, 1, QTableWidgetItem("0"))
        self.table.blockSignals(False)
        self.table.selectRow(insert_at)
        self._refresh_plot()

    def _remove_row(self):
        r = self.table.currentRow()
        if r < 0:
            r = self.table.rowCount() - 1
        if r >= 0:
            self.table.removeRow(r)
        self._refresh_plot()

    def _read_points(self):
        pts = []
        for r in range(self.table.rowCount()):
            xi = self.table.item(r, 0)
            yi = self.table.item(r, 1)
            if xi is None or yi is None:
                continue
            try:
                pts.append((float(xi.text()), float(yi.text())))
            except (ValueError, AttributeError):
                continue
        return pts

    # -- preview --------------------------------------------------------
    def _refresh_plot(self):
        if self._pg is None:
            return
        pts = self._read_points()
        if len(pts) < 2:
            self._curve.setData([], [])
            self._marks.setData([], [])
            return
        arr = np.array(pts, dtype=np.float64)
        arr = arr[np.argsort(arr[:, 0], kind='stable')]   # equal-x keep entry order
        xr, yr = arr[:, 0].copy(), arr[:, 1]
        if xr[-1] <= xr[0]:
            self._curve.setData([], [])
            self._marks.setData([], [])
            return
        # Nudge coincident X so interpolation renders a vertical edge.
        eps = max(xr[-1] - xr[0], 1.0) * 1e-9
        for i in range(1, len(xr)):
            if xr[i] <= xr[i - 1]:
                xr[i] = xr[i - 1] + eps
        xi = np.linspace(xr[0], xr[-1], 400)
        yi = np.clip(np.interp(xi, xr, yr), self._min_v, self._max_v)
        self._curve.setData(xi, yi)
        self._marks.setData(arr[:, 0], np.clip(yr, self._min_v, self._max_v))

    # -- save -----------------------------------------------------------
    def _on_save(self):
        pts = self._read_points()
        xs, _ = FunctionGeneratorDialog._normalized_custom_points(pts)
        if xs is None:
            QMessageBox.warning(
                self, "Invalid Points",
                "Enter at least two points spanning a range of X "
                "(points may share an X to make an instant jump)."
            )
            return
        # For bounded units (cycle/%/degree) the points define ONE cycle, so X
        # should stay within 0..max. Out-of-range values still work (they get
        # normalized into the single cycle) but won't all be visible on the
        # preview, so confirm before saving.
        unit = self.unit_combo.currentText()
        _, xmax = self._X_UNITS.get(unit, (None, None))
        if xmax is not None:
            raw = [p[0] for p in pts]
            if max(raw) > xmax + 1e-9 or min(raw) < -1e-9:
                resp = QMessageBox.question(
                    self, "X outside one cycle",
                    f"These points define ONE cycle, so X should be within "
                    f"0–{xmax:g} ({unit}).\n\nSome X values are outside that range. "
                    f"They'll be squeezed into the single cycle and may sit off the "
                    f"preview.\n\nSave anyway?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if resp != QMessageBox.Yes:
                    return
        arr = np.array(pts, dtype=np.float64)
        order = np.argsort(arr[:, 0], kind='stable')   # keep equal-x entry order
        arr = arr[order]
        self._points = [(float(x), float(y)) for x, y in arr]
        self.accept()

    def get_points(self):
        return self._points


if __name__ == "__main__":
   import pandas as pd

   dummy_output = pd.DataFrame([
       {'Channel': 'ao0', 'Min': 0.0, 'Max': 5.0},
       {'Channel': 'ao1', 'Min': 0.0, 'Max': 5.0},
   ])

   dlg = FunctionGeneratorDialog(
       selected_daq='Dev1',
       default_settings_output=dummy_output,
       sample_rate=10000,
   )
   dlg.show()
   sys.exit(_standalone_app.exec_())


# ---------------------------------------------------------------------------
# Apps-bar registration (see DAQ_AppRegistry.py)
# ---------------------------------------------------------------------------

def build(ctx, parent):
    """Positional signature, unchanged — kept here rather than in the engine."""
    return FunctionGeneratorDialog(
        ctx.selected_daq, ctx.output_settings, ctx.sample_rate,
        ao_sample_rate=ctx.ao_sample_rate, parent=parent,
        main_window=ctx.main_window,
    )


APP_SPEC = {
    'id':    'function_generator',
    'label': 'Function Generator',
    'cls':   'FunctionGeneratorDialog',
    'build': build,
    'requires_daq_hw': True,
    # Deliberately NOT requires_daq_stopped: generating while acquiring is a
    # normal way to use this, and the original code left its button live during
    # a run.
    'requires_daq_stopped': False,
    # With no output channel selected there is nothing to generate on, so
    # opening is refused with a prompt pointing to Settings.
    'requires_ao_channels': True,
    'claims': {'ao'},
}
