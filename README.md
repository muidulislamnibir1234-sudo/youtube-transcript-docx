# YouTube transcript → Word

Paste a YouTube link, get a clean punctuated `.docx` (no timestamps). Python 3.9+, no dependencies.

## Run
```
export SUPADATA_API_KEY=...   # required, from supadata.ai (free: 100 requests/month)
export GEMINI_API_KEY=...     # recommended, from aistudio.google.com (adds real punctuation)
export ACCESS_CODE=mysecret   # optional password for the page
python3 app.py                # http://localhost:8080
```
Without `GEMINI_API_KEY` a basic fallback is used (rough sentence breaks only).

## Share it
- Docker: `docker build -t transcript-app . && docker run -p 8080:8080 -e SUPADATA_API_KEY -e GEMINI_API_KEY -e ACCESS_CODE transcript-app`
- Any host that runs Docker or Python (Render, Fly.io, Railway, Cloud Run) works; set the env vars there.
- Or just zip this folder and give it to someone to run with their own keys.
