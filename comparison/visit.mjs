// Measures a first visit over a slow phone connection: node visit.mjs NAME URL [gzip]
// `gzip` compresses the answers on the way, for a service that leaves that to the proxy in front of it.
import http from "node:http";
import zlib from "node:zlib";
import { chromium } from "playwright";

const [name, url, compress] = process.argv.slice(2);
let origin = url;
if (compress) {
  const proxy = http.createServer((ask, reply) => {
    http.get(url + ask.url, { headers: { ...ask.headers, connection: "close" } }, (answer) => {
      const { "content-length": _, ...headers } = answer.headers;
      reply.writeHead(answer.statusCode, { ...headers, "content-encoding": "gzip" });
      answer.pipe(zlib.createGzip()).pipe(reply);
    });
  });
  await new Promise((ready) => proxy.listen(0, "127.0.0.1", ready));
  origin = `http://127.0.0.1:${proxy.address().port}`;
}

const browser = await chromium.launch();
const visits = [];
for (let n = 0; n < 5; n++) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const network = await context.newCDPSession(page);
  let bytes = 0;
  network.on("Network.loadingFinished", (e) => (bytes += e.encodedDataLength));
  await network.send("Network.enable");
  await network.send("Network.emulateNetworkConditions", { offline: false, latency: 150, downloadThroughput: 200_000, uploadThroughput: 93_750 });
  await page.addInitScript(() => {
    const look = () => {
      const button = document.querySelector("button[type=submit]");
      if (!window.listed && document.querySelectorAll("li").length > 99) window.listed = performance.now();
      // blood-web marks the island, React stores its handlers on the element.
      if (button && (document.querySelector("[data-bw-hydrated]") || Object.keys(button).some((key) => key.startsWith("__reactProps")))) window.ready = performance.now();
      else requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  await page.goto(origin, { waitUntil: "commit" });
  await page.waitForFunction(() => window.ready);
  const times = await page.evaluate(() => ({ listed: window.listed, ready: window.ready }));
  await page.waitForLoadState("networkidle");
  await page.click("button[type=submit]");
  await page.waitForFunction(() => document.querySelector("[role=alert]")?.textContent);
  visits.push({ ...times, bytes });
  await context.close();
}
await browser.close();
const spread = (key) => visits.map((v) => Math.round(v[key])).sort((a, b) => a - b);
console.log(JSON.stringify({ name, list_ms: spread("listed"), form_ms: spread("ready"), bytes: spread("bytes") }));
process.exit();
