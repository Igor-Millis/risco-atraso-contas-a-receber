# API de risco. O modelo NÃO vai dentro da imagem: ele chega pelo volume que o
# container de treino preenche. Assim, retreinar com uma base nova não exige rebuild da API.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MODEL_DIR=/app/artifacts

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY tests/ tests/

RUN useradd --create-home app && mkdir -p artifacts && chown -R app:app /app
USER app

EXPOSE 8000
# healthcheck com o próprio Python: não preciso instalar curl na imagem slim
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/v1/health').status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
