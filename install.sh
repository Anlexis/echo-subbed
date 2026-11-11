#!/bin/zsh
# Sets up Echo-subbed on an Apple Silicon Mac. Run it once, from this folder:
#     zsh install.sh
# It installs uv (if missing), the Python packages, and the models (about 4.5 GB),
# then creates "Echo-subbed.command", which you double-click to start the app.
set -e
cd "$(dirname "$0")"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "Echo-subbed needs a Mac with Apple Silicon (M1 or later)."
  exit 1
fi

export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
if ! command -v uv >/dev/null; then
  echo "Installing uv (it manages Python and the packages)…"
  if command -v brew >/dev/null; then
    brew install uv
  else
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
fi

echo "Installing packages…"
uv sync --no-dev

echo "Getting the models (about 4.5 GB the first time)…"
uv run --no-dev echo-subbed --setup

# Written here, not shipped, so macOS does not treat it as a downloaded file.
cat > Echo-subbed.command <<'LAUNCHER'
#!/bin/zsh
# Double-click to start Echo-subbed. Close this window to stop it.
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
exec uv run --no-dev echo-subbed --open "$@"
LAUNCHER
chmod +x Echo-subbed.command

cat <<'DONE'

Done. To start: double-click "Echo-subbed.command" in this folder.

The first time, macOS asks to let Terminal use the microphone: choose Allow.
For Zoom or Teams audio, see "Zoom or Teams" in README.md.
DONE
