---
name: veinlet
description: Build or change a web page in the Blood language with Veinlet, on top of blood-web. Use when a project depends on `veinlet`, or when the user wants a page in Blood that is rendered on the server, runs in the browser as WebAssembly, is generated at build time, or is kept and renewed (ISR), for any HTTP backend. Not for the backend itself.
---

# Veinlet

Veinlet serves web pages written in Blood. The page and the backend are separate programs that share only paths, types and errors. It is at the feasibility stage: names can change, and only Blood 0.0.30 is supported.

## Before you write code

1. `blood -V` must work. If it does not, ask the user to install [Blood](https://github.com/anomalyco/blood). Do not pipe an installer into a shell yourself. If it prints another version than 0.0.30, run `blood toolchain install 0.0.30` once.
2. The browser part needs `wasm-ld`: `clang lld` on Ubuntu, `llvm lld` from Homebrew on macOS.
3. Do not guess Blood syntax. Run `blood guide` once, and search `blood guide http` for routes instead of reading it whole.
4. Read signatures from the version the project uses, not from memory: `blood map --sig 'veinlet.*'`, `blood map --sig 'web.View.*'` or `blood show veinlet.serve`.
5. `veinlet --help` must work too. It is one program without dependencies that starts, runs, extends and checks projects. If it is missing, build it next to `blood`:

   ```sh
   source=$(mktemp -d)
   git clone --depth 1 https://github.com/karademirmustafa/veinlet.git "$source"
   (cd "$source/cli" && blood build veinlet.cli.main -o ~/.blood/bin/veinlet)
   ```

## Start a project

One command writes the [template](template), then checks, tests and builds it and requests its pages:

```sh
veinlet new my-site
cd my-site && veinlet dev
```

Open <http://localhost:8080>. The project has two packages. `contract` holds the path and the type that the page shares with the backend. `site` has an island that loads items from the backend, a kept page and a test. `veinlet dev --api URL` names the backend, or `API_URL` does. Without both, it uses the program on the port after its own. If there is none, it answers there from `sample_api.json`, which has an answer for each path, so add yours when the contract changes. A POST to a path with a list adds an entry with the next `id`, without validation, until `veinlet dev` ends. Restart `veinlet dev` after you started a backend. The finished `target/server` never uses the file: there, `API_URL` names the backend. A backend must answer `GET /v1/items` with JSON such as `[{"id":1,"name":"Tea"}]` and allow the page's origin.

`veinlet dev` runs until you stop it, so start it in the background. After each save it builds the site again, and open pages follow. Read its output: `page: tested and running` means that the change works, and `page: waiting for a fix` comes after the error. It builds into `target/dev`. `--port` changes its port, and it also uses the two ports after it. It follows `contract` and `site`. For more packages or services, write a `veinlet.json`. The first service is the one that browsers see. Any other one needs a `port` of its own, the second is the backend that the page asks, and `sample_api.json` is not used then. `WEB_ORIGIN` tells them the address of the page:

```json
{
  "shared": "contract",
  "services": [
    {"name": "page", "packages": ["site", "server"], "program": "server.main", "wasm": "site.bw_call"},
    {"name": "api", "packages": ["api"], "program": "api.main", "port": 8081}
  ]
}
```

Run `veinlet check` when you are done: it also checks the style, builds the optimized `target/server`, requests its pages and uses them in Chrome, with the answers of `sample_api.json`. Of a `veinlet.json`, it builds the first service only, and checks and tests the packages of all. `browser.txt` has the steps for the last part. Change them along with what a visitor can do on your pages:

| Step | What it does |
|---|---|
| `open /kept` | Opens a page, which has to answer with 200 |
| `see Tea` | Waits until the page shows the text, at most 10 seconds |
| `click Load again` | Clicks the button or link with exactly this text |
| `fill name Green tea` | Writes into the form field with this name |
| `post /v1/items {"name": "Lemonade"}` | Adds an entry to the answers of `sample_api.json` |
| `script document.title === "Home"` | Waits until the JavaScript gives true |

An error or a warning in the console of a page fails the check. Without Chrome, the steps other than `open` are left out, except where `CI` is set. `CHROME` can name one. With the `brotli` command installed, the WebAssembly file becomes about 15% smaller to download. Deploy `target/page.wasm.br` too then.

`veinlet add opening-hours` adds a kept page at `/opening-hours`: its file with a test, its route, its line in `render` and its link in the navigation. When `site/main.blood` or `site/layout.blood` has changed too much, it prints the lines that you have to add. `layout.blood` has the navigation and the last line of all pages, so change them there, and put the content of every page inside `layout`. Then fill in the page and run `veinlet check`. `veinlet add 'cities/{name}'` adds a page per record: `/cities/Ankara` is found if the page's `cities_name_known` has `Ankara`, and is a 404 if not. Put your data in that function. A name with a `/`, or one that ends in a dot or a space, cannot be an address, so give such records another name there. Records get no link in the navigation.

Commit `package.lock`. On GitHub, `.github/workflows/check.yml` runs `veinlet check` for each pull request and each push to `main`, with the version of the tool that belongs to the commit in `package.lock`. `PORT` changes the port of the finished server. Only this machine can connect unless you pass `--public` to it.

## Choose how a page is rendered

| The content | Use | Example |
|---|---|---|
| Differs per visitor or request, and needs no backend | Server rendering: return `web.http.page(head, .Static)` from `handle` | `home` in the template |
| Reacts to the user | An island: `init`, `on`, `draw`, mounted with `v.mount` and `.Island` | `items.blood` in the template |
| Is the same for everyone but changes | A kept page: a route with the `.Worker {}` plan. `veinlet add` adds one. One `veinlet.Pages` layer renders all of them, so match on `path`. | `Kept` in the template |
| Shows a visitor's own data from a backend | A streamed page that returns the visitor's token as `own` from `begin`, or `answer` when the status depends on the data | [mine.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/mine.blood) |
| Is the same for everyone except for a small part, such as a name | A kept page with `data-part="/address"` and `veinlet.PART_SCRIPT`, and `veinlet.part` from `answer` | [visitor.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/visitor.blood) |
| Must be current, is slow to load and is the same for everyone | A streamed page: `begin` and `finish` in the same `veinlet.Pages` layer, and `streams` in `IsrConfig` | [cities.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/cities.blood) |
| Changes only with a release | The site builder in blood-web | [examples/static](https://github.com/karademirmustafa/veinlet/tree/main/examples/static) |

[RENDERING.md](https://github.com/karademirmustafa/veinlet/blob/main/docs/RENDERING.md) compares them with one address list, with data age, failures and cost.

## Describe each page

Give every public page a `description` in its `web.Head`. To name its one address and to answer `/robots.txt` and `/sitemap.xml`, follow [search.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/search.blood): the origin comes from a setting, never from the `Host` header, which the visitor chooses and a kept page would show to everyone.

## Call a backend

Follow [examples/addresses](https://github.com/karademirmustafa/veinlet/tree/main/examples/addresses). Its `page.blood` loads and saves from the browser, and `pages.blood` fetches on the server with a timeout. Set `timeout_ms` on every `web.Endpoint`, because blood-web waits without end by default.

To show a list at once, put it into the first HTML: `home.blood` streams it and passes it to the island in `Props`, and `init` in `page.blood` hands it to `web.Query.seeded`, so the browser does not load it again. Give the page an `otherwise` and a short timeout, so that it also works without the backend.

- Put the path, the types and the validation in a package that both sides use and that depends on nothing.
- When the backend has another origin, the page's `Content-Security-Policy` must name it, with `web.http.CspOptions { connect_src: [...] }`, and the backend must allow the page's origin. `home_begin` in `server/home.blood` shows the first, `api/server.blood` the second.
- When the page's server itself calls a backend over `https`, it needs `tls.awslc`, which cannot be built for the browser. Put the server and the island in two packages then, as the example does, and name the new folder in `veinlet.json`, as described [above](#start-a-project).
- In version 1 of a contract only add optional fields and new errors, and deploy the backend first.

## Avoid these mistakes

- To load the next page while the visitor points at its link, send the header of [navigation.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/navigation.blood) with each page and answer its address with `web.http.speculation_rules_response`. Name there every path that changes something when it is opened.
- When the address of a page changes, keep the old one working with `veinlet.moved`, asked in `handle` before the 404. [server.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/server.blood) shows it.
- A kept page gets only its path. Never put personal data, cookies or a query into it: every visitor sees the same copy. For a search or a filter, return the page from `answer`, where `req.query()` has the query and nothing is kept. Use a form with GET (`v.el("form", ...)`, as `v.form` always sends a POST) and show values with `v.text`.
- Return a status of 500 or more when a kept page cannot be rendered. Anything lower replaces the last good copy.
- Serve the WebAssembly file through `veinlet.Asset`. A fixed address lets a browser run an old file with new HTML.
- Prefer the fonts of the system. For one of your own, read the WOFF2 file with `veinlet.Asset.read`, name it in an `@font-face` with `font-display: swap`, and add a second `@font-face` that stretches Arial to the same size. Do not put it into `preload_fonts` while the style is in the HTML: that delays the first text. [cities.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/cities.blood) is an example.
- For a picture, read the file once at the start with `veinlet.Picture.read` and the widths you need, answer `/assets/` requests with its `answer`, and show it with `v.sized_img(p.src(), alt, p.width, p.height, web.ImageOptions { srcset: p.srcset(), sizes })`. `sizes` says how wide the page shows it. Ship the file with the service. [cities.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/cities.blood) is an example.
- Do not fetch from a slow backend inside `handle`: it holds up the other pages. Use `answer` for that, as described below. For a visitor's own data, stream the page and return what you need from the request as `own` in `veinlet.Start`: then `finish` gets it and nobody else gets the rest. [mine.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/mine.blood) is an example. Never let `begin` put personal data anywhere else.
- `begin` must not wait for anything, and the status is sent with it. When the data is missing, `finish` returns a message and the end of the page.
- Veinlet logs each request and each render through `std.Log`. Make each request to a backend through `veinlet.ask`: it logs the time and the cause of a failure, and sends an ID that the backend can log too. Add anything else with `std.Log.error`, without personal data.
- To show a change at once, let the backend send a POST with the `renew_key` of `IsrConfig` as a bearer token to the page's path. It needs a `.Post` route with the `.Worker {}` plan. Without one, or without a key, a change shows after `fresh_ns`. If a record shows on several pages, let each name it with `veinlet.shows(page, ["city:Ankara"])`, and send one POST to `/renew-pages?shows=city:Ankara`, which needs a `.Post` route for `veinlet.RENEW_PATH`. Name a page only at the one spelling of its path that you link to, because anyone can ask for `/%41nkara` and hundreds like it.
- Give `v.form` an `action` that the server answers, also when an island handles the form. Otherwise what a visitor sends before the island runs is lost when the WebAssembly fails to load.
- In a form, show each label, mark a refused field with `error` and `hint` and focus it with `c.focus`. Keep one `role: "status"` element on the page for progress and results. `page.blood` in the address example does all of it.
- For one rule for everything below a path, such as a sign-in, write `check` in the `veinlet.Pages` layer with `veinlet.is_below(req, "/members")`. It is asked before every page, file, form and unknown address, and must not wait for anything. That a cookie is there proves nothing: check its token in `check` itself, or ask the backend in `answer`. [password.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/password.blood) is an example. A layer that wraps another `Pages` layer has to pass `check` on.
- For several languages, put the language into the path (`/tr/directory`), so each has its own kept copy, and keep the texts of all languages next to each other in the page. [language.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/language.blood) is an example.
- For a sign-in, let the backend own accounts and tokens, and keep the token in an `HttpOnly` cookie of the page service, which adds it to the requests it passes on. Check `web.http.check_csrf` first, send `Cache-Control: no-store` with every page about the visitor, and leave the decision to the backend. [session.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/session.blood) is an example.
- To receive a file, read a `multipart/form-data` form with `veinlet.parts(req)` in `answer`, and give the route a `max_body`. Decide by the first bytes what the file is, and never use its name as a path. [picture.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/picture.blood) is an example.
- A route with the `.Worker {}` plan never reaches `handle`. It is a kept page, unless `answer` in the `veinlet.Pages` layer replies to it. `answer` may wait for a backend and use the whole request: [form.blood](https://github.com/karademirmustafa/veinlet/blob/main/examples/addresses/server/form.blood) saves a form that way. Check `web.http.check_csrf` first, and give each call a time limit.

## Finish

Run `veinlet check`. Start the server and request each changed page. Test an island with `web.TestApp`, as in `items.blood`. For a container, `docker build -t my-site .` uses the `Dockerfile` of the project, and `API_URL` names the backend as the browser reaches it when the container starts. Another Blood version needs its number and digests in the `Dockerfile` too. To move to the newest Veinlet, follow [these steps](https://github.com/karademirmustafa/veinlet#move-a-project-to-a-newer-veinlet), because `blood pkg update` alone leaves the other files of the template old. Read what changed first.
