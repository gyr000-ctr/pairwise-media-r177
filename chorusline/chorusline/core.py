"""Fractional-delay chorus effect.

The effect is built around two persistent state structures:

* a circular delay line (one slot written per input sample, no copying), and
* a running LFO phase in ``[0, 2*pi)``.

For every sample exactly two adjacent taps are read from the delay line and
linearly interpolated, so the per-sample cost is O(1) and a block of one
million samples is processed well within the performance budget.  No
convolution (or per-sample buffer copying) is ever performed.

Deterministic boundary behaviour (all of these raise ``ValueError``):

* ``delay_ms`` must be a positive finite real number (``0`` is rejected);
* ``depth_ms`` must be a non-negative finite real number (negative rejected);
* ``rate_hz`` must be a positive finite real number (``0`` is rejected);
* a block containing a non-finite sample (``NaN`` or infinity) is rejected.

The LFO delay is clamped at zero for configurations where
``delay_ms - depth_ms`` would otherwise ask to read samples from the future.
"""

import math
import numbers

_TWO_PI = 2.0 * math.pi
#: Internal audio sample rate used to turn milliseconds into samples.
SAMPLE_RATE = 48000.0


def _real_finite(value, name):
    """Validate *value* as a finite real number and return it as a float."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError("%s must be a finite real number" % name)
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("%s must be a finite real number" % name)
    return value


class ChorusLine:
    """LFO-modulated fractional delay line (chorus/flanger style)."""

    #: Wet/dry mix used by :meth:`process`; both weights sum to one.
    _WET = 0.5
    _DRY = 0.5

    def __init__(self, delay_ms, depth_ms, rate_hz):
        delay_ms = _real_finite(delay_ms, "delay_ms")
        depth_ms = _real_finite(depth_ms, "depth_ms")
        rate_hz = _real_finite(rate_hz, "rate_hz")
        if delay_ms <= 0.0:
            raise ValueError("delay_ms must be positive")
        if depth_ms < 0.0:
            raise ValueError("depth_ms must be non-negative")
        if rate_hz <= 0.0:
            raise ValueError("rate_hz must be positive")

        self._delay_ms = delay_ms
        self._depth_ms = depth_ms
        self._rate_hz = rate_hz

        # Nominal and peak delay expressed in samples.
        self._base_delay = delay_ms * SAMPLE_RATE / 1000.0
        self._depth = depth_ms * SAMPLE_RATE / 1000.0

        # Longest delay ever read, plus room for the two interpolation taps.
        # Keeping the ring at least max_delay + 2 long guarantees that the
        # tapped sample and the one before it have not been overwritten yet.
        max_delay = math.ceil(self._base_delay + self._depth)
        self._size = int(max_delay) + 2

        # Persistent structures: circular delay line and LFO phase.
        self._buffer = [0.0] * self._size
        self._write_index = 0
        self._phase = 0.0
        self._omega = _TWO_PI * rate_hz / SAMPLE_RATE

    # ------------------------------------------------------------------
    # configuration accessors
    # ------------------------------------------------------------------
    def wet_dry(self):
        """Return the ``(wet, dry)`` weights; they always sum to one."""
        return (self._WET, self._DRY)

    def gain(self):
        """Normalisation coefficient applied to the wet/dry mix."""
        wet, dry = self.wet_dry()
        total = wet + dry
        if total <= 0.0:  # defensive; the fixed weights sum to one
            return 0.0
        return min(1.0, 1.0 / total)

    # ------------------------------------------------------------------
    # LFO
    # ------------------------------------------------------------------
    def delay_at(self, t):
        """Return the fractional delay, in samples, at time ``t`` seconds."""
        if isinstance(t, bool) or not isinstance(t, numbers.Real):
            raise ValueError("t must be a finite real number")
        t = float(t)
        if not math.isfinite(t):
            raise ValueError("t must be a finite real number")
        delay = self._base_delay + self._depth * math.sin(
            _TWO_PI * self._rate_hz * t
        )
        if delay < 0.0:
            delay = 0.0
        return delay

    # ------------------------------------------------------------------
    # streaming
    # ------------------------------------------------------------------
    def process(self, block):
        """Process ``block`` in O(len(block)) time and return a new list."""
        try:
            samples = list(block)
        except TypeError:
            raise ValueError("block must be iterable")

        # Whole-block validation gives a deterministic ValueError even if a
        # NaN occurs halfway through (no partially updated state).
        try:
            if not all(map(math.isfinite, samples)):
                raise ValueError("block contains a non-finite sample")
        except TypeError:
            raise ValueError("block contains a non-numeric sample")

        size = self._size
        buf = self._buffer
        idx = self._write_index
        phase = self._phase
        omega = self._omega
        base = self._base_delay
        depth = self._depth
        wet = self._WET
        dry = self._DRY
        sin = math.sin
        two_pi = _TWO_PI

        out = []
        push = out.append

        for x in samples:
            # --- circular delay line: one write per sample ---
            buf[idx] = x

            # --- LFO phase drives the fractional delay ---
            d = base + depth * sin(phase)
            if d < 0.0:
                d = 0.0
            i = int(d)          # integer part of the delay
            frac = d - i        # fractional part in [0, 1)
            q = idx - i         # two adjacent taps (negative = wrapped tail)
            push(
                wet * (buf[q] * (1.0 - frac) + buf[q - 1] * frac)
                + dry * x
            )

            phase += omega
            if phase >= two_pi:
                phase -= two_pi

            idx += 1
            if idx == size:
                idx = 0

        # Persist the ring pointer and LFO phase for the next block.
        self._write_index = idx
        self._phase = phase
        return out
