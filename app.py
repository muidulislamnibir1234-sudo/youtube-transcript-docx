#!/usr/bin/env python3
"""YouTube transcript -> clean prose .docx. Stdlib only.

Env vars:
  SUPADATA_API_KEY  (required)  https://supadata.ai
  GEMINI_API_KEY    (recommended) used to add punctuation/paragraphs; without it a
                    basic fallback (sentence-case + paragraph breaks) is used.
  ACCESS_CODE       (optional)  if set, users must enter this code to use the app.
  PORT              (default 8080)
"""
import io, json, os, re, tempfile, time, urllib.parse, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from make_docx import write_docx

SUPADATA = "https://api.supadata.ai/v1"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
CHUNK_WORDS = 3500


def http_json(url, headers=None, data=None, timeout=120):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except Exception:
            body = {}
        return e.code, body


def supadata(path, **params):
    key = os.environ["SUPADATA_API_KEY"]
    return http_json(f"{SUPADATA}{path}?{urllib.parse.urlencode(params)}", {"x-api-key": key})


def fetch_transcript(url):
    st, meta = supadata("/metadata", url=url)
    title = meta.get("title") if st == 200 else None
    author = (meta.get("author") or {}).get("displayName") if st == 200 and isinstance(meta.get("author"), dict) else (meta.get("author") if st == 200 else None)
    st, data = supadata("/transcript", url=url, text="false", mode="auto")
    if st == 202 and data.get("jobId"):
        for _ in range(60):
            time.sleep(3)
            st, data = supadata(f"/transcript/{data['jobId']}")
            if st == 200 and data.get("status") in (None, "completed"):
                break
            if data.get("status") == "failed":
                raise RuntimeError("Transcript job failed.")
    if st == 401: raise RuntimeError("Supadata API key was rejected.")
    if st == 402 or st == 429: raise RuntimeError("Supadata quota reached. Try again later.")
    if st != 200: raise RuntimeError(data.get("message") or data.get("error") or f"No transcript available (HTTP {st}).")
    content = data.get("content", [])
    text = " ".join(c["text"].replace("\n", " ").strip() for c in content if c.get("text")) if isinstance(content, list) else str(content)
    text = re.sub(r"\[[^\]]*\]", " ", text)  # [Music] etc.
    text = re.sub(r"\s+", " ", text).strip()
    if not text: raise RuntimeError("Transcript was empty.")
    return title or "YouTube Transcript", author, text


PROMPT = ("Turn this raw auto-generated caption text into clean, well-punctuated prose. Add capitalization, "
          "punctuation and paragraph breaks (blank line between paragraphs). Do NOT summarize, add, or remove "
          "content; keep the speaker's words (only drop filler repetitions caused by captioning). Output plain text "
          "only: no markdown, no asterisks, no timestamps. If a clear new topic begins, you may put a short heading "
          "on its own line starting with '## '.\n\nTEXT:\n")


def gemini(chunk):
    key = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = json.dumps({"contents": [{"parts": [{"text": PROMPT + chunk}]}],
                       "generationConfig": {"temperature": 0.1}}).encode()
    for attempt in range(3):
        st, d = http_json(url, {"x-goog-api-key": key, "Content-Type": "application/json"}, body, 180)
        if st == 200:
            try:
                return d["candidates"][0]["content"]["parts"][0]["text"].strip()
            except Exception:
                pass
        time.sleep(2 * (attempt + 1))
    raise RuntimeError("Punctuation step failed (Gemini). Check GEMINI_API_KEY.")


def fallback_punctuate(text):
    words = text.split()
    out, para = [], []
    for i in range(0, len(words), 22):
        s = " ".join(words[i:i + 22]).strip()
        para.append(s[0].upper() + s[1:] + ".")
        if len(para) == 6:
            out.append(" ".join(para)); para = []
    if para: out.append(" ".join(para))
    return "\n\n".join(out)


def to_blocks(prose):
    blocks = []
    for p in re.split(r"\n\s*\n", prose):
        p = p.strip().replace("**", "")
        if not p: continue
        if p.startswith("#"):
            blocks.append(("heading", p.lstrip("# ").strip()))
        else:
            blocks.append(("paragraph", re.sub(r"\s*\n\s*", " ", p)))
    return blocks


def build_docx(url):
    title, author, text = fetch_transcript(url)
    words = text.split()
    if os.environ.get("GEMINI_API_KEY"):
        parts = [gemini(" ".join(words[i:i + CHUNK_WORDS])) for i in range(0, len(words), CHUNK_WORDS)]
        prose = "\n\n".join(parts)
    else:
        prose = fallback_punctuate(text)
    sub = f"Transcript of a video by {author}" if author else "Transcript"
    fd, path = tempfile.mkstemp(suffix=".docx"); os.close(fd)
    try:
        write_docx(path, title, sub, to_blocks(prose))
        with open(path, "rb") as f: data = f.read()
    finally:
        os.remove(path)
    return title, data


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Transcript to Word</title>
<style>body{font:16px system-ui;max-width:560px;margin:10vh auto;padding:0 20px;color:#222}
input,button{font:inherit;padding:12px;border-radius:8px;border:1px solid #bbb;width:100%;box-sizing:border-box;margin:6px 0}
button{background:#1a73e8;color:#fff;border:0;cursor:pointer}button:disabled{opacity:.6}#m{color:#555;min-height:1.5em}</style>
<h1>YouTube transcript → Word</h1>
<p>Paste a YouTube link. You'll get a clean, punctuated .docx with no timestamps.</p>
<form id=f><input id=u placeholder="https://youtu.be/..." required>
%CODE%<button id=b>Create document</button></form><p id=m></p>
<script>
f.onsubmit=async e=>{e.preventDefault();b.disabled=true;m.textContent='Working... long videos can take a minute or two.';
try{const r=await fetch('/api/docx',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({url:u.value,code:window.c?c.value:''})});
if(!r.ok){m.textContent=(await r.json()).error;}else{const bl=await r.blob();const a=document.createElement('a');
a.href=URL.createObjectURL(bl);a.download='transcript.docx';a.click();m.textContent='Done. Your download should start.';}}
catch(x){m.textContent='Network error.'}b.disabled=false}
</script>"""


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, str): body = body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz": return self._send(200, "ok", "text/plain")
        code = '<input id=c placeholder="Access code" type=password required>' if os.environ.get("ACCESS_CODE") else ""
        self._send(200, PAGE.replace("%CODE%", code), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path != "/api/docx": return self._send(404, "{}")
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(min(n, 10000)))
            ac = os.environ.get("ACCESS_CODE")
            if ac and req.get("code") != ac: return self._send(403, json.dumps({"error": "Wrong access code."}))
            url = req.get("url", "").strip()
            if not re.match(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", url):
                return self._send(400, json.dumps({"error": "Please enter a valid YouTube link."}))
            title, data = build_docx(url)
            safe = re.sub(r"[^A-Za-z0-9 _-]", "", title)[:60].strip().replace(" ", "_") or "transcript"
            self._send(200, data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                       {"Content-Disposition": f'attachment; filename="{safe}.docx"'})
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}))


if __name__ == "__main__":
    if not os.environ.get("SUPADATA_API_KEY"): raise SystemExit("Set SUPADATA_API_KEY")
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), H).serve_forever()
