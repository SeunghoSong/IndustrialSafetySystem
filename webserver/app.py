import json
import os
import threading
import time

import redis
from flask import Flask, Response, render_template
from supabase import create_client

REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
VIOLATION_CHANNEL = os.environ.get("VIOLATION_CHANNEL", "violations")
LATEST_FRAME_KEY = os.environ.get("LATEST_FRAME_KEY", "latest_frame")
VIOLATIONS_DIR = os.environ.get("VIOLATIONS_DIR", "/app/violations")

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
SUPABASE_BUCKET = os.environ.get("SUPABASE_BUCKET", "violations")
SUPABASE_TABLE = os.environ.get("SUPABASE_TABLE", "violations")

app = Flask(__name__)
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0)

supabase = create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None


def _upload_to_supabase(message):
    filename = message["file"]
    local_path = os.path.join(VIOLATIONS_DIR, filename)
    with open(local_path, "rb") as f:
        image_bytes = f.read()

    supabase.storage.from_(SUPABASE_BUCKET).upload(
        filename, image_bytes, {"content-type": "image/jpeg"}
    )
    public_url = supabase.storage.from_(SUPABASE_BUCKET).get_public_url(filename)

    supabase.table(SUPABASE_TABLE).insert({
        "file": filename,
        "image_url": public_url,
        "device": message.get("device"),
        "ts": message.get("ts"),
        "detections": message.get("detections"),
    }).execute()


def _subscribe_loop():
    if supabase is None:
        print("[webserver] SUPABASE_URL/KEY not set, skipping violation uploads", flush=True)
        return

    pubsub = r.pubsub()
    pubsub.subscribe(VIOLATION_CHANNEL)
    for item in pubsub.listen():
        if item["type"] != "message":
            continue
        try:
            message = json.loads(item["data"])
            _upload_to_supabase(message)
        except Exception as exc:  # keep the subscriber alive across bad/late messages
            print(f"[webserver] failed to handle violation message: {exc}", flush=True)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/stream")
def stream():
    def generate():
        while True:
            frame = r.get(LATEST_FRAME_KEY)
            if frame is not None:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                )
            time.sleep(0.1)

    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/gallery")
def gallery():
    violations = []
    if supabase is not None:
        try:
            result = (
                supabase.table(SUPABASE_TABLE)
                .select("*")
                .order("ts", desc=True)
                .limit(50)
                .execute()
            )
            violations = result.data
        except Exception as exc:
            print(f"[webserver] failed to fetch gallery: {exc}", flush=True)
    return render_template("gallery.html", violations=violations)


if __name__ == "__main__":
    threading.Thread(target=_subscribe_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=3000)
