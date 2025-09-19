# Use Python 3.13 slim as base
FROM python:3.13-slim

# Set working directory
WORKDIR /app

# Install curl (needed to fetch uv)
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"

# Copy dependency files first (for caching)
COPY pyproject.toml uv.lock* ./

# Install dependencies with uv
RUN uv sync --frozen

# Copy the rest of the app
COPY . .

# Expose Flask default port
EXPOSE 4534

# Run Flask app
CMD ["uv", "run", "python", "main.py"]
