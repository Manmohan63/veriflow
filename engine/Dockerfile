FROM mcr.microsoft.com/playwright/python:v1.50.0-noble

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium

COPY app ./app

RUN mkdir -p /app/artifacts /app/data

ENV PYTHONUNBUFFERED=1 \
    VERIFLOW_HOST=0.0.0.0 \
    VERIFLOW_PORT=8000 \
    VERIFLOW_HEADLESS=true

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
