import configparser, glob, json, os, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}

APP_DIRS = ["/usr/share/applications", os.path.expanduser("~/.local/share/applications")]
HTML = """<!doctype html><meta charset=utf-8><title>MHN-362 Apps</title>
<body style="font-family:system-ui;background:#0b0f17;color:#e6edf3;padding:24px">
<h1>Linux Apps (WSL2)</h1><div id=s style="color:#38bdf8;margin:8px 0"></div>
<input id=q placeholder="Filter..." style="width:100%;padding:10px;border-radius:8px;background:#121926;color:#fff;border:1px solid #2b3548">
<div id=g style="display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px;margin-top:16px"></div>
<script>
let apps=[];
const g=document.getElementById('g'),q=document.getElementById('q'),s=document.getElementById('s');
const draw=()=>{const t=q.value.toLowerCase();g.innerHTML=apps.filter(a=>a.name.toLowerCase().includes(t)||a.id.toLowerCase().includes(t)).map(a=>`<div style="background:#121926;border:1px solid #222d40;border-radius:10px;padding:14px"><b>${a.name}</b><div style="color:#8b949e;font-size:12px;margin:4px 0 10px">${a.id}</div><button onclick="run('${a.id}')" style="background:#2563eb;color:#fff;border:0;border-radius:6px;padding:7px 12px;cursor:pointer">Launch</button></div>`).join('')};
async function run(id){s.textContent='Launching '+id+'...';const r=await fetch('/api/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});const d=await r.json();s.textContent=d.ok?'Launched '+id:'Error: '+d.error;}
fetch('/api/apps').then(r=>r.json()).then(d=>{apps=d;draw()});q.oninput=draw;
</script>"""

def scan_apps():
    found = {}
    for d in APP_DIRS:
        for p in glob.glob(os.path.join(d, "*.desktop")):
            did = os.path.basename(p)
            if did in found: continue
            cp = configparser.ConfigParser(interpolation=None)
            try: cp.read(p, encoding="utf-8")
            except Exception: continue
            if not cp.has_section("Desktop Entry"): continue
            e = cp["Desktop Entry"]
            if any(e.get(k, "false").lower() == "true" for k in ("NoDisplay", "Hidden", "Terminal")): continue
            if e.get("Name") and e.get("Exec"): found[did] = {"id": did, "name": e["Name"]}
    return sorted(found.values(), key=lambda x: x["name"].lower())

class H(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/apps", "/apps/"):
            b = HTML.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/api/apps" and self._trusted(): self._json(200, scan_apps())
        else: self.send_response(404); self.end_headers()
    def _trusted(self):
        host = urlsplit("//" + (self.headers.get("Host") or "")).hostname
        origin = self.headers.get("Origin")
        return host in LOCAL_NAMES and (not origin or urlsplit(origin).hostname in LOCAL_NAMES)
    def do_POST(self):
        if self.path != "/api/launch": self.send_response(404); self.end_headers(); return
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip()
        if not self._trusted() or ctype != "application/json":
            self._json(403, {"ok": False, "error": "Forbidden"}); return
        try:
            data = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 4096)) or b"{}")
        except ValueError:
            self._json(400, {"ok": False, "error": "Bad request"}); return
        aid = data.get("id", "")
        if aid not in {a["id"] for a in scan_apps()}: self._json(400, {"ok": False, "error": "Unknown app"}); return
        env = os.environ.copy(); env.setdefault("DISPLAY", ":0")
        subprocess.Popen(["gtk-launch", aid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env)
        self._json(200, {"ok": True})
    def log_message(self, *a): pass

ThreadingHTTPServer(("127.0.0.1", 8090), H).serve_forever()
