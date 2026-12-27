# CounterBalance: a household bill and debt tracker for the tablet on your kitchen counter.
# One container = one household.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    CB_MODE=docker CB_DB=/data/counterbalance.db \
    APP_NAME=CounterBalance APP_SHORT=Counter

# openssl is only for cert/ensure_cert.sh, which makes the HTTPS certificate (the "certs" service in docker-compose.yml)
RUN apt-get update && apt-get install -y --no-install-recommends openssl && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 counterbalance && mkdir /data /tls /ca && chown counterbalance:counterbalance /data /tls /ca
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY counterbalance counterbalance
COPY run.py .
COPY cert cert

USER counterbalance
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4).status == 200 else 1)"

# One worker on purpose: SQLite is the database and a household is a handful of people.
CMD ["gunicorn", "--workers", "1", "--threads", "4", "--bind", "0.0.0.0:8080", "--access-logfile", "-", "run:app"]
