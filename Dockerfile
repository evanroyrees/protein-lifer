# The Lifer — image for a Fly.io Sprite (Sprites 2).
#
# Sprites run a container image as the whole machine, not as a short-lived
# container: the image is fixed at creation time and the root disk is durable,
# so /data survives sleeps, cold starts and host moves.
#
# Build for linux/amd64 and push with an explicit tag (Sprites refuse an
# untagged reference and refuse `:latest`):
#   docker buildx build --platform linux/amd64 -t ghcr.io/OWNER/lifer:1 --push .

FROM python:3.13-slim

# Pure stdlib app, but it talks HTTPS to InterPro/UniProt/AlphaFold/ENA/EuropePMC,
# so it needs a CA bundle. tzdata so journal dates are sane.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/opt/lifer \
    LIFER_DB=/data/lifer.sqlite \
    PORT=8080

WORKDIR /opt/lifer
COPY lifer/ /opt/lifer/lifer/
COPY web/ /opt/lifer/web/
COPY run_on_sprite.sh /opt/lifer/run_on_sprite.sh
RUN chmod +x /opt/lifer/run_on_sprite.sh && mkdir -p /data

EXPOSE 8080

# Sprites start the image's command as the Sprite's init process (init=auto).
# The HTTP server is registered separately as a Sprite *service*, so this is
# only the fallback for `docker run` locally.
CMD ["python3", "-m", "web.app"]
