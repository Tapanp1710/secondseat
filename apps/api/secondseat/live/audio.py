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
