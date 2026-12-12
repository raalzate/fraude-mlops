# Una sola imagen para los 3 roles del ciclo MLOps:
#   API (por defecto) | entrenamiento: python -m src.train | monitoreo: python -m monitor.drift
FROM public.ecr.aws/docker/library/python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DISABLE_MLFLOW=1 \
    OMP_NUM_THREADS=1 PYTHONWARNINGS="ignore::UserWarning"
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.yml .
COPY src/ src/
COPY app/ app/
COPY monitor/ monitor/
COPY data/__init__.py data/generate_data.py data/

RUN useradd --uid 1000 --no-create-home appuser
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
# keep-alive > timeout de inactividad del ALB (60 s) para evitar 502 intermitentes
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--timeout-keep-alive", "75"]
