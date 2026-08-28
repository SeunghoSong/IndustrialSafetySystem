import base64
import json
import os
import time

import redis
from flask import Flask, request, jsonify

REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
QUEUE_KEY = os.environ.get("QUEUE_KEY", "image_queue")
QUEUE_MAXLEN = int(os.environ.get("QUEUE_MAXLEN", "100"))

app = Flask(__name__)
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0)


def _extract_image_bytes(req):
    # ESP32-CAM firmware varies: some POST raw JPEG bytes with
    # Content-Type: image/jpeg, others send multipart/form-data.
    # Support both so either firmware works without code changes here.
    if req.files:
        file_key = next(iter(req.files))
        return req.files[file_key].read()
    return req.get_data()


@app.route("/upload", methods=["POST"])
def upload():
    image_bytes = _extract_image_bytes(request)
    if not image_bytes:
        return jsonify({"error": "empty body"}), 400

    envelope = {
        "device": request.headers.get("X-Device-Id", request.remote_addr),
        "ts": time.time(),
        "image": base64.b64encode(image_bytes).decode("ascii"),
    }

    pipe = r.pipeline()
    pipe.rpush(QUEUE_KEY, json.dumps(envelope))
    # Cap the backlog so a slow/stalled inference worker can't grow the
    # queue without bound; drop oldest frames first if it overflows.
    pipe.ltrim(QUEUE_KEY, -QUEUE_MAXLEN, -1)
    pipe.execute()

    return jsonify({"status": "queued"}), 200


@app.route("/health", methods=["GET"])
def health():
    try:
        r.ping()
    except redis.RedisError:
        return jsonify({"status": "redis unavailable"}), 503
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
