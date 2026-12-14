FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY rag/requirements.txt ./rag/requirements.txt
RUN pip install --no-cache-dir -r ./rag/requirements.txt && useradd --create-home --uid 10002 raguser
COPY --chown=raguser:raguser rag/__init__.py ./rag/__init__.py
COPY --chown=raguser:raguser rag/scripts ./rag/scripts
COPY --chown=raguser:raguser rag/src ./rag/src
COPY --chown=raguser:raguser rag/tests ./rag/tests
RUN mkdir -p /app/rag/data/raw /app/rag/data/index /app/rag/data/eval/reports && chown -R raguser:raguser /app/rag/data
USER raguser
EXPOSE 8003
CMD ["python", "-m", "rag.src.server"]
