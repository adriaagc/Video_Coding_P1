FROM ubuntu:24.04

# Avoid interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive

# Update package lists, install ffmpeg, and clean up apt cache to keep the image small
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

# Set the working directory for any media files mounted later
WORKDIR /media

# Configure the container to act directly as the ffmpeg executable
ENTRYPOINT ["ffmpeg"]
CMD ["-version"]