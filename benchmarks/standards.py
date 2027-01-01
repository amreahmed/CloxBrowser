"""Exercise a pinned Test262 / Web Platform Tests sample in Clox's local engine."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).with_name("standards.lock.json")
CACHE = ROOT / "build" / "standards-sources"
SUCCESS = "started:finished"


def source(entry, path, offline):
    digest = entry["files"][path]
    cached = CACHE / entry["revision"] / path
    if cached.is_file():
        data = cached.read_bytes()
    else:
        if offline:
            raise ValueError(f"Missing offline source: {cached}")
        url = f"https://raw.githubusercontent.com/{entry['repository']}/{entry['revision']}/{path}"
        with urlopen(url, timeout=20) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Source digest mismatch: {path}")
    if not cached.exists():
        cached.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cached.parent, delete=False) as out:
            out.write(data)
        Path(out.name).replace(cached)
    return data.decode("utf-8")


def document(fixture, body):
    return (fixture + "<script>\ndocument.title = 'started';\n" + body +
            "\ndocument.title = document.title + ':finished';\n</script>")


def test262_cases(script):
    header, marker, body = script.partition("---*/")
    if not marker:
        raise ValueError("Missing Test262 front matter")
    if "negative:" in header:
        if "phase: parse" not in header or "type: SyntaxError" not in header:
            raise ValueError("Unexpected negative Test262 assertion")
        yield None, body, "SyntaxError"
        return
    # Only the one-line failure reports in the locked Sputnik files are replaced.
    # All conditions, declarations, branches and expressions run in Blood.
    rewritten, count = re.subn(
        r"throw new Test262Error\(.*\);?[ \t]*$",
        "document.title = document.title + ':failed';",
        body,
        flags=re.MULTILINE,
    )
    if not count or count != body.count("Test262Error"):
        raise ValueError("Unexpected Test262 assertion shape")
    yield None, document("", rewritten), SUCCESS


CALLBACK = re.compile(r'^test\(\(\) => \{\n(.*?)^\}, "([^"\n]+)"\);', re.MULTILINE | re.DOTALL)
ASSERTION = re.compile(r'assert_(not_|array_)?equals\((.+?), ([^,]+)(?:, "[^"]+")?\);')
THROWS_DOM = re.compile(r'\s*assert_throws_dom\("(\w+)", \(\) => \{(.*?)\}\);\s*', re.DOTALL)


def assertion(line, number):
    match = ASSERTION.fullmatch(line.strip())
    if not match:
        raise ValueError(f"Unexpected WPT assertion: {line}")
    kind, actual, expected = match.groups()
    fail = f"document.title = document.title + ':failed{number}';"
    if kind == "array_":
        return f"""
            const listA{number} = {actual};
            const listB{number} = {expected};
            if (listA{number}.length !== listB{number}.length) {{ {fail} }}
            let i{number} = 0;
            while (i{number} < listA{number}.length) {{
                if (listA{number}[i{number}] !== listB{number}[i{number}]) {{ {fail} }}
                i{number} = i{number} + 1;
            }}
        """
    operator = "===" if kind == "not_" else "!=="
    return f"if ({actual} {operator} {expected}) {{ {fail} }}"


def wpt_cases(page):
    fixture, _, script = page.partition("<script>")
    fixture = re.sub(r'<script src="/resources/testharness(?:report)?\.js"></script>', "", fixture)
    script = script.strip().removesuffix("</script>").strip().removeprefix('"use strict";')
    setup = script.partition("test(")[0]
    callbacks = CALLBACK.findall(script)
    if not callbacks or CALLBACK.sub("", script).strip() != setup.strip() or "<script" in fixture:
        raise ValueError("Unexpected WPT page or callback shape")
    for body, name in callbacks:
        if "assert_throws_dom(" in body:
            match = THROWS_DOM.fullmatch(body)
            if not match:
                raise ValueError(f"Unexpected DOM exception assertion in {name}")
            kind, operation = match.groups()
            assertion_body = f"""
                let caught = false;
                try {{ {operation} }} catch (error) {{
                    caught = error instanceof DOMException && error.name === "{kind}";
                }}
                if (!caught) {{ document.title += ':failed'; }}
            """
            yield name, document(fixture, setup + assertion_body), SUCCESS
            continue
        # These pinned calls compare element identity, null, strings or small integers.
        # Every callback gets the original document fixture and shared setup afresh.
        lines = [setup]
        checks = 0
        for line in body.splitlines():
            if "assert_" not in line:
                lines.append(line)
                continue
            checks += 1
            lines.append(assertion(line, checks))
        if not checks:
            raise ValueError(f"No assertions in {name}")
        yield name, document(fixture, "\n".join(lines)), SUCCESS


def run(binary, case, html, expected=SUCCESS, parse_only=False):
    case.write_text(html, encoding="utf-8")
    try:
        command = [binary, "--parse", case] if parse_only else [binary, case]
        probe = subprocess.run(command, capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        return "Probe timed out"
    if probe.returncode == 2:
        raise ValueError(probe.stderr.strip())
    if probe.returncode:
        return probe.stderr.strip() or f"Probe exited {probe.returncode}"
    if probe.stdout != expected:
        return f"Unexpected assertion log: {probe.stdout!r}"
    return None


def measure(args):
    suites = json.loads(LOCK.read_text(encoding="utf-8"))
    report = {
        "binary_sha256": hashlib.sha256(args.binary.read_bytes()).hexdigest(),
        "lock_sha256": hashlib.sha256(LOCK.read_bytes()).hexdigest(),
        "scope": "Local inline scripts. Adapted Test262 non-strict files and individual WPT callbacks.",
        "suites": {},
    }
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(max_workers=6) as pool:
        case = Path(folder) / "case.html"
        controls = "\n".join([
            assertion("assert_equals(1, 1);", 1),
            assertion("assert_equals(1, 2);", 2),
            assertion("assert_not_equals(1, 1);", 3),
            assertion("assert_not_equals(1, 2);", 4),
            assertion("assert_array_equals([1], [1]);", 5),
            assertion("assert_array_equals([1], [2]);", 6),
        ])
        error = run(args.binary, case, document("", controls), "started:failed2:failed3:failed6:finished")
        if error:
            raise ValueError(f"Assertion control failed: {error}")
        for source_text, expected in [("if (true) missing();", ""), ("if ();", "SyntaxError")]:
            error = run(args.binary, case, source_text, expected, parse_only=True)
            if error:
                raise ValueError(f"Parse-only control failed: {error}")
        for key, adapt in [("test262", test262_cases), ("wpt", wpt_cases)]:
            suite = suites[key]
            files = [(path, pool.submit(source, suite, path, args.offline)) for path in suite["files"]]
            results = []
            totals = {"pass": 0, "fail": 0, "skip": 0}
            for path, data in files:
                for name, html, expected in adapt(data.result()):
                    result = {"path": path}
                    if name:
                        result["name"] = name
                    error = run(args.binary, case, html, expected, parse_only=expected == "SyntaxError")
                    if error:
                        result.update(status="fail", reason=error)
                    else:
                        result.update(status="pass")
                    totals[result["status"]] += 1
                    results.append(result)
            print(key, totals)
            report["suites"][key] = {
                "repository": suite["repository"], "revision": suite["revision"],
                "totals": totals, "results": results,
            }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "build" / "clox-standards")
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "phase5-standards.json")
    parser.add_argument("--offline", action="store_true", help="Use verified cached sources only")
    args = parser.parse_args()
    args.binary = args.binary.resolve()
    try:
        report = measure(args)
        with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, encoding="utf-8",
                                         delete=False) as out:
            out.write(json.dumps(report, indent=2) + "\n")
        Path(out.name).replace(args.output)
    except (OSError, ValueError) as error:
        print(f"Harness error: {error}", file=sys.stderr)
        return 2
    print(args.output)
    return int(any(suite["totals"]["fail"] for suite in report["suites"].values()))


if __name__ == "__main__":
    sys.exit(main())
