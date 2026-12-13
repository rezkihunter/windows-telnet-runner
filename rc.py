#!/usr/bin/env python3
"""Remote command runner over telnet (Windows).

Usage:
    python rc.py --host 192.168.18.9 --user ITSUPPORT --pw secret "whoami"
    TELNET_HOST=192.168.18.9 TELNET_USER=ITSUPPORT TELNET_PW=secret \
        python rc.py "dir C:\\"

Config resolved in order: CLI flags > TELNET_* env vars > built-in defaults.
Credentials (host/user/pw) have no default and must be supplied explicitly.
"""
import argparse
import os
import re
import secrets
import socket
import sys
import time

IAC, DO, DONT, WILL, WONT, SB, SE = 255, 253, 254, 251, 252, 250, 240
ECHO, SGA = 1, 3

PROMPT_RE = re.compile(r"^(?:[A-Za-z]:\\[^<>]*|\S+)>\s*$")

DEFAULT_PORT = 23
DEFAULT_TIMEOUT = 30.0
DEFAULT_CONNECT_TIMEOUT = 10.0
DEFAULT_ENCODING = "utf-8"


class AuthError(Exception):
    pass


def parse_args():
    p = argparse.ArgumentParser(description="Run a command on a Windows box over telnet.")
    p.add_argument("--host", default=os.environ.get("TELNET_HOST"))
    p.add_argument("--user", default=os.environ.get("TELNET_USER"))
    p.add_argument("--pw", default=os.environ.get("TELNET_PW"))
    p.add_argument("--port", type=int, default=int(os.environ.get("TELNET_PORT", DEFAULT_PORT)))
    p.add_argument("--timeout", type=float,
                   default=float(os.environ.get("TELNET_TIMEOUT", DEFAULT_TIMEOUT)),
                   help="max seconds to wait for command output")
    p.add_argument("--connect-timeout", type=float,
                   default=float(os.environ.get("TELNET_CONNECT_TIMEOUT", DEFAULT_CONNECT_TIMEOUT)),
                   help="seconds to wait for the TCP connection")
    p.add_argument("--encoding", default=os.environ.get("TELNET_ENCODING", DEFAULT_ENCODING),
                   help="text encoding of the remote console (e.g. cp437, cp850)")
    p.add_argument("--debug", action="store_true", help="dump raw traffic to stderr")
    p.add_argument("command", nargs=argparse.REMAINDER, help="command to run remotely")
    return p.parse_args()


class Telnet:
    def __init__(self, host, port, timeout, connect_timeout=DEFAULT_CONNECT_TIMEOUT,
                 encoding=DEFAULT_ENCODING, debug=False):
        self.encoding = encoding
        self.debug = debug
        self.deadline = timeout
        self._pending = bytearray()
        try:
            self.sock = socket.create_connection((host, port), timeout=connect_timeout)
        except OSError as e:
            raise OSError(f"{host}:{port}: {e}") from e
        self.sock.settimeout(1)

    def _negotiate(self, data):
        raw = self._pending
        raw.extend(data)
        out = bytearray()
        i, n = 0, len(raw)
        while i < n:
            b = raw[i]
            if b != IAC:
                out.append(b)
                i += 1
                continue
            if i + 1 >= n:
                break
            c = raw[i + 1]
            if c == IAC:
                out.append(IAC)
                i += 2
            elif c in (DO, DONT, WILL, WONT):
                if i + 2 >= n:
                    break
                o = raw[i + 2]
                if c == DO:
                    reply = WILL if o in (ECHO, SGA) else WONT
                elif c == WILL:
                    reply = DO if o in (ECHO, SGA) else DONT
                elif c == WONT:
                    reply = DONT
                else:
                    reply = WONT
                self.sock.sendall(bytes([IAC, reply, o]))
                i += 3
            elif c == SB:
                j = i + 2
                while j + 1 < n and not (raw[j] == IAC and raw[j + 1] == SE):
                    j += 1
                if j + 1 >= n:
                    break
                i = j + 2
            else:
                i += 2
        self._pending = bytearray(raw[i:])
        return bytes(out)

    def read(self, seconds=1):
        end = time.time() + seconds
        buf = b""
        while time.time() < end:
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            if self.debug:
                print("<<", chunk, file=sys.stderr)
            buf += self._negotiate(chunk)
        return buf

    def write(self, text):
        payload = text.encode(self.encoding).replace(b"\xff", b"\xff\xff")
        if self.debug:
            print(">>", payload, file=sys.stderr)
        self.sock.sendall(payload + b"\r\n")

    def _expect(self, needles, timeout):
        end = time.time() + timeout
        buf = b""
        while time.time() < end:
            buf += self.read(0.5)
            low = buf.lower()
            if any(n in low for n in needles):
                return buf
        return buf

    def login(self, user, pw):
        self.read(2)
        self.write(user)
        self._expect((b"password",), 8)
        self.write(pw)
        resp = self._expect((b"incorrect", b"denied", b"failed", b"invalid", b">"), 8)
        low = resp.lower()
        if any(bad in low for bad in (b"incorrect", b"denied", b"failed", b"invalid")):
            raise AuthError("login failed: wrong user/password")
        if b">" not in resp:
            raise AuthError("login failed: no shell prompt received")

    def run(self, command, marker):
        self.write("%s & echo %s" % (command, marker))
        buf = b""
        end = time.time() + self.deadline
        while time.time() < end:
            buf += self.read(1)
            if marker.encode() in buf:
                return buf, True
        return buf, False

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def clean(buf, marker, encoding=DEFAULT_ENCODING):
    text = buf.decode(encoding, errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    start = 0
    for idx, ln in enumerate(lines):
        if ("& echo " + marker) in ln:
            start = idx + 1
            break

    body = []
    for ln in lines[start:]:
        if marker in ln:
            break
        body.append(ln.rstrip())

    while body and not body[-1].strip():
        body.pop()
    if body and PROMPT_RE.match(body[-1]):
        body.pop()
    while body and not body[0].strip():
        body.pop(0)
    return "\n".join(body)


def main():
    args = parse_args()
    command = " ".join(args.command).strip()

    missing = [name for name in ("host", "user", "pw") if not getattr(args, name)]
    if missing:
        print("error: missing %s (use --flag or TELNET_* env)" % ", ".join(missing),
              file=sys.stderr)
        return 2
    if not command:
        print("error: no command given", file=sys.stderr)
        return 2

    try:
        tel = Telnet(args.host, args.port, args.timeout, args.connect_timeout,
                     args.encoding, args.debug)
    except OSError as e:
        print("error: cannot connect: %s" % e, file=sys.stderr)
        return 1

    try:
        tel.login(args.user, args.pw)
        marker = "__END__" + secrets.token_hex(6)
        raw, complete = tel.run(command, marker)
        out = clean(raw, marker, args.encoding)
        if out:
            print(out)
        if not complete:
            print("warning: end marker not seen before timeout", file=sys.stderr)
            return 1
    except AuthError as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    finally:
        tel.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
