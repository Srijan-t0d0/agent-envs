"""Check that the view-only noVNC observer requires the attempt's password."""

import asyncio
import struct
from urllib.parse import urlsplit

from harness.png import HEIGHT, WIDTH


async def observer_auth(observer_url: str, password: str | None) -> bool:
    """Exercise RFB auth through published noVNC websocket, not private VNC."""
    from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
    from cryptography.hazmat.primitives.ciphers import Cipher, modes
    from websockets.asyncio.client import connect
    from websockets.typing import Subprotocol

    url = urlsplit(observer_url)
    async with asyncio.timeout(8):
        async with connect(
            f"ws://{url.netloc}/websockify",
            subprotocols=[Subprotocol("binary")],
            max_size=1024 * 1024,
            proxy=None,
        ) as websocket:
            buffer = bytearray()

            async def read(size: int) -> bytes:
                while len(buffer) < size:
                    part = await websocket.recv()
                    if not isinstance(part, bytes):
                        raise TypeError("binary RFB required")
                    buffer.extend(part)
                result = bytes(buffer[:size])
                del buffer[:size]
                return result

            if await read(12) != b"RFB 003.008\n":
                raise ValueError("Unexpected RFB protocol")
            await websocket.send(b"RFB 003.008\n")
            count = (await read(1))[0]
            security_modes = await read(count)
            if security_modes != b"\x02":
                raise ValueError(
                    "VNC password authentication must be the only security type"
                )
            if password is None:
                return False  # Server requires auth before framebuffer access.
            await websocket.send(b"\x02")
            challenge = await read(16)
            key = bytes(
                int(f"{byte:08b}"[::-1], 2)
                for byte in password.encode().ljust(8, b"\0")
            )
            # DES is required by legacy VNC auth. Equal 3DES keys implement DES,
            # in-process so neither the password nor its reversible key enters argv.
            encryptor = Cipher(TripleDES(key * 3), modes.ECB()).encryptor()
            response = encryptor.update(challenge) + encryptor.finalize()
            await websocket.send(response)
            if await read(4) != b"\0\0\0\0":
                return False
            await websocket.send(b"\x01")  # Shared view; no exclusive takeover.
            header = await read(24)
            if struct.unpack(">HH", header[:4]) != (WIDTH, HEIGHT):
                raise ValueError("Observer display geometry mismatch")
            name_size = struct.unpack(">I", header[20:24])[0]
            if name_size > 256:
                raise ValueError("Observer name too large")
            await read(name_size)
            # Acceptance's exact saved bytes would gain an X prefix if VNC input worked.
            await websocket.send(struct.pack(">BBHI", 4, 1, 0, ord("X")))
            await websocket.send(struct.pack(">BBHI", 4, 0, 0, ord("X")))
            return True
