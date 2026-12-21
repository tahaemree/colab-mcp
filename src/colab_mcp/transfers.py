"""Chunked file transfers over the notebook transport."""

import asyncio
import base64
import hashlib
import os
import time
from pathlib import Path, PurePosixPath

from fastmcp.dependencies import CurrentContext
from fastmcp.exceptions import ToolError
from fastmcp.server.context import Context

# Each chunk travels inside a temporary notebook cell. Multi-megabyte cells were
# observed to stall the Colab frontend and drop the connection, so stay small.
CHUNK = max(64, min(4096, int(os.environ.get("COLAB_MCP_CHUNK_KB", "512")))) * 1024


def local_path(path, folder=False):
    root = (Path.home() / "Downloads" / "ColabUploads").resolve()
    source = (root / path).resolve()
    if (
        not source.is_relative_to(root)
        or (folder and source == root)
        or not (source.is_dir() if folder else source.is_file())
    ):
        raise ToolError(f"Choose an item in {root}.")
    return source


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


async def progress(ctx, offset, total, start, initial):
    speed = (offset - initial) / max(time.monotonic() - start, 0.001)
    eta = (total - offset) / speed if speed else 0
    await ctx.report_progress(
        progress=offset,
        total=total or 1,
        message=f"{100 * offset / max(1, total):.1f}% | {speed / 1048576:.2f} MiB/s | ETA {eta:.0f}s",
    )


