# ==============================================================================
# Dockerfile for running Python MCP Server on Azure Container Apps (ACA)
# ==============================================================================

# Use an official, lightweight Python runtime as a parent image
FROM python:3.12-slim

# Prevent Python from writing .pyc files and enable unbuffered output
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MCP_TRANSPORT=sse \
    PORT=8080

# Set the working directory inside the container
WORKDIR /app

# Install system dependencies if required (pure Python modules do not need build-essential)
# RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

# Copy the requirements file and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application source code files
COPY database.py server.py .env.template ./

# Expose port 8080 (matching default container port)
EXPOSE 8080

# Start the MCP server using python.
# Environment variables will override defaults to use SSE transport.
CMD ["python", "server.py"]
