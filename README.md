# Clox Browser

Clox is an experimental desktop web browser for Linux and Windows. Its HTML parser, CSS layout, text rendering, JavaScript interpreter and desktop controls are written in [Blood](https://github.com/anomalyco/blood).

[Browsing roadmap](PLAN.md#phase-6-everyday-browsing) · [Builds](https://github.com/amreahmed/CloxBrowser/actions/workflows/phase1.yml) · [Implementation report](REPORT.md)

![Clox Browser showing the GitHub repository, the Web browser article, the Cairo article in Arabic and the DuckDuckGo Lite homepage](docs/images/clox-browsing.png)

## Try Clox

Sign in to GitHub, open a successful run on `main` and download the `desktop-ubuntu-24.04` or `desktop-windows-2025` artifact. Extract the ZIP and the package inside it into a dedicated folder. Run `./clox-browser` on Linux or `clox-browser.exe` on Windows. Windows needs the Visual C++ runtime and read and execute permissions for the sandbox. [Download builds](https://github.com/amreahmed/CloxBrowser/actions/workflows/phase1.yml) · [Setup](REPORT.md#try-it) · [Windows permissions](REPORT.md#windows-verification)

Press **Ctrl+L** and enter `https://lite.duckduckgo.com/lite/`. Press **Tab**, type a query and press **Enter**. Open a result and press **Alt+Left** to return to the list. **Ctrl+click** or **Ctrl+Enter** opens a result in a new tab.

For a local demo, open **Check ferry capacity** on the start page and choose **Board a group**. A worker updates the remaining seats from 24 to 22. [Controls and examples](REPORT.md#try-it)

### Build from source on Linux

Install Blood 0.0.28 and the Linux build dependencies, then run these commands from the project root. The build downloads and verifies a pinned SDL3 archive. [Blood binaries](https://github.com/anomalyco/blood/releases/tag/v0.0.28) · [Prerequisites and tests](REPORT.md#reproduce-on-linux)

```sh
blood pkg fetch
python3 packaging/build-linux.py
./build/clox-browser --private https://example.com/
```

## What works on the web

Clox runs a subset of JavaScript, including closures, constructors, regular expressions, promises, timers and worker messages. Pages can submit forms and load same-origin resources. Back and Forward can restore one recent POST result per window from memory. The browser can open a PNG, JPEG, GIF, WebP or BMP URL directly.

**Static** means the page shows links, supported site styles and permitted images with scripts and forms disabled. **Reader** shows simplified text and links. The following checks used private Linux windows on 1 January 2027 and in earlier browsing sessions.

| Site | Observed behavior |
| --- | --- |
| example.com | A script creates the **Learn more** link, which opens IANA. |
| DuckDuckGo Lite | The search field, filters and results use the site’s CSS. Earlier searches for `web browser` and `القاهرة` each returned ten results. The latest checks reached a human verification prompt in both languages. |
| GitHub | Static shows the repository table, icons, topic badges and About sidebar. Opening `workspace.blood` showed all eight lines. Back restored the file listing. Commit details still show placeholders and some controls are inactive. |
| Wikipedia | Static renders the English wordmark and wraps text around images in English and Arabic. Resizing updates the layout. Tab reveals **Jump to content** and Enter follows it. Some navigation icons and controls are missing. |
| Google | The homepage submits English and Arabic queries. Google displays retry and feedback links. Its first timer exceeds the JavaScript execution budget and search results are still unavailable. |
| YouTube | Reader displayed a video’s title, duration, publication date, genre and description. Video playback is pending. |
| Reddit | Reader found no visible text on the programming community page. |

Phase 6 focuses on completing these tasks and comparing pages with Chrome. Desktop polish follows in Phase 7. [Live checks](PLAN.md#live-browsing-checks) · [Test results](REPORT.md#verification)

## Inside the browser

The workspace contains seven Blood packages. GitHub’s language chart currently omits `.blood` files. Start with the desktop entry point and follow a web page through the broker and parser. [Workspace](workspace.blood) · [Main loop](clox_desktop/main.blood) · [Broker](clox_desktop/broker.blood) · [Web parser](clox_engine/web.blood)

The desktop process handles navigation, network requests, layout and painting. A sandboxed Clox process parses web pages and runs supported scripts. SDL3 handles windows, input, audio and presentation. Native adapters provide process isolation and accessibility. Blood’s TLS provider uses AWS-LC for cryptography. [Engine](clox_engine/) · [Network](clox_net/) · [Desktop](clox_desktop/) · [Dependencies](REPORT.md#packages-and-dependencies)

To report a broken page, include its public URL, your OS, the commit you tested, the steps you took and what you expected to see. A small HTML example that reproduces the issue helps us add a regression test. [Open an issue](https://github.com/amreahmed/CloxBrowser/issues/new)
