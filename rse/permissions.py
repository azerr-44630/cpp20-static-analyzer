from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path


DEFAULT_EXTENSIONS = frozenset({
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".sql", ".json",
    ".toml", ".ini", ".cfg", ".yaml", ".yml", ".md", ".txt", ".html",
    ".css", ".sh", ".env.example",
})
DEFAULT_EXCLUDED_DIRS = frozenset({
    ".git", ".venv", "venv", "node_modules", "__pycache__", "dist",
    "build", ".next", "coverage", "vendor", "target",
})
SENSITIVE_NAMES = frozenset({".env", ".env.local", ".env.production", "secrets.json"})


class ScopeViolation(ValueError):
    """Raised when a requested path is outside the explicitly allowed scope."""


@dataclass(frozen=True, slots=True)
class ReadOnlyScope:
    root: Path
    extensions: frozenset[str] = DEFAULT_EXTENSIONS
    excluded_dirs: frozenset[str] = DEFAULT_EXCLUDED_DIRS
    max_file_bytes: int = 1_000_000

    def __post_init__(self) -> None:
        raw_root = self.root.expanduser()
        if raw_root.is_symlink():
            raise ScopeViolation("scope root must not be a symlink")
        resolved = raw_root.resolve(strict=True)
        if not resolved.is_dir():
            raise ScopeViolation("scope root must be an existing directory")
        object.__setattr__(self, "root", resolved)

    def authorize(self, candidate: Path) -> Path:
        """Return a safe regular file path beneath root; reject symlink inputs."""
        raw = candidate if candidate.is_absolute() else self.root / candidate
        try:
            relative = raw.relative_to(self.root)
        except ValueError as exc:
            raise ScopeViolation("path is outside the configured repository root") from exc

        current = self.root
        for part in relative.parts:
            if part in {"", ".", ".."}:
                raise ScopeViolation("path traversal is not allowed")
            current = current / part
            if current.is_symlink():
                raise ScopeViolation("symlinks are not allowed in analysis scope")

        resolved = current.resolve(strict=True)
        if not resolved.is_relative_to(self.root):
            raise ScopeViolation("resolved path escaped the configured repository root")
        if not resolved.is_file():
            raise ScopeViolation("only regular files may be read")
        lower_name = resolved.name.lower()
        if lower_name in SENSITIVE_NAMES or lower_name.startswith(".env."):
            if lower_name != ".env.example":
                raise ScopeViolation("sensitive environment files are excluded")
        if resolved.stat().st_size > self.max_file_bytes:
            raise ScopeViolation("file exceeds the configured size limit")
        if not any(resolved.name.endswith(ext) for ext in self.extensions):
            raise ScopeViolation("file extension is not in the read allowlist")
        return resolved

    def read_bytes(self, candidate: Path) -> bytes:
        """Read an authorized file through no-follow file descriptors where supported."""
        safe_path = self.authorize(candidate)
        relative = safe_path.relative_to(self.root)
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        directory_flag = getattr(os, "O_DIRECTORY", 0)

        if os.open in os.supports_dir_fd and nofollow and directory_flag and relative.parts:
            root_fd = os.open(self.root, os.O_RDONLY | directory_flag | nofollow)
            current_fd = root_fd
            try:
                for part in relative.parts[:-1]:
                    next_fd = os.open(
                        part, os.O_RDONLY | directory_flag | nofollow,
                        dir_fd=current_fd,
                    )
                    if current_fd != root_fd:
                        os.close(current_fd)
                    current_fd = next_fd
                fd = os.open(relative.parts[-1], flags | nofollow, dir_fd=current_fd)
            finally:
                if current_fd != root_fd:
                    os.close(current_fd)
                os.close(root_fd)
        else:
            fd = os.open(safe_path, flags | nofollow)

        try:
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode):
                raise ScopeViolation("only regular files may be read")
            if metadata.st_size > self.max_file_bytes:
                raise ScopeViolation("file exceeds the configured size limit")
            chunks: list[bytes] = []
            total = 0
            while total <= self.max_file_bytes:
                chunk = os.read(fd, min(65536, self.max_file_bytes + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            if total > self.max_file_bytes:
                raise ScopeViolation("file exceeds the configured size limit")
            return b"".join(chunks)
        finally:
            os.close(fd)

    def read_text(self, candidate: Path) -> str:
        """Read UTF-8 text only after enforcing the repository scope."""
        try:
            return self.read_bytes(candidate).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ScopeViolation("file is not valid UTF-8 text") from exc

    def iter_files(self):
        """Yield allowlisted files without entering excluded or symlinked directories."""
        for directory, dirnames, filenames in os.walk(self.root, followlinks=False):
            base = Path(directory)
            dirnames[:] = sorted(
                name for name in dirnames
                if name not in self.excluded_dirs and not (base / name).is_symlink()
            )
            for filename in sorted(filenames):
                path = base / filename
                try:
                    yield self.authorize(path)
                except (ScopeViolation, OSError):
                    continue
