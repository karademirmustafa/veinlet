# Features compared with other web frameworks

Reviewed on 2027-01-02. Veinlet should offer what people know from comparable frameworks. This list shows what is there, what is missing and what comes first.

**Result** · All ways to render are there and tested. Missing for most sites are texts in several languages and a second island on a page. blood-web already has parts of most of them, so several tasks only have to connect and test them.

[Ready parts](PARTS.md), such as a dialog or a date field, have a list of their own.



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
| A form bound to a type, with a message under each field | Guide | Guide | – | Tested, [see the guide](FORMS.md) | VL-130 |
| Types and validation shared with the API | Yes | Yes | Yes | Tested, and any HTTP backend works | |
| Error pages | Yes | Yes | Yes | Tested | |
| File names with a hash | Yes | Yes | Yes | Tested | |
| Pages update while you work | Yes | Yes | Yes | Tested | |
| Project template with container and CI | Yes | Yes | Yes | Tested | |
| A page per record, such as `/cities/Ankara` | Yes | Yes | Yes | Tested | |
| A layout that pages share | Yes | Yes | Yes | Tested in the template | |
| Sign-in | Guide | Guide | – | Tested in the example, with accounts in the API | |
| Pages with a visitor's own data | Yes | Yes | Yes | Tested, in one part or streamed | |
| Pages that read the query, such as a search | Yes | Yes | Yes | Tested in one part; a streamed page can take the query too | |
| Renew all kept pages that show a record | Yes | Yes | – | Tested | |
| Description, social card, sitemap, robots | Yes | Yes | In part | Tested | |
| Images in several sizes | Yes | Yes | – | Tested, made when the service starts | |
| Own fonts without a jump | Yes | Yes | – | Tested; the numbers for the fallback are yours to work out | |
| Load the next page before the click | Yes | Yes | – | Tested | |
| Redirects of old addresses | Yes | Yes | Yes | Tested | |
| One rule for many pages, such as a sign-in | Yes | Yes | In part | Tested with a password for the whole site | |
| File upload | Yes | Guide | Yes | Tested with a form, up to a few megabytes | VL-183 for larger files |
| Browser tests in a new project | Guide | Guide | Yes | Tested, part of the checks | |
| Several languages | Guide | Yes | – | Missing | [#54](https://github.com/karademirmustafa/veinlet/issues/54) |

## Extra

Useful for some sites. They come after the core, one by one. Nobody who does not use one should pay for it in size or speed.

| Feature | Next.js | Astro | Leptos | Veinlet | Next step |
|---|---|---|---|---|---|
| Content from Markdown files | Yes | Yes | – | Tested, without pictures | |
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

## Also in blood-web

blood-web has these parts too. They are not compared with the other frameworks here, and nobody has tried them with Veinlet.

| Feature | Next step |
|---|---|
| Very small islands (`web.slots`) | VL-173 |
| Warnings about broken links, images and large files in a static build | VL-174 |
| Light and dark theme before the first picture | VL-175 |
| Menus and dialogs without JavaScript | VL-176 |
| WebSockets | VL-178 |
| Shared and offline editing (`sync`, `crdt`) | VL-179 |
| Motion inside an island | VL-180 |
| Canvas, WebGL2 and audio | VL-181 for charts, no task for the rest |
| Sign-in, sessions and tokens (`web.auth`) | None. Accounts belong to the API, so that page and API stay independent. |

## Left out

- **Functions of the page that read the database.** Page and API stay independent, so the page asks over HTTP.
- **React, Vue or Svelte components.** The browser part is Blood. A page can still load any script.
- **Packages for one company's CMS or database.** Anything with an HTTP API works already.
- **Changing images on request.** Sizes are made when the service starts, which needs no extra service.

When a row changes, update it here in the same PR. Tasks named `VL-` are in [tools/backlog.json](../tools/backlog.json) and become issues from top to bottom.
