FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml* requirements.txt* ./
RUN pip install -U pip && if [ -f requirements.txt ]; then pip install -r requirements.txt; fi || true

COPY . .
EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "info", "--reload"]

