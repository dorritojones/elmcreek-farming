FROM docker.io/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py alembic.ini ./
COPY elmcreek ./elmcreek
COPY migrations ./migrations

RUN useradd --system --uid 1001 elmcreek
USER elmcreek

CMD ["python", "bot.py"]
