#!/usr/bin/env python3
"""Bridge newline-delimited MCP stdio to Content-Length framed MCP stdio.

OpenCode and most modern MCP clients send one JSON-RPC message per line.
The millwright `cncsim mcp` server reads and writes LSP-style
Content-Length framed messages. This proxy translates in both directions.

Usage:
    python3 scripts/cncsim_mcp_bridge.py cncsim mcp
"""

from __future__ import annotations

import subprocess
import sys
import threading


def _pump_client_to_child(child_in, child) -> None:
    try:
        for raw_line in sys.stdin.buffer:
            line = raw_line.strip()
            if not line:
                continue
            header = f"Content-Length: {len(line)}\r\n\r\n".encode("ascii")
            child_in.write(header)
            child_in.write(line)
            child_in.flush()
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            child_in.close()
        except OSError:
            pass
        try:
            child.wait(timeout=2)
        except Exception:
            child.terminate()


def _pump_child_to_client(child_out) -> None:
    try:
        while True:
            headers: dict[str, str] = {}
            while True:
                line = child_out.readline()
                if not line:
                    return
                if line in (b"\r\n", b"\n"):
                    break
                text = line.decode("ascii", "replace").strip()
                if ":" in text:
                    key, value = text.split(":", 1)
                    headers[key.strip().lower()] = value.strip()
            try:
                length = int(headers.get("content-length", "0"))
            except ValueError:
                length = 0
            if length <= 0:
                continue
            payload = child_out.read(length)
            if not payload:
                return
            sys.stdout.buffer.write(payload.strip() + b"\n")
            sys.stdout.buffer.flush()
    except (BrokenPipeError, OSError):
        pass


def main() -> int:
    command = sys.argv[1:] or ["cncsim", "mcp"]
    try:
        child = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            bufsize=0,
        )
    except OSError as exc:
        print(f"failed to start {command[0]}: {exc}", file=sys.stderr)
        return 1
    assert child.stdin is not None and child.stdout is not None
    writer = threading.Thread(target=_pump_client_to_child, args=(child.stdin, child), daemon=True)
    reader = threading.Thread(target=_pump_child_to_client, args=(child.stdout,), daemon=True)
    writer.start()
    reader.start()
    writer.join()
    reader.join(timeout=5)
    try:
        return child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        child.terminate()
        return 0


if __name__ == "__main__":
    sys.exit(main())
