#!/usr/bin/env python3
"""AutoDropCgm Desktop v1.3 — Windows / Linux / VPS (GUI + CLI).

Member gate, encrypted store packages and remote config are the same
server system as the Android app (scriptstore worker). Desktop counts
as one bound device (member limit: 2 devices).
"""
import argparse, base64, hashlib, io, json, os, platform, re, shutil
import subprocess, sys, threading, time, urllib.parse, urllib.request
import uuid, webbrowser, zipfile
from pathlib import Path

VERSION = "1.3.0"
API = os.environ.get("AUTODROPCGM_API",
                     "https://scriptstore.airdrop-scout.workers.dev")
BOT = "AirdropScriptPrivate_bot"
HOME = Path(os.environ.get("AUTODROPCGM_HOME", Path.home() / ".autodropcgm"))
SCRIPTS = HOME / "scripts"
CFG_FILE = HOME / "config.json"
DATA_NAMES = {"accounts.txt","account.txt","emails.txt","email.txt","tokens.json",
  "token.json","tokens.txt","token.txt","wallet.txt","wallets.txt","cookies.txt",
  "cookie.txt",".env","config.json","state.json","proxies.txt","proxy.txt",
  "passwords.txt","keys.txt","key.txt","session.txt","data.txt","zoi_acc.txt"}

L = {
 "my": dict(dashboard="Dashboard", store="Script Store", settings="Settings",
   join="Member ဝင်မယ်", run="Run", stop="Stop", runall="Run All",
   stopall="Stop All", download="Download", data="Data Setup",
   free="🆓 Free Script တွေ ဒီမှာယူပါ", refresh="Refresh",
   username="Telegram username ထည့်ပါ", cont="ဆက်လုပ်မယ်",
   freeuse="Free သုံးမယ်", copy="Copy", copied="Copy လုပ်ပြီးပြီ",
   maxc="တစ်ပြိုင်နက် အများဆုံး script", lang="Language / ဘာသာစကား",
   warn="RAM စားမယ်၊ စက်လေးပြီး crash ဖြစ်နိုင်တယ်။ ဆက်လုပ်မလား?",
   warn_unlim="Unlimited: RAM ကုန်ပြီး app/စက် crash/restart ဖြစ်နိုင်တယ်။ ကိုယ့်တာဝန်နဲ့ကိုယ်။ ဆက်လုပ်မလား?",
   locked="🔒 Member only", member="Private Member", freemode="Free mode"),
 "en": dict(dashboard="Dashboard", store="Script Store", settings="Settings",
   join="Join Member", run="Run", stop="Stop", runall="Run All",
   stopall="Stop All", download="Download", data="Data Setup",
   free="🆓 Get Free Scripts Here", refresh="Refresh",
   username="Enter Telegram username", cont="Continue",
   freeuse="Use Free", copy="Copy", copied="Copied",
   maxc="Max simultaneous scripts", lang="Language",
   warn="This uses more RAM and may crash. Continue?",
   warn_unlim="Unlimited may exhaust RAM and crash the app/machine. At your own risk. Continue?",
   locked="🔒 Member only", member="Private Member", freemode="Free mode"),
}

# ---------------- config / api ----------------
def load_cfg():
    HOME.mkdir(parents=True, exist_ok=True); SCRIPTS.mkdir(exist_ok=True)
    cfg = {}
    if CFG_FILE.exists():
        try: cfg = json.loads(CFG_FILE.read_text())
        except Exception: cfg = {}
    cfg.setdefault("deviceId", "desktop-" + uuid.uuid4().hex)
    cfg.setdefault("username", ""); cfg.setdefault("lang", "my")
    cfg["username"] = norm_username(cfg.get("username", ""))
    cfg.setdefault("verified", False); cfg.setdefault("memberStatus", "free")
    cfg.setdefault("memberExpiry", None); cfg.setdefault("lastCheckAt", 0)
    cfg.setdefault("maxConcurrent", 12); cfg.setdefault("autoRestart", True)
    save_cfg(cfg); return cfg

def norm_username(v):
    return str(v or "").strip().lstrip("@").lower()

def cached_member(cfg):
    # Verified bound device persists across restart/update (Jing
    # 2026-12-27): cache is trusted for instant entry; server refresh
    # runs in background. Re-confirm only on username change, device
    # reset, or expiry (server check then reports unverified/expired).
    return bool(cfg.get("username") and cfg.get("verified")
                and cfg.get("memberStatus") == "member")

def save_cfg(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    CFG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=1))

