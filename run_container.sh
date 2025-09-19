#!/bin/sh

# Stop and remove any old container
docker rm -f metadata-editor 2>/dev/null || true

# Run new container
docker run -d \
  --name metadata-editor \
  -p 4534:4534 \
  -v /var/lib/navidrome/navidrome.db:/app/navidrome.db \
  -v /mnt/ssd/media/Music:/app/Music \
  navidrome-metadata-editor
