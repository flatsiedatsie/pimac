#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Pi's start page, for Safari in the macOS guest: a welcome, and settings for the Pi (Wi-Fi).

It listens on 127.0.0.1 only. A network is first tried in the running wpa_supplicant alone; only
when the Pi gets an address there is it written to DietPi's Wi-Fi database. Until then nothing on
disk has changed, so a failed try, a crash or a power cut all lead back to the saved networks.
Ethernet is never touched.
"""
import hashlib, ipaddress, json, os, re, shutil, signal, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

IFACE = "wlan0"
PORT = 8090
VIEWER_PORT = 8081
CTRL = f"/run/wpa_supplicant/{IFACE}"
DB = "/var/lib/dietpi/dietpi-wifi.db"
CONF = "/etc/wpa_supplicant/wpa_supplicant.conf"
BACKUP = "/opt/idroid/wifi-backup"
TRIAL = "/run/pi-start-trial"  # exists while a network is being tried
SLOTS = 5
TRY_SECONDS = 45
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


class WifiError(Exception):
    pass


def run(*cmd, timeout=20):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise WifiError(f"{os.path.basename(cmd[0])} took too long.")


# ---- wpa_supplicant, over its control socket (a password never shows up in a command line) ----

def wpa(cmd: str) -> str:
    path = tempfile.mktemp(prefix="pi-start-", dir="/run")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.bind(path)
        s.settimeout(8)
        s.connect(CTRL)
        s.send(cmd.encode())
        return s.recv(65536).decode("utf-8", "replace").rstrip("\n")
    except OSError as e:
        raise WifiError(f"The Pi's Wi-Fi program isn't answering ({e.strerror or e}).")
    finally:
        s.close()
        if os.path.exists(path):
            os.unlink(path)


def wpa_ok(cmd: str) -> None:
    if wpa(cmd) != "OK":
        raise WifiError("The Pi's Wi-Fi program refused the settings.")


def unescape(s: str) -> str:
    """wpa_supplicant prints an SSID's unusual bytes as \\xNN, \\\\, \\", \\e, \\n, \\r, \\t."""
    out, i = bytearray(), 0
    table = {"\\": 92, '"': 34, "e": 27, "n": 10, "r": 13, "t": 9}
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            if s[i + 1] == "x" and re.fullmatch(r"[0-9a-fA-F]{2}", s[i + 2:i + 4]):
                out.append(int(s[i + 2:i + 4], 16))
                i += 4
                continue
            if s[i + 1] in table:
                out.append(table[s[i + 1]])
                i += 2
                continue
        out += s[i].encode()
        i += 1
    return out.decode("utf-8", "replace")


def fields(text: str) -> dict:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def runtime_networks() -> list:
    out = []
    for line in wpa("LIST_NETWORKS").splitlines()[1:]:
        p = line.split("\t")
        if len(p) >= 4:
            out.append({"id": int(p[0]), "ssid": unescape(p[1]), "flags": p[3]})
    return out


def security(flags: str) -> str:
    if "PSK" in flags:
        return "psk"
    if "SAE" in flags:
        return "wpa3"
    if "EAP" in flags:
        return "enterprise"
    if "WEP" in flags:
        return "wep"
    return "open"


def scan() -> list:
    wpa("SCAN")
    time.sleep(5)
    best = {}
    reply = wpa("BSS FIRST")
    for _ in range(300):
        b = fields(reply)
        if "id" not in b:
            break
        ssid = unescape(b.get("ssid", ""))
        if ssid.strip("\0"):
            n = {"ssid": ssid, "signal": int(b.get("level", -100)), "security": security(b.get("flags", "")),
                 "band": "5 GHz" if int(b.get("freq", 0)) > 4900 else "2.4 GHz"}
            if ssid not in best or n["signal"] > best[ssid]["signal"]:
                best[ssid] = n
        reply = wpa(f"BSS NEXT-{b['id']}")
    return sorted(best.values(), key=lambda n: -n["signal"])


