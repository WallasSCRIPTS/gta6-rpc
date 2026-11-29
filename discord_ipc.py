"""Minimal Discord IPC client for Rich Presence — stdlib only.

Wire format: uint32 LE opcode | uint32 LE length | UTF-8 JSON body.
Opcodes: 0 handshake, 1 frame, 2 close, 3 ping, 4 pong.

Windows talks to the client through the named pipes \\\\.\\pipe\\discord-ipc-0..9;
Linux/macOS use a unix socket in XDG_RUNTIME_DIR (or /tmp).

Windows note: the I/O manager serializes requests on a synchronous pipe handle,
so a thread parked in a blocking ReadFile makes every WriteFile on the same
handle wait. The reader therefore polls with PeekNamedPipe and only reads once a
whole frame is buffered — no read is ever pending while we send.
"""

from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import time
import uuid

if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

OP_HANDSHAKE = 0
OP_FRAME = 1
OP_CLOSE = 2
OP_PING = 3
OP_PONG = 4

MAX_FRAME = 1 << 24


class DiscordIPCError(RuntimeError):
    """The Discord client is unreachable or rejected the handshake."""


def pipe_paths():
    """Yield every pipe path Discord may be listening on, in priority order."""
    if sys.platform == "win32":
        for i in range(10):
            yield "\\\\.\\pipe\\discord-ipc-%d" % i
        return

    base = (
        os.environ.get("XDG_RUNTIME_DIR")
        or os.environ.get("TMPDIR")
        or "/tmp"
    )
    for sub in ("", "snap.discord/", "app/com.discordapp.Discord/"):
        for i in range(10):
            yield os.path.join(base, sub, "discord-ipc-%d" % i)


