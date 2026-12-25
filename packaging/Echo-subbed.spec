# PyInstaller recipe for Echo-subbed.app. Build with packaging/build_app.sh.
# -*- mode: python -*-
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)

# MLX ships one build per macOS release and uv installs the one for this Mac,
# so the app runs on this Mac's macOS version or newer, not older.
import mlx, subprocess
_libmlx = Path(list(mlx.__path__)[0]) / "lib" / "libmlx.dylib"
_build = subprocess.run(["otool", "-l", str(_libmlx)], capture_output=True, text=True).stdout
MIN_MACOS = (re.search(r"LC_BUILD_VERSION.*?minos (\d+\.\d+)", _build, re.S) or [None, "14.0"])[1]
print(f"Echo-subbed.app will need macOS {MIN_MACOS} or later")

# mlx-audio and mlx-lm pick a model's code by name at run time, so PyInstaller
# cannot see those imports. Speech synthesis and the test suites are left out.
SKIP = (".tests", ".tts", ".sts", ".music", ".server", ".ui")
keep = lambda name: not any(part in name for part in SKIP)
hidden = (
    collect_submodules("mlx_audio", filter=keep)
    + collect_submodules("mlx_lm", filter=keep)
    + collect_submodules("mlx")
    + collect_submodules("uvicorn")
    + collect_submodules("websockets")
    + ["macloop", "sounddevice", "soundfile", "rumps", "opencc"]
)
datas = (
    [(str(ROOT / "src/echo_subbed/static"), "echo_subbed/static"), (str(ROOT / "glossary.yaml"), ".")]
    + collect_data_files("mlx_audio", excludes=["**/tests/**", "tts/**", "sts/**"])
    + collect_data_files("mlx_lm")
    + collect_data_files("mlx", includes=["**/*.metallib"])
    + collect_data_files("opencc")
    + copy_metadata("mlx-audio") + copy_metadata("mlx-lm") + copy_metadata("mlx")
    + copy_metadata("transformers") + copy_metadata("huggingface-hub") + copy_metadata("tokenizers")
)
binaries = collect_dynamic_libs("mlx") + collect_dynamic_libs("macloop")

a = Analysis(
    [str(ROOT / "packaging/launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    # Only the model-scoring scripts use these; they would add about 250 MB.
    excludes=["datasets", "pandas", "pyarrow", "sacrebleu", "lxml", "pytest", "PyObjCTest", "tkinter",
              "torch", "tensorflow", "jax", "flax", "matplotlib", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Echo-subbed", console=False,
          target_arch="arm64", upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Echo-subbed", upx=False)
app = BUNDLE(
    coll,
    name="Echo-subbed.app",
    icon=None,
    bundle_identifier="io.github.anlexis.echo-subbed",
    version=VERSION,
    info_plist={
        "CFBundleDisplayName": "Echo-subbed",
        "CFBundleShortVersionString": VERSION,
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSArchitecturePriority": ["arm64"],
        "NSHighResolutionCapable": True,
        # Without these macOS hands the app silence instead of asking.
        "NSMicrophoneUsageDescription":
            "Echo-subbed listens to the microphone to subtitle and translate what is said. "
            "The audio never leaves this Mac.",
        "NSAudioCaptureUsageDescription":
            "Echo-subbed listens to your meeting app (Zoom, Teams) to subtitle and translate it. "
            "The audio never leaves this Mac.",
    },
)
