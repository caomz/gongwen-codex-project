"""Safe local file publication without truncating original inodes."""
from pathlib import Path
import os
import stat
import tempfile

def safe_write(path: str | Path, content: bytes, *, overwrite: bool = False) -> Path:
    """Publish a complete file without truncating any existing inode.

    A sibling temporary file is fsynced first. Overwrite replaces the directory
    entry, never the referent of a hard link; no-overwrite uses atomic hard-link
    publication (fails closed on filesystems that do not support it). Parent
    directories must be trusted: this is not a sandbox against their owner.
    """
    output = Path(path).expanduser()
    if not isinstance(content, bytes):
        raise TypeError("content必须为bytes")
    if not output.parent.is_dir():
        raise FileNotFoundError("输出目录不存在，请先创建目录")
    def check_target():
        if output.is_symlink():
            raise ValueError("拒绝写入符号链接")
        if output.exists():
            if not stat.S_ISREG(output.stat().st_mode):
                raise ValueError("输出必须为普通文件")
            if not overwrite: raise FileExistsError(output)
    check_target()
    fd, name = tempfile.mkstemp(prefix=".gongwen-", suffix=".tmp", dir=output.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        check_target()
        if overwrite:
            os.replace(temporary, output)
        else:
            # Atomic no-clobber publication; never exposes partially written bytes.
            os.link(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return output

