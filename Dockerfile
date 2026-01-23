# syntax=docker/dockerfile:1

# Stage 1: Builder
FROM python:3.14-slim as builder

WORKDIR /build

# Install dependencies to a custom directory
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip && \
    python -m pip install --no-cache-dir --target /install -r requirements.txt

# Stage 2: Runtime
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app:/install

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /install

# Copy application code
COPY bot/ ./bot/

# Create non-root user for security
RUN useradd -m -u 1000 appuser && \
    chown -R appuser:appuser /app /install

USER appuser

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import discord; print('Bot ready')" || exit 1

# Run the bot
CMD ["python", "-m", "bot.main"]
