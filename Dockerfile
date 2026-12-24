FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi<0.130" "uvicorn<0.40" && useradd --uid 10001 --no-create-home app && mkdir -p /app/var && chown app /app/var
COPY voicedesk ./voicedesk
COPY data ./data
COPY recordings ./recordings
ENV VOICE_SERVICE=1 VOICE_DB=/app/var/voice.db PYTHONUNBUFFERED=1
USER app
VOLUME /app/var
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/readyz', timeout=3)"]
CMD ["uvicorn", "voicedesk.api:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "20"]
