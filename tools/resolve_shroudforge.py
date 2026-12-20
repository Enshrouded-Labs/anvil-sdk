"""Resolve sigdb/shroudforge/ on game executables with Kiln's pinned offline resolver.

    python3 tools/resolve_shroudforge.py KILN EXE [EXE ...] [--out DIRECTORY]

KILN is a Kiln checkout with tools/sigport/ at the pinned revision (the workflow's checkout
works). Each EXE must match a build record by its full SHA-256; the side and Steam build come
from that record. One results file per executable goes to DIRECTORY/<side>/<sha256>.json
(default: sigdb/shroudforge/results). The executables are only read. Running it twice on the same
inputs writes the same bytes.
"""

import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True  # importing the checks must leave no __pycache__ in the checkout
from check_sigdb import ROOT, TARGETS, load, read_tree, require
from check_shroudforge import AREA, compose, declared, digest


REVISION = "502a33d88f8c7d693251302165dad6606bb2253d"
RESOLVER = "tools/sigport/sigdb_check.py"
PINS = {
    RESOLVER: "6ea49bd69258996327ac93d7ebe003360025aa99a74c3562f73a347099e995f4",
    "tools/sigport/peimg.py": "e79658c6f18da2d00008009a4a77031496d46153697da843fd5102cf41fa1232",
    "tools/sigport/must_port.py": "e141ca7b7cf719bc70d0883518b5f5b5df0fe21e430275ac3f579e9e2570307c",
}


def load_resolver(checkout):
    """Kiln's offline twin of the core's resolver. Only checked bytes reach the interpreter."""
    with TemporaryDirectory() as tmp:
        for path, expected in PINS.items():
            data = (checkout / path).read_bytes()
            require(sha256(data).hexdigest() == expected, f"expected Kiln {REVISION} {path}")
            target = Path(tmp, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        saved, modules = sys.path[:], set(sys.modules)
        try:
            return runpy.run_path(str(Path(tmp, RESOLVER)))
        finally:
            sys.path[:] = saved
            for name in set(sys.modules) - modules:
                sys.modules.pop(name)


def database(root=ROOT):
    return {Path(path): load(data, path) for path, data in read_tree(root).items()}


def identify(docs, data):
    digest_ = sha256(data).hexdigest()
    found = [side for side in TARGETS if Path("builds", side, f"{digest_}.json") in docs]
    require(len(found) == 1, f"no single build record for SHA-256 {digest_}")
    record = docs[Path("builds", found[0], f"{digest_}.json")]
    return found[0], digest_, record["steam_build"]


def witnesses(docs, side):
    out = {}
    for path, doc in docs.items():
        if path.parts[:2] == (AREA, "anchors"):
            for key, anchor in doc.get("anchors", {}).items():
                if key.startswith(f"sf:{side}:"):
                    out.update(anchor.get("witness", {}))
    return out


def resolve(kiln, docs, exe):
    data = exe.read_bytes()
    side, digest_, steam = identify(docs, data)
    composed = compose(docs, side)
    symbols, constants, features = declared(composed)
    doc = {section: dict(composed[section]) for section in ("symbols", "constants", "features")}
    image = kiln["Image"](str(exe))
    output = StringIO()
    with redirect_stdout(output):
        syms, consts, feats = kiln["Resolver"](image, doc).run()
    require(not output.getvalue(), output.getvalue().strip())
    result = {"format": 1, "side": side, "sha256": digest_, "steam_build": steam,
              "resolver": f"Kiln {REVISION} {RESOLVER}", "definitions": digest(composed),
              "symbols": {}, "constants": {}, "probes": [], "features": {}, "unresolved": {}, "witnesses": {}}
    for name in sorted(symbols):
        r = syms.get(name, {"ok": False, "error": "not captured"})
        if not r.get("ok"):
            result["unresolved"][name] = r.get("error") or "no match"
        elif name.startswith("@"):
            result["probes"].append(name)
        else:
            result["symbols"][name] = f"{r['rva']:#x}"
    for name in sorted(constants):
        r = consts.get(name, {"ok": False, "error": "not captured"})
        if r.get("ok"):
            result["constants"][name] = f"{r['value']:#x}"
        else:
            result["unresolved"][name] = r.get("error") or "no value"
    result["features"] = {name: bool(feats.get(name)) for name in sorted(features)}
    for name, expected in sorted(witnesses(docs, side).items()):
        if name in result["symbols"]:
            rva = int(result["symbols"][name], 16)
            size = len(expected.split())
            result["witnesses"][name] = " ".join(f"{b:02X}" for b in image.img[rva:rva + size])
    return side, digest_, (json.dumps(result, indent=2, sort_keys=False) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kiln", type=Path, help=f"Kiln checkout at {REVISION}")
    parser.add_argument("exe", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, default=ROOT / AREA / "results")
    args = parser.parse_args()
    try:
        kiln = load_resolver(args.kiln)
        docs = database()
        for exe in args.exe:
            side, digest_, data = resolve(kiln, docs, exe)
            target = args.out / side / f"{digest_}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            print(f"{target}: {side} {json.loads(data)['steam_build']}, "
                  f"{len(json.loads(data)['unresolved'])} unresolved")
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
