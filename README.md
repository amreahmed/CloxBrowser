# Clox Browser

Clox is an experimental desktop web browser for Linux and Windows. Its HTML parser, CSS layout, text rendering, JavaScript interpreter and desktop controls are written in [Blood](https://github.com/anomalyco/blood).

[Browsing roadmap](PLAN.md#phase-6-everyday-browsing) · [Builds](https://github.com/amreahmed/CloxBrowser/actions/workflows/phase1.yml) · [Implementation report](REPORT.md)

![Clox rendering a local ferry office page with English and Arabic text](docs/images/clox-harbour.png)

## Try it on Linux

Install Blood 0.0.28 and the Linux build dependencies, then run these commands from the project root. The build downloads and verifies a pinned SDL3 archive. [Blood binaries](https://github.com/anomalyco/blood/releases/tag/v0.0.28) · [Prerequisites and tests](REPORT.md#reproduce-on-linux)

```sh
blood pkg fetch
python3 packaging/build-linux.py
./build/clox-browser --private https://example.com/
```

Press **Ctrl+L** to enter a URL. For a local demo, open `fixtures/worker.html` and choose **Board a group**. A worker updates the remaining seats from 24 to 22. [Controls and examples](REPORT.md#try-it) · [Windows setup](REPORT.md#windows-verification)

## What works on the web

Clox can run scripts, submit forms and load same-origin resources on supported pages. Reader mode shows text and links when a page needs features or security policies the engine cannot handle yet. These checks used a signed-out Linux session.

| Site | Observed behavior |
| --- | --- |
| example.com | A script creates the **Learn more** link, which opens IANA. |
| GitHub | Reader displays public repository text, a README and issue threads. Interactive search and diff controls still need testing. |
| Google | The homepage accepts a query. Search reaches Google’s JavaScript prompt before displaying results. |
| YouTube | Reader shows the title and description from page metadata. Streaming playback is pending. |

Phase 6 focuses on completing these tasks and comparing pages with Chrome. Desktop polish follows in Phase 7. [Live checks](PLAN.md#live-browsing-checks) · [Test results](REPORT.md#verification)

## Inside the browser

The workspace contains seven Blood packages. GitHub’s language chart currently omits `.blood` files. Start with the desktop entry point and follow a web page through the broker and parser. [Workspace](workspace.blood) · [Main loop](clox_desktop/main.blood) · [Broker](clox_desktop/broker.blood) · [Web parser](clox_engine/web.blood)

The desktop process handles navigation, network requests, layout and painting. A sandboxed Clox process parses web pages and runs supported scripts. SDL3 handles windows, input, audio and presentation. Native adapters provide process isolation and accessibility. Blood’s TLS provider uses AWS-LC for cryptography. [Engine](clox_engine/) · [Network](clox_net/) · [Desktop](clox_desktop/) · [Dependencies](REPORT.md#packages-and-dependencies)

To report a broken page, include its public URL, your OS, the commit you tested, the steps you took and what you expected to see. A small HTML example that reproduces the issue helps us add a regression test. [Open an issue](https://github.com/amreahmed/CloxBrowser/issues/new)
