#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lightweight interactive web viewer for ikernel's panel link (port 27042)."""

import argparse
import io
import json
import socket
import struct
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from PIL import Image

FRAME, POWER, TOUCH, KEY = 0x42464449, 0x57504449, 0x43544449, 0x594B4449
POINTER = 0x54504449

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>macOS on the Pi</title>
<style>
  * { box-sizing: border-box; user-select: none; -webkit-user-select: none; }
  body {
    margin: 0; background: #111; color: #eee; font-family: system-ui, -apple-system, sans-serif;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    min-height: 100vh; gap: 4px; padding: 4px;
  }
  #stage {
    position: relative; background: #000; border-radius: 4px; overflow: hidden;
    box-shadow: 0 20px 60px rgba(0,0,0,0.7), 0 0 0 2px #333;
    display: flex; align-items: center; justify-content: center;
  }
  #screen {
    display: block; max-width: 100%;
    touch-action: none; cursor: pointer;
  }
  #status {
    position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    background: rgba(0,0,0,0.75); font-size: 15px; padding: 24px; text-align: center;
  }
  .bar { display: flex; gap: 10px; align-items: center; justify-content: center; max-width: 100%; height: 24px; }
  button {
    background: #222; color: #eee; border: 1px solid #444; border-radius: 8px;
    padding: 0 10px; height: 24px; font-size: 12px; cursor: pointer; white-space: nowrap;
  }
  button:hover { background: #333; }
  .meta { font-size: 12px; line-height: 24px; color: #999; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
</style>
</head>
<body>
  <div id="stage">
    <img id="screen" src="/stream.mjpg" alt="macOS screen" draggable="false">
    <div id="status">Waiting for macOS...</div>
  </div>
  <div class="bar">
    <button id="sizeBtn" type="button"></button>
    <div class="meta" id="meta">Connecting...</div>
  </div>
<script>
const img = document.getElementById('screen');
const statusEl = document.getElementById('status');
const metaEl = document.getElementById('meta');

let down = false;
const sendQueue = [];
let flushing = false;
let lastButtons = 0;

function coords(e) {
  const r = img.getBoundingClientRect();
  return [
    Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
    Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
  ];
}

async function flushQueue() {
  if (flushing) return;
  flushing = true;
  try {
    while (sendQueue.length > 0) {
      const item = sendQueue.shift();
      try {
        await fetch(item.path, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(item.body),
        });
      } catch (_) {}
    }
  } finally {
    flushing = false;
  }
}

function post(path, body) {
  // Moves still waiting are merged; downs, ups and keys keep their order.
  const last = sendQueue[sendQueue.length - 1];
  const same = last && last.path === path;
  if (same && path === '/api/touch' && body.phase === 1 && last.body.phase === 1) {
    last.body = body;
  } else if (same && path === '/api/pointer' && last.move && last.body.buttons === body.buttons) {
    last.body = body;
  } else {
    const move = path === '/api/pointer' && body.buttons === lastButtons;
    if (path === '/api/pointer') lastButtons = body.buttons;
    sendQueue.push({path, body, move});
  }
  flushQueue();
}

// A mouse goes on as a real mouse (hover, buttons, wheel), a finger as a direct touch. macOS's
// menu bar ignores touches, so a finger that lands on it acts as the mouse until it lifts.
const MENU_BAR = 29;  // panel pixels
let asMouse = false, lastXY = [0.5, 0.5];
function mouse(e, buttons) {
  const [x, y] = lastXY = coords(e);
  post('/api/pointer', {buttons: buttons & 7, x, y});
}
img.addEventListener('pointerdown', (e) => {
  e.preventDefault();
  img.setPointerCapture(e.pointerId);
  wheelEnd();
  if (e.pointerType === 'mouse') { mouse(e, e.buttons); return; }
  if (!e.isPrimary) return;
  const [x, y] = coords(e);
  down = true;
  asMouse = panelH > 0 && y * panelH < MENU_BAR;
  if (asMouse) { mouse(e, 0); mouse(e, 1); } else post('/api/touch', {phase: 0, x, y});
});
img.addEventListener('pointermove', (e) => {
  if (e.pointerType === 'mouse') { mouse(e, e.buttons); return; }
  if (!down || !e.isPrimary) return;
  if (asMouse) { mouse(e, 1); return; }
  const [x, y] = coords(e);
  post('/api/touch', {phase: 1, x, y});
});
function endPointer(e) {
  if (e.pointerType === 'mouse') { mouse(e, e.type === 'pointercancel' ? 0 : e.buttons); return; }
  if (!down || !e.isPrimary) return;
  down = false;
  if (asMouse) { mouse(e, 0); return; }
  const [x, y] = coords(e);
  post('/api/touch', {phase: 2, x, y});
}
img.addEventListener('pointerup', endPointer);
img.addEventListener('pointercancel', endPointer);
img.addEventListener('contextmenu', (e) => e.preventDefault());
// macOS here ignores wheel events, so the wheel moves a finger at the mouse instead: it lands
// where the mouse is, follows the wheel, and lifts when the wheel rests or it nears an edge.
let wheelAt = null, wheelTimer = 0;
function wheelEnd() {
  clearTimeout(wheelTimer);
  if (!wheelAt) return;
  post('/api/touch', {phase: 2, x: wheelAt[0], y: wheelAt[1]});
  wheelAt = null;
}
img.addEventListener('wheel', (e) => {
  e.preventDefault();
  if (down || lastButtons || !panelW) return;
  const k = e.deltaMode === 1 ? 20 : e.deltaMode === 2 ? 300 : 1;
  const dx = -e.deltaX * k / panelW, dy = -e.deltaY * k / panelH;
  if (wheelAt) {
    const x = wheelAt[0] + dx, y = wheelAt[1] + dy;
    if (x < 0.02 || x > 0.98 || y < 0.06 || y > 0.98) wheelEnd();
  }
  if (!wheelAt) {
    wheelAt = coords(e);
    post('/api/touch', {phase: 0, x: wheelAt[0], y: wheelAt[1]});
  }
  const clamp = (v) => Math.min(0.99, Math.max(0.01, v));
  wheelAt = [clamp(wheelAt[0] + dx), clamp(wheelAt[1] + dy)];
  post('/api/touch', {phase: 1, x: wheelAt[0], y: wheelAt[1]});
  clearTimeout(wheelTimer);
  wheelTimer = setTimeout(wheelEnd, 160);
}, {passive: false});

// Keyboard: each KeyboardEvent.code goes on as its USB HID usage (page 0x07).
const HID = {
  KeyA:0x04, KeyB:0x05, KeyC:0x06, KeyD:0x07, KeyE:0x08, KeyF:0x09, KeyG:0x0A, KeyH:0x0B,
  KeyI:0x0C, KeyJ:0x0D, KeyK:0x0E, KeyL:0x0F, KeyM:0x10, KeyN:0x11, KeyO:0x12, KeyP:0x13,
  KeyQ:0x14, KeyR:0x15, KeyS:0x16, KeyT:0x17, KeyU:0x18, KeyV:0x19, KeyW:0x1A, KeyX:0x1B,
  KeyY:0x1C, KeyZ:0x1D,
  Digit1:0x1E, Digit2:0x1F, Digit3:0x20, Digit4:0x21, Digit5:0x22,
  Digit6:0x23, Digit7:0x24, Digit8:0x25, Digit9:0x26, Digit0:0x27,
  Enter:0x28, Escape:0x29, Backspace:0x2A, Tab:0x2B, Space:0x2C,
  Minus:0x2D, Equal:0x2E, BracketLeft:0x2F, BracketRight:0x30, Backslash:0x31,
  Semicolon:0x33, Quote:0x34, Backquote:0x35, Comma:0x36, Period:0x37, Slash:0x38,
  CapsLock:0x39,
  F1:0x3A, F2:0x3B, F3:0x3C, F4:0x3D, F5:0x3E, F6:0x3F,
  F7:0x40, F8:0x41, F9:0x42, F10:0x43, F11:0x44, F12:0x45,
  Delete:0x4C, Home:0x4A, End:0x4D, PageUp:0x4B, PageDown:0x4E,
  ArrowRight:0x4F, ArrowLeft:0x50, ArrowDown:0x51, ArrowUp:0x52,
  ControlLeft:0xE0, ShiftLeft:0xE1, AltLeft:0xE2, MetaLeft:0xE3,
  ControlRight:0xE4, ShiftRight:0xE5, AltRight:0xE6, MetaRight:0xE7,
};
Object.assign(HID, {
  ControlLeft: 0xE0, ShiftLeft: 0xE1, AltLeft: 0xE2, MetaLeft: 0xE3,
  ControlRight: 0xE4, ShiftRight: 0xE5, AltRight: 0xE6, MetaRight: 0xE7,
});
const held = new Set();
function hidKey(usage, isDown) {
  if (isDown) held.add(usage); else held.delete(usage);
  post('/api/hidkey', {usage, down: isDown ? 1 : 0});
}
function releaseKeys(keep) {
  for (const u of [...held]) if (!keep || !keep(u)) hidKey(u, false);
}
window.addEventListener('keydown', (e) => {
  const u = HID[e.code];
  if (u === undefined) return;
  e.preventDefault();
  if (!e.repeat && !held.has(u)) hidKey(u, true);  // macOS repeats a held key itself
}, true);
window.addEventListener('keyup', (e) => {
  const u = HID[e.code];
  if (u === undefined) return;
  e.preventDefault();
  if (held.has(u)) hidKey(u, false);
  // Browsers on a Mac send no keyup for a key let go while Cmd is down.
  if (e.code === 'MetaLeft' || e.code === 'MetaRight') releaseKeys((k) => k >= 0xE0);
}, true);
window.addEventListener('blur', () => {
  releaseKeys();
  if (lastButtons) post('/api/pointer', {buttons: 0, x: lastXY[0], y: lastXY[1]});
});
document.addEventListener('visibilitychange', () => { if (document.hidden) releaseKeys(); });

// Native: one picture pixel per CSS pixel, never larger than the window. Fit: as large as the
// window allows with the bar in view. The image itself gets the size, so coords() stays exact.
const sizeBtn = document.getElementById('sizeBtn');
let fit = false;
try { fit = localStorage.getItem('idroid-fit') === '1'; } catch (_) {}
let panelW = 0, panelH = 0;
function layout() {
  sizeBtn.textContent = fit ? 'Size: Fit' : 'Size: Native';
  if (!panelW || !panelH) return;
  const css = getComputedStyle(document.body);
  const gap = parseFloat(css.rowGap) || 0;
  const below = sizeBtn.parentElement.offsetHeight + gap;
  const roomW = document.documentElement.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight);
  const roomH = window.innerHeight - parseFloat(css.paddingTop) - parseFloat(css.paddingBottom) - below;
  let scale = Math.max(0.1, Math.min(roomW / panelW, roomH / panelH));
  if (!fit) scale = Math.min(1, scale);
  img.style.width = Math.floor(panelW * scale) + 'px';
  img.style.height = Math.floor(panelH * scale) + 'px';
}
sizeBtn.addEventListener('click', () => {
  fit = !fit;
  try { localStorage.setItem('idroid-fit', fit ? '1' : '0'); } catch (_) {}
  sizeBtn.blur();
  layout();
});
window.addEventListener('resize', layout);
layout();

