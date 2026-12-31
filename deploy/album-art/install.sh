#!/bin/sh
# Install ShazamIO for Evolvi Music's album-art layer, apart from the system's Python.
#
# The visualization drops to the daemon account, which can't read a home directory,
# so the packages go under /opt. Wheels only: nothing is built or run as root here
# except pip itself. The library only ever runs as daemon. Rerunning is safe.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
TARGET=/opt/rgb-matrix-album-art

fail() {
    echo "album-art install: $*" >&2
    exit 1
}

[ "$(id -u)" -ne 0 ] || fail "run as the desktop user, not root"
if [ -e "$TARGET" ] && [ ! -f "$TARGET/pyvenv.cfg" ]; then
    fail "$TARGET exists and isn't this installer's environment"
fi

# The service's own umask is 077; daemon has to read these files.
umask 022
sudo sh -c 'umask 022 && exec "$@"' sh /usr/bin/python3 -m venv "$TARGET"
sudo sh -c 'umask 022 && exec "$@"' sh "$TARGET/bin/python" -m pip install \
    --disable-pip-version-check --no-cache-dir --no-deps --only-binary=:all: \
    -r /dev/stdin < "$SCRIPT_DIR/requirements.txt"

sudo -u daemon "$TARGET/bin/python" -I -c 'import PIL.Image, shazamio' || \
    fail "the daemon account can't load the packages"
echo "ShazamIO is installed in $TARGET. A running album-art layer finds it by itself."
