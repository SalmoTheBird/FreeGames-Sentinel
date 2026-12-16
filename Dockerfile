FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data DASHBOARD_ENABLED=false
WORKDIR /app
RUN adduser --disabled-password --gecos "" --uid 10001 sentinel \
    && mkdir -p /data \
    && chown sentinel:sentinel /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
COPY sentinel ./sentinel
USER sentinel
VOLUME ["/data"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["python", "main.py"]
CMD ["run"]