async function pollStatus() {
  try {
    const r = await fetch('/api/status');
    const s = await r.json();
    if (s.width && s.height && (s.width !== panelW || s.height !== panelH)) {
      panelW = s.width; panelH = s.height;
      layout();
    }
    if (s.frames > 0) {
      statusEl.style.display = 'none';
    } else {
      statusEl.style.display = 'flex';
      statusEl.textContent = s.connected
        ? 'Connected to panel link; waiting for the first frame...'
        : 'Waiting for macOS to start (port 27042)...';
    }
  } catch (e) {}
  setTimeout(pollStatus, 1000);
}
pollStatus();

async function pollStats() {
  if (!document.hidden) {
    try {
      const s = await (await fetch('/api/stats')).json();
      const gb = (kb) => (kb / 1048576).toFixed(1);
      const parts = [];
      if (s.cpu !== null) parts.push(`CPU ${Math.round(s.cpu)}%`);
      if (s.mem_total_kb) parts.push(`RAM ${gb(s.mem_used_kb)} / ${gb(s.mem_total_kb)} GB`);
      if (s.temp_c !== null) parts.push(`${Math.round(s.temp_c)}°C`);
      metaEl.textContent = parts.join(' · ');
    } catch (_) {
      metaEl.textContent = 'No connection to the Pi';
    }
  }
  setTimeout(pollStats, 3000);
}
pollStats();
</script>
</body>
</html>
"""

KEY_CODES = {
    "power": (0x0C, 0x30),
    "volup": (0x0C, 0xE9),
    "voldown": (0x0C, 0xEA),
    "home": (0x0C, 0x40),
}


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(min(1 << 20, n - len(buf)))
        if not chunk:
            raise EOFError("panel link closed")
        buf += chunk
    return bytes(buf)


class PanelBridge:
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.sock: socket.socket | None = None
        self.send_lock = threading.Lock()
        self.input_lock = threading.Lock()
        self.connected = False
        self.power = True
        self.width = 0
        self.height = 0
        self.frames = 0
        self.jpeg: bytes | None = None

    def start(self) -> None:
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def _loop(self) -> None:
        while True:
            s = None
            try:
                s = socket.create_connection((self.host, self.port), timeout=5.0)
                s.settimeout(None)
                with self.lock:
                    self.sock = s
                    self.connected = True
                while True:
                    magic, a, b, c = struct.unpack("<4I", recv_exact(s, 16))
                    if magic == FRAME:
                        rgba = recv_exact(s, a * b * 4)
                        img = Image.frombytes("RGBA", (a, b), rgba).convert("RGB")
                        # Scale down if huge to keep MJPEG responsive
                        if a > 1280:
                            img = img.resize((1280, int(b * 1280 / a)), Image.Resampling.BILINEAR)
                        out = io.BytesIO()
                        img.save(out, format="JPEG", quality=82)
                        jpg = out.getvalue()
                        with self.cond:
                            self.width = a
                            self.height = b
                            self.frames += 1
                            self.jpeg = jpg
                            self.cond.notify_all()
                    elif magic == POWER:
                        with self.lock:
                            self.power = bool(a)
            except Exception:
                with self.lock:
                    self.connected = False
                    self.sock = None
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
                time.sleep(1.0)

    def send_raw(self, data: bytes) -> bool:
        with self.lock:
            s = self.sock
        if s is None:
            return False
        try:
            with self.send_lock:
                s.sendall(data)
            return True
        except Exception:
            return False

    def _send_touch(self, phase: int, x: float, y: float, finger: int = 1) -> bool:
        return self.send_raw(struct.pack("<IIIff", TOUCH, finger, phase, float(x), float(y)))

    def touch(self, phase: int, x: float, y: float, finger: int = 1) -> bool:
        with self.input_lock:
            return self._send_touch(phase, x, y, finger)

    def key(self, name: str) -> bool:
        if name not in KEY_CODES:
            return False
        page, usage = KEY_CODES[name]
        with self.input_lock:
            ok = self.send_raw(struct.pack("<IIIII", KEY, page, usage, 1, 0))
            if not ok:
                return False
            time.sleep(0.06)
            return self.send_raw(struct.pack("<IIIII", KEY, page, usage, 0, 0))

    def pointer(self, buttons: int, x: float, y: float) -> bool:
        x, y = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
        with self.input_lock:
            return self.send_raw(struct.pack("<IIIff", POINTER, buttons & 7, 1, x, y))

    def hid_key(self, usage: int, down: bool) -> bool:
        if not 0x04 <= usage <= 0xE7:
            return False
        with self.input_lock:
            return self.send_raw(struct.pack("<IIIII", KEY, 0x07, usage, 1 if down else 0, 0))

    def swipe(self, x0: float, y0: float, x1: float, y1: float, duration: float = 0.25) -> None:
        duration = max(0.02, min(float(duration), 5.0))
        steps = max(2, int(duration * 60))
        with self.input_lock:
            if not self._send_touch(0, x0, y0):
                return
            for i in range(1, steps + 1):
                t = i / steps
                time.sleep(duration / steps)
                self._send_touch(1, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            self._send_touch(2, x1, y1)


def _host_matches(url_header: str, host_header: str) -> bool:
    parsed = urlparse(url_header)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    return parsed.netloc.lower() == host_header.strip().lower()


class HostStats:
    """The Linux host's CPU, memory and temperature; one sample serves every viewer."""

    def __init__(self):
        self.lock = threading.Lock()
        self.at = 0.0
        self.times = self._cpu_times()
        self.value: dict = {}

    @staticmethod
    def _cpu_times():
        try:
            with open("/proc/stat") as f:
                t = [int(x) for x in f.readline().split()[1:9]]
            return sum(t), t[3] + t[4]  # all, idle + iowait
        except (OSError, ValueError, IndexError):
            return None

    def read(self) -> dict:
        with self.lock:
            now = time.monotonic()
            if self.value and now - self.at < 2.0:
                return self.value
            cpu = temp = None
            times = self._cpu_times()
            if times and self.times and times[0] > self.times[0]:
                cpu = 100.0 * (1 - (times[1] - self.times[1]) / (times[0] - self.times[0]))
                cpu = round(min(100.0, max(0.0, cpu)), 1)
            mem = {}
            try:
                with open("/proc/meminfo") as f:
                    for line in f:
                        name, rest = line.split(":", 1)
                        if name in ("MemTotal", "MemAvailable"):
                            mem[name] = int(rest.split()[0])
            except (OSError, ValueError):
                pass
            try:
                with open("/sys/class/thermal/thermal_zone0/temp") as f:
                    temp = int(f.read()) / 1000
            except (OSError, ValueError):
                pass
            total = mem.get("MemTotal", 0)
            self.at, self.times = now, times
            self.value = {
                "cpu": cpu,
                "mem_used_kb": total - mem.get("MemAvailable", total),
                "mem_total_kb": total,
                "temp_c": temp,
            }
            return self.value


