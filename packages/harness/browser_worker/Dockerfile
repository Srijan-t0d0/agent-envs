# Pin the base image so the browser worker starts from a known artifact.
FROM python:3.12-slim@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Install the matching browser runtime and make it readable to unprivileged users.
RUN pip install --no-cache-dir playwright==1.58.0 \
    && playwright install --with-deps chromium \
    && chmod -R a+rX /opt/pw-browsers \
    && rm -rf /var/lib/apt/lists/*
# Include only the worker and independent fixture; run unprivileged by default.
COPY worker.py fixture.py /opt/
USER 1000:1000
ENTRYPOINT ["python", "/opt/worker.py"]
