# GioDAQ Settings — Help

This guide covers the **Settings window** (`DAQ_Settings.py`): every tab, what each field does, and what is checked when you save.

Open it from the main window with **Edit → System Settings…**. It can only be opened while nothing is acquiring, the Function Generator is stopped, and no runs are held.

---

## Contents

1. [How settings are stored](#how-settings-are-stored)
2. [Buttons: Load, Save, Save As, Close](#buttons-load-save-save-as-close)
3. [Input Channels](#input-channels)
4. [Output Channels](#output-channels)
5. [Custom Channels](#custom-channels)
6. [Digital Channels](#digital-channels)
7. [Transducers](#transducers)
8. [Expert Settings](#expert-settings)
9. [Key Mapping](#key-mapping)
10. [App Settings](#app-settings)
11. [What is checked when you save](#what-is-checked-when-you-save)
12. [Units: green, red and respelling](#units-green-red-and-respelling)
13. [Troubleshooting](#troubleshooting)
14. [Workbook sheets reference](#workbook-sheets-reference)

---

## How settings are stored

- All settings live in one Excel workbook, **`default_settings.xlsx`**, next to the program (or next to `GioDAQ.exe` in the built version).
- The tabs are built from the **hardware that is connected right now**. Every NI device and every module in a cDAQ/cRIO chassis is listed, each channel as its own row.
- Saved settings are matched to rows by **DAQ name and channel** (e.g. `cDAQ1Mod2` + `ai3`). A saved channel whose device isn't plugged in is simply not shown. It is never applied to a different device.
- With no NI-DAQmx driver installed, the window still opens with a dummy device so you can look around.

---

## Buttons: Load, Save, Save As, Close

| Button | What it does |
|---|---|
| **Load Settings…** | Pick another settings `.xlsx`. It is checked first (it must have an `input_settings` sheet with `Channel` and `Selected Channel` columns). Its values are loaded into the window, **but nothing is active yet**: review it, then click **Save Settings**. |
| **Save Settings** | Checks everything (see [What is checked](#what-is-checked-when-you-save)), writes `default_settings.xlsx`, and makes it the running configuration. The main window reloads immediately. The previous file is kept as `default_settings_backup.xlsx`. |
| **Save As…** | Writes a copy to a file you choose. **Does not change the running configuration.** To use that file later, Load it and Save. |
| **Close** | Closes the window. Unsaved changes are lost. |

The main window's **File → Load Settings…** works the same way: it opens this window with the chosen file loaded, ready to review and Save.

If you change which **plugins** are enabled, Save asks whether to **Restart Now** or **Later**. Plugins only load when the program starts.

---

## Input Channels

One row per analog input (AI) channel on every connected device.

| Column | Meaning |
|---|---|
| **Channel** | Physical channel (`ai0`, `ai1`, …). Read-only. |
| **DAQ** | Device or module the channel is on. Read-only. |
| **Input Type** | What kind of signal the channel measures (Voltage, Current, …), read from the card. **Only shown when some channel offers more than one type.** Otherwise the column is hidden. |
| **Transducer** | Link a sensor from the [Transducers](#transducers) tab. Its values fill in this row and the fields lock (greyed out). Pick the blank entry to unlink. |
| **Min / Max** | Expected signal range, in the unit shown after Max (V or A). This is the range handed to the card, so it picks the best gain. |
| **Unit** | Unit for Min/Max, set by the Input Type. |
| **Terminal Configuration** | `RSE`, `NRSE` or `DIFF`. When a channel is ticked, only configurations the card supports are offered. |
| **Mx**, **b** | Scaling: *reading = Mx × signal + b*. Leave blank for no scaling (saved as 1 and 0). |
| **Scaled Units** | Unit after scaling (psi, degC, gpm, …). See [Units](#units-green-red-and-respelling). |
| **Device Name** | The name shown on the graph and in recordings. **Required and must be unique** for every ticked channel. |
| **Selected** | Tick to acquire this channel. |

**Helpful behaviour**

- **Ticking a channel** fills Min/Max with the card's full range (unless they are already filled in or a transducer is linked).
- **Hover over Min or Max** to see the range the card supports on that channel.
- **Out-of-range values are clamped.** If you type a Min/Max outside what the card accepts, it is pulled back to the limit and the field flashes red briefly.
- **Transducer list is filtered.** A channel only offers transducers whose output is the right kind of signal (a 4–20 mA sensor shows on current inputs, not voltage) *and* whose output range fits the card. mA and A are treated as the same signal and converted automatically.

### Differential (DIFF) inputs

On multiplexed cards (USB-6001/6002/6003, USB-621x and similar), a DIFF channel uses **two pins**: `aiN` is the + input and `aiN + half` is the − input.

| Card | Pairs |
|---|---|
| 8 AI pins (USB-600x) | ai0/ai4, ai1/ai5, ai2/ai6, ai3/ai7 |
| 16 AI pins (USB-621x) | ai0/ai8 … ai7/ai15 |

- Only the **lower half** of the pins can be set to DIFF. The upper-half pins don't offer it, and hovering their Terminal Configuration says which channel to use instead.
- Setting a channel to DIFF **locks its partner**: the partner row is unticked, cleared, greyed out, and its tooltip names the channel using it. Set the owner back to RSE/NRSE to free it.
- **C-Series modules** in a cDAQ/cRIO chassis give each channel its own pin pair, so none of this pairing applies to them.

---

## Output Channels

One row per analog output (AO) channel.

| Column | Meaning |
|---|---|
| **Channel**, **DAQ** | Physical channel and device. Read-only. |
| **Min / Max** | Output range, in the unit shown (V or A). Used by the Function Generator and other apps that drive outputs. |
| **Unit** | Set by the Output Type. |
| **Output Type** | Voltage or Current. Only shown when some channel offers a choice. |
| **Device Name** | Name used in the main window and apps. |
| **Selected** | Tick to make the output available. Ticking fills Min/Max with the card's widest range. |

As on the Input tab, hovering Min/Max shows the card's range and out-of-range values are clamped.

> Each ticked **voltage** output that the card can read back internally adds a hidden input channel to that card. On multiplexed cards this lowers the highest AI sample rate. Save warns you if the rate is now too high (see [What is checked](#what-is-checked-when-you-save)).

---

## Custom Channels

Two calculated channels, **cu0** and **cu1**, worked out from one or two input channels.

| Column | Meaning |
|---|---|
| **Channel** | `cu0` or `cu1`. Read-only. |
| **A =** | First input channel. |
| **B =** | Second input channel, or **None**. Can't be the same as A. |
| **Expression \*** | The formula, using `A` and `B`. |
| **Device Name** | Name shown on the graph. |
| **Units** | Unit of the result. See [Units](#units-green-red-and-respelling). |
| **Selected** | Tick to calculate and plot this channel. |

**Expression rules**

- Variables: only **`A`** and **`B`**.
- Operators: `+ - * /` and `**` for powers (`^` also works).
- Functions: `log` (natural log), `log10`, `sqrt`, `abs`, `exp`, `sin`, `cos`, `tan`.
- Examples: `A + B`, `3*A**3 + 2*A**2 + A + 5`, `log(A)`, `1/A`, `2*A`.

The **Expression preview** box below the table shows each formula as rendered math as you type. *"can't parse — check syntax"* means the formula has an error.

**Which channels A and B offer**

- When a custom row is **ticked**, A and B list only the input channels ticked on the Input tab.
- When it is **unticked**, they list every input channel except pins locked as a DIFF − input.
- If the channel A pointed at goes away (unticked, or locked by DIFF), A goes blank rather than silently switching to another channel. Save then reports it.
- Hover over an item in the A/B lists to see that channel's Device Name.

**On save:** a ticked row must have an expression. If the expression uses `B`, a B channel must be chosen. If B is chosen but the expression doesn't use it, B is reset to None.

---

## Digital Channels

One section per device, with up to two tables.

### Static DIO

Every digital line (`port0/line0`, …), read or written on demand.

| Column | Meaning |
|---|---|
| **Channel**, **DAQ** | Line and device. Read-only. |
| **Direction** | **Input** or **Output**. |
| **Device Name** | Name used in the Calibration window, Custom Triggers, etc. |
| **Logic Level** | The card's logic voltage (e.g. `5.0V`, or `Low: 0.8V / High: 2V`), read from the driver. Read-only. |
| **Selected** | Tick to use the line. |

### PFI / Counter

Shown for devices whose counters can count pulses on a PFI pin. The title shows how many counters the device has.

| Column | Meaning |
|---|---|
| **Channel** | The PFI terminal (`PFI0`, …). |
| **DAQ** | Device. |
| **Select Channel** | The digital line that shares a pin with this PFI. If the driver reports which line it is, only that line is offered. Otherwise every free **Input** line is listed: pick the one wired to this PFI (see the card's pinout). |
| **Edge counter** | Tick to use this PFI as a counter. Only available once a line is chosen and a counter is free. |

When **Edge counter** is ticked:

- The chosen line in Static DIO is **forced to Input, unticked and greyed out**, because one pin can't be a plain input and a counter at the same time.
- A settings row appears underneath:

| Field | Meaning |
|---|---|
| **Measurement** | **Edge count** (total pulses, in counts) or **Frequency** (Hz). |
| **Unit** | `counts` or `Hz`. Read-only. |
| **Min / Max** | Edge count needs no range (greyed out, showing the counter's span). For Frequency, enter the expected range. The placeholder shows the card's limits, or for cards that work out frequency themselves, the smallest step they can show (one count per frame = the Refresh Rate). |
| **Mx**, **B** | Scaling, as on input channels. Blank = 1 and 0. |
| **Scaled Units** | Unit after scaling (gpm, rpm, …). |
| **Timer type** | **Hardware (per sample)**: read once per AI sample, clocked by the card's AI sample clock. Needs at least one ticked AI channel on the same card. **Software (per frame)**: read once per screen update. |

> **An edge counter is named by the Device Name of the line it reads.** Give that line a Device Name in Static DIO, or Save will refuse.

---

## Transducers

A library of up to 20 sensors. Link one to an input channel from the Input tab's **Transducer** column. Every field is then copied onto that channel and kept in sync.

| Column | Meaning |
|---|---|
| **Hardware Model** | The sensor's name. This is what the Input tab lists, so **it must be unique**. Renaming it updates every channel that uses it. |
| **Hardware Type** | Free-text description (e.g. "Pressure transducer"). |
| **Min / Max Output Range** | The electrical signal the sensor sends, e.g. `4` to `20`. |
| **Output Unit** | Unit of that signal: `V`, `mV`, `mA`, `A`, `uA`, `Ohms`, `kOhms` or `mV/V`. **This is what the sensor puts on the wire, not what it measures.** A pressure sensor outputs mA; psi goes in Scaled Units. |
| **Terminal Configuration** | RSE, NRSE or DIFF, copied to the channel. |
| **Mx**, **B** | Scaling from signal to reading. Blank = 1 and 0 once a Hardware Model is entered. |
| **Scaled Units** | Unit of the reading (psi, degC, L/min, …). |
| **Min / Max Signal Input** | The physical span the sensor measures, in Scaled Units. |
| **Unit** | Echoes Scaled Units, coloured green/red (see [Units](#units-green-red-and-respelling)). |

**Example: a 4–20 mA, 0–100 psi sensor**

| Field | Value |
|---|---|
| Min / Max Output Range | 4 / 20 |
| Output Unit | mA |
| Mx | 6250 *(100 psi ÷ 0.016 A)* |
| B | −25 |
| Scaled Units | psi |
| Min / Max Signal Input | 0 / 100 |

Linking it to a current input sets that channel's Min/Max to 0.004 / 0.02 A automatically.

> **Mx and B work on the channel's reading, and a current channel reads in amps**, not mA. That is why Mx is 6250 here: 0.004 A × 6250 − 25 = 0 psi, and 0.02 A × 6250 − 25 = 100 psi.

**Notes**

- Any edit here updates every input channel using this transducer straight away.
- Changing **Output Unit** re-filters which channels offer the transducer. If it no longer suits a channel's Input Type, that channel's link is dropped.
- **Thermocouples** (mV on the wire, degC on the channel): the mV range can't be converted to degC, so the channel keeps the card's range.

---

## Expert Settings

### Use default

Ticked by default. While it is ticked, **every setting below is reset to its default and greyed out**, except **Theme**. Untick it to change anything.

| Setting | Default |
|---|---|
| AI Sample Rate | 1000 Hz |
| AO Sample Rate | 1024 Hz |
| Max Buffer Size | 1024 |
| Duration to Acquire | 180 s |
| Refresh Rate | 10 Hz |
| Max Plot Points | 200000 |
| Duration to Plot | blank (whole recording) |
| Decimate to fit | off |
| Show estimated channels | off |
| Filter | Type lowpass, Mode FIR, Order 2, Cutoff 2 Hz, Apply to all channels |
| Cache to Disk | on, every 900 s |

### Sample Settings

| Setting | Meaning |
|---|---|
| **AI Sample Rate (Hz)** | How fast each input channel is sampled. Checked against the hardware when you save. |
| **AO Sample Rate (Hz)** | Output clock for the Function Generator. Only used by hardware-timed outputs (e.g. USB-6211, PCIe-6321); ignored by on-demand outputs like the USB-6009 or USB-6003. |
| **Max Buffer Size** | Size of the driver's input buffer. Bigger gives more cushion against lost samples if the program stalls briefly. Doesn't affect plots or recorded data. |
| **Duration to Acquire** + unit | Starting value for the main window's Duration to Acquire (ms, s, min, hr). It can still be changed per run there. |

### Plot Settings

| Setting | Meaning |
|---|---|
| **Refresh Rate (Hz)** | How often the screen updates. Also the frequency step of per-frame counters. |
| **Max Plot Points** | Most points drawn per channel. Display only; recordings are always full rate. |
| **Duration to Plot** + unit | Starting width of the plot window. Blank = the whole recording. |
| **Decimate to fit** | **On:** the whole plot window stays in view, thinned out to Max Plot Points (keeping peaks). **Off:** only the newest Max Plot Points samples are shown, at full detail. |
| **Theme** | Plot look: **Light** (white canvas) or **Instrument** (black canvas, high contrast). **Takes effect after restarting GioDAQ.** Not affected by Use default. |
| **Show estimated channels** | Also offer, in red, channels that aren't measured every sample: outputs with no internal readback, and Software-timed edge counters. |

### Filters

| Setting | Meaning |
|---|---|
| **Filter Type** | `off`, `lowpass`, `highpass`, `bandpass`, `bandstop`, `median`. |
| **Filter Mode** | `IIR (sosfilt)` or `FIR`. Disabled when the type is off. |
| **Order** | 1–12. |
| **Cutoff (Hz)** | Cutoff for lowpass/highpass. Lower edge for bandpass/bandstop. |
| **fh (Hz)** | Upper edge for bandpass/bandstop only. |
| **Apply to** | Which ticked input channels are filtered. Others pass through unfiltered. Picking none counts as all channels. |

Only the fields the chosen type uses are enabled.

### Data Recording Settings

| Setting | Meaning |
|---|---|
| **Cache to Disk** | Writes the recording to disk in chunks while it runs, so a long run doesn't all sit in memory. |
| **Cache Interval (s)** | How often a chunk is written. |

---

## Key Mapping

Keyboard shortcuts for the main window: **Pen**, **Run**, **Stop**, **Clear Graph**, **Save Data**.

1. Click **Assign Key** (it changes to *Press a key…*).
2. Press the key. Allowed: letters, digits, F1–F12, Space, Return/Enter, Escape, Tab, Backspace, Delete, Insert, Home, End, PageUp/PageDown, arrow keys. Modifiers (Ctrl/Shift/Alt) can't be used. Shift+A is the same as A.
3. **Clear** removes a binding.

One key can't be bound to two actions; you'll be told which action already has it. A key only works while its button is enabled in the main window.

---

## App Settings

Has its own row of sub-tabs.

### App Bar

Controls the **Apps bar** in the main window.

- **Built-in apps:** untick **Show on Apps bar** to hide an app (Static Lines, Function Generator, Gauge Adder, Custom Triggers).
- **Plugins:** one row per folder in the Plugins folder. A plugin lives in `Plugins\MyApp\MyApp.py`.
  - **Enable**: load it at the next start.
  - **Show on Apps bar**: show its button (only when enabled).
  - **Status**: `Loaded`, `Not loaded`, `Loads after restart`, `Unloads after restart`, `Failed to load` (hover for the reason), or `Cannot load: no MyApp.py in the folder`.
  - **Open Plugins Folder** opens it in Explorer.
- **Shortcuts:** buttons that start an outside program.
  - **Add Shortcut…**: choose an `.exe`. The button name defaults to the file name; edit it in **Button name**. A name is required.
  - **Show on Apps bar** shows or hides the button.
  - **Remove** deletes it. A program that has moved shows in red as *(not found)*.

### FG Custom Functions

Extra waveforms for the **Function Generator**.

**Custom Waveforms (point lists)**: two slots.

| Field | Meaning |
|---|---|
| **Name** | Name shown in the Function Generator. |
| **X Unit** | What x means: `cycle`, `%`, `degree` or `time`. |
| **Points** | `x:y` pairs separated by commas or semicolons, e.g. `0:0, 0.25:2.5, 0.5:0, 0.75:-2.5, 1:0`. At least 2 points; x must not go down. |

The status shows ✓ with the point count and y range, or ✗ with the problem.

**Math Functions**: two slots, a **Name** and an **Expression** in `t` (time) and `f` (frequency).

- Allowed: `t`, `f`, `pi`, `e`, `tau`, `sin cos tan asin acos atan atan2 sinh cosh tanh exp log log10 log2 sqrt abs fabs floor ceil pow power sign clip mod`. `^` works for powers.
- Example: `sin(2*pi*f*t) + 0.5*sin(6*pi*f*t)`
- A rendered preview appears under each expression, plus ✓ valid with the approximate output range at f = 1. The real output is clipped to each output channel's Min/Max.

Invalid functions **don't block saving**. Save lists them and asks *Save anyway?*

### Plot Lines

Up to 10 fixed reference lines drawn on the graph.

| Column | Meaning |
|---|---|
| **On** | Show the line. |
| **Label** | Text for the line. |
| **Axis** | `Y` (horizontal line at a reading) or `X` (vertical line at a time/sample). |
| **Limit** | **Single**: one value with an operator (`=`, `<`, `<=`, `>`, `>=`). **Double**: two values; the two operators always point in opposite directions, and changing one flips the other. |
| **Op / Value** (×2) | Operator(s) and value(s). The second pair only shows for Double. |
| **Unit** | The line is drawn on the axis with this unit. Y lists the units of your ticked channels. X also offers `samples`, `s` and `V`, which must match the X axis exactly. You can also type a unit. |
| **Color**, **Style** | Colour, and Solid / Dashed / Dotted. |

### Axis Ranges

The starting Y-axis range for each unit of your ticked channels. The main window's **Axis Ranges** dialog starts from these.

| Range | Meaning |
|---|---|
| **Auto** | Fit to the data. |
| **Widest Range** | Covers the widest scaled card range among channels in that unit. |
| **Narrowest Range** | Covers the narrowest. |
| **Custom** | Enter **Min** and **Max** (Min must be less than Max). |

Units used only by custom channels have no card range, so they only offer Auto and Custom. Rows follow your ticked channels; a choice is remembered for the session if a unit drops out and comes back.

### Units

Two tables, side by side, saved in the workbook.

**Custom units**: new units, written as `name = definition`, e.g. `cfm = foot^3 / minute`. They can then be typed anywhere a unit is asked for and used in conversion lists. Defaults:

```
gpm = gallon / minute
lpm = liter / minute
ccm = cubic_centimeter / minute
Nm = newton * meter
drop_per_min = 0.05 * milliliter / minute
Sun_drop_per_min = inch ** 3 / 250 / minute
```

**Conversion lists**: which units the main window's **⇆ Display Units** window and **Gauge Adder** offer. One comma-separated list per quantity, e.g. `psi, bar, kPa, MPa`. A channel is offered the list that measures the same quantity as its unit. Defaults:

```
psi, bar, mbar, kPa, MPa, Pa, inHg
gpm, lpm, ccm, cm^3/min, in^3/min, drop_per_min, Sun_drop_per_min
degC, degF, K
N, lbf
in, mm, m
Nm, ft*lbf, in*lbf
```

**Add row** / **Remove row** edit a table; **Reset to defaults** puts the lists above back (applied when you Save).

These tables are checked on Save, and **any bad row stops the save**:

- A custom unit must be written as `name = definition`, and the definition must be valid units.
- A conversion list needs at least two units, all known, all measuring the same quantity.

---

## What is checked when you save

Save stops and lists every problem it finds. Fix them and Save again.

**Input channels (ticked only)**
- Device Name filled in and unique.
- Min and Max filled in, numeric, and Min < Max.
- Range fits one the card supports (the message lists the supported ranges).
- Terminal configuration is one the card supports.
- A linked transducer outputs a signal the channel accepts and has numeric ranges.
- DIFF is only on a lower-half pin, and its partner isn't also ticked.

**Custom channels (ticked only)**
- A is chosen, and A/B are ticked input channels (not locked by DIFF).
- An expression is entered and valid. If it uses B, a B channel is chosen.

**Output channels (ticked only)**
- Min and Max filled in, numeric, Min < Max, and within a range the card supports.

**Other**
- Edge counters: the line they read has a Device Name.
- Axis Ranges: Custom rows have numeric Min < Max.
- Shortcuts: each has a button name.
- Units tables: every row is valid.
- FG Custom Functions: problems are listed, but you may save anyway.

**AI sample rate.** Save works out the highest rate the hardware can run with your ticked channels (plus a readback channel for each voltage output it can read back). If your rate is higher, you can **Lower to *N* Hz** or **Cancel** the save.

**Blank scaling.** Blank Mx/b on ticked inputs, named transducers and ticked edge counters are saved as **1** and **0**.

---

## Units: green, red and respelling

**Scaled Units** (Input Channels, Transducers, edge counters) and **Units** (Custom Channels) are free text, but the program checks them:

- **Green**: a recognised unit. Hover to see what it measures (Pressure, Volumetric flow, Torque / Energy, …).
- **Red, bold**: not recognised. You can still save, but it can't be converted and won't get a conversion list.
- **Respelled when you leave the field**: recognised units are shortened to their standard symbol, so `inches` → `in` and `gallons/minute` → `gal/min`. This keeps one unit from appearing as several on the graph. Spellings the program depends on (`degC`, `Ohms`, `uA`) are never changed.
- Units you add under App Settings → Units are recognised too.

---

## Troubleshooting

| Problem | What to check |
|---|---|
| **A device or channel is missing** | It must be connected and visible in NI MAX *before* the window opens. Close and reopen Settings after plugging it in. |
| **The Input Type column isn't there** | Normal. It is only shown when some channel supports more than one type. |
| **A transducer isn't in the Transducer list** | Its Output Unit must match the channel's signal type (V vs. A), and its output range must fit inside the card's range. |
| **Row is greyed out with a "Not available" tooltip** | Another channel is using it as the − input of a DIFF pair. Set that channel back to RSE/NRSE. |
| **A digital line is greyed out** | An edge counter on a PFI is using it. Untick Edge counter to free it. |
| **Edge counter can't be ticked** | Choose a line in Select Channel first. If it's still disabled, every counter that can read that PFI is already in use. |
| **Expert fields are greyed out** | Untick **Use default**. |
| **Theme didn't change** | Restart GioDAQ. |
| **New plugin doesn't appear** | Tick **Enable**, Save, and restart. Check the Status column. |
| **Load Settings says "Invalid Settings File"** | The workbook needs an `input_settings` sheet with `Channel` and `Selected Channel` columns. |
| **Loaded a file but nothing changed** | Loading only fills in the window. Click **Save Settings** to make it active. |
| **Save As didn't change anything** | Expected. Save As only writes a copy. |

---

## Workbook sheets reference

For anyone opening `default_settings.xlsx` directly. **Editing by hand isn't recommended.** The window checks everything; Excel doesn't.

| Sheet | Contents |
|---|---|
| `input_settings` | Input channels: Channel, DAQ, Input Type, Transducer, Min, Max, Range Unit, Terminal Configuration, Mx, b, Scaled Units, Device Name, Selected Channel |
| `output_settings` | Output channels: Channel, DAQ, Output Type, Min, Max, Range Unit, Device Name, Selected Channel |
| `custom_channel_settings` | Custom channels: Channel, First Channel, Operation, Second Channel, Device Name, Units, Selected Channel |
| `digital_settings` | Static DIO lines: Channel, DAQ, Direction, Device Name, Selected Channel |
| `counter_settings` | PFI counters: Channel, DAQ, Line, Device Name, Edge Counter, Measurement, Units, Min, Max, Mx, b, Scaled Units |
| `expert_settings` | Setting / Value / Use Default |
| `transducers_settings` | The 20 transducer rows |
| `key_mappings` | Action / Key |
| `app_fg_functions` | Custom waveforms and math functions |
| `app_plot_lines` | Plot lines (`=` is stored as blank so Excel doesn't read it as a formula) |
| `app_bar` | Built-in app and plugin visibility, plugin Enabled |
| `app_shortcuts` | Shortcut Name / Path / Show |
| `axis_ranges` | Unit / Range / Min / Max |
| `units` | Custom units and conversion lists. A sheet that doesn't check out is ignored and the defaults are used. |

Min/Max are always in the unit named in **Range Unit**: volts for voltage channels, **amps** (not mA) for current channels.
