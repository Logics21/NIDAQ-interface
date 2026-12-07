# GioDAQ — Multichannel DAQ

A Windows desktop application for live data acquisition with National Instruments DAQ hardware. It plots many analog channels at once, records runs, drives analog and digital outputs, and hosts test apps (built-in and plugins) on an Apps bar.

Built with PyQt5, pyqtgraph and NI-DAQmx.

---

## Features

- **Live multichannel plotting** — input, custom (calculated) and output channels, one Y axis per unit, any channel on the X axis.
- **Axis Ranges** — Auto, Widest, Narrowest or Custom per unit, with defaults saved in Settings.
- **Recording** — record to file, with Auto Stop after a set duration.
- **Held runs and sessions** — with *Hold Run to Session Memory* on, each recording becomes a run tab (Run 1, Run 2, … and All Runs). Select a run tab and press Run to re-record over it.
  - **Save Session / Load Session** — a `.mcz` file holding the settings and every held run.
  - **Session Autosave** — rewrites the session file whenever runs are added, re-recorded or deleted.
- **Calibration window** — live readouts, calibration and manual digital output.
- **Unit checking** — Scaled Units and custom-channel units are checked with [pint](https://pint.readthedocs.io/): green if recognised, red if not, and a tooltip saying what the unit measures (Pressure, Volumetric flow, …). Recognised units are rewritten to their short form when you finish editing (`inches` → `in`).
- **Apps bar** — built-in apps, plugin apps and shortcuts to outside programs.

## Apps

| App | Kind | What it does |
|---|---|---|
| Static Lines | built-in | Constant limit lines on the graph, by axis and unit |
| Function Generator | built-in | Waveforms and sweeps on the analog outputs |
| Gauge Adder | built-in | Digital, dial and chart gauges per channel, with optional unit conversion (psi ↔ bar, gpm ↔ lpm, drop/min, …) |
| Custom Triggers | built-in | Trigger and stop conditions on plotted channels or digital inputs; ordered events (digital outputs, generator starts, Start Recording, Wait); stop actions; pre- and post-trigger recording |

Apps that would conflict (for example two apps driving the analog outputs) lock each other out automatically.

---

## Requirements

- Windows
- NI-DAQmx driver and a supported NI DAQ device. Without a device the app starts, but hardware features are disabled.
- Python 3.10

Python packages:

```
pip install PyQt5 pyqtgraph numpy pandas scipy openpyxl matplotlib nidaqmx pint
```

## Running from source

```
python Multichannel_DAQ.py
```

On first start, if there is no `default_settings.xlsx`, the app runs with defaults. Create one from **Edit → System Settings**.

---

## Project layout

```
Multichannel_DAQ.py        Main window: acquisition, plotting, recording, runs, sessions
DAQ_Settings.py            Settings dialog, settings workbook, unit checking and conversion
DAQ_AppRegistry.py         Apps bar: built-in apps, plugin discovery, shortcuts, lockouts
DAQ_AppBase.py             Base dialog for analog-output test apps (used by plugins)
DAQ_Theme.py               Colour themes
DAQ_Calibrate.py           Calibration window
DAQ_OutputSources.py       Per-sample estimates of analog outputs that can't be read back
DAQ_StaticLines.py         Built-in app
DAQ_FunctionGenerator.py   Built-in app
DAQ_GaugeAdder.py          Built-in app
DAQ_CustomTriggers.py      Built-in app
Plugins/                   Plugin apps, one folder each (see Plugins below)
default_settings.xlsx      Working settings workbook, next to Multichannel_DAQ.py
```

## Settings workbook

All configuration lives in `default_settings.xlsx`, next to the program. **Edit → System Settings** edits it, and saving reloads the main window. Its sheets include:

- Input, output, digital and custom channels
- Transducers
- Axis-range defaults
- Plot lines
- The Apps bar: built-in app visibility and plugin Enable/Show (`app_bar`)
- Shortcuts (`app_shortcuts`)

Settings can't be changed while acquisition or the Function Generator is running, while an app that takes over Run/Stop is open, or while runs are held.

---

## Plugins

Plugins are apps kept in their own folders, separate from the built-in apps. They can be added or updated without changing any other file.

### Layout

One folder per app, inside `Plugins/` next to `Multichannel_DAQ.py`. The entry file is named after its folder:

```
Plugins/
    MyApp/
        MyApp.py        must define APP_SPEC
        helpers.py      optional — import with `from . import helpers`
```

Loose files directly in `Plugins/` are ignored, and so is any `__init__.py`.

### Enabling

**Settings → App Settings → App Bar → Plugins** lists every folder found, with a status for each. A plugin is **only loaded once Enable is ticked**: listing a folder runs none of its code. Enabling or disabling takes effect after a restart.

> **Security:** a loaded plugin runs inside GioDAQ with the user's Windows permissions. Keep the `Plugins` folder writable only by the people who maintain plugins, and enable only plugins you trust.

### `APP_SPEC`

```python
APP_SPEC = {
    'id':    'my_app',          # unique and stable — saved in the settings workbook
    'label': 'My App',          # button text
    'cls':   'MyAppDialog',     # dialog class in this module
    'build': build,             # callable(ctx, parent) -> QDialog
    'color': '#1f618d',         # optional button colour
    'hover': '#2980b9',         # optional hover colour
    'show_by_default':       True,
    'requires_daq_hw':       True,   # greyed out with no DAQ device
    'requires_daq_stopped':  False,  # greyed out while acquiring
    'blocks_calibration':    False,  # disables Calibrate while open
    'locks_run_stop':        False,  # takes over the main Run/Stop
    'owns_recording_length': False,  # main Auto Stop is unticked and greyed while open
    'claims': {'ao'},                # exclusive resources; apps sharing a claim lock each other out
}
```

A copy of an app needs a new `id`. A clash is reported, and the second app isn't loaded.

### What a plugin can import

A plugin can import the `DAQ_*` support modules, such as `DAQ_AppBase` and `DAQ_Settings`, and any installed library.

### Reporting analog outputs (output sources)

An AO channel the hardware can read back (an internal channel such as `Dev1/_ao0_vs_aognd`) is measured, and these calls don't change what it shows. A channel that can't be read back is plotted and recorded from what its driver reports, so **any plugin that writes to an AO channel should report every write** through the main window. Each report is stamped with the AI sample it happened on, so the value lands on the right sample instead of being smeared across a frame. `channel` is the full physical name, such as `'Dev1/ao0'`. The calls are safe from any thread.

| Main-window method | Call it when |
|---|---|
| `set_output_value(channel, value)` | Straight after an on-demand write. The output holds `value` until the next report. |
| `set_output_waveform(channel, samples, rate, repeat, started_between=None)` | Straight after a hardware-timed AO task's `start()`. `samples` is the buffer as written, `rate` its sample rate. `repeat=True` for a regenerating (continuous) buffer; `False` for a finite one, after which the last sample holds. |
| `output_stamp()` | Just before and just after `start()`; pass the two as `started_between=(before, after)`. The card starts somewhere inside `start()`, which over USB can take long enough to matter, so the waveform is anchored at the midpoint. |
| `release_output(channel)` | When the plugin stops driving the channel. The value being output at that moment stays held, as the DAC holds its last code. |
| `ai_sample_now()` | Returns the AI sample index of this moment, or `None` when not acquiring. Take one before and one after a command to know which sample it landed on. |

Reports made before acquisition starts are kept and placed by wall-clock time once the run begins. Samples nothing has described show as blank (NaN).

A plugin built on `DAQ_AppBase` has wrappers that take an AO settings row instead of a channel name: `_publish_output(row, value)`, `_output_stamp()`, `_publish_waveform(row, samples, rate, repeat, started_between)` and `_release_output(row)`. They do nothing when there is no main window.

```python
before = self._output_stamp()
task.start()
after = self._output_stamp()
self._publish_waveform(row, buf, rate, repeat=True, started_between=(before, after))
...
task.stop()
self._release_output(row)
```

---

## Shortcuts

**Settings → App Settings → App Bar → Shortcuts** adds a named button that starts any outside program. Shortcuts take part in no locking. Changes show as soon as you save.

## Version

The version is `APP_VERSION` in `Multichannel_DAQ.py`, shown in the window title.
