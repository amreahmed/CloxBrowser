# Clox Browser implementation report

1 January 2027 · Linux x86-64 verified · Windows x64 tested on Windows Server 2025 and under Wine

**Phase 6 focuses on everyday browsing.** Clox renders GitHub’s file icons and sidebar, Wikipedia’s wordmark and article images, and the DuckDuckGo Lite search form. GitHub and Wikipedia adapt to viewport changes. The Linux package opened a GitHub source file and restored the listing on Back. GitHub and Wikipedia currently use Static mode. Google search results and YouTube playback remain open milestones. [Live screenshots](docs/images/clox-browsing.png) · [Roadmap](PLAN.md#phase-6-everyday-browsing) · [Controls](#memory-saver-and-lazy-restore) · [Compatibility](#what-works-online-and-locally)

[CI builds](https://github.com/amreahmed/CloxBrowser/actions/workflows/phase1.yml) · [Package checksums](#packages-and-dependencies)

**Results.** In Phase 5, lazy restore cut initial memory by **65.54%** across five paired launches with 50 local articles. With 50 interactive HTTP tabs loaded, the Phase 5 Linux build used **76.7 MiB** across its UI and 50 renderers on a short, controlled workload. Clox passed 62 adapted standards cases. All 668 internal tests passed in each of four Linux configurations. Windows Server 2025 passed AppContainer isolation, interactive HTTP, resizing, clipboard and accessibility API checks. [Local restore](#lazy-restore) · [HTTP comparison](#resident-http-tabs) · [Standards sample](#standards-sample) · [Verification](#verification)

![Memory saver in Clox showing two sleeping tabs, an interactive ferry page and the selected Field notes tab](docs/images/clox-memory.png)

## Try it

Extract the whole archive and keep the files together. On Linux, run `./clox-browser` in the extracted directory. The SDL library in the local build recorded below requires glibc 2.43 or later. Install the ATK bridge, GLib, TrueType fonts and OS trust roots. On Windows, install the Microsoft Visual C++ x64 Redistributable and open `clox-browser.exe`. Both start on **Field notes**. Active pages on Windows require AppContainer access to the installation. [Windows setup and verification](#windows-verification)

From the Linux source directory, run any of these commands.

```bash
./build/clox-browser fixtures/worker.html
./build/clox-browser --lazy-restore fixtures/first-light.html fixtures/ferry.html
./build/clox-browser fixtures/booking.html
./build/clox-browser fixtures/departure.html
./build/clox-browser fixtures/manifest.html
./build/clox-browser fixtures/harbour.html
./build/clox-browser https://www.iana.org/
./build/clox-browser --private https://example.com/
./build/clox-browser
```

Open **Check ferry capacity** on Field notes, or press **Tab** seven times and **Enter**. A worker sends the initial count of 24 available seats. Press **Tab** then **Enter** on **Board a group**. The title and heading show 22 seats. After 12 groups both read “Ferry full”. [Demo source](fixtures/worker.html) · [Worker tests](clox_engine/worker_tests.blood)

Open **book a crossing** on Field notes, or press **Tab** six times and **Enter**. Press **Tab** and **Enter** to check the empty passenger field, then type `Mira`. Use **Tab** and **Down** for the noon sailing. Tab to the notes, type `Board`, press Enter and type `early`. Tab to the bicycle checkbox, press **Space**, then **Tab** and **Enter**. A ticket appears for EGP 15. The passenger, notes and bicycle fields reset. The list lives in this tab until reload or navigation. [Demo source](fixtures/booking.html) · [Interaction tests](clox_desktop/interaction_tests.blood) · [Screenshot](docs/images/clox-booking.png)

Open **run the departure board** on Field notes, or press **Tab** five times and **Enter**. On **Departure board**, press **Tab** then **Enter** to start. One passenger boards immediately. Keep the tab active to see the count rise each second, final call at ten seconds and departure at fifteen. **Restart boarding** replaces the pending timers. **Reset** cancels them and clears the count. [Demo source](fixtures/departure.html) · [Screenshot](docs/images/clox-departure.png)

In **Ferry manifest**, press **Tab** to select Nadia, type `Mira`, press **Tab** again, then **Enter**. The count goes from 17 to 18 and the status reads “Mira boarded.” Press **Tab** and **Space** to reset. Each tab keeps its own name and count. Reloading starts over. [Demo source](fixtures/manifest.html) · [Screenshot](docs/images/clox-manifest.png)

The harbour demo mixes Arabic, English and numbers. Press **Tab** to select the passenger name in the right-to-left field. The IANA command opens a live HTTPS page. From **Field notes**, press **Shift+Tab** and **Enter** to visit IANA, or activate the fourth link to open the manifest. [Harbour demo](fixtures/harbour.html) · [Start page](fixtures/index.html)

| Action | Controls |
|---|---|
| Open a page | Ctrl+L, type or paste a full http:// or https:// URL or local HTML path, then Enter |
| Change region | F6 moves from the page to the tab strip, toolbar and back. Shift+F6 reverses the order. Returning to a field restores its selection. |
| Move focus | Tab and Shift+Tab reach individual controls. Disabled navigation buttons are skipped. |
| Use the tab strip | Left and Right switch tabs, Home and End jump to the first and last, Delete closes the current tab and Enter returns to the page. |
| Activate | Click or press Enter on a link or button. Space also activates a focused button. Activate an audio or video control to play or pause. |
| Keep a page open | Ctrl+click a link or press Ctrl+Enter on a focused link. Clox opens and selects a new tab. Ctrl+W closes it. |
| Complete a form | Space toggles a checkbox or chooses a radio button. Up and Down cycle the options in a select. Enter inserts a line in a textarea or submits from a single-line field. |
| Cancel | Escape exits address editing, stops a pending load or clears focus and notices. |
| Navigate | Alt+Left, Alt+Right, Ctrl+R |
| Clear site data | Ctrl+Shift+Delete cancels pending loads, clears cookies and empties the current profile’s local and tab storage. Private windows clear only their own temporary data. |
| Manage tabs | Ctrl+T, Ctrl+W, Ctrl+Tab, Ctrl+Shift+Tab |
| Sleep eligible background tabs now | Ctrl+Shift+S |
| Toggle protection for the selected tab | Ctrl+Shift+M |
| Cycle automatic sleep | Ctrl+Shift+A changes Off → 30 min → 10 min → 60 min → Off |
| Scroll | Wheel, Up, Down, Page Up, Page Down, Space, Shift+Space, Home, End |
| Select and copy | Drag to select. Ctrl+A and Ctrl+C act on the focused field, address or page. |
| Edit a field or address | Ctrl+X and Ctrl+V cut and paste. Home and End move to the edges. Use Ctrl with arrows for words and Shift to extend selection. |

### Memory saver and lazy restore

Open the leaf beside the address bar. From a fresh page with empty history, press **F6** twice, **Tab** twice and **Enter**. Use Up, Down or Tab to move through the panel and Enter to choose an action. The panel shows how many tabs are sleeping, why a tab stays awake and which tabs you can put to sleep or wake. A moon marks each sleeping tab. Select it to reload the page at its previous scroll position. A failed wake keeps the entry available for **Ctrl+R**. [Panel](clox_desktop/memory_panel.blood) · [Keyboard tests](clox_desktop/memory_tests.blood)

**Automatic sleep starts off in each window.** Once enabled it checks every 30 seconds and unloads at most one eligible tab per check. It keeps the selected tab and two most recently viewed loaded background tabs. Reopening a tab within 60 seconds of automatic sleep protects it for 30 minutes. Manual sleep also reaches recent background tabs. History and session storage survive sleep in the current window. [Policy](clox_desktop/memory.blood)

**Protection.** Clox keeps edited pages, form submissions, event handlers, timers, active web forms, audio and video elements, pending loads and web load errors out of both sleep and saved lists. A renderer kept solely for media queries can close when its tab sleeps. Tab protection lasts until the tab closes or you remove it. Site protection covers the exact scheme, host and port. The profile stores these origins in `awake.json`. A temporary profile keeps the setting for the window. Unreadable rules protect all web tabs.

**Restore after closing Clox.** Choose **Save tabs for lazy restore** and check the saved count. Close the window using the profile, then run `./build/clox-browser --lazy-restore` from the project directory. Clox loads the selected page and opens the others on demand. If the selected page was excluded, Clox selects the nearest earlier saved tab or the first available tab. A missing or invalid list opens Field notes. **Forget saved tabs** deletes the saved file. [Session code](clox_desktop/session.blood) · [Restart check](benchmarks/restore.py)

Each successful save replaces `tabs.json` in the locked profile. It holds up to 1,000 entries and 4 MiB, including tab order, full URLs with query strings or absolute local paths, titles up to 512 UTF-8 bytes, scroll offsets and the selected index. Field values, submission bodies, DOM state, navigation history and session storage stay out of the file. Closing or protecting a tab later takes effect on the next save.

With explicit paths or URLs, `--lazy-restore` uses that list and loads its last valid entry first. Try the two-path command above and press **Ctrl+Tab** to wake First light. `--private` skips the profile, disables Memory saver and opens explicit pages normally.

## What works online and locally

### Network and isolation

**Web pages.** Clox defaults to UTF-8. It converts HTTP text labeled ISO-8859-1, Latin1 or Windows-1252 to UTF-8 using the web’s Windows-1252 mapping. A UTF-8 byte order mark takes precedence. The 4 MiB limit applies to the response body, decompressed HTML and converted UTF-8 text. After building the tree, Clox applies supported styles and runs classic scripts in document order. Each web script can use up to 64 KiB. Scripts share 128 KiB on pages without forms and 64 KiB on pages with forms. Exceeding either limit skips the entire set. [Web parser](clox_engine/web.blood)

**Page resources.** Clox requests up to 24 linked resources per page, two at a time. Repeated stylesheet links with the same URL and access mode share one response and keep their individual media conditions and cascade positions. On active pages, scripts and stylesheets take slots in document order. Scripts and media can use only the first eight slots. Static pages can request up to eight images from any slots left after stylesheets. Each linked stylesheet can use 1 MiB and each linked media file 512 KiB. Inline and linked CSS share 3 MiB including separators. Clox skips sheets that exceed the remaining space. The serialized responses must fit the 8 MiB renderer message. [Broker](clox_desktop/broker.blood) · [Transfer limits](clox_net/lib.blood)

**Static mode.** When the HTTP policy rules out active rendering but permits supported styles, Clox can display styled text, links, permitted images and inline SVG icons. Button labels and input placeholders appear as ordinary text. Scripts, editing, form submission, workers, audio and video are disabled. The broker supplies empty storage and fetches these assets without cookies. The renderer checks the entire page for base URL and policy overrides before requesting assets. [Static parser](clox_engine/static_web.blood) · [Static page tests](clox_engine/static_web_tests.blood)

**Reader mode.** Clox uses Reader for XHTML, unsupported base URLs, meta policies, insecure password fields and pages whose policies prevent both active and Static rendering. If scripts fail or are skipped, Reader can display `<noscript>` content on pages with no controls or visible content. A successful script keeps the page active even if it only schedules a timer or updates storage. If the last pending timer fails on an empty page, the renderer can still recover the fallback link. Reader ignores automatic refresh instructions and uses `aria-label` or `title` for links without text. Image-only links can use the destination filename. Navigation lists and adjacent link groups wrap across rows. When the body has no readable text and the head supplies a description, Reader shows a labeled metadata summary with the title, duration, date and genre when available. Each line uses its own text direction. [Metadata](clox_engine/metadata.blood) · [Reader](clox_engine/reader.blood) · [Renderer checks](benchmarks/sandbox.py)

**Content Security Policy.** Active pages support a single HTTP policy. It applies `default-src` and the more specific script, style, image, media and worker rules. It recognizes `'none'`, `'self'`, `'unsafe-inline'`, `'unsafe-eval'` and `data:`. HTTPS host sources can specify a port, a root path and a leading subdomain wildcard. External scripts, audio and video stay on the document origin. HTTPS pages can use `block-all-mixed-content`. A `blob:` source grants no permissions to the current loaders. The only supported explicit form destination rule is `form-action 'self'`.

Clox supports `'strict-dynamic'` in `script-src` with exactly one nonce. It runs only inline classic scripts whose nonce matches exactly, including case and padding. It ignores the `http:`, `https:` and `'unsafe-inline'` fallbacks and blocks external scripts. Other nonce configurations, script hashes and policies that prohibit all supported scripts disable active rendering. Multiple policies select Reader. [Policy parser](clox_net/policy.blood) · [Policy tests](clox_net/policy_tests.blood)

**Cross-origin assets.** An HTTPS document can load stylesheets from HTTPS hosts explicitly authorized by `style-src`. Static mode can also fetch images from hosts authorized by `img-src`. Each uses `default-src` if its specific directive is absent. The broker checks each change of origin and omits cookies on cross-origin requests. Anonymous `crossorigin` stylesheets need an `Access-Control-Allow-Origin` response of `*` or the page origin. Other cross-origin assets require `Cross-Origin-Resource-Policy` to be absent or set to `cross-origin`. Clox skips stylesheets that request credentials or carry integrity metadata. [Asset permissions](clox_net/asset_policy.blood) · [Request handling](clox_net/lib.blood)

**Process boundary.** The browser owns networking, disk access, profile selection, layout, painting and the UI. An isolated process parses the page and runs scripts. The browser checks its resource requests and validates the returned nodes, styles, form controls, decoded pixels and audio samples before display. Each frame is capped at 8 MiB. Linux x86-64 installs a seccomp filter before accepting a page, retains one communication descriptor and limits each renderer to 256 MiB of virtual address space and 30 CPU seconds. Window closure ends the renderers. Pages retain a renderer for responsive styles, fields, listeners, timers or pending worker messages. Other pages release it after loading. [Broker](clox_desktop/broker.blood) · [Renderer](clox_desktop/renderer.blood) · [Linux sandbox](clox_desktop/sandbox.c) · [Windows sandbox](clox_desktop/sandbox_windows.c)

Snapshots omit empty class and inline style fields. For pages with at least 64 nodes, the renderer can also send a table of distinct styles and one index per node. The browser validates the table and indices before expanding them. In an earlier test, omitting the two empty fields saved 31 bytes per node. A 1,793,557-byte Arabic Wikipedia response then fit 17,418 Reader nodes into an 8,147,118-byte frame. [Snapshot code](clox_desktop/renderer.blood) · [Snapshot test](clox_engine/html_tests.blood) · [Cairo article](https://ar.wikipedia.org/wiki/القاهرة)

**Navigation and recovery.** The window accepts input during a background navigation. Closing the tab, cancelling or replacing the request invalidates its results. Failed navigation preserves the previous page and forward history. If an active renderer stops, Clox keeps the last displayed page and offers **Ctrl+R** to start a fresh process. Reloading loses the page’s in-memory script state. [Event loop](clox_desktop/main.blood) · [Navigation tests](clox_desktop/online_tests.blood)

**POST history.** When you leave a POST result, Clox keeps one such page per window in memory, including its renderer if needed. Back and Forward restore the result in its original tab with scroll, focus, field edits and script state. The owning tab stays awake. Another saved result replaces the previous one. Closing the tab, discarding the history branch or clearing site data releases the page. Reload and visits to evicted results use GET. The submission body stays out of history and saved sessions. [History code](clox_desktop/browser.blood) · [HTTP and HTTPS checks](benchmarks/online.py)

**Section links.** Active pages, Static mode and Reader support URL fragments targeting HTML IDs, including percent-encoded text. A link within the page keeps the current document and records the scroll position for Back and Forward. Tab and Shift+Tab continue from the target. Skip links clipped by a supported `:not(:focus)` rule appear above the page on keyboard focus and accept Enter or a click. Edited controls receive change and blur events before the jump. Direct links scroll on first layout, including deferred loads restored from a saved session. An empty fragment or an unmatched `#top` returns to the start. Other missing targets preserve the current position. Legacy anchors using only `name` and text fragments remain open. [Reader](clox_engine/reader.blood) · [Layout tests](clox_engine/layout_tests.blood) · [History](clox_desktop/browser.blood)

**Source listings.** Clox preserves spaces, tab stops and line breaks in `<pre>` elements and source listings with `data-tab-size`. Reader and Static mode default to 14 px monospace text for these listings and skip separate line counters. Long lines wrap for viewing. Copying keeps the original line boundaries. Supported CSS includes `white-space: normal`, `nowrap`, `pre-wrap`, `break-spaces` and integer `tab-size` values from 0 to 32. [Layout](clox_engine/layout.blood) · [Copy and accessibility](clox_desktop/selection.blood)

**Transport.** The browser uses the pinned `tls.awslc.Live` provider for TLS 1.3, with OS trust roots and hostname checks. It accepts identity, gzip and deflate responses, limits a web document to 4 MiB and follows at most five redirects. Each transfer has a 12-second budget across redirects and five-second connection, header and idle timeouts. OS name resolution can take longer. The broker rejects credentials in URLs, HTTPS downgrade redirects and private destinations. Direct entry of `127.0.0.1` enables loopback tests. Public links to loopback are blocked. [Transport](clox_net/lib.blood) · [TLS checks](benchmarks/transport.py)

**Forms.** Clox supports URL-encoded GET and POST to the same scheme, host and port, including each redirect. Password fields require HTTPS and POST. Clox masks their display, blocks copying and cutting, and withholds values and typed keys from page scripts. A failed, missing or blocked script disables submission. If all scripts are inline and their combined size exceeds 64 KiB, Clox can still submit a single GET form targeting `/search`. The form must have an initially empty `q` text or search input, optional submit buttons and no inline handlers on the form or its controls. Enter or the first submit button sends only the typed query. Encoded form data has a separate 64 KiB limit. A missing stylesheet leaves form controls usable. [Form encoding](clox_engine/submission.blood) · [Form checks](clox_engine/web_tests.blood)

**Site data.** Each origin has a separate cookie jar in memory, with up to 32 cookies per origin and 32 origins per session. Page scripts have no cookie API. Cross-origin navigation suppresses outgoing cookies. The browser shares `localStorage` across tabs of the same origin and scopes `sessionStorage` to that origin in the current tab. Each area holds up to 64 keys and 16 KiB per origin, across up to 32 origins per store. Script errors roll back pending writes. [Cookies](clox_net/session.blood) · [Storage API](clox_engine/storage.blood)

**Profiles.** Normal windows save local storage in `clox-browser/storage.json` under `$XDG_DATA_HOME` (default `~/.local/share`) or `%LOCALAPPDATA%`. The browser locks the profile, checks saved data and replaces the file atomically. A second window or malformed profile falls back to temporary storage and prints a diagnostic. Start with `--private` as the first argument for an in-memory window that skips the profile entirely. Ctrl+Shift+Delete clears the window’s site data. [Profile handling](clox_desktop/storage.blood) · [End-to-end tests](benchmarks/online.py)

### Script and DOM support

**Scripts.** The desktop and PNG renderer evaluate inline scripts in document order after building the tree. The CLI renders a single frame after all load scripts and their queued microtasks finish. The desktop also runs events, timers and worker messages. The interpreter handles `var`, `let`, `const`, strings, booleans, null, undefined, integer and floating-point arithmetic, comparisons, short-circuit operators, conditionals, loops, functions, arrays and objects. It supports decimal and exponent literals, prefixed integers, `NaN`, infinities, primitive wrappers, Unicode and hex escapes, template strings, nullish coalescing and optional chaining. The interpreter can evaluate comma expressions, bitwise operations, updates to names, postfix updates to computed properties and property checks along the prototype chain with `in`. Standalone statements use the same expression parser as grouped code. Computed updates evaluate the key once, and method calls preserve their receiver. Clox handles standalone blocks, `do…while`, labelled and plain `break`, and `switch` with fallthrough. [Expressions](clox_engine/expressions.blood) · [Control flow](clox_engine/control.blood) · [Language tests](clox_engine/language_tests.blood)

Classic scripts share a document’s `window` and `globalThis` properties across tags and timers. Top-level `var` and function declarations create properties. `let` and `const` remain lexical bindings. Nested functions retain the bindings of their defining scope. Each call has its own locals and each iteration can capture its own `let` binding. Callbacks from the same invocation see each other’s writes. Named function expressions can recurse through their private name. A bounded scan makes direct function declarations available on entry to scripts, functions and callbacks. If a call needs runtime type information to parse, Clox falls back to source order. Full `var` hoisting is pending. [Hoisting tests](clox_engine/hoist_tests.blood) [Interpreter](clox_engine/script.blood) · [Closure tests](clox_engine/closure_tests.blood)

**Objects and calls.** Scripts can use `.call()`, `.apply()`, `.bind()` and named, computed or grouped constructors. `Object.create` supports prototypes, null roots and initial data or accessor descriptors. Clox supports `Object.keys`, `Object.hasOwn`, `Object.getPrototypeOf` and `Object.setPrototypeOf`. `for…in` visits enumerable string keys along the prototype chain, checks deletions and skips shadowed names. Local, registered and well-known symbols can serve as distinct property keys. [Prototypes](clox_engine/prototypes.blood) · [Descriptors](clox_engine/descriptors.blood) · [Function calls](clox_engine/apply.blood) · [Symbols](clox_engine/symbols.blood)

**Arrays and errors.** `Array(length)` and literals with omitted entries create sparse arrays. Indexed writes can grow `length`. Reducing `length` truncates the array. `delete` leaves a hole. `slice`, `concat` and `splice` preserve holes. `splice` edits in place and returns removed entries. `join` handles cycles and `find` visits holes as `undefined`. Supported methods also include `Array.isArray`, `push`, `pop`, `filter`, `forEach` and `some`. Scripts can use `throw`, `try` with `catch` or `finally`, and `instanceof` with supported constructors. [Array methods](clox_engine/array_methods.blood) · [Sparse arrays](clox_engine/array_global_tests.blood) · [Exceptions](clox_engine/finally_tests.blood)

**Strings and regular expressions.** Clox uses the pinned Blood `regex` package for bounded matching. The interpreter distinguishes literals from division, supports `RegExp`, `test`, `exec`, `match`, `search` and string replacements, and tracks UTF-16 offsets for `lastIndex` and capture indices. It supports numbered and named captures and the `d g i m s u y` flags. String indexing, slicing, case conversion and splitting on a string delimiter use the shared string implementation. `atob` and `btoa` convert between Base64 and binary strings, with one character per byte. Malformed Base64 raises a catchable `InvalidCharacterError`. [Base64](clox_engine/base64.blood) · [String methods](clox_engine/string_methods.blood) · [Matcher](clox_engine/regexp_match.blood) · [Capture and replacement tests](clox_engine/regexp_string_tests.blood)

The matcher consumes Unicode scalars. Non-Unicode expressions that split surrogate pairs, case mappings that expand into multiple characters, unmatched backreferences and captures inside repeated groups can differ from JavaScript. Function replacements, custom `exec` handlers on string operations and regular expression delimiters in `split` remain open.

**Dynamic code and randomness.** Direct `eval` uses the caller’s scope. Indirect calls such as `(0, eval)(source)` use global scope. Both accept expressions and `var` declarations subject to the document’s policy. `Math` includes rounding, extrema, absolute value, square root and exponentiation. The desktop broker supplies a fresh seed for active web loads. The page and each worker draw from separate `Math.random()` streams. Local pages and engine calls that omit the seed use zero for repeatable runs. [Math methods](clox_engine/math.blood) · [Randomness tests](clox_engine/math_tests.blood)

**Promises and microtasks.** Pages and dedicated workers support `new Promise`, `queueMicrotask`, `Promise.resolve`, `Promise.reject`, `.then` and `.catch`. An inline arrow, anonymous function or named executor runs immediately. The first call to resolve or reject decides the outcome, including when resolution waits for another promise. An executor throw can reject a pending promise. Resolving a promise with itself rejects it with `TypeError`. For arrays, `Promise.all` and `Promise.allSettled` preserve input order and `Promise.race` follows the first settlement. [Implementation](clox_engine/microtasks.blood)

Ready callbacks run in order after each script, event listener, timer or message callback. Pending reactions keep their captured bindings across tasks. A handler can return a value or a supported promise, and throwing rejects its child promise. An engine error or an uncaught throw in a queued microtask rolls back the task, including staged changes to pending reactions. `Promise.any`, `finally`, general iterables and thenables, `async`/`await` and modules remain open. [Promise tests](clox_engine/microtask_tests.blood)

**DOM.** Scripts can use ID lookup, `querySelector` and `querySelectorAll` with groups, compound selectors, child and descendant relationships and selected attribute tests. They can change text, classes, supported attributes, inline styles and the title. They can create, move and remove ordinary content elements. On active pages, scripts can reveal text and links in named containers initially hidden by inline `display: none`. Controls and resource requests within those containers stay inactive. Clox remaps references, listeners, focus and selection when document order changes. Dynamic creation of form controls and retaining detached subtrees across tasks remain open. [Selectors](clox_engine/dom_selectors.blood) · [DOM operations](clox_engine/dom.blood) · [Mutation tests](clox_engine/dom_tests.blood)

**Language selection.** Scripts can read `document.body`, `children` and `lang`, spread node lists into arrays, use simple `find` and `some` arrow predicates, split strings and call `prepend` and a limited `insertAdjacentHTML` with inert fragments. The browser reports a fixed `en-US` through `navigator.language` and `navigator.languages`. On example.com this enabled the translated text and the generated **Learn more** link. [DOM insertion](clox_engine/dom_tree.blood) · [Language tests](clox_engine/language_tests.blood)

**Dedicated workers.** A page can create up to four workers from JavaScript data URLs, including Base64. Each has separate globals and object storage. Worker and page tasks run cooperatively in one queue, so CPU-heavy work still occupies the same thread. `onmessage`, `postMessage` and `terminate` support asynchronous exchanges. Clox copies scalar values, plain objects and arrays at send time, preserving cycles and shared references. A cloned regular expression keeps its source and flags and resets `lastIndex`. Unsupported objects can raise `DataCloneError`. External worker URLs, transferables, nested workers and worker access to the DOM, storage and timers remain unsupported. [Worker implementation](clox_engine/workers.blood) · [Tests](clox_engine/worker_tests.blood)

**Forms and events.** Local pages support text inputs, multiline textareas, checkboxes, grouped radios, single-choice selects, buttons, required fields and local submit handlers. Selection and caret movement follow UTF-8 boundaries. Local submission runs validation and callbacks without sending data. Listeners can read the target, current target, event type and key, stop propagation and cancel supported defaults. A delayed callback retains the original event’s target, type, key and cancellation state. After dispatch, `currentTarget` reads as `null`. The desktop dispatches focus, blur, keydown, mousedown, mouseup, click, input, change, invalid and submit events. Failed handlers roll back script writes and keep the user's typed text. [Form model](clox_engine/forms.blood) · [Activation](clox_desktop/activation.blood) · [Editing](clox_desktop/forms.blood)

**Timers.** Scripts can call `setTimeout`, `setInterval`, `clearTimeout` and `clearInterval` directly, through `window` or via saved references. `performance.now()` reports the task’s time in milliseconds, starting at zero on load. Callbacks accept up to one argument. Supported forms include block and expression arrows, anonymous and named functions and Promise resolvers such as `setTimeout(resolve, 20, 'ready')`. A failed callback rolls back its edits and retires that timer. Other pending timers can still reveal the page. In a window, a valid `navigator.sendBeacon()` call returns `false` because Clox declines to queue the request. [Hidden content and beacon tests](clox_engine/hidden_web_tests.blood) · [Timer queue](clox_engine/timers.blood) · [Engine tests](clox_engine/timer_tests.blood)

The desktop supplies monotonic time. It handles input first, then at most one due callback per loop iteration. The earliest deadline wins, with equal deadlines served in queue order. Each new interval tick joins the queue behind previously scheduled work at that deadline. Only the active tab can wake the window for a timer. Returning to a tab runs one overdue tick per interval and schedules its next tick from the current time. A callback that only changes variables or repeats the same text can skip painting. [Desktop loop](clox_desktop/main.blood) · [Window waits](clox_desktop/window.blood) · [Desktop tests](clox_desktop/timer_tests.blood)

### Layout and media

**Web stylesheets.** Clox matches compound selectors, child and descendant relationships, `:root`, negated classes and single simple selectors inside `:is()` and `:where()`. `:where()` adds zero specificity. CSS and DOM queries can match `role`, `aria-*`, `data-*` and `typeof` attributes. The cascade ranks normal and `!important` declarations separately. Custom properties resolve on each element, including inline overrides, inherited values and nested `var()` fallbacks. A stylesheet set allows 16,384 selectors and 65,536 terms. [Cascade](clox_engine/style.blood) · [Variables](clox_engine/css_variables.blood)

**Resizing.** Active and Static pages reevaluate width queries when the viewport crosses a breakpoint. The renderer sends updated styles for the existing document, preserving field edits, focus and decoded images. Clox supports `min-width`, `max-width` and ranges such as `(40rem <= width < 1024px)` in `@media` and stylesheet media attributes. Clox assumes a light color scheme. Only linked sheets matching the initial viewport are fetched. Reload at the new width to fetch a skipped sheet. [Screen queries](clox_engine/web_css_syntax.blood) · [Resize handling](clox_desktop/broker.blood)

**CSS values.** Font shorthand supports optional weight and line height. Font sizes and line heights accept `px`, `em`, `rem` and percentages. Children inherit computed pixel heights for these units. Unitless line heights up to 10 scale with each child’s font size and use hundredths internally. Author styles can override the bold face for `b` and `strong` and the monospace face for `code`, `kbd`, `samp` and `tt`. Colors include RGB, RGBA and alpha hex. A single `border-radius` in pixels, `em`, `rem` or percent rounds backgrounds and images. [Sizing](clox_engine/css_values.blood) · [Paint checks](clox_engine/paint_tests.blood)

**Box sizing.** Percentage widths up to 100% can combine with pixel `min-width` and `max-width`. Clox resolves top and bottom padding and margins separately and averages the left and right edges of each. Adjoining margins can collapse through empty blocks. [Layout](clox_engine/layout.blood) · [Spacing tests](clox_engine/css_values_tests.blood)

**Inline text, figures and tables.** Nested links, underlines and inline styles can wrap within a paragraph. Text can flow around one left or right image or figure at a time. Tables support up to 64 columns, percentage widths, `colspan`, captions and row groups. Tables that cannot fit or have unsupported structures fall back to block flow. [Inline layout](clox_engine/layout.blood) · [Figures](clox_engine/article_float.blood) · [Tables](clox_engine/table.blood)

**Flex and Grid.** Flex rows wrap, reverse order, distribute space and align items. They support integer growth, shrink factors of 0 or 1, minimum widths and automatic or pixel bases. Columns stack items with gaps and cross-axis alignment. Grid accepts up to 64 tracks sized in pixels or `fr`, or with `auto`, `min-content` and `max-content`. It supports `repeat(N, one-track)` and `minmax(0, 1fr)`. Rectangular named areas can span rows and columns in templates of up to 64 cells. Mixed named and automatic placement falls back to row order. `inline-flex` and `inline-grid` use the same container layout as `flex` and `grid`. [CSS rules](clox_engine/flow_style.blood) · [Named areas](clox_engine/grid_areas.blood) · [Layout tests](clox_engine/container_tests.blood)

**Images and playback.** Local HTML can embed Base64 media. Active web pages can also use permitted same-origin `src` URLs. Static mode supports permitted linked images. The engine decodes PNG, JPEG, GIF, WebP and BMP. The browser also opens these image types directly from a link or address. The sandbox decodes up to 4 MiB of downloaded image data into at most 4 MiB of pixels per document. Attachments are excluded from inline display. Image links accept clicks and keyboard focus. Visible animated GIFs loop. Controls play, pause and replay single-stream Motion JPEG in AVI. PCM WAV supports mono and stereo, 8 or 16 bits, from 8 to 96 kHz. User activation opens one SDL audio stream per window. Audio continues across tab switches and stops when the stream drains or its document goes away. [Media decoder](clox_engine/media.blood) · [Playback](clox_desktop/playback.blood) · [HTTP playback test](benchmarks/media.py)

**SVG icons.** Static pages rasterize inline SVG paths using explicit fills or inherited `currentColor`. Image elements can display linked or Base64 SVG, including a single level of path groups. The rasterizer fits a `viewBox`, draws lines, Bézier curves and arcs, and supports nonzero and even-odd fills. Each icon allows up to 256 × 256 pixels and 16 filled paths of 16 KiB each. Inline icons share a 192-path rendering budget. Responsive pages draw visible icons first and prepare alternatives for other viewport widths with the remaining budget. SVG image sources have a 64 KiB limit. Strokes, transforms and external references are unsupported. [Icon handling](clox_engine/inline_svg.blood) · [Path rasterizer](clox_engine/svg_path.blood)

**Resource limits.** Each document holds up to 64 media items plus the inline icons described above. All decoded RGBA and PCM samples share 4 MiB. Animations and video have a 120-frame limit per item. The UI validates the decoded payload on the initial web response and reuses it across script updates. Missing or invalid images can display their alternative text. [Media tests](clox_engine/media_tests.blood) · [Renderer messages](clox_desktop/broker.blood)

**Layout and paint.** Visible text blocks that keep the same height can update in place across multiple lines. The layout also patches fixed field contents and adjusts the command ranges of later controls. Changes to geometry, newly loaded fonts, structural edits and unsupported blocks cause a full layout. For eligible typing and timer updates, the desktop reuses the active frame and repaints damaged rows with room for glyph overhang. SDL presents the full surface. [Layout](clox_engine/layout.blood) · [Multiline controls](clox_engine/control_layout.blood) · [Painting](clox_desktop/controls.blood) · [Comparison](#field-and-status-updates)

### Script and form limits

| Resource | Budget |
|---|---|
| Inputs, selects, textareas and submit buttons | 64 per document, 8,192 UTF-8 bytes per value, 256 options per select |
| Script source | 64 KiB per web script, 128 KiB total without forms or 64 KiB total with forms, 16 KiB per local page or worker URL |
| Dynamic source | Direct and indirect `eval` share a separate 128 KiB per web load without forms or 64 KiB with forms. Local pages, workers and later tasks allow 16 KiB per evaluation. |
| Listeners and bindings | 64 listeners and 64 globals. Per lexical scope, 256 bindings during any web load or a web timer without forms, 64 otherwise. Up to 256 retained scopes and a total of 512 captured bindings on web pages without forms or 256 elsewhere. |
| Timers and worker messages | 64 shared queue slots, 64 KiB of callback source and message data combined, 16 KiB per message, four nested timer calls |
| Microtasks | Up to 64 jobs at a checkpoint, including pending reactions, jobs for array entries and internal jobs for adopted promises. The 64 KiB callback source budget includes pending handlers retained from earlier tasks. Jobs share the enclosing task’s execution and object budgets. |
| Timing | Integer delays up to 2,147,483,647 ms. Zero and negative timeouts defer until dispatch. Minimum interval of 16 ms. |
| Calls and expressions | 128 terms per expression, 64 arguments per ordinary call and 8,192 code units for `String.fromCharCode.apply`. |
| Regular expressions | 4,096 source bytes, 16 KiB after translation, 64 nested groups, 128 KiB of input and up to 256 matches in one global string operation. Match results and substitutions consume the task’s operand budget. |
| Object storage | 256 stored properties per ordinary object. Arrays can reach length 16,384 with up to 8,192 stored keys including named properties. Each new array entry costs 16 bytes of operand budget in addition to its value. |
| DOM work per task | Up to 1,048,576 DOM node visits and 1 MiB of selector string scanning. |
| Retained data | 256 KiB for retained script values and 1.25 MiB for document text plus title |

A timer’s argument, callback and queued microtasks share its budget. Worker messages use the limits under **Other tasks**. [Task dispatch](clox_engine/script.blood) · [Object storage](clox_engine/objects.blood) · [Boundary tests](clox_engine/web_tests.blood)

| Task | Steps | Function checks | Nesting | Call depth | Object slots | Operand bytes |
|---|---:|---:|---:|---:|---:|---:|
| Web load without forms | 8,192 | 8,192 | 128 | 12 | 128 | 1 MiB |
| Web load with forms | 256 | 4,096 | 128 | 12 | 128 | 256 KiB |
| Timer on a web page without forms | 24,576 | 8,192 | 144 | 24 | 384 | 2 MiB |
| Other tasks | 256 | Shared with steps | 48 | 12 | 128 | 256 KiB |

## Why the font looked pixelated

The original renderer enlarged a hand-drawn 5×7 bitmap for each character. Larger sizes magnified its square edges, and every letter occupied the same width. The sample also lacked browser defaults for the body, heading weight and paragraph spacing. [Original screenshot at 640 × 342](docs/images/first-light-bitmap.png)

Clox now reads installed TrueType outlines and calculates how much of each pixel a curve covers. It blends those edges into the page background, uses the font’s ascent and descent, and accumulates proportional character widths to 1/64 px before rounding positions. CSS can set inherited family and weight. The renderer rounds font sizes to whole pixels from 1 to 128 px. The sample uses Liberation Serif regular and bold. [Font code](clox_engine/font.blood) · [Style rules](clox_engine/style.blood) · [Font loading](clox_local/fonts.blood)

![First light in Clox using TrueType text at 640 × 450](docs/images/first-light.png)

For **First light** at 640 × 450, Clox and Chrome 159.0.8154.58 produced the same line breaks and block positions in a visual comparison. Letter edges still differ slightly. The reference came from a separate headless Chrome run with scrollbars hidden. [Clox image](docs/images/first-light.png) · [Chrome reference](docs/images/first-light-chrome.png) · [Same HTML](fixtures/first-light.html)

The loader follows CSS family lists, searches system font directories for TrueType files and verifies the family name in the font. It supports regular and bold, plus serif, sans-serif and monospace fallbacks. Clox uses classic `kern` pairs, common encoded Latin ligatures such as `fi` and `ffi`, Arabic joining forms and lam-alef. With `dir="auto"`, the first strong character determines the base direction. Clox reorders mixed Arabic, Latin and numeric runs and mirrors paired brackets while keeping logical UTF-8 offsets for editing and copying. Downloadable fonts, general OpenType substitution and positioning, and the full Unicode bidirectional algorithm remain future work. [Shaping](clox_engine/shape.blood) · [Direction](clox_engine/direction.blood) · [Typography tests](clox_render/typography_tests.blood)

On Wayland, the same 960 × 720 logical window switched live from 100% to 125%, 150%, 200% and back to 100%. Each step verified the physical buffer size and copied both mixed-direction paragraphs, the whole field and the Arabic substring “سلمى”. The screenshot shows 1,200 × 900 physical pixels at 125% with Liberation Sans and an Arabic fallback. [Display check](benchmarks/display.py) · [Page source](fixtures/harbour.html)

![The ferry office in Clox with an English paragraph, an Arabic section and a right-to-left passenger field](docs/images/clox-harbour.png)

## What runs in Blood

| Component | Working today |
|---|---|
| [HTML](clox_engine/html.blood) and [CSS](clox_engine/style.blood) | UTF-8 tree in document order, entities, titles, local anchors, embedded styles, universal, tag, class and ID selectors, compound selectors, child and descendant combinators, specificity, inline declarations and inheritance. |
| [Layout](clox_engine/layout.blood) and [paint](clox_engine/paint.blood) | Block, Flex, Grid and table layout, inline links and styled text, word wrapping, explicit breaks, viewport clipping, backgrounds, glyph masks, image drawing, selection and hit testing. |
| [Media](clox_engine/media.blood) and [workers](clox_engine/workers.blood) | Image and frame decoding, AVI and WAV parsing, playback scheduling, isolated script state and queued messages. |
| [Desktop](clox_desktop/browser.blood) and [input](clox_desktop/input.blood) | Resizable window, tabs, editable paths and URLs, relative links, per-tab history, UTF-8 field editing, buttons, keyboard focus, automatic scrolling to targets and scroll restoration, protected tabs and lazy restore. |
| [Network](clox_net/lib.blood) and [web content](clox_desktop/renderer.blood) | URL and resource policy, cookies, form submission, script execution, site storage, validated messages and renderer recovery. |
| [Renderer](clox_render/main.blood) | Accepts a local file and optional viewport, writes a PNG atomically and reports per-stage time, allocation counts and process memory. |
| [Benchmark](clox_render/benchmark.blood) | Uses the original fixed font to check every visible pixel, node count, command count and full height on each iteration. |

The engine declares zero system capabilities. Blood’s pinned `text.font` and `image` packages decode font tables and image data. Clox handles the outlines, text placement and painting. A separate Blood adapter reads files. The desktop draws its controls and calls SDL3 for the OS window, events, clipboard, audio and presentation. Blood builds the accessibility tree with roles, names, focus, text and selection. Small C adapters publish it through ATK/AT-SPI on Linux and Microsoft Active Accessibility (MSAA) on Windows. [Engine manifest](clox_engine/package.blood) · [Dependency lock](package.lock) · [Window adapter](clox_desktop/window.blood) · [Accessibility tree](clox_desktop/accessibility.blood) · [Linux adapter](clox_desktop/atspi.c) · [Windows adapter](clox_desktop/msaa.c)

### Packages and dependencies

Clox runs independently of Chrome, Firefox, WebKit and V8. The earlier Firefox extension and host serve as comparison tools. The Linux executable loads the bundled SDL3 via `$ORIGIN/lib` and links libc, libm, the loader, ATK, the ATK bridge, GIO, GObject and GLib. The renderer CLI uses libc, libm and the loader. The Linux package includes a pinned development build of SDL 3.5.3 with shared-memory Wayland presentation. Windows ships with SDL 3.4.22. Both packages link native AWS-LC cryptography through Blood’s TLS provider and include its license and notice, the SDL license and ten HTML examples. The local Windows cross-build also includes the MinGW and LLVM notices. C adapters also implement the OS sandbox and communication channel. [Desktop manifest](clox_desktop/package.blood) · [CLI manifest](clox_render/package.blood) · [Linux packaging](packaging/build-linux.py) · [SDL revision](https://github.com/libsdl-org/SDL/commit/5df8c828a11f51b591ae2788b594398245549874)

The Linux hashes cover the Phase 6 build at `f85a495`. The Windows hashes identify the earlier local cross-build used for the Wine checks below. Hosted builds can produce different bytes because the build environment and archive timestamps vary.

| File | Bytes | SHA-256 |
|---|---:|---|
| `build/clox-linux-x64.tar.gz` | 5,110,530 | `8738d960c47ec9cb680e561811688d3feccf034be0b0429080faf5c80ae8eba7` |
| `build/clox-windows-x64.zip` | 3,964,383 | `3e4db1ad295772b9e8074672bd3e3912800c76aa7965b2cca24f1ae245ae2a1a` |
| `build/clox-browser` | 6,843,520 | `4bf8c5f49253701b8a3823395f0bd645fd77a14940d0235066b26600ac45c0bb` |
| `build/windows-x64/clox-browser.exe` | 5,527,040 | `3daebede60a4cfdd0e419ec8ffa1cdcb405f9e8b1fc001367c875f59cd4d6320` |
| `build/clox-render` | 2,017,752 | `858864da6efa769f48c366833b076b9e4a32dcfb3c9271ec575a59d5a712c35c` |

## Linux performance

AMD Ryzen 5 7235HS, Linux 7.3.6-17-omarchy x86-64, Blood 0.0.28 and Clang 23.1.5. Release executables use the generic CPU target, optimization level 1 and LTO off. Blood warns of a Clang 23.1.5 loop-vectorization issue at levels 2 and 3.

The resident HTTP and lazy restore measurements used the Phase 5 Linux executable before the character encoding, form and document size updates. Its SHA-256 was `4942862720c73763f62979e8afced0fde78292c58507cf9c788e78c80923549b`.

### Resident HTTP tabs

**Phase 5 Linux build.** With all 50 interactive pages loaded, the browser and 50 Clox renderers used **76.7 MiB** at the median. Five launch medians ranged from 76.7 to 77.4 MiB for Clox, 770.4 to 809.9 MiB for Google Chrome 159.0.8154.58 and 738.0 to 794.5 MiB for Firefox 162.0.2. The median paired reduction was 90.1% against each browser on these simple pages. The comparison covers a short interval after loading one local HTTP origin. Complex sites, long idle sessions, startup speed and memory pressure need separate measurements. [All 60 launches](docs/measurements/phase5-resident-final.json) · [Benchmark](benchmarks/resident.py)

Each cell shows **current / peak MiB** for the browser’s cgroup v2 scope. The packaged executable passed 60 launches, covering 2,100 requested pages and 300 memory samples.

| Pages | Tabs | Clox | Chrome | Firefox |
|---|---:|---:|---:|---:|
| Static | 20 | 24.8 / 36.1 | 487.6 / 515.0 | 729.9 / 773.5 |
| Static | 50 | 26.1 / 37.2 | 756.6 / 786.5 | 737.6 / 769.3 |
| Interactive | 20 | 44.8 / 56.4 | 467.6 / 497.2 | 695.1 / 721.4 |
| Interactive | 50 | 76.7 / 88.2 | 777.4 / 807.5 | 782.7 / 801.5 |

**Workload.** Each tab requested a distinct uncached path with a unique title and 50 short paragraphs. Interactive pages also had a scripted heading, input and button. The harness checked all paths, copied text from the active page and verified that typing “Ada” changed its heading to “Passenger Ada”. It verified one live Clox renderer per interactive tab for the entire sampling interval. Static Clox sessions had just the UI process. Chrome and Firefox checks covered requests and the active page. Their background tab state was unobserved. All three browsers used their own toolbars in 1280 × 720 outer windows under headless Sway 1.12. The raw trials include browser versions, hashes, flags, preferences and per-launch samples.

**Accounting.** Five fresh profiles per browser and case ran in rotating order. After verifying the page, the harness waited one second and sampled at 150 ms intervals five times. Current memory is the median of the five launch medians of `memory.current`. Peak is the median of the highest `memory.peak` readings per launch through the last sample. These figures include memory the kernel charges to the scope, including file cache and kernel allocations. Swap readings were zero. Full proportional set size (PSS) was unavailable for 50 samples with restricted renderers and 10 with process changes in the packaged run. The comparison uses the same cgroup counters throughout.

**Full tab-count series.** An earlier Phase 5 executable, before final worker and playback changes, passed all 150 launches across 5,280 paths and 750 samples. The table uses the same method and units. Sampled swap was zero. The PSS reads encountered 125 restricted samples and 15 with process changes. The executable’s SHA-256 is `e78e4e73cdc14639f502b7f8a429f0bac041ac3caa0a37428c642574f4795ddf`. Local executable `build/phase5-resident-release` · [Full trial data](docs/measurements/phase5-resident-release.json)

| Pages | Tabs | Clox | Chrome | Firefox |
|---|---:|---:|---:|---:|
| Static | 1 | 23.7 / 35.1 | 261.7 / 263.3 | 564.0 / 625.6 |
| Static | 5 | 23.9 / 35.1 | 304.3 / 308.9 | 633.8 / 664.0 |
| Static | 20 | 24.6 / 36.4 | 458.4 / 484.7 | 668.7 / 705.3 |
| Static | 50 | 25.9 / 37.1 | 754.2 / 777.1 | 681.2 / 753.0 |
| Static | 100 | 28.2 / 39.3 | 1,253.4 / 1,280.5 | 848.3 / 897.0 |
| Interactive | 1 | 24.6 / 36.1 | 263.0 / 299.2 | 612.0 / 625.1 |
| Interactive | 5 | 28.8 / 39.9 | 305.0 / 337.1 | 567.8 / 633.3 |
| Interactive | 20 | 44.7 / 56.1 | 466.2 / 493.5 | 687.8 / 712.6 |
| Interactive | 50 | 76.6 / 88.1 | 773.6 / 797.9 | 738.5 / 780.6 |
| Interactive | 100 | 130.1 / 141.0 | 1,291.8 / 1,312.9 | 874.5 / 913.9 |

### Lazy restore

**Deferring 49 of 50 local articles saved 33.36 MiB, or 65.54%, at startup** using the median of the paired differences and percentages. Once all 50 pages had been visited the two modes used similar amounts of memory. The additional work appeared on first selection. The median total time for 49 switches was 147.385 ms with every page loaded and 191.131 ms when loading on demand. [Packaged build trials](docs/measurements/phase5-restore-final.json) · [Benchmark](benchmarks/measure_restore.py)

| Startup policy | Initial PSS, MiB | Five-run range, MiB | After all visits, MiB | Ctrl+Tab p50 / p95 / max, ms |
|---|---:|---:|---:|---:|
| Load all 50 | 50.89 | 50.72–50.93 | 52.25 | 3.000 / 3.631 / 5.093 |
| Load selected tab only | 17.52 | 17.39–17.62 | 50.10 | 3.817 / 5.112 / 9.203 |

The harness alternated launch order across five pairs of fresh profiles, keeping OS caches and leaving automatic sleep off. Both arms passed the same 50 local HTML paths to Clox. The deferred arm added `--lazy-restore`. Each article had a uniquely colored heading and 1,000 paragraphs. A 960 × 720 window ran under headless Sway with pixman and accessibility off. Tab 49 opened first, then Ctrl+Tab selected tabs 0 through 48. All 500 page visits matched the expected heading color and the first run’s page-area pixels.

After a 0.5-second startup delay and a pixel check, the harness sampled the sole process’s PSS from `/proc/<pid>/smaps_rollup` seven times at 150 ms intervals and repeated the samples after all visits. The table gives medians across launch medians. Each timing series pools 245 key presses from Wayland event delivery to the next window surface commit. The p95 uses nearest rank. Hardware input, compositor scheduling and scanout fall outside this interval. Disk-backed session restore and HTTP retry were checked separately. [HTTP restore test](benchmarks/restore.py)

### Interactive desktop

**One interactive web tab.** In one Phase 5 controlled HTTP form run, the desktop reported 27,868 KiB RSS and its active renderer reported 9,820 KiB RSS. The Phase 4 observation was 26,884 KiB and 8,960 KiB respectively. RSS counts shared pages in both processes. [Reproduce the web test](benchmarks/online.py)

#### Phase 4 local desktop measurements

**With 50 resident local tabs, Clox used 44.99 MiB of median PSS. Closing 49 tabs brought it to 18.42 MiB.** At 50 tabs, 95% of keystrokes reached frame submission within 1.119 ms for typing, 1.915 ms for scrolling and 3.344 ms for switching tabs. These timings run from Wayland keyboard event delivery to the next window surface commit. Compositor scheduling, display scanout and hardware input delay fall outside this interval. [Phase 4 trials](docs/measurements/phase4-trials.json) · [Benchmark](benchmarks/desktop.py)

| Local tabs | Median PSS, MiB | PSS at one tab, MiB | Typing p50 / p95, ms | Scroll p50 / p95, ms | Ctrl+Tab p50 / p95, ms |
|---:|---:|---:|---:|---:|---:|
| 1 | 17.75 | 17.75 | 0.819 / 1.121 | 1.498 / 1.826 | 2.730 / 3.135 |
| 20 | 28.33 | 16.52 | 0.849 / 1.173 | 1.568 / 1.898 | 2.797 / 3.221 |
| 50 | 44.99 | 18.42 | 0.804 / 1.119 | 1.487 / 1.915 | 2.776 / 3.344 |

Each tab held a separately titled local document with an editable field and 1,000 copies of the same paragraph. A 960 × 720 window ran under private headless Sway 1.12 with pixman and accessibility disabled. Five rounds alternated ascending and descending tab counts. Each launch warmed the three actions, then measured 40 of each. The table pools 200 observations per action per tab count, using the median and nearest-rank 95th percentile. With one tab, Ctrl+Tab reactivates that tab. Clipboard text, scroll round trips, tab restoration and the final window pixels passed verification.

PSS is the browser process’s proportional share of resident memory. Each figure is the median of five launch medians, with seven readings from `smaps_rollup` at 150 ms intervals per launch. Every launch used three threads and had zero child processes or open DRM device descriptors at the loaded sample. The highest loaded RSS high-water mark was 55,512 KiB. Compositor and separate GPU memory are outside these measurements. The [Phase 5 HTTP comparison](#resident-http-tabs) used a different workload and memory counter.

**What stays in memory.** Each loaded tab retains its document, styles and navigation state. The active tab caches eight bytes of block geometry per node. When a text field has focus or a timer is scheduled, the desktop also keeps one RGBA frame for partial repaint. Scrolling uses it to skip fully offscreen subtrees and reuses the drawing and keyboard target buffers. Fonts and glyphs are shared across tabs. Named font data has a 24 MiB budget and the glyph cache holds up to 2,048 masks and 2 MiB of mask pixels. Clox returns unused heap pages in batches during tab closing and when one tab remains. [Scroll code](clox_engine/layout.blood) · [Geometry checks](clox_engine/layout_tests.blood) · [Tab lifetime](clox_desktop/browser.blood) · [Font limits](clox_engine/font.blood)

In the last Phase 4 local 50-tab run, anonymous PSS fell from 38,252 to 11,040 KiB after closing 49 tabs. After another 20, 40, 60, 80 and 100 open-and-close cycles, it measured 11,464, 11,484, 11,480, 11,480 and 11,480 KiB respectively. File-backed PSS measured 5,237 KiB at each cycle checkpoint. The shared window mapping reserved 8,100 KiB and accounted for 2,700 KiB of PSS throughout. The page pixels matched at every checkpoint.

**Phase 3 measurements.** The previous local benchmark measured 43.26 MiB PSS with 50 tabs and 19.01 MiB after closing 49. In Phase 4 the loaded median rose by 1.73 MiB and the post-close median fell by 0.59 MiB. The runs used separate sessions. [Phase 3 trials](docs/measurements/phase3-trials.json)

**Phase 2 measurements.** The earlier build (`b33cb6a1eb3e0dfdb316b2efe6805593f00c7ec4c4d7d8c7ded879d9ed80b90e`) measured 18.41, 28.94 and 45.67 MiB at 1, 20 and 50 tabs, then 19.04 MiB after closing 49. At 50 tabs, p95 was 1.595 ms for typing, 1.589 ms for scrolling and 3.485 ms for switching. The two builds ran in separate sessions, so these differences cannot be attributed to a particular change. [Phase 2 trials](docs/measurements/phase2-trials.json)

**Phase 2 physical display.** On a live Hyprland panel at 1920 × 1080 and 125%, Clox received a fractional scale of 150/120 and created three 32-bit Wayland shared buffers at panel resolution. The trace captured surface attachments, commits, buffer releases and a frame callback. One tiled harbour tab measured 26,455 KiB of PSS in this single launch. [Filtered Wayland trace](docs/measurements/phase2-panel.log)

### Field and status updates

In the Phase 3 layout benchmark, updating a field and its one-line status together took **0.163 ms for 100 edits** at the median. A full layout of the same document took **62.903 ms**. The incremental path reduced cumulative allocations by 98.5%. These figures cover layout work only. Script execution, desktop events, painting and SDL presentation are outside the timed interval. [Raw trials](docs/measurements/phase3-layout.csv) · [Blood benchmark](clox_render/measure.blood)

| Layout work for 100 edits | Median elapsed | Cumulative allocated bytes |
|---|---:|---:|
| Full document | 62.903445 ms | 16,508,800 |
| Field and status only | 0.162804 ms | 251,200 |

The 960 × 636 viewport showed a status line and a field above 1,000 paragraphs. Each edit switched the field between “Nadia” and “Nadia!” and changed the name in the status line to match. After one warm-up pair, 21 pairs alternated which method ran first. The benchmark checked drawing counts on every edit. After each batch it compared drawing commands, controls, links and document height with a fresh layout. The byte totals count allocation traffic over a batch. The desktop table above measures resident memory.

### Earlier manifest measurements

The following display comparison and field layout experiment used the earlier manifest build, SHA-256 `1cf3ba56a0fcc360748469b66addb1331680663e96f584281698869ea08e8ba2`.

**All 15 launches reached 117 passengers after 100 button activations.** The initial, ready and final screenshots matched across all three display paths. The same Linux executable ran in a 960 × 720 window with one manifest tab under private headless Sway and pixman. [Raw desktop and layout trials](docs/measurements/manifest-trials.json)

| Display path | Median browser PSS before → after | Median change within a run | Browser CPU for 100 activations, median (range) | Threads |
|---|---:|---:|---:|---:|
| Installed SDL 3.4.22, Wayland | 101.18 → 101.19 MiB | 0 KiB | 1,200 ms (1,070–1,440) | 19 |
| Experimental SDL 3.5.3-dev, Wayland shared memory | 14.65 → 14.65 MiB | 0 KiB | 140 ms (130–160) | 3 |
| Installed SDL 3.4.22, Xwayland | 13.03 → 13.19 MiB | +5 KiB | 110 ms (110–120) | 1 |

With the experimental Wayland library, median browser memory after the workload fell **85.5%** and CPU time fell **88.3%** versus the installed Wayland library. The development library ran from temporary storage for this comparison. Phase 2 now packages that SDL revision. [SDL revision tested](https://github.com/libsdl-org/SDL/commit/5df8c828a11f51b591ae2788b594398245549874)

We alternated five pairs of native Wayland launches and ran five separate Xwayland launches after a warm-up. Each launch activated the button once, reloaded, focused the button and sent 100 Enter presses. Wayland used wtype with a 25 ms delay. Xwayland used XTEST with 5 ms key holds and 25 ms gaps. We allowed 450 ms to settle. Browser CPU sums user and kernel time from `/proc/<pid>/stat`, including painting and presentation. No CPU ticks accrued during the one-second idle intervals before and after the workload at 10 ms resolution.

Proportional set size (PSS) comes from `/proc/<pid>/smaps_rollup` for the browser process. The compositor, Xwayland server and separate GPU memory fall outside these figures. Each column has its own median. One installed Wayland run rose by 12,217 KiB and one Xwayland run rose by 1,611 KiB. The raw trials retain both observations.

#### Field layout

For a text field above 1,000 paragraphs, refreshing only its visible letters took **0.090 ms per 100 edits** at the median. Laying out the entire page took **70.389 ms**. In that earlier build, changing the manifest status line also triggered full layout. The current build can update the field and status together when the status stays on one line at the same height.

| Layout work for 100 edits | Median elapsed | Cumulative allocated bytes |
|---|---:|---:|
| Full document | 70.389402 ms | 14,904,800 |
| Field only | 0.089828 ms | 77,600 |

The isolated Blood benchmark used a 960 × 636 viewport and `<input value='Passenger'>` followed by 1,000 copies of `<p>At sunrise the river turned silver.</p>`. One warm-up pair preceded 21 alternating pairs. Each batch switched between “Passenger!” and “Passenger” 100 times, checked the visible character count on every edit and compared all final drawing commands and document height with a fresh layout. Timing excludes desktop input, script dispatch, pixel painting and SDL. Allocated bytes measure cumulative allocation traffic. [Layout implementation](clox_engine/layout.blood) · [Raw trials](docs/measurements/manifest-trials.json)

### Earlier HTTP reader measurements

The next two experiments used the previous HTTP reader milestone, SHA-256 `4d84c3bac1c4ac9aa6c93ae76df593f2ca6961b371ab7e926e070d35f7a57559`.

#### Memory by display backend

The reader opened 1, 20 and 50 distinct loopback HTTP URLs. Each response had a numbered title and 1,000 copies of `<p>At sunrise the river turned silver.</p>` for about 42 KB per tab. All tabs stayed resident. The 960 × 720 window ran under isolated headless Sway with a 1280 × 720 output, pixman and SDL 3.4.22. Sway confirmed which backend each window used.

| Resident tabs | Native Wayland PSS, KiB | Median MiB | Xwayland PSS, KiB | Median MiB |
|---:|---|---:|---|---:|
| 1 | 103645, 103705, 103549, 103716, 103669 | **101.24** | 13072, 13157, 13178, 13252, 13155 | **12.85** |
| 20 | 113500, 113547, 113682, 113777, 113834 | **111.02** | 20987, 21110, 21072, 21046, 21006 | **20.55** |
| 50 | 129353, 129489, 129444, 129530, 129455 | **126.42** | 36806, 36791, 36662, 36793, 36660 | **35.93** |

One warm-up per configuration preceded five paired launches, reversing backend and tab-count order each round. We sampled the browser process’s proportional set size (PSS) from `/proc/<pid>/smaps_rollup` 450 ms after observing the last response. Window captures matched across both backends at each tab count. A separate run with Xwayland disabled gave native Wayland medians of 101.84, 111.67 and 126.98 MiB.

The move from one to 50 resident tabs added **25.18 MiB on Wayland** and **23.08 MiB on Xwayland**. Most of the difference between display paths was already present with one tab. Process PSS excludes the compositor, Xwayland server, HTTP fixture server and separate GPU accounting. Whole-system costs and performance on a physical desktop still need measurement. Clox uses SDL’s default video selection. On systems with Xwayland, try the X11 path with Wayland fallback using this command.

```bash
SDL_VIDEO_DRIVER=x11,wayland ./build/clox-browser https://www.iana.org/
```

#### Scheduling 50 HTTP loads

The reader milestone skipped redraws when a completed request belonged to a tab outside the visible strip. The worker sent an SDL event on completion so the next request could start promptly. A 100 ms fallback timeout covered missed wake-ups during a load. The current event loop also wakes for the active page’s next timer and for accessibility events. [Loading loop](clox_desktop/main.blood) · [SDL events](clox_desktop/window.blood)

The reader milestone reduced median time from launch to the last loopback response by **84.6%** and browser CPU time by **70.1%** compared with the earlier Clox build. The server handled the same 50 pages sequentially. This measures local request scheduling. Internet latency, time to final paint and performance relative to other browsers require separate tests.

| Measure | Earlier Clox, five runs | Median | Reader milestone, five runs | Median |
|---|---|---:|---|---:|
| Launch to last server response, ms | 1069.5, 1062.6, 1065.7, 1065.4, 1069.3 | **1065.7** | 151.8, 163.9, 151.6, 172.9, 168.1 | **163.9** |
| Browser CPU time, ms | 650, 670, 670, 660, 690 | **670** | 210, 200, 200, 210, 200 | **200** |
| Browser PSS, KiB | 130667, 130504, 130546, 130476, 130504 | **130504** | 130595, 130525, 130572, 130571, 130401 | **130571** |

These native Wayland runs used one warm-up per binary and five alternating pairs. The harness checked server completion every 4 ms and measured user plus kernel CPU time from `/proc/<pid>/stat` after 450 ms of settling. All captures matched. The earlier binary’s SHA-256 was `27cc9509b356d813fc87c34800e27788aaab8cf66b305c2520e87787f3b4d615`. An initial five-pair run before final lint and test edits recorded 1,065.8 to 155.4 ms and 650 to 200 ms of CPU time.

### Earlier local measurements

The next three measurements predate web navigation. They cover the local TrueType renderer and desktop.

#### TrueType renderer

**1.585 ms median** from parsing through painting for First light at 640 × 450. Each trial launched a fresh CLI process. One warm-up preceded 21 measured runs. All 22 PNGs matched byte for byte, with 19 nodes, 170 drawing commands and a document height of 450 px. [Raw measurements](docs/measurements/first-light-trials.jsonl)

| Parse µs | Style µs | Load fonts µs | Layout µs | Paint µs | Total µs | Total range µs |
|---:|---:|---:|---:|---:|---:|---:|
| 18.896 | 13.615 | 513.000 | 16.251 | 998.689 | 1,584.887 | 1,452.379–1,807.894 |

Each column gives its own median. Timing includes font reads and the first glyph rasterization. Process startup, HTML file input, PNG encoding, writing, window display and input handling fall outside this interval. Median peak CLI RSS through painting was **4.84 MiB**. The reported 1,169,193-byte payload counts document data, styles, commands and pixels. Font files, glyph cache, scratch space, spare capacity, input and allocator overhead are excluded from this estimate.

#### Desktop memory by display backend

The same Linux binary displayed Field notes in a 960 × 720 window under isolated headless Sway with a 1280 × 720 output and the pixman renderer. Each configuration had one warm-up and five measured launches, reversing order each round. We sampled the browser process’s proportional set size (PSS) from `/proc/<pid>/smaps_rollup` 800 ms after launch. All 18 full-screen captures matched. These measurements exclude the compositor and Xwayland processes.

| Display configuration | Browser PSS by launch, KiB | Median MiB | Threads |
|---|---|---:|---:|
| Installed SDL 3.4.22, native Wayland | 101815, 101821, 101830, 101719, 101815 | **99.43** | 19 |
| Experimental SDL 3.5.3-dev, native Wayland | 15255, 15257, 15256, 15265, 15255 | **14.90** | 3 |
| Installed SDL 3.4.22, Xwayland | 9059, 9073, 9086, 9067, 9082 | **8.86** | 1 |

The installed Wayland backend used a texture-backed surface. The experimental upstream build supported shared memory and ran from temporary storage for these early trials. [SDL revision tested](https://github.com/libsdl-org/SDL/commit/5df8c828a11f51b591ae2788b594398245549874)

#### Resident tabs and closing pages

In a separate native Wayland session with Xwayland disabled, each tab opened a distinct 42 KB local file containing a numbered title and 1,000 copies of `<p>At sunrise the river turned silver.</p>`. We sampled browser PSS after 850 ms. One warm-up per count preceded five measured launches per count, alternating ascending and descending order. Screen captures matched within each count.

| Resident tabs | Browser PSS by launch, KiB | Median MiB |
|---:|---|---:|
| 1 | 102329, 102313, 102392, 102344, 102411 | **99.95** |
| 20 | 112402, 112488, 112420, 112424, 112380 | **109.79** |
| 50 | 128147, 128178, 128120, 128196, 128040 | **125.14** |

In the last 50-tab launch, closing tabs reduced PSS from **125.04 MiB** to **110.43 MiB** at 20 tabs and **100.58 MiB** at one tab. Both screens matched the corresponding fresh launches. In a separate run, 100 Ctrl+T and Ctrl+W cycles each returned to the original Field notes screen. PSS measured 111.58 MiB after cycles 1, 10, 20, 50, 75 and 100. Shared-library accounting can vary across sessions.

These measurements cover static local documents on one headless Linux configuration. A browser speed or memory ranking requires matched sites, network behavior, scripts, security settings and whole-process measurements. [Performance plan](PLAN.md#performance-lab)

## Standards sample

**All 62 adapted cases passed in Phase 5 and again in Phase 6.** The release Blood probe ran each case in a fresh process from a verified offline cache. Python checked the source digests and adapted the assertion harnesses. This pinned sample covers non-strict boolean literals, strict equality, `if` statements and five DOM selector pages. [Runner and method](benchmarks/standards.md) · [Source hashes](benchmarks/standards.lock.json) · [Phase 5 results](docs/measurements/phase5-standards.json)

| Suite and revision | Cases | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| [Test262](https://github.com/tc39/test262/tree/3bdf15a6e251c469fea90cc613486b84272785a7) · `3bdf15a6` | 46 scripts | 46 | 0 | 0 |
| [Web Platform Tests](https://github.com/web-platform-tests/wpt/tree/c2ded94c20d9e7b6fdba62966c3036960099d871) · `c2ded94c` | 16 selector callbacks | 16 | 0 | 0 |

Phases 3 and 4 recorded 38 passes, eight failures and 16 skips. The eight failing cases used direct `eval`, assignments inside expressions or numbers outside the earlier subset. Phase 5 also verifies six negative parse cases, eight exception propagation cases and two WPT callbacks that check DOM exception type and name. [Earlier results](docs/measurements/phase3-standards.json)

Build the probe with the same compiler and release options as the renderer. The first run downloads pinned sources. Add `--offline` to use the verified cache. The command returns 1 for measured failures and 2 for setup or adapter errors.

```bash
BLOOD_CPU=generic blood --frozen build clox_render.standards.main --release --opt 1 --lto off -o build/clox-standards
python3 -B benchmarks/standards.py --output build/repeat-standards.json
```

## Live site requirements

On 1 January 2027, separate signed-out GET requests used Clox’s document headers (`Clox/0.1`, HTML and XHTML, gzip and deflate). The counts below cover inline JavaScript after decompression and text decoding. They exclude JSON data blocks and external script bodies. Responses vary between requests. The desktop results appear in [Verification](#verification).

| Sample | What the response requires |
|---|---|
| [Google](https://www.google.com/) and [search](https://www.google.com/search?q=example) | The homepage sample had 67,865 bytes of inline JavaScript and a form. It used the query-only fallback. Search returned five inline scripts totaling 92,780 bytes, the largest at 65,020. All five fit the new limits for a page without forms and matched its `script-src` nonce. |
| [Clox on GitHub](https://github.com/amreahmed/CloxBrowser) | The response included an import map, six cross-origin module scripts and 35 stylesheet links. Its policy included a hash, hosts with no explicit scheme and `upgrade-insecure-requests`. Clox uses Static mode to load permitted styles and images. The module scripts stay inactive. |
| [YouTube watch page](https://www.youtube.com/watch?v=jNQXAC9IVRw) | Two policy headers included a Trusted Types requirement, a nonce and `strict-dynamic`. The response carried 42 inline scripts totaling 1,374,591 bytes, the largest at 820,120. It also referenced ten external scripts and six stylesheets. Clox currently accepts one supported policy and up to 24 linked resources. External scripts must fit within the first eight slots. |

**Search replay.** Two captured Google Search responses each contained five inline scripts. A fresh sandboxed Linux renderer ran the scripts in order with a final title assignment carrying the matching nonce. All five ran and the assignment took effect across eight seeds for each response. An earlier build stopped at `typeof Object.create` in the third script. [Prototypes](clox_engine/prototypes.blood) · [Function calls](clox_engine/apply.blood)

An earlier diagnostic build measured 6,448 execution steps, 7,850 function checks, 380 retained local bindings in 62 scopes and 123 object slots during startup. The scripts consumed 879,896 to 898,321 operand bytes and retained 92,525 to 92,705 bytes across the samples.

The 0 ms callback now reaches array operations, `splice` and Base64 decoding. One replay exhausted its 2 MiB operand budget after 23,917 interpreter steps. A separate diagnostic run with temporarily higher limits needed more than four million steps to get past one loop. The 2,000 ms callback succeeded across eight seeds and revealed the page’s own retry and feedback links. Results still fail to appear. [Timer queue](clox_engine/timers.blood) · [DOM tests](clox_engine/hidden_web_tests.blood) · [Base64](clox_engine/base64.blood)

**Script size check.** An earlier Phase 6 run used 15 fresh Linux renderers per size. Each received a title assignment padded with comments across multiple inline scripts. Median time from sending the policy to receiving the first snapshot was 0.60 ms at 64 KiB, 0.70 ms at 92,780 bytes and 0.77 ms at 128 KiB. Peak renderer RSS was 10,072, 10,176 and 10,272 KiB respectively. These timings cover message transfer, parsing and a single assignment. One byte over either limit left the title unchanged.

**Dynamic source check.** A script used `Array(16384).join(...)` to build a space-padded expression ending in `42` and assigned the result of indirect `eval` to the title. Each row covers 15 fresh Linux renderers with string evaluation allowed. Time runs from sending the policy through receiving the first snapshot. Peak RSS is the highest renderer high-water mark across those runs.

| Form present | Expression bytes | Title | Median time | Peak RSS |
|---|---:|---|---:|---:|
| Yes | 65,536 | 42 | 0.558 ms | 10,828 KiB |
| Yes | 65,537 | Static | 0.391 ms | 10,740 KiB |
| No | 131,072 | 42 | 0.693 ms | 10,888 KiB |
| No | 131,073 | Static | 0.453 ms | 10,856 KiB |

An unused function with 8,192 empty blocks allowed a later script to change the title on a page without forms. One more block kept the original title. The corresponding boundary with a form was 4,096 blocks. The tests also exercised 128 nested blocks, 256 local bindings and their first rejected values. [Budget tests](clox_engine/web_tests.blood)

[Document requests](clox_net/lib.blood) · [Policy handling](clox_net/policy.blood) · [Script loading](clox_engine/web.blood)

## Verification

| Check | Linux result |
|---|---|
| Blood check and lint | Both exited successfully. Lint reported two advisories. `Playback` owns the SDL stream handle and stays move-only. `Letter` copies 72 bytes, above the 64-byte advisory threshold. |
| Native, release, AddressSanitizer and UndefinedBehaviorSanitizer | **668/668 passed in each run**. 540 engine, 80 desktop, 14 renderer, 29 network and 5 tab policy tests. |
| [Outline](clox_engine/font_tests.blood) and [typography tests](clox_render/typography_tests.blood) | Fractional edges, holes, curves, family selection, kerning, ligature carets, mixed-direction layout, scaling and clipping passed. |
| [Keyboard](clox_desktop/focus_tests.blood) and [Orca](benchmarks/accessibility.py) | A private D-Bus and Sway session verified 15 AT-SPI focus changes, selected tabs, entry selections and carets, the updated departure caption, multiline notes and the checked bicycle state. Orca 51.2 logged the expected six announcements, including “Passenger name entry Nadia selected” and “Board passenger button”. The harness disabled audio playback. |
| Linux package | Launched from an unrelated empty directory after extraction to a path with spaces. Verified the executable and SDL paths, the worker’s 24-to-22 update, the Memory saver panel and clean exit. The 15 local Linux and 17 cross-built Windows archive files matched the built executables, libraries, notices and ten fixtures byte for byte. |
| [Fixed-font checks](clox_render/render_tests.blood) | Decoded pixels matched at two widths. The benchmark verified 21 measured frames each at 1, 100 and 1,000 blocks. |
| [First light](docs/images/first-light.png) | All 21 repeat launches produced the same 640 × 450 PNG with 19 nodes and 170 drawing commands. |
| [Selectors](clox_engine/selector_tests.blood) and [timers](clox_engine/timer_tests.blood) | Checked first matches, anonymous controls, resource limits, shared captures, rollback, cancellation and ordering at equal deadlines. |
| [Promises and microtasks](benchmarks/online.py) | HTTP and HTTPS pages showed `sync first queued first-chained timer` in order. A click created a promise that resolved after a timer. `Promise.all` combined it with `race` and `allSettled` results and displayed `After click A offline ready`. The PNG renderer’s microtask update matched the expected static text pixel for pixel before a zero-delay timer. |
| [Container layouts](clox_engine/container_tests.blood) and [worker messages](clox_engine/worker_tests.blood) | Verified wrapping, reverse order, nested layouts, row alignment, hidden controls, dynamic styles and renderer messages. Checked isolation, queue order, termination, cyclic object graphs and clone errors. HTTP pages received scalar and nested replies on load and after clicks. |
| [Playback](benchmarks/media.py) | Verified PNG, BMP, JPEG and WebP colors, looping GIF, MJPEG play, pause and replay with keyboard controls and matching glyphs. The SDL disk output contained WAV samples during play and after resume, included background audio during manual sleep and went silent on pause and navigation. |
| [Memory saver](clox_desktop/memory_tests.blood) and [restore](benchmarks/restore.py) | Saved 50 HTTP tabs in order. A private launch ignored the list. A normal restore fetched only the selected page and restored 80 px of scroll. Ctrl+R retried a failed wake after HTTP 503. Only the eligible tab reloaded during the draft and protected-tab test. Forget removed the file. Accelerated clocks checked automatic sleep and rapid reopen protection. |
| [Desktop timers](clox_desktop/timer_tests.blood) and [Sway check](benchmarks/timers.py) | Verified repaint without input, keyboard Stop and Restart, cancellation, zero frames for 600 ms after Stop and one overdue tick on returning after 1.5 seconds in the background. |
| [Departure board](fixtures/departure.html) | The CLI produced 28 nodes, 199 commands and 550 px of document height at 960 × 636. The earlier Phase 3 package passed Start, Restart, final call, departure with 15 aboard and Reset. |
| [Ferry manifest](fixtures/manifest.html) and [text updates](clox_render/text_update_tests.blood) | The CLI produced 25 nodes, 145 commands and 489 px of document height at 960 × 636. Incremental field and status updates matched fresh layout. Tests covered wrapping, fallback fonts, shifted field ranges, scrolling and changes to selected text. |
| [Ferry bookings](fixtures/booking.html) and [interaction tests](clox_desktop/interaction_tests.blood) | The Phase 3 package submitted two local bookings. The first included multiline notes, the noon sailing and a bicycle for EGP 15. The second cost EGP 10. Tests covered required validation, focus after removal, pointer event order, keyboard cancellation and UTF-8 navigation. Patched textarea frames matched fresh pixels at 100%, 125%, 150% and 200%. |
| [Interaction regressions](clox_desktop/form_tests.blood) | Checked rollback and retry, text insertion before the focused field, overlapping controls, hidden inputs after a background resize, and releasing a drag after scrolling. The [parser tests](clox_engine/html_tests.blood) cover inputs at the depth limit. |
| Earlier Wayland checks | Verified local links, scrolling, resize to 390 × 580 and exact pixel restoration after Back and Forward. Dragging the heading and pressing Ctrl+C copied “The last ferry”. The manifest passed pointer activation, UTF-8 editing, drag selection, long values, tab switching, reset and reload. |
| Live HTTPS | Phase 5 private browsing on example.com displayed translated paragraphs and the script-generated “Learn more” link. Tab and Enter opened [IANA’s example domains page](https://www.iana.org/help/example-domains). Earlier Field notes navigation to IANA and /about verified Back, Forward, URLs and selected text. |
| Google homepage | The Linux package centered the logo and search field. Enter submitted `example` and the primary button submitted `القاهرة`. The browser opened each expected query URL. After two seconds the page displayed an 81-character Arabic message with retry and feedback links. [Search replay](#live-site-requirements) |
| [DuckDuckGo Lite](https://lite.duckduckgo.com/lite/) | The centered search form uses the site’s CSS. Both latest submissions requested human verification. Earlier checks returned ten results for `web browser` and `القاهرة`. Back restored all 2,927 characters and the exact 960 × 636 page pixels after opening Arabic Wikipedia. |
| [POST history](benchmarks/online.py) | The extracted package submitted `q=two+words` once on HTTP and once on HTTPS. On each protocol, opening the first article and going Back restored the results without a request. The second link’s click handler wrote to session storage and the next page displayed the value. Clearing site data released the cached renderer. |
| GitHub source files | An earlier Phase 6 build opened the 8-line Blood workspace and navigated to the 76-line Linux build script with Ctrl+L, paste and Enter in the same private window. Both URLs ended in `#LC1`. Text copied from each page contained all source lines, including blank lines and indentation. The comparison excluded the final newline. [Blood](workspace.blood) · [Python](packaging/build-linux.py) |
| GitHub in Static mode | Open [CloxBrowser](https://github.com/amreahmed/CloxBrowser) at 960 × 720, press Tab to reveal **Skip to content**, press Enter and Page Down, then click `workspace.blood`. The file appeared once and all 323 source bytes copied correctly. Back restored 5,051 repository characters and the exact viewport pixels. The sidebar, topic badges, folder icons and circular avatar loaded. Commit details remained placeholders. |
| Wikipedia in Static mode | The [Web browser article](https://en.wikipedia.org/wiki/Web_browser) showed Wikipedia’s SVG wordmark, language label and article thumbnail. Tab revealed **Jump to content**. Enter followed the link and Back restored the earlier pixels. The [Cairo article](https://ar.wikipedia.org/wiki/القاهرة) displayed right-to-left paragraphs alongside the photos on the left. |
| [Live responsive layouts](docs/images/clox-browsing.png) | In the extracted Linux package, resize GitHub and English Wikipedia from 960 px to 480, then 1280, then 960. Both pages restored the original 960 × 636 pixels. At 480 px the GitHub sidebar disappears, folder names stay legible and the header has overlapping breadcrumbs. Some Wikipedia header labels wrap mid-word. The 960 px Chrome comparison also shows differences in header spacing, controls and icons. |
| [HTTP and HTTPS section links](benchmarks/online.py) | Both active and Reader pages jumped to a heading below the fold. Back restored a 40 px scroll offset and Forward returned to the heading. The server recorded one GET per document across all three actions. |
| Reddit | The [programming community](https://www.reddit.com/r/programming/) showed the empty Reader notice. No discussions were visible. |
| YouTube in Reader | The packaged browser displayed “Me at the zoo”, a duration of 0:19, the publication date 2005-04-23, Film & Animation and description text. Video streaming and playback remain open. [Watch page](https://www.youtube.com/watch?v=jNQXAC9IVRw) |
| Direct image documents | The browser displayed a 640 × 450 PNG over HTTPS. An HTTP test followed a linked image, checked pixels and Back, opened a gzip image with inline disposition and rejected attachments, invalid bytes and oversized decoded data. [PNG](https://raw.githubusercontent.com/amreahmed/CloxBrowser/main/docs/images/first-light.png) · [Sandbox tests](benchmarks/sandbox.py) |
| [Controlled HTTP and HTTPS sites](benchmarks/online.py) | Observed concurrent CSS and JavaScript responses, script-driven input and timer updates, GET and POST bodies, a Secure cookie, password clipboard protection and same-origin enforcement across ports. On both protocols a gzip page larger than 1 MiB submitted only `q=two+words`, omitting hidden values and button data. Blocked script loads suppressed form submission. The browser enforced a same-origin policy on a page with a 20 kB external script, a template literal, optional chaining and an external stylesheet. The rendered pixels confirmed that the permitted script and style took effect. Inline code, inline styles and a prohibited image stayed blocked. Unsupported policies and HTTP password pages opened in Reader mode. |
| [Script policy and size limits](benchmarks/online.py) | On HTTP and HTTPS, five matching inline scripts totaling 92,780 bytes updated the document. Scripts with a missing or wrong-case nonce stayed blocked, and the server received no external script request. An oversized gzipped external script prevented an earlier inline change. A 404 allowed that change. |
| [Site data](clox_desktop/broker_tests.blood) | Checked cancelled requests, stale writes, separate origins, separate tab sessions, persistence after restart, private profile isolation, clearing site data and preservation of locked or malformed profiles. |
| [Renderer isolation](benchmarks/sandbox.py) | Checked Linux seccomp and resource limits, active and reader messages and rejection of invalid frames. Verified image dimensions and a single media transfer across a timer update. After a script error, empty containers exposed the fallback link and discarded storage writes. Successful timers and storage writes kept the page active. After a forced renderer exit the page stayed visible. Ctrl+R launched a new process and restored form interaction. |
| [Network checks](clox_net/lib_tests.blood) and [TLS probe](benchmarks/transport.py) | Checked URLs, private destinations, cookie scope, redirects, response types, decompression, limits, UTF-8 validation, byte order marks, Windows-1252 conversion and unsupported character sets. The Linux browser opened gzip documents of exactly 4 MiB after decompression in active and Reader modes. One additional byte triggered the 4 MiB notice. Accepted a temporary trusted certificate for the correct host and rejected a mismatched host and an untrusted issuer before an HTTP request reached either server. |
| [Comparison tools](packaging/check.mjs) | 588 portable Blood tests and 9 extension tests passed. The comparison host built and passed its ranking check. |
| [Workflow](.github/workflows/phase1.yml) | The Linux job includes the HTTP restore and playback checks. Both jobs passed at [f0be302](https://github.com/amreahmed/CloxBrowser/actions/runs/53144584937). The extracted Linux package passed controlled HTTP and HTTPS checks from a path containing spaces. The native Windows ZIP passed integrity checks for all 15 files, including the ten HTML examples. See [hosted runs](https://github.com/amreahmed/CloxBrowser/actions/workflows/phase1.yml) for each commit. |

### Windows verification

The Windows x64 executable targets `x86_64-pc-windows-msvc` with Blood 0.0.28. The local cross-build used Clang and LLD 23.1.5, Microsoft VC x64 14.44.35207 startup and CRT libraries, MinGW-w64 14.0.0 headers and import libraries and Wine 11.23 UCRT declarations for the TLS adapter. A second build with the same output name matched byte for byte. Wine 11.23 ran the extracted ZIP on a private display with Liberation fonts. The [Windows probe](packaging/windows-smoke.c) verified selected tab, focus, field name and selection through MSAA after resizing. It copied “Nadia”, pasted “Nadia — مرحبا 🚢” and copied the whole value back exactly as UTF-16. The local worker demo reached “Ferry full” after 12 keyboard activations from 24 seats.

| Separate Wine launches | Client pixels on launch | Client pixels after resize |
|---|---:|---:|
| 96 DPI · 100% | 960 × 720 | 832 × 624 |
| 120 DPI · 125% | 1200 × 900 | 1072 × 804 |
| 144 DPI · 150% | 1440 × 1080 | 1312 × 984 |
| 192 DPI · 200% | 1920 × 1440 | 1792 × 1344 |

The extracted Windows ZIP displayed a loopback HTTP site, example.com and the Google homepage over HTTPS in Reader mode under Wine. The Google probe also verified private mode and nonempty document text. A loopback page with exactly 4 MiB of HTML loaded both uncompressed and with gzip. MSAA exposed the visible `<noscript>` text and link while the browser stayed on the requested URL. MSAA confirmed the page titles and Ctrl+L returned each exact URL. Wine could not create a low-privilege AppContainer, so the browser used its passive fallback. The executable requires `VCRUNTIME140.dll` and `VCRUNTIME140_1.dll`. [Microsoft Visual C++ x64 Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe)

**Native Windows isolation.** Each navigation gets a fresh low-privilege AppContainer with zero capabilities, one inherited pipe and a job that limits memory, CPU time, UI access and child processes. The broker checks the suspended renderer’s package identity and effective permissions. It removes the temporary AppContainer profile after startup and before sending page data. Windows loads SDL on the first desktop call so the renderer can start without it.

**Installation permissions.** ZIP archives omit NTFS permissions. The Windows workflow stages the browser and its dependencies in a dedicated `C:\Program Files\Clox Browser` directory and grants restricted application packages (`S-1-15-2-2`) read and execute access there. For the same setup, place the extracted files in that directory and run the following in an elevated PowerShell window.

```powershell
icacls.exe "$env:ProgramFiles\Clox Browser" /grant '*S-1-15-2-2:(OI)(CI)(RX)' /T
```

**Windows Server 2025 results.** The sandbox probe verified the renderer’s restrictions, messages and lifecycle. The online probe loaded the packaged manifest over loopback HTTP. Clicking the button ran JavaScript in the sandbox and updated the selected tab’s title. The desktop probe verified resize, focus, selection and multilingual clipboard operations at 96 DPI through MSAA and the Windows clipboard. [Sandbox probe](packaging/windows-sandbox.c) · [Online fixture server](packaging/windows-online.mjs) · [Workflow](.github/workflows/phase1.yml)

In the Phase 3 checks, the Windows CLI produced 21 identical First light PNGs under Wine. With matching fonts, their SHA-256 matched Linux at `2b0a54fbc4cf3bd2fcb99640f979adc702f4abd7de6fa6b75d3d66099af808ed`. The Windows fixed-font benchmark also verified each warm-up and 21 measured frames per size for 1, 100 and 1,000 blocks.

**Native renderer baseline.** Windows Server 2025 passed 62 desktop tests and 185 portable Blood tests, including the authored family order check for Segoe UI. The fixed-font renderer verified every pixel in a 640 × 360 viewport. Each row reports independent medians in microseconds from 21 frames after one warm-up. The total includes all four stages. The `renderer-windows-2025` artifact includes the trials and a separate 640 × 450 TrueType render of First light. [Native run at a3782f6](https://github.com/amreahmed/CloxBrowser/actions/runs/53079434689) · [Pixel check](clox_render/benchmark.blood)

| Blocks | Parse | Style | Layout | Paint | Total |
|---:|---:|---:|---:|---:|---:|
| 1 | 1.1 | 1.1 | 0.5 | 11.7 | 14.6 |
| 100 | 21.8 | 11.4 | 60.0 | 176.4 | 272.9 |
| 1,000 | 271.7 | 122.5 | 150.6 | 174.8 | 721.1 |

**Remaining Windows checks.** The hosted runner had one display. Repeat the probe with two different display scales. It checks the destination monitor, DPI, retained selection and F6 focus. With a Windows screen reader running, open the manifest and verify the passenger field, selected text, tab, toolbar and button announcements.

## Reproduce on Linux

Install Blood 0.0.28, Clang, Python 3.12 or newer, CMake, pkg-config, binutils, patchelf, the development files for ATK, the ATK bridge, GLib, Wayland, XKB, EGL and X11, and OS CA certificates for HTTPS. The transport probe uses OpenSSL 3. The HTTPS desktop test also uses bubblewrap with user namespaces and a temporary CA bundle visible only to the test browser. Install Liberation TrueType fonts plus DejaVu Sans or Noto Sans Arabic for the multilingual checks. The build script downloads and verifies the pinned SDL archive on first use. Run from the project root. The CLI defaults to 800 × 600. [Ubuntu packages](.github/workflows/phase1.yml)

```bash
mkdir -p build
export BLOOD_CPU=generic
blood pkg fetch
blood --frozen check
blood --frozen lint
python3 packaging/build-linux.py
ln -sfn libSDL3.so.0 build/lib/libSDL3.so
export LIBRARY_PATH="$PWD/build/lib"
export LD_LIBRARY_PATH="$PWD/build/lib"
blood --frozen test --engine native
blood --frozen test --engine native --release
blood --frozen test --engine native --asan
blood --frozen test --engine native --ubsan
blood --frozen build clox_render.main --release --opt 1 --lto off -o build/clox-render
blood --frozen build clox_render.bench.main --release --opt 1 --lto off -o build/clox-bench
./build/clox-render fixtures/first-light.html build/first-light.png 640 450
./build/clox-browser fixtures/booking.html https://www.iana.org/
```

Desktop measurement uses private headless Sway, wtype, grim and wl-clipboard. The playback test uses Pillow and FFmpeg to generate media and SDL’s disk output to inspect audio samples. The screen reader check also uses D-Bus, AT-SPI with introspection bindings, PyGObject and Orca 51. It sets `CLOX_ACCESSIBILITY=1` and clears `NO_AT_BRIDGE` in the test session.

```bash
python3 -B benchmarks/sandbox.py
python3 -B benchmarks/transport.py
python3 -B benchmarks/online.py --tls
python3 -B benchmarks/display.py
python3 -B benchmarks/timers.py
python3 -B benchmarks/restore.py
/usr/bin/python3 -B benchmarks/media.py
python3 -B benchmarks/measure_restore.py --output build/repeat-restore.json
python3 -B benchmarks/desktop.py --output build/repeat-desktop.json
/usr/bin/python3 -B benchmarks/accessibility.py
```

The resident comparison needs a systemd user session with cgroup v2 memory accounting. Supply a Firefox executable and use `--chrome` if Chrome is installed outside `/opt/google/chrome/chrome`. The first command repeats the packaged 20- and 50-tab measurements. The second uses the archived earlier executable for the full series. Omit `--clox build/phase5-resident-release` to run the full series on the current build.

```bash
python3 -B benchmarks/resident.py --firefox /path/to/firefox --tabs 20 50 --output build/repeat-final.json
python3 -B benchmarks/resident.py --clox build/phase5-resident-release --firefox /path/to/firefox --output build/repeat-resident.json
```

To repeat the field and status comparison with the same release settings, run the Blood benchmark.

```bash
blood --frozen build clox_render.measure.main --release --opt 1 --lto off -o build/clox-layout-bench
./build/clox-layout-bench > build/repeat-layout.csv
```

To reproduce the TrueType timing, use the preceding sample render as a warm-up. Run the following in Bash. The median of `total.ns` divided by 1,000,000 gives milliseconds. The fixed-font benchmark nests these fields under `metrics`.

```bash
for trial in {1..21}
do
  ./build/clox-render fixtures/first-light.html build/repeat.png 640 450 || break
  cmp build/first-light.png build/repeat.png || break
done > build/repeat.jsonl
./build/clox-bench 1 > build/repeat-bitmap-1.jsonl
./build/clox-bench 100 > build/repeat-bitmap-100.jsonl
./build/clox-bench 1000 > build/repeat-bitmap-1000.jsonl
```

## Current limits and next steps

**Linux has passed the documented workloads for Phases 1 through 5.** Windows Server 2025 passed the desktop, sandbox and interactive HTTP probes. Wine also covered the local worker demo and web reader. Phase 6 is underway. Complete the live browsing checks and visual comparisons before Phase 7 desktop polish and release work. [Roadmap](PLAN.md#phase-6-everyday-browsing)

Local UTF-8 `.html` and `.htm` paths include simple `file:///` paths. Local pages use a strict parser with limits of 1 MiB of input, depth 128, 32,768 nodes, 64 KiB of embedded CSS and 256 selectors. Unsupported markup, CSS or scripts can prevent a local page from opening. Web pages use separate loading limits and skip unsupported CSS declarations individually. Rendering surfaces allow up to 4,096 pixels per axis. [Network and isolation](#network-and-isolation) · [Layout and media](#layout-and-media)

1. **Broaden site coverage.** Target the first unsupported JavaScript and DOM operations on each site. Add `async`/`await`, modules, Fetch, CORS and support for more site policies. Compare text and layout with Chrome and expand streaming media support.
2. **Finish Windows acceptance.** Verify the installer’s permissions, mixed-DPI monitor migration, screen reader output and live HTTPS browsing on Windows x64.
3. **Measure longer sessions.** Repeat matched browsing flows on both platforms, including large apps, mixed origins, memory pressure, real idle intervals and wake delays under network load. Compare speed on workloads that reach the same usable state.
4. **Before daily use.** Complete the isolation and privacy review, native cross-platform tests, packaging, signed updates and published performance comparisons in the release checklist. [Release checklist](PLAN.md#release-checklist)

## Historical Milestone 1 bitmap benchmarks

The following archived measurements used the earlier fixed-font renderer. Each size ran in its own process with one warm-up and 21 measured renders. The table gives medians in microseconds and the observed range of total times. Stage medians were calculated independently.

| Blocks and raw trials | Parse µs | Style µs | Layout µs | Paint µs | Total µs | Total range µs |
|---|---:|---:|---:|---:|---:|---:|
| [1](docs/measurements/render-1.jsonl) | 0.972 | 1.323 | 0.351 | 17.011 | **19.636** | 19.026–24.576 |
| [100](docs/measurements/render-100.jsonl) | 22.492 | 4.959 | 7.715 | 50.925 | **86.191** | 84.919–118.582 |
| [1,000](docs/measurements/render-1000.jsonl) | 214.111 | 37.510 | 65.693 | 51.376 | **370.835** | 365.184–717.335 |

Each block contains four letters and a solid background. At 640 × 360, the first 30 blocks fill the viewport. Both larger documents paint 150 commands. Clox still parses, styles and lays out all 1,000 blocks in the largest case, producing 2,001 nodes and 12,000 pixels of document height. Timing starts with an in-memory HTML string and ends at the painted frame. Startup, file I/O, PNG encoding, verification, reporting and teardown fall outside the timed interval.

| Blocks | Allocations per render | Cumulative bytes allocated | Estimated payload at paint, bytes | Peak process RSS, MiB |
|---|---:|---:|---:|---:|
| 1 | 12 | 924,056 | 922,468 | 3.05 |
| 100 | 17 | 982,576 | 964,276 | 3.07 |
| 1,000 | 17 | 1,299,376 | 1,281,076 | 3.44 |

The framebuffer alone occupies 921,600 bytes. The payload estimate counts the tree, styles, drawing commands and pixels, excluding the source, spare capacity and allocator overhead. Cumulative allocation counts include temporary buffers. RSS is the highest process memory reading reported through the sample, including warm-up and previous trials. A separate Blood heap profile of the 1,000-block run recorded a **1.3 MiB tracked heap peak and zero live allocations at exit**.

### Milestone 1 optimizations

The parser reserves tree storage up front. Layout measures words only when a space might cause wrapping. The painter copies filled scanlines and writes fully visible, unscaled glyphs directly. The CLI also transfers the validated input buffer into a string without an extra full-file copy.

In a separate 1,000-block comparison, two Milestone 1 Clox builds alternated order across ten pairs of processes. Each process used one warm-up and 21 verified renders. The median of the process medians went from 359.740 to 249.548 µs. The median reduction calculated within each pair was **31.0%**. Per-render allocations fell from 26 to 17 and cumulative bytes from 1,566,840 to 1,299,376, a **17.1% reduction in allocated bytes**. [All 420 paired samples](docs/measurements/optimization-1000.jsonl)

Absolute timings varied between the single-process baseline and the repeated comparison. Use the paired runs to assess the changes. These results cover a synthetic renderer workload. A speed or RAM ranking against other browsers requires equivalent pages, features, security settings and whole-process measurements in the desktop product.
