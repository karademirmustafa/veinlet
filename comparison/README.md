# Compared with Next.js and Astro

The same two pages in Veinlet, Next.js and Astro, in front of the same API with 100 addresses:

- `/` has the form and the list. The server asks the API on each visit, and the form works in the browser.
- `/directory` lists the addresses. It is kept and rendered again after a minute.

Result on 2027-01-02 with Blood 0.0.30, Next.js 16.5.3, Astro 7.5.8, React 19.3.1, Node.js 22.24.0, oha 1.17.0 and Chrome 159 on a 4-core Linux x86_64 virtual machine.

## Server

Each service had one processor core, and the API and oha had the other three. Median and range of 3 runs of 3 s:

| | Veinlet | Next.js | Astro |
|---|---|---|---|
| `/`, 32 visitors at once | 7,556 per second (7,247 to 7,878) | 182 (170 to 224) | 453 (439 to 498) |
| `/directory`, 32 visitors at once | 35,885 per second (35,570 to 40,400) | 1,142 (1,114 to 1,143) | 4,561 (4,067 to 4,579) |
| `/`, one visitor at a time, 2 runs of 4 s | 1,215 and 1,343 per second | 118 and 161 | 309 and 364 |
| 99% of `/` answered within, at 50 per second | 2.0 ms | 10.9 ms | 8.7 ms |
| First answer after the start | 0.04 s | 0.37 s | 0.25 s |
| Memory after the start | 14 MB | 87 MB | 82 MB |
| Most memory | 19 MB | 436 MB | 207 MB |

Visitors of Veinlet who wait for the same list share one request to the API, and the other two ask for each visitor. The row with one visitor at a time shows the difference without that.

Next.js and Veinlet compress `/`. Astro leaves that to the proxy in front of it, so it had less to do. Node.js can run several processes on several cores, each with its own memory.

## Browser

A first visit over a slow phone connection (150 ms, 1.6 Mbit/s), median and range of 5 visits:

| | Veinlet | Next.js | Astro |
|---|---|---|---|
| The list is there after | 0.19 s (0.18 to 0.19) | 0.32 s (0.32 to 0.33) | 0.19 s (0.19 to 0.20) |
| The form reacts after | 0.76 s (0.75 to 0.77) | 1.09 s (1.09 to 1.11) | 0.71 s (0.71 to 0.72) |
| Downloaded | 86 KB | 145 KB | 75 KB |

Astro is a little ahead here: React is smaller than blood-web's WebAssembly file. `visit.mjs` compresses Astro's answers with gzip, as a proxy would. Veinlet sends its WebAssembly file with Brotli, which would also make the files of the other two smaller.

## What this does not show

- Veinlet's pages do more: navigation rules, search, pictures, and a form that handles more errors. The versions here leave that out.
- The page of Next.js uses `dynamic = "force-dynamic"`. With the newer `cacheComponents` and `Suspense`, `/` was about half as fast in the same hour (102, 107 and 63 per second).
- Next.js and Astro have many more features and libraries, and a change shows [sooner](../docs/DEV-LOOP.md) while you work.
- Everything ran on one machine, so the numbers do not predict another setup.

## Repeat it

It needs Linux, Node.js 22, curl, jq, [oha](https://github.com/hatoo/oha) and Playwright with its Chromium. In an empty directory, with `VEINLET` as the path of this repository:

```sh
for app in next astro; do
    cp -r "$VEINLET/comparison/$app" "$VEINLET/comparison/shared" .
    mv shared "$app/"
    (cd "$app" && npm install && API_URL=http://127.0.0.1:7001 npm run build)
done
cp -r next/.next/static next/.next/standalone/.next/
```

The build of Next.js asks the API for `/directory`, so start the API first. [Run it](../README.md#run-it) shows how to build the three Blood files. Start the API with `PORT=7001`, add the addresses, and keep it off the first core with `taskset -c 1-3`. Then run each service alone:

```sh
export API_URL=http://127.0.0.1:7001
(cd "$BUILT" && FILES="$VEINLET/examples/addresses/server" "$VEINLET/comparison/load.sh" veinlet 7010 "$SMALL" ./page)
(cd next/.next/standalone && "$VEINLET/comparison/load.sh" next 7020 0 node server.js)
(cd astro && "$VEINLET/comparison/load.sh" astro 7030 0 node dist/server/entry.mjs)
```

`BUILT` is the folder with `page` and `target/page.wasm`. `SMALL` is the compressed size of Veinlet's `/` when the API is not there. With it, `complete` shows which part of the answers had the list. It was 1, which means all of them.

For the browser, start the services on the same ports and run `visit.mjs` where Node.js finds `playwright`:

```sh
node visit.mjs veinlet http://127.0.0.1:7010
node visit.mjs next http://127.0.0.1:7020
node visit.mjs astro http://127.0.0.1:7030 gzip
```

`shared/style.css` is a copy of the example's `style.blood`.
