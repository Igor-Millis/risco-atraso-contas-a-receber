# Container de treino: roda uma vez, salva o modelo e a carteira pontuada no volume
# compartilhado e encerra.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# requirements primeiro: se só o código mudar, o Docker reaproveita a camada do pip
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.yaml .
COPY riscoar/ riscoar/
COPY data/ data/
COPY tests/ tests/

RUN useradd --create-home app && mkdir -p artifacts && chown -R app:app /app
USER app

CMD ["python", "-m", "riscoar.train"]
