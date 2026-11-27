FROM python:3.11-slim
WORKDIR /app

# Copia APENAS o arquivo de requisitos da UI
COPY ui-requirements.txt ./

# Instala as dependências da UI
RUN pip install -U pip && pip install -r ui-requirements.txt

COPY . .

EXPOSE 8501
CMD ["streamlit", "run", "ui/app.py", "--server.address=0.0.0.0", "--server.port=8501"]
