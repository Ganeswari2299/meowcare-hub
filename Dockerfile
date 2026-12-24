FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /code

COPY requirements.txt /code/

RUN pip install --no-cache-dir -r requirements.txt

COPY code/ /code/

CMD ["gunicorn", "simplelms.wsgi:application", "--bind", "0.0.0.0:8000"]