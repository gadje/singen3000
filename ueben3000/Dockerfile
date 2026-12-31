FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UEBEN_DATA=/data
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 ffmpeg nodejs && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 renderer && useradd --no-log-init -u 10001 -g renderer -m renderer \
    && mkdir -p /app /data && chown renderer:renderer /data
WORKDIR /app
COPY runtime/requirements.txt runtime/requirements.txt
RUN pip install --no-cache-dir -r runtime/requirements.txt
COPY runtime/ runtime/
COPY worker.py job_format.py render_job.py native_render.py repair_job.py repair_d3.py native_repair.py dashboard.py smoke_job.py score_xml.py score_prepare.py package_player.py validate_player.mjs ./
COPY package_split.py publish_split.py validate_split.mjs drive_preview.py drive_intake.py ./
COPY site-integration/worker/ site-integration/worker/
COPY site-source/package.json site-source/package.json
COPY site-source/worker/pieces.js site-source/worker/queue.js site-source/worker/
USER renderer
ENTRYPOINT ["python", "/app/worker.py", "--data", "/data"]
CMD ["list"]
