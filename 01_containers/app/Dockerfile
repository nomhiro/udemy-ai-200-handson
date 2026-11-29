FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py worker.py ./

# ビルドのときに --build-arg APP_VERSION=v1 で渡した値を、動いているアプリが返す
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION}

# ログをためずにすぐ出す（Container Apps・AKS のログで、すぐ見えるように）
ENV PYTHONUNBUFFERED=1
# 待ち受けるポート。App Service・Container Apps・AKS のどれでも 8000 にそろえる
ENV PORT=8000

EXPOSE 8000
# 0.0.0.0 で待ち受ける（127.0.0.1 だとコンテナーの外から届かない）
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT} app:app"]
