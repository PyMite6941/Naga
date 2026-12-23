#!/bin/sh
# Installs Naga on Mac and Linux:
#   curl -fsSL https://raw.githubusercontent.com/PyMite6941/Naga/main/install.sh | sh
set -eu

main() {
    case "$(uname -s)" in
        Linux) system=linux ;;
        Darwin) system=macos ;;
        *) echo "there is no Naga for $(uname -s) yet" >&2; exit 1 ;;
    esac
    case "$(uname -m)" in
        x86_64 | amd64) kind=amd64 ;;
        arm64 | aarch64) kind=arm64 ;;
        *) echo "there is no Naga for $(uname -m) yet" >&2; exit 1 ;;
    esac
    name="naga-$system-$kind"
    from="${NAGA_DOWNLOAD:-https://github.com/PyMite6941/Naga/releases/latest/download}"
    folder="$(mktemp -d)"
    trap 'rm -rf "$folder"' EXIT
    echo "downloading Naga..."
    curl -fsSL "$from/$name" -o "$folder/$name"
    curl -fsSL "$from/checksums.txt" -o "$folder/checksums.txt"
    # Makes sure the download is whole
    cd "$folder"
    grep "  $name\$" checksums.txt > wanted.txt
    if command -v sha256sum > /dev/null; then sha256sum -c wanted.txt > /dev/null; else shasum -a 256 -c wanted.txt > /dev/null; fi
    chmod +x "$name"
    "./$name" setup
}

# At the end, so a download that stops halfway does nothing
main
