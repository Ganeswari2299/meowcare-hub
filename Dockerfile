FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /code

COPY requirements.txt /code/

RUN pip install --no-cache-dir -r requirements.txt

COPY code/ /code/

CMD ["sh", "-c", "python manage.py collectstatic --noinput && python manage.py migrate && gunicorn simplelms.wsgi:application --bind 0.0.0.0:${PORT:-10000}"]