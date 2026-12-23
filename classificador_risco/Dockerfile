# Imagem única (para hospedar num serviço que roda um container só, como o Render).
#
# Localmente eu uso o docker-compose, com um container por camada. Aqui junto tudo:
# o modelo é treinado no build, a API sobe só para dentro (127.0.0.1:8000) e o
# Streamlit fica exposto na porta $PORT. As camadas continuam separadas: a web app
# ainda fala com a API por HTTP.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MODEL_DIR=/home/app/srv/model/artifacts \
    API_URL=http://127.0.0.1:8000 \
    PORT=7860

# Rodo como usuário comum (UID 1000), nunca como root
RUN useradd --create-home --uid 1000 app
WORKDIR /home/app/srv

COPY --chown=app model/requirements.txt model/requirements.txt
COPY --chown=app api/requirements.txt api/requirements.txt
COPY --chown=app webapp/requirements.txt webapp/requirements.txt
RUN pip install --no-cache-dir -r model/requirements.txt -r api/requirements.txt -r webapp/requirements.txt

COPY --chown=app . .
USER app

# Treina no build: a imagem já sai com o modelo e a carteira pontuada
RUN cd model && python -m riscoar.train

EXPOSE 7860
CMD ["sh", "start.sh"]
