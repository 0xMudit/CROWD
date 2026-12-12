FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md alembic.ini ./
COPY backend ./backend
ARG INSTALL_TARGET=.
RUN pip install --no-cache-dir "$INSTALL_TARGET"
ENV PYTHONPATH=/app/backend
EXPOSE 8000
CMD ["uvicorn", "crowd.main:app", "--host", "0.0.0.0", "--port", "8000"]
