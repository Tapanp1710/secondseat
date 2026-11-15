"""Live meeting intelligence: audio ingestion → segmentation → transcription → the existing meeting pipeline.

Raw audio never leaves API process memory: it is held only until the segment it belongs to is transcribed, then dropped.
See docs/LIVE_MEETING_ARCHITECTURE.md.
"""
