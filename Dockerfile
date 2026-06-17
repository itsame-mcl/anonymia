FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml .
RUN pip install --no-cache-dir -e .

COPY anonymia/ anonymia/

EXPOSE 8000

CMD ["uvicorn", "anonymia.presentation.main:app", "--host", "0.0.0.0", "--port", "8000"]