class DiscordIPC:
    """One Rich Presence session. Call connect(), then set_activity()."""

    def __init__(self, client_id, timeout=10.0):
        self.client_id = str(client_id)
        self.timeout = timeout
        self.path = None
        self.last_error = None

        self._sock = None
        self._file = None
        self._handle = None
        self._kernel32 = None
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._fatal = None
        self._reader = None
        self._wlock = threading.Lock()

    # -- lifecycle ---------------------------------------------------------
    @property
    def connected(self):
        return self._ready.is_set() and not self._closed.is_set() and not self._fatal

    def connect(self):
        last_exc = None
        for path in pipe_paths():
            try:
                self._sock, self._file = self._open(path)
            except OSError as exc:
                last_exc = exc
                continue

            self.path = path
            # Handshake first, then start reading: writing and reading the same
            # pipe from two threads at once is racy on Windows.
            try:
                self._send(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
            except OSError as exc:
                last_exc = exc
                self.close()
                continue

            self._reader = threading.Thread(
                target=self._read_loop, name="discord-ipc", daemon=True
            )
            self._reader.start()

            if not self._ready.wait(self.timeout):
                self.close()
                raise DiscordIPCError("handshake timed out")
            if self._fatal:
                message = self._fatal
                self.close()
                raise DiscordIPCError(message)
            return self

        raise DiscordIPCError(
            "Discord IPC pipe not found — is the desktop client running?"
        ) from last_exc

    def close(self):
        if not self._closed.is_set():
            try:
                self._send(OP_CLOSE, {})
            except Exception:
                pass
            self._closed.set()

        for stream in (self._sock, self._file):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
        self._sock = None
        self._file = None
        self._handle = None

    # -- commands ----------------------------------------------------------
    def set_activity(self, activity, pid=None):
        """Publish an activity dict, or None to clear the presence."""
        if not self.connected:
            raise DiscordIPCError(self._fatal or self.last_error or "not connected")

        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": pid or os.getpid(), "activity": activity},
            "nonce": str(uuid.uuid4()),
        }
        self._send(OP_FRAME, payload)

    # -- transport ---------------------------------------------------------
    def _open(self, path, wait_ms=500):
        if sys.platform == "win32":
            # A busy pipe (another RPC client, or Discord still closing the last
            # connection) makes CreateFile block. WaitNamedPipe bounds that.
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
            kernel32.WaitNamedPipeW.restype = wintypes.BOOL
            if not kernel32.WaitNamedPipeW(path, wait_ms):
                error = ctypes.get_last_error()
                raise OSError(error, "pipe unavailable", path)

            handle_file = open(path, "r+b", buffering=0)
            self._kernel32 = kernel32
            self._kernel32.PeekNamedPipe.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
            ]
            self._kernel32.PeekNamedPipe.restype = wintypes.BOOL
            self._handle = msvcrt.get_osfhandle(handle_file.fileno())
            return None, handle_file

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5.0)
        sock.connect(path)
        return sock, None

    def _read_exact(self, count):
        chunks = []
        remaining = count
        while remaining > 0:
            if self._sock is not None:
                chunk = self._sock.recv(remaining)
            else:
                chunk = self._file.read(remaining)
            if not chunk:
                raise ConnectionError("Discord closed the connection")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _write_all(self, data):
        if self._sock is not None:
            self._sock.sendall(data)
            return

        written = self._file.write(bytes(data))
        if written != len(data):
            raise ConnectionError("short write to the Discord pipe")

    def _send(self, opcode, payload):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        frame = struct.pack("<II", opcode, len(body)) + body
        with self._wlock:
            self._write_all(frame)

    def _recv(self):
        """Blocking frame read (unix sockets only)."""
        opcode, length = struct.unpack("<II", self._read_exact(8))
        if length > MAX_FRAME:
            raise ConnectionError("Discord sent an oversized frame")
        body = self._read_exact(length) if length else b"{}"
        return opcode, self._decode(body)

    @staticmethod
    def _decode(body):
        try:
            return json.loads(body.decode("utf-8"))
        except ValueError:
            return {}

    # -- Windows: peek before reading --------------------------------------
    def _peek(self, size):
        """Return (bytes copied, total bytes buffered) without consuming."""
        buffer = ctypes.create_string_buffer(size)
        copied = wintypes.DWORD()
        available = wintypes.DWORD()
        if not self._kernel32.PeekNamedPipe(
            self._handle,
            buffer,
            size,
            ctypes.byref(copied),
            ctypes.byref(available),
            None,
        ):
            raise ConnectionError(
                "pipe closed (PeekNamedPipe error %d)" % ctypes.get_last_error()
            )
        return buffer.raw[: copied.value], available.value

    def _next_frame_windows(self):
        """Wait for a complete frame, then read it without blocking."""
        while not self._closed.is_set():
            header, available = self._peek(8)
            if len(header) == 8:
                opcode, length = struct.unpack("<II", header)
                if length > MAX_FRAME:
                    raise ConnectionError("Discord sent an oversized frame")
                total = 8 + length
                while available < total:
                    if self._closed.is_set():
                        return None
                    time.sleep(0.002)
                    _data, available = self._peek(1)
                frame = self._read_exact(total)
                body = frame[8:] if length else b"{}"
                return opcode, self._decode(body)
            time.sleep(0.02)
        return None

    # -- background reader -------------------------------------------------
    def _read_loop(self):
        try:
            while not self._closed.is_set():
                if self._handle is not None:
                    frame = self._next_frame_windows()
                else:
                    frame = self._recv()
                if frame is None:
                    continue
                if self._dispatch(*frame):
                    break
        except Exception as exc:  # pipe closed / Discord killed
            if not self._closed.is_set():
                self._fatal = str(exc) or exc.__class__.__name__
        finally:
            self._ready.set()
            self._closed.set()

    def _dispatch(self, opcode, payload):
        """Handle one frame. Returns True when the connection must stop."""
        if opcode == OP_PING:
            try:
                self._send(OP_PONG, payload)
            except OSError:
                pass
            return False

        if opcode == OP_CLOSE:
            data = payload if isinstance(payload, dict) else {}
            code, message = data.get("code"), data.get("message")
            self._fatal = (
                "%s: %s" % (code, message) if message else "connection closed by Discord"
            )
            return True

        if opcode != OP_FRAME:
            return False

        event = payload.get("evt")
        if event == "READY":
            self._ready.set()
        elif event == "ERROR":
            data = payload.get("data") or {}
            message = "%s: %s" % (data.get("code"), data.get("message"))
            self.last_error = message
            if not self._ready.is_set():
                # Failed handshake: unblock connect() and report it.
                self._fatal = message
                self._ready.set()
        return False


if __name__ == "__main__":
    # Quick manual test: python discord_ipc.py <client_id>
    if len(sys.argv) < 2:
        raise SystemExit("usage: python discord_ipc.py <client_id>")
    ipc = DiscordIPC(sys.argv[1]).connect()
    print("connected on", ipc.path)
    ipc.set_activity(
        {
            "details": "Teste de Rich Presence",
            "state": "discord_ipc.py",
            "timestamps": {"start": int(time.time() * 1000)},
        }
    )
    print("activity sent — check your Discord profile")
    time.sleep(5)
    ipc.set_activity(None)
    ipc.close()
