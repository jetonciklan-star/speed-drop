import io, json, os, secrets, zipfile
from pathlib import Path
from flask import Flask, request, jsonify, send_file, send_from_directory, abort

app = Flask(__name__)
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
MAX_FILES = 20
MAX_FILE_MB = 250
MAX_BODY = MAX_FILES * MAX_FILE_MB * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_BODY


def load_meta(drop_id):
    p = DATA_DIR / drop_id / "meta.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_meta(drop_id, meta):
    (DATA_DIR / drop_id / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} {unit}"
        n /= 1024


@app.post("/api/upload")
def upload():
    files = request.files.getlist("files")
    if not files:
        return jsonify(error="dosya yok"), 400
    if len(files) > MAX_FILES:
        return jsonify(error=f"en fazla {MAX_FILES} dosya"), 400
    drop_id = secrets.token_hex(4)
    d = DATA_DIR / drop_id
    d.mkdir(parents=True, exist_ok=True)
    metas, total = [], 0
    for f in files:
        raw = f.read()
        total += len(raw)
        metas.append({"name": f.filename or "dosya", "size": len(raw)})
    if len(files) == 1:
        payload_name = metas[0]["name"]
        (d / "payload").write_bytes(files[0].read() if False else b"")  # placeholder, replaced below
    # write payloads
    if len(files) == 1:
        f0 = files[0]
        f0.stream.seek(0)
        (d / "payload").write_bytes(f0.stream.read())
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                f.stream.seek(0)
                z.writestr(f.filename or "dosya", f.stream.read())
        (d / "payload").write_bytes(buf.getvalue())
        payload_name = "speed-drop.zip"
    meta = {
        "id": drop_id,
        "name": payload_name,
        "files": metas,
        "totalSize": total,
        "created": int(__import__("time").time()),
        "downloads": 0,
    }
    save_meta(drop_id, meta)
    base = os.environ.get("PUBLIC_BASE_URL") or request.host_url.rstrip("/")
    return jsonify(ok=True, id=drop_id, url=f"{base}/d/{drop_id}", name=payload_name, size=total, count=len(files))


@app.get("/d/<drop_id>")
def download(drop_id):
    meta = load_meta(drop_id)
    if not meta:
        abort(404, description="Link bulunamadi")
    p = DATA_DIR / drop_id / "payload"
    if not p.exists():
        abort(404, description="Dosya yok")
    meta["downloads"] = meta.get("downloads", 0) + 1
    save_meta(drop_id, meta)
    return send_file(p, as_attachment=True, download_name=meta["name"])


@app.get("/api/info/<drop_id>")
def info(drop_id):
    meta = load_meta(drop_id)
    if not meta:
        return jsonify(error="not found"), 404
    return jsonify(ok=True, name=meta["name"], size=meta["totalSize"], sizeHuman=human(meta["totalSize"]),
                   count=len(meta["files"]), created=meta["created"], downloads=meta["downloads"])


@app.get("/")
def home():
    return send_from_directory(Path(__file__).parent / "public", "index.html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 3000)))
