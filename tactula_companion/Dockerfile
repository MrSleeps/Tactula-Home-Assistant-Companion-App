FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py identity_migration.py layout_copy.py layout_copy.js ha_discovery.py ha_pairing.py secure_pairing.py style.css tactula-mark.svg dashboard.js wallpapers.py wallpapers.js galleries.py galleries.js delivery.py sources.py ui.py extra_sources.py sources.js media_folders.py immich.py sounds.py sounds.js ./
EXPOSE 8099
CMD ["python", "app.py"]
