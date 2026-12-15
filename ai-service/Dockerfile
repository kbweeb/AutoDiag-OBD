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
# the writer model is stored in parts (GitHub's 100 MB file limit)
RUN if ls models/writer/model.onnx.part* >/dev/null 2>&1; then \
      cat models/writer/model.onnx.part* > models/writer/model.onnx && rm models/writer/model.onnx.part*; fi
# APP_MODULE=app.writer_service:app runs the answer writer on its own (see render.yaml)
ENV APP_MODULE=app.main:app
CMD ["sh", "-c", "exec uvicorn ${APP_MODULE} --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
