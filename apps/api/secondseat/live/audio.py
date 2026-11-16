"""PCM utilities and an energy-based voice-activity segmenter. Pure Python + numpy: no I/O, no clocks, deterministic.

Audio format on the wire: 16 kHz, mono, signed 16-bit little-endian PCM. The browser resamples before sending.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2
FRAME_MS = 20
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 320


def ms_to_samples(ms: int) -> int:
    return ms * SAMPLE_RATE // 1000


def samples_to_ms(n: int) -> int:
    return n * 1000 // SAMPLE_RATE


def pcm16_to_float(pcm: bytes) -> np.ndarray:
    """Little-endian int16 PCM → float32 in [-1, 1]."""
    if len(pcm) % 2:
        raise ValueError("PCM16 data must have an even number of bytes")
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


def frame_rms(x: np.ndarray) -> np.ndarray:
    """RMS per 20 ms frame (a trailing partial frame is ignored)."""
    n = len(x) // FRAME_SAMPLES
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    f = x[: n * FRAME_SAMPLES].reshape(n, FRAME_SAMPLES)
    return np.sqrt(np.mean(f * f, axis=1))


@dataclass
class SegmenterConfig:
    speech_rms: float = 0.012          # absolute floor for speech energy (≈ -38 dBFS)
    noise_factor: float = 3.0          # speech when rms > noise_floor * factor (and above speech_rms)
    start_frames: int = 3              # 60 ms of energy to start a segment
    end_silence_ms: int = 700          # this much silence closes a segment
    min_speech_ms: int = 300           # shorter bursts are discarded as noise
    max_segment_ms: int = 15000        # force a final transcript at this length
    pre_roll_ms: int = 200             # audio kept before the detected start
    partial_every_ms: int = 1500       # a partial transcript at most this often while speaking
    partial_min_ms: int = 800          # and only once a segment is at least this long


@dataclass
class Segment:
    index: int
    start_ms: int                      # stream audio timeline
    end_ms: int
    pcm: bytes                         # dropped by the caller once transcribed
    final: bool


@dataclass
class Segmenter:
    """Feed ordered PCM; get back partial and final segments. State is per stream.

    The audio timeline is the stream's sample count, so timestamps come from audio position, not from wall-clock
    arrival time (network jitter and reconnection don't move them). Gaps (missing chunks) are reported by the caller via
    `gap(ms)`, which closes any open segment and advances the timeline without inventing audio."""
    cfg: SegmenterConfig = field(default_factory=SegmenterConfig)
    position: int = 0                  # samples consumed so far (stream timeline)
    noise_floor: float = 0.004
    _buf: bytearray = field(default_factory=bytearray)       # current segment's PCM (incl. pre-roll)
    _pre: bytearray = field(default_factory=bytearray)       # rolling pre-roll while idle
    _carry: bytearray = field(default_factory=bytearray)     # bytes not yet forming a whole frame
    _in_speech: bool = False
    _loud_run: int = 0
    _silence_ms: int = 0
    _speech_ms: int = 0
    _seg_start: int = 0
    _since_partial_ms: int = 0
    _index: int = 0

    def buffered_bytes(self) -> int:
        return len(self._buf) + len(self._pre) + len(self._carry)

    def feed(self, pcm: bytes) -> list[Segment]:
        out: list[Segment] = []
        data = bytes(self._carry) + pcm
        whole = len(data) - len(data) % (FRAME_SAMPLES * BYTES_PER_SAMPLE)
        self._carry = bytearray(data[whole:])
        rms = frame_rms(pcm16_to_float(data[:whole]))
        fb = FRAME_SAMPLES * BYTES_PER_SAMPLE
        for i, r in enumerate(rms):
            frame = data[i * fb:(i + 1) * fb]
            loud = r > max(self.cfg.speech_rms, self.noise_floor * self.cfg.noise_factor)
            if not self._in_speech:
                if not loud:  # adapt the noise floor only on quiet frames
                    self.noise_floor = 0.95 * self.noise_floor + 0.05 * float(r)
                self._pre += frame
                keep = ms_to_samples(self.cfg.pre_roll_ms) * BYTES_PER_SAMPLE
                if len(self._pre) > keep:
                    del self._pre[: len(self._pre) - keep]
                self._loud_run = self._loud_run + 1 if loud else 0
                if self._loud_run >= self.cfg.start_frames:
                    self._in_speech = True
                    self._buf = bytearray(self._pre)
                    self._pre = bytearray()
                    self._seg_start = self.position + FRAME_SAMPLES - len(self._buf) // BYTES_PER_SAMPLE
                    self._speech_ms = self._loud_run * FRAME_MS
                    self._silence_ms = 0
                    self._since_partial_ms = 0
            else:
                self._buf += frame
                self._since_partial_ms += FRAME_MS
                if loud:
                    self._speech_ms += FRAME_MS
                    self._silence_ms = 0
                else:
                    self._silence_ms += FRAME_MS
                seg_ms = samples_to_ms(len(self._buf) // BYTES_PER_SAMPLE)
                if self._silence_ms >= self.cfg.end_silence_ms or seg_ms >= self.cfg.max_segment_ms:
                    s = self._close(self.position + FRAME_SAMPLES)
                    if s:
                        out.append(s)
                elif self._since_partial_ms >= self.cfg.partial_every_ms and seg_ms >= self.cfg.partial_min_ms:
                    self._since_partial_ms = 0
                    out.append(Segment(self._index, samples_to_ms(self._seg_start), samples_to_ms(self.position + FRAME_SAMPLES),
                                       bytes(self._buf), final=False))
            self.position += FRAME_SAMPLES
        return out

    def _close(self, end_pos: int) -> Segment | None:
        seg = None
        if self._speech_ms >= self.cfg.min_speech_ms:
            # trim trailing silence (keep 100 ms) so the transcript's end time is the end of speech
            trim = max(0, self._silence_ms - 100)
            pcm = bytes(self._buf[: len(self._buf) - ms_to_samples(trim) * BYTES_PER_SAMPLE]) if trim else bytes(self._buf)
            seg = Segment(self._index, samples_to_ms(self._seg_start), samples_to_ms(end_pos) - trim, pcm, final=True)
            self._index += 1
        self._buf = bytearray()
        self._pre = bytearray()
        self._in_speech = False
        self._loud_run = 0
        self._silence_ms = 0
        self._speech_ms = 0
        return seg

    def flush(self) -> list[Segment]:
        """Close any open segment (pause, stop, meeting end). Carried partial-frame bytes are dropped."""
        self._carry = bytearray()
        if not self._in_speech:
            self._pre = bytearray()
            return []
        s = self._close(self.position)
        return [s] if s else []

    def gap(self, ms: int) -> list[Segment]:
        """Missing audio: close the open segment (never stitch speech across a hole) and advance the timeline."""
        out = self.flush()
        self.position += ms_to_samples(ms)
        return out

    def drop(self) -> None:
        """Discard all buffered audio without producing anything (access revoked, failure)."""
        self._buf, self._pre, self._carry = bytearray(), bytearray(), bytearray()
        self._in_speech, self._loud_run, self._silence_ms, self._speech_ms = False, 0, 0, 0


# ───────────── anti-aliased resampling (D-15) ─────────────
#
# Band-limited (windowed-sinc, Kaiser) polyphase resampler for any input rate 8-48 kHz (any positive integer rate in
# fact) to 16 kHz. Replaces plain linear interpolation, which has no low-pass filter: content above 8 kHz in a 44.1/48 kHz
# recording folded back into the speech band. Design: stopband from the lower Nyquist frequency (8 kHz when
# downsampling to 16 kHz), transition band RESAMPLE_TRANSITION_HZ wide below it, RESAMPLE_ATTEN_DB stopband attenuation.
# Output sample n sits exactly at input time n * rate / 16000 (symmetric kernel: zero delay), so lengths and timestamps
# are those of the input: n_out = floor(n_in * 16000 / rate). Each polyphase row is normalised to unit DC gain.
# Input already at the target rate is returned unchanged (bit-exact).

RESAMPLE_ATTEN_DB = 70.0
RESAMPLE_TRANSITION_HZ = 1000.0


def resample_design(rate: int, out_rate: int = SAMPLE_RATE) -> tuple[float, float, int]:
    """(cutoff Hz, transition Hz, half-length in input samples) of the anti-aliasing / anti-imaging filter."""
    lo_nyq = min(rate, out_rate) / 2.0
    trans = min(RESAMPLE_TRANSITION_HZ, lo_nyq / 8.0)
    cutoff = lo_nyq - trans / 2.0
    # Kaiser: length N ~ (A - 7.95) / (14.36 * df / fs); expressed as a duration it is independent of fs.
    half = int(np.ceil(0.5 * (RESAMPLE_ATTEN_DB - 7.95) / (14.36 * trans) * rate))
    return cutoff, trans, max(half, 2)


def _kaiser_beta(a: float) -> float:
    return 0.1102 * (a - 8.7) if a > 50 else 0.5842 * (a - 21) ** 0.4 + 0.07886 * (a - 21) if a >= 21 else 0.0


def resample(x: np.ndarray, rate: int, out_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Resample a mono float signal from `rate` to `out_rate` with a band-limited polyphase FIR. Returns float64 (or the
    input itself when the rates are equal). Length: floor(len(x) * out_rate / rate)."""
    from math import gcd

    rate, out_rate = int(rate), int(out_rate)
    if rate <= 0 or out_rate <= 0:
        raise ValueError("sample rates must be positive")
    if rate == out_rate:
        return x
    x = np.asarray(x, dtype=np.float64)
    n_in = len(x)
    n_out = n_in * out_rate // rate
    out = np.zeros(n_out, dtype=np.float64)
    if n_out == 0:
        return out
    g = gcd(rate, out_rate)
    up, down = out_rate // g, rate // g            # output n sits at input position n * down / up
    cutoff, _, half = resample_design(rate, out_rate)
    taps = np.arange(-half, half + 1, dtype=np.float64)
    fc = cutoff / rate                              # cycles per input sample
    beta = _kaiser_beta(RESAMPLE_ATTEN_DB)
    i0b = np.i0(beta)
    xp = np.concatenate([np.zeros(half), x, np.zeros(half + 1)])
    view = np.lib.stride_tricks.sliding_window_view(xp, len(taps))
    for n0 in range(min(up, n_out)):
        k0, p = divmod(n0 * down, up)
        u = taps - p / up                           # distance of each input sample from the output instant
        w = np.sinc(2.0 * fc * u) * np.i0(beta * np.sqrt(np.clip(1.0 - (u / (half + 1)) ** 2, 0.0, 1.0))) / i0b
        w /= w.sum()
        cnt = (n_out - 1 - n0) // up + 1
        rows = view[k0: k0 + down * (cnt - 1) + 1: down]
        out[n0::up] = rows @ w
    return out
