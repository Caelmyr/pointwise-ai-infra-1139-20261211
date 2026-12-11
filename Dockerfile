FROM python:3.11-slim
WORKDIR /glazewash
COPY src ./src
ENV PYTHONPATH=/glazewash/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 23252
CMD ["python", "-m", "glazewash", "--room", "/pressroom", "serve", "--listen", "0.0.0.0"]
