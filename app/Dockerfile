# The receiver service's Cloud Run image (DC-25, M7c). The receiver is one
# Python service with a single non-stdlib dependency (cryptography, for RS256
# JWT signing), so the image copies only app/receiver and pip-installs that
# one package — unpinned, matching CI's install (this repo keeps no lockfile),
# with the receiver contract suite exercising the JWT path against whatever
# version CI installs, so a breaking release surfaces before a rebuild deploys.
# The receiver serves on 8080 (its DC_PORT default), Cloud Run's default
# port; a non-default Cloud Run port would need DC_PORT set to match.
# GET /healthz answers 200 for probes. The entry point is the absolute file
# path: main.py puts its own folder on sys.path, so the flat sibling imports
# resolve from any working directory. The process runs as a dedicated
# non-root user: the service takes unauthenticated HTTPS, and least
# privilege inside the container mirrors the workflows' app-user wall.
FROM python:3.12-slim

COPY app/templates /app/templates
COPY app/receiver /app/receiver
# handlers.py adds ../scripts to sys.path at runtime to import map_updater.
COPY app/scripts /app/scripts
RUN pip install --no-cache-dir cryptography \
    && useradd --system --no-create-home receiver

USER receiver
CMD ["python", "/app/receiver/main.py"]
