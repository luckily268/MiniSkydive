"""Collect Rust dependency metadata and available license files in the staging directory."""
import json
from pathlib import Path
import subprocess

metadata = json.loads(subprocess.check_output([
    "cargo", "metadata", "--manifest-path", "host/Cargo.toml", "--locked",
    "--format-version", "1", "--filter-platform", "x86_64-pc-windows-msvc",
]))
with Path("THIRD_PARTY.txt").open("w", encoding="utf-8") as out:
    print("KuroCat 5.2.7 https://github.com/qianyiai/KuroCat/tree/2b1081afbb634d9a63bded53bd89a6b95b892764",
          "MiniSkydive uses the 3D cat and native 2D DaFeiYu engines with a custom entry and silent audio.",
          "See KUROCAT_LICENSE.txt and THREE_LICENSE.txt. Rust dependency inventory follows.", sep="\n", file=out)
    for pkg in metadata["packages"]:
        if not pkg["source"]:
            continue
        print("\n", pkg["name"], pkg["version"], pkg["license"], pkg["repository"], file=out)
        directory = Path(pkg["manifest_path"]).parent
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                print(path.read_text(encoding="utf-8", errors="replace"), file=out)
