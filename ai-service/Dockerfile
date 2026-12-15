# AI service for Render (free plan: 512 MB RAM, 0.1 CPU). Runs the trained diagnosis models and the
# fine-tuned RAG retriever + writer with onnxruntime only (no PyTorch in the image).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements-deploy.txt .
RUN pip install -r requirements-deploy.txt
COPY app app
COPY data data
COPY models models
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