def api(path, method="GET", body=None, raw=False):
    req = urllib.request.Request(API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 "User-Agent": f"AutoDropCgmDesktop/{VERSION}"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read()
                return (data, dict(r.headers)) if raw else json.loads(data or b"{}")
        except urllib.error.HTTPError as e:
            data = e.read()
            if raw:
                raise RuntimeError(data.decode(errors="ignore") or f"HTTP {e.code}")
            try: return json.loads(data or b"{}")
            except Exception: raise RuntimeError(f"HTTP {e.code}")
        except Exception:
            if attempt == 2: raise
            time.sleep(1)

def check_member(cfg):
    if not cfg.get("username"): return {"status": "free", "verified": False}
    st = api("/api/check", "POST", {"username": cfg["username"],
        "deviceId": cfg["deviceId"], "appVersion": "desktop-" + VERSION})
    cfg["memberStatus"] = st.get("status", "free")
    cfg["verified"] = bool(st.get("verified") or st.get("active"))
    cfg["memberExpiry"] = st.get("expiry")
    cfg["lastCheckAt"] = int(time.time()); save_cfg(cfg)
    return st

def get_config():
    try: return api("/api/config")
    except Exception: return {}

def catalog(cfg):
    q = urllib.parse.urlencode({"username": cfg.get("username",""),
                                "deviceId": cfg["deviceId"]})
    return api("/api/catalog?" + q).get("entries", [])

def decrypt_pkg(data, headers):
    if headers.get("X-Enc") != "aes-256-gcm": return data
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise RuntimeError("cryptography package လိုပါတယ်: pip install cryptography")
    key = base64.b64decode(headers["X-Enc-Key"])
    iv = base64.b64decode(headers["X-Enc-Iv"])
    return AESGCM(key).decrypt(iv, data, None)

def download(cfg, entry_id, free=False):
    if not free and debugger_present():
        raise RuntimeError("Debugger တွေ့လို့ private script download ပိတ်ထားပါတယ်")
    q = urllib.parse.urlencode({"username": cfg.get("username",""),
        "deviceId": cfg["deviceId"], "enc": "1"})
    data, headers = api(f"/api/download/{entry_id}?" + q, raw=True)
    plain = decrypt_pkg(data, headers)
    expect = headers.get("X-Plain-Sha256") or headers.get("X-Sha256")
    if expect and hashlib.sha256(plain).hexdigest() != expect:
        raise RuntimeError("package sha256 မကိုက်ပါ — ပြန် download လုပ်ပါ")
    dest = SCRIPTS / entry_id; dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        for name in z.namelist():
            target = (dest / name).resolve()
            if not str(target).startswith(str(dest.resolve())): continue
            if name.endswith("/"): target.mkdir(parents=True, exist_ok=True); continue
            # preserve user data files on update
            if target.exists() and Path(name).name.lower() in DATA_NAMES: continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
    return dest

# ---------------- scripts / runner ----------------
def find_scripts():
    out = []
    if SCRIPTS.exists():
        for p in sorted(SCRIPTS.rglob("*")):
            if p.suffix in (".py", ".js") and "node_modules" not in p.parts:
                out.append(p)
    return out

def interpreter(path):
    if path.suffix == ".py":
        exe = shutil.which("python3") or shutil.which("python")
        if not exe: raise RuntimeError(
            "Python မရှိပါ။ Windows: python.org က install လုပ်ပါ (Add to PATH)။ "
            "Linux/VPS: sudo apt install python3")
        return [exe, "-u", str(path)]
    exe = shutil.which("node")
    if not exe: raise RuntimeError(
        "Node.js မရှိပါ။ nodejs.org က install လုပ်ပါ။ Linux/VPS: sudo apt install nodejs")
    return [exe, str(path)]

class Runner:
    def __init__(self, log):
        self.procs = {}; self.log = log; self.stop_flags = {}
    def running(self): return [p for p in self.procs.values() if p.poll() is None]
    def start(self, path, auto_restart=True):
        path = Path(path)
        if path in self.procs and self.procs[path].poll() is None: return
        self.stop_flags[path] = False
        threading.Thread(target=self._run, args=(path, auto_restart),
                         daemon=True).start()
    def _run(self, path, auto_restart):
        delay = 5
        while not self.stop_flags.get(path):
            try: cmd = interpreter(path)
            except RuntimeError as e: self.log(f"[{path.name}] {e}"); return
            self.log(f"[{path.name}] ▶ စတင် run နေပါတယ်")
            env = dict(os.environ, PYTHONUNBUFFERED="1")
            # bundled node_modules beside script folder ancestors
            nm = [str(p / "node_modules") for p in path.parents
                  if (p / "node_modules").is_dir()]
            if nm: env["NODE_PATH"] = os.pathsep.join(nm)
            p = subprocess.Popen(cmd, cwd=str(path.parent), env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace")
            try:  # manifest stdin txt (e.g. Kin free token)
                fields, base = manifest_data(path)
                for f in fields:
                    if f.get("stdin"):
                        tf = base / f["file"]
                        if tf.exists():
                            line = next((l.strip() for l in
                                tf.read_text().splitlines()
                                if l.strip() and not l.strip().startswith("#")), "")
                            if line:
                                p.stdin.write(line + "\n"); p.stdin.flush()
            except Exception: pass
            self.procs[path] = p
            for line in p.stdout: self.log(f"[{path.name}] {line.rstrip()}")
            rc = p.wait()
            self.log(f"[{path.name}] ■ ရပ်သွားပြီ (exit {rc})")
            if self.stop_flags.get(path) or not auto_restart: break
            self.log(f"[{path.name}] ↻ {delay}s အကြာ auto-restart")
            time.sleep(delay); delay = min(delay * 2, 120)
    def stop(self, path):
        path = Path(path); self.stop_flags[path] = True
        p = self.procs.get(path)
        if p and p.poll() is None: p.terminate()
    def stop_all(self):
        for p in list(self.procs): self.stop(p)

def manifest_data(script_path):
    for base in [script_path.parent, script_path.parent.parent]:
        mf = base / "scriptrunner.json"
        if mf.exists():
            try: return json.loads(mf.read_text()).get("data", []), base
            except Exception: pass
    return [], script_path.parent


# ---- txt bulk data setup (v1.2): user pastes txt only, app
# converts to internal format (JSON where the script needs it) ----
def _conv(f):
    return f.get("converter") or f.get("form") or {}
def _placeholder(text):
    lines = [l.strip() for l in (text or "").splitlines()
             if l.strip() and not l.strip().startswith("#")]
    return not lines or lines == ["[]"] or lines == ["{}"]
def txt_from_content(f, content):
    if _placeholder(content): return ""
    c = _conv(f); typ = c.get("type") or c.get("output") or "lines"
    fields = c.get("fields") or []
    if typ in ("lines", "raw") or not fields: return content.strip() + "\n"
    try:
        data = json.loads(content)
        objs = data if typ == "jsonArray" else [data]
        sep = c.get("sep") or ","
        rows = [sep.join(str(o.get(ff["key"], "")) for ff in fields)
                for o in objs if isinstance(o, dict)]
        return "\n".join(rows) + "\n" if rows else ""
    except Exception:
        return ""
def content_from_txt(f, txt, existing=""):
    """Returns (content, error). Blank -> (None, None): keep existing."""
    lines = [l.strip() for l in (txt or "").splitlines()
             if l.strip() and not l.strip().startswith("#")
             and not l.strip().startswith("//")]
    if not lines: return None, None
    c = _conv(f); typ = c.get("type") or c.get("output") or "lines"
    fields = c.get("fields") or []
    joined = (txt or "").strip()
    if joined[:1] in "[{" and typ.startswith("json"):
        try:
            json.loads(joined); return joined + "\n", None
        except Exception:
            return None, "ပုံစံ မှားနေပါတယ် — ဥပမာအတိုင်း txt တစ်ကြောင်းစီ ထည့်ပါ"
    if typ == "raw" or not fields:
        return "\n".join(lines) + "\n", None
    sep0 = c.get("sep") or ""
    if sep0 == "|" and len(lines) == 1 and "," in lines[0]:
        parts = [x.strip() for x in lines[0].split(",") if x.strip()]
        if all("|" in x for x in parts): lines = parts
    rows = []
    for line in lines:
        if len(fields) <= 1: rows.append([line]); continue
        sep = sep0 if sep0 and sep0 in line else next(
            (x for x in ("|", ",", "\t") if x in line), sep0)
        parts = line.split(sep, len(fields) - 1) if sep else [line]
        rows.append([(parts[i].strip() if i < len(parts) else "")
                     for i in range(len(fields))])
    for i, row in enumerate(rows):
        for ff, v in zip(fields, row):
            if ff.get("required", True) and not v:
                return None, f"အကြောင်း {i+1}: {ff.get('label', ff['key'])} ထည့်ပေးပါ\nဥပမာ: {(f.get('example') or '').splitlines()[0] if f.get('example') else ''}"
            if ff.get("type") == "email" and v and not re.match(
                    r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
                return None, f"အကြောင်း {i+1}: Email ပုံစံ မှားနေပါတယ်: {v}"
    if typ == "jsonObject":
        try: obj = {} if _placeholder(existing) else json.loads(existing)
        except Exception: obj = {}
        for ff, v in zip(fields, rows[0]):
            if v: obj[ff["key"]] = v
        return json.dumps(obj, ensure_ascii=False, indent=1) + "\n", None
    if typ == "jsonArray":
        try: old = [] if _placeholder(existing) else json.loads(existing)
        except Exception: old = []
        first = fields[0]["key"]; out = []
        for row in rows:
            match = next((o for o in old if isinstance(o, dict)
                          and o.get(first) == row[0] and row[0]), {})
            obj = dict(match)
            for ff, v in zip(fields, row):
                if v: obj[ff["key"]] = v
            out.append(obj)
        return json.dumps(out, ensure_ascii=False, indent=1) + "\n", None
    extra = {}
    if c.get("preserveExtraCols") and sep0 and not _placeholder(existing):
        for line in existing.splitlines():
            parts = line.strip().split(sep0)
            if len(parts) > len(fields):
                extra[parts[0].strip()] = sep0.join(parts[len(fields):])
    out_lines = []
    for row in rows:
        line = row[0] if len(fields) <= 1 or not sep0 else sep0.join(row)
        if row[0] in extra: line += sep0 + extra[row[0]]
        out_lines.append(line)
    return "\n".join(out_lines) + "\n", None



# ---------------- protection pack (v1.3) ----------------
# Like Android's root/debug/emulator gate: debugger/tracer present
# -> private download/run blocked, free local use unaffected. Real
# protection is server-side (member verify + encrypted packages);
# PyInstaller bytecode can be extracted, so this is a deterrent,
# not DRM. Build uses -OO (docstrings/asserts stripped) + strip.
def debugger_present():
    try:
        if sys.gettrace() is not None: return True
    except Exception: pass
    if os.environ.get("PYTHONBREAKPOINT") not in (None, "", "0"):
        return True
    try:  # Linux tracer
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("TracerPid:") and int(line.split()[1]) != 0:
                return True
    except Exception: pass
    try:  # Windows debugger
        import ctypes
        if ctypes.windll.kernel32.IsDebuggerPresent(): return True
    except Exception: pass
    return False

def compare_version(a, b):
    pa = [int(x) for x in re.findall(r"\d+", str(a))[:3]] or [0]
    pb = [int(x) for x in re.findall(r"\d+", str(b))[:3]] or [0]
    pa += [0] * (3 - len(pa)); pb += [0] * (3 - len(pb))
    return (pa > pb) - (pa < pb)

def daily_ping(cfg):
    """Anonymous user counter: hashed device id + version only,
    once per day. No username/IP sent."""
    import datetime
    today = datetime.date.today().isoformat()
    if cfg.get("lastPingDate") == today: return False
    hid = hashlib.sha256(cfg["deviceId"].encode()).hexdigest()[:32]
    try:
        api("/api/ping", "POST", {"id": hid, "version": VERSION,
                                  "platform": "desktop"})
        cfg["lastPingDate"] = today; save_cfg(cfg); return True
    except Exception:
        return False

# ---------------- ads (v1.3, like Android) ----------------
# FREE: banners Dashboard+Store(+Log area is on Dashboard tab) +
# frequency-capped popunder in external browser + free-download
# two-tap ad gate. MEMBER: Store banner only, no popunder, no
# dashboard banner, download gate exempt. All placements/caps/units
# come from server /api/config `ads` (same config as Android);
# bundled fallback = ads OFF. Popunder URL is never logged/printed.
# Tkinter has no WebView, so a banner renders in a small separate
# pywebview window (Edge WebView2 on Windows) spawned as a
# subprocess of this same exe (--ad-banner <placement>); if
# pywebview is unavailable the slot simply collapses.
def ads_cfg(remote):
    a = (remote or {}).get("ads") or {}
    return a if isinstance(a, dict) else {}

def placements_for(remote, member):
    a = ads_cfg(remote)
    if not a.get("enabled"): return {}
    key = "memberPlacements" if member else "placements"
    pl = a.get(key) or ({"dashboard": False, "store": True, "log": False}
                        if member else
                        {"dashboard": True, "store": True, "log": True})
    return {k: bool(pl.get(k)) for k in ("dashboard", "store", "log")}

def banner_unit(remote, placement):
    a = ads_cfg(remote)
    u = a.get("banner300") if placement == "store" else a.get("banner320")
    if not isinstance(u, dict) or not u.get("key") or not u.get("src"):
        return None
    return u

def maybe_popunder(cfg, remote, member):
    """Capped popunder (free; member only if server enables).
    Returns True when fired. URL never logged."""
    a = ads_cfg(remote); pop = a.get("popunder") or {}
    if not a.get("enabled") or not pop.get("enabled") or not pop.get("url"):
        return False
    if member and not pop.get("memberEnabled"): return False
    now = int(time.time())
    window = max(1, min(1440, int(pop.get("intervalMin") or 5))) * 60
    cap = max(1, min(10, int(pop.get("maxPerInterval") or 1)))
    stamps = [t for t in cfg.get("popStamps", []) if now - t < window]
    if len(stamps) >= cap:
        cfg["popStamps"] = stamps; save_cfg(cfg); return False
    try:
        webbrowser.open(pop["url"])
    except Exception:
        return False
    cfg["popStamps"] = stamps + [now]; save_cfg(cfg)
    return True

def open_download_ad(remote):
    a = ads_cfg(remote); pop = a.get("popunder") or {}
    gate = a.get("freeDownloadGate") or {}
    if not a.get("enabled") or not pop.get("enabled") or not pop.get("url"):
        return False
    if gate.get("enabled") is False: return False
    try:
        webbrowser.open(pop["url"]); return True
    except Exception:
        return False

def banner_html(u):
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
      "<style>html,body{margin:0;padding:0;background:#12101d;}"
      f"#s{{width:{int(u.get('w') or 320)}px;height:{int(u.get('h') or 50)}px;"
      "margin:0 auto;overflow:hidden;}</style></head><body><div id='s'>"
      "<script type='text/javascript'>atOptions = {'key' : '"
      + str(u["key"]) + "','format' : 'iframe','height' : "
      + str(int(u.get("h") or 50)) + ",'width' : "
      + str(int(u.get("w") or 320)) + ",'params' : {}};</script>"
      "<script type='text/javascript' src='" + str(u["src"])
      + "'></script></div></body></html>")

def ad_banner_main(placement):
    """Subprocess: one small banner window. Exits quietly when ads
    are off / unit missing / pywebview unavailable (slot collapses)."""
    remote = get_config()
    u = banner_unit(remote, placement)
    if not ads_cfg(remote).get("enabled") or not u: return 0
    try:
        import webview
    except Exception:
        return 0
    w, h = int(u.get("w") or 320), int(u.get("h") or 50)
    refresh = max(30, min(600, int(ads_cfg(remote).get("refreshSec") or 60)))
    html = banner_html(u)
    base = str(u["src"]).rsplit("/", 1)[0] + "/"
    win = webview.create_window("AutoDropCgm ကြော်ငြာ", html=html,
                                width=w + 16, height=h + 44,
                                resizable=False, on_top=False)
    def _refresh():
        while True:
            time.sleep(refresh)
            try: win.load_html(html, base_uri=base)
            except Exception: return
    threading.Thread(target=_refresh, daemon=True).start()
    try:
        webview.start()
    except Exception:
        return 0
    return 0

# ---------------- CLI (VPS) ----------------
def cli(argv):
    cfg = load_cfg()
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); print(
          "Usage: autodropcgm --cli <command>\n"
          "  check                 member status\n"
          "  username <name>       set Telegram username\n"
          "  verify                get SR code, send it to @%s\n"
          "  store                 list store scripts\n"
          "  download <id>         download store script (free or member)\n"
          "  list                  installed scripts\n"
          "  run <id|path>         run script in foreground\n"
          "  join                  payment info / join bot" % BOT); return 0
    cmd = argv[0]
    if cmd == "username" and len(argv) > 1:
        name = norm_username(argv[1])
        if name != cfg.get("username"):
            cfg.update(username=name, verified=False, memberStatus="free",
                       memberExpiry=None)
        save_cfg(cfg)
        print(check_member(cfg))
    elif cmd == "check": print(check_member(cfg))
    elif cmd == "verify":
        r = api("/api/verify/start", "POST",
                {"username": cfg["username"], "deviceId": cfg["deviceId"]})
        print("Code:", r.get("code"), "\nဒီ code ကို @%s ဆီ ပို့ပါ" % BOT)
        for _ in range(60):
            time.sleep(3)
            q = urllib.parse.urlencode({"username": cfg["username"],
                                        "deviceId": cfg["deviceId"]})
            if api("/api/verify/status?" + q).get("verified"):
                print("✅ Verified — member active"); return 0
        print("Timeout — code ကို bot ဆီ ပို့ပြီးမှ ထပ်ကြိုးစားပါ"); return 1
    elif cmd == "store":
        for e in catalog(cfg):
            tag = "🆓 FREE" if e.get("free") else ("🔒" if e.get("locked") else "⭐")
            print(tag, e["id"], e.get("name"), e.get("version"))
    elif cmd == "download" and len(argv) > 1:
        print("Downloaded:", download(cfg, argv[1]))
    elif cmd == "list":
        for p in find_scripts(): print(p.relative_to(SCRIPTS))
    elif cmd == "run" and len(argv) > 1:
        target = Path(argv[1])
        if not target.exists():
            cand = [p for p in find_scripts() if argv[1] in str(p)]
            if not cand: print("script မတွေ့ပါ"); return 1
            target = cand[0]
        r = Runner(print); r.start(target, cfg.get("autoRestart", True))
        try:
            while True: time.sleep(1)
        except KeyboardInterrupt: r.stop_all()
    elif cmd == "join":
        pay = get_config().get("payment", {})
        print(json.dumps(pay, ensure_ascii=False, indent=1))
        print("Screenshot ပို့ရန်: https://t.me/%s?start=join" % BOT)
    else:
        print("unknown command — --cli --help"); return 2
    return 0

# ---------------- GUI ----------------
def gui():
    try:
        import tkinter as tk
        from tkinter import ttk, messagebox, simpledialog
    except Exception:
        print("GUI မရပါ (display/tkinter မရှိ) — VPS မှာ CLI သုံးပါ: --cli --help")
        return cli(["--help"])
    cfg = load_cfg(); t = L[cfg.get("lang", "my")]
    remote = get_config()
    BG, CARD, GOLD, TXT, MUT = "#12101d", "#1d1a30", "#f5c542", "#f3efff", "#a79fd0"
    root = tk.Tk(); root.title("AutoDropCgm Desktop v" + VERSION)
    root.geometry("980x680"); root.configure(bg=BG)
    style = ttk.Style(root); style.theme_use("clam")
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background=CARD, foreground=TXT,
                    padding=(18, 8), font=("Sans", 11, "bold"))
    style.map("TNotebook.Tab", background=[("selected", GOLD)],
              foreground=[("selected", "#111")])
    def lbl(parent, text, size=11, color=TXT, bold=False):
        return tk.Label(parent, text=text, bg=BG, fg=color,
                        font=("Sans", size, "bold" if bold else "normal"),
                        wraplength=900, justify="left")
    def btn(parent, text, cmd, color="#7c4dff"):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white",
            activebackground=GOLD, relief="flat", padx=14, pady=7,
            font=("Sans", 11, "bold"), cursor="hand2")
    header = tk.Frame(root, bg=BG); header.pack(fill="x", padx=16, pady=10)
    lbl(header, "👑 AutoDropCgm", 20, GOLD, True).pack(side="left")
    status_var = tk.StringVar(value="")
    tk.Label(header, textvariable=status_var, bg=BG, fg=MUT,
             font=("Sans", 11)).pack(side="left", padx=16)
    nb = ttk.Notebook(root); nb.pack(fill="both", expand=True, padx=12, pady=6)
    dash = tk.Frame(nb, bg=BG); store = tk.Frame(nb, bg=BG)
    sett = tk.Frame(nb, bg=BG); joinf = tk.Frame(nb, bg=BG)
    for f, name in [(dash,t["dashboard"]),(store,t["store"]),
                    (joinf,t["join"]),(sett,t["settings"])]:
        nb.add(f, text=name)

    log_text = tk.Text(dash, bg="#0b0a14", fg="#d8ffd8", height=14,
                       font=("Monospace", 10))
    def log(msg):
        root.after(0, lambda: (log_text.insert("end", msg + "\n"),
                               log_text.see("end")))
    runner = Runner(log)
    script_list = tk.Listbox(dash, bg=CARD, fg=TXT, height=10,
                             font=("Sans", 11), selectbackground="#7c4dff")
    script_list.pack(fill="x", padx=10, pady=8)
    paths = []
    def refresh_scripts():
        nonlocal paths; paths = find_scripts(); script_list.delete(0, "end")
        for p in paths: script_list.insert("end", str(p.relative_to(SCRIPTS)))
        lbl_count.config(text=f"Script {len(paths)} ခု • "
            f"အများဆုံး {cfg['maxConcurrent']} ခု တစ်ပြိုင်နက်")
    lbl_count = lbl(dash, ""); lbl_count.pack(anchor="w", padx=10)
    def selected():
        i = script_list.curselection()
        return paths[i[0]] if i else None
    def run_selected():
        p = selected()
        if not p: return
        if debugger_present():
            messagebox.showwarning("AutoDropCgm",
                "Debugger တွေ့လို့ Run ပိတ်ထားပါတယ်"); return
        if len(runner.running()) >= int(cfg["maxConcurrent"]):
            messagebox.showwarning("AutoDropCgm",
                f"အများဆုံး {cfg['maxConcurrent']} ခု ပြည့်နေပြီ"); return
        runner.start(p, cfg.get("autoRestart", True))
    row = tk.Frame(dash, bg=BG); row.pack(pady=6)
    btn(row, "▶ " + t["run"], run_selected, "#1f9d63").pack(side="left", padx=4)
    btn(row, "■ " + t["stop"],
        lambda: selected() and runner.stop(selected()), "#d6455a").pack(side="left", padx=4)
    def run_all():
        for p in paths[:int(cfg["maxConcurrent"])]:
            runner.start(p, cfg.get("autoRestart", True))
    btn(row, t["runall"], run_all, "#1f9d63").pack(side="left", padx=4)
    btn(row, t["stopall"], runner.stop_all, "#d6455a").pack(side="left", padx=4)
    btn(row, t["refresh"], refresh_scripts).pack(side="left", padx=4)
    btn(row, t["data"], lambda: data_dialog(selected())).pack(side="left", padx=4)
    log_text.pack(fill="both", expand=True, padx=10, pady=8)

    def data_dialog(path):
        if not path: return
        fields, base = manifest_data(path)
        win = tk.Toplevel(root); win.title(t["data"]); win.configure(bg=BG)
        win.geometry("680x640")
        if not fields:
            lbl(win, "Manifest data မရှိပါ — script folder: " + str(base)).pack(padx=12, pady=12)
            btn(win, "Folder ဖွင့်မယ်", lambda: webbrowser.open(base.as_uri())).pack()
            return
        lbl(win, "txt အနေနဲ့ အကုန် တစ်ခါတည်း paste ထည့်ပါ — တစ်ကြောင်း တစ်ခု။ "
                 "JSON လိုရင် app က အလိုအလျောက် ပြောင်းပေးမယ်။").pack(
                     anchor="w", padx=12, pady=8)
        canvas = tk.Canvas(win, bg=BG, highlightthickness=0)
        scroll = tk.Scrollbar(win, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw", width=640)
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        for f in fields:
            lbl(inner, (f.get("label") or f["file"]) + "  ·  txt",
                11, GOLD, True).pack(anchor="w", padx=12, pady=(10, 2))
            if f.get("example"):
                lbl(inner, "ဒီပုံစံအတိုင်း ထည့်ပါ:\n" + f["example"] + "\n👇 အောက်အကွက်မှာ အကုန် paste ချလိုက်ပါ", 10, TXT).pack(
                    anchor="w", padx=12)
            target = base / f["file"]
            txt = tk.Text(inner, bg=CARD, fg=TXT, height=7,
                          font=("Monospace", 10))
            if target.exists():
                try: txt.insert("1.0", txt_from_content(
                    f, target.read_text()))
                except Exception: pass
            txt.pack(fill="x", padx=12, pady=4)
            err_lbl = lbl(inner, "", 10, "#ff6b6b", True)
            err_lbl.pack(anchor="w", padx=12)
            def save_bulk(txt=txt, target=target, f=f, err_lbl=err_lbl):
                existing = target.read_text() if target.exists() else ""
                content, err = content_from_txt(
                    f, txt.get("1.0", "end"), existing)
                if err:
                    err_lbl.config(text="❌ " + err); return
                err_lbl.config(text="")
                if content is None:
                    messagebox.showwarning("AutoDropCgm",
                        "Blank က data မဖျက်ပါ"); return
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)
                messagebox.showinfo("AutoDropCgm", "သိမ်းပြီးပြီ ✅")
            def pick_file(txt=txt, f=f, err_lbl=err_lbl):
                from tkinter import filedialog
                path = filedialog.askopenfilename(
                    title="လုပ်ပြီးသား ဖိုင်ရွေးပါ",
                    filetypes=[("Data files", "*.txt *.json *.csv *.env"),
                               ("All files", "*.*")])
                if not path: return
                try:
                    content = open(path, encoding="utf-8", errors="ignore").read()
                except Exception as ex:
                    err_lbl.config(text="❌ ဖိုင်ဖတ်မရပါ: " + str(ex)); return
                shown = txt_from_content(f, content)
                txt.delete("1.0", "end")
                txt.insert("1.0", shown if shown.strip() else content)
                err_lbl.config(text="✔ ဖိုင်ထဲက data ထည့်ပြီးပြီ — SAVE နှိပ်ပါ")
            btn(inner, "📂 လုပ်ပြီးသား ဖိုင်ရွေးထည့်မယ် (txt/json)",
                pick_file, "#3a3a4a").pack(pady=(6, 0))
            btn(inner, "SAVE", save_bulk, "#1f9d63").pack(pady=6)

    # Store tab
    free_cfg = remote.get("freeScripts", {})
    lbl(store, t["free"], 14, GOLD, True).pack(anchor="w", padx=12, pady=(10,2))
    fr = tk.Frame(store, bg=BG); fr.pack(anchor="w", padx=12)
    btn(fr, "Free Scripts ဖွင့်မယ်", lambda: webbrowser.open(
        free_cfg.get("url", "https://scriptmini.airdrop-scout.workers.dev/")),
        "#1f9d63").pack(side="left", padx=4)
    btn(fr, "Bot ဖွင့်မယ်", lambda: webbrowser.open(
        free_cfg.get("botUrl", "https://t.me/rockyscript_bot"))).pack(side="left", padx=4)
    store_list = tk.Listbox(store, bg=CARD, fg=TXT, height=14,
                            font=("Sans", 11), selectbackground="#7c4dff")
    store_list.pack(fill="x", padx=12, pady=10)
    detail = lbl(store, "", 10, MUT); detail.pack(anchor="w", padx=12)
    entries = []
    def refresh_store():
        nonlocal entries
        try: entries = catalog(cfg)
        except Exception as e:
            messagebox.showerror("AutoDropCgm", str(e)); return
        store_list.delete(0, "end")
        for e in entries:
            tag = "🆓 " if e.get("free") else ("🔒 " if e.get("locked") else "⭐ ")
            store_list.insert("end", tag +
                              f"{e.get('name')}  v{e.get('version')}")
    def store_select(_=None):
        i = store_list.curselection()
        if i: detail.config(text=entries[i[0]].get("description", ""))
    store_list.bind("<<ListboxSelect>>", store_select)
    gate_state = {}
    def do_download():
        i = store_list.curselection()
        if not i: return
        e = entries[i[0]]
        if e.get("free") and not cached_member(cfg) \
                and not gate_state.get(e["id"]):
            if open_download_ad(remote):
                gate_state[e["id"]] = True
                messagebox.showinfo("AutoDropCgm",
                    "ကြော်ငြာ ဖွင့်ပြီးပြီ — ပြန်လာပြီး Download ထပ်နှိပ်ပါ")
                return
        if e.get("locked"):
            messagebox.showinfo("AutoDropCgm", t["locked"] + " — " + t["join"]); return
        try:
            dest = download(cfg, e["id"], free=bool(e.get("free"))); refresh_scripts()
            messagebox.showinfo("AutoDropCgm", f"Download ပြီးပြီ ✅\n{dest}")
        except Exception as ex: messagebox.showerror("AutoDropCgm", str(ex))
    sr = tk.Frame(store, bg=BG); sr.pack(pady=6)
    btn(sr, "⬇ " + t["download"], do_download, "#7c4dff").pack(side="left", padx=4)
    btn(sr, t["refresh"], refresh_store).pack(side="left", padx=4)

    # Join tab
    pay = remote.get("payment", {}) or {}
    lbl(joinf, t["join"], 16, GOLD, True).pack(anchor="w", padx=14, pady=10)
    lbl(joinf, f"{pay.get('price',10000):,} {pay.get('currency','MMK')} / "
               f"{pay.get('periodMy','၁ နှစ်')}").pack(anchor="w", padx=14)
    for name, num, holder in [("KBZPay", pay.get("kbzpay","09779883420"),
                               pay.get("kbzpayName","")),
                              ("Wave", pay.get("wave","09779883420"),
                               pay.get("waveName",""))]:
        r = tk.Frame(joinf, bg=BG); r.pack(anchor="w", padx=14, pady=6)
        lbl(r, f"{name}: {num}  ({holder})", 14, TXT, True).pack(side="left")
        btn(r, t["copy"], lambda n=num: (root.clipboard_clear(),
            root.clipboard_append(n), messagebox.showinfo("AutoDropCgm", t["copied"])),
            "#1f9d63").pack(side="left", padx=8)
    lbl(joinf, pay.get("noteMy", ""), 10, MUT).pack(anchor="w", padx=14, pady=8)
    btn(joinf, "Bot မှာ Screenshot ပို့မယ်", lambda: webbrowser.open(
        pay.get("joinUrl", f"https://t.me/{BOT}?start=join")),
        "#7c4dff").pack(anchor="w", padx=14, pady=8)

    # Settings tab
    lbl(sett, t["lang"], 12, GOLD, True).pack(anchor="w", padx=14, pady=(12,4))
    lang_var = tk.StringVar(value=cfg.get("lang", "my"))
    for val, name in [("my", "မြန်မာ"), ("en", "English")]:
        tk.Radiobutton(sett, text=name, variable=lang_var, value=val, bg=BG,
            fg=TXT, selectcolor=CARD, command=lambda: (
                cfg.update(lang=lang_var.get()), save_cfg(cfg),
                messagebox.showinfo("AutoDropCgm", "Restart app"))).pack(anchor="w", padx=20)
    lbl(sett, t["maxc"], 12, GOLD, True).pack(anchor="w", padx=14, pady=(14,4))
    max_var = tk.StringVar(value=str(cfg["maxConcurrent"]))
    def set_max():
        v = max_var.get()
        if v == "Unlimited":
            if not messagebox.askyesno("AutoDropCgm", t["warn_unlim"]): return
            cfg["maxConcurrent"] = 50
        else:
            if int(v) > 12 and not messagebox.askyesno("AutoDropCgm", t["warn"]):
                return
            cfg["maxConcurrent"] = int(v)
        save_cfg(cfg); refresh_scripts()
    ttk.Combobox(sett, textvariable=max_var, state="readonly",
        values=["4","8","12","16","20","30","Unlimited"]).pack(anchor="w", padx=20)
    btn(sett, "Save", set_max, "#1f9d63").pack(anchor="w", padx=20, pady=8)
    ar = tk.BooleanVar(value=cfg.get("autoRestart", True))
    tk.Checkbutton(sett, text="Auto-restart", variable=ar, bg=BG, fg=TXT,
        selectcolor=CARD, command=lambda: (cfg.update(autoRestart=ar.get()),
        save_cfg(cfg))).pack(anchor="w", padx=20, pady=6)
    lbl(sett, f"Device ID: {cfg['deviceId'][:24]}…  •  Scripts: {SCRIPTS}",
        9, MUT).pack(anchor="w", padx=14, pady=10)

    def refresh_status():
        try: st = check_member(cfg)
        except Exception:
            st = {"status": cfg.get("memberStatus", "free"),
                  "verified": cfg.get("verified", False),
                  "expiry": cfg.get("memberExpiry")}
        if st.get("status") == "member" and st.get("verified"):
            status_var.set(f"@{cfg['username']} • ⭐ {t['member']} "
                           f"({st.get('expiry') or ''})")
        elif cfg.get("username"):
            status_var.set(f"@{cfg['username']} • {st.get('status')}")
        else: status_var.set(t["freemode"])
        refresh_store(); refresh_scripts()
        return st

    def verify_dialog():
        try:
            r = api("/api/verify/start", "POST",
                    {"username": cfg["username"], "deviceId": cfg["deviceId"]})
        except Exception as e:
            messagebox.showerror("AutoDropCgm", str(e)); return
        code = r.get("code", "")
        win = tk.Toplevel(root); win.title("Verification Code")
        win.configure(bg=BG); win.geometry("460x300")
        lbl(win, f"ဒီ code ကို @{BOT} ဆီ ပို့ပါ:", 12).pack(padx=16, pady=12)
        code_lbl = tk.Label(win, text=code, bg=CARD, fg=GOLD,
                            font=("Monospace", 26, "bold"), padx=20, pady=12,
                            cursor="hand2")
        code_lbl.pack(padx=16)
        def copy_code():
            root.clipboard_clear(); root.clipboard_append(code)
            messagebox.showinfo("AutoDropCgm", t["copied"])
        code_lbl.bind("<Button-1>", lambda e: copy_code())
        r2 = tk.Frame(win, bg=BG); r2.pack(pady=14)
        btn(r2, t["copy"], copy_code, "#1f9d63").pack(side="left", padx=4)
        btn(r2, "BOT ဖွင့်ရန်", lambda: (copy_code(),
            webbrowser.open(f"https://t.me/{BOT}"))).pack(side="left", padx=4)
        def poll():
            if not win.winfo_exists(): return
            try:
                q = urllib.parse.urlencode({"username": cfg["username"],
                                            "deviceId": cfg["deviceId"]})
                if api("/api/verify/status?" + q).get("verified"):
                    cfg.update(verified=True, memberStatus="member"); save_cfg(cfg)
                    win.destroy(); refresh_status()
                    messagebox.showinfo("AutoDropCgm", "✅ Member active")
                    return
            except Exception: pass
            win.after(3000, poll)
        poll()

    def onboarding():
        if cfg.get("username"):
            if cached_member(cfg):
                # Instant entry, no re-confirm; refresh in background.
                status_var.set(f"@{cfg['username']} • ⭐ {t['member']} ✔")
                threading.Thread(target=lambda: root.after(0, refresh_status),
                                 daemon=True).start()
                return
            st = refresh_status()
            if st.get("status") == "member" and not st.get("verified"):
                verify_dialog()
            return
        win = tk.Toplevel(root); win.title("AutoDropCgm"); win.configure(bg=BG)
        win.geometry("460x320"); win.grab_set()
        lbl(win, "👑 AutoDropCgm", 18, GOLD, True).pack(pady=14)
        lbl(win, t["username"]).pack()
        e = tk.Entry(win, bg=CARD, fg=TXT, font=("Sans", 14), justify="center")
        e.pack(padx=30, pady=12, fill="x"); e.focus()
        def cont():
            name = norm_username(e.get())
            if not re.fullmatch(r"[a-z0-9_]{3,32}", name):
                messagebox.showwarning("AutoDropCgm", "username မမှန်ပါ"); return
            if name != cfg.get("username"):
                cfg.update(verified=False, memberStatus="free", memberExpiry=None)
            cfg["username"] = name; save_cfg(cfg); win.destroy()
            st = refresh_status()
            if st.get("status") == "member" and not st.get("verified"):
                verify_dialog()
            elif st.get("status") != "member":
                if messagebox.askyesno("AutoDropCgm",
                    "Member မဟုတ်သေးပါ။ Member ဝင်မလား? (No = Free သုံးမယ်)"):
                    nb.select(joinf)
        btn(win, t["cont"], cont, "#1f9d63").pack(pady=8)
        btn(win, t["freeuse"], win.destroy).pack()
    # ---- ads wiring (v1.3, Android parity) ----
    ad_proc = {"p": None, "placement": None}
    def is_member_now():
        return cached_member(cfg)
    def stop_banner():
        p = ad_proc["p"]
        if p and p.poll() is None:
            try: p.terminate()
            except Exception: pass
        ad_proc["p"] = None; ad_proc["placement"] = None
    def sync_banner():
        tab = nb.index(nb.select())
        placement = {0: "dashboard", 1: "store"}.get(tab)
        places = placements_for(remote, is_member_now())
        want = placement if placement and places.get(placement) else None
        # Log placement lives on the Dashboard tab on desktop.
        if tab == 0 and places.get("log") and not want:
            want = "dashboard"
        if want == ad_proc["placement"] and ad_proc["p"] \
                and ad_proc["p"].poll() is None:
            return
        stop_banner()
        if not want or not banner_unit(remote, want): return
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--ad-banner", want]
        else:
            cmd = [sys.executable, os.path.abspath(__file__),
                   "--ad-banner", want]
        try:
            ad_proc["p"] = subprocess.Popen(cmd,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ad_proc["placement"] = want
        except Exception:
            ad_proc["p"] = None
    tab_events = {"n": 0}
    def on_tab_changed(_=None):
        tab_events["n"] += 1
        sync_banner()
        if tab_events["n"] > 1:  # first event is startup, not a switch
            maybe_popunder(cfg, remote, is_member_now())
    nb.bind("<<NotebookTabChanged>>", on_tab_changed)
    root.protocol("WM_DELETE_WINDOW",
                  lambda: (stop_banner(), root.destroy()))
    # Re-sync after status refreshes (member <-> free changes slots).
    _orig_refresh = refresh_status
    def refresh_status_ads():
        st = _orig_refresh(); sync_banner(); return st
    refresh_status = refresh_status_ads
    def check_version():
        u = remote.get("updateDesktop") or {}
        latest, minimum = u.get("latestVersion"), u.get("minVersion")
        if not latest: return
        below_latest = compare_version(VERSION, latest) < 0
        below_min = minimum and compare_version(VERSION, minimum) < 0
        if not below_latest and not below_min: return
        force = bool(u.get("forceUpdate")) or below_min
        if not force and cfg.get("dismissedUpdate") == latest: return
        msg = (u.get("messageEn") if cfg.get("lang") == "en"
               else u.get("messageMy")) or "Version အသစ် ရပါပြီ"
        msg += f"\n\nလက်ရှိ: v{VERSION}  →  အသစ်: v{latest}"
        if force:
            messagebox.showwarning("⬆ Update လိုပါတယ်", msg)
            webbrowser.open(u.get("updateUrl",
                "https://stupidiots.github.io/script-runner/"))
        elif messagebox.askyesno("⬆ Update ရပါပြီ",
                                 msg + "\n\nUpdate လုပ်မလား?"):
            webbrowser.open(u.get("updateUrl",
                "https://stupidiots.github.io/script-runner/"))
        else:
            cfg["dismissedUpdate"] = latest; save_cfg(cfg)
    threading.Thread(target=daily_ping, args=(cfg,), daemon=True).start()
    root.after(300, onboarding)
    root.after(900, check_version)
    root.after(1200, sync_banner)
    root.mainloop(); stop_banner(); return 0

def main():
    ap = argparse.ArgumentParser(prog="autodropcgm",
        description="AutoDropCgm Desktop v" + VERSION)
    ap.add_argument("--cli", nargs=argparse.REMAINDER,
                    help="CLI mode for VPS/SSH (no display needed)")
    ap.add_argument("--version", action="version", version=VERSION)
    args = ap.parse_args()
    if len(sys.argv) > 2 and sys.argv[1] == "--ad-banner":
        return ad_banner_main(sys.argv[2])
    if args.cli is not None: return cli(args.cli)
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") \
            and not os.environ.get("WAYLAND_DISPLAY"):
        print("Display မရှိပါ — VPS CLI mode သုံးပါ:\n"
              "  autodropcgm --cli --help")
        return cli(["--help"])
    return gui()

if __name__ == "__main__":
    raise SystemExit(main())
