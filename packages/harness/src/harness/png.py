"""The one screenshot format we accept: a plain 1280x720 PNG of bounded size.

Structure and decompression are checked before an image from an untrusted worker or
desktop is saved. Nothing here says that its pixels are true.
"""

import base64
import struct
import zlib
from collections.abc import Iterator

from harness.errors import WorkerProtocolError

WIDTH, HEIGHT = 1280, 720
MAX_IMAGE = 4 * 1024 * 1024  # Maximum image bytes.
SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {2: 3, 6: 4}  # PNG color type -> channels: RGB and RGBA only.


def png_bytes(encoded: str) -> bytes:
    """Decode and check an image that arrived as base64 text."""
    if len(encoded) > (MAX_IMAGE + 2) // 3 * 4:
        raise WorkerProtocolError("image limit")
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise WorkerProtocolError("invalid viewport PNG") from error
    check_png(data)
    return data


def check_png(data: bytes) -> None:
    try:
        if len(data) > MAX_IMAGE or not data.startswith(SIGNATURE):
            raise ValueError("PNG required")
        chunks = _chunks(data)
        kind, header = next(chunks, (b"", b""))
        if kind != b"IHDR":
            raise ValueError("PNG header")
        channels = _channels(header)
        pixels = bytearray()
        for kind, body in chunks:
            # Viewport captures need no profiles or text, which could hide a zip bomb.
            if kind not in (b"IDAT", b"IEND"):
                raise ValueError("unsupported PNG chunk")
            pixels.extend(body)
        _check_pixels(bytes(pixels), channels)
    except (ValueError, struct.error, zlib.error) as error:
        raise WorkerProtocolError("invalid viewport PNG") from error


def _chunks(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Each chunk's type and body; the data must end exactly at an empty IEND."""
    offset, kind = len(SIGNATURE), b""
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError("truncated PNG")
        (size,) = struct.unpack_from(">I", data, offset)
        end = offset + 12 + size
        if end > len(data):
            raise ValueError("truncated PNG chunk")
        kind, body = data[offset + 4 : offset + 8], data[offset + 8 : end - 4]
        if zlib.crc32(kind + body) != struct.unpack_from(">I", data, end - 4)[0]:
            raise ValueError("PNG checksum")
        if kind == b"IEND" and (size or end != len(data)):
            raise ValueError("PNG trailing data")
        yield kind, body
        offset = end
    if kind != b"IEND":
        raise ValueError("incomplete PNG")


def _channels(header: bytes) -> int:
    width, height, depth, color, *methods = struct.unpack(">IIBBBBB", header)
    if (width, height, depth) != (WIDTH, HEIGHT, 8) or any(methods):
        raise ValueError("viewport PNG required")
    if color not in CHANNELS:
        raise ValueError("RGB or RGBA required")
    return CHANNELS[color]


def _check_pixels(compressed: bytes, channels: int) -> None:
    """Inflate no more than the expected raster, then check each row's filter type."""
    stride = WIDTH * channels + 1
    expected = HEIGHT * stride
    inflater = zlib.decompressobj()
    raw = inflater.decompress(compressed, expected + 1)
    if len(raw) != expected or not inflater.eof or inflater.unused_data:
        raise ValueError("invalid PNG pixels")
    if any(raw[index] > 4 for index in range(0, len(raw), stride)):
        raise ValueError("PNG filter")
