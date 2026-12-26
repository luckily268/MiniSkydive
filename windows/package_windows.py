"""Build and verify a Windows x64 portable bundle and native installer on Windows.

Run with a project venv, Go on PATH, and a uv wheel installed by pip.
Pass --uv for a separate uv installation, --models for a SenseVoice cache.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

if __package__:
    from .release_version import archive_version, stamp
else:
    from release_version import archive_version, stamp

from PIL import Image
from skydive_agent.audio.asr import resolve_sensevoice_dir, ensure_sensevoice_model
from skydive_agent.audio.vad import _locate_silero_onnx

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "model.int8.onnx": "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
    "tokens.txt": "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
}


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def build(uv: Path, models: Path) -> None:
    ensure_sensevoice_model(models)
    output = ROOT / "dist" / "public"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        pkg = stage / "MiniSkydive-Windows"
        launcher = stage / "launcher"
        tracked = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "src", "plugin", "windows/launcher"], cwd=ROOT
        ).decode().split("\0")
        tracked = sorted(set(tracked) | {
            "src/skydive_agent/actions/voice_interaction.py",
            "src/skydive_agent/actions/tab_target.py",
        })
        for filename in ("MiniSkydiveKuro.exe", "KUROCAT_LICENSE.txt", "THREE_LICENSE.txt",
                         "THIRD_PARTY.txt", "WEB_INPUTS.txt"):
            asset = Path("windows/kurocat/out") / filename
            if not (ROOT / asset).is_file() or not (ROOT / asset).stat().st_size:
                raise RuntimeError(f"Run windows/kurocat/build.ps1 first. Missing {asset}")
            copy(ROOT / asset, pkg / asset)
        for filename in ("LiquidPanel.exe", "WebView2Loader.dll", "Microsoft.Web.WebView2.Core.dll",
                         "Microsoft.Web.WebView2.WinForms.dll", "LICENSE.txt"):
            asset = Path("windows/liquid/out") / filename
            if not (ROOT / asset).is_file():
                raise RuntimeError(f"Run windows/liquid/build.ps1 first. Missing {asset}")
            copy(ROOT / asset, pkg / asset)
        for name in filter(None, tracked):
            if name.startswith("windows/launcher/"):
                if name.endswith((".go", "go.mod", "go.sum")):
                    copy(ROOT / name, launcher / name.removeprefix("windows/launcher/"))
            elif name.startswith("plugin/") or name.endswith(".py"):
                copy(ROOT / name, pkg / name)
        for name in ("pyproject.toml", "config.toml", "LICENSE", "README.md", "docs/windows.zh-CN.md",
                     "windows/launch_windows.py", "windows/start_windows.bat", "windows/miniskydive_win.py",
                     "preview/liquid.html", "windows/liquid_panel.py", "windows/liquid/desktop.css",
                     "windows/liquid/desktop.js", "windows/preview.bat", "windows/companion.py", "windows/light_art.py", "windows/layered.py",
                     "windows/voiceprint_setup.py", "src/skydive_agent/audio/voiceprint.py",
                     "windows/voice_wave.py", "windows/pet_hud.py", "windows/pet_motion.py", "windows/native_pet.py", "windows/pet_protocol.py",
                     "windows/install_windows.bat", "windows/uninstall.ps1", "windows/pet_bubbles.py", "windows/account_usage.py", "src/skydive_agent/agent/planner.py",
                     "src/skydive_agent/agent/tasks.py", "src/skydive_agent/agent/policy.py", "src/skydive_agent/context/layers.py",
                     "src/skydive_agent/desktop_skills/uia_region.py",
                     "src/skydive_agent/agent/browser.py", "src/skydive_agent/agent/delivery.py",
                     "windows/install_browser.ps1", "plugin/windows-skills/playwright/package.json",
                     "plugin/windows-skills/playwright/package-lock.json", "src/skydive_agent/skill_install.py"):
            copy(ROOT / name, pkg / name)
        for feature in ("ocr", "annotate", "clipboard", "hands", "multiclick", "uia", "browser_view", "workbook_check", "playwright"):
            for entry in ("server.py", "skill.json"):
                name = f"plugin/windows-skills/{feature}/{entry}"
                copy(ROOT / name, pkg / name)
        for module in ("__init__", "vision", "clipboard", "hands", "multiclick", "uia", "browser_view", "workbook_check"):
            name = f"src/skydive_agent/desktop_skills/{module}.py"
            copy(ROOT / name, pkg / name)
        for required in ("src/skydive_agent/actions/tab_target.py", "src/skydive_agent/actions/voice_interaction.py",
                         "src/skydive_agent/windows_updates.py", "src/skydive_agent/windows_skills.py",
                         "src/skydive_agent/api/security.py", "plugin/windows-skills/reader/ocr.ps1",
                         "plugin/windows-skills/reader/skill.json", "plugin/windows-skills/reader/server.py",
                         "plugin/windows-skills/word-count/skill.json", "plugin/windows-skills/word-count/server.py"):
            if not (pkg / required).is_file():
                raise RuntimeError(f"Stage Windows source files before building: {required}")
        copy(uv, pkg / "runtime/uv.exe")
        for license_file in uv.parent.parent.rglob("uv-*.dist-info/licenses/LICENSE-*"):
            copy(license_file, pkg / "runtime" / ("uv-" + license_file.name))
        copy(ROOT / "windows/bootstrap.ps1", pkg / "runtime/bootstrap.ps1")
        copy(Path(_locate_silero_onnx()), pkg / "models/silero_vad.onnx")
        for name, expected in FILES.items():
            if digest(models / name) != expected:
                raise ValueError(f"Invalid SenseVoice model file: {name}")
            copy(models / name, pkg / "models/sensevoice" / name)
        (pkg / "assets").mkdir()
        with Image.open(ROOT / "app/Resources/AppIcon.icns") as icon:
            icon.convert("RGBA").save(pkg / "assets/MiniSkydive.ico", format="ICO")
        (pkg / "使用说明.txt").write_text(
            "请完整解压后双击 MiniSkydive.exe。首次启动需联网安装 Python 和依赖。\n"
            "点击桌宠或悬浮球展开语音条，可连续说指令。开启本地唤醒后也可说“你好，奶龙”。\n"
            "点声波返回待机。彻底关麦请右键点击“关麦”或连按两次 Esc。可在设置中关闭唤醒词。\n"
            "右键打开中文面板，点击设置配置模型和唤醒词。检查更新后点下载并重启，等待任务结束后自动安装。\n"
            "语音识别模型已内置。复杂任务可能向所选模型服务发送屏幕内容，可能产生费用。\n"
            "API 密钥保存在当前用户的本机设置中。更多说明请查看 docs/windows.zh-CN.md。",
            encoding="utf-8-sig",
        )
        def compile_go(target: Path, command: str, gui: bool = False) -> None:
            flags = "-s -w" + (" -H=windowsgui" if gui else "")
            subprocess.run(["go", "build", "-buildvcs=false", "-trimpath", "-ldflags", flags,
                            *([] if gui else ["-tags", "embed_payload"]), "-o", str(target), command],
                           cwd=launcher, check=True, env=dict(os.environ, CGO_ENABLED="0", GOARCH="amd64"))

        compile_go(pkg / "MiniSkydive.exe", "./cmd/launcher", gui=True)
        archive = stage / "MiniSkydive-Windows-x64.zip"
        installer = stage / "MiniSkydive-Windows-x64-Setup.exe"
        version = stamp(pkg, output / archive.name)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as bundle:
            for path in sorted(pkg.rglob("*")):
                if path.is_file():
                    if re.search(rb"sk-[0-9a-fA-F]{32}", path.read_bytes()):
                        raise ValueError(f"Possible API key in package: {path.name}")
                    bundle.write(path, path.relative_to(stage))
        if archive_version(archive) != version:
            raise ValueError("Unexpected portable version")
        copy(archive, launcher / "cmd/installer/payload.zip")
        compile_go(installer, "./cmd/installer")
        verify = stage / "extracted"
        subprocess.run([str(installer), "--extract-to", str(verify)], check=True)
        for path in pkg.rglob("*"):
            if path.is_file() and digest(path) != digest(verify / path.relative_to(pkg)):
                raise ValueError(f"Installer verification failed: {path.name}")
        sums = stage / "SHA256SUMS.txt"
        sums.write_text("".join(f"{digest(p)}  {p.name}\n" for p in (installer, archive)), encoding="ascii")
        print(sums.read_text())
        for file in (archive, installer, sums):
            file.replace(output / file.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uv", type=Path, default=shutil.which("uv"))
    parser.add_argument("--models", type=Path, default=resolve_sensevoice_dir())
    args = parser.parse_args()
    if not args.uv or not shutil.which("go"):
        parser.error("Go and uv are required")
    build(args.uv.resolve(), args.models.resolve())
