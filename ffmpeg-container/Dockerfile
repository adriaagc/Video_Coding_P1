# syntax=docker/dockerfile:1

FROM alpine:3.21

# Install ffmpeg and create non-root user matching the API container (UID/GID 10001)
RUN apk add --no-cache ffmpeg && \
    addgroup -g 10001 -S appgroup && \
    adduser -u 10001 -S -G appgroup -H -s /sbin/nologin appuser && \
    mkdir -p /media && \
    chown -R 10001:10001 /media

WORKDIR /media

USER 10001:10001

ENTRYPOINT ["ffmpeg"]
CMD ["-version"]