class Transfers:
    async def upload_file(
        self, path: str, ctx: Context = CurrentContext(), drive: bool = False
    ) -> dict:
        """Resume a file from Downloads/ColabUploads. Drive requires a mounted MyDrive. File data enters temporary cells."""
        return await self._upload(self.client(), local_path(path), ctx, drive)

    async def _upload(
        self, client, source, ctx, drive, relative=None, sync=False, replace=False
    ):
        root = "/content/drive/MyDrive/ColabUploads" if drive else "/content"
        target = root + "/" + (relative or source.name)
        digest = await asyncio.to_thread(checksum, source)
        total = source.stat().st_size
        part = target + ".upload-" + digest
        info = await self.execute(
            client,
            f"""import hashlib,json,os
from pathlib import Path
target,part=Path({target!r}),Path({part!r})
if {drive} and not Path('/content/drive/MyDrive').is_dir(): raise RuntimeError('Mount Drive first')
if not target.resolve().is_relative_to(Path({root!r}).resolve()) or target.is_symlink() or part.is_symlink(): raise ValueError('Invalid destination')
target.parent.mkdir(parents=True,exist_ok=True)
if target.exists() and not {sync}: raise FileExistsError(str(target))
def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
print(json.dumps(dict(existing=sha(target) if target.exists() else None,offset=part.stat().st_size if part.exists() else 0,prefix=sha(part) if part.exists() else None)))""",
        )
        summary = {"path": target, "size": total, "sha256": digest}
        if info["existing"] == digest:
            return dict(summary, status="unchanged")
        if info["existing"] and not replace:
            return dict(summary, status="conflict")
        offset = initial = info["offset"]
        start = time.monotonic()
        with source.open("rb") as stream:
            if offset:
                prefix = hashlib.sha256()
                while stream.tell() < offset:
                    block = stream.read(min(CHUNK, offset - stream.tell()))
                    if not block:
                        raise ToolError("Partial file is larger than source.")
                    prefix.update(block)
                if prefix.hexdigest() != info["prefix"]:
                    raise ToolError("Partial upload checksum mismatch.")
            while offset < total:
                chunk = stream.read(CHUNK)
                if not chunk:
                    raise ToolError("Local file changed.")
                encoded = base64.b64encode(chunk).decode()
                size = await self.execute(
                    client,
                    f"""import base64,json,os
with os.fdopen(os.open({part!r},os.O_WRONLY|os.O_CREAT|os.O_APPEND|getattr(os,'O_NOFOLLOW',0),0o600),'ab') as f:
    f.seek(0,2)
    if f.tell()!={offset}: raise ValueError('Stale upload offset')
    f.write(base64.b64decode({encoded!r}))
    print(json.dumps(f.tell()))""",
                )
                offset += len(chunk)
                if size != offset:
                    raise ToolError("Upload size mismatch.")
                await progress(ctx, offset, total, start, initial)
        await self.execute(
            client,
            f"""import hashlib,json,os
part,target={part!r},{target!r}
if {total}==0 and not os.path.exists(part): open(part,'xb').close()
with open(part,'rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!={digest!r}: raise ValueError('Checksum mismatch')
if {bool(info["existing"])}:
    with open(target,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!={info["existing"]!r}: raise ValueError('Destination changed')
    os.replace(part,target)
elif {drive}:
    if os.path.lexists(target): raise FileExistsError(target)
    os.rename(part,target)
else:
    os.link(part,target)
    os.unlink(part)
print(json.dumps(True))""",
        )
        return dict(summary, status="uploaded", resumed_bytes=initial)

    async def _folder(self, path, ctx, drive, replace):
        client = self.client()
        folder = local_path(path, True)
        counts = {"uploaded": 0, "unchanged": 0, "conflict": 0}
        conflicts = []
        for source in sorted(folder.rglob("*")):
            if (
                source.is_symlink()
                or not source.is_file()
                or not source.resolve().is_relative_to(folder)
            ):
                continue
            name = source.relative_to(folder.parent).as_posix()
            result = await self._upload(client, source, ctx, drive, name, True, replace)
            counts[result["status"]] += 1
            if result["status"] == "conflict":
                conflicts.append(name)
        return dict(counts, conflicts=conflicts[:50])

    async def upload_folder(
        self, path: str, drive: bool = False, ctx: Context = CurrentContext()
    ) -> dict:
        """Upload a staged folder recursively. Skip identical files and report conflicts."""
        return await self._folder(path, ctx, drive, False)

    async def sync_folder(
        self,
        path: str,
        replace: bool = False,
        drive: bool = False,
        ctx: Context = CurrentContext(),
    ) -> dict:
        """One-way upload. Set replace=true to update changed remote files. Never deletes extras."""
        return await self._folder(path, ctx, drive, replace)

    async def list_files(
        self, path: str = "/content", offset: int = 0, limit: int = 50
    ) -> dict:
        """Page through Colab files, types and byte sizes."""
        if offset < 0 or not 1 <= limit <= 200:
            raise ToolError("Invalid page.")
        return await self.execute(
            self.client(),
            f"""import json,pathlib
files=sorted(pathlib.Path({path!r}).iterdir())
print(json.dumps(dict(total=len(files),files=[dict(name=p.name,directory=p.is_dir(),size=p.lstat().st_size) for p in files[{offset}:{offset + limit}]])))""",
        )

    async def download_file(self, path: str, ctx: Context = CurrentContext()) -> dict:
        """Resume a remote file into Downloads/ColabDownloads. Never overwrites an existing file."""
        client = self.client()
        name = PurePosixPath(path).name
        if (
            name in ("", ".", "..")
            or any(c in name for c in ":/\\")
            or (hasattr(os.path, "isreserved") and os.path.isreserved(name))
        ):
            raise ToolError("Invalid filename.")
        folder = Path.home() / "Downloads" / "ColabDownloads"
        folder.mkdir(exist_ok=True, parents=True)
        dest = folder / name
        if dest.exists() or dest.is_symlink():
            raise ToolError("Destination already exists.")
        info = await self.execute(
            client,
            f"""import json,hashlib,os
with open({path!r},'rb') as f:
    print(json.dumps(dict(size=os.fstat(f.fileno()).st_size,sha256=hashlib.file_digest(f,'sha256').hexdigest())))""",
        )
        digest = info["sha256"]
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ToolError("Invalid remote digest.")
        part = folder / (".partial-" + digest)
        if part.is_symlink() or (part.exists() and part.stat().st_nlink != 1):
            raise ToolError("Unsafe partial file.")
        total = info["size"]
        start = time.monotonic()
        with part.open("ab") as stream:
            initial = stream.tell()
            while stream.tell() < total:
                data = await self.execute(
                    client,
                    f"""import json,base64
with open({path!r},'rb') as f:
    f.seek({stream.tell()})
    print(json.dumps(base64.b64encode(f.read({CHUNK})).decode()))""",
                )
                chunk = base64.b64decode(data, validate=True)
                if not chunk or len(chunk) > total - stream.tell():
                    raise ToolError("Remote file changed.")
                stream.write(chunk)
                await progress(ctx, stream.tell(), total, start, initial)
        if await asyncio.to_thread(checksum, part) != digest:
            raise ToolError("Download checksum mismatch. Inspect the partial file.")
        os.link(part, dest)
        part.unlink()
        return dict(info, path=str(dest), resumed_bytes=initial)
