"""Shared constants."""

# Level used for "silent / offline". Also the lower clamp for levels on the wire.
SILENCE_DB = -120.0

# Added to RMS before log10 so digital silence maps to a finite value (-140 dB).
RMS_EPSILON = 1e-7
