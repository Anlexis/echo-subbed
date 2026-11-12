#!/bin/zsh
# Sets up Echo-subbed on an Apple Silicon Mac. Run it from this folder:
#     zsh install.sh              install, or update after pulling a new version
#     zsh install.sh --check      only report whether this Mac is ready
#     zsh install.sh --uninstall  remove what the installer added
# It installs uv (if missing), the Python packages, and the models (about 3.5 GB
# to download), then creates "Echo-subbed.command", which you double-click to
# start the app. Running it again is safe: finished steps are skipped.
# Full guide: docs/INSTALL.md
set -e
cd "$(dirname "$0")"

LAUNCHER="Echo-subbed.command"
MODELS=(models--mlx-community--Qwen3-ASR-1.7B-8bit models--aidsoid--Hy-MT2-1.8B-MLX-4bit models--mlx-community--silero-vad)
CACHE="${HF_HUB_CACHE:-${HF_HOME:-$HOME/.cache/huggingface}/hub}"
NEED_GB=6        # models 3.5 GB + packages 0.7 GB + room to unpack
MIN_MACOS=14     # MLX, which runs the models, needs macOS 14 (Sonoma) or later

fail() { echo "✗ $1"; exit 1; }
ok()   { echo "✓ $1"; }

models_present() {
  for m in $MODELS; do [[ -d "$CACHE/$m/snapshots" ]] || return 1; done
}

check() {
  [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]] \
    || fail "Echo-subbed needs a Mac with Apple Silicon (M1 or later). This is $(uname -s) $(uname -m)."
  ok "Apple Silicon Mac ($(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo arm64))"

  local macos=$(sw_vers -productVersion)
  (( ${macos%%.*} >= MIN_MACOS )) \
    || fail "macOS $macos is too old: update to macOS $MIN_MACOS or later (System Settings → General → Software Update)."
  ok "macOS $macos"

  local mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
  if (( mem_gb < 16 )); then
    echo "! ${mem_gb} GB of memory: it will run, but close other apps first (the models use about 5 GB)."
  else
    ok "${mem_gb} GB of memory"
  fi

  local free_gb=$(( $(df -k "$HOME" | awk 'NR==2 {print $4}') / 1048576 ))
  if models_present; then
    ok "models already downloaded"
  elif (( free_gb < NEED_GB )); then
    fail "Only ${free_gb} GB of disk is free; about ${NEED_GB} GB is needed. Free some space and run this again."
  else
    ok "${free_gb} GB of disk free (about ${NEED_GB} GB needed)"
  fi
}

uninstall() {
  echo "Removing what the installer added to this folder…"
  rm -rf .venv "$LAUNCHER"
  ok "removed the packages (.venv) and $LAUNCHER"
  if models_present || [[ -d "$CACHE/${MODELS[1]}" ]]; then
    echo
    echo "The models (about 3.5 GB) are still in $CACHE"
    echo "Echo-subbed.app uses the same copies. To delete them too:"
    for m in $MODELS; do echo "    rm -rf \"$CACHE/$m\""; done
  fi
  echo
  echo "Your settings.json and glossary.yaml were left alone. uv was left installed."
}

case "${1:-}" in
  --check)     check; echo; echo "This Mac is ready. Run: zsh install.sh"; exit 0 ;;
  --uninstall) uninstall; exit 0 ;;
  "")          ;;
  *)           echo "Unknown option $1. Use --check, --uninstall, or nothing."; exit 1 ;;
esac

echo "Checking this Mac…"
check

export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
if ! command -v uv >/dev/null; then
  echo
  echo "Installing uv (it manages Python and the packages)…"
  if command -v brew >/dev/null; then
    brew install uv
  else
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
  command -v uv >/dev/null || fail "uv did not install. Install it by hand (https://docs.astral.sh/uv/) and run this again."
fi

echo
echo "Installing packages…"
uv sync --no-dev || fail "The packages did not install. Check the internet connection and run this again."

echo
echo "Getting the models (about 3.5 GB the first time; this is the slow step)…"
uv run --no-dev echo-subbed --setup \
  || fail "A model did not download. Check the internet connection and run this again; it continues where it stopped."

# Written here, not shipped, so macOS does not treat it as a downloaded file.
# An existing launcher is kept: you may have added options to it.
[[ -f "$LAUNCHER" ]] || cat > "$LAUNCHER" <<'LAUNCHER_BODY'
#!/bin/zsh
# Double-click to start Echo-subbed. Close this window to stop it.
# To always start with the same options, add them to the last line, for example:
#     exec uv run --no-dev echo-subbed --open --app zoom "$@"
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
exec uv run --no-dev echo-subbed --open "$@"
LAUNCHER_BODY
chmod +x "$LAUNCHER"

cat <<DONE

Done. To start: double-click "$LAUNCHER" in this folder.

The first time, macOS asks to let Terminal use the microphone: choose Allow.
For Zoom or Teams audio, sharing, and troubleshooting, see docs/INSTALL.md.
DONE
