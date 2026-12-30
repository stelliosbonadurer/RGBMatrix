#!/bin/sh
# Remove what deploy/album-art/install.sh installed.
set -eu

TARGET=/opt/rgb-matrix-album-art
if [ ! -e "$TARGET" ]; then
    echo "Nothing to remove."
    exit 0
fi
if [ ! -f "$TARGET/pyvenv.cfg" ]; then
    echo "album-art uninstall: $TARGET isn't the installer's environment" >&2
    exit 1
fi
sudo rm -rf -- "$TARGET"
echo "Removed $TARGET."
