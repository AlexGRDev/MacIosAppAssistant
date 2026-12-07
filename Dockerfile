FROM python:3.12-slim

WORKDIR /app

COPY server.py patch.py ./
COPY static/ static/

ENV HOST=0.0.0.0 \
    PORT=8080 \
    OUT=/output

EXPOSE 8080
VOLUME /output

CMD ["python3", "server.py"]
