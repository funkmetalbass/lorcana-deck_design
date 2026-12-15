# c6i.24xlarge is Intel x86 -> build for linux/amd64 (see deploy.sh)
FROM python:3.13-slim

WORKDIR /app

# Pure standard library: requirements.txt lists nothing, so this layer is a
# no-op today; it stays so adding a dependency later just works.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The repo: run.py, the lorcana package, card lists, decks, tools and scripts.
# .dockerignore keeps out git history, tests, notes and local run outputs.
COPY . .

# No baked args -- you vary parameters between runs. Pass them at `docker run`.
ENTRYPOINT ["python3", "./run.py"]
