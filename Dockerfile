FROM python:3.12-slim

# Show print output and logs immediately
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Copied first so that packages are not installed again on every code change
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate && gunicorn config.wsgi --bind 0.0.0.0:8000"]
