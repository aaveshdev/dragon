#!/bin/bash
# Installs Dragon to ~/.dragon and adds it to PATH.
#   curl -fsSL https://dragon-lang.org/install.sh | bash
# Inside an unpacked release it installs that release and downloads nothing.
set -e
VERSION="1.9.1"
BASE_URL="https://dragon-lang.org"
RELEASE_URL="https://github.com/aaveshdev/dragon/releases/download/v$VERSION"
INSTALL_DIR="$HOME/.dragon"

echo "=========================================="
echo "    Dragon Language v$VERSION Installer"
echo "=========================================="

SOURCE=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    if [ -f "$HERE/bin/dragon" ] && [ -d "$HERE/templates" ]; then SOURCE="$HERE"; fi
fi

OS="$(uname -s)"
case "$OS" in
    Linux)  OS_NAME="Linux" ;;
    Darwin) OS_NAME="MacOS" ;;
    *)      echo "Error: Unsupported OS: $OS"; exit 1 ;;
esac

ARCH="$(uname -m)"
# A shell under Rosetta reports x86_64 on an Apple silicon Mac.
if [ "$OS_NAME" = "MacOS" ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ]; then ARCH="arm64"; fi
case "$ARCH" in
    x86_64|amd64)  ARCH_NAME="x86_64" ;;
    aarch64|arm64) ARCH_NAME="aarch64" ;;
    *)             echo "Error: Unsupported Architecture: $ARCH"; exit 1 ;;
esac

LIBC_SUFFIX=""
if [ "$OS_NAME" = "Linux" ]; then
    LIBC_SUFFIX="_gnu"
    if [ -f /etc/alpine-release ] || { command -v ldd >/dev/null 2>&1 && ldd --version 2>&1 | grep -qi musl; }; then
        echo "Error: Dragon v$VERSION has no build for musl systems such as Alpine Linux."
        echo "It works on distributions with glibc: https://dragon-lang.org/downloads"
        exit 1
    fi
fi
echo "Detected System: $OS_NAME ($ARCH_NAME)"

if [ -z "$SOURCE" ]; then
    for tool in curl unzip; do
        if ! command -v "$tool" >/dev/null 2>&1; then echo "Error: '$tool' is required to install."; exit 1; fi
    done
    FILE_NAME="Dragon_v${VERSION}_${OS_NAME}_${ARCH_NAME}${LIBC_SUFFIX}.zip"
    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_DIR"' EXIT
    echo "Downloading $FILE_NAME..."
    if ! curl -# -fL "$BASE_URL/$FILE_NAME" -o "$TMP_DIR/dragon.zip" || ! unzip -tq "$TMP_DIR/dragon.zip" >/dev/null 2>&1; then
        echo "Not on dragon-lang.org, trying GitHub..."
        curl -# -fL "$RELEASE_URL/$FILE_NAME" -o "$TMP_DIR/dragon.zip"
    fi
    echo "Extracting archive..."
    unzip -q "$TMP_DIR/dragon.zip" -d "$TMP_DIR/dragon"
    SOURCE="$TMP_DIR/dragon"
fi
if [ ! -f "$SOURCE/bin/dragon" ] || [ ! -d "$SOURCE/templates" ]; then
    echo "Error: 'bin/dragon' or 'templates' not found in the archive."
    exit 1
fi

echo "Installing to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
# Leftovers of the previous version. Downloaded packages in the same folder stay.
rm -rf "$INSTALL_DIR/app" "$INSTALL_DIR/examples"
rm -f "$INSTALL_DIR/libdragon_lib.so" "$INSTALL_DIR/libdragon_lib.dylib"
cp -R "$SOURCE/templates/." "$INSTALL_DIR/"
# Moved into place, because a running dragon cannot be written to.
cp "$SOURCE/bin/dragon" "$INSTALL_DIR/dragon.new"
chmod +x "$INSTALL_DIR/dragon.new"
mv -f "$INSTALL_DIR/dragon.new" "$INSTALL_DIR/dragon"
"$INSTALL_DIR/dragon" --version

if [ "$OS_NAME" = "MacOS" ]; then
    PROFILE_FILE="$HOME/.zshrc"
elif [ -f "$HOME/.bashrc" ]; then
    PROFILE_FILE="$HOME/.bashrc"
elif [ -f "$HOME/.zshrc" ]; then
    PROFILE_FILE="$HOME/.zshrc"
else
    PROFILE_FILE="$HOME/.profile"
fi
echo "------------------------------------------"
echo "Success! Dragon has been installed to $INSTALL_DIR"
echo "------------------------------------------"
if grep -qE '(\$HOME|~|'"$HOME"')/\.dragon[:"]' "$PROFILE_FILE" 2>/dev/null; then
    echo "Dragon is already configured in your PATH."
else
    echo "Adding Dragon to your PATH in $PROFILE_FILE..."
    printf '\n# Dragon Language\nexport PATH="%s:$PATH"\n' "$INSTALL_DIR" >> "$PROFILE_FILE"
    echo "To use it in this terminal, run: source $PROFILE_FILE"
fi
