#!/usr/bin/env python3
"""Stage a clean Docker build context for a marketdata Python image.

Parses COPY directives in the component's Dockerfile, locates every referenced
script uniquely under manifests/, copies Dockerfile + requirements.lock +
scripts into <out_dir>, and writes SHA256SUMS for traceability.

Usage:
    python3 ops-tools/stage-image-context.py <light|data|openbb|ml|telegram> <out_dir>
"""

import hashlib
import pathlib
import re
import shutil
import sys

DOCKERFILES = {
    "light": pathlib.Path("manifests/images/light/Dockerfile"),
    "data": pathlib.Path("manifests/images/data/Dockerfile"),
    "openbb": pathlib.Path("manifests/images/openbb/Dockerfile"),
    "ml": pathlib.Path("manifests/images/ml/Dockerfile"),
    "telegram": pathlib.Path("manifests/telegram/Dockerfile"),
}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_copied_files(dockerfile: pathlib.Path) -> list[str]:
    joined = re.sub(r"\\\n", " ", dockerfile.read_text())
    files: list[str] = []
    for raw_line in joined.splitlines():
        line = raw_line.strip()
        if not line.startswith("COPY "):
            continue
        parts = line.split()[1:]
        if len(parts) < 2:
            continue
        # Strip optional --from=... / --chown=... flags
        sources = [p for p in parts[:-1] if not p.startswith("--")]
        files.extend(sources)
    return files


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in DOCKERFILES:
        print(
            f"Usage: {sys.argv[0]} <{'|'.join(DOCKERFILES)}> <out_dir>",
            file=sys.stderr,
        )
        return 2

    component = sys.argv[1]
    out_dir = pathlib.Path(sys.argv[2])
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    dockerfile = repo_root / DOCKERFILES[component]
    df_dir = dockerfile.parent

    if not dockerfile.is_file():
        print(f"ERROR: Dockerfile not found: {dockerfile}", file=sys.stderr)
        return 1

    # Index files under manifests/ (primary) and ops-tools/ (fallback, e.g. ml1.py, ml3.py).
    manifest_by_name: dict[str, list[pathlib.Path]] = {}
    for p in sorted((repo_root / "manifests").rglob("*")):
        if p.is_file():
            manifest_by_name.setdefault(p.name, []).append(p)

    ops_by_name: dict[str, list[pathlib.Path]] = {}
    for p in sorted((repo_root / "ops-tools").rglob("*")):
        if p.is_file():
            ops_by_name.setdefault(p.name, []).append(p)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(dockerfile, out_dir / "Dockerfile")

    copied: list[pathlib.Path] = [out_dir / "Dockerfile"]
    for name in parse_copied_files(dockerfile):
        local_candidate = df_dir / name
        if local_candidate.is_file():
            src = local_candidate
        else:
            matches = manifest_by_name.get(name) or ops_by_name.get(name) or []
            if len(matches) == 0:
                print(
                    f"ERROR: '{name}' (from {dockerfile}) not found under manifests/ or ops-tools/",
                    file=sys.stderr,
                )
                return 1
            if len(matches) > 1:
                rels = [str(m.relative_to(repo_root)) for m in matches]
                print(f"ERROR: ambiguous '{name}': {rels}", file=sys.stderr)
                return 1
            src = matches[0]
        dst = out_dir / name
        shutil.copy2(src, dst)
        copied.append(dst)

    sums = [f"{sha256_file(p)}  {p.name}" for p in sorted(copied, key=lambda x: x.name)]
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print(f"Staged {len(copied)} files for '{component}' into {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
