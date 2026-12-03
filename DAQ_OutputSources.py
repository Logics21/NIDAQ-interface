"""
DAQ_OutputSources.py
--------------------
Per-sample estimates of analog OUTPUT channels, built from what the programs
driving them publish.

An AO channel the hardware can read back (an internal channel such as
Dev1/_ao0_vs_aognd) is measured and never comes here. One it cannot read back
is only known from whoever drives it, so every driver — the Function Generator
or any app — publishes what it writes through three calls:

    set_value(channel, value)
        an on-demand write just happened; the output holds `value` from now
        until the next publish
    set_waveform(channel, samples, rate, repeat)
        a hardware-timed buffer just started playing at `rate` S/s; with
        repeat the buffer regenerates, without it the last sample holds
    release(channel)
        the driver stops describing the channel; the value being output at
        that moment stays held, as the DAC holds its last code

Every publish is stamped with the AI sample index current at that moment, so
a value lands on the sample where it happened instead of being smeared across
an acquisition frame. The index comes from the PC clock, re-anchored to the AI
sample count once per frame by the acquisition loop (see anchor): no driver
call per publish, and no drift between the PC clock and the card's clock
builds up. Before acquisition starts (or from an earlier run) the stamp's
wall-clock time is converted against the run's start instead.

`evaluate(channel, s0, n)` returns the estimate for AI samples s0 .. s0+n-1.
NaN marks samples nothing has described.

A publish can arrive after the samples it applies to were already evaluated —
a stamp taken before a slow start() call is in the past by the time it lands.
`take_revision(channel)` then returns the earliest sample that changed, and the
caller evaluates that span again and overwrites what it stored, so the change
lands on the sample it belongs to rather than at the next frame.

Thread-safe: drivers publish from worker threads while the acquisition thread
evaluates.
"""

import math
import threading
import time

import numpy as np


class _Stamp:
    __slots__ = ("t", "run_id", "index")

    def __init__(self, t, run_id, index):
        self.t = t              # time.perf_counter() at publish
        self.run_id = run_id    # acquisition run the index belongs to
        self.index = index      # AI sample index at publish, or None


class _Entry:
    __slots__ = ("stamp", "kind", "value", "samples", "rate", "repeat")

    def __init__(self, stamp, kind, value=None, samples=None, rate=None,
                 repeat=False):
        self.stamp = stamp
        self.kind = kind            # 'value' or 'wave'
        self.value = value
        self.samples = samples
        self.rate = rate
        self.repeat = repeat


