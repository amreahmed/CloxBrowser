# Clox Browser

**Standalone desktop browser · Linux x86-64 and Windows x64 · 1 January 2027**

**Everyday browsing comes first.** Build the browser and its engine in Blood. Make real sites usable and compare their appearance and behavior with Chrome before spending more time on the desktop shell. Track time to a usable page and whole-browser memory at equal functionality. Protect drafts and keep audio playing. [Phase 6 milestones](#phase-6-everyday-browsing)

[Engine](#the-engine-decision) · [Renderer](#first-milestone) · [Desktop](#second-milestone) · [Interface](#interface) · [Memory saver](#memory-saver) · [Performance lab](#performance-lab) · [Roadmap](#roadmap) · [Release](#release-checklist)

## The engine decision

**Clox owns the entire engine.** Implement HTML, DOM, CSS, layout, text shaping, painting, compositing, JavaScript, web APIs, networking, storage, media, browser controls and tab management in Blood. Use Blood bindings at OS boundaries for windows, input, accessibility, graphics surfaces, sockets, process isolation and platform trust services. Document every platform dependency and audit the shipping binary and process tree. Exclude embedded webviews, browser subprocesses and external JavaScript runtimes.

Context.dev’s Blood Browser demonstrates an independent engine. Its JavaScript and web platform live alongside its DOM, HTML, CSS, layout and paint packages. Playwright’s Chromium connector speaks CDP to its own server. Its focus is headless automation and it lists gaps including audio and video playback. Use it as a reference for implementation ideas and a separate headless comparison. Build the Clox source independently. [Engine description](https://bloodbrowser.context.dev/#engine) · [Package dependencies](https://github.com/context-dot-dev/blood-browser/blob/main/pkg/engine/package.blood) · [Support matrix](https://github.com/context-dot-dev/blood-browser/blob/main/docs/SUPPORT.md)

**Language boundary.** Context.dev links `kernel.c` for an optional JavaScript acceleration tier. Clox will write any future native code generator in Blood too. Check the source manifests for linked C or C++ code as well as the final runtime dependencies. Keep build tools and external comparison harnesses outside the shipped browser. [JavaScript backend manifest](https://github.com/context-dot-dev/blood-browser/blob/main/pkg/jsjit/package.blood) · [Execution tiers](https://github.com/context-dot-dev/blood-browser/blob/main/docs/JS-JIT.md)

**Current checkout.** Blood 0.0.28 builds the desktop browser and PNG renderer for Linux x86-64 and Windows x64. Both use `clox_engine/` for HTML, CSS, layout, TrueType text, media decoding, painting and JavaScript. The desktop starts an isolated Clox process per supported web navigation and releases it when the page can run without a renderer. `clox_net/` uses pinned Blood HTTP and TLS packages with native AWS-LC cryptography. `clox_local/` loads installed fonts. `clox_desktop/` draws controls, handles playback, builds the accessibility tree and uses `clox_core/` to rank idle tabs. SDL3 handles windows, events, clipboard, audio and presentation. C adapters provide process isolation and expose accessibility through Linux AT-SPI and Windows MSAA. The Firefox prototype serves as a comparison tool. [Implementation report](REPORT.md) · [Launch instructions](REPORT.md#try-it)

## First milestone

**Linux x86-64 and Windows x64 passed the renderer checks.** With matching fonts, the standalone renderer produced identical PNGs for the same local page across 21 launches each on Linux and under Wine. The native Windows Server 2025 job verified the fixed-font frames at 1, 100 and 1,000 blocks. [Windows baseline](REPORT.md#windows-verification) · [Sample image](docs/images/first-light.png) · [Measurements and reproduction](REPORT.md#linux-performance)

| Parallel work | Deliverable | Acceptance test |
|---|---|---|
| Document | Tokenize a bounded UTF-8 input into a compact tree with node IDs, attributes and decoded text | Match expected tree and text for nesting, entities, missing end tags and empty input |
| Style and layout | Match tag, class and ID selectors, apply cascade and inheritance, lay out block boxes and wrap simple text | Match computed colors, line breaks and box coordinates at two widths |
| Paint | Draw rectangles and antialiased TrueType outlines into an RGBA buffer, clipped to the viewport | Verify proportional advances, grayscale edges, partial scroll clipping and fixed-font reference pixels at two widths |
| Measurement | Record parse, style, layout and paint durations, allocation counts and bytes, estimated payload and peak process memory. Profile live heap separately | Repeat at 1, 100 and 1,000 blocks, verify output on every run and release each document |

The engine uses preorder node IDs, integer CSS box dimensions, 1/64 px text advances and 0xRRGGBBAA colors. Keep the fixed 6×8 character cell for deterministic test images and the original microbenchmark. The native jobs publish the renderer sample image and release measurements with each successful run. [Native workflow](.github/workflows/phase1.yml)

## Second milestone

**Linux passed the desktop checks. Windows still needs mixed-DPI and screen reader testing.** Launch `./build/clox-browser` on Linux. Ctrl+L opens the address field. F6 and Shift+F6 move between the page, tab strip and toolbar. Tab and Shift+Tab reach individual controls. Each loaded tab keeps its document, field values, focus, history and scroll position. Only the active page holds drawing commands and block geometry. Tabs share font files and a glyph cache capped at 2,048 entries and 2 MiB of mask data. [Interactive demo](docs/images/clox-manifest.png) · [Verification](REPORT.md#verification)

| Area | Acceptance evidence |
|---|---|
| Keyboard and accessibility | Toolbar and tab strip traversal, roles, names, focus and selections passed. The [Linux screen reader check](benchmarks/accessibility.py) now verifies 15 AT-SPI focus changes across the manifest and bookings pages and six Orca announcements through the speech log. |
| Text fidelity | Installed TrueType family lookup, kerning, common ligatures and mixed Arabic and Latin runs work for the tested subset. [Page, field and partial selection checks](benchmarks/display.py) passed at 100%, 125%, 150% and 200%. |
| Memory and responsiveness | The physical Wayland panel used shared buffers at 125%. Scrolling reuses geometry. The Phase 2 build used 45.67 MiB median PSS with 50 resident local tabs and 19.04 MiB after closing 49. [Phase 2 trials](docs/measurements/phase2-trials.json) · [Current results](REPORT.md#lazy-restore) |
| Windows | Windows Server 2025 passed resizing, Unicode clipboard and MSAA focus and selection at 96 DPI. Four separate DPI configurations passed under Wine. Run the [native probe](packaging/windows-smoke.c) on Windows with two differently scaled displays and confirm navigation and announcements with a Windows screen reader. |

The desktop now checks tab activity before unloading a document. It uses the Blood policy in `clox_core/` for automatic sleep and rechecks the chosen tab’s identity, revision and eligibility before releasing it. [Memory saver](#memory-saver) · [Protection tests](clox_desktop/memory_tests.blood)

## Dynamic pages and Internet access

**Stage 3 is complete for local dynamic pages on Linux.** Run `./build/clox-browser fixtures/booking.html` and press Tab to start a booking. The Blood interpreter handles bounded expressions, functions, loops, arrays, objects, event listeners and timers. The form checks required fields, computes a fare, inserts a styled ticket and clears the passenger details for another booking. A failed callback rolls back script changes while preserving user edits. [Ferry bookings](fixtures/booking.html) · [Departure board](fixtures/departure.html) · [Interpreter](clox_engine/script.blood)

Fields and visible wrapped blocks can update in place when the geometry stays fixed. Eligible edits and timers repaint the affected rows. Changes to block height, the tree or font availability trigger full layout. The Phase 3 standards baseline recorded 38 passes, eight failures and 16 skips across the two suites. [Standards sample](REPORT.md#standards-sample) · [Layout comparison](REPORT.md#field-and-status-updates) · [Desktop measurements](REPORT.md#interactive-desktop)

**Stage 4 passed the Linux checks for the first interactive websites.** Run `./build/clox-browser --private https://www.iana.org/`. The browser handles HTTP, verified HTTPS, redirects, cookies, origin storage and same-origin forms. A sandboxed process handles web content, including a subset of author CSS, scripts, input events and timers. Reader mode covers pages with unsupported policies. Ctrl+R restarts a stopped page. Windows Server 2025 passed the AppContainer checks and ran an interactive HTTP page. Wine exercised Reader mode. [Network and isolation](REPORT.md#network-and-isolation) · [Online tests](benchmarks/online.py) · [Windows verification](REPORT.md#windows-verification)

**Stage 5 passed the Linux compatibility and memory checks.** Flex and Grid cover common arrangements. Mixed Arabic and Latin text supports automatic direction. The engine decodes images, plays short WAV and Motion JPEG clips and runs dedicated workers on a cooperative queue. All 62 adapted standards cases passed. The private browser followed the script-generated link on example.com. Try `./build/clox-browser fixtures/worker.html` or open **Check ferry capacity** from Field notes. [Supported features](REPORT.md#what-works-online-and-locally) · [Worker example](fixtures/worker.html) · [Standards cases](docs/measurements/phase5-standards.json)

## Architecture

| Planned Blood component | Responsibility | Speed and RAM strategy |
|---|---|---|
| Desktop shell and `clox_core` | Trusted UI, history, permissions, search, session records and tab policy | Present the active tab first, keep input independent of indexing and restore work |
| Document and style | HTML tree construction, DOM mutation, selectors, computed styles and events | Measure compact node arrays, document-scoped storage, interned names and shared immutable styles. Invalidate only affected subtrees |
| Layout and graphics | Inline and block layout, scripts and fonts, flex, grid, scrolling, paint and compositing | Reuse line and glyph results, clip offscreen work and repaint damaged regions. Bound decoded image and surface caches by bytes |
| Script runtime | ECMAScript parser, bytecode interpreter, objects, garbage collection, tasks, promises and DOM bindings | Allocate a realm on demand, measure pause times and retained heaps. Benchmark interpreter improvements before adding a native tier |
| Network and storage | URL handling, HTTP, TLS integration, cookies, cache, origin storage, downloads and private sessions | Stream responses with backpressure, cap buffers, partition caches by site and release idle connections |
| Platform and isolation | OS adapters, sandboxed renderers, constrained IPC, resource brokers and crash recovery | Count every process and shared mapping. Reclaim dead renderer state and keep site boundaries under memory pressure |

Keep page content isolated from trusted controls. The browser owns navigation, permission prompts, origin checks and access to disk and network. Validate IPC lengths, handles and navigation generations. Retire stale requests on navigation. Release document resources when the last valid reference disappears, including script wrappers, asynchronous callbacks, detached nodes and graphics buffers. Track retained bytes by owner after each close.

## Interface

**Default view.** A compact horizontal tab strip sits above one clean address bar. The page gets the rest of the window. A single button moves the tabs to a resizable vertical sidebar. The user keeps the same selected tab, group order, back stack and pinned tabs in both views.

### Visual system

| Element | Proposed design |
|---|---|
| Identity | Open circular C with a diagonal cut. Indigo and sky blue for the mark. Neutral browser controls keep the sites’ icons legible. |
| Geometry | 36–40 px tab row, 44–48 px toolbar, 32–36 px address field. Use a 4 px spacing grid, 8–10 px corners for tabs and 16 px for popup panels. Provide comfortable density for touch. |
| Color | Light surfaces `#F9FAFC` and `#E5E9F0` with ink `#1E273B`. Dark surfaces `#1A1E29` and `#282D3A` with text `#EFF2FF`. Use `#3C52C9` for the primary action and a lighter focus color in dark mode. Respect OS contrast settings. |
| Typography | System UI at 13–14 px for controls, 12 px for secondary metadata, 20–24 px for panel headings. Keep the address readable at large text sizes. Use system fallbacks for Arabic and other scripts. |
| Motion | 100–160 ms for a tab or panel transition. Use transform and opacity, stop work in hidden windows and honor reduced motion. Input, focus and navigation change immediately. |
| New tab | One locally bundled landscape, day/night and plain options, Clox mark, a search field, four to eight shortcuts and the Memory saver status. Decode the wallpaper once at display size and share where possible. Keep an instant plain fallback. |

### Flows to design and test

1. **Open and navigate.** `Ctrl+L` selects the actual address. Use one URL parser for navigation and display. Test IDN handling, origin display, certificate warnings and permission indicators. Separate local results into switch-to-tab, bookmarks and history. Keep remote suggestions opt-in for Clox additions. In private mode use only eligible private-session information.
2. **Find work.** The new-tab search first matches open tabs. Test `Ctrl+Shift+Space` for OS and IME conflicts before making it the configurable command shortcut. Support `>` commands, arrow keys, Enter, Escape and focus restoration. A slow Blood result may reorder a fresh list before interaction. Freeze the selection once the user moves through results.
3. **Manage many tabs.** Keep a minimum useful tab width, horizontal scrolling and an all-tabs list. Pin, mute, drag between windows, select multiple tabs, reopen with `Ctrl+Shift+T` and offer a keyboard equivalent for each drag. In vertical mode use a 220–320 px sidebar with a 48 px collapsed rail. Show full titles on focus. Render rows near the viewport and preserve the accessibility tree.
4. **Workspaces.** Start with Personal and Work as optional organizational groups. A workspace changes which tabs are shown. Separate Clox profiles provide storage separation. Switching workspace preserves audio, active transfers and selection. Show playing audio from a hidden workspace so it can be muted.
5. **Memory saver.** A leaf button opens a small panel with time thresholds, reasons, explicit sleep and wake actions and per-site exemptions. A moon and an accessible “Sleeping” label identify unloaded tabs. Return the cached title immediately on wake, show real loading or offline feedback, and keep the original session entry if reload fails.
6. **Split view.** Add side-by-side browsing after single-pane focus is solid. Always show which pane owns the address, permissions and shortcuts. Protect both visible panes from unloading. Collapse to one pane when space is tight and preserve the pair.
7. **Privacy and downloads.** Keep protection settings, exceptions, certificates and permission decisions in trusted browser surfaces. Expose native tracking protection and per-site controls first. Keep downloads, progress, pause, retry, reveal and warnings accessible from the toolbar. Plan a clear history and site-data flow with a preview of the selected scope.
8. **System fit.** Support Wayland fractional scaling, middle-click and Linux primary selection. On Windows preserve resize borders, system menu, snap layouts, title bar double-click and per-monitor DPI. Check 100%, 125%, 150% and 200% scale, keyboard-only use, screen readers, RTL layout, mixed Arabic/English URLs, touch targets and OS high contrast.

## Memory saver

**Shipped behavior in the Phase 5 packages.** The leaf beside the address opens a panel with the sleeping count, actions for each tab and reasons for keeping a page awake. Ctrl+Shift+S sleeps eligible background tabs. Ctrl+Shift+M protects the selected tab. The panel also saves exemptions for an exact web origin. Private windows disable Memory saver. [Panel](docs/images/clox-memory.png) · [Controls and saved tabs](REPORT.md#memory-saver-and-lazy-restore)

Automatic sleep starts off. Ctrl+Shift+A cycles through 30, 10 and 60 minutes, then off. Each window keeps its own setting. Automatic sleep protects the selected tab and two most recently viewed loaded background tabs, releases at most one page every 30 seconds and grants 30 minutes of protection after a return within 60 seconds. Both manual and automatic actions skip edited pages, submissions, live renderers, event handlers, timers, audio, video, pending or failed loads and protected tabs or sites. [Policy](clox_desktop/memory.blood) · [Panel commands](clox_desktop/memory_panel.blood)

In-window sleep preserves the tab’s scroll position, history and session storage. **Save tabs for lazy restore** records reloadable titles, addresses, scroll positions, order and selection in the profile. Start with `--lazy-restore` to load the selected page and fetch others on demand. The packaged Linux browser used 17.52 MiB median initial PSS with one of 50 local articles loaded and 50.89 MiB with all 50 loaded. First wakes reached a Wayland surface commit within 5.112 ms at p95. [Session format](clox_desktop/session.blood) · [Paired measurements](REPORT.md#lazy-restore)

### Further performance experiments

1. **Restore only what the user sees.** On launch, bring back the selected page and any visible split pane. Draw the remaining tabs from Clox session records. A click takes priority over all pending background work. After first input, experiment with keeping up to four more frequently used pages ready per session. Begin with on-demand restoration and add preloading only if testing shows a meaningful gain.
2. **Remember expensive mistakes.** Track elapsed idle time, recent switches and the last wake duration in memory. A tab the user reopened within 60 seconds of automatic unloading gets a 30-minute exemption. If a page took more than a second to return, prefer an equally idle, cheaper page next time. Respect all eligibility checks first. Avoid repeatedly unloading a tab whenever the browser is under sustained pressure.
3. **Keep navigation immediate.** Switch directly to a loaded tab in the shell and update the ranking model afterward. Keep filesystem work, process launch, indexing and scoring off the input path. Show cached tab matches first, cancel obsolete ranking requests and send at most one changed batch at a time. Record missed frames against the display budget of 16.7 ms at 60 Hz or 8.3 ms at 120 Hz.
4. **Cap background work.** Start with titles and favicons for inactive tabs. Generate previews only on demand for loaded pages. If previews prove valuable, bound the decoded thumbnail cache to 16 MiB per profile, evict least recently used images first and clear it under pressure. Release offscreen animations and pause optional work when every window is hidden.
5. **Choose the smallest policy that works.** Replay the same sequence with the selected tab alone, the selected tab plus two recent pages, and the selected tab plus four. Keep the lowest-memory configuration that passes the switch and wake targets below with fewer than 5% rapid reopens. Record the total wait across the session as well as the peak RAM. Reject a lower-memory setting that makes common interactions slower than the agreed budgets.

### Policy validation

1. **Observe.** Record pressure, live documents and cache sizes alongside the panel’s eligibility reasons and sleeping count.
2. **Explicit action.** Verify individual and bulk sleep with the current eligibility checks. If unloading a live renderer becomes possible, request a fresh eligibility check and preserve the tab on timeout.
3. **Optional automatic mode.** Repeat the accelerated-clock tests with real elapsed intervals. Measure the effect of keeping the two recent background pages loaded at each idle threshold.
4. **Adaptive mode.** Test memory pressure, estimated reload cost and return frequency as ranking features. Count the share of tabs reopened within 60 seconds of sleeping. If that rate rises above 5% in a representative replay, lengthen the threshold or widen the warm set before chasing a lower RAM number.

### Eligibility and state for future features

- Exclude selected, visible, pinned, audible, picture-in-picture, capturing, calling, transferring, unsaved, protected, private or already unloaded tabs. Treat uncertain state as protected. Track navigation and interaction revisions even for background tabs. Allow users to keep a site awake permanently. Protect pages where a reload could repeat a submission.
- Keep `resident → eligible → pending → sleeping → restoring → resident` as a model for the UI. A new event can cancel a pending request. Count a tab as asleep only after the browser confirms discard. A refusal returns it to resident. A closed tab exits the model immediately.
- Rank only safe candidates. The first policy prefers the longest idle duration, breaking ties by stable ID. Before acting, re-read the live tab and repeat the checks after asynchronous preparation. Commit the unload only if the renderer confirms the same tab ID and revision, after saving recoverable state. Cancel on any intervening change.
- Restore visible pages first. Search, hover and workspace changes read cached session metadata. Assert that live document counts stay constant during these operations.
- Start audio between scoring and discard, move a tab between windows, edit a draft, close a tab, crash a renderer, disconnect the network, simulate a rejected unload and restore fifty tabs. Require zero lost drafts, duplicate tabs and unintended wakes.

## Performance lab

**Goal.** Beat the fastest measured peer on latency and the smallest on memory for each published workload. Record separate winners per metric and machine. Report ties within measurement noise. Publish a speed or RAM lead only for matched workloads that pass correctness checks.

1. **Engine alone.** Time input bytes through verified pixels, repeated DOM updates, scrolling and teardown. Profile work per node, allocations, peak bytes, retained bytes after close and p95 frame time. Compare changes against the previous Clox revision on the same fixtures. Run headless Blood Browser separately where it supports the same output.
2. **Desktop with all tabs resident.** Compare Clox with current stable Firefox and Chrome on each OS, keeping page count, foreground actions, viewport, fonts, sandbox protections, cache conditions and content equivalent. Record navigation to first content and usable input. Check rendered content, script results, layout and interaction before scoring. Record errors, crashes and unsupported features as failures.
3. **Everyday use.** Repeat with each browser’s default policies and with Clox automatic sleep enabled. Show loaded counts and wake delays alongside RAM. Attribute changes to restore and eviction separately from renderer improvements.

### Test matrix

| Scenario | Procedure | Measure |
|---|---|---|
| Startup | Launch to a blank page, then the real new tab, then a saved 50-tab session. Distinguish fresh profile, warm restart and cold OS cache. | First paint, first accepted address-bar keystroke, first usable page, number of tabs loaded |
| Interaction | At least 200 warm tab switches and 200 search inputs across several sessions. Test foreground typing while background work runs. | Input-to-presented-frame p50 and p95, dropped frames and worst stalls |
| Many tabs | Use 1, 5, 20, 50 and 100 pages. Include static documents, a local app, media, a form, long lists and repeat visits. Keep a controlled set of separate origins. | Whole-browser memory, CPU and live vs sleeping counts for each scenario |
| Return to work | Switch to a sleeping local page, a heavy web app and a page while offline. | Wake-to-useful-content p50 and p95, scroll restoration, lost state, rejected reloads |
| Long session | Repeat 100 open and close cycles, then leave the browser idle for 10 minutes. Repeat for one hour. | Memory after settling, CPU, wakeups, retained renderers and process count |
| Web compatibility | Run a pinned Speedometer release and replay local pages. Check video, WebRTC, PDF, uploads, downloads, printing and sign-in flows using test accounts. | Web-app score, load times, rendering errors and regressions |

**Phase 5 measurements.** The Linux comparison covered 1, 5, 20, 50 and 100 tabs on short static and interactive HTTP pages. The packaged build repeated the 20- and 50-tab cases. All Clox interactive tabs retained separate renderers. The measurements use whole-scope cgroup v2 memory because Linux restricts access to renderer PSS. The local restore experiment used PSS with a single process. [HTTP results](REPORT.md#resident-http-tabs) · [Local restore](REPORT.md#lazy-restore)

**Next idle experiment.** Load 20 deterministic pages, including one playing audio and an unsent form. Keep five tabs recent or protected. Give the other 15 a full idle interval. Capture settled memory before the policy acts and again after the last candidate has been processed. Repeat with automation off and with Firefox’s default policy. Reopen five sleeping pages and measure how long each takes. Test once more with every tab forced resident to expose the cost of Clox itself. Use accelerated clocks for unit tests and real elapsed intervals for final measurements.

- **Linux.** Sum proportional set size (PSS) from `/proc/<pid>/smaps_rollup` for the isolated browser process group, including content, utility, GPU process and network services. Record discrete GPU memory separately. Summing RSS would count many shared pages repeatedly. [Linux process accounting](https://docs.kernel.org/filesystems/proc.html)
- **Windows.** Track total private working set for resident private memory and Private Bytes for committed private memory across the entire process group. Keep these distinct and record peak values. Use WPR/WPA to investigate stalls and unexpectedly active processes. Compare percentages within each OS. [Windows Performance Toolkit](https://learn.microsoft.com/en-us/windows-hardware/test/wpt/)
- **Repetition.** Start with 20 paired launches, alternate order and use at least five independent full memory sessions per configuration. Capture steady-state samples every second over the final minute. Use a median per session, then compare paired medians across sessions. Report run-to-run spread. Reserve p95 for sufficiently large interaction samples. Repeat noisy or borderline findings before deciding.
- **Controls.** Fix the power plan, refresh rate, network replay, page contents and initial cache state. Publish build hashes, seeds, failures, temperatures if available and any deviations. Record sandbox settings. Keep a stock build with ordinary protections as a daily-use reference. Use synthetic profiles throughout.
- **Instrumentation.** Adapt `benchmarks/memory.py` for whole-browser accounting. Cross-check browser timestamps against OS presentation traces. Include peak and settled memory, GPU allocations and the remaining footprint after closing all but one tab. Archive raw samples, output checks and exact versions.

Use one row per measured metric and trial. Store the unit explicitly.

```text
os,hardware,revision,build,policy,fixture,seed,trial,cache_state,tabs,live,sleeping,metric,unit,value,outcome
```

### Historical Chrome restore experiment

On 30 December 2026, a short test on the Ryzen 5 7235HS laptop compared two loading strategies inside the same headless Google Chrome 159.0.8154.58 on Linux. The test simulated a restore with 20 tab slots. The deferred strategy kept 15 slots at `about:blank` until selected. This measures the benefit of avoiding document loads in Chrome. Use these numbers solely as historical Chrome measurements.

| Strategy | Median process-tree PSS | Five-run range | Median time to access tab 13 |
|---|---:|---:|---:|
| Load all 20 documents | 827.5 MiB | 826.1–828.5 MiB | 32 ms |
| Load five documents, defer 15 | 539.8 MiB | 538.9–543.1 MiB | 81 ms |

The median paired reduction was **287.2 MiB (34.8%)**. The difference between median selection times was **49 ms**. Both arms had 20 tab slots and the same active page. Real network delays, scripts, caches and application state could make the wait considerably longer. The next experiment should compare Clox with Firefox’s existing lazy restore and Chrome’s normal restore on both operating systems, keeping loaded-page counts visible in the results.

**Reproduction recipe.** Use fresh temporary profiles, default sandboxing and one local HTTP origin. After a warm-up pair, alternate full and deferred trial order across five pairs. Open 20 blank tabs, select the first and navigate either the first five or all 20 sequentially to separate paths serving the same uncached document. Each page has 750 article rows containing a bold label, a paragraph and a link. Wait for two animation frames on the selected page and two seconds to settle. Sum PSS across the browser and launcher scopes seven times at 300 ms intervals, retaining each trial’s median. All 35 processes were readable in each trial. After sampling, select tab 13, navigate it if deferred, wait for two animation frames and verify all 750 rows. The reported delay includes automation overhead and uses those frames as a proxy for readiness.

| Trial pair | All loaded PSS (MiB) | Deferred PSS (MiB) | Loaded (ms) | Deferred (ms) |
|---|---:|---:|---:|---:|
| 1 | 826.2 | 539.2 | 32 | 79 |
| 2 | 826.1 | 538.9 | 34 | 81 |
| 3 | 827.9 | 540.1 | 29 | 84 |
| 4 | 828.5 | 539.8 | 34 | 100 |
| 5 | 827.5 | 543.1 | 26 | 73 |

### Initial targets

Treat these as engineering budgets. Record absolute milliseconds and MiB, paired differences and uncertainty for each platform. Tighten the budgets as measurements improve.

| Measure | First target |
|---|---|
| Correctness | All selected fixture checks pass, zero lost drafts, protected unloads, unintended wakes or persisted private records |
| Startup and page load | Median warm launch to accepted input and navigation to usable content faster than the faster desktop baseline |
| Fully loaded memory | Lower peak and settled memory than the smaller baseline at 20 and 50 matched pages |
| Idle memory | At least 15% below Firefox and 40% below Chrome in the 20-tab idle scenario while meeting wake and switch budgets |
| Interaction | Warm tab switch p95 below 75 ms, search p95 below 50 ms at 1,000 records, frame budget 16.7 ms at 60 Hz |
| Restore | Local wake p95 below 1 s, report real-site distribution and total session wait |
| Resource lifetime | Stable post-close memory across repeated cycles, with every retained cache accounted for |

Calculate savings as `100 × (baseline − Clox) / baseline`. Report both baseline comparisons. Investigate regressions in latency, battery use or correctness before accepting a reduction in memory.

## Roadmap

| Stage | Exit criteria |
|---|---|
| 1. Local renderer | Linux and Windows verified. Recorded native renderer timings and matched output under Wine with the Linux fonts |
| 2. Interactive desktop | Linux verified for the milestone. Windows passed clipboard, resize and MSAA checks. Verify per-monitor DPI migration and screen reader output |
| 3. Dynamic pages | Linux local milestone verified. Expanded the Blood interpreter, DOM, form controls, events and incremental rendering. Published [pinned Test262 and Web Platform Tests results](docs/measurements/phase3-standards.json) including failures and skips |
| 4. Network and isolation | Linux milestone verified for supported HTTP(S) pages, sandboxing, origin checks, TLS certificate handling, redirects, forms, cookies, private mode, storage and crash recovery. Windows passed native isolation and interactive HTTP checks. Repeat the live HTTPS flows on Windows |
| 5. Compatibility and memory | Linux milestone verified. Expanded layout, mixed-direction text, images, media, worker messages and JavaScript. Completed the [resident comparison](REPORT.md#resident-http-tabs), [lazy restore trials](REPORT.md#lazy-restore) and protected-tab checks |
| 6. Everyday browsing | Complete the live browsing flows below with the Blood engine and compare the results with Chrome |
| 7. Desktop app and release | Polish the shell and controls, pass release checks on Linux and Windows, publish reproducible comparisons and list known compatibility gaps |

Linux has passed stages 1 through 5 for the documented workloads. Windows Server 2025 passed sandbox, HTTP, clipboard, resizing and accessibility API checks. Test mixed-DPI monitor changes and a Windows screen reader on a physical desktop.

## Phase 6. Everyday browsing

**Progress on 1 January 2027.** The Linux package renders GitHub’s icons, file table and About sidebar and Wikipedia’s wordmark, article images and right-to-left text. Media queries update the layout during resize. Both pages returned to the same pixels after a 960 → 480 → 1280 → 960 px resize. GitHub and Wikipedia currently use Static mode with scripts and forms disabled. [Screenshots](docs/images/clox-browsing.png) · [Implementation and live checks](REPORT.md#verification)

Use a fresh profile and a matching viewport, language, fonts and network for each comparison. Record the date, platform, build, final URL, time to first useful content, screenshots and actions that succeeded. Count a flow as passing when the user can finish it on the live site. Record visual differences, inactive controls, Reader text, metadata, JavaScript prompts and failed loads separately. Use small reproducible test pages for each fix and rerun the live flow.

| Work | Milestone |
|---|---|
| 6.1 JavaScript | Parse and run modern expressions, functions, modules, promises, microtasks and asynchronous code. Expand script budgets with bounded CPU and memory. Track Test262 coverage and the first unsupported operation on each site. |
| 6.2 DOM and web APIs | Implement document lifecycle, event propagation, dynamic nodes and attributes, URL, JSON, Fetch, XHR and streaming response bodies. Exercise navigation, search, back and reload on interactive pages. |
| 6.3 Site policies and accounts | Enforce CSP, CORS, same-origin rules and mixed-content checks as resource support grows. Verify redirects, cookies, storage, sign-in and sign-out with dedicated test accounts. |
| 6.4 Visual compatibility | Compare responsive pages at multiple widths with Chrome. Cover selectors, cascade, units, fonts, bidirectional text, Flex, Grid, positioning, SVG, images and scrolling. |
| 6.5 Media | Add supported container and codec paths, buffered streaming, synchronized audio and video, seeking, captions and fullscreen. Test continuous playback and recovery after stalls. |
| 6.6 Stability and memory | Repeat all flows on Linux and Windows, then test long sessions and 50 mixed tabs. Measure responsiveness, memory pressure, recovery, protected state and memory reclaimed after close. |

### Live browsing checks

All five Google Search scripts run together in a Linux replay. The first timer exceeds the execution budget. The second reveals Google’s retry and feedback links, which appeared on live results pages in both languages. [Replay and limits](REPORT.md#live-site-requirements)

1. Profile repeated JavaScript execution and array and string operations. Reclaim temporary objects safely during long tasks and yield between batches so input remains responsive. Retest Google’s first callback with the same CPU and memory measurements. Verify navigation, opening results and Back in English and Arabic.
2. Compare the same URLs with Chrome at desktop and phone widths. Improve narrow navigation and breadcrumb spacing, web fonts, CSS backgrounds and icons, positioning, borders and table layout. Support more SVG groups, strokes and transforms. Recheck file listings, article links and keyboard navigation at each width.
3. Complete `var` hoisting and iterators, then extend regular expression support for repeated captures and unmatched backreferences. Build `async`/`await` on the Promise queue and load modules with origin and policy checks. GitHub’s repository page used an import map and six cross-origin modules. YouTube’s watch page sent two policies and over 1.3 MiB of inline scripts.

- **DuckDuckGo Lite** — earlier Linux tests completed English and Arabic searches, opened results and restored the list on Back. Both latest searches asked for human verification. Repeat the full flow in an interactive session and on Windows.
- **Google** — submit a query with Enter and the button, see actual results, open one and return. Repeat with Arabic and English.
- **GitHub** — Static passed the file listing, source and Back checks. Load commit details, then verify interactive search, issues, pull requests and diff expansion.
- **YouTube** — search for a video, play it with sound, pause, seek, change size and return to search.
- **Wikipedia and Reddit** — compare the English and Arabic article layouts, follow links, expand sections or replies and use history. Verify that a Reddit discussion loads.
- **Gmail** — with a test account, load the inbox, open a conversation, save a draft and sign out.

Publish the measured status and reproduction steps on GitHub. Prioritize engine fixes shared across sites. Start Phase 7 shell work after these checks pass.

## Release checklist

- [ ] Build the desktop product from pinned Blood sources on both platforms. Inventory binaries, libraries, license notices and child processes on clean systems with no other browser installed.
- [ ] Verify rendering, input, accessibility, international text, site compatibility, recovery and profile migrations with versioned fixtures and real browsing flows.
- [ ] Review sandbox and origin boundaries, privacy and permission handling. Verify that private browsing leaves no history, recommendations or session snapshots on exit.
- [ ] Ship Linux desktop entries and MIME handlers and a signed Windows installer. Test default-browser registration, clean install, uninstall, signed updates, rollback and an urgent security patch. Use separate profile roots and update channels for development, beta and stable releases.
- [ ] Repeat the performance matrix on named machines. Publish raw results, unsupported workloads, exact settings, peak and steady RAM, and latency distributions with every performance claim.