# ---- QR code: version 3 (29x29), error correction L, bytes; room for 53 characters ----

def qr(text: str) -> list:
    data = text.encode()
    if len(data) > 53:
        raise ValueError("too long for this QR code")
    bits = f"0100{len(data):08b}" + "".join(f"{b:08b}" for b in data) + "0000"
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(55 - len(words))]
    exp, x = [], 1
    for _ in range(255):
        exp.append(x)
        x = x << 1 ^ (0x11D if x & 128 else 0)
    log = {v: i for i, v in enumerate(exp)}
    mul = lambda a, b: exp[(log[a] + log[b]) % 255] if a and b else 0
    gen = [1]
    for i in range(15):
        gen = [a ^ mul(b, exp[i]) for a, b in zip(gen + [0], [0] + gen)]
    rem = words + [0] * 15
    for i in range(55):
        f = rem[i]
        for j, g in enumerate(gen):
            rem[i + j] ^= mul(g, f)
    stream = [int(b) for w in words + rem[55:] for b in f"{w:08b}"] + [0] * 7
    n = 29
    fixed = [[None] * n for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < n and 0 <= c0 + c < n:
                    d = max(abs(r - 3), abs(c - 3))
                    fixed[r0 + r][c0 + c] = int(d in (0, 1, 3))
    for r in range(-2, 3):
        for c in range(-2, 3):
            fixed[22 + r][22 + c] = int(max(abs(r), abs(c)) != 1)
    for i in range(8, n - 8):
        fixed[6][i] = fixed[i][6] = 1 - i % 2
    spots = [[(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)],
             [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]]
    for r, c in spots[0] + spots[1]:
        fixed[r][c] = 0
    fixed[n - 8][8] = 1
    masks = [lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3]
    best = None
    for m, mask in enumerate(masks):
        g = [row[:] for row in fixed]
        it, up, c = iter(stream), True, n - 1
        while c > 0:
            c -= c == 6
            for r in (range(n - 1, -1, -1) if up else range(n)):
                for cc in (c, c - 1):
                    if g[r][cc] is None:
                        g[r][cc] = next(it) ^ (mask(r, cc) == 0)
            up, c = not up, c - 2
        fmt = e = (1 << 3 | m) << 10
        for i in range(14, 9, -1):
            if e >> i & 1:
                e ^= 0x537 << (i - 10)
        fmt = (fmt | e) ^ 0x5412
        for group in spots:
            for i, (r, cc) in enumerate(group):
                g[r][cc] = fmt >> (14 - i) & 1
        score = abs(sum(map(sum, g)) * 20 // (n * n) - 10) * 10
        for line in g + [list(t) for t in zip(*g)]:
            t = "".join(map(str, line))
            score += sum(len(x) - 2 for x in re.findall("0{5,}|1{5,}", t)) + 40 * (t.count("10111010000") + t.count("00001011101"))
        score += 3 * sum(g[r][k] == g[r][k + 1] == g[r + 1][k] == g[r + 1][k + 1] for r in range(n - 1) for k in range(n - 1))
        if best is None or score < best[0]:
            best = (score, g)
    return best[1]


def qr_svg(text: str) -> str:
    path = "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(qr(text)) for c, v in enumerate(row) if v)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 37 37" width="185" height="185" '
            'shape-rendering="crispEdges" role="img" aria-label="QR code for the viewer address">'
            f'<rect width="37" height="37" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


# ---- address ----

def lan_address() -> str:
    """The address other devices reach the Pi at: the one its default route leaves from."""
    try:
        return json.loads(run("ip", "-j", "-4", "route", "get", "192.0.2.1").stdout or "[]")[0]["prefsrc"]
    except (ValueError, KeyError, IndexError):
        return address("eth0") or address(IFACE)


def viewer() -> dict:
    ip = lan_address()
    if not ip:
        return {"url": "", "qr": ""}
    url = f"http://{ip}:{VIEWER_PORT}"
    return {"url": url, "qr": qr_svg(url)}


def address(dev: str) -> str:
    try:
        for link in json.loads(run("ip", "-j", "-4", "addr", "show", "dev", dev).stdout or "[]"):
            for a in link.get("addr_info", []):
                if not ipaddress.ip_address(a["local"]).is_link_local:
                    return a["local"]
    except (ValueError, KeyError):
        pass
    return ""


def has_route() -> bool:
    return bool(run("ip", "-4", "route", "show", "default", "dev", IFACE).stdout.strip())


def renew_address() -> None:
    """Stops this interface's DHCP client and starts it again, as ifupdown starts it."""
    pidfile = f"/run/dhclient.{IFACE}.pid"
    try:
        pid = int(open(pidfile).read())
        if b"dhclient" in open(f"/proc/{pid}/cmdline", "rb").read():
            os.kill(pid, signal.SIGTERM)
            for _ in range(20):
                if not os.path.exists(f"/proc/{pid}"):
                    break
                time.sleep(0.1)
    except (OSError, ValueError):
        pass
    run("ip", "-4", "addr", "flush", "dev", IFACE)
    subprocess.Popen(["dhclient", "-4", "-i", "-pf", pidfile, "-lf", f"/var/lib/dhcp/dhclient.{IFACE}.leases",
                      "-I", "-df", f"/var/lib/dhcp/dhclient6.{IFACE}.leases", IFACE],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


# ---- DietPi's Wi-Fi database ----

def q(v: str) -> str:
    return "'" + v.replace("'", "'\\''") + "'"


def db_slots() -> list:
    """The saved names and key types, read by bash as DietPi itself reads them."""
    if not os.path.exists(DB):
        return [{"ssid": "", "mgr": ""} for _ in range(SLOTS)]
    script = '. "$1"; for i in 0 1 2 3 4; do printf "%s\\0%s\\0" "${aWIFI_SSID[$i]}" "${aWIFI_KEYMGR[$i]}"; done'
    p = run("bash", "-c", script, "pi-start", DB).stdout.split("\0")
    return [{"ssid": p[2 * i], "mgr": p[2 * i + 1]} for i in range(SLOTS)]


def db_write(slot: int, ssid: str, key: str, mgr: str) -> None:
    """Sets one slot, then has DietPi write its database and wpa_supplicant.conf from it."""
    os.makedirs(BACKUP, mode=0o700, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for f in (DB, CONF):
        if os.path.exists(f):
            shutil.copy2(f, f"{BACKUP}/{os.path.basename(f)}.{stamp}")
    values = dict.fromkeys(("PROTO", "PAIRWISE", "AUTH_ALG", "EAP", "IDENTITY", "PASSWORD", "PHASE1", "PHASE2",
                            "CERT"), "")
    values.update(SSID=ssid, KEY=key, KEYMGR=mgr)
    tmp = DB + ".pi-start"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        if os.path.exists(DB):
            f.write(open(DB).read())
        f.write("\n" + "".join(f"aWIFI_{k}[{slot}]={q(v)}\n" for k, v in values.items()))
    os.replace(tmp, DB)
    r = run("/boot/dietpi/func/dietpi-wifidb", "1", timeout=60)
    if r.returncode or db_slots()[slot]["ssid"] != ssid or (ssid and f'ssid="{ssid}"' not in open(CONF).read()):
        for f in (DB, CONF):
            b = f"{BACKUP}/{os.path.basename(f)}.{stamp}"
            if os.path.exists(b):
                shutil.copy2(b, f)
        raise WifiError("DietPi couldn't save the network, so the saved networks were left as they were.")


# ---- joining ----

job = {"state": "idle", "text": "", "ssid": ""}
job_lock = threading.Lock()


def say(state: str, text: str) -> None:
    job.update(state=state, text=text)
    print(f"pi-start: {state}: {text}", flush=True)


def wait_joined(ssid: str, net_id, deadline: float) -> str:
    """'' once associated with `ssid`, else why not."""
    while time.time() < deadline:
        st = fields(wpa("STATUS"))
        if st.get("wpa_state") == "COMPLETED" and (ssid is None or unescape(st.get("ssid", "")) == ssid):
            return ""
        if net_id is not None:
            for n in runtime_networks():
                if n["id"] == net_id and "TEMP-DISABLED" in n["flags"]:
                    return "The network refused the Pi. The password is probably wrong."
        time.sleep(1)
    return "The Pi couldn't connect to it. Check the name, the password and the distance."


def go_back() -> bool:
    """Back to the saved networks, as they are on disk."""
    wpa("RECONFIGURE")
    ok = not wait_joined(None, None, time.time() + 40)
    renew_address()
    for _ in range(30):
        if address(IFACE) and has_route():
            break
        time.sleep(1)
    else:
        ok = False
    if os.path.exists(TRIAL):
        os.unlink(TRIAL)
    return ok


def join(ssid: str, password: str, hidden: bool, saved: bool) -> None:
    changed = False
    try:
        slots = db_slots()
        names = [s["ssid"] for s in slots]
        key = ""
        if saved:
            ids = [n["id"] for n in runtime_networks() if n["ssid"] == ssid]
            if ssid not in names or not ids:
                raise WifiError("That network isn't saved on the Pi.")
            net_id = ids[0]
            open(TRIAL, "w").close()
            changed = True
        else:
            if ssid in names:
                slot = names.index(ssid)
            elif "" in names:
                slot = names.index("")
            else:
                raise WifiError(f"DietPi can save {SLOTS} networks and all are used. Forget one first.")
            open(TRIAL, "w").close()
            changed = True
            net_id = int(wpa("ADD_NETWORK"))
            wpa_ok(f"SET_NETWORK {net_id} ssid {ssid.encode().hex()}")
            wpa_ok(f"SET_NETWORK {net_id} scan_ssid 1")
            if password:
                key = password.lower() if re.fullmatch(r"[0-9a-fA-F]{64}", password) else hashlib.pbkdf2_hmac(
                    "sha1", password.encode(), ssid.encode(), 4096, 32).hex()
                wpa_ok(f"SET_NETWORK {net_id} key_mgmt WPA-PSK")
                wpa_ok(f"SET_NETWORK {net_id} psk {key}")
            else:
                wpa_ok(f"SET_NETWORK {net_id} key_mgmt NONE")
        deadline = time.time() + TRY_SECONDS
        wpa_ok(f"SELECT_NETWORK {net_id}")
        time.sleep(1)
        why = wait_joined(ssid, net_id, deadline)
        if why:
            raise WifiError(why)
        say("working", f"Connected to {ssid}. Getting an address…")
        renew_address()
        while not (address(IFACE) and has_route()):
            if time.time() > deadline:
                raise WifiError("The Pi connected, but the network gave it no address.")
            time.sleep(1)
        if not saved:
            db_write(slot, ssid, key, "WPA-PSK" if key else "NONE")
        os.unlink(TRIAL)
        wpa("ENABLE_NETWORK all")  # the others stay available for when this one is out of reach
        say("ok", f"Connected to {ssid}. The Pi's address is now {address(IFACE)}.")
    except Exception as e:
        why = str(e) if isinstance(e, WifiError) else f"Something went wrong ({type(e).__name__})."
        if not changed:
            say("failed", why)
            return
        say("working", f"{why} Going back to the previous network…")
        try:
            back = go_back()
        except Exception:
            back = False
        now = unescape(fields(wpa("STATUS")).get("ssid", "")) if back else ""
        say("failed", f"{why} " + (f"The Pi is back on {now}." if back else
                                   "The Pi isn't back on its previous network yet; it keeps trying."))


def join_thread(*args) -> None:
    try:
        join(*args)
    finally:
        job_lock.release()


def forget(ssid: str) -> None:
    names = [s["ssid"] for s in db_slots()]
    if not ssid or ssid not in names:
        raise WifiError("That network isn't saved on the Pi.")
    st = fields(wpa("STATUS"))
    if unescape(st.get("ssid", "")) == ssid:
        raise WifiError("The Pi is using that network now. Join another one first.")
    db_write(names.index(ssid), "", "", "WPA-PSK")
    for n in runtime_networks():
        if n["ssid"] == ssid:
            wpa(f"REMOVE_NETWORK {n['id']}")


def check_name(ssid) -> str:
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32:
        raise WifiError("A network name has 1 to 32 characters.")
    if re.search(r'[\x00-\x1f\x7f"\\$`]', ssid) or "�" in ssid:
        raise WifiError("This page can't save a network name with quotes, $, ` or \\ in it.")
    return ssid


def status() -> dict:
    out = {"job": dict(job), "ethernet": address("eth0"), "ssid": "", "ip": "", "signal": None, "saved": []}
    try:
        st = fields(wpa("STATUS"))
        out["saved"] = [s["ssid"] for s in db_slots() if s["ssid"]]
        if st.get("wpa_state") == "COMPLETED":
            out["ssid"] = unescape(st.get("ssid", ""))
            out["ip"] = address(IFACE)
            rssi = fields(wpa("SIGNAL_POLL")).get("RSSI")
            out["signal"] = int(rssi) if rssi else None
    except WifiError as e:
        out["error"] = str(e)
    return out


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Mac on a Pi</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
*{box-sizing:border-box}
body{font:15px/1.4 -apple-system,system-ui,sans-serif;margin:0;background:#f2f2f4;color:#1d1d1f}
main{max-width:560px;margin:0 auto;padding:18px 16px 40px}
h1{font-size:22px;margin:0 0 12px}h2{font-size:14px;margin:20px 4px 6px;color:#5c5c61}
.card{background:#fff;border:1px solid #dcdce0;border-radius:10px;overflow:hidden}
.pad{padding:12px 14px}
.row{display:flex;align-items:center;gap:10px;padding:10px 14px;border-top:1px solid #ececef}
.row:first-child{border-top:0}.grow{flex:1;min-width:0;overflow-wrap:anywhere}
.dim{color:#5c5c61;font-size:13px}
button{font:inherit;padding:7px 14px;border:1px solid #c9c9ce;border-radius:8px;background:#fafafb;color:#1d1d1f}
button.main{background:#0a66d8;border-color:#0a66d8;color:#fff}button:disabled{opacity:.45}
input[type=text],input[type=password]{font:inherit;width:100%;padding:8px 10px;border:1px solid #b5b5bb;border-radius:8px;margin:4px 0 10px}
label{display:block}.bar{display:flex;gap:8px;align-items:center;justify-content:space-between}
nav{display:flex;gap:6px;margin-bottom:16px;border-bottom:1px solid #d0d0d5}
nav a{padding:8px 14px;color:#1d1d1f;text-decoration:none;border-bottom:3px solid transparent}
nav a.on{border-color:#0a66d8;color:#0a66d8}section{display:none}section.on{display:block}
p{margin:0}.view{display:flex;gap:16px;align-items:center}.view svg{display:block}.url{font-size:18px;margin:4px 0;overflow-wrap:anywhere}
#msg{margin-top:12px}#hint{height:38px;margin-bottom:6px;font-size:13px}.bad{color:#b3261e}.ok{border-color:#2c8a45}.failed{border-color:#c43328}
</style></head><body><main>
<nav><a href="/" id="t-welcome">Welcome</a><a href="/settings" id="t-settings">Settings</a></nav>
<section id="welcome">
<h1>Welcome to macOS on a Raspberry Pi</h1>
<p>You're looking at Apple's macOS running on a Raspberry Pi 5. It isn't a video, a remote connection or an emulator: the Mac's own programs run directly on the Pi's processor. A project called iDroid stands in for the part of macOS that normally talks to Apple's hardware. The Pi's main processor also draws everything you see, so expect it to be slow, and some things won't work. This is an experiment, so have a look around and don't keep anything important here.</p>
<h2>Use it from another device</h2>
<div class="card pad view"><div id="qr"></div><div class="grow" id="viewer">Loading…</div></div>
<h2>Change the passwords</h2>
<div class="card pad">The passwords this came with are easy to guess, so pick better ones.
<div style="margin-top:8px"><b>macOS</b> (user darwin, password darwin): open Terminal and type <code>passwd</code></div>
<div style="margin-top:8px"><b>The Pi itself</b>: from another computer, type <code>ssh -t root@</code><i>the Pi's address</i> <code>passwd</code></div></div>
<h2>About this project</h2>
<div class="card pad"><a href="https://github.com/flatsiedatsie/pimac">github.com/flatsiedatsie/pimac</a><div class="dim">How it works, and how to build your own.</div></div>
</section>
<section id="settings">
<h1>Wi-Fi</h1>
<div class="card pad" id="now"></div>
<div class="card pad" id="msg" role="status"></div>
<div id="idle">
<div style="margin-top:12px"><button class="main" id="scan">Find networks</button> <button id="other">Join a hidden network…</button></div>
<h2>Saved networks</h2><div class="card" id="saved"></div>
</div>
</section>
<section id="networks">
<div class="bar" style="margin-bottom:12px"><h1 style="margin:0">Networks nearby</h1><button id="again">Scan again</button></div>
<div class="card" id="nets"></div>
</section>
<section id="join">
<h1>Join a network</h1>
<div class="card pad">
 <form id="f"><label>Network name<input type="text" id="ssid" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
 <label id="pwl">Password<input type="password" id="pw" autocomplete="off"></label>
 <label style="margin-bottom:10px"><input type="checkbox" id="show"> Show password</label>
 <div class="dim" id="hint" role="status">If it doesn't work within 45 seconds, the Pi goes back to its current network.</div>
 <div class="bar"><button type="button" id="cancel">Cancel</button><button class="main" id="go">Join</button></div></form>
</div>
</section>
</main><script>
// Safari under iDroid stops showing changes to a page that is too long for its window, and can
// leave it black. So every view is a page of its own that arrives complete, views that change
// while you look at them are short and keep their size, and a long one is loaded again instead of changed.
const $ = (id) => document.getElementById(id);
const START = /*START*/null;
const view = {'/settings': 'settings', '/networks': 'networks', '/join': 'join'}[location.pathname] || 'welcome';
const keep = sessionStorage;
async function api(path, body) {
  const o = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  const r = await fetch(path, o), d = await r.json();
  if (!r.ok) throw new Error(d.error || 'That did not work.');
  return d;
}
function el(tag, text, cls) { const e = document.createElement(tag); e.textContent = text || ''; if (cls) e.className = cls; return e; }
function btn(text, fn) { const b = el('button', text); b.onclick = fn; return b; }
const strength = (s) => s >= -60 ? 'strong' : s >= -72 ? 'fair' : 'weak';
function note(id, text, cls) { $(id).textContent = text; $(id).className = 'card pad ' + (cls || ''); $(id).style.display = text ? 'block' : 'none'; }
const go = (path) => { location.href = path; };
const long = () => document.documentElement.scrollHeight > innerHeight;

function drawViewer(v) {
  const box = $('viewer'); box.textContent = ''; $('qr').innerHTML = v.qr;
  if (!v.url) { box.append(el('div', "The Pi isn't connected to a network yet. You can join one under Settings.")); return; }
  box.append(el('div', 'Open this address on a phone, tablet or computer on the same network, or scan the code:'),
             el('div', v.url, 'url'),
             el('div', 'You can see and control this Mac from there. So can anyone else on the network: it has no password.', 'dim'));
}

function drawSettings(st) {
  const busy = st.job.state === 'working', n = $('now'), bits = []; n.textContent = '';
  n.append(el('div', st.ssid ? 'Connected to ' + st.ssid : (st.error || 'Not connected to Wi-Fi')));
  if (st.ip) bits.push('Address ' + st.ip);
  if (typeof st.signal === 'number') bits.push('Signal ' + strength(st.signal));
  if (st.ethernet) bits.push('Ethernet ' + st.ethernet);
  n.append(el('div', bits.join(' · '), 'dim'));
  const said = keep.getItem('said');
  if (said && !busy) { const m = JSON.parse(said); note('msg', m.text, m.cls); } else note('msg', st.job.text, st.job.state);
  $('idle').style.display = busy ? 'none' : 'block';
  const s = $('saved'); s.textContent = '';
  if (!st.saved.length) s.append(el('div', 'None', 'pad dim'));
  for (const name of st.saved) {
    const r = el('div', '', 'row'), cur = name === st.ssid;
    r.append(el('div', name + (cur ? ' (in use)' : ''), 'grow'));
    if (!cur) r.append(btn('Join', () => join({ssid: name, saved: true})), btn('Forget', () => forget(name)));
    s.append(r);
  }
}
// What drawSettings shows of a status: a signal that moves within "fair" changes nothing.
const shown = (st) => JSON.stringify([st.job, st.ssid, st.ip, st.ethernet, st.error, st.saved,
                                      typeof st.signal === 'number' ? strength(st.signal) : '']);

const secs = {psk: 'password', open: 'open, no password', wpa3: 'WPA3 only', enterprise: 'company login', wep: 'WEP'};
function drawNets(nets, st) {
  const c = $('nets'); c.textContent = '';
  if (!nets.length) c.append(el('div', 'No networks found.', 'pad dim'));
  for (const n of nets) {
    const r = el('div', '', 'row'), g = el('div', n.ssid, 'grow');
    g.append(el('div', strength(n.signal) + ' · ' + n.band + ' · ' + secs[n.security], 'dim'));
    r.append(g);
    if (n.ssid === st.ssid) r.append(el('span', 'In use', 'dim'));
    else if (n.security !== 'psk' && n.security !== 'open') r.append(el('span', 'Not supported here', 'dim'));
    else r.append(btn('Join', () => st.saved.includes(n.ssid) ? join({ssid: n.ssid, saved: true}) : ask(n)));
    c.append(r);
  }
}
async function scan() {
  note('nets', 'Looking for networks…', 'dim'); $('again').disabled = true;
  try { keep.setItem('nets', JSON.stringify((await api('/api/scan', {})).networks)); location.reload(); }
  catch (e) { note('nets', e.message, 'failed'); $('again').disabled = false; }
}
function ask(n) { keep.setItem('ask', JSON.stringify(n)); go('/join'); }
function say(text, cls) { keep.setItem('said', JSON.stringify({text, cls})); go('/settings'); }
async function join(body) {
  try { await api('/api/join', body); keep.removeItem('said'); go('/settings'); }
  catch (e) { if (view === 'join') { $('hint').textContent = e.message; $('hint').className = 'bad'; } else say(e.message, 'failed'); }
}
async function forget(name) {
  if (!confirm('Forget ' + name + '? The Pi will no longer join it by itself.')) return;
  try { await api('/api/forget', {ssid: name}); say('Forgot ' + name + '.', 'ok'); } catch (e) { say(e.message, 'failed'); }
}

function watch(path, look, draw, wait) {  // asks again now and then, and shows what changed
  let was = look(START);
  const tick = async () => {
    let now;
    try { now = await api(path); } catch (e) { setTimeout(tick, wait(START)); return; }
    if (look(now) !== was) {
      was = look(now);
      if (long()) { location.reload(); return; }
      draw(now);
      if (long()) { location.reload(); return; }
    }
    setTimeout(tick, wait(now));
  };
  setTimeout(tick, wait(START));
}

$(view).className = $('t-' + (view === 'welcome' ? 'welcome' : 'settings')).className = 'on';
if (view === 'welcome') {
  if (location.hash === '#settings') location.replace('/settings');  // where it was before
  drawViewer(START); watch('/api/viewer', (v) => v.url, drawViewer, () => 15000);
} else if (view === 'settings') {
  drawSettings(START); keep.removeItem('said');
  watch('/api/status', shown, drawSettings, (st) => st.job.state === 'working' ? 1500 : 10000);
  $('scan').onclick = () => { keep.removeItem('nets'); go('/networks'); };
  $('other').onclick = () => ask(null);
} else if (view === 'networks') {
  const nets = JSON.parse(keep.getItem('nets') || 'null');
  if (nets) drawNets(nets, START); else scan();
  $('again').onclick = () => { keep.removeItem('nets'); location.reload(); };
} else {
  const n = JSON.parse(keep.getItem('ask') || 'null');
  $('ssid').value = n ? n.ssid : ''; $('ssid').readOnly = !!n;
  $('pwl').style.display = n && n.security === 'open' ? 'none' : 'block';
  (n ? $('pw') : $('ssid')).focus();
  $('f').onsubmit = (e) => { e.preventDefault(); join({ssid: $('ssid').value, password: $('pw').value, hidden: !n}); };
  $('cancel').onclick = () => go('/settings');
  $('show').onchange = () => { $('pw').type = $('show').checked ? 'text' : 'password'; };
}
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "pi-start"
    timeout = 60

    def log_message(self, *a):
        pass

    def reply(self, code: int, body, kind="application/json"):
        data = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self, post=False) -> bool:
        """Only this page: no other name for this address, and no request sent by another site."""
        origin = self.headers.get("Origin")
        ok = self.headers.get("Host", "") in HOSTS and (origin is None or origin in {f"http://{h}" for h in HOSTS})
        if post:
            ok = ok and origin is not None and self.headers.get("Content-Type", "").split(";")[0] == "application/json"
        if not ok:
            self.reply(403, {"error": "Not allowed."})
        return ok

    def do_GET(self):
        if not self.allowed():
            return
        if self.path in ("/", "/settings", "/networks", "/join"):
            # With its data in it, so that it is drawn once, complete (see the script in PAGE).
            start = json.dumps(viewer() if self.path == "/" else status()).replace("<", "\\u003c")
            self.reply(200, PAGE.replace("/*START*/null", start), "text/html")
        elif self.path == "/api/status":
            self.reply(200, status())
        elif self.path == "/api/viewer":
            self.reply(200, viewer())
        else:
            self.reply(404, {"error": "Not found."})

    def do_POST(self):
        if not self.allowed(post=True):
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 <= n <= 4096:
                raise ValueError
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "Bad request."})
        try:
            if self.path == "/api/scan":
                self.locked(lambda: self.reply(200, {"networks": scan()}))
            elif self.path == "/api/forget":
                self.locked(lambda: (forget(body.get("ssid")), self.reply(200, {"ok": True})))
            elif self.path == "/api/join":
                ssid = check_name(body.get("ssid"))
                password, saved = body.get("password") or "", bool(body.get("saved"))
                if not isinstance(password, str) or (password and not saved and not (
                        re.fullmatch(r"[\x20-\x7e]{8,63}", password) or re.fullmatch(r"[0-9a-fA-F]{64}", password))):
                    raise WifiError("A Wi-Fi password has 8 to 63 plain characters.")
                if not job_lock.acquire(blocking=False):
                    raise WifiError("The Pi is still busy with the last request.")
                job.update(ssid=ssid)
                say("working", f"Connecting to {ssid}…")
                threading.Thread(target=join_thread, args=(ssid, password, bool(body.get("hidden")), saved)).start()
                self.reply(200, {"ok": True})
            else:
                self.reply(404, {"error": "Not found."})
        except WifiError as e:
            self.reply(400, {"error": str(e)})

    def locked(self, fn):
        if not job_lock.acquire(blocking=False):
            raise WifiError("The Pi is still busy with the last request.")
        try:
            fn()
        finally:
            job_lock.release()


if __name__ == "__main__":
    if os.path.exists(TRIAL):  # stopped in the middle of a try
        print("pi-start: going back to the saved networks after an unfinished try", flush=True)
        try:
            go_back()
        except WifiError as e:
            print(f"pi-start: {e}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
