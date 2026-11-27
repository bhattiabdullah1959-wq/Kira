#!/usr/bin/env python3
"""appliance/test/mutants.py — does the suite notice when the appliance breaks?

`make check` proves the suite passes. It cannot prove the suite is *sensitive*:
delete a guard, soften a warning, invert a comparison, and a green run looks
exactly the same. Those sabotages were run by hand for every stage of this
appliance, and three of them silently did nothing — a wrong argument position, a
wrong indentation, a backtick in a command line — which reads as "not caught" and
teaches the wrong lesson. So they live here instead.

Each mutation breaks one behaviour the suite claims to cover, in a temporary copy
of the tree. Two ways to fail, both loud:

  * the suite still passes   -> the mutation is not covered, or the mutation did
                                nothing; either way the claim is wrong
  * the suite fails, but not
    in the assertion named    -> something else noticed first; the coverage claim
                                is about a specific check, and drift matters
  * the mutation does not
    change its file           -> the harness is wrong, and must not report a
                                pass it did not earn

Files are restored from the pristine tree after each mutation and the restore is
verified byte for byte, so one mutation cannot contaminate the next.

Usage: python3 appliance/test/mutants.py   (or: make -C appliance mutants)
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Files that are only read by the suite are symlinked rather than copied: kira-core
# carries its dependencies (123 MB), and copying it ten times would make this too
# slow to run. Nothing here may mutate them, and `write` below refuses to.
LINKED = ("bridge", "kira-core", "compose", "config")
COPIED = ("appliance",)
EXTRA = (".env.example",)

# One behaviour each, named after what breaks rather than which line moved, and
# naming the assertion that must be the one to notice — a mutation caught by some
# other check proves nothing about the coverage it claims.
MUTATIONS = [
    (
        "checks.sh: a stale stamp reads as ok",
        "appliance/checks.sh",
        "    *)                    printf 'stale\\t%s\\n' \"$label\" ;;",
        "    *)                    printf 'ok\\t%s\\n' \"$label\" ;;",
        "verify: bridge image predates the release",
    ),
    (
        "checks.sh: a container on the wrong image reads as ok",
        "appliance/checks.sh",
        "    status=stale",
        "    status=ok",
        "verify: container runs the previous image",
    ),
    (
        "acceptance: an unstamped image stops warning",
        "appliance/acceptance.sh",
        '    no-label) warn "$label: the image behind $container carries no source stamp',
        '    no-label) ok "$label: the image behind $container carries no source stamp',
        "acceptance: bridge image carries no stamp",
    ),
    (
        "kira verify_running: a stopped container passes",
        "appliance/kira",
        '  if [ "$state_s" = ok ]; then',
        '  if [ 1 = 1 ]; then',
        "update: container has the new image but is not up",
    ),
    (
        "kira models: a failed vision pull goes unwarned",
        "appliance/kira",
        '    || warn "vision model pull failed; camera descriptions stay unavailable"',
        "    || true",
        "models: a failed vision pull",
    ),
    (
        "kira: an unknown verb exits 0",
        "appliance/kira",
        '  *) die "usage: kira {prepare|models|update|verify}" ;;',
        "  *) exit 0 ;;",
        "kira: no subcommand prints the usage line",
    ),
    (
        "kira prepare: .env is rebuilt on every run",
        "appliance/kira",
        '  if [ ! -s "$CONF/.env" ]; then',
        "  if true; then",
        "prepare: a second run keeps secrets",
    ),
    (
        "kira update: a failed build is not fatal",
        "appliance/kira",
        '  "${compose[@]}" build || die "build failed — the running containers were left untouched; any image that did build is already tagged"',
        '  "${compose[@]}" build || true',
        "update: build fails",
    ),
    (
        "checks.sh: an unhealthy bridge reports as ok",
        "appliance/checks.sh",
        '    printf \'unhealthy\\t%s\\n\' "$(printf \'%s\' "$why"',
        '    printf \'ok\\t%s\\n\' "$(printf \'%s\' "$why"',
        "verify: the bridge answers but is unhealthy",
    ),
    (
        "checks.sh: an ownership mismatch reads as ok",
        "appliance/checks.sh",
        'if [ "$actual" = "$expected" ]; then',
        'if [ 1 = 1 ]; then',
        "verify: media directories have the wrong owner",
    ),
    (
        "checks.sh: an empty secret counts as set",
        "appliance/checks.sh",
        'if [ -n "$1" ]; then',
        "if true; then",
        "verify: a required secret is empty",
    ),
    (
        "stub docker: compose exec accepts any service",
        "appliance/test/bin/docker",
        '        [ "$svc" = ollama ] || unknown "compose exec $svc"',
        "        :  # guard removed",
        "guard: docker refuses 'compose exec -T redis",
    ),
    (
        "stub curl: any URL answers 200",
        "appliance/test/bin/curl",
        '  *) unknown "URL $url" ;;',
        "  *) : ;;",
        "guard: curl refuses 'http://127.0.0.1:9999/",
    ),
]


def digest(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def build_copy(root: str) -> None:
    for name in COPIED:
        shutil.copytree(os.path.join(REPO, name), os.path.join(root, name))
    for name in LINKED:
        os.symlink(os.path.join(REPO, name), os.path.join(root, name))
    for name in EXTRA:
        shutil.copy2(os.path.join(REPO, name), os.path.join(root, name))


def run_suite(root: str, scratch: str) -> tuple[int, str]:
    # A failing suite keeps its prepared state; point that at scratch so ten
    # mutations cannot litter /tmp, and clear it between runs.
    env = dict(os.environ, TMPDIR=scratch)
    for leftover in os.listdir(scratch):
        shutil.rmtree(os.path.join(scratch, leftover), ignore_errors=True)
    proc = subprocess.run(
        ["bash", os.path.join(root, "appliance/test/run.sh")],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return proc.returncode, (proc.stdout + proc.stderr)


def check_definitions(root: str) -> int:
    """Every entry must be sound before the first suite run.

    A mutation table is code, and it rots: a renamed line makes an entry stale, a
    reworded assertion makes its attribution wrong, and a copy-pasted tuple makes
    the harness crash. None of that may look like a covered mutation, and none of
    it is worth spending a suite run to discover.
    """
    real_root = os.path.realpath(root)
    for index, entry in enumerate(MUTATIONS):
        if len(entry) != 5 or not all(isinstance(field, str) for field in entry):
            print(f"mutants: entry {index} is malformed — want 5 strings (name, path, old, new, expect)", file=sys.stderr)
            return 2
        name, rel, old, new, expect = entry
        if not expect:
            print(f"  BROKEN  {name}: no assertion named, so a catch could be any check at all", file=sys.stderr)
            return 2
        if old == new:
            print(f"  BROKEN  {name}: the mutation changes nothing (old == new)", file=sys.stderr)
            return 2
        if not os.path.realpath(os.path.join(root, rel)).startswith(real_root + os.sep):
            print(f"  BROKEN  {name}: {rel} resolves outside the copy", file=sys.stderr)
            return 2
        with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
            if old not in fh.read():
                print(f"  BROKEN  {name}: text not found in {rel} — the mutation is stale", file=sys.stderr)
                return 2
    return 0


def main() -> int:
    work = tempfile.mkdtemp(prefix="kira-mutants.")
    root = os.path.join(work, "tree")
    scratch = os.path.join(work, "tmp")
    os.makedirs(root)
    os.makedirs(scratch)
    try:
        build_copy(root)
        broken = check_definitions(root)
        if broken:
            return broken

        code, output = run_suite(root, scratch)
        if code != 0:
            print("mutants: the unmutated copy fails, so no mutation means anything:", file=sys.stderr)
            print(output, file=sys.stderr)
            return 2
        print(f"mutants: baseline passes ({len(MUTATIONS)} mutations to try)")

        uncaught: list[str] = []
        for name, rel, old, new, expect in MUTATIONS:
            src = os.path.join(REPO, rel)
            dst = os.path.join(root, rel)
            original = digest(src)
            with open(src, encoding="utf-8") as fh:
                text = fh.read()
            with open(dst, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new, 1))
            if digest(dst) == original:
                print(f"  BROKEN  {name}: wrote {rel} back unchanged", file=sys.stderr)
                return 2

            code, output = run_suite(root, scratch)
            shutil.copyfile(src, dst)
            if digest(dst) != original:
                print(f"  BROKEN  {name}: could not restore {rel}", file=sys.stderr)
                return 2

            if code == 0:
                uncaught.append(name)
                print(f"  NOT CAUGHT  {name}")
                continue
            # The assertion that must be the one to notice. A different check
            # failing means the mutation is covered somewhere else, which is not
            # what this entry claims.
            hit = next(
                (l.strip() for l in output.splitlines() if l.strip().startswith("FAIL ") and expect in l),
                "",
            )
            if not hit:
                uncaught.append(f"{name} (not by: {expect})")
                print(f"  WRONG CHECK {name}")
                print(f"              wanted a FAIL mentioning: {expect}")
                continue
            print(f"  caught      {name}")
            print(f"              {hit}")

        if uncaught:
            print(
                f"mutants: {len(MUTATIONS) - len(uncaught)}/{len(MUTATIONS)} caught — "
                f"uncaught: {', '.join(uncaught)}",
                file=sys.stderr,
            )
            return 1
        print(f"mutants: {len(MUTATIONS)}/{len(MUTATIONS)} caught")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
