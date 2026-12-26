"""Launch the pinned Microsoft server, never npx or a model-provided command."""
from pathlib import Path
import os
import shutil
import sys

node = shutil.which("node.exe")
cli = Path(sys.prefix) / "browser-host/node_modules/@playwright/mcp/cli.js"
if not node or not cli.is_file():
    raise SystemExit("Install Node.js and run windows/install_browser.ps1 first")
os.execv(node, [node, str(cli), "--browser", "chrome", "--isolated",
                "--image-responses", "omit", "--output-dir", str(Path.cwd())])
