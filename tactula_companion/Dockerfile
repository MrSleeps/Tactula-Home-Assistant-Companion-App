FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ha_discovery.py ha_pairing.py secure_pairing.py style.css dashboard.js ./
EXPOSE 8099
CMD ["python", "app.py"]
