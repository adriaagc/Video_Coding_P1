# AI Infrastructure Review

To make our Docker setup lighter, safer, and cleaner, we reviewed our Dockerfiles and `docker-compose.yml` focusing on image size, running as root, layer caching, secrets, and general container reliability. Below is a summary of the changes we accepted and one suggestion we decided to skip.

---

## Accepted Changes

### 1. API `Dockerfile` (and `requirements.txt`)
* **Lighter OpenCV dependency:** We replaced `opencv-python` with `opencv-python-headless` in `requirements.txt`. Because the API never opens GUI windows, this let us remove the `apt-get` step that installed `libgl1` and `libglib2.0-0`, saving a lot of space.
* **Multi-stage build:** We split the `Dockerfile` into three stages (`builder`, `test`, and `runtime`). This keeps our final production image lean because test files (`tests/`, `pytest.ini`) are not copied into the `runtime` stage, while still letting us build the `test` stage whenever we want to run `pytest`.
* **Non-root user:** Instead of running the server as `root`, we created a dedicated non-root user (`appuser` with UID/GID `10001`). That way, if an uploaded image ever triggers a bug in a library, the attacker does not get root access inside the container.
* **Cleaner and more reproducible:** We removed old commented-out lines, pinned the base image to `python:3.12-slim-bookworm`, and added a `HEALTHCHECK` that pings `/health`.

### 2. `ffmpeg-container/Dockerfile`
* **Much smaller base image:** We switched from `ubuntu:24.04` to `alpine:3.21` and installed `ffmpeg` with `apk add --no-cache`. This cut the image size down significantly (from several hundred MB to around 100 MB) while still keeping `/bin/sh` for `worker.sh`.
* **Matching non-root user:** We created the exact same non-root user (`10001:10001`) and gave it ownership of `/media`. Using the same UID/GID in both containers is important so `api` and `ffmpeg` can both read and write job files in the shared volume without running into permission errors.

### 3. `docker-compose.yml`
* **Better startup order:** Previously, `depends_on: [ffmpeg]` only waited for the container to start, not for `worker.sh` to actually be running. We added `healthcheck` blocks to both services and set `condition: service_healthy` so `api` waits until the worker is ready.
* **Localhost-only port:** We changed the port mapping from `"8000:8000"` to `"127.0.0.1:8000:8000"` so the API is only accessible from our own machine instead of everyone on the local Wi-Fi.
* **Container hardening:** We set `read_only: true` on both containers (with `/tmp` mounted as `tmpfs`), dropped all Linux capabilities (`cap_drop: [ALL]`), and enabled `no-new-privileges:true`.
* **Resource limits & restarts:** We added `mem_limit` and `cpus` caps so a huge image upload cannot freeze the host computer, and added `restart: unless-stopped` to the `api` service to match `ffmpeg`.

### 4. `.dockerignore`
* **Faster builds and no leaked secrets:** We added a `.dockerignore` file to exclude `.git`, `.venv`, `__pycache__`, sample images, and sensitive files (like `.env`, `*.pem`, `*.key`) so they never get sent to Docker or accidentally baked into an image.

---

## Rejected Suggestion

### Suggestion: Replace the shared `/media` volume and `worker.sh` polling loop with Redis + Celery
* **Why we did not accept it:** Even though a message queue like Redis with Celery is the standard way to handle background jobs in large production systems, it is overkill for this practice project. Adding a third container (Redis) and rewriting the worker in Python would make the setup much more complex and heavier to run. Our current shared volume + `worker.sh` approach is simple, easy to debug, and already passes all 136 tests reliably.