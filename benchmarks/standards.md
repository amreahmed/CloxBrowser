# Phase 5 standards sample

Run the following commands from the CloxBrowser root with Blood 0.0.28 and Python 3.10 or newer.

    BLOOD_CPU=generic blood --frozen build clox_render.standards.main --release --opt 1 --lto off -o build/clox-standards
    python3 -B benchmarks/standards.py

The first run downloads the exact upstream files in [the lock](standards.lock.json). Each source is checked against its SHA-256 digest, including on cache hits. Use `--offline` to replay from `build/standards-sources/`. `build/phase5-standards.json` records revisions, binary and lock hashes, case outcomes and failure reasons. Exit codes are 0 for a run with zero failures, 1 for measured failures and 2 for setup or adapter errors.

Python handles source retrieval, assertion instrumentation and result collection. The Blood probe evaluates each runtime case in a fresh local HTML document with an end marker. A control page checks that scalar and array assertions can pass and fail. Parse-only controls check that a valid script containing an unresolved call parses successfully and an empty condition produces a syntax error.

- **Test262** counts one non-strict script per file. The sample includes all four boolean literal files and all Sputnik files in strict equality and if statements at the pinned revision. The adapter replaces one-line Test262Error throws with a failure marker. Negative parse cases use the original script body and require a diagnosed SyntaxError from the Blood parser. The engine executes the original exception propagation checks. [Source](https://github.com/tc39/test262/tree/3bdf15a6e251c469fea90cc613486b84272785a7/test/language)
- **Web Platform Tests** counts each synchronous callback on five ParentNode selector pages. The adapter preserves the fixtures and shared setup, replaces the external test harness, and removes the strict directive. It checks identity and equality with strict comparisons and NodeList contents by length and indexed comparison. Each DOM exception assertion checks both the DOMException type and the expected error name. [Source](https://github.com/web-platform-tests/wpt/tree/c2ded94c20d9e7b6fdba62966c3036960099d871/dom/nodes)

Unsupported Clox operations, incorrect results and timeouts count as failures. These totals describe the adapted local sample. They cannot estimate full-suite conformance or remote-site compatibility.
