FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir \
        python-dotenv pandas pymysql cryptography sqlglot \
        langchain-core langchain-google-genai langchain-openai langchain-anthropic \
        fastapi uvicorn streamlit plotly pydantic pydantic-settings requests

COPY . .

EXPOSE 8000 8501

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
