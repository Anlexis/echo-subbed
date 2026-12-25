#!/bin/zsh
# Builds dist/Echo-subbed.app and dist/Echo-subbed-<version>.zip on an Apple Silicon Mac.
#     zsh packaging/build_app.sh
# The app is signed ad hoc (no Apple developer account), so each Mac it is
# copied to must approve it once: see docs/INSTALL.md.
set -e
cd "$(dirname "$0")/.."

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "The app can only be built on a Mac with Apple Silicon."
  exit 1
fi

echo "Installing build tools…"
uv sync --no-dev --group app

echo "Building…"
rm -rf build dist/Echo-subbed dist/Echo-subbed.app
uv run --no-dev --group app pyinstaller --noconfirm --distpath dist --workpath build packaging/Echo-subbed.spec

APP=dist/Echo-subbed.app
# MLX looks for its Metal shaders beside the libmlx.dylib it actually loaded.
# PyInstaller can leave them somewhere else; without them the app dies on the
# first model call, so check every copy now.
found=0
while IFS= read -r lib; do
  found=1
  dir=$(dirname "$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$lib")")
  if [[ ! -f "$dir/mlx.metallib" ]]; then
    echo "Build problem: no mlx.metallib beside $lib (resolved to $dir)"
    exit 1
  fi
done < <(find "$APP" -name 'libmlx.dylib')
if [[ $found == 0 ]]; then
  echo "Build problem: libmlx.dylib is not in the app."
  exit 1
fi

echo "Signing (ad hoc)…"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
ZIP="dist/Echo-subbed-$VERSION.zip"
rm -f "$ZIP"
ditto -c -k --keepParent "$APP" "$ZIP"   # ditto keeps the signature and links intact; zip does not

echo
echo "Built:  $APP  ($(du -sh "$APP" | cut -f1))"
echo "Share:  $ZIP  ($(du -sh "$ZIP" | cut -f1))"
echo "Needs:  macOS $(plutil -extract LSMinimumSystemVersion raw "$APP/Contents/Info.plist") or later, Apple Silicon"
echo "How colleagues install it: docs/INSTALL.md"
