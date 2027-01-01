// Serve the staged fixture on an ephemeral loopback port while the native probe drives Clox.
import { execFile } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { join } from "node:path";
import { promisify } from "node:util";

const [probe, desktop] = process.argv.slice(2);
const page = await readFile(join(desktop, "fixtures", "manifest.html"));
const site = createServer((request, response) => {
    if (request.method !== "GET" || request.url !== "/manifest.html") {
        response.writeHead(404).end();
        return;
    }
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Content-Length": page.length });
    response.end(page);
});

site.listen(0, "127.0.0.1");
await once(site, "listening");
try {
    const { stdout } = await promisify(execFile)(probe, [String(site.address().port)], {
        cwd: desktop,
        timeout: 60000,
    });
    process.stdout.write(stdout);
} finally {
    site.close();
}
