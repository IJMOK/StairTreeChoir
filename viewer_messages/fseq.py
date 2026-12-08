"""Write an uncompressed FSEQ v2 file (what FPP plays).

Header (32 bytes, little-endian), as tools/check_render.read_fseq reads it and FPP's FSEQFile.cpp:
  0 'PSEQ' | 4 u16 channel data offset | 6 minor 0 | 7 major 2 | 8 u16 variable header offset
  10 u32 channels per frame | 14 u32 frames | 18 u8 step ms | 19 flags 0
  20 compression 0 (low 4 bits) | 21 block count 0 | 22 sparse ranges 0 | 23 0 | 24 u64 unique id
then variable headers (u16 length incl. these 4 bytes, 2-char code, data), then the frames.
"""

from __future__ import annotations

import struct
import time


def _var(code: str, value: str) -> bytes:
    data = value.encode() + b"\0"
    return struct.pack("<H2s", 4 + len(data), code.encode()) + data


def build(frames: list[bytes], channels: int, step_ms: int, media: str = "") -> bytes:
    if not 1 <= step_ms <= 255:
        raise ValueError("step must fit in a byte")
    if any(len(f) != channels for f in frames):
        raise ValueError("every frame must be exactly `channels` bytes")
    var = _var("sp", "StairTreeChoir viewer_messages")
    if media:
        var += _var("mf", media)
    var_off = 32
    data_off = var_off + len(var)
    data_off += (-data_off) % 4                 # keep the frame data 4-byte aligned
    header = bytearray(struct.pack("<4sHBBHIIBBBBBBQ", b"PSEQ", data_off, 0, 2, var_off, channels,
                                   len(frames), step_ms, 0, 0, 0, 0, 0, int(time.time() * 1e6)))
    out = header + var
    out += b"\0" * (data_off - len(out))
    return bytes(out) + b"".join(frames)
