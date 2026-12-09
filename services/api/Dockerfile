FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/api:/app/worker:/app/contracts
WORKDIR /app/api
COPY services/api/requirements.txt services/api/requirements.lock /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/requirements.lock
COPY services/api/ /app/api/
COPY services/worker/processor /app/worker/processor
COPY packages/contracts/ /app/contracts/
USER 10001:10001
CMD ["uvicorn", "modbackport.main:app", "--host", "0.0.0.0", "--no-access-log"]
