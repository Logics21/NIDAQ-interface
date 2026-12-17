# GioDAQ — Main Window Help

This guide covers the **main GioDAQ window** (`Multichannel_DAQ.py`): running, plotting, recording, held runs, sessions, saving and loading data. Open it from the program with **Help** in the menu bar, next to Edit.

Setting up channels, transducers, sample rates and filters is done in the Settings window, which has its own guide: **[DAQ_settings_help.md](DAQ_settings_help.md)** (or the **?** button in Settings).

---

## Contents

1. [Quick start](#quick-start)
2. [The window at a glance](#the-window-at-a-glance)
3. [Starting up](#starting-up)
4. [Session Settings panel](#session-settings-panel)
5. [Display Settings panel](#display-settings-panel)
6. [Session Actions: Run, Stop, Record](#session-actions-run-stop-record)
7. [The graph](#the-graph)
8. [Held runs](#held-runs)
9. [Sessions (.mcz files)](#sessions-mcz-files)
10. [Saving data](#saving-data)
11. [Loading data and overlays](#loading-data-and-overlays)
12. [Menus](#menus)
13. [Keyboard shortcuts](#keyboard-shortcuts)
14. [Apps bar](#apps-bar)
15. [Core apps](#core-apps): [Static Lines](#static-lines), [Gauge Adder](#gauge-adder), [Function Generator](#function-generator), [Custom Triggers](#custom-triggers), [View and Calibrate](#view-and-calibrate)
16. [Log panel](#log-panel)
17. [Crash recovery](#crash-recovery)
18. [Closing the program](#closing-the-program)
19. [Why is this greyed out?](#why-is-this-greyed-out)
20. [Files the program uses](#files-the-program-uses)

---

## Quick start

1. Set up channels once in **Edit → System Settings…** and **Save**.
2. In **Session Settings → Channels**, tick the channels to plot (**Select Y-Axis**) and choose the **X-Axis** (Samples, Run Duration, or a channel).
3. Press **Run**. Data appears live. **Run does not record.**
4. Press **Start Recording** when you want to keep data.
5. Press **Stop**. You are asked where to save, as `.csv` or `.xlsx`. With **Hold Run to Session Memory** on, the recording is kept as a **Run N** tab instead.

---

## The window at a glance

| Area | Where | What it's for |
|---|---|---|
| **Warning banners** | Top left, only when needed | No DAQ detected (red) or no settings file (orange). |
| **Session Settings** | Left | What to plot, graph title and notes, overlay, durations, Hold and Autosave. Three tabs: **Channels**, **Plots**, **Run Settings**. |
| **Display Settings** | Left | Five small buttons: Pen, Clear Data, Display Units, View, Calibrate. |
| **Session Actions** | Left | **Run**, **Stop**, **Start Recording** (and **Delete All Runs**). |
| **Log** | Bottom left | Messages from the program, time-stamped. |
| **Graph tabs** | Right | **Live Graph**, plus **All Runs** and **Run 1, Run 2, …** when Hold is on. |
| **Apps** | Bottom right | Built-in apps, plugins and shortcuts to other programs. |

The window title shows the version, e.g. *GioDAQ V0.2.7*.

---

## Starting up

**No DAQ connected.** A red banner reads *"⚠ No DAQ detected — connect device and reload"*. Run, Reset DAQ and hardware apps are disabled. Plug the device in and click **↻** next to the banner. If it is found, the banner goes and Run is enabled. Nothing else is reloaded.

**No settings file.** An orange banner reads *"⚠ No settings file — configure channels first"*. A *Settings Required* message appears and the Settings window opens. Save there and the main window reloads.

**DAQ Device Mismatch.** If the settings use a device that isn't connected (e.g. a different cDAQ name), you are told which devices are missing and which are connected.
- **Open**: opens Settings so you can pick channels on the connected devices. Each Save takes effect immediately.
- **Ignore**: carries on. Running will probably fail on the missing device.

**Recover Data from Previous Session?** Appears if the program didn't close cleanly last time. See [Crash recovery](#crash-recovery).

Connected devices are reset at start-up. Modules in a USB cDAQ chassis are reset one at a time so the chassis itself doesn't drop off USB.

---

## Session Settings panel

### Channels tab

**Select Y-Axis.** One checkbox per channel, grouped by device. Custom (calculated) channels are grouped under **Custom**. Hover a checkbox to see the channel's Device Name.

**Select X-Axis.** Dropdown, default **Samples**:

| Choice | X is |
|---|---|
| **Samples** | Sample number. |
| **Run Duration** | Elapsed time in seconds. |
| *a channel* | That channel's reading (e.g. plot flow against pressure). Inputs and counters first, then outputs. |

- Choosing a channel for X unticks it as a Y channel and greys its checkbox.
- An **output channel on X** with range mode Auto is fixed to the output's Min/Max plus 5% each side, so the axis doesn't jump while the output is at zero.

**Red channels (estimated).** These only appear if **Show estimated channels** is on in Settings → Expert Settings. They are measured less accurately:
- *"… has no internal readback channel …"*: an output the card can't measure, so its values are estimated from what drives it (e.g. the Function Generator). Labels and file headers say **(estimated)**.
- *"… is read once per acquisition frame …"*: a counter read once per screen update, so its trace is stepped. Labels and headers say **(per frame)**.

**Axis Ranges** and **Apply on Run:**
- Tick **Apply on Run** to enable the **Axis Ranges** button. The ranges chosen there are applied at every **Run**.
- With **Apply on Run** unticked, each axis starts where the previous run's graph left it. The X range is reset if you changed what X is.

**Axis Ranges dialog.** One row per Y unit and one for X:

| Range | Meaning |
|---|---|
| **Auto** | Follow the data. |
| **Widest Range** | From the lowest to the highest scaled card range of all channels on that axis. *Default for channel axes.* |
| **Narrowest Range** | The smallest scaled card range among those channels. |
| **Duration to Plot** / **Duration to Acquire** | X only, for Samples or Run Duration: 0 to that window. |
| **Custom** | Type **Min** and **Max**; Min must be less than Max. |

- Units used only by custom channels, and outputs on X, have no card range, so they only offer Auto and Custom.
- The starting choices come from **Settings → App Settings → Axis Ranges**.
- Choices are remembered for the session.

### Plots tab

| Control | What it does |
|---|---|
| **Graph Title** | Title shown on the graph, applied at Run. With runs held, changing it asks to confirm, because all runs are retitled *"Title (Run N)"*. |
| **Graph Notes** | Text shown at the top-left of the graph. On **Live Graph** it appears as you type and **is cleared at Stop**; a held run keeps its own copy. On a **Run N** tab the field shows that run's notes: edit them and click **Apply Notes** to keep them. |
| **Overlay** | Draw a saved data file on the Live Graph for comparison. See [Overlays](#overlays). |

### Run Settings tab

| Control | What it does |
|---|---|
| **Duration to Acquire** + unit | How much data is kept. It sets the size of the live buffer, the length of a recording (older data is trimmed off a longer recording, except while an app such as Custom Triggers sets the recording length), and the **Autostop** time. Starts at the value from Expert Settings (180 s by default). |
| **Duration to Plot** + unit | Width of the live plot window. **Blank = the whole duration.** Can't exceed Duration to Acquire. |
| **Autostop** | When ticked, **Duration to Acquire after Start Recording, the whole acquisition stops** (not just the recording) and the normal Stop/save happens. The timer starts at Start Recording, not at Run. |
| **Hold Run to Session Memory** | Keep each recording as a **Run N** tab instead of being asked to save at Stop. See [Held runs](#held-runs). |
| *(grey box)* | The name the next recording will get: *Run 4*, or *Run 2 (overwrite)* during a Re-Run. |
| **Session Autosave** + **Browse…** | Rewrite a session file automatically whenever runs change. See [Sessions](#sessions-mcz-files). |

> **A recording keeps at most Duration to Acquire of data, and it keeps the newest part.** If you record for 10 minutes with Duration to Acquire = 3 min, the file holds the last 3 minutes.

---

## Display Settings panel

Five small buttons:

| Button | Name | What it does |
|---|---|---|
| **✎** | **Pen** | Show only a dot at the newest point instead of the full trace. Can be toggled while running. Faded when off. |
| 🧹 / **⟳** | **Clear Data** / **Refresh Graph** | **Stopped:** clears the plotted curves (and overlays). **Running:** discards what's on screen and restarts the graph from now; acquisition carries on. Use it to drop a start-up spike from view. **Disabled while recording.** |
| **⇆** | **Display Units** | Show an axis in another unit (psi ↔ bar, gpm ↔ lpm, °F ↔ °C). **Only the axis numbers and caption change.** Data, recordings and calibration stay in the configured unit. Applies at once to every graph tab and is kept for the session. Which units are offered is set in **Settings → App Settings → Units**. |
| 👁 | **View channels** | A read-only window of live readings for every channel: inputs, custom, outputs, digital lines and counters. See [View and Calibrate](#view-and-calibrate). |
| **⌖** | **Calibrate** | Calibrate input channels and switch digital outputs by hand. **Not available while recording** (a calibration would rescale the data being recorded), and Start Recording is blocked while it is open. See [View and Calibrate](#view-and-calibrate). |

> Digital outputs switched on by hand in Calibrate are **turned off at Stop**. Lines driven by an app are left alone.

---

## Session Actions: Run, Stop, Record

The buttons change depending on which graph tab is shown:

| Tab shown (while stopped) | Buttons read |
|---|---|
| **Live Graph** | **Run**, **Stop**, **Start Recording** |
| **Run N** | **Re-Run**, **Delete Run**, Start Recording |
| **All Runs** | Run, Stop, **Delete All Runs** (replaces Start Recording) |

### Run

- Builds the graph from the ticked channels, X axis, title, axis ranges and overlay, then **starts acquiring. Nothing is recorded yet.**
- While running, the view switches to **Live Graph** and other tabs are disabled. Channel and X selection, Duration to Plot, title, Axis Ranges, Load File, Reset DAQ and the settings menus are locked.
- If it can't start, a **Cannot Start Acquisition** box gives the reason; the full details are in the Log.
- Channels on **different devices** run at the same rate but are **not hardware-synchronised**. Modules in the **same chassis** are synchronised.

### Start Recording

- Enabled only while running, with at least one channel plotted and Calibrate closed.
- **Only the plotted Y channels (and the X channel, if X is a channel) are recorded.** Unticked channels are not saved.
- While recording, data is written to disk every **Cache Interval** (default 900 s) if **Cache to Disk** is on in Expert Settings, so a crash loses little. With caching off, the recording sits in memory until Stop.

### Stop

Stops acquiring. If a recording is in progress, one of these happens:

| Situation | What happens |
|---|---|
| **Hold** is off | A **Save Recording** dialog asks for a `.csv` or `.xlsx` file. **Cancel discards the recording permanently.** |
| **Hold** is on | The recording becomes the next **Run N** tab. No dialog. |
| An app set a save path (e.g. Custom Triggers) | Saved there automatically. |

### Re-Run and Delete Run

- **Re-Run** (with a Run N tab selected): runs again with that run as the target. At **Start Recording** you're asked *"This recording will replace Run N when you click Stop"*. Choose No to keep acquiring without recording.
- **Delete Run**: removes the selected run after confirmation. Later runs are renumbered one lower.

---

## The graph

**Axes.** One Y axis per unit. The first unit is on the left; each extra unit gets its own axis on the right. The unit caption sits above each axis, and the X caption reads *Name [unit]*.

**Mouse** (standard pyqtgraph controls):

| Action | Effect |
|---|---|
| Left-drag | Pan |
| Right-drag | Zoom (drag left/right and up/down) |
| Mouse wheel | Zoom; over one axis, zooms only that axis |
| **A** button (bottom-left corner) | Back to auto-scale |
| Right-click | Menu: View All, X/Y Axis (Auto or type a Min/Max), Mouse Mode, Export… |

- Typing a range in the right-click menu works while data is streaming. The range is remembered for that unit, even through **Clear Data / Refresh Graph**. Setting the axis back to Auto forgets it.
- With **Samples** or **Run Duration** on X, the plot is thinned to what's visible, keeping peaks. **Max Plot Points** (Expert Settings) limits how many points are drawn. Recorded data is always full rate.

**Static lines.** Reference lines from the Static Lines app and **Settings → App Settings → Plot Lines** are redrawn at the start of every Run.

---

## Held runs

Turn on **Hold Run to Session Memory** (Run Settings tab) to keep each recording in the session instead of saving it at Stop.

When you tick it you're warned that while it's on:
- **Settings can't be changed once a run is held.**
- **Channels and the X axis are locked**, so every run has the same channels.

Then:
- An **All Runs** tab appears, and each recording becomes **Run 1**, **Run 2**, ….
- **Run N** shows that whole recording, at the axis ranges it started with, with its notes.
- **All Runs** overlays every run, each in its own colour, named *channel (Run N)*.
- Runs are stored on disk (in `_daq_cache`), not in memory. Only the tab on screen is loaded.
- **Hold can only be turned off once every run is deleted.** Use **Delete All Runs** on the All Runs tab.
- To change settings, delete all runs first. Saving a session beforehand keeps them.

> **Held runs are temporary.** They are deleted when the program closes normally. Keep them with **File → Save All Runs…** (Excel) or **File → Save Session…** (.mcz). You are asked about unsaved runs when closing.

---

## Sessions (.mcz files)

A session file holds **the settings plus every held run**, so a whole test can be reopened later.

**File → Save Session…** (needs Hold on):
- Writes a `.mcz` file. All runs are marked as saved.
- The file is made **read-only** so it isn't changed by accident. Saving over it again still works.

**File → Load Session…** (only while stopped):
- **The session's settings replace your current `default_settings.xlsx`.** You're asked to confirm. The settings being replaced are kept as `default_settings_backup.xlsx`.
- If runs are held, you're asked whether to save them first (**Yes / No / Cancel**).
- Restores the ticked channels, X axis, title, Hold, all runs, and the **calibration** (Calibrate's offsets), which is saved only in session files.
- Channels in the runs but missing from the settings are left out, with a warning.

**Session Autosave** (Run Settings tab, needs Hold):
- Tick it and choose a `.mcz` file with **Browse…**.
- The **whole file is rewritten automatically** whenever a run is held, deleted or re-run, **overwriting it without asking**.
- **Browse…** is locked while autosave already holds runs. Delete all runs to choose another file.

---

## Saving data

### Which data each save writes

| Menu item | Saves |
|---|---|
| **File → Save Data** (Ctrl+S) on **Live Graph** | What is in the live buffer: up to **Duration to Acquire** of the plotted channels. Not the recording. |
| **File → Save Data** on a **Run N** tab | That run's full recording. |
| **File → Save All Runs…** | Every held run in one Excel file, **one sheet per run** (Run 1, Run 2, …). |
| **Stop** while recording (Hold off) | The recording. |

### File layout

- **First column = X:** `Time [s]`, `Samples`, or the X channel as `Name [unit]`.
- **Then one column per plotted Y channel:** `Device Name [unit]`, with *(estimated)* or *(per frame)* where that applies.
- **Only plotted channels are saved.**
- The format is chosen by the extension you type: **`.csv` keeps every row**. **Excel stops at 1,048,576 rows**; longer data is cut off with a *Row Limit Exceeded* warning. Use `.csv` for long, fast recordings.

---

## Loading data and overlays

### File → Load File (Ctrl+O)

- Opens a saved **`.xlsx`** data file and plots it on the Live Graph. **CSV isn't accepted here.**
- The first column is X (`Time [ms]` is converted to seconds); every other numeric column is plotted. The graph title becomes the file name.
- A settings workbook is rejected with a message pointing to **File → Load Settings** instead.
- Loaded data is for viewing only. **Save Data** afterwards saves the live buffer, not the loaded file.

### Overlays

**Session Settings → Plots → Overlay** draws a saved `.csv` or `.xlsx` file **dashed and faded** on the Live Graph for reference (e.g. a golden test).

- **Browse…** picks the file. **Show** turns it on or off. **Remove** forgets it.
- It is redrawn at every Run, and survives a settings reload.
- **It is only drawn when its X matches the live X:** `Time [s]` with Run Duration, `Samples` with Samples, or the same unit for a channel X.
- **Each column is drawn only if a plotted channel has the same unit.** What's left out is reported in a message (and in the Log).
- Overlays don't affect auto-scaling, and they are removed by **Clear Data**.

---

## Menus

### File

| Item | Shortcut | What it does |
|---|---|---|
| **Save Data** | Ctrl+S | Save the shown tab's data. See [Saving data](#saving-data). |
| **Save All Runs…** | | Every held run to one Excel file. |
| **Save Session…** | | Settings and held runs to a `.mcz` file. Needs Hold on. |
| **Load Session…** | | Open a `.mcz`. Replaces the settings and runs. |
| **Load File** | Ctrl+O | Plot a saved `.xlsx` data file. |
| **Print** | Ctrl+P | Print the shown graph tab, landscape, on a white background whatever the theme. |
| **Load Settings…** | | Choose another settings workbook. It opens in the **Settings window** with the file loaded; review it and click **Save Settings** to make it active. Close without saving to cancel. Same as **Load Settings…** inside Settings. |

> **Backup.** Whenever the active settings are replaced (Save in Settings, or Load Session), the previous `default_settings.xlsx` is kept as **`default_settings_backup.xlsx`** next to it. To go back, load that file with **File → Load Settings…** and Save. Only the most recent backup is kept.

### Edit

| Item | What it does |
|---|---|
| **System Settings…** | Opens the Settings window. Every Save applies at once; the device is reset when Settings closes. |
| **Reset DAQ** | Resets the device to clear a stuck task. No confirmation. |

---

## Keyboard shortcuts

Bound in **Settings → Key Mapping**. Actions: **Pen**, **Run**, **Stop**, **Clear Graph**, **Save Data**.

- They work anywhere in the program, **except while you're typing** in a text box, number box or dropdown.
- A key only acts when its button is enabled. A bound key does nothing else, even when its button is greyed.
- **Run** and **Stop** press the buttons, so on a Run N tab they do **Re-Run** and **Delete Run**.
- The menu shortcuts **Ctrl+S**, **Ctrl+O** and **Ctrl+P** always work.

---

## Apps bar

| Button | What it does |
|---|---|
| **App buttons** | Open a built-in app (see [Core apps](#core-apps)) or an enabled plugin. Clicking again brings its window to the front. |
| **Shortcut buttons** | Start an outside program (hover to see its path). It keeps running if GioDAQ closes. |
| **"Name (failed)"** | A plugin that failed to load. The reason is in the Log. |

- **Greyed app buttons** explain why on hover: no DAQ, *Stop the DAQ before opening…*, *Close X before using…*, or *Stop the running output…* (the Function Generator keeps the outputs while generating, even when its window is minimized; it can't be closed until its channels are stopped).
- **Function Generator needs an output channel.** If no output channel is ticked in **Settings → Output Channels**, clicking it shows *No Output Channels* instead of opening, with an **Open Settings** button (offered when Settings can be opened right now).
- **Apps can take control of main-window controls while open.** Some lock Run/Stop, the channel selection, Pen, Autostop or Duration to Acquire. Hover the control: it says *"Controlled by (app name) — close it to change"* or similar.
- Choose which buttons appear in **Settings → App Settings → App Bar**. If nothing is shown, the Apps box is hidden.

---

## Core apps

These are the apps built into GioDAQ. Plugins have their own help files.

| App | Apps-bar button | Needs a DAQ | Usable while running | Locks anything |
|---|---|---|---|---|
| [Static Lines](#static-lines) | **Static Lines** | No | Yes | No |
| [Gauge Adder](#gauge-adder) | **Graph & Gauge Adder** | No | Yes | No |
| [Function Generator](#function-generator) | **Function Generator** | Yes, plus an output channel | Yes | Settings, while generating |
| [Custom Triggers](#custom-triggers) | **Custom Triggers** (hidden by default) | Yes | No, open it while stopped | Run/Stop, Auto Stop, Settings, Calibrate |
| [View and Calibrate](#view-and-calibrate) | 👁 and ⌖ in Display Settings | Calibrate: yes | Yes | Calibrate blocks Start Recording |

Closing an app window **hides** it: what you typed is kept until the program closes, or until a settings Save reloads the apps. None of these apps saves its window contents to disk. Things that are saved are named in each section.

---

### Static Lines

Draws fixed reference lines on the graph: a limit, a target or a sloped line. Window title: **Static Line Adder**.

**Adding a line**

1. **Axis**: **Y** for a horizontal or sloped line, **X** for a vertical line.
2. **Limit**: **Single** for one line, **Double** for a pair (e.g. a lower and an upper limit).
3. Pick the operator and type the value.
   - **Y values** can be a number (`2`, `-3.5`) or a slope (`3x+1`, `-0.5x-2`, `x`). Sloped lines are redrawn as you pan and zoom.
   - **X values** must be a plain number.
   - With **Double**, the second operator is always the opposite direction of the first and flips with it.
4. **Y-Axis Units** / **X-Axis Units**: the axis the line belongs to.
   - Y units come from your input and custom channels.
   - X units are `samples`, `s`, or an output channel's unit.
5. Optional **Label**, then **Color** and **Style** (Solid, Dashed, Dotted).
6. Click **Add Line**.

**On the graph**

- The label shows the Label text (plus the operator if it isn't `=`), or the equation if there is no Label.
- **The operator is only a label.** Nothing shades a region or warns when the signal crosses the line.
- A line only draws on an axis with the **same unit**. If that unit isn't on the graph yet, you get *Line Stored* and the line appears once that unit is plotted (usually after **Run**).
- An X line draws only when its unit matches the current X axis (**Samples** = `samples`, **Run Duration** = `s`). Changing the X axis shows or hides X lines straight away.
- **Run** clears the graph and redraws every line after the first data arrives. **Clear Data**, **Refresh Graph** and **File → Load** clear the graph too, and the lines are drawn again straight away.

**Managing lines**

- The **Added lines** list shows each line (a Double is one row). *— not drawn (unit not on plot)* marks lines waiting for their unit.
- **Remove** deletes one row; **Remove All** deletes them all.
- At most **10 rows**.

**Saved lines**

- Lines you add in this window are **not saved to disk**. They stay through a settings Save but are lost when the program closes.
- To keep lines, define them in **Settings → App Settings → Plot Lines** and tick **On**. They're loaded automatically at startup and after every settings Save.
- **＋ Load Saved Lines** loads them again (for example after **Remove All**).
  - A saved line already on the list (same axis, equation and unit) is skipped, so loading twice never duplicates a line.

| Message | Meaning |
|---|---|
| **Missing Value** | A value box is empty. |
| **Parse Error** | The value isn't a number or a slope like `3x+1`. |
| **Line Limit Reached** | 10 rows already. Remove some first. |
| **Line Stored** | Added, but its unit isn't on the graph yet. |
| **No Saved Lines** | No row in Settings → Plot Lines has **On** ticked. |

---

### Gauge Adder

Opens up to **5** extra live displays, each in its own window or all together in the Gauge Adder window: a scrolling chart, a round dial or a big digital readout. The button is **Graph & Gauge Adder**; the window is **Gauge Adder**.

**Setting up a gauge**

1. Each row is one gauge. **＋ Add Gauge**, under the last row, adds a row (up to 5); **✕** removes one.
2. **Type**: **Line Chart**, **Round Dial** or **Digital**.
3. **Channel**: any selected input, custom or counter channel. Output channels aren't offered.
   - Choosing a channel fills **Min** and **Max** from its Settings range (0–100 for custom and counter channels).
4. **Options**:
   - Line Chart: **History (s)**, 1–600 s.
   - Round Dial: **Maj. ticks**, 2–20.
   - Digital: **Decimals**, Auto or 0–5. Auto shows 3 decimals below 10, 2 below 100, 1 from 100, and none for a whole number; a fixed setting keeps the readout the same length.
5. **Unit** (optional): show this gauge in a different unit, e.g. psi as bar. The choices come from **Settings → App Settings → Units**. The box is greyed if the channel's unit has no conversions.
   - Only the gauge is converted. Recorded data stays in the channel's own unit.
6. Click **Open**. The gauge shows *Waiting for data…* until a Run starts.

**Where gauges open**

**Gauges open in**, at the bottom of the window:
- **Separate windows** (default): each gauge in its own window.
- **One window**: every row's gauge is shown inside the Gauge Adder window, as tiles. There is no Open/Close: adding a row adds its gauge, **✕** removes it, and changing a row's Type, Channel or Unit updates its gauge.
  - **›** at the right edge shows the gauges in place of the rows; **‹** goes back to the rows. Each view keeps its own window size.
  - **Move** a gauge by dragging its title bar; **resize** it by dragging its bottom-right corner. Gauges snap to an invisible grid (8 × 6). While dragging, the grid shows faintly and the landing spot is outlined: green if it fits, red if it would overlap another gauge, in which case the gauge goes back where it was.
  - New gauges go in the first free space: Line Chart 4 × 3 cells, Round Dial 2 × 3, Digital 2 × 2. When there's no room, all gauges are re-arranged evenly so the new one shows.
  - **Auto-arrange** (top right of the gauge view) lays every gauge out evenly, in the order of the rows.
  - The grid always fills the window, so gauges are shares of the window: resize the window and they all scale; opening another gauge never makes the window grow.

Switching to **One window** moves any open gauge windows into it and shows every row's gauge; switching to **Separate windows** closes them, and each row's **Open** shows its own.

**Good to know**

- **Min/Max are used only by the Round Dial** (the ends of its scale), so they're greyed out for the Line Chart, which scales itself, and the Digital readout.
- Changing **Min**, **Max**, **History (s)** or **Maj. ticks** updates an open gauge straight away.
- In Separate windows mode, changing **Type**, **Channel** or **Unit** closes the open gauge. Click **Open** again to show the new choice.
- Closing the **Gauge Adder** window closes all its gauges. The rows are kept for the next time it's opened.
- After **Stop**, gauges keep showing the last data. **Clear Data** sends them back to *Waiting for data…*.
- Gauges only display. They never affect acquisition or recording.

**The gauge windows**

| Type | Shows | Controls in the window |
|---|---|---|
| **Line Chart** | Scrolling trace against time (s). | **Window (s)**: how much history to show, changed live. |
| **Round Dial** | Needle over a 240° scale from Min to Max, plus the value as a number. If the value is outside Min–Max, the needle stops at the end but the number is still correct. | **Decimals** (0–3). |
| **Digital** | The latest value in large digits. | None. |

**Limits on gauges.** Line Chart and Round Dial gauges show a **Limits:** row with one tick box per line saved in **Settings → App Settings → Plot Lines** with the same unit as the channel.

- Tick a box to show that limit: a dashed line on the chart, a coloured mark on the dial.
- The **On** tick in Settings doesn't matter here, and sloped lines are left out.
- Limits are display only; nothing warns when a value crosses one.
- If none match: *No saved limits for this unit*.

---

### Function Generator

Drives the analog output (AO) channels with a waveform. It can run while you acquire and record.

**Before you start**

- Tick the output channels in **Settings → Output Channels** and set each one's **Min**, **Max** and **Output Type** (voltage or current).
- With no output channel ticked, the button shows *No Output Channels* instead of opening. Click **Open Settings** to fix it.
- Only one app can drive the outputs at a time. While **Custom Triggers** is open, this button is greyed, and the other way round.

**The window**

- **Channel**: one button per output channel, shown only if you have more than one. Every setting is kept **separately per channel**. A running channel shows **▶** before its name.
- **Select Function**: Sine, Square, Triangular, Sawtooth, DC, Custom, then any functions saved in Settings (see below).
- **Amplitude**: peak value, not peak-to-peak, in V or A depending on the channel's Output Type.
- **DC Offset** (labelled **DC** for the DC function): kept between the channel's Min and Max, so it can be negative on a bipolar (e.g. ±10 V) channel.
- **Duty Cycle (%)**: Square and Sawtooth only, 1–99.
  - Square: the share of each period spent high.
  - Sawtooth: the rising share. 50 gives a triangle, 99 a ramp up, 1 a ramp down.
- **Frequency (Hz)** × **Multiplier** (x1, x10, x100, x1000) gives the actual frequency.
- **DC slider** (DC only): drag or use the arrow keys to set the level. Locked while that channel runs.

**▶ Start / ■ Stop** act on the **selected channel only**. Repeat for each channel.

- Starting or stopping one channel briefly restarts the others from the beginning of their cycle. Stopping also drops them to their rest level for a moment.
- **Changes to a running channel apply at the next Stop → Start.** The exception is **Edit Points… → Save**, which updates a running Custom waveform at once.
- **Close only hides the window. Output keeps running**, and Settings stays locked. Click the Apps-bar button to get the window back, and Stop each channel there.
- Closing GioDAQ while generating asks *Still Running*. **Yes** sets every output to its rest level and closes.

**Waveforms**

| Function | Output |
|---|---|
| **Sine** | Offset ± Amplitude, starting at the offset. |
| **Square** | Offset + Amplitude for the duty share of each period, Offset − Amplitude for the rest. |
| **Triangular** | Linear ramps between Offset − Amplitude and Offset + Amplitude. |
| **Sawtooth** | Like Triangular, with the rise/fall split set by Duty. |
| **DC** | A constant level. Amplitude and Frequency are ignored. |
| **Custom** | Your own shape from points, edited with **Edit Points…** (below). |

Output is always **clipped to the channel's Min/Max** without warning.

**Sweep mode (F1 → F2).** Available for Sine, Square, Triangular and Sawtooth. Tick it, then set:

- **Linear** or **Log**, plus **Freq 1**, **Freq 2** and **Duration (s)** (the time for one F1→F2 pass). F2 may be lower than F1 to sweep down. The Multiplier isn't used.
- **Mode**:
  - **Repeat**: F1→F2, jump back to F1, again until Stop.
  - **Up-Down**: F1→F2→F1, continuously.
  - **Once**: F1→F2, then stays at F2 until Stop. Just after the pass, the output restarts once to switch to a steady F2. Other running channels restart from the start of their cycle at that moment.
  - **Up-Down (stop)** / **Once (stop)**: one pass, then **every running channel stops and goes to its rest level**. Other channels running at the same time are cut to that pass length.

**Custom points (Edit Points…)**

- The points describe **one cycle**. Y is the output level in V or A. The line between points is straight; two points at the same X make an instant jump.
- **X unit**:
  - **cycle** (0–1), **%** (0–100) or **degree** (0–360): the cycle repeats at Frequency × Multiplier.
  - **time (ms)**: the points' span sets the period. The Frequency box is locked; the Multiplier still speeds it up.
- **Add Row** inserts a point after the selected one; **Remove Row** deletes the selected (or last) point. The preview shows the clipped result with the channel's Min/Max as dashed lines.
- **Save** needs at least two points with different X (*Invalid Points* otherwise). X outside one cycle asks *X outside one cycle* before saving.
- If you pick Custom but never open Edit Points…, the channel outputs the DC Offset value.

**Functions saved in Settings.** **Settings → App Settings → FG Custom Functions** holds:

- **2 point lists**: Name, X Unit, and points as `x:y, x:y, …`. For cycle, % or degree, the cycle repeats at Frequency × Multiplier. For **time**, the points' span in ms is the period, the same as Custom in time mode: the Frequency box is locked and the Multiplier still speeds it up.
- **2 math expressions**:
  - `t` = time in seconds, `f` = Frequency × Multiplier, `^` = power.
  - Functions such as `sin`, `cos`, `exp`, `log`, `sqrt`, `abs`, `clip` and `pi` are allowed.
  - Example: `2.5 + 2*sin(2*pi*f*t)`.
  - Settings shows ✓ or ✗ as you type.

They appear in **Select Function** the next time the window is shown. The output buffer repeats, so use expressions that repeat every 1/f. An expression like `t` jumps back each time the buffer repeats. If an expression fails while running, the channel outputs the DC Offset value and the Log says why.

**Timing and accuracy**

- **Hardware-timed** when every output device has a sample clock (e.g. USB-6211, PCIe-6321). The rate is **Expert Settings → AO Sample Rate** (default 1024 S/s).
  - Each period is a whole number of samples, so frequencies are rounded. At 1024 S/s, 100 Hz comes out as 102.4 Hz. Raise the AO Sample Rate for high frequencies.
  - Every channel repeats seamlessly, including several channels at different frequencies together. If their cycles have no practical common length, the Log warns that some may show a small step each time the output repeats. Frequencies that divide evenly into the AO Sample Rate avoid it.
- **Software-timed** (about 200 updates per second from the PC) when any device has no sample clock (e.g. USB-6009, USB-6003), or when the hardware clock is busy. The shape is accurate up to about **20 Hz**. The Log line at Start says which mode was used.
- Stopping sets each output to its **rest level**: 0 V / 0 A, or the nearest limit when 0 is outside the channel's Min/Max (4 mA on a 4–20 mA output). If the device refuses the write, the Log says so and the output keeps its last value.
- Output channels the card can't read back are plotted as **estimated** traces from what was sent.
- Errors appear only in the **Log**, not in message boxes.

---

### Custom Triggers

Starts and stops a test automatically. You set a **trigger condition**, what happens when it fires (**Added Events**), a **stopping condition**, and what happens at the end (**Stop Actions**). The button is hidden at first; turn it on in **Settings → App Settings → App Bar**.

**While it's open**

- It can only be opened with the DAQ **stopped**. It needs a DAQ device.
- Run, Stop, System Settings and Load Settings are disabled ("Close Custom Triggers to…").
- **Auto Stop** is unticked and greyed. The stopping condition controls the length instead. Auto Stop stays unticked after you close the app.
- The Function Generator button is greyed. If its window is open, its Start/Stop say *Custom Triggers controls generation*.
- **Save Calibration** and the digital-output switches in Calibrate are disabled.

**Save File**

- **File Autosave** (Hold off): type a file name. Each event is saved straight to that file in the program folder, with no dialog. `.csv` is added unless you type `.csv` or `.xlsx`. If the file exists, you're asked before it's overwritten.
- With **File Autosave** off and Hold off, the usual *Save Recording* dialog appears when the event ends.
- With **Hold** on, the box becomes **Session Autosave** and mirrors Session Settings. Each event becomes a held run (Run N).
- Turning on either autosave adds a required **Start Recording** event, locked with 🔒.

**Trigger Condition**: Source, Event, Value.

| Source | Events | Value |
|---|---|---|
| **Time** (default) | (elapsed time) | Delay in **ms** after acquisition starts. |
| A plotted channel | Rising/Falling Edge, Above/Below Level, Enter/Leave Window, Inside/Outside Window | Level in the channel's units. Window events need **low** and **high**. |
| A digital input | Rising/Falling Edge | None. |

- Only channels **ticked for plotting** (and the X-axis channel) are listed. Tick a channel in the main window first.
- Only data that arrives **after Start Event** counts.
  - **Edges and Enter/Leave Window** need the opposite state first. A signal already above the level at Start won't fire a Rising Edge until it has gone below the level and come back up.
  - **Above/Below Level** and **Inside/Outside Window** fire on the first new sample that meets the condition.
- **Trigger Hysteresis** (optional, analog only) widens the levels. A Rising Edge must first go below *level − hysteresis*, then above *level + hysteresis*. Use it to ignore noise.
- Conditions are checked about every 100 ms. Digital inputs are read once per check, so pulses shorter than about 100 ms can be missed.

**Added Events**: what happens when the trigger fires. **+ Add Event** offers:

- **Start Recording**.
  - **Pre-trigger (ms)**: also keep this much data from just before the trigger, so the file shows the lead-up. Limited to what has been acquired since Start Event and to the live buffer (**Duration to Acquire**).
  - Without a Start Recording event, nothing is recorded (the graph still runs).
- **Start: (output name)**: starts that output channel using the waveform currently set in the **Function Generator** window. Set the waveform there first. Choosing this event opens the Function Generator window.
- **(digital output name)**: sets that line **HIGH**.
- **Wait**: the events **below** it fire after this many ms. Can be used more than once.

Each other event can be used once. Use ▲/▼ to reorder; **✕** removes.

**Stopping Event**: Source, Event, Value.

- **Duration** (default): stop this many **seconds** after the trigger. The note shows *DAQ will acquire N s after the trigger fires.*
- A plotted channel or digital input, with the same events as the trigger. **Stop Hysteresis** works like Trigger Hysteresis.
- The stopping condition only looks at data after the trigger. If it never happens, the event runs until **Force Stop**.

**Stop Actions** are listed automatically, one per Added Event. They all run at once when the stopping condition is met, in the order shown (▲/▼ to change it):

- **→ Stop Recording**, with **Post-trigger** (0–3000 ms): keep recording this long after the stop condition.
- **→ Stop: (output)**: switches that output off (to 0).
- **→ Clear (digital output) (write LOW)**.

**Running an event**

1. Fill in the setup. **▶ Start Event** turns green only when every value is valid. Nothing says which value is wrong, so check for empty boxes, low ≥ high, a Wait with no time, or a missing file name.
2. **▶ Start Event** starts acquisition and shows *Armed — waiting for trigger event*.
3. When the trigger fires: *✔ Triggered — recording…* and the Added Events run.
4. When the stop condition is met: *■ Stop condition met — stopping* (or *■ Duration complete — stopping*). The Stop Actions run, the recording is saved, and acquisition stops.
5. Press **Start Event** again for the next event. Nothing repeats by itself.

- **■ Force Stop** ends the event at once. It runs the Stop Actions (outputs to rest, digital lines LOW) and saves what was recorded. Use it if the trigger never fires.
- If acquisition stops before the trigger (e.g. it couldn't start), the event ends by itself with *■ Acquisition stopped before the trigger* and the Stop Actions run.
- Events still waiting behind a **Wait** when the stopping event happens are skipped, so nothing switches on after the Stop Actions.
- **Duration to Acquire** doesn't cut the recording while Custom Triggers is open; the stopping event decides its length.
- **Re-Start Event** appears when a held run's tab is shown. It asks before **overwriting that run**. To add a new run instead, switch to the **Live Graph** tab first.
- You can't close the window while an event is running (*Event Running*). Force Stop first.
- The setup is kept while GioDAQ is open but **is not saved to disk**.

---

### View and Calibrate

Both open from the **Display Settings** panel.

**👁 View** (*Channels — View*): a read-only list of live readings.

- Sections: inputs, custom channels, counters, outputs and digital lines (On/Off).
- **✔** marks a calibrated input (hover for its offset).
- Values show 4 decimals and are the latest sample.
- Per-frame counters are shown in red.

**⌖ Calibrate** (*Channels — Calibrate / Digital Outputs*): zero input channels and switch digital outputs by hand.

**Zeroing inputs**

1. Set up the zero condition (e.g. sensor vented, no flow).
2. Click **Zero** on a channel. Its **Error Value** becomes the channel's reading right now, in its own units:
   - while running: the average of the last 100 samples;
   - while stopped: a quick 200-sample reading, scaled by the channel's Mx and b.
3. **Reset** sets one channel's Error back to 0; **Reset All** does all of them.
4. Click **Save Calibration**. The offsets are subtracted from those channels from now on, even mid-run.

- **Zero always starts from the uncorrected reading.** A channel that already has an offset can simply be zeroed again; there's no need to Reset first.
- **Calibration is for this session only.** It is never written to `default_settings.xlsx`. It's lost when GioDAQ closes, unless it's in a session file.
  - **Saving Settings keeps it** for each input whose name, channel, Mx, b and unit are unchanged. Inputs whose scaling changed start uncalibrated (the Log lists them).
  - **Save Session** (and Session Autosave) store the offsets in the `.mcz`, and **Load Session** applies them again to the inputs with the same names.
- Closing with unsaved Zero/Reset changes asks *Unsaved Calibration* (**Discard** or **Cancel**).
- **Save Calibration** is disabled while an app that blocks it (such as Custom Triggers) is open: *Close (app) before calibrating*.
- Calibrate can't be opened while recording, and **Start Recording** is disabled while it's open.

**Switching digital outputs**

- Click **⏻** on a line to switch it: green = On, red = Off.
- Works only while the DAQ is **running** (*Start the DAQ to switch digital outputs*) and no app that drives digital lines is open (*Close (app) before switching digital outputs*).
- Lines switched on here are **turned off at Stop**, not when you close the window.
- If a write fails: *Digital Output Error*.

---

## Log panel

- Shows every message from the program, each stamped `[HH:MM:SS]`. **Check it first when something doesn't work.** Errors that don't show a message box (filter problems, a run that stopped by itself) appear only here.
- **Clear Log** clears the panel only.
- The installed (.exe) version also writes **`GioDAQ_log.txt`** next to the program (or the Windows temp folder if that folder is read-only). It is kept to about 2 MB, with one older copy as `GioDAQ_log.txt.1`. **Send this file when reporting a problem.**

---

## Crash recovery

If GioDAQ didn't close cleanly (crash, power cut, killed process), the next start finds the leftover data in `_daq_cache` and asks **Recover Data from Previous Session?**

- **Yes**: choose a file.
  - With held runs, everything goes into one Excel file, one sheet per run, plus an *Unfinished Recording* sheet.
  - Without held runs, the unfinished recording is saved as `.csv` or `.xlsx`.
  - **If you cancel the file dialog, or the file can't be written** (e.g. it's open in Excel), **the data is kept**. It is moved to the `_daq_recovery` folder, out of the way of new recordings, and you're asked again at every start until you save it or choose No.
- **No**: the leftover data is **permanently deleted**.

Only data already written to disk can be recovered, so **Cache to Disk** (Expert Settings) should stay on. A recording is cached every **Cache Interval** (default 15 min); anything newer than the last cache is lost.

---

## Closing the program

Before closing, GioDAQ checks for each of these in turn:

1. **Apps still running** (a test in progress, a generator output): *Close anyway?* Closing aborts them and zeroes all analog outputs.
2. **A recording in progress**: *Stop and save before closing?*
   - **Yes** saves it (or holds it).
   - **No** closes without saving.
   - **Cancel** stays open.
3. **Calibrate open with unsaved changes**: asks to discard them.
4. **Unsaved held runs**: *Save all runs to one Excel file?* **No discards them.**

Held runs are then deleted from the cache, apps release the hardware, and all windows close.

---

## Why is this greyed out?

Hover over a greyed control; most say why. The common cases:

| Control | Greyed because |
|---|---|
| **Run** | No DAQ detected; no settings file; already running; an app that controls Run/Stop is open. |
| **Start Recording** | Not running; already recording; Calibrate is open; nothing is plotted. |
| **Channel checkboxes / X-Axis** | Running; Hold is on; an app holds them; the channel is the X axis. |
| **Clear Data** | Recording. |
| **Calibrate** | Recording; or there are no input channels or digital outputs. |
| **Axis Ranges** | **Apply on Run** is unticked; or running. |
| **Hold Run to Session Memory** | Running; or runs are held (delete them all to turn Hold off). |
| **Session Autosave** | Hold is off; or running. |
| **Autostop / Duration to Acquire** | Recording; or an app sets the recording length (e.g. Custom Triggers). |
| **System Settings / Load Settings** | Running; the Function Generator is generating; an app that controls Run/Stop is open; runs are held. |
| **Load File, Reset DAQ** | Running (Load File also while recording). |
| **Save Data** | Running; or there's no data yet. |
| **Save All Runs** | Running; or no runs held. |
| **Save Session** | Running; or Hold is off. |

---

## Files the program uses

| File | Where | What |
|---|---|---|
| `default_settings.xlsx` | Next to the program* | The active settings. See [DAQ_settings_help.md](DAQ_settings_help.md). |
| `default_settings_backup.xlsx` | Next to the program* | The settings before the last time they were replaced. |
| `_daq_cache\` | Next to the program* | Recording chunks (`chunk_NNNNNN.npz`) and held runs (`held_NNNN\`). Cleaned up automatically; don't edit. |
| `_daq_recovery\` | Next to the program* | Crash-recovered data you haven't saved yet, one folder per start. Offered again at every start. |
| `Multichannel_DAQ_help.md`, `DAQ_settings_help.md` | Next to the program | The help guides shown by **Help** in the main window and **?** in Settings. |
| `*.csv`, `*.xlsx` | Where you choose | Saved data. |
| `*.mcz` | Where you choose | Session: settings and held runs, in a zip. Written read-only. |
| `GioDAQ_log.txt` | Next to the .exe | Log of the installed version. |

\* *When run from Python source, "next to the program" means the folder it was started from. Start it from inside `GioDAQ_App`.*
