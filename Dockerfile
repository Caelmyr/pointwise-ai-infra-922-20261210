FROM python:3.11-slim
WORKDIR /app
COPY src /app/src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 APP_PORT=19440 SANDCARD_ROOT=/app/var/cards
EXPOSE 19440
CMD ["python", "-m", "sandcard", "serve", "--host", "0.0.0.0"]
