# Container image: ghcr.io/dedsxc/mcp-openmemory (built via release workflow)
FROM python:3.13-alpine@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

COPY pyproject.toml ./
COPY src/ ./src/

# Non-editable install; sources are not needed at runtime.
RUN pip install --no-cache-dir . \
    && rm -rf /app/src \
    && adduser -D -u 1000 app

USER 1000:1000

EXPOSE 8000

# Stateless streamable-HTTP at /mcp
CMD ["openmemory-mcp-http"]
