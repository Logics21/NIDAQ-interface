
"""
DAQ_AppBase.py
--------------
Shared foundation for apps that drive analog output and run a test worker.

Extracted from apps that had grown copies of the same helpers. The point is not line count — for two apps it is
roughly break-even — it is that a copy can silently drift from its original.
That already happened once: one app called a misspelled main-window method and,
because the call was guarded by hasattr, it failed silently and no AO value ever
reached the plot. With one implementation, and calls made directly rather than
behind hasattr, that class of bug cannot recur or hide.

Members deliberately keep the leading-underscore names the apps already used,
so subclasses call them exactly as before.

Subclass hooks (all optional, all no-ops by default):
    _extra_lock()             extra main-window holds to take when shown
    _extra_unlock()           undo of the above
    _lock_axis_controls()     take a plot-selection hold (lock_plot_selection)
    _unlock_axis_controls()   default releases the hold owned by APP_NAME
    _extra_shutdown()         hardware to release beyond zeroing AO and
                              resetting the DO lines written via _do_write_line
    _release_blocked_workers()  wake a worker parked on an Event, for Force Stop
    _on_close_cleanup()       app-specific teardown inside closeEvent
"""

import threading
import traceback

import numpy as np
import pandas as pd
import nidaqmx
from nidaqmx.stream_writers import AnalogSingleChannelWriter

from PyQt5.QtWidgets import (
    QDialog, QGroupBox, QLabel, QFrame, QMessageBox, QWhatsThis
)
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QEvent, QTimer

# DAQ_Settings owns the channel-type tables (which nidaqmx call opens a channel
# of each type, and what unit its range is in), so the dispatch lives there
# rather than being duplicated per app.
from DAQ_Settings import add_ao_channel, row_channel_type


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def write_dc(selected_daq, channel_str, value, min_v, max_v, type_label):
    """Write one clamped DC level to an AO channel and close the task.

    `type_label` is the row's 'Output Type' ('Voltage', 'Current'), which
    decides the nidaqmx call. `value`, min_v and max_v are all in that type's
    unit — volts for a voltage output, amps for a current one — so a 4-20 mA
    channel is driven in amps, not volts. It is a required argument rather than
    a defaulted one so a call site cannot silently keep driving volts into a
    current card.
    """
    v = float(np.clip(value, min_v, max_v))
    with nidaqmx.Task() as t:
        add_ao_channel(t, f"{selected_daq}/{channel_str}", type_label,
                       min_val=min_v, max_val=max_v)
        AnalogSingleChannelWriter(t.out_stream).write_one_sample(v)


def safe_str(val, fallback=''):
    """Convert a DataFrame cell to string, treating NaN/None as fallback."""
    if val is None:
        return fallback
    try:
        if pd.isna(val):
            return fallback
    except Exception:
        pass
    s = str(val).strip()
    return s if s else fallback


def hline():
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setFrameShadow(QFrame.Sunken)
    return line


class GroupBox(QGroupBox):
    """QGroupBox that can float a bold label, or an arbitrary widget, to the
    right on its title line.

    set_corner_text shows the AO channel / device name (e.g. "ao0  (Supply)")
    aligned with the section title. set_corner_widget parks an interactive
    widget there instead.
    """

    def __init__(self, title, parent=None):
        super().__init__(title, parent)
        self._corner_label = QLabel("", self)
        self._corner_label.setStyleSheet("font-weight: bold;")
        self._corner_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._corner_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._corner_label.hide()
        self._corner_widget = None

    def set_corner_text(self, text):
        self._corner_label.setText(text or "")
        self._corner_label.setVisible(bool(text))
        self._reposition_corner()

    def set_corner_widget(self, widget):
        """Park an interactive widget on the title line, right aligned. The
        group's top margin is widened so it does not overlap the first row."""
        self._corner_widget = widget
        widget.setParent(self)
        widget.raise_()
        h = widget.sizeHint().height()
        lay = self.layout()
        if lay is not None:
            m = lay.contentsMargins()
            lay.setContentsMargins(m.left(), max(m.top(), h + 4),
                                   m.right(), m.bottom())
        self._reposition_corner()

    def _reposition_corner(self):
        margin = 10
        self._corner_label.adjustSize()
        x = self.width() - self._corner_label.width() - margin
        self._corner_label.move(max(margin, x), 0)
        self._corner_label.raise_()
        w = self._corner_widget
        if w is not None:
            w.adjustSize()
            x = self.width() - w.width() - margin
            w.move(max(margin, x), 0)
            w.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reposition_corner()


# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------

class AppSignals(QObject):
    """Signals every AO test dialog needs.

    Qt signals must exist on the class, so an app that needs more subclasses
    this and adds them:

        class _MySignals(AppSignals):
            my_extra_sig = pyqtSignal(bool)
    """
    status_changed  = pyqtSignal(str)
    enable_run      = pyqtSignal(bool)
    test_finished   = pyqtSignal()
    stop_daq_sig    = pyqtSignal()   # fires on UI thread to stop the DAQ task
    controls_unlock = pyqtSignal()   # fires on UI thread to re-enable controls


# ---------------------------------------------------------------------------
# Base dialog
# ---------------------------------------------------------------------------

class AOTestDialog(QDialog):
    """Base for dialogs that drive AO and run a background test worker."""

    SIGNALS_CLASS = AppSignals

    # Shown on the main window's Run/Stop while this dialog is open.
    APP_NAME = "this app"

    def __init__(self, main_window, default_settings_output, default_settings_input,
                 default_settings_dig, selected_daq, sample_rate, parent=None,
                 title=None):
        super().__init__(parent, Qt.Window)
        if title:
            self.setWindowTitle(title)
        if callable(getattr(self, "_open_help", None)):
            # The title-bar "?" opens this app's guide (see event()). Windows
            # draws that button only on a window without Minimize/Maximize,
            # so those are left out.
            self.setWindowFlags(Qt.Window | Qt.WindowTitleHint
                                | Qt.WindowSystemMenuHint
                                | Qt.WindowCloseButtonHint
                                | Qt.WindowContextHelpButtonHint)
        else:
            self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)

        self.main_window             = main_window
        self.default_settings_output = default_settings_output
        self.default_settings_input  = default_settings_input
        self.default_settings_dig    = default_settings_dig
        self.selected_daq            = selected_daq
        self.sample_rate             = float(sample_rate) if sample_rate else 1000.0

        self._is_running    = False
        self._abort         = False
        self._worker_thread = None
        # DO lines this app has written through _do_write_line, as
        # {line: device}. Only these are de-energized on Force Stop / Close,
        # so lines the app never touched (another app's, or one set by hand
        # in the main window) are left as they are.
        self._do_written    = {}
        self._do_lock       = threading.Lock()

        self._signals = self.SIGNALS_CLASS()
        self._signals.status_changed.connect(self._on_status_changed)
        self._signals.stop_daq_sig.connect(self._stop_daq)

    def event(self, e):
        """A click on the title-bar "?" opens the app's guide instead of
        Qt's What's This mode (per-widget hints, which these apps don't
        have)."""
        if (e.type() == QEvent.EnterWhatsThisMode
                and callable(getattr(self, "_open_help", None))):
            QWhatsThis.leaveWhatsThisMode()
            # Qt sends this to every open window, not just the one whose "?"
            # was clicked; that one is the active window (the click
            # activates it). Checked after this event returns, once any
            # pending activation has been processed, so the guide also opens
            # on top.
            QTimer.singleShot(0, self._open_help_if_active)
            return True
        return super().event(e)

    def _open_help_if_active(self):
        if self.isActiveWindow():
            self._open_help()

    # ------------------------------------------------------------------
    # AO row helpers
    # ------------------------------------------------------------------

    def _ao_limits(self, row):
        """(min_val, max_val) for an AO row, with a sane fallback.

        The workbook's 'Min'/'Max' are in the unit named by its 'Range Unit',
        which is volts for a voltage output and amps for a current one. These
        feed nidaqmx min_val/max_val, which expect that same unit.
        """
        try:
            min_v = float(row.get('Min', 0.0))
            max_v = float(row.get('Max', 5.0))
        except (TypeError, ValueError):
            min_v, max_v = 0.0, 5.0
        if max_v <= min_v:
            min_v, max_v = 0.0, 5.0
        return min_v, max_v

    def _ao_type(self, row):
        """Output type a row names ('Voltage', 'Current'), else the default.

        Mirrors _ao_limits/_ao_device: the row is the authority, so nothing
        here assumes the card is a voltage card.
        """
        return row_channel_type(row, 'ao')

    def _ao_device(self, row):
        """Device/module a row lives on (its own 'DAQ'), else selected_daq."""
        try:
            v = row.get('DAQ')
            s = "" if v is None else str(v).strip()
            if s and s.lower() != 'nan':
                return s
        except Exception:
            pass
        return self.selected_daq

    # ------------------------------------------------------------------
    # Publishing AO to the main window
    # ------------------------------------------------------------------
    # The main window measures an AO channel that has an internal readback
    # channel and estimates every other one per sample from what its driver
    # publishes, so every AO write is published, unthrottled.

    def _ao_name(self, row):
        """Full physical name of an AO row, e.g. 'Dev1/ao0'."""
        return f"{self._ao_device(row)}/{safe_str(row.get('Channel'), '')}"

    def _publish_output(self, row, value):
        """An on-demand write of `value` to this row's channel just happened."""
        if self.main_window is not None:
            self.main_window.set_output_value(self._ao_name(row), value)

    def _output_stamp(self):
        """A moment stamp from the main window, for _publish_waveform's
        started_between; None without a main window."""
        if self.main_window is None:
            return None
        return self.main_window.output_stamp()

    def _publish_waveform(self, row, samples, rate, repeat, started_between):
        """A hardware-timed buffer just started on this row's channel.
        `started_between` = (_output_stamp() before the task's start(),
        _output_stamp() after it)."""
        if self.main_window is not None:
            self.main_window.set_output_waveform(self._ao_name(row), samples,
                                                 rate, repeat, started_between)

    def _release_output(self, row):
        """This app stops describing the row's channel; its value holds."""
        if self.main_window is not None:
            self.main_window.release_output(self._ao_name(row))

    def _read_gauge_from_rb(self, rb_idx, n_avg=20):
        """Mean of the latest n_avg samples for rb_idx from the main ring buffer.

        Read through the ring buffer rather than opening a task, because the
        main acquisition task already owns those channels and a second reader
        would fail with -50103.
        """
        mw = self.main_window
        if mw is None or not getattr(mw, 'continue_running', False):
            return None
        try:
            tail = mw.rb_tail(rb_idx, n_avg)
            if tail is None or len(tail) == 0:
                return None
            return float(np.mean(tail))
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Main window lock / unlock
    # ------------------------------------------------------------------

    def _lock_main_window(self):
        """Apply this app's hold on the main window when it is shown.

        Run/Stop and the other apps are gated by the registry from this app's
        APP_SPEC (claims, locks_run_stop), so only the plot-side locks are
        applied here, through the hooks below.
        """
        mw = self.main_window
        if mw is None:
            return
        mw.refresh_app_availability()
        self._extra_lock()
        self._lock_axis_controls()

    def _unlock_main_window(self):
        mw = self.main_window
        if mw is None:
            return
        mw.refresh_app_availability()
        self._extra_unlock()
        self._unlock_axis_controls()

    # Hooks — override as needed.
    def _extra_lock(self):    pass
    def _extra_unlock(self):  pass
    def _lock_axis_controls(self):   pass

    def _unlock_axis_controls(self):
        """Release any plot-selection hold this app took (lock_plot_selection
        with APP_NAME as owner)."""
        if self.main_window is not None:
            self.main_window.unlock_plot_selection(self.APP_NAME)

    def showEvent(self, event):
        # Every time the dialog is shown, not only when it is first built:
        # closing hides it and releases the locks, so reopening must take
        # them again.
        super().showEvent(event)
        self._lock_main_window()

    # ------------------------------------------------------------------
    # DAQ task control
    # ------------------------------------------------------------------

    def _stop_daq(self):
        """Stop the main DAQ task. Runs on the UI thread via stop_daq_sig.

        This app's locks are held by the main window (registry gating and
        lock_plot_selection), so they survive the stop on their own.
        """
        if self.main_window is not None:
            self.main_window.stop_task()

    # ------------------------------------------------------------------
    # Status / abort / shutdown
    # ------------------------------------------------------------------

    def _on_status_changed(self, text):
        self._status_label.setText(text)

    def _force_stop(self):
        if not self._is_running:
            return
        self._abort = True
        # Wake anything parked on an Event, or Force Stop cannot reach the worker.
        self._release_blocked_workers()
        self._signals.status_changed.emit("Aborting… please wait")
        threading.Thread(target=self._safe_shutdown, daemon=True).start()
        self._signals.stop_daq_sig.emit()

    def _release_blocked_workers(self):
        pass

    def _safe_shutdown(self):
        """Zero every configured AO channel, de-energize the DO lines this app
        wrote (see _do_write_line), then run app-specific teardown.

        All AO channels, not only the ones this app drove: the main app will
        not start while any AO is left running, so they are reset by default.

        Called on close AND on force-stop. Safe whether or not the worker is
        still alive — worst case is a brief task conflict, which is caught.
        """
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)

        ao_df = self.default_settings_output
        if ao_df is not None:
            for _, row in ao_df.iterrows():
                ch = safe_str(row.get('Channel'), '')
                if not ch:
                    continue
                min_v, max_v = self._ao_limits(row)
                zero = float(np.clip(0.0, min_v, max_v))
                try:
                    write_dc(self._ao_device(row), ch, zero, min_v, max_v,
                             self._ao_type(row))
                    self._publish_output(row, zero)
                except Exception:
                    print(f"{self.APP_NAME} shutdown: could not zero AO {ch}:\n"
                          + traceback.format_exc())

        self._reset_written_do()
        self._extra_shutdown()

    # ------------------------------------------------------------------
    # Digital outputs
    # ------------------------------------------------------------------

    def _do_write_line(self, device, channel_str, state):
        """Write one DO line and remember it for shutdown.

        Raises whatever nidaqmx raises; the caller decides how to report it.
        The line is recorded before the write, so a write that fails part
        way is still reset on shutdown.
        """
        with self._do_lock:
            self._do_written[channel_str] = device
        with nidaqmx.Task() as t:
            t.do_channels.add_do_chan(f"{device}/{channel_str}")
            t.write(bool(state))
        mw = self.main_window
        if mw is not None and hasattr(mw, 'notify_digital_state'):
            mw.notify_digital_state(channel_str, bool(state))

    def _reset_written_do(self):
        """De-energize (write False) every DO line this app wrote, then
        forget them. Lines it never wrote are not touched."""
        with self._do_lock:
            lines = list(self._do_written.items())
            self._do_written.clear()
        for ch, dev in lines:
            try:
                with nidaqmx.Task() as t:
                    t.do_channels.add_do_chan(f"{dev}/{ch}")
                    t.write(False)
                mw = self.main_window
                if mw is not None and hasattr(mw, 'notify_digital_state'):
                    mw.notify_digital_state(ch, False)
            except Exception:
                print(f"{self.APP_NAME} shutdown: could not de-energize DO {ch}:\n"
                      + traceback.format_exc())

    def _extra_shutdown(self):
        pass

    # ------------------------------------------------------------------
    # Close
    # ------------------------------------------------------------------

    def closeEvent(self, event):
        """Refuse to close mid-test; otherwise release hardware and hide.

        These dialogs hide rather than destroy, so state survives reopening.
        """
        if self._is_running:
            QMessageBox.warning(
                self, "Test Running",
                "A test is in progress.\nUse Force Stop to abort, then close."
            )
            event.ignore()
            return
        self._safe_shutdown()
        self._on_close_cleanup()
        self._unlock_main_window()
        self.hide()
        event.ignore()

    def _on_close_cleanup(self):
        pass
