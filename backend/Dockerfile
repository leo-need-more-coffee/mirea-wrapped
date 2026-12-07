FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 BIND_HOST=0.0.0.0
WORKDIR /app
RUN useradd --system --uid 10001 --create-home app
COPY wrapped.py gen.py /app/
COPY backend/app.py /app/backend/app.py
USER app
EXPOSE 8080
CMD ["python", "backend/app.py"]
