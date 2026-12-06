#!/usr/bin/env python3
"""Create a deterministic, secret-scrubbed Markdown snapshot of a codebase."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path


EXCLUDED_DIRS = {
    ".git",
    ".llm",
    ".mypy_cache",
    ".next",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
}
LOCKFILES = {
    "cargo.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "yarn.lock",
}
BINARY_EXTENSIONS = {
    ".7z", ".avi", ".avif", ".bin", ".bmp", ".bz2", ".class", ".db",
    ".dll", ".doc", ".docx", ".dmg", ".eot", ".exe", ".flac", ".gif",
    ".gz", ".heic", ".ico", ".iso", ".jpeg", ".jpg", ".m4a", ".mkv",
    ".mov", ".mp3", ".mp4", ".odp", ".ods", ".odt", ".otf", ".pdf",
    ".png", ".ppt", ".pptx", ".psd", ".pyc", ".pyd", ".rar", ".so",
    ".sqlite", ".sqlite3", ".tar", ".ttf", ".wav", ".wasm", ".webm",
    ".webp", ".woff", ".woff2", ".xls", ".xlsx", ".zip", ".zst",
}
LANGUAGE_TAGS = {
    ".bash": "bash",
    ".c": "c",
    ".css": "css",
    ".go": "go",
    ".html": "html",
    ".ini": "ini",
    ".java": "java",
    ".js": "javascript",
    ".json": "json",
    ".jsx": "jsx",
    ".md": "markdown",
    ".ps1": "powershell",
    ".py": "python",
    ".sql": "sql",
    ".sh": "bash",
    ".toml": "toml",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".txt": "text",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
}

SECRET_PATTERNS = (
    re.compile(
        r"-----BEGIN (?:ENCRYPTED |RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"
        r".*?-----END (?:ENCRYPTED |RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
        re.DOTALL,
    ),
    re.compile(
        r"(?i)(\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|"
        r"client[_-]?secret|password|secret|token)\b\s*[:=]\s*)"
        r"(['\"]?)([A-Za-z0-9._~+/=-]{12,})(\2)"
    ),
    re.compile(
        r"(?i)\b(Bearer\s+)([A-Za-z0-9._~+/-]{16,})"
    ),
    re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|"
        r"gh[pousr]_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16})\b"
    ),
)
PLACEHOLDER_VALUES = {
    "changeme",
    "example",
    "placeholder",
    "redacted",
    "your_api_key",
    "your_token",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pack codebase text files into <root>/.llm/repo-dump.md."
    )
    parser.add_argument(
        "--root",
        default=".",
        metavar="DIR",
        help="Git working tree or subdirectory to pack (default: current directory)",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        metavar="PATH",
        help="optional files or directories to include",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        metavar="PATH",
        help="optional files or directories to include",
    )
    parser.add_argument(
        "--codemap",
        metavar="PATH",
        help="optional codemap file relative to --root (default: find root codemap.md)",
    )
    return parser.parse_args()


def resolve_scopes(args: argparse.Namespace, root: Path) -> list[Path]:
    scopes: list[Path] = []
    for raw_path in [*(args.paths or []), *(args.files or [])]:
        target = (root / raw_path).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise ValueError(f"scope is outside the repository: {raw_path}") from None
        if not target.exists():
            raise ValueError(f"scope does not exist: {raw_path}")
        scopes.append(target)
    return scopes


def codemap_path(root: Path, raw_path: str | None) -> Path | None:
    if raw_path:
        path = (root / raw_path).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            raise ValueError(f"codemap is outside the codebase: {raw_path}") from None
        if not path.is_file():
            raise FileNotFoundError(f"codemap file was not found: {raw_path}")
        return path

    for path in sorted(root.iterdir(), key=lambda item: (item.name.casefold(), item.name)):
        if path.is_file() and path.name.casefold() == "codemap.md":
            return path
    return None


def repository_files(root: Path) -> list[Path]:
    git_root_result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
        capture_output=True,
    )
    if git_root_result.returncode:
        raise ValueError(f"{root} must be inside a Git working tree")
    git_root = Path(os.fsdecode(git_root_result.stdout.strip())).resolve()

    result = subprocess.run(
        [
            "git",
            "-C", str(root),
            "ls-files",
            "--full-name",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        check=True,
        capture_output=True,
    )
    paths = sorted({
        git_root / os.fsdecode(entry)
        for entry in result.stdout.split(b"\0")
        if entry
    }, key=lambda path: (
        path.relative_to(git_root).as_posix().casefold(),
        path.relative_to(git_root).as_posix(),
    ))
    paths = [path for path in paths if root in path.parents]
    relative_paths = [
        path.relative_to(git_root).as_posix().encode("utf-8", errors="surrogateescape")
        for path in paths
    ]
    ignored_result = subprocess.run(
        ["git", "-C", str(git_root), "check-ignore", "-z", "--no-index", "--stdin"],
        input=b"\0".join(relative_paths) + (b"\0" if relative_paths else b""),
        capture_output=True,
    )
    if ignored_result.returncode not in (0, 1):
        raise subprocess.CalledProcessError(
            ignored_result.returncode,
            ignored_result.args,
            output=ignored_result.stdout,
            stderr=ignored_result.stderr,
        )
    ignored = {
        os.fsdecode(entry)
        for entry in ignored_result.stdout.split(b"\0")
        if entry
    }
    return [
        path
        for path in paths
        if path.relative_to(git_root).as_posix() not in ignored
    ]


def is_excluded(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    parts = relative.parts
    if any(part.casefold() in EXCLUDED_DIRS for part in parts[:-1]):
        return True
    name = path.name.casefold()
    if name in LOCKFILES or name == "codemap.md":
        return True
    if name.startswith(".env") and name != ".env.example":
        return True
    if path.suffix.casefold() in BINARY_EXTENSIONS:
        return True
    return False


def matches_scope(path: Path, scopes: list[Path]) -> bool:
    if not scopes:
        return True
    return any(path == scope or scope in path.parents for scope in scopes)


def redact_secrets(text: str) -> tuple[str, int]:
    count = 0
    for pattern in SECRET_PATTERNS:
        if pattern.groups >= 4:
            def replace_assignment(match: re.Match[str]) -> str:
                nonlocal count
                if match.group(3).casefold() in PLACEHOLDER_VALUES:
                    return match.group(0)
                count += 1
                return f"{match.group(1)}{match.group(2)}[REDACTED]{match.group(4)}"

            text = pattern.sub(replace_assignment, text)
        elif pattern.groups == 2:
            def replace_bearer(match: re.Match[str]) -> str:
                nonlocal count
                count += 1
                return f"{match.group(1)}[REDACTED]"

            text = pattern.sub(replace_bearer, text)
        else:
            def replace_match(match: re.Match[str]) -> str:
                nonlocal count
                count += 1
                return "[REDACTED PRIVATE KEY]"

            text = pattern.sub(replace_match, text)
    return text, count


def read_text_file(path: Path) -> str | None:
    content = path.read_bytes()
    if b"\0" in content:
        return None
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return None


def build_tree(paths: list[str]) -> str:
    tree: dict[str, dict] = {}
    for path in paths:
        node = tree
        for part in path.split("/"):
            node = node.setdefault(part, {})

    lines = ["."]

    def append_children(node: dict[str, dict], prefix: str) -> None:
        entries = sorted(
            node.items(),
            key=lambda item: (not bool(item[1]), item[0].casefold(), item[0]),
        )
        for index, (name, children) in enumerate(entries):
            last = index == len(entries) - 1
            lines.append(f"{prefix}{'`-- ' if last else '|-- '}{name}")
            if children:
                append_children(children, prefix + ("    " if last else "|   "))

    append_children(tree, "")
    return "\n".join(lines)


def code_fence(text: str) -> str:
    longest = max((len(match.group(0)) for match in re.finditer(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def render(
    codemap: str,
    codemap_name: str,
    files: list[tuple[str, str]],
    generated_codemap: bool = False,
) -> str:
    packed_paths = [codemap_name, *(path for path, _ in files)]
    codemap_notice = (
        "\n\n> No root codemap was found. This generated overview is a placeholder; "
        "use the directory tree and file sections below to navigate the codebase."
        if generated_codemap
        else ""
    )
    sections = [
        "# Repository Context\n\n"
        "Read `codemap.md` first to understand the architecture, folder layout, "
        "and core flows before inspecting the source files below.\n\n"
        "## codemap.md\n\n"
        f"{codemap}{codemap_notice}"
    ]
    if not codemap.endswith(("\n", "\r")):
        sections.append("\n")

    sections.extend(
        [
            "\n## Directory Tree\n\n```text\n"
            + build_tree(packed_paths)
            + "\n```\n",
            "\n## File Contents\n",
        ]
    )
    for relative_path, content in files:
        language = LANGUAGE_TAGS.get(Path(relative_path).suffix.casefold(), "")
        fence = code_fence(content)
        body = content if content.endswith(("\n", "\r")) else content + "\n"
        sections.append(
            f"\n## File: {relative_path}\n\n{fence}{language}\n{body}{fence}\n"
        )
    return "".join(sections)


def main() -> int:
    args = parse_args()
    root = Path(args.root).expanduser().resolve()
    output_path = root / ".llm" / "repo-dump.md"
    try:
        if not root.is_dir():
            raise NotADirectoryError(f"codebase directory does not exist: {root}")
        scopes = resolve_scopes(args, root)
        map_path = codemap_path(root, args.codemap)
        generated_codemap = map_path is None
        codemap_content = (
            "# Code Map\n\nNo root codemap.md was found."
            if generated_codemap
            else read_text_file(map_path)
        )
        if codemap_content is None:
            raise ValueError(f"codemap is not valid UTF-8 text: {map_path.name}")

        selected: list[tuple[str, str]] = []
        redactions: list[tuple[str, int]] = []
        for path in repository_files(root):
            if (
                path == map_path
                or is_excluded(path, root)
                or not path.is_file()
                or not matches_scope(path, scopes)
            ):
                continue
            text = read_text_file(path)
            if text is None:
                continue
            relative = path.relative_to(root).as_posix()
            text, redaction_count = redact_secrets(text)
            if redaction_count:
                redactions.append((relative, redaction_count))
            selected.append((relative, text))

        codemap_relative = (
            map_path.relative_to(root).as_posix() if map_path else "codemap.md"
        )
        codemap_content, map_redactions = redact_secrets(codemap_content)
        if map_redactions and map_path:
            redactions.append((codemap_relative, map_redactions))

        dump = render(codemap_content, codemap_relative, selected, generated_codemap)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="\n") as output_file:
            output_file.write(dump)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"pack-repo: {error}", file=sys.stderr)
        return 1

    for relative, count in redactions:
        print(f"WARNING: redacted {count} secret-like value(s) in {relative}")

    largest = sorted(
        [(codemap_relative, len(codemap_content)), *[(path, len(text)) for path, text in selected]],
        key=lambda item: (-item[1], item[0].casefold(), item[0]),
    )[:5]
    packed_chars = len(codemap_content) + sum(len(text) for _, text in selected)
    token_count = (packed_chars + 3) // 4
    print(f"Output: {output_path.relative_to(root).as_posix()}")
    print(f"Files packed: {len(selected) + 1}")
    print(f"Estimated tokens: ~{token_count:,} ({packed_chars:,} chars / 4)")
    print("Top 5 largest files:")
    for relative, chars in largest:
        print(f"  {relative}: ~{(chars + 3) // 4:,} tokens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
