#!/bin/zsh
# Refreshes the clean new-user package on the drive from this project's code:
#   <drive>/CareerOS Installer (New Users)/
# Copies code only. Never copies profile/, output/, jobs/, .venv or dist.
set -e
setopt NULL_GLOB
cd "$(dirname "$0")/.."
PKG="$(cd .. && pwd)/CareerOS Installer (New Users)"
F="$PKG/CareerOS App Files"
mkdir -p "$F"
rsync -a --delete --exclude '__pycache__' --exclude '.pytest_cache' --exclude '.DS_Store' --exclude '._*' \
  app static packaging samples tests requirements.txt README.md "Open CareerOS.command" "Stop CareerOS.command" "$F/"
chmod +x "$PKG"/*.command "$F"/*.command "$F"/packaging/*.sh
# safety: refuse to ship anything that looks like personal data
if find "$F" \( -name '*.sqlite3' -o -name 'accounts.json' -o -name '.session_secret' -o -path '*/profile/*' -o -path '*/output/*' \) | grep -q .; then
  echo "Personal data found in the package; aborting." >&2; exit 1
fi
VER="$(date +%Y-%m-%d)"
rm -f "$PKG"/CareerOS-Installer-*.zip
STAGE="$(mktemp -d)/CareerOS Installer"
mkdir -p "$STAGE"
ditto "$F" "$STAGE/CareerOS App Files"
cp "$PKG/Install CareerOS.command" "$PKG/Uninstall CareerOS.command" "$PKG/READ ME FIRST.txt" "$STAGE/"
find "$STAGE" -name '._*' -delete
(cd "$(dirname "$STAGE")" && ditto -c -k --norsrc --keepParent "CareerOS Installer" "$PKG/CareerOS-Installer-$VER.zip")
rm -rf "$(dirname "$STAGE")"
echo "Package ready: $PKG"
ls -la "$PKG"
