# Features compared with other web frameworks

Reviewed on 2027-01-02. Veinlet should offer what people know from comparable frameworks. This list shows what is there, what is missing and what comes first.

**Result** · All ways to render are there and tested. Missing for most sites are a layout that pages share, streamed pages that read the query or a visitor's session, images in several sizes, and faster moves between pages. blood-web already has parts of most of them, so several tasks only have to connect and test them.

## Compared with

| Framework | Why | Read |
|---|---|---|
| [Next.js](https://nextjs.org/docs/app) 16 | Widely known, and has all four ways to render | Index of its documentation |
| [Astro](https://docs.astro.build/en/getting-started/) 7 | Mostly HTML with islands, as here | Index of its documentation, [caching](https://docs.astro.build/en/guides/caching/), [languages](https://docs.astro.build/en/guides/internationalization/), [settings](https://docs.astro.build/en/reference/configuration-reference/) |
| [Leptos](https://book.leptos.dev/) 0.8 | WebAssembly from a compiled language, as here | Index of its book, [ways to render](https://book.leptos.dev/ssr/23_ssr_modes.html), [README](https://github.com/leptos-rs/leptos/blob/main/README.md), [build tool](https://github.com/leptos-rs/cargo-leptos/blob/main/README.md), [kept pages](https://docs.rs/crate/leptos_router/0.7.0/source/src/static_routes.rs), [uploads](https://docs.rs/server_fn/latest/server_fn/codec/index.html), [sockets](https://docs.rs/server_fn/latest/server_fn/index.html) |

We read their documentation and did not run them for this list. "Yes" means a part of the framework or its official packages, and "guide" means instructions without a part of its own. "–" means that we did not find it where we read, not that it is impossible.

In the Veinlet column, **tested** means that this repository has it with a test. **blood-web** or **Blood** means that the function is there, but nobody has tried it with Veinlet.

## Core

Needed by most sites. These come first.

| Feature | Next.js | Astro | Leptos | Veinlet | Next step |
|---|---|---|---|---|---|
| Static pages | Yes | Yes | Yes | Tested | |
| Pages rendered for each visit, streamed | Yes | Yes | Yes | Tested | |
| Kept pages that renew in the background | Yes | Yes | Yes | Tested | |
| Interactive parts in the browser | Yes | Yes | Yes | Tested with one island per page | [#112](https://github.com/karademirmustafa/veinlet/issues/112) |
| Forms that work without JavaScript | Yes | Yes | Yes | Tested | |
| Types and validation shared with the API | Yes | Yes | Yes | Tested, and any HTTP backend works | |
| Error pages | Yes | Yes | Yes | Tested | |
| File names with a hash | Yes | Yes | Yes | Tested | |
| Pages update while you work | Yes | Yes | Yes | Tested | |
| Project template with container and CI | Yes | Yes | Yes | Tested | |
| A page per record, such as `/cities/Ankara` | Yes | Yes | Yes | Tested; the command that adds a page cannot do it yet | VL-100 |
| A layout that pages share | Yes | Yes | Yes | Missing in the template | VL-101 |
| Sign-in | Guide | Guide | – | blood-web | [#29](https://github.com/karademirmustafa/veinlet/issues/29) |
| Pages with a visitor's own data | Yes | Yes | Yes | Possible with `Pages.answer`, untested; streamed pages get the path only | VL-102 |
| Pages that read the query, such as a search | Yes | Yes | Yes | Possible with `Pages.answer`, untested; streamed pages get the path only | VL-126 |
| Renew all kept pages that show a record | Yes | Yes | – | Missing: one address at a time | VL-103 |
| Description, social card, sitemap, robots | Yes | Yes | In part | blood-web; the sitemap only for static sites | VL-104 |
| Images in several sizes | Yes | Yes | – | blood-web writes the HTML and Blood can resize; making the files is missing | VL-105 |
| Own fonts that load early | Yes | Yes | – | blood-web | VL-106 |
| Load the next page before the click | Yes | Yes | – | blood-web | VL-107 |
| Redirects of old addresses | Yes | Yes | Yes | Missing | VL-108 |
| One rule for many pages, such as a sign-in | Yes | Yes | In part | Missing | VL-127 |
| File upload | Yes | Guide | Yes | blood-web in the browser; no server side | VL-109 |
| Browser tests in a new project | Guide | Guide | Yes | Missing in the template | VL-110 |
| Several languages | Guide | Yes | – | Missing | [#54](https://github.com/karademirmustafa/veinlet/issues/54) |

## Extra

Useful for some sites. They come after the core, one by one. Nobody who does not use one should pay for it in size or speed.

| Feature | Next.js | Astro | Leptos | Veinlet | Next step |
|---|---|---|---|---|---|
| Content from Markdown files | Yes | Yes | – | blood-web, for documentation sites | VL-111 |
| A visitor's part inside a kept page | Yes | Yes | – | Missing | VL-112 |
| Live updates from the server | – | – | Yes | blood-web | VL-113 |
| Islands that start when visible or idle | – | Yes | – | blood-web | VL-114 |
| Moves between pages without a page load | Yes | Yes | Yes | blood-web | VL-115 |
| Cache in a CDN that the service can empty | Yes | Yes | – | Missing | VL-116 |
| Traces to an OpenTelemetry collector | Yes | – | – | Blood | VL-117 |
| Speed measured at real visitors | Yes | – | – | Missing | VL-118 |
| Preview of unpublished content | Yes | – | – | Missing | VL-119 |
| Size of each part of a build | Yes | Guide | – | blood-web, for static sites | VL-120 |
| Works offline, can be installed | Guide | – | – | Missing | VL-121 |
| A site below a path, such as `/shop` | Yes | Yes | Yes | blood-web, for static sites | VL-122 |
| Tailwind or Sass | Yes | Yes | Yes | Missing | VL-123 |
| RSS feed and structured data | In part | In part | – | Data is possible with `web.Head`; feeds are missing | VL-124 |
| Run at the edge, such as Cloudflare Workers | Yes | Yes | – | blood-web | VL-125 |

## Left out

- **Functions of the page that read the database.** Page and API stay independent, so the page asks over HTTP.
- **React, Vue or Svelte components.** The browser part is Blood. A page can still load any script.
- **Packages for one company's CMS or database.** Anything with an HTTP API works already.
- **Changing images on request.** Sizes are made at build time, which needs no extra service.

When a row changes, update it here in the same PR. Tasks named `VL-` are in [tools/backlog.json](../tools/backlog.json) and become issues from top to bottom.
