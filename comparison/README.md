# Compared with Next.js and Astro

The same two pages in Veinlet, Next.js and Astro, in front of the same API with 100 addresses:

- `/` has the form and the list. The server asks the API on each visit, and the form works in the browser.
- `/directory` lists the addresses. It is kept and rendered again after a minute.

Result on 2027-01-02 with Blood 0.0.30, Next.js 16.5.3, Astro 7.5.8, React 19.3.1, Node.js 22.24.0, oha 1.17.0 and Chrome 159 on a 4-core Linux x86_64 virtual machine.

## Server

Each service had one processor core, and the API and oha had the other three. Median and range of 3 runs:

| | Veinlet | Next.js | Astro |
|---|---|---|---|
| `/` per second, 32 visitors at once | 9,526 (9,350 to 9,570) | 184 (182 to 224) | 471 (443 to 519) |
| `/` per second, one visitor at a time | 1,378 (1,269 to 1,449) | 177 (162 to 207) | 441 (438 to 470) |
| 99% of `/` answered within, at 50 per second | 1.7 ms (1.7 to 1.8) | 39 ms (9 to 47) | 7.2 ms (5.8 to 7.3) |
| `/directory` per second, 32 visitors at once | 43,156 (42,757 to 43,268) | 1,989 (1,935 to 1,998) | 4,706 (4,578 to 4,729) |
| `/directory` per second, one visitor at a time | 12,352 (12,194 to 12,640) | 1,764 (1,588 to 1,800) | 3,767 (3,753 to 3,833) |
| First answer after the start | 0.04 s | 0.35 s (0.35 to 0.36) | 0.24 s (0.24 to 0.30) |
| Memory after the start, one run | 14 MB | 78 MB | 81 MB |
| Most memory, one run | 19 MB | 401 MB | 211 MB |

- Veinlet's visitors who wait for the same list share one request to the API. The other two ask for each visitor. One visitor at a time shows the difference without that.
- Veinlet and Next.js compress `/`. Astro leaves that to the proxy in front of it, so it had less to do. Nobody compressed `/directory`.
- At least 99.8% of the answers had their list. Under more load than here, Veinlet sends `/` without it, and the browser loads it.
- Next.js puts the data of a page into its HTML a second time, so `/directory` has 22 KB instead of 5 and 6.
- Node.js can use more cores with several processes, each with its own memory.

## Browser

A first visit over a slow phone connection (150 ms, 1.6 Mbit/s), median and range of 5 visits:

| | Veinlet | Next.js | Astro |
|---|---|---|---|
| The list is there after | 0.19 s (0.18 to 0.19) | 0.19 s (0.18 to 0.20) | 0.19 s (0.19 to 0.20) |
| The form reacts after | 0.76 s (0.75 to 0.77) | 1.09 s (1.09 to 1.10) | 0.71 s (0.71 to 0.72) |
| Downloaded | 86 KB | 145 KB | 75 KB |

Astro is a little ahead here, because its page downloads less. `visit.mjs` compresses Astro's answers with gzip, as a proxy would. Veinlet sends its WebAssembly file with Brotli, which would also make the files of the other two smaller. All three have their style in the HTML. Next.js does that with `inlineCss`, which is experimental. Without it, its list was there after 0.32 s.

## What this does not show

- Veinlet's pages do more: navigation rules, search, pictures, and a form that handles more errors. The versions here leave that out.
- Next.js can also build `/` with the newer `cacheComponents`. That was slower in a first try, so this uses `dynamic = "force-dynamic"`.
- Chrome delays each answer, but not the setup of a connection. After Veinlet's `/`, the browser opens a new connection, which costs more on a real phone.
- The browser test sends the form empty. It does not save an address, which would need the page's address in the API's `WEB_ORIGIN`.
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
(cd "$BUILT" && FILES="$VEINLET/examples/addresses/server" "$VEINLET/comparison/load.sh" veinlet 7010 ./page)
(cd next/.next/standalone && "$VEINLET/comparison/load.sh" next 7020 node server.js)
(cd astro && "$VEINLET/comparison/load.sh" astro 7030 node dist/server/entry.mjs)
```

`BUILT` is the folder with `page` and `target/page.wasm`. `mean_bytes` is the average size of an answer under load. The closer it is to the size in `answer`, the fewer lists were left out.

For the browser, start the services on the same ports and run `visit.mjs` where Node.js finds `playwright`:

```sh
node visit.mjs veinlet http://127.0.0.1:7010
node visit.mjs next http://127.0.0.1:7020
node visit.mjs astro http://127.0.0.1:7030 gzip
```

`shared/style.css` is a copy of the example's `style.blood`.
