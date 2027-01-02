# Veinlet

Web pages in Blood for any backend that speaks HTTP. The page and the backend are built, deployed, scaled and stopped on their own, and share one small contract.

**Status** · Feasibility stage. No release yet. Veinlet is a working name.

Veinlet builds on [blood-web](https://github.com/anomalyco/blood-web), the Blood team's own experimental web framework, pinned to one commit. Nothing from it is copied or rewritten here. [Blood Boot](https://github.com/karademirmustafa/blood-boot) explores the backend side of the same idea. Neither project needs the other.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/example-dark.png">
  <img src="docs/example-light.png" width="420" alt="The example: a form with a street and a city, and three saved addresses below it">
</picture>

See this example run, with Git and Docker:

```sh
git clone --depth 1 https://github.com/karademirmustafa/veinlet.git && cd veinlet
docker compose up --build
```

Open <https://localhost>. The browser warns, because the certificate [is made on your machine](#deploy-it). Or [start your own project](#start-your-own-project).

## Rendering modes

| Mode | Status |
|---|---|
| Server rendering (SSR) | In blood-web. The example renders its form and its list this way. |
| Streamed server rendering | blood-web renders the parts, and the `veinlet` package loads the slow one on a thread of its own. See [below](#stream-a-page). |
| Browser rendering (CSR) | In blood-web, as WebAssembly islands. The example's form runs this way. |
| Static generation (SSG) | In blood-web's site builder. `blood run static_site.main` writes `examples/static` to `target/site`. |
| Incremental regeneration (ISR) | Missing in blood-web, so the `veinlet` package adds it. See [below](#regenerate-a-page). |

[Choose how a page is rendered](docs/RENDERING.md) compares them with the same address list. [Features compared with other frameworks](docs/FEATURES.md) shows what Veinlet still lacks next to Next.js, Astro and Leptos.

## Regenerate a page

The example's `/directory` page, and one page per city such as `/directory/Ankara`, are kept as finished HTML. Once the copy is older than a minute, the next visitor still gets it at once, and a new one is rendered in the background. If the API is down, the last good copy stays. A page without a copy answers 503.

To add such a page:

1. Render it in a `veinlet.Pages` layer, as in `server/directory.blood`. Return a status of 500 or more when it fails, and 404 for a value that does not exist. A 404 is kept and renewed like any other page. Veinlet tells browsers and CDNs not to keep a page with status 400 or more. `problem_page` in `server/pages.blood` gives both the look of the site and a way back to the start. `server/server.blood` uses it for an address that does not exist, and there `problem_page` itself forbids keeping it.
2. Give its route the `.Worker {}` plan: `b.add_with_plan(.Get, "/directory/{city}", CITY, .Worker {})?`. Each path is a page of its own. Blood's router refuses a value that contains a slash or ends in a dot or a space.
3. Start the server with `veinlet.serve(veinlet.server_config(8080)?)`. It reads `PORT` and `--public`, and stops cleanly on SIGINT and SIGTERM.

Every visitor gets the same copy, so the page must depend on its path alone. Query, cookies and other personal data are not passed to it. The first visit waits for the render, on a worker thread. A slow render does not hold up routes without that plan. Visitors who wait for a first render share a few workers, so many of them can delay other first visits. At most 64 wait, and others get a 503 that asks them to come back after a second. Neither happens to a page that was already served from its copy, normally from its third visit on. Only when more pages are visited than `max_pages` can the first visits to pushed out pages hold up the kept ones, one render after another. Give each render a short timeout, and keep `retry_ns` longer than it. Each running copy of the page service keeps its own pages in memory and starts empty.

To show a change before the page is due, the backend can ask for a new copy with a POST to the page's path. Set `renew_key` in `IsrConfig`, `RENEW_KEY` in the example, and give the path a `.Post` route with the `.Worker {}` plan as well:

```sh
curl -X POST -H "Authorization: Bearer $RENEW_KEY" http://localhost:8080/directory
```

The answer comes after the render: 204 when the new copy is in place, 502 when the render failed and the old copy stays, 401 without the right key. It renews one path in one running copy of the service, so a backend asks every copy for every path that shows the change, or renews them by name as described below. Send the requests one after another, because they use the same workers as first visits. Without a key nobody can renew a page.

A change often shows on several pages, and a backend should not need to know which. So a page can name what it shows, as in `server/pages.blood`: `veinlet.shows(page, ["city:Ankara"])`. One request then renews every page with one of the names, also one that said 404 so far:

```sh
curl -X POST -H "Authorization: Bearer $RENEW_KEY" "http://localhost:8080/renew-pages?shows=addresses&shows=city:Ankara"
```

It needs one `.Post` route for `veinlet.RENEW_PATH` with the `.Worker {}` plan. Visitors get the old copies until the new ones are in place, and never see the names. The pages are rendered one after another and the answer comes after the last, so do not give one name to hundreds of pages. 502 means that a render failed. After three failures in a row the rest keep their old copies, so send the request again later. Veinlet remembers the names of the `max_pages` pages that were rendered or visited last. Any other page follows after `fresh_ns`, and a 204 does not tell you about it. Name a page only at the address you link to, as the example does: `/directory/%41nkara` shows Ankara as well, and somebody could ask for hundreds of such spellings to make each renewal long.

At most `max_pages` are kept. Pages that are visited often stay when somebody requests thousands of random paths. Each of those paths still costs one render, so limit the rate in front of the service if the render is expensive. Paths chosen to slow down the lookup itself have no effect, because their place depends on a random secret of the running service.

A page with status 200 carries an ETag made from its HTML. Browsers and CDNs may keep it, but ask each time and get a short 304 while it is the same. The ETag depends on the content alone, so copies of the service that rendered the same HTML agree on it. Veinlet does not let a CDN answer without asking: the CDN's copy would be old on top of the age of the kept copy, and nothing could replace it early.

## Stream a page

The example's `/cities` page counts the addresses when somebody visits it. The heading is sent at once and the counts when the API answers. If the API is down or slow, a sentence says so in their place, and the page is still complete HTML.

To add such a page:

1. Return its first part from `begin` in the `veinlet.Pages` layer, as in `server/cities.blood`. It needs no route. `begin` must not wait for anything.
2. Return the rest from `finish`, which may wait. Give it a time limit, and return a message when the data is missing: the status has been sent by then and cannot change.
3. Set `streams` in `IsrConfig` to the number of pages whose data can load at the same time. Beyond that, visitors of the same page wait together and share the next load. 64 loads can wait for their turn, and the visitors of others get a 503. When all visitors of a page have left before its turn, its data is not loaded. Give each page without an `otherwise` a `too_late`, such as an apology: it is sent as the rest when the turn comes after more than 2.5 s. With a `finish` of up to 2 s, a service that stops can then complete every page requested before within the 5 s it has.
4. Let `accepts_gzip` return `web.http.accepts_gzip(req)` to send the rest compressed. The first part stays as it is, because it leaves before there is anything else to compress.

A page that is useful without its data can give an `otherwise`. It is sent as the rest when all threads are busy, so nobody waits for a turn or gets a 503. The example's `/` does this: the server waits at most half a second for the list, and if it gets none, the browser loads it. When the list is in the HTML, the browser does not ask for it again.

Without `own`, the rest depends on the path alone, as a kept page does. Unlike that page, its data is never older than the visit: a load that has already begun is not shared. With an API that takes 0.2 s and `streams: 8`, 200 visitors at the same moment caused 9 API requests, and the slowest had the page after 0.4 s. Visits one after another each ask the backend, so prefer a kept page when a copy that is a minute old will do. The browser opens a new connection after a streamed page.

### Show a visitor their own data

`/mine` shows a [signed-in](#let-visitors-sign-in) visitor the addresses that they added. To add such a page, follow `server/mine.blood`:

1. Read what you need from the request in `begin`, such as the token in the cookie, and return it as `own` in `veinlet.Start`. Veinlet gives it to `finish`, and the rest goes to this visitor alone. `finish` gets nothing else of the request, so a page without `own` cannot show personal data in the part that visitors share. The same way works for the query.
2. Send it with `Cache-Control: no-store`, as `web.http.stream_head` does by itself.
3. Let the backend check the token. When it refuses, say so in `finish`: the status and the headers have left by then.

Each visitor costs a request to the backend and a place among those that wait. 48 of the 64 places are for such loads, so the pages that everyone shares still get theirs, and `streams` load at a time. The heading shows before the data, which comes when the API has answered. Time until this heading in Chrome:

| The API answers after | In one part, as `/session` | Streamed, as `/mine` |
|---|---|---|
| a few ms | 0.04 s | 0.03 s |
| 0.1 s | 0.12 s | 0.02 s |
| 0.3 s | 0.33 s | 0.03 s |

Median of 5 visits on the machine of the service, on a 4-core Linux container: `python3 tools/measure_own.py .blood-toolchain/blood`. Send a page in one part, with `answer`, when its status depends on the data, as with a 404 for somebody else's order.

### Put a visitor's part into a kept page

`/directory` is the same for everyone, so it is [kept](#regenerate-a-page). Its line "Signed in as ada" is not part of the copy: the page has a place for it, and the browser loads it from `/session/visitor`. To add such a part, follow `server/visitor.blood`:

1. Give an element `data-part="/address"`, and put into it what everyone may see until the part is there, such as a link to sign in. It stays there without JavaScript, when the visitor is not signed in and when the API is down.
2. Put `veinlet.PART_SCRIPT` into the head as a script of `type="module"`, and allow it with `script-src ${veinlet.part_script_hash()}` and `connect-src 'self'`, as `part_csp` does. It has 0.5 KB and serves all parts of a page.
3. Answer the address from `answer` with `veinlet.part`, or `veinlet.no_part()` to leave the page as it is. Both send `Cache-Control: no-store`. Only an answer with status 200 is shown, and never one from a redirect, such as a sign-in page. It goes into the page as HTML, so write it with `web.render_chunk`, which escapes names.
4. Keep the part as high as what it replaces, so that nothing below it moves.

The page shows after 0.04 s however long the API takes. The part was there after 0.03 s, 0.13 s and 0.33 s in the three rows above. Each visit to the page now causes a second request, also from visitors without a session, who cost the API nothing. The script takes the part out when the visitor leaves the page, and asks again when the back button brings the page out of memory, so a name does not come back after the sign-out. Use a streamed page when the part is the reason for the visit.

## Wait for the API in a route of your own

`http.App.handle` runs on the thread that answers every visitor, so a route there must never wait for a backend. The example saves the form of `/` there when the island does not run, and that route may wait:

1. Give the route the `.Worker {}` plan: `b.add_with_plan(.Post, "/", PLAIN_FORM, .Worker {})?`.
2. Reply to it from `answer` in the `veinlet.Pages` layer, as in `server/pages.blood`. Return `.None` for every other request, because those are kept pages. Decide by the route, not by the rest of the request.
3. Refuse forms of other websites with `web.http.check_csrf`, and give each call to the backend a time limit, as in `server/form.blood`.

The reply is not kept, so it may depend on the query, the cookies and the body. Such requests share the workers of first visits to kept pages: 4 at a time unless `workers` says otherwise, at most 64 in all, and others get a 503. During a stop, requests that still wait for a worker after 5 s are cut off.

### Show what the query asks for

`/search?city=Ankara` shows the addresses of one city, as `server/filter.blood` does it. The form above the list of `/directory` leads there. It is a plain HTML form without `method="post"`, so the browser puts the field into the address: it works without a script, and the result can be shared as a link. `answer` gives the page, because nothing of it may be kept. Anyone can send any query, so show its values with `v.text`, which never lets them become markup, and tell search engines to leave the page out with `noindex`.

Each visit asks the API. When only a few values make sense, give each one a kept page instead, such as `/directory/Ankara`.

## Show pages in several languages

`/tr/directory` and the pages below it are the directory in Turkish. The language is part of the address, so each language has a kept copy of its own, a link leads to the language that its sender saw, and search engines find both. To add one, follow `server/language.blood`:

1. Write both texts where the page uses them: `l.say("Directory", "Dizin")`. There are no keys and no files of texts. When one is missing, or a third language becomes a third parameter, the compiler names each place.
2. Add a route for each translated page, such as `/tr/directory`, with an ID of its own, and let `language_of(path)` tell the language when it renders. With a third language, also extend `language_of`, `translated` and `sitemap_of`, which the compiler does not check.
3. Take the head from `l.head(title)`, which sets `lang` for screen readers and the browser's own translation. `translated` names the page in the other language for search engines, and needs `PUBLIC_URL`.
4. Link to the other language with `l.path`, and add the pages to the sitemap.

One renewal [by name](#regenerate-a-page) renews the copies in every language. The example has no renewal by path for the Turkish ones. A visitor is not sent to another language on their own, because search engines and people who follow a link should get the page they asked for. The form of `/` and the other pages are in English only: texts of the island would go into the WebAssembly file, which everybody downloads in every language.

## Use a font of your own

Start with the fonts of the visitor's system, as every page of the example but one does. They cost nothing and are there at once. A font of your own is worth it when it carries your brand, and then often in the headings alone.

The heading of `/cities` uses Figtree, from a file of 11 KB. Measured by `tools/measure.py` with an empty cache on a connection with 150 ms and 1.6 Mbit/s, median of 5 visits in Chrome. The first row is the same page with the file blocked, and for the last one we added `preload_fonts` to `cities_head`:

| `/cities` | Text is there | Font is there | Picture is there | Moves |
|---|---|---|---|---|
| System font | 0.19 s | | 0.48 s | 0 |
| Own font, as in the example | 0.20 s | 0.44 s | 0.54 s | 0 |
| Own font with `web.Head.preload_fonts` | 0.29 s | 0.43 s | 0.54 s | 0 |

To add one, follow `heading_font` in `server/cities.blood`:

1. Take a WOFF2 file with only the characters and the weight you need, and keep its license next to it. A Turkish text needs `latin-ext` as well: give that file an `@font-face` of its own with a `unicode-range`, and only pages with such letters load it.
2. Read it with `veinlet.Asset.read`, which gives it an address with its hash, so browsers keep it for good. Answer for it in `handle`, and add it to the store.
3. Leave it out of `preload_fonts` while the style is part of the HTML. The browser finds the file early enough, and with `preload_fonts` Chrome waits up to 0.1 s for it before it shows any text.
4. Name a font of the system that looks the same size until the file is there, so that no line breaks anew. `size-adjust` is the width of a text such as "The quick brown fox jumps over the lazy dog" in your font divided by its width in Arial, in the same weight. `ascent-override` and `descent-override` are the values of your font file divided by that number. `tools/test_browser.py` compares that text before and after. Android has no Arial: there the heading shows in the system's font at its own width first, and a long one can break anew.

## One rule for many pages

`check` in the `veinlet.Pages` layer is asked before every kept, streamed or other page, every file and form, and every address without a page. What it returns is sent in place of the page, so a rule for everything below a path is written once, and a page that you add there later follows it too:

```blood
fn check(req: http.Request) -> Option<http.Response> {
    if veinlet.is_below(req, "/members") && !signed_in(req) { .Some(http.Response.status(303).with_header("Location", "/sign-in")) } else { .None }
}
```

`signed_in` is yours. It has to check the token itself, such as its signature. That a cookie is there proves nothing, because anyone can send one. When only the backend can check it, return the page from `answer` and ask there, as `/session` does in [Let visitors sign in](#let-visitors-sign-in). The example also uses `check` for a trial that only some people may see. With `SITE_PASSWORD`, `server/password.blood` makes the browser ask for a password before any page, and only `/healthz` and `/renew-pages` stay open. Use it behind https alone, and take a long password, because nothing limits the attempts. It closes the page service, not the API.

- `check` runs on the thread that answers every visitor, so it must not wait for a backend or a database.
- A kept page below the path is still the same for everyone who may see it.
- Nobody keeps the answer of `check`, but a CDN may hand out files from `/assets/`, [moves](#move-a-page) and the rules for early loading without asking, so nothing in them may be secret.
- A renewal with a POST to the page's own path is checked as well. Renew pages behind a rule by name.

It costs too little to measure: with a password, `/directory` was answered 48,600 and 49,000 times per second, and 47,900 times without, in runs [like these](#under-load). Repeat it with `SITE_PASSWORD` set for `tools/load.py`.

## Let visitors sign in

With `SIGN_IN=on` for both services, only a visitor with a session can add an address or a picture. Everyone may still read.

```sh
target/api add-visitor ada     # prints a password, or replaces the old one and ends every session of ada
```

In the image, this is `docker compose run --rm api ./server add-visitor ada`. The API owns the accounts and decides what a visitor may do. The page service only keeps the token that the API gives out:

1. `/session` sends name and password to the API, and puts the token into a cookie that no script can read. The cookie ends with the session.
2. The form sends its requests to `/api/v1/addresses` of the page service, which adds the token and passes them on. So it does not matter at which address the API is, and the API needs no cookies.
3. A form from another website is refused by `web.http.check_csrf`, and the cookie is `SameSite=Lax`.
4. `check` sends a visitor without the cookie from `/` to `/session`. This is only for convenience and protects nothing, because it cannot know whether a token works. The API refuses a wrong or old one, and the page service then takes the cookie away.
5. Only `/session`, [`/mine`](#show-a-visitor-their-own-data) and the [line on the directory](#put-a-visitors-part-into-a-kept-page) show something of the visitor. All are made for each visit and sent with `Cache-Control: no-store`. The other pages never learn who asks, so they cannot show it to somebody else.

To use it with your own backend, give it the requests in [the contract](docs/CONTRACT.md#the-contract-in-http-and-json) and keep `server/session.blood`. The example API makes the passwords itself, at random. That is why their plain SHA-256 is safe to store, and why nothing limits the attempts. When people choose their own, use a slow hash such as `web.auth.hash_password` of blood-web and limit the attempts.

Over `http`, set `PUBLIC_URL=http://localhost:8080`, because Safari takes a `Secure` cookie only from https. Without `PUBLIC_URL`, the cookie is always `Secure`.

## Receive a file

`/pictures/Ankara` shows the picture of a city and a form that sends another one. It is a plain HTML form, so it works without a script and adds nothing to the WebAssembly file. Neither Blood nor blood-web reads what such a form sends, so `veinlet.parts` does. To add one, follow `server/picture.blood`:

1. Give the form `method="post"` and `enctype="multipart/form-data"`.
2. Give its route the `.Worker {}` plan and a limit, as `SAVE_PICTURE` has in `server/server.blood`. Without one, Blood takes 1 MB. Make it larger than what you accept: up to there your page can say that the file is too large, and beyond it the request ends with a 413 without a page.
3. Check `web.http.check_csrf`, then read the fields with `veinlet.parts(req)` in `answer`. `part.bytes(req)` is the file. A form that is broken or cut off is refused as a whole.
4. Decide by the first bytes what the file is, as `picture_type` in the contract does. Its name and type are what the visitor says. Never use the name as a path.
5. Check all of it again in the API, which anyone can call, and send a stored file with `X-Content-Type-Options: nosniff`.

The whole request is in memory until it is answered. When 50 visitors sent 2 MB at once, the page service used 137 MB at most and the API 55 MB, and all were saved within 1.3 s (`python3 tools/measure_upload.py .blood-toolchain/blood`, Linux container with 4 cores). Uploads share the workers of first visits: 4 at a time, at most 64 wait, and others get a 503. A file of up to 10 MB is read to say that it is too large, so 50 of those at once take over 500 MB. Visitors who send slowly hold their part in memory too, so put a limit on connections in front of the service when strangers may send files. For large files, such as videos, let the browser send them to your storage directly.

A picture is stored as it came, with everything the camera wrote into it, such as the place. Remove that in the API if others will see it.

## Move a page

`veinlet.moved` sends visitors of an old address on, with their query, when no page takes it. The list is `moves` in `server/server.blood`:

```blood
veinlet.Moved { from: "/list", to: "/directory" },
veinlet.Moved { from: "/list/*", to: "/directory/*" },
veinlet.Moved { from: "/map", to: "/cities", for_now: true },
```

The first entry that fits counts. Browsers remember a move for an hour, and search engines replace the address. With `for_now: true` nobody does. Without `/*` at the end of `to`, everything below `from` leads to that one address. `to` can also name another site, but a visitor cannot choose one. Remove the route of the old page, because a page wins over a move.

## Describe pages for search engines

`described` in `server/search.blood` gives a page its description, its one address and what a message with a link to it shows, all through `web.Head`. `PUBLIC_URL` names the origin that visitors use. With it, the service also answers `/robots.txt` and `/sitemap.xml`, which lists the city pages too. The sitemap is a kept page: a visitor after a quiet time gets the last copy while a new one is made, and the last copy stays when the API is down. Cities whose address Blood's router refuses are left out. When you add a page, add it to the list in `sitemap_of`.

## Load the next page early

Every page of the example sends a `Speculation-Rules` header, which leads to the rules of blood-web's `web.http.speculation_rules_response`. Chrome and browsers built on it then load the page behind a link while the visitor points at it, without any script. Others ignore the header. [It saves about 0.1 s](#links). `server/navigation.blood` has the links and the header.

The visitor gets the page as it was when the pointer came. Who passes over "Cities", saves an address and then opens "Cities" can miss their own address there. Give a link `data-no-prefetch` if its page must show what was just changed. A link that changes something when it is opened must be left out: the rules skip `/api/*`, `/auth/*`, `/logout*`, `/admin/*`, `/checkout/*` and links with `rel="nofollow"` or `data-no-prefetch`, and the function takes more paths.

## Show pictures

The picture on `/cities` is 1,200 pixels wide. `veinlet.Picture.read` in `server/server.blood` makes a JPEG of each width you list, and `v.sized_img` in `server/cities.blood` offers them to the browser, which takes the one that fits its screen:

| Screen | File it takes | Size |
|---|---|---|
| Phone, 360 points wide with 2 dots per point | 800 pixels | 30 KB |
| Small phone, 320 points wide with 1 dot per point | 400 pixels | 9 KB |
| Large screen with 2 dots per point | 1,200 pixels | 78 KB |

The page names the size of the picture, so nothing moves when it arrives. Each address has a hash, so browsers keep the file for good. `tools/test_browser.py` checks the sizes and the layout in Chrome and prints the bytes, and `tools/verify.py` the addresses.

- Say in `sizes` how wide the page shows the picture. Without it the browser assumes the whole width of the window.
- Set `priority: true` only for the picture at the top. The others wait until the visitor comes near them.
- The service makes the files when it starts. On a 4-core Linux container, this picture made the start 0.016 s longer (0.055 s in all) and took 6.5 MB more memory. One of 6,000 pixels made the start 0.27 s longer. So give it files that are not much wider than the widest you need, and measure the start when you have many.
- The result is always a JPEG, in which transparent parts turn black. What the camera wrote into the file is left out, also how it was held: turn the picture upright before you add it.

## Update a page

`veinlet.Asset` gives a file an address with a hash of its contents, such as `/assets/page.7692c3ad3540bb80.wasm`. HTML of one version therefore never runs with the WebAssembly of another, and browsers keep the file without asking again. It is compressed once at the start and sent with gzip to browsers that accept it. If the build leaves a Brotli version next to the file, as `brotli page.wasm` does, browsers that accept it get that one. They ask for it on `https` addresses and on `localhost`. A Brotli file that does not hold the same bytes is ignored.

During an update, a visitor can have the HTML of one version and reach a server of the other, which does not know the file. The form then does not start. To prevent it, give all versions one folder in `ASSET_STORE`. Each server puts its files there before it answers, and sends the files of the others from there, without compression. A new version adds 180 KB, and another 150 KB when blood-web changes. Delete old files when no running server and no open page needs them. The first update with this setting is not covered, because the older servers do not use the folder yet.

A server that cannot add its files does not start, so the old version keeps running. A restart of a version whose files are already there only needs to read them. Choose a folder that answers quickly: while a server reads from it, its other visitors wait.

To replace a server without losing a request, start the new one, wait for its `/healthz`, send new requests only to it, wait until the old one has answered its own, and then stop the old one. `tools/test_update.py` does this with an API that already sends a field the pages do not know.

We compared this with copying the last version's file into the next image. That needs no shared folder, but covers only one direction: the servers that still run the old version cannot know the new file.

## Read the log

`veinlet.serve` tells `std.Log` about each request and each render of a kept page. The application decides where that goes: `std.Log.Null` drops it, `log.Stderr` from Blood's `log` package writes it, and `otel.http.LogSink` sends it to OpenTelemetry. The example writes JSON:

```json
{"ts":"2027-01-02T02:11:55.333958108Z","level":"error","kind":"event","target":"veinlet","msg":"render","fields":{"path":"/directory","status":503,"ms":0}}
{"ts":"2027-01-02T02:11:55.33397323Z","level":"error","kind":"event","target":"veinlet","msg":"request","fields":{"path":"/directory","status":503,"ms":1}}
```

A line has the path without its query, and nothing else about the visitor. A status of 500 or more has the level `error`. The time ends when the answer is ready, or for a streamed page when its last part was sent or the visitor left. Veinlet adds a `cause` when it refuses a request because it is too busy, when a page has no copy to serve, and when a streamed page is cut off or its turn came too late. Requests that Blood refuses itself have no line, such as a malformed one or one with a body that is too large. `log.Filter.By` can drop events by level or target.

Make each request to a backend through `veinlet.ask`, as in `fetch` in `server/pages.blood`. It logs a line when the request begins and one when it ends, with the page, the time and the cause of a failure. It also gives the request an ID in the standard `traceparent` header. The example API and a Blood Boot API with `boot.web.Logged` write the same `trace_id`, so a page without its list leads to the statement that failed (shortened):

```json
{"kind":"span_end","target":"veinlet","trace_id":"cabaf3203725a42af29415a4b95244d2","msg":"backend","duration_ns":1116237,"status":"error","fields":{"path":"/cities","cause":"GET http://localhost:18081/v1/addresses: HTTP 500 Internal Server Error"}}
{"kind":"event","trace_id":"cabaf3203725a42af29415a4b95244d2","msg":"database","fields":{"error":"Error.Usage","sql":"SELECT id, street, city FROM addresses ORDER BY id"}}
```

Visitors can share one such request, so the line of a visitor has no ID. Find the request by its page and time. The page service ignores an ID that a visitor sends. The API continues any valid one, and takes a new one otherwise. `examples/boot-api` does not log its requests yet. Keep the `veinlet` target at the level `info`: a filter that drops these lines also drops the causes and the ID.

Once a minute, and when the service stops, a line counts what happened to the kept pages since the start. `tick_ms` in `http.ServerConfig` changes the minute and must be above 0. A renewal that meets a visitor of the same page can shift a number by one.

```json
{"ts":"2027-01-02T02:40:12.120394811Z","level":"info","kind":"event","target":"veinlet","msg":"kept pages","fields":{"hits":3,"waited":0,"refused":0,"renders":2,"failures":0,"dropped":0}}
```

| Counter | Meaning |
|---|---|
| `hits` | Visitors who got a copy at once |
| `waited` | Visitors who waited for a render that another one had started |
| `refused` | Visitors who got the error of a render that failed less than `retry_ns` ago |
| `renders`, `failures` | Renders that gave a copy or failed. A renewal that fails has only its own line. |
| `dropped` | Copies that were pushed out because `max_pages` was reached. If it keeps growing, raise `max_pages`, unless somebody requests random paths. Copies added by a renewal or in the background are not counted, and failures also take room for `retry_ns`, so it can be low. |

They are in the log and not at an address of their own, which would need a key. Each copy of the service counts for itself.

Both example APIs in Blood log a failed database statement without its values, in the JSON fields `error` and `sql`. Blood's database errors only have a kind such as `Error.Usage`, here for a missing table, and no text. With Blood Boot, `boot.data.Logged` writes them. It does not see a row that cannot be decoded.

## The example

An address list in `examples/addresses`:

| Package | Holds | Depends on |
|---|---|---|
| `contract` | Path, types, errors and the validation rule | Nothing |
| `api` | An ordinary `http.App` and the SQL | `contract` |
| `page` | The form and the list, which run in the browser | `contract`, blood-web |
| `server` | The pages that need the API's data and the service that delivers everything to the browser | `contract`, `page`, `veinlet`, blood-web, `tls.awslc` |

The API starts itself with Blood's `http` package and does not use `veinlet`. It repeats a few lines on purpose: it stands for any backend, and a backend must not need a package for web pages.

The browser sends new addresses to the API directly. The first list comes with the page, which waits for it only briefly and keeps working when the API is down. Another repository can use the contract alone, as a Git dependency on `examples/addresses/contract` at a fixed commit.

### With a Blood Boot backend

`examples/boot-api` answers the same contract with [Blood Boot](https://github.com/karademirmustafa/blood-boot)'s modules. It is a workspace of its own that fetches both the modules and the contract with Git, as another repository would, so the first build needs access to GitHub. Its `package.lock` pins them, so after the next change to the contract, the new page is tested against a backend that still has the old one. Move it with `blood pkg update`. The page needs no change:

```sh
mkdir -p target
(cd examples/boot-api && ../../.blood-toolchain/blood build app.main -o ../../target/boot-api)
target/boot-api migrate
target/boot-api      # port 8081, in place of the example API
```

It takes the [variables](#deploy-it) of the example API, and `HOST=0.0.0.0` to accept other machines. Without `DATABASE_PATH` it uses a file of its own, `boot-api.db`. Two things had to be written in the service, because `@derive(http.Api)` and Blood Boot do not do them yet:

- Refuse a body that is not declared as JSON, so that an old browser cannot send one from another website without asking.
- Send the contract's error with its details, through `http.Answered`. The page would otherwise only say that the address did not save.

### With a backend in another language

`examples/python-api/server.py` is the same API in Python, without Blood and without packages. Start it in place of the example API, and the page works unchanged:

```sh
python3 examples/python-api/server.py      # port 8081
```

[The contract in HTTP and JSON](docs/CONTRACT.md) says what such a backend must send. The types in `contract.blood` do not show all of it, and that page lists what we had to find out.

## Run it

You need Git, curl, Python 3.9 or newer for our own checks, and `wasm-ld`: `sudo apt install clang curl lld` on Ubuntu, `brew install llvm lld` on macOS. From the repository root:

```sh
python3 tools/toolchain.py install .blood-toolchain
export PATH="$PWD/.blood-toolchain:$PATH"
(cd cli && blood build veinlet.cli.main -o ../target/veinlet)
target/veinlet dev
```

Open <http://localhost:8080>. After each save, `veinlet dev` rebuilds, restarts and tests only the service that changed, or both for a change in `contract`. It shows a change as soon as it is built, while the tests still run. Only the line `tested and running` says that they passed. If a build or a test fails, it prints the error and open pages show it at the bottom. After a failed build, the last version that was built keeps running. Open pages reload by themselves, and text in fields with a name stays, even when the island's state has new fields. Scroll position, open menus and other state start over.

On a 4-core Linux container with Blood 0.0.30, an open page showed a change to the form about 0.8 s after the save, and its tests ended about 0.3 s later. An API change took about 1 s. A contract change took about 4 s, most of it for building the API, where the compiler checks again what the program needs. It is the same tool that runs a [new project](#start-your-own-project). `veinlet.json` names the services of the example and their folders. It keeps what the compiler knows in `target/store`, about 400 MB. Delete it at any time while the tool is not running. [Vite and Next.js](docs/DEV-LOOP.md) show a change after about 0.03 s, without checking types or running tests.

## Start your own project

You need Git, curl and `wasm-ld`, as [above](#run-it), and no Python. Install [Blood](https://github.com/anomalyco/blood#get-started) and the version that Veinlet needs, then build `veinlet`. It is one file without dependencies and takes a few seconds:

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood toolchain install 0.0.30
git clone --depth 1 https://github.com/karademirmustafa/veinlet.git
(cd veinlet/cli && blood build veinlet.cli.main -o ~/.blood/bin/veinlet)
```

The `export` lasts until you close the terminal. Now start a project:

```sh
veinlet new my-site
cd my-site
veinlet dev
```

`my-site` has a page that loads items from any HTTP backend, a contract package for the types that both share, a kept page and tests. `veinlet new` also checks, tests and builds it, requests its pages and uses them in Chrome, if there is one. The project gets Veinlet at a fixed commit and does not need the clone.

Open <http://localhost:8080> and change a file: the page follows each save and shows what failed. On a 4-core Linux container, the server had a change after about 0.4 s. Until there is a backend, `veinlet dev` answers the page's requests, saves too, from `sample_api.json` on port 8081. To use yours, start it there first, or name it with `--api`.

| Command | What it does |
|---|---|
| `veinlet add opening-hours` | Adds a page with its route, its link in the navigation that all pages share, and a test |
| `veinlet add 'cities/{name}'` | Adds a page for each of your records, which you list in its `cities_name_known` |
| `veinlet check` | Checks everything again before you commit or deploy, and leaves the finished program in `target/server` |

The last part of `veinlet check` follows the steps in `browser.txt` in Chrome: it loads the items and presses a button. Change the steps along with your pages. On GitHub, the workflow of the project runs the same for each pull request. `docker build -t my-site .` makes an image of 46 MB that runs the same program. `API_URL` names the backend when it starts.

### Move a project to a newer Veinlet

`blood pkg update` brings the newest package, but the `Dockerfile`, `browser.txt` and the other files of the template are yours. To get their changes too, build the newest `veinlet` as above, commit your work and run this in the project:

```sh
old=$(sed -n '/name: "veinlet"/,/commit:/s/.*commit: "\(.*\)"/\1/p' package.lock)
git clone https://github.com/karademirmustafa/veinlet.git ../veinlet-new
git -C ../veinlet-new diff --binary --full-index --relative=skills/veinlet/template "$old" HEAD | git apply --3way
```

`package.lock` names the commit that the project has, so the patch holds only what changed since then. Your own edits stay. Where both changed the same lines, Git marks the conflict as in a merge, if you committed the project once before you edited it. When the patch is applied and no conflict is left:

```sh
blood pkg update
veinlet check
rm -rf ../veinlet-new
```

`site/layout.blood` is new in a project made before it existed: put the content of each older page inside `layout` and add its link to `navigation`. `veinlet` replaces `watch.py`, `add_page.py`, `check.sh` and `browser_test.py`, so the patch deletes them. If you changed the `check` of `browser_test.py`, write its steps into `browser.txt`. Have Chrome where your own CI runs `veinlet check`.

Run all of it each time: after `blood pkg update` alone, `package.lock` no longer tells how old the other files are. For a project from an older copy of the skill, `old` is the commit of that copy instead.

## Use it with a coding agent

The [Veinlet skill](skills/veinlet/SKILL.md) teaches an agent to start a site, choose how a page is rendered and avoid common mistakes. It follows the open [Agent Skills](https://agentskills.io) format, which Codex, Claude Code, Gemini CLI, Cursor, GitHub Copilot and others read:

```sh
npx skills add karademirmustafa/veinlet
```

That command needs Node.js 22.20 or newer. Without it, copy `skills/veinlet` into `.agents/skills/` of your project, or into `.claude/skills/` for Claude Code.

## Deploy it

The page and the API behind one https address, on one machine with Docker:

```sh
docker compose up --build
```

Open <https://localhost>. The browser warns, because Caddy signs that certificate itself. For a public address, point its name at the machine and open ports 80 and 443. Caddy then gets a real certificate. Anyone who finds the address can add entries, unless you turn on the [sign-in](#let-visitors-sign-in) with `SIGN_IN=on`. The settings go into `.env`, which Docker reads at each start:

```sh
echo SITE=addresses.example.com > .env
docker compose up --build -d
```

`compose.yaml` holds the settings of both services, and `Caddyfile` sends `/v1/*` to the API and the rest to the page. Nothing else needs a setting: streamed pages keep arriving in parts, and the headers and compression of the page service pass through. Another proxy has to do the same. The page service sends `X-Accel-Buffering: no` with streamed pages, which nginx follows, but only Caddy is tested. Each service can still be built, replaced and moved on its own.

Without the proxy, each service is one image:

```sh
docker build --target api -t address-api .
docker build --target page -t address-page .
docker run -p 8081:8080 -e WEB_ORIGIN=http://localhost:8080 -v addresses:/app/data address-api
docker run -p 8080:8080 -e API_URL=http://localhost:8081 \
  -e API_INTERNAL_URL=http://host.docker.internal:8081 --add-host host.docker.internal:host-gateway address-page
```

The same `Dockerfile` builds for x86_64 and arm64. Docker builds for the machine it runs on, and CI builds and starts both images on each.

After a change, Docker builds again only what depends on it. Packages are downloaded again only when a `package.blood`, `workspace.blood`, `package.lock` or the compiler changes, or when Docker's cache is gone. After a change to the form, `docker build` took 0.4 s for the API instead of 48 s before we split the steps, and 26 s instead of 33 s for the page, on a 4-core Linux container with the packages already there.

| Variable | Service | Meaning |
|---|---|---|
| `PORT` | Both | Port to listen on. 8080 in an image. Without one, the page uses 8080 and the API 8081. |
| `API_URL` | Page | Origin of the API as the browser sees it. Empty when a proxy sends `/v1/*` of the page's own address to the API. |
| `API_INTERNAL_URL` | Page | Origin of the API as the page's server sees it, with `http` or `https`. `API_URL` if not set. |
| `SSL_CERT_FILE` | Page | PEM file with the only certificate authorities to trust for an `https` API. Without it, those of the machine or the image. |
| `DIRECTORY_FRESH_SECONDS` | Page | Age at which the directory, the city pages and the sitemap are rendered again. 60 if not set. |
| `PUBLIC_URL` | Page | Origin of the page as visitors see it, with `http` or `https`, for [search engines](#describe-pages-for-search-engines). Without one, there is no sitemap and no `robots.txt`. |
| `RENEW_KEY` | Page | Secret with which the backend may ask for a new copy of a page. Nobody may if not set. |
| `SITE_PASSWORD` | Page | Password that the browser asks for before it shows [any page](#one-rule-for-many-pages). Everyone may see them if not set. |
| `SIGN_IN` | Both | `on` when only a visitor with a [session](#let-visitors-sign-in) may write. Everyone may if not set. Any other value stops the start. |
| `SESSION_SECONDS` | API | How long a session lasts. 43200, which is 12 hours, if not set, and at most 400 days. |
| `ASSET_STORE` | Page | Folder shared by all running versions, for [updates without a broken form](#update-a-page). In the image, `/app/store` is ready for a new Docker volume. Any other folder must be writable by user 65532. Not used if not set. |
| `FILES` | Page | Folder with the pictures and the font, `examples/addresses/server` if not set. The image has its own. |
| `WEB_ORIGIN` | API | The only website whose pages may use the API from a browser |
| `DATABASE_PATH` | API | SQLite file |

Both answer `GET /healthz` and stop cleanly on SIGTERM. The page service stores nothing that it cannot render again, so it can run in any number of copies. The example API can not yet: SQLite is a single file. A shared database such as PostgreSQL has to replace it first.

Over `https`, the page service checks the API's certificate and its host name, and the API must support TLS 1.3. If a check fails, the log gives the reason. The directory answers 503 without a copy, and the other pages come without the data. Blood 0.0.30 offers three layers for this. Sizes are of the page service on Linux x86_64:

| Layer | Binary | Platforms | Use |
|---|---|---|---|
| `tls.Disabled` | 2.3 MB | All | The API is only reached over `http` |
| `tls.Unaudited` | 3.2 MB | All, in Blood alone | Tests. Blood says not to use it in production. |
| `tls.awslc` | 5.6 MB | Linux, macOS and Android on arm64, Linux, macOS and Windows on x64, iOS | What this example uses |

`tls.awslc` links the C library AWS-LC, so its package needs `allow_ffi: true`, the first build downloads that library from `anoma.ly` with `curl`, and the package cannot be built for the browser. That is why the island and the page service are two packages.

### Static pages

`blood run static_site.main` writes `target/site` with a `_headers` file: security headers for everything, and a year in the browser's cache for files with a hash in their name. Cloudflare Pages and Netlify read that file, so there the folder is all you upload, for example with `npx wrangler pages deploy target/site`. Keep the `/404.html` page. Without one, Cloudflare Pages answers a missing file with the home page and lets browsers keep it for a year.

Each Markdown file in `examples/static/posts` becomes a page such as `/posts/write-a-post`, and the home page lists them, newest first. The file starts with a title, a date and a description. A mistake there stops the build and names the file and the line. So do parts that blood-web would leave out or draw as something else, with the line where their paragraph or table starts: pictures, blocks of HTML, checkboxes, crossed out text and headings with a single `#`. It labels every quote as a note, starts every numbered list at 1 and shows other HTML as it is typed. Code gets a copy button, which needs a script of 2 KB. Pages without code have none. To use this in your own static site, copy `posts.blood` and add the dependencies `md` and `web.docs` from `package.blood`.

Without such a host, serve the pages from a container. `examples/static/nginx.py` translates the same `_headers` file for nginx, so there is one place to change a header. It stops at a rule that it cannot translate:

```sh
docker build --target site -t address-site .
docker run -p 8080:8080 address-site
```

CI compares the headers of both with the file, using Cloudflare's local server in place of its network. Netlify is not tested. nginx speaks plain HTTP here, so put your proxy for HTTPS in front of it.

blood-web's rules include `Strict-Transport-Security` with `includeSubDomains`: whoever visits the site over HTTPS cannot open any of its subdomains over plain HTTP for a year. `site.header` in `site.blood` overrides it. The folder also holds `.bw-manifest`, a list of its files. Leave it out of the upload if a page must stay unlisted.

## Change it

Paths are relative to `examples/addresses`.

| To change | Edit | The compiler or a test then points at |
|---|---|---|
| A rule or an error | `contract/contract.blood` | Every `match` that misses the new error |
| The path | `contract/contract.blood`, and `app/main.blood` in `examples/boot-api` | The tests that spell out the address |
| A field | `contract/contract.blood` | The API and the page code that builds it |
| What is stored | `api/store.blood` | `api/server.blood` |
| The form or the list | `page/page.blood` | The tests in the same file |
| The look of the pages | `server/style.blood` | `tools/verify.py` |
| What the first HTML of `/` contains | `server/home.blood` | `tools/verify.py`, `tools/test_browser.py` |
| The directory and the city pages | `server/directory.blood` | `tools/verify.py` |
| The picture of a city and its form | `server/picture.blood`, `api/store.blood` | `tools/verify.py`, `tools/test_browser.py` |
| The texts in Turkish | `server/language.blood`, and `l.say` in `directory.blood`, `filter.blood`, `navigation.blood` and `pages.blood` | The compiler, `tools/verify.py` |
| The search and its form | `server/filter.blood` | `tools/verify.py`, `tools/test_browser.py` |
| Saving the form when the island does not run | `server/form.blood` | `tools/verify.py`, `tools/test_browser.py` |
| The links at the top, and what is loaded early | `server/navigation.blood` | `tools/verify.py`, `tools/test_browser.py` |
| Descriptions, the one address of each page, and the sitemap | `server/search.blood` | `tools/verify.py` |
| The password for the whole site | `server/password.blood` | `tools/verify.py` |
| A visitor's own addresses | `server/mine.blood`, `api/session.blood` | `tools/verify.py` |
| The visitor's line on a kept page | `server/visitor.blood` | `tools/verify.py`, `tools/test_browser.py` |
| Signing in, and what needs it | `api/session.blood`, `server/session.blood`, `check` in `server/pages.blood` | `tools/verify.py`, `tools/test_browser.py` |
| The page with the number of addresses per city | `server/cities.blood` | `tools/verify.py` |

The compiler does not see the API in another language. After a change to the contract, also edit `examples/python-api/server.py` and [docs/CONTRACT.md](docs/CONTRACT.md).

Nothing is generated from the contract, because both sides already use its path and types directly. Blood can derive routes and a client with `@derive(http.Api)`. We tried it on this contract with Blood 0.0.30 and left it out for two reasons:

- It does not keep the contract's error type on both sides. An error sent through `http.Status` keeps only its status. `http.Answered` can send the details, but then the operation no longer names the error and the derived client returns the reply undecoded. blood-web's `Endpoint` gives the form the typed error.
- To share the client, the contract would depend on `http` and need access to the network and files. Today it needs nothing.

Consider it for an API whose errors need no details, or when a new Blood version keeps the error type on both sides.

Old and new versions run side by side during a deployment. Only add optional fields and new errors to version 1 of the contract, and deploy the API first. An older page ignores a new field and shows a general message for an error it does not know. Both cases have a test. Anything else needs a version 2 path. Once version 1 is deployed, add the new path next to the old one, and remove the old one when no page uses it.

## Check it

```sh
python3 tools/verify.py .blood-toolchain/blood
python3 tools/test_dev.py .blood-toolchain/blood
python3 tools/test_browser.py .blood-toolchain/blood
python3 tools/test_backends.py .blood-toolchain/blood
python3 tools/test_update.py .blood-toolchain/blood
```

`verify.py` runs the tests, builds both services and sends real requests. It needs the `openssl` command for a test certificate. It starts the page before the API and stops it after the API, and checks that a slow API does not hold up other pages. It also prints how far the WebAssembly file is from its recorded size and fails above a limit, both set at the top of the file. `test_dev.py` checks `veinlet dev` in the same way, with a half-filled form open in Chrome. `test_browser.py` fills in the form in Chrome, without the API, after it returns, with an address that is already saved and with one whose answer gets lost. It checks that the browser does not load a list that came with the page. It also saves an address with the keyboard alone and checks the labels, the focus and the messages that a screen reader gets. `test_backends.py` sends the requests of `verify.py` to the Blood Boot API and the Python API, and reads their addresses on the pages. `test_update.py` replaces a running page service by a new version while eight visitors keep opening pages, and fails if one request does. `test_proxy.py` checks the containers of `compose.yaml`, and pauses the API to see that the first part of a page does not wait for it. `test_dev.py` and `test_browser.py` use an installed Chrome or Chromium, or the one that `CHROME` names. `test_browser.py` also checks that the page behind a link is there before the click. None of them measures speed. See [Speed](#speed).

## Speed

[Compared with Next.js and Astro](comparison/README.md): the same two pages on one processor core, and a first visit over a slow connection.

```sh
python3 tools/measure.py .blood-toolchain/blood
```

It loads the form in Chrome over a slow phone connection (150 ms, 1.6 Mbit/s) and measures the time until the list shows, until the form reacts and until a typed letter shows. Result on 2027-01-02 with Blood 0.0.30 and Chrome 159 on a 4-core Linux x86_64 machine, median of 5 visits:

| Visit | List shows after | Form reacts after | Downloaded |
|---|---|---|---|
| First | 0.18 s (0.17 to 0.18) | 0.75 s (0.75 to 0.76) | 85 KB: 64 KB WebAssembly, 17 KB scripts, 3 KB HTML, 1 KB rules for links |
| Next | 0.18 s (0.17 to 0.18) | 0.19 s (0.19 to 0.19) | 3 KB HTML, the rest comes from the browser's cache |

When the browser loaded the list itself, it showed after 0.94 s on a first visit and 0.36 s on the next.

The page names the WebAssembly file in its head, so the browser requests it together with the script. Without that, the form reacted after 0.93 s on a first visit. The WebAssembly file comes with Brotli when the `brotli` command is installed, as in the image. With gzip it has 75 KB, and the form reacted after 0.78 s.

The WebAssembly file is the last to arrive. In 2 first visits, the form reacted 9 to 10 ms after it. blood-web's second script is only requested after the first one, but it still arrived 65 to 73 ms before the WebAssembly file, so no gain is expected from asking for it earlier. That was not tried.

The services run on the same machine as Chrome, and its processor is faster than a phone's. Chrome adds the delay to each request but not to setting up the connection, so a real first visit takes longer. Without the early request and compression of the WebAssembly file, a first visit took 1.44 s. Compare results from the same machine only. Sizes count 300 bytes per file for headers. The list had one address. With 100, in a separate run before the example had a style, the HTML took 3 KB and the list showed after 0.18 s. Uncompressed it took 15 KB and 0.22 s, and the form of a next visit reacted after 0.26 s instead of 0.2 s, because it waits for the whole HTML. Put only the first part of a long list into the page.

The look of the example is part of its HTML, from `style.blood`. The browser draws the first picture after 0.20 s (0.18 to 0.20). With the same style as a file, it waited for one more answer and drew it after 0.34 s (0.33 to 0.34), in 3 first visits each. Later visits can take such a file from the cache. For a large stylesheet on many pages, a file that `veinlet.Asset` serves is better, because the browser keeps it.

### Links

`measure_links.py` opens the directory over the same kind of connection, points at a link for 0.3 s and clicks. Chrome starts to load the page after 0.2 s. Time from the click, median and range of 5 visits:

| Next page | | First picture after | List shows after |
|---|---|---|---|
| `/cities` | Loaded early | 0.08 s (0.08 to 0.09) | 0.07 s (0.07 to 0.07) |
| | Without the rules | 0.20 s (0.19 to 0.20) | 0.18 s (0.18 to 0.18) |
| `/` | Loaded early | 0.08 s (0.08 to 0.09) | 0.07 s (0.07 to 0.08) |
| | Without the rules | 0.19 s (0.19 to 0.20) | 0.18 s (0.18 to 0.18) |

The list counts when it is in the page, just before it is drawn. A link that is pointed at but not clicked cost one request for the page and one from there to the API, and none without the rules. `/directory` is kept, so it would rarely ask the API. The rules are one more small request, which the browser keeps for five minutes. Phones were not measured. Chrome decides there by what is in view, so it may load pages that nobody touches. Each connection has its own limit of speed here, and setting one up is not delayed.

### On a slow processor

`measure.py` repeats the visits with Chrome's main thread slowed down 6 times, and types 18 letters into the form on each visit. A letter counts from the key press until the next frame is drawn. Result in the same environment, median and range of 5 visits, and of their 90 letters:

| Visit | List shows after | Form reacts after | A letter shows after |
|---|---|---|---|
| First | 0.18 s (0.17 to 0.18) | 0.75 s (0.75 to 0.76) | 11 ms (3 to 17) |
| First, 6 times slower | 0.22 s (0.19 to 0.22) | 0.83 s (0.83 to 0.83) | 13 ms (10 to 21) |
| Next | 0.18 s (0.17 to 0.18) | 0.19 s (0.19 to 0.19) | 12 ms (5 to 16) |
| Next, 6 times slower | 0.22 s (0.21 to 0.23) | 0.39 s (0.38 to 0.39) | 13 ms (10 to 21) |

On this connection, a first visit spends most of its time on the download, and the slower main thread adds 0.08 s. Two separate runs with 3 visits, still with gzip, went further. With 100 addresses in the page and 6 times slower, a letter took 14 ms (11 to 26). With one address and 20 times slower, the form reacted after 1.08 s on a first visit, and the slowest letter took 79 ms. [Up to 200 ms](https://web.dev/articles/inp) counts as good.

"6 times slower" is relative to this machine and does not stand for a certain phone. Chrome slows down only the main thread. It compiles the WebAssembly file on other threads at full speed, so a real slow phone needs longer before the form reacts.

### What the WebAssembly file contains

Almost all of it is blood-web and Blood's standard library. Sizes of smaller islands on 2027-01-02 with Blood 0.0.30, with the build options of `verify.py`, before an update of blood-web that made the form 0.7 KB larger:

| Island | Size | With gzip |
|---|---|---|
| One button, without support for requests (`dispatch_bare`) | 62 KB | 28 KB |
| One button (`dispatch_prod`, as in all rows below) | 107 KB | 46 KB |
| And a list that arrives as plain text | 116 KB | 49 KB |
| Or a list of a type of the contract | 143 KB | 61 KB |
| That, a typed save and a text field in a form | 165 KB | 69 KB |
| The example's form | 179 KB | 74 KB |

An island that only reacts to clicks and typing should use `dispatch_bare`. It ignores requests without an error, so the form cannot use it. Reading JSON into types adds 11 KB with gzip, and the save uses most of that code again. Everything else in the form is the last 5 KB. Without the text about saving and loading, the items of the list, the marks on a wrong field or the list that comes with the page, the file was less than 1 KB smaller with gzip each time, so they stay.

Brotli at level 11 makes the example's form 15% smaller than gzip, 63 KB. The image build uses the `brotli` command for it, because the encoder of Blood 0.0.30 stops at level 6, which saves nothing over gzip. `wasm-opt -Oz` is not used: it saves 2% after compression and would be one more tool to install.

### Under load

```sh
python3 tools/load.py .blood-toolchain/blood oha
```

It sends requests to a release build of the page service with [oha](https://github.com/hatoo/oha) on Linux: first as many as possible, then 2,000 per second to measure the waiting time without a queue. Result on 2027-01-02 with Blood 0.0.30 and oha 1.17.0 on a 4-core Linux x86_64 machine (Intel Xeon at 2.60 GHz, a virtual machine), 32 connections, median of 3 runs of 3 s and their range:

| Answer | Requests per second | 99% answered within, at 2,000 per second |
|---|---|---|
| `/` with 100 addresses, asks the API | 17,800 (17,400 to 19,000) | 1.43 ms (1.41 to 1.46) |
| `/directory` with 100 addresses, kept | 50,900 (50,200 to 51,500) | 0.42 ms (0.38 to 0.42) |
| The WebAssembly file, 74 KB compressed | 36,800 (33,000 to 37,400) | 0.34 ms (0.33 to 0.36) |

At 2,000 per second every `/` had its list. As fast as possible, 68% had it (66 to 69%), and the others were sent without it because all threads were busy. Before waiting visitors shared a request to the API, it was 28%, at 18,600 requests per second. The service used 7.6 MB of memory after the start and 11.9 MB at most over all three, with one kept page. That was before the example had a picture, which takes 6.5 MB more.

The API and its database run on the same machine and take their share of it in the first row. oha and the services share the same 4 cores and no real network lies between them, so the numbers do not predict another setup. The file alone amounts to about 22 Gbit/s, more than many networks carry. Files of `examples/static` are not in the table, because nginx or a static host [delivers them](#static-pages).

On a small server, one core and 128 MB, measured before waiting visitors shared a request, a kept page is answered as often as above, the file about a third less often than without limits in a run with the same versions (33,600), and `/` a third as often. `load.py` takes the megabytes as its last argument and then runs the page service in a container (Linux with Docker). Everything else runs on the other three cores:

| Answer | Requests per second | 99% answered within, at 2,000 per second |
|---|---|---|
| `/` with 100 addresses | 6,300 (6,000 to 6,300) | 2.24 ms (2.18 to 2.48) |
| `/directory`, kept | 49,200 (48,900 to 49,400) | 0.43 ms (0.42 to 0.44) |
| The WebAssembly file | 23,200 (23,100 to 23,200) | 0.44 ms (0.41 to 0.48) |

As fast as possible, 35% of `/` had the list, and all of them at 2,000 per second. The service used 7.4 MB after the start and 11.4 MB at most, before the example had a picture. With it, add 6.5 MB here and to the limits below.

More visitors at once need more memory. With `CONNECTIONS=1000`, 32 MB was the smallest of 8, 16 and 32 MB that worked: the service used 19.9 MB and answered 99% of `/` within 62 ms, and with 16 MB it did not survive. With 32 connections 16 MB was enough, and 8 MB slowed `/` down and often left out its list. Add the size of your kept pages, up to `max_pages` of them.

## Known gaps

- Without [`ASSET_STORE`](#update-a-page), a browser can ask a copy of the new version for the WebAssembly file of the old one during an update. It gets a 404, never the wrong file, and the form does not start until the page is reloaded.

## Contribute

Read the [contribution guide](CONTRIBUTING.md). Coding agents start with [AGENTS.md](AGENTS.md). Veinlet is licensed under the [MIT License](LICENSE).
