"""Workspace files: seed them, read them from a frozen desktop, grade them exactly."""

import tarfile
from collections.abc import Mapping
from io import BytesIO
from typing import Any

MAX_FILE = 16384
MAX_TREE = 1024 * 1024

# Relative POSIX path -> file bytes, or None for a directory.
Tree = Mapping[str, bytes | None]

# The desktop is frozen. The reader cannot write through either descriptor.
READ_FILE = r"""import io,os,stat,sys,tarfile
root=os.open('/proc/1/root/workspace',os.O_RDONLY|os.O_DIRECTORY)
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
 try: fd=os.open('note.txt',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=root)
 except FileNotFoundError: fd=None
 except OSError: raise ValueError('unsafe source file')
 if fd is not None:
  with os.fdopen(fd,'rb') as file:
   info=os.fstat(file.fileno())
   if not stat.S_ISREG(info.st_mode) or info.st_size>16384: raise ValueError('unsafe type or size')
   data=file.read(16385)
   if len(data)>16384 or len(data)!=info.st_size: raise ValueError('unstable or oversized file')
   item=tarfile.TarInfo('note.txt'); item.size=len(data)
   archive.addfile(item,io.BytesIO(data))
os.close(root)
"""

# The same frozen, read-only view of every entry. Links and devices are reported by
# type, never followed.
READ_TREE = r"""import io,os,stat,sys,tarfile
count=total=0
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
 def walk(fd,prefix,depth):
  global count,total
  if depth>8: raise ValueError('too deep')
  for name in sorted(os.listdir(fd)):
   count+=1
   if count>300: raise ValueError('too many entries')
   info=os.stat(name,dir_fd=fd,follow_symlinks=False)
   item=tarfile.TarInfo(prefix+name)
   if stat.S_ISDIR(info.st_mode):
    item.type=tarfile.DIRTYPE; archive.addfile(item)
    child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
    walk(child,prefix+name+'/',depth+1); os.close(child)
   elif stat.S_ISREG(info.st_mode):
    total+=info.st_size
    if total>524288: raise ValueError('workspace too large')
    with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd),'rb') as file: data=file.read(524289)
    if len(data)!=info.st_size: raise ValueError('unstable file')
    item.size=len(data); archive.addfile(item,io.BytesIO(data))
   else:
    item.type=tarfile.FIFOTYPE; archive.addfile(item)
 root=os.open('/proc/1/root/workspace',os.O_RDONLY|os.O_DIRECTORY)
 walk(root,'',0)
 os.close(root)
"""


class MissingDesktopFile(ValueError):
    pass


def grade_archive(data: bytes, expected: bytes) -> dict[str, Any]:
    """Only an exact single regular file; do not extract or execute guest content."""
    if len(data) > 65536:
        raise ValueError("archive too large")
    with tarfile.open(fileobj=BytesIO(data), mode="r:") as archive:
        members = archive.getmembers()
        if not members:
            raise MissingDesktopFile("file missing from frozen workspace")
        if len(members) != 1:
            raise ValueError("unexpected archive entries")
        member = members[0]
        if member.name != "note.txt" or not member.isfile() or member.size > MAX_FILE:
            raise ValueError("unexpected file path/type/size")
        file = archive.extractfile(member)
        assert file is not None
        content = file.read(MAX_FILE + 1)
    return {
        "pass": content == expected,
        "source": "independent_host_bytes",
        "bytes": len(content),
        "content_utf8": content.decode("utf-8", errors="strict"),
    }


def tree_archive(tree: Tree) -> bytes:
    """A tar of the starting workspace, unpacked by the guest user before startup."""
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for path in sorted(tree):
            content = tree[path]
            item = tarfile.TarInfo(path)
            item.uid = item.gid = 1000
            item.mtime = 1_793_448_000  # Fixed, so file dates never vary by attempt.
            if content is None:
                item.type, item.mode = tarfile.DIRTYPE, 0o755
                archive.addfile(item)
            else:
                item.size, item.mode = len(content), 0o644
                archive.addfile(item, BytesIO(content))
    return buffer.getvalue()


def grade_tree(data: bytes, expected: Tree) -> dict[str, Any]:
    """The whole final workspace must equal the expected paths, types and bytes."""
    if len(data) > MAX_TREE:
        raise ValueError("archive too large")
    actual: dict[str, bytes | None] = {}
    irregular = []
    with tarfile.open(fileobj=BytesIO(data), mode="r:") as archive:
        for member in archive.getmembers():
            if member.name in actual or member.name in irregular:
                raise ValueError("duplicate archive entry")
            if member.isdir():
                actual[member.name] = None
            elif member.isfile():
                file = archive.extractfile(member)
                assert file is not None
                actual[member.name] = file.read()
            else:  # A link or device is never what a task asked for.
                irregular.append(member.name)
    missing = sorted(set(expected) - set(actual))
    unexpected = sorted([*(set(actual) - set(expected)), *irregular])
    changed = sorted(
        path for path in set(actual) & set(expected) if actual[path] != expected[path]
    )
    return {
        "pass": not (missing or unexpected or changed),
        "source": "independent_host_tree",
        "entries": len(actual) + len(irregular),
        "missing": missing,
        "unexpected": unexpected,
        "changed": changed,
    }
