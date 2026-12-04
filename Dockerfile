FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi<0.130" "uvicorn<0.40"
COPY voicedesk ./voicedesk
COPY data ./data
COPY recordings ./recordings
ENV VOICE_SERVICE=1 VOICE_DB=/app/var/voice.db
RUN mkdir -p /app/var
EXPOSE 8000
CMD ["uvicorn", "voicedesk.api:app", "--host", "0.0.0.0", "--port", "8000"]
