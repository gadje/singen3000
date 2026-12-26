FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UEBEN_DATA=/data
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 renderer && useradd --no-log-init -u 10001 -g renderer -m renderer \
    && mkdir -p /app /data && chown renderer:renderer /data
WORKDIR /app
COPY runtime/requirements.txt runtime/requirements.txt
RUN pip install --no-cache-dir -r runtime/requirements.txt
COPY runtime/ runtime/
COPY worker.py job_format.py render_job.py dashboard.py smoke_job.py ./
USER renderer
ENTRYPOINT ["python", "/app/worker.py", "--data", "/data"]
CMD ["list"]
