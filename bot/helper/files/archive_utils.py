"""Asynchronous compression and extraction through the 7z command line."""
import asyncio
import os
import re
import shutil

_ARCHIVE_RE = re.compile(
    r"\.(zip|rar|7z|tar|gz|tgz|bz2|tbz2|xz|txz|zst|iso|cab)$|\.(zip|7z)\.001$",
    re.IGNORECASE,
)
_TARBALL_RE = re.compile(r"\.(tar\.(gz|bz2|xz|zst)|tgz|tbz2|txz)$", re.IGNORECASE)
_PERCENT_RE = re.compile(rb"(\d{1,3})%")
# Symbolic or hard links inside an archive can point at files outside the task folder.
_LINK_RE = re.compile(
    r"^(Symbolic Link = .+|Hard Link = .+|Mode = l|Attributes = (.*\s)?l[rwxsStT-]{9})",
    re.MULTILINE,
)


class ArchiveError(RuntimeError):
    pass


def is_archive(path: str) -> bool:
    return bool(_ARCHIVE_RE.search(path))


def _binary() -> str:
    for name in ("7z", "7zz"):
        if shutil.which(name):
            return name
    raise ArchiveError("7z is not installed on this server.")


def _explain(output: str) -> str:
    lower = output.lower()
    if "wrong password" in lower or "encrypted" in lower or "enter password" in lower:
        return "Wrong or missing archive password. Use -e <password>."
    if "unsupported method" in lower:
        return "Unsupported compression method (for RAR, install 7zip-rar)."
    if "no space left" in lower:
        return "Server disk is full."
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return "7z failed: " + " | ".join(lines[-4:])[-400:]


async def _run(args: list, cwd: str = None, on_percent=None) -> str:
    """Run 7z, forward its percentage, and kill it if the task is cancelled."""
    proc = await asyncio.create_subprocess_exec(
        _binary(), *args, cwd=cwd,
        stdin=asyncio.subprocess.DEVNULL,  # never hang on a password prompt
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stderr_task = asyncio.create_task(proc.stderr.read())
    output = bytearray()
    try:
        while chunk := await proc.stdout.read(4096):
            output += chunk
            if on_percent:
                del output[:-8192]  # progress output: only the tail matters
                found = _PERCENT_RE.findall(bytes(output[-64:]))
                if found:
                    await on_percent(min(int(found[-1]), 100))
        await proc.wait()
        stderr = await stderr_task
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        if not stderr_task.done():
            stderr_task.cancel()

    text = output.decode(errors="replace")
    if proc.returncode != 0:
        raise ArchiveError(_explain(text + "\n" + stderr.decode(errors="replace")))
    return text


async def _inspect(archive: str, password: str) -> int:
    """Return the unpacked size and reject archives that contain links."""
    listing = await _run(["l", "-slt", f"-p{password}", "--", archive])
    entries = listing.split("\n----------", 1)[-1]
    if _LINK_RE.search(entries):
        raise ArchiveError("Archive contains links, which are blocked for security.")
    return sum(int(size) for size in re.findall(r"^Size = (\d+)", entries, re.MULTILINE))


async def extract_archive(archive: str, out_dir: str, password: str, check_size, on_percent=None):
    """Extract into out_dir. check_size(bytes) must raise if it is too big."""
    archive = os.path.abspath(archive)
    check_size(await _inspect(archive, password))
    os.makedirs(out_dir, exist_ok=True)
    await _run(
        ["x", "-y", "-aou", "-bsp1", f"-p{password}", f"-o{os.path.abspath(out_dir)}", "--", archive],
        on_percent=on_percent,
    )
    # 7z unpacks .tar.gz in two steps: the first one only yields the .tar
    if _TARBALL_RE.search(archive):
        inner = os.listdir(out_dir)
        if len(inner) == 1 and inner[0].lower().endswith(".tar"):
            tar_path = os.path.abspath(os.path.join(out_dir, inner[0]))
            check_size(await _inspect(tar_path, ""))
            await _run(
                ["x", "-y", "-aou", "-bsp1", f"-o{os.path.abspath(out_dir)}", "--", tar_path],
                on_percent=on_percent,
            )
            os.remove(tar_path)


async def create_archive(source: str, out_path: str, password: str = "",
                         volume_size: int = 0, on_percent=None) -> list[str]:
    """Zip (or 7z, by extension) a file or a folder's contents.

    volume_size > 0 creates name.zip.001, .002, ... which 7-Zip opens directly.
    """
    source, out_path = os.path.abspath(source), os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if os.path.isdir(source):
        cwd, names = source, os.listdir(source)
    else:
        cwd, names = os.path.dirname(source), [os.path.basename(source)]
    if not names:
        raise ArchiveError("There is nothing to compress.")

    is_7z = out_path.lower().endswith(".7z")
    args = ["a", "-t7z" if is_7z else "-tzip", "-mx=1", "-spd", "-bsp1"]
    if password:
        # Note: the password is visible in the server's process list while 7z runs.
        args += [f"-p{password}", "-mhe=on" if is_7z else "-mem=AES256"]
    if volume_size:
        args.append(f"-v{volume_size}b")
    args += ["--", out_path] + [f"./{name}" for name in names]
    await _run(args, cwd=cwd, on_percent=on_percent)

    if not volume_size:
        return [out_path]
    folder, base = os.path.split(out_path)
    volume = re.compile(re.escape(base) + r"\.\d{3,}$")
    return sorted(os.path.join(folder, n) for n in os.listdir(folder) if volume.match(n))


def list_files(folder: str) -> list[str]:
    """Regular files only, in natural order. Links are never followed."""
    found = []
    for root, _dirs, files in os.walk(folder, followlinks=False):
        for name in files:
            path = os.path.join(root, name)
            if os.path.isfile(path) and not os.path.islink(path):
                found.append(path)
    return sorted(found, key=lambda p: [
        int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p)
    ])