def make_handler(bridge: PanelBridge):
    stats = HostStats()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _same_origin_ok(self) -> bool:
            host = self.headers.get("Host", "").strip()
            if not host:
                return False
            sec_fetch_site = self.headers.get("Sec-Fetch-Site")
            if sec_fetch_site is not None and sec_fetch_site.strip().lower() != "same-origin":
                return False
            origin = self.headers.get("Origin")
            if origin is not None:
                if origin.strip().lower() == "null" or not _host_matches(origin, host):
                    return False
            else:
                referer = self.headers.get("Referer")
                if referer is not None and not _host_matches(referer, host):
                    return False
            ctype = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                return False
            return True

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/status":
                with bridge.lock:
                    payload = json.dumps(
                        {
                            "connected": bridge.connected,
                            "power": bridge.power,
                            "width": bridge.width,
                            "height": bridge.height,
                            "frames": bridge.frames,
                        }
                    ).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif self.path == "/api/stats":
                payload = json.dumps(stats.read()).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif self.path == "/frame.jpg":
                with bridge.lock:
                    jpg = bridge.jpeg
                if not jpg:
                    self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "no frame yet")
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)
            elif self.path == "/stream.mjpg":
                self.close_connection = True
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                last_seq = -1
                try:
                    while True:
                        with bridge.cond:
                            while bridge.frames == last_seq or bridge.jpeg is None:
                                bridge.cond.wait(timeout=2.0)
                            jpg = bridge.jpeg
                            last_seq = bridge.frames
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                            + str(len(jpg)).encode()
                            + b"\r\n\r\n"
                            + jpg
                            + b"\r\n"
                        )
                        self.wfile.flush()
                except Exception:
                    pass
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self):
            if not self._same_origin_ok():
                self.send_error(HTTPStatus.FORBIDDEN, "cross-origin or non-JSON control request rejected")
                return
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            if self.path == "/api/touch":
                bridge.touch(int(data.get("phase", 0)), float(data.get("x", 0.5)), float(data.get("y", 0.5)))
            elif self.path == "/api/key":
                bridge.key(str(data.get("name", "")))
            elif self.path == "/api/pointer":
                bridge.pointer(int(data.get("buttons", 0)), float(data.get("x", 0.5)), float(data.get("y", 0.5)))
            elif self.path == "/api/hidkey":
                bridge.hid_key(int(data.get("usage", 0)), bool(data.get("down", 0)))
            elif self.path == "/api/swipe":
                bridge.swipe(
                    float(data.get("x0", 0.5)),
                    float(data.get("y0", 0.99)),
                    float(data.get("x1", 0.5)),
                    float(data.get("y1", 0.4)),
                    float(data.get("duration", 0.25)),
                )
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel-host", default="127.0.0.1")
    ap.add_argument("--panel-port", type=int, default=27042)
    ap.add_argument("--listen-host", default="0.0.0.0")
    ap.add_argument("--listen-port", type=int, default=8080)
    args = ap.parse_args()

    bridge = PanelBridge(args.panel_host, args.panel_port)
    bridge.start()
    srv = ThreadingHTTPServer((args.listen_host, args.listen_port), make_handler(bridge))
    print(f"[web-panel] listening on http://{args.listen_host}:{args.listen_port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
