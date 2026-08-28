FROM python:3.11-slim

# 컨테이너 로그가 실시간으로 보이도록 (없으면 print 가 버퍼에 갇힌다)
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py inference.py worker.py ./
COPY models/best.onnx ./models/best.onnx

CMD ["python", "worker.py"]