class OutputSources:
    """AO estimate timelines, one per full channel name ('Dev1/ao0')."""

    def __init__(self):
        self._lock = threading.Lock()
        self._timelines = {}            # channel -> [_Entry], oldest first
        self._evaluated = {}            # channel -> AI index evaluated up to (excl.)
        self._revised = {}              # channel -> earliest index a late publish changed
        self._run_id = None             # current acquisition run, or None
        self._t0 = None                 # perf_counter of AI sample 0 of that run
        self._ai_rate = None
        self._anchor = None             # (AI sample index, perf_counter) — see anchor

    # ------------------------------------------------------------------
    # Acquisition side
    # ------------------------------------------------------------------

    def begin_run(self, run_id, t0, ai_rate):
        """An acquisition run started: AI sample 0 was taken at perf time t0."""
        with self._lock:
            self._run_id = run_id
            self._t0 = float(t0)
            self._ai_rate = float(ai_rate)
            self._anchor = (0, float(t0))
            self._evaluated.clear()
            self._revised.clear()

    def end_run(self):
        with self._lock:
            self._run_id = None
            self._anchor = None

    def anchor(self, index, t):
        """AI sample `index` had just been read at perf time `t`.

        Called by the acquisition loop after each frame read. Stamps count
        AI samples on from the latest anchor at the AI rate, so the PC clock
        is only trusted over one frame and its drift against the card's
        clock never builds up.
        """
        with self._lock:
            if self._run_id is not None:
                self._anchor = (int(index), float(t))

    def evaluate(self, channel, s0, n, keep_from=None):
        """float32 estimate for AI samples s0 .. s0+n-1 (NaN where undescribed).

        Afterwards, entries that cannot affect any sample from `keep_from` on
        are dropped (default s0+n). Pass an earlier index to keep what a later
        revision of already-evaluated samples back to there would need.
        """
        out = np.full(n, np.nan, dtype=np.float32)
        with self._lock:
            # Recorded even when nothing describes the channel yet, so a first
            # publish stamped in the past is still caught (see _append).
            self._evaluated[channel] = max(self._evaluated.get(channel, 0), s0 + n)
            entries = self._timelines.get(channel)
            if not entries or self._ai_rate is None:
                return out
            starts = self._resolved_starts(entries)
            last = len(entries) - 1
            for k, entry in enumerate(entries):
                lo = max(0, min(n, math.ceil(starts[k]) - s0))
                hi = n if k == last else max(0, min(n, math.ceil(starts[k + 1]) - s0))
                if hi <= lo:
                    continue
                idx = np.arange(s0 + lo, s0 + hi, dtype=np.float64)
                out[lo:hi] = self._entry_values(entry, idx, starts[k])
            # Keep the entry active at keep_from and everything after it;
            # earlier ones are finished.
            horizon = s0 + n if keep_from is None else keep_from
            first = 0
            for k in range(1, len(entries)):
                if starts[k] <= horizon:
                    first = k
            if first:
                del entries[:first]
        return out

    def take_revision(self, channel):
        """Earliest already-evaluated AI index a late publish changed on
        `channel`, or None; cleared by the call."""
        with self._lock:
            return self._revised.pop(channel, None)

    # ------------------------------------------------------------------
    # Driver side
    # ------------------------------------------------------------------

    def set_value(self, channel, value):
        stamp = self._stamp()
        with self._lock:
            self._append(channel, _Entry(stamp, 'value', value=float(value)))

    def sample_now(self):
        """AI sample index of this moment, counted on from the latest anchor;
        None when nothing is acquiring."""
        st = self._stamp()
        return st.index

    def stamp(self):
        """The current moment as a stamp, for a driver to take around a call
        whose exact moment it cannot see (see set_waveform's started_between)."""
        return self._stamp()

    def set_waveform(self, channel, samples, rate, repeat, started_between=None):
        """`started_between` = (stamp before, stamp after) the AO task's
        start() call. The card begins generating somewhere inside that call,
        which over USB takes long enough to matter, so the waveform is
        anchored at its midpoint rather than at this publish."""
        samples = np.asarray(samples, dtype=np.float64).ravel()
        if samples.size == 0:
            raise ValueError("set_waveform needs at least one sample")
        if not rate or float(rate) <= 0:
            raise ValueError("set_waveform needs a positive rate")
        if started_between is not None:
            stamp = self._midpoint(*started_between)
        else:
            stamp = self._stamp()
        with self._lock:
            self._append(channel, _Entry(stamp, 'wave', samples=samples.copy(),
                                         rate=float(rate), repeat=bool(repeat)))

    def release(self, channel):
        """Stop describing `channel`; the value output at this moment holds."""
        stamp = self._stamp()
        with self._lock:
            entries = self._timelines.get(channel)
            if not entries:
                return
            active = entries[-1]
            if active.kind == 'value':
                return              # already a held value
            # Seconds the waveform has been playing, from wall-clock times —
            # both stamps carry one, whether or not acquisition is running.
            elapsed = max(0.0, stamp.t - active.stamp.t)
            held = float(self._wave_at(active, np.array([elapsed * active.rate]))[0])
            self._append(channel, _Entry(stamp, 'value', value=held))

    def clear(self):
        with self._lock:
            self._timelines.clear()

    # ------------------------------------------------------------------
    # Internals (call with the lock held where noted)
    # ------------------------------------------------------------------

    def _stamp(self):
        """Stamp for now: the AI sample index counted on from the latest
        anchor, fixed at publish so later anchors do not move it."""
        t = time.perf_counter()
        with self._lock:
            run_id, anchor = self._run_id, self._anchor
            if run_id is None or anchor is None:
                return _Stamp(t, None, None)
            index = anchor[0] + (t - anchor[1]) * self._ai_rate
        return _Stamp(t, run_id, index)

    @staticmethod
    def _midpoint(a, b):
        """Stamp halfway between stamps a and b. The sample index is kept
        only when both have one from the same run; otherwise the wall-clock
        midpoint is converted like any other unindexed stamp."""
        index = None
        if (a.index is not None and b.index is not None
                and a.run_id == b.run_id):
            index = 0.5 * (a.index + b.index)
        run_id = a.run_id if a.run_id == b.run_id else None
        return _Stamp(0.5 * (a.t + b.t), run_id, index)

    def _append(self, channel, entry):
        """Add an entry (lock held). If it starts before what has already been
        evaluated for this run, note the earliest sample it changed."""
        entries = self._timelines.setdefault(channel, [])
        entries.append(entry)
        done = self._evaluated.get(channel)
        if done is None or self._ai_rate is None or self._run_id is None:
            return
        start = self._resolved_starts(entries)[-1]
        if start < done:
            first = max(0, int(math.ceil(start)))
            prev = self._revised.get(channel)
            self._revised[channel] = first if prev is None else min(prev, first)

    def _resolve(self, stamp):
        """AI sample index of a stamp in the current run (lock held)."""
        if stamp.index is not None and stamp.run_id == self._run_id:
            return float(stamp.index)
        return (stamp.t - self._t0) * self._ai_rate

    def _resolved_starts(self, entries):
        """Start index of each entry, never earlier than the one before it.

        An indexed stamp and a converted wall-clock stamp can disagree by a
        few samples; publishes arrive in order, so order wins.
        """
        starts = []
        prev = -math.inf
        for e in entries:
            s = max(self._resolve(e.stamp), prev)
            starts.append(s)
            prev = s
        return starts

    def _entry_values(self, entry, ai_idx, start):
        if entry.kind == 'value':
            return entry.value
        # AO sample position for each AI sample. The DAC holds each code until
        # the next, so the AO sample in effect is the one at or before it.
        pos = (ai_idx - start) * (entry.rate / self._ai_rate)
        return self._wave_at(entry, pos)

    @staticmethod
    def _wave_at(entry, pos):
        j = np.floor(pos).astype(np.int64)
        size = entry.samples.size
        if entry.repeat:
            j = np.mod(j, size)
        else:
            j = np.clip(j, 0, size - 1)
        return entry.samples[j]
