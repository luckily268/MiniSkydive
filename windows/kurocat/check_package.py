"""Verify the finished portable ZIP, also embedded in the native installer."""
from pathlib import Path, PurePosixPath
import zipfile


def verify(path):
    with zipfile.ZipFile(path) as archive:
        files = set(archive.namelist())
        root = "MiniSkydive-Windows/windows/"
        out = root + "kurocat/out/"
        expected = {out + name for name in (
            "MiniSkydiveKuro.exe", "KUROCAT_LICENSE.txt", "THREE_LICENSE.txt",
            "THIRD_PARTY.txt", "WEB_INPUTS.txt",
        )}
        actual = {name for name in files if name.startswith(root + "kurocat/")}
        if actual != expected:
            raise ValueError(f"Unexpected renderer inventory: {actual ^ expected}")
        for name in files:
            if "keycat" in name.lower() or PurePosixPath(name).name.lower() == "miniskydivepet.exe":
                raise ValueError(f"Obsolete pet file: {name}")
        for name in expected | {root + n for n in ("native_pet.py", "pet_protocol.py", "pet_motion.py")}:
            if not archive.getinfo(name).file_size:
                raise ValueError(f"Empty file: {name}")
        inputs = archive.read(out + "WEB_INPUTS.txt").decode().splitlines()
        if not {"src/catEngine3d.ts", "src/catEngine.ts", "src/dafeiyuRenderer.ts", "src/builtinCats.ts", "pet.ts", "pose.mjs"}.issubset(inputs):
            raise ValueError("Missing engine or driver")
        if any("keycat" in item.lower() for item in inputs):
            raise ValueError("Obsolete renderer dependency")
        if b"KuroCat Contributors" not in archive.read(out + "KUROCAT_LICENSE.txt"):
            raise ValueError("Missing KuroCat attribution")
        for frame in ("idle", "blink", "shy", "happy2"):
            if f"src/assets/dafeiyu/notail_{frame}.webp" not in inputs:
                raise ValueError("Missing whale sprite: " + frame)
        if b"dsh-pet" not in archive.read(out + "KUROCAT_LICENSE.txt"):
            raise ValueError("Missing whale attribution")
        print(f"Pet renderer verified: {len(inputs)} web inputs, renderer and notices included.")


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[2] / "dist/public/MiniSkydive-Windows-x64.zip")
