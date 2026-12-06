# Sandbox image for repository-level tasks: the upstream test suites need pytest (+ hypothesis for attrs).
# Build: docker build -t agentrt-bench-py:3.12 bench/docker
FROM python:3.12-slim
RUN pip install --no-cache-dir pytest==8.3.5 hypothesis==6.131.0 typing_extensions==4.13.2
