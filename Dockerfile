FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg

# HF Spaces runs containers as UID 1000 by convention; create matching user
# so uploads/ and output/ remain writable at runtime.
RUN useradd --create-home --uid 1000 app
WORKDIR /home/app

COPY --chown=app:app requirements.txt ./
# ultranest ships a Cython sdist without prebuilt Linux wheels; install
# build-essential for pip build, then purge it to keep the final image slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && pip install -r requirements.txt \
    && apt-get purge -y --auto-remove build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY --chown=app:app . .

# Writable working dirs for per-session uploads and exported fit results.
RUN mkdir -p uploads output && chown -R app:app uploads output

USER app

# HF Spaces routes traffic to app_port declared in README (7860 here).
EXPOSE 7860

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
