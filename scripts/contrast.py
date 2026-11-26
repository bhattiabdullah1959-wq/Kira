#!/usr/bin/env python3
"""WCAG contrast check for KIRA CORE. Standard library only.

One checker, two inputs: the live CSS tokens and the design token file.

    python3 scripts/contrast.py                          # kira-core/src/theme/tokens.css
    python3 scripts/contrast.py replica/design/tokens.json
    python3 scripts/contrast.py --json                   # machine output

CSS input: RGB triplets (`--k-core-rgb: 56 246 255`), checked against the pairs
that actually appear on the panel.

JSON input: `color` role -> hex, and a `pairs` list of [fg, bg] or
[fg, bg, "ui"|"large"]. Same thresholds as the design stage: AA 4.5 body,
3.0 large text, 3.0 for UI parts and focus rings.

Exit 1 if any pair fails, so either form can gate a build.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CSS_TOKENS = ROOT / "kira-core" / "src" / "theme" / "tokens.css"

# (foreground, background, minimum, what it is) — the CSS panel's real pairs.
CSS_PAIRS = [
    ("ink", "void", 4.5, "body text on the page"),
    ("ink", "panel", 4.5, "body text on a panel"),
    ("dim", "void", 4.5, "secondary text on the page"),
    ("dim", "panel", 4.5, "secondary text on a panel"),
    ("core", "void", 4.5, "KIRA cyan labels on the page"),
    ("core", "panel", 4.5, "KIRA cyan labels on a panel"),
    ("alert", "void", 4.5, "alert text on the page"),
    ("alert", "panel", 4.5, "alert text on a panel"),
    ("warn", "panel", 4.5, "degraded service text"),
    ("good", "panel", 4.5, "healthy service text"),
    ("core", "void", 3.0, "focus ring and orb lines (non-text)"),
    ("edge", "panel", 1.3, "panel border (non-text, visibility only)"),
]

JSON_MIN = {"normal": 4.5, "large": 3.0, "ui": 3.0}


def channel(value: int) -> float:
    srgb = value / 255.0
    return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4


def luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = (channel(value) for value in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    light, dark = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def parse_css_tokens(path: pathlib.Path) -> dict[str, tuple[int, int, int]]:
    text = path.read_text(encoding="utf-8")
    tokens: dict[str, tuple[int, int, int]] = {}
    for match in re.finditer(
        r"--k-([a-z0-9-]+)-rgb:\s*([0-9]{1,3})\s+([0-9]{1,3})\s+([0-9]{1,3})", text
    ):
        tokens[match.group(1)] = tuple(int(match.group(i)) for i in (2, 3, 4))  # type: ignore[assignment]
    return tokens


def parse_hex(value: str) -> tuple[int, int, int]:
    h = value.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise ValueError(f"not a hex colour: {value!r}")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def load_json_tokens(path: pathlib.Path) -> tuple[dict[str, tuple[int, int, int]], list[tuple]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    colours = {name: parse_hex(value) for name, value in data.get("color", {}).items()}
    pairs = []
    for pair in data.get("pairs") or []:
        size = pair[2] if len(pair) > 2 else "normal"
        minimum = JSON_MIN.get(size, 4.5)
        label = f"{size} pair" if size != "normal" else "text pair"
        pairs.append((pair[0], pair[1], minimum, label))
    if not pairs:
        raise ValueError(f"{path.name} has no 'pairs' list")
    return colours, pairs


def resolve(path_arg: str | None) -> tuple[str, dict[str, tuple[int, int, int]], list[tuple]]:
    path = pathlib.Path(path_arg) if path_arg else CSS_TOKENS
    if not path.is_absolute():
        path = (pathlib.Path.cwd() / path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"cannot find {path}")
    if path.suffix == ".json":
        colours, pairs = load_json_tokens(path)
        return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), colours, pairs
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), parse_css_tokens(path), CSS_PAIRS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("tokens", nargs="?", help="tokens.css (default) or tokens.json")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    try:
        source, colours, pairs = resolve(args.tokens)
    except (OSError, ValueError) as exc:
        print(f"contrast: {exc}", file=sys.stderr)
        return 2

    missing = {name for pair in pairs for name in pair[:2]} - colours.keys()
    if missing:
        print(f"contrast: tokens missing from {source}: {sorted(missing)}", file=sys.stderr)
        return 2

    rows = []
    failures = 0
    seen: set[tuple[str, str, float]] = set()
    for fg, bg, minimum, label in pairs:
        key = (fg, bg, minimum)
        if key in seen:
            continue
        seen.add(key)
        value = round(ratio(colours[fg], colours[bg]), 2)
        ok = value >= minimum
        failures += 0 if ok else 1
        rows.append({
            "foreground": fg,
            "background": bg,
            "ratio": value,
            "minimum": minimum,
            "pass": ok,
            "label": label,
        })

    if args.json:
        print(json.dumps({"source": source, "pairs": rows, "failures": failures}, indent=2))
    else:
        for row in rows:
            mark = "PASS" if row["pass"] else "FAIL"
            print(
                f"{mark}  {row['foreground']:>13} on {row['background']:<13} "
                f"{row['ratio']:>6.2f}:1  (min {row['minimum']}:1)  {row['label']}"
            )
        print()
        print(
            f"{len(rows)} pairs from {source}: "
            + ("all pass" if failures == 0 else f"{failures} below target")
        )
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
