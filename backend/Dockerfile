FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-dev.txt
COPY app ./app
COPY tests ./tests
COPY pytest.ini ./
COPY scripts ./scripts
RUN useradd --create-home appuser
USER appuser
EXPOSE 8000
# --workers 1: un solo proceso con hilos; las transacciones concurrentes se
# atienden en paralelo con el pool de hilos de FastAPI.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
