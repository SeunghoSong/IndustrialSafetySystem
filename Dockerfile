FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py inference.py worker.py ./
COPY models/best.onnx ./models/best.onnx

CMD ["python", "worker.py"]