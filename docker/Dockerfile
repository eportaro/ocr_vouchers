FROM python:3.10-slim-bookworm

# Java no longer needed (replaced Spark with Oracle)

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code into the image (Production Ready)
COPY src/ ./src/

# Create non-root user for security (optional but good practice)
# RUN useradd -m appuser
# USER appuser

CMD ["python", "src/main.py"]
