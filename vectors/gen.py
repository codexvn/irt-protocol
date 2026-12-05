#!/usr/bin/env python3
"""Generate IRT conformance vectors.

Outputs one JSON file per scheme under this directory. Every vector carries
base and target; schemes with a reference encoder in this script also carry
`encoded`, the delta bytes an implementation must be able to decode.

Run:  python vectors/gen.py
"""

import base64
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def filler(n: int, seed: int) -> bytes:
    """Deterministic non-periodic bytes so every block hashes differently."""
    x = seed
    out = bytearray()
    for _ in range(n):
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        out.append(x & 0xFF)
    return bytes(out)


def llm_body(turns: int, head: bytes = b'{"model":"m","stream":true,"input":[') -> bytes:
    """A JSON-shaped body that grows at the tail, like an LLM conversation."""
    parts = [head]
    for i in range(turns):
        parts.append(b'{"role":"user","content":"' + filler(2000, seed=i + 7).hex().encode() + b'"},')
        parts.append(b'{"role":"assistant","content":"' + filler(1500, seed=i + 99).hex().encode() + b'"},')
    parts.append(b"]}")
    return b"".join(parts)


# ------------------------------------------------------------ vectors

def build_cases():
    big = filler(16 * 1024, seed=1)
    b40, b41, b39 = llm_body(40), llm_body(41), llm_body(39)
    return [
        # name, note, base, target
        ("identical", "target equals base", b"hello world", b"hello world"),
        ("empty_to_empty", "both empty", b"", b""),
        ("empty_base", "base empty", b"", b"abc"),
        ("empty_target", "target empty", b"abc", b""),
        ("single_byte_change", "one byte", b"a", b"b"),
        ("tail_append", "append at tail", b'{"a":1}', b'{"a":1,"b":2}'),
        ("head_change_same_length", "head field changes, same length", b'{"id":"AAAA"}' + big, b'{"id":"BBBB"}' + big),
        ("head_grows_one_byte", "head field grows, everything after shifts by one", b'{"id":"AAAA"}' + big, b'{"id":"AAAAA"}' + big),
        ("middle_replace_same_length", "one block in the middle replaced", big[:8192] + b"X" * 4096 + big[8192:], big[:8192] + b"Y" * 4096 + big[8192:]),
        ("middle_block_inserted", "a block inserted in the middle", big, big[:8192] + filler(4096, seed=5) + big[8192:]),
        ("middle_block_deleted", "a block removed", big, big[:4096] + big[8192:]),
        ("llm_one_more_turn", "realistic: one more conversation turn appended", b40, b41),
        ("llm_one_turn_removed", "realistic: context shrinks (compaction)", b40, b39),
    ]


def write(path: str, scheme: str, cases, encode=None) -> None:
    vectors = []
    for name, note, base, target in cases:
        v = {
            "name": name,
            "note": note,
            "base": b64(base),
            "target": b64(target),
            "target_sha256": sha256_hex(target),
        }
        if encode is not None:
            delta = encode(base, target)
            v["encoded"] = b64(delta)
            v["encoded_bytes"] = len(delta)
        vectors.append(v)
    out = {"scheme": scheme, "format": 1, "vectors": vectors}
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"{scheme}: {len(vectors)} vectors -> {os.path.relpath(path, HERE)}")


def main() -> int:
    cases = build_cases()

    write(os.path.join(HERE, "vcdiff.json"), "vcdiff", cases)

    try:
        import zstandard as zstd
    except ImportError:
        print("zstandard not installed; writing zdict-zstd vectors without `encoded`", file=sys.stderr)
        write(os.path.join(HERE, "zdict-zstd.json"), "zdict-zstd", cases)
        return 0

    def zdict_encode(base: bytes, target: bytes) -> bytes:
        d = zstd.ZstdCompressionDict(base, dict_type=zstd.DICT_TYPE_RAWCONTENT)
        return zstd.ZstdCompressor(dict_data=d, level=3).compress(target)

    def zdict_decode(base: bytes, delta: bytes) -> bytes:
        d = zstd.ZstdCompressionDict(base, dict_type=zstd.DICT_TYPE_RAWCONTENT)
        return zstd.ZstdDecompressor(dict_data=d).decompress(delta, max_output_size=64 * 1024 * 1024)

    # Self-check: every encoded vector must decode back to target.
    for name, _, base, target in cases:
        assert zdict_decode(base, zdict_encode(base, target)) == target, name

    write(os.path.join(HERE, "zdict-zstd.json"), "zdict-zstd", cases, encode=zdict_encode)

    # Cross-implementation check against the zstd CLI, when available.
    zstd_cli = shutil_which("zstd")
    if zstd_cli:
        import shutil  # noqa: F401
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            bp, tp, dp, op = (os.path.join(td, n) for n in ("base", "target", "delta", "out"))
            mismatches = []
            for name, _, base, target in cases:
                if not base:
                    continue  # zstd CLI --patch-from needs a non-empty dictionary
                with open(bp, "wb") as f:
                    f.write(base)
                with open(tp, "wb") as f:
                    f.write(target)
                with open(dp, "wb") as f:
                    f.write(zdict_encode(base, target))
                r = subprocess.run([zstd_cli, "-d", "-f", "--patch-from", bp, "-o", op, dp], capture_output=True)
                if r.returncode != 0 or open(op, "rb").read() != target:
                    mismatches.append(name)
            if mismatches:
                print(f"zstd CLI cross-check FAILED for: {mismatches}", file=sys.stderr)
                return 1
            print(f"zstd CLI cross-check OK ({zstd_cli})")
    else:
        print("zstd CLI not found; skipped cross-implementation check", file=sys.stderr)
    return 0


def shutil_which(name: str):
    import shutil

    return shutil.which(name)


if __name__ == "__main__":
    sys.exit(main())
