# LLM Repository Packer

Create one readable Markdown snapshot of a codebase so a web-based LLM can
inspect its architecture and source files from a single upload. The packer runs
locally and does not call an LLM or send files anywhere.

## Requirements

- Python 3.10 or newer
- Git CLI, with the target directory inside a Git working tree

The packer uses only Python's standard library. Git is used to honor the target
codebase's `.gitignore` rules, including rules for files already tracked by Git.

## Use it in any codebase

Run the packer from this repository and point it at another Git project:

```powershell
python tools\repo-packer\pack_repo.py --root "D:\work\some-project"
```

Or copy the `repo-packer` folder into another project and run it from that
project's root:

```powershell
python tools\repo-packer\pack_repo.py
```

In either case, the dump is written to `<target>/.llm/repo-dump.md`. To pack
only selected paths, pass files or directories after the options:

```powershell
python tools\repo-packer\pack_repo.py --root "D:\work\some-project" src\api src\auth.py
```

The equivalent `--files` form is also supported:

```powershell
python tools\repo-packer\pack_repo.py --root "D:\work\some-project" --files src\api src\auth.py
```

When a root-level `codemap.md` (any capitalization) exists, it is included
first even for scoped dumps. Use `--codemap path\to\architecture.md` to choose
a different file. If no codemap exists, the packer inserts a small placeholder
so the directory tree and source sections are still usable.

## Share with a web-based LLM

1. Generate a full dump or a focused slice of the codebase.
2. Review `.llm/repo-dump.md`, especially any code or configuration that should
   not leave your machine.
3. Upload the Markdown file to a web-based LLM that supports file uploads, or
   paste its contents if the service requires that.
4. Ask the LLM to read the codemap and directory tree first, then investigate
   the relevant source files in the dump.

The dump is a plain-text snapshot; it does not grant an LLM access to the
original repository or keep the snapshot synchronized. Regenerate it after
code changes. A scoped dump can reduce context size and avoid sharing unrelated
files.

## Included safety and context controls

- Deterministic path ordering and a directory tree of included files.
- Git ignore rules and explicit exclusions for dependency locks, build/cache
  directories, environment files other than `.env.example`, and common binary
  or media formats.
- Best-effort detection and redaction of common API keys, bearer tokens, and
  private-key blocks. Redactions are reported on stdout; this is not a
  substitute for reviewing the dump for sensitive information.
- A summary of output path, file count, approximate token count, and the five
  largest files.

The packer never uploads the dump. Only share it with a web service if its
privacy and data-handling policies allow the codebase to be uploaded.
