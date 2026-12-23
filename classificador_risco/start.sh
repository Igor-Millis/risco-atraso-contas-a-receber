#!/bin/sh
# Sobe a API em segundo plano e a web app na frente (usado só pela imagem única).
set -e

cd /home/app/srv/api
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 &

# Espero a API responder antes de abrir a web app; senão o primeiro visitante
# daria de cara com "não consegui conectar na API".
i=0
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/v1/health')" 2>/dev/null; do
  i=$((i+1)); [ "$i" -gt 30 ] && echo "API não subiu" && exit 1
  sleep 1
done
echo "API ok"

cd /home/app/srv/webapp
exec streamlit run app.py --server.port "${PORT}" --server.address 0.0.0.0
