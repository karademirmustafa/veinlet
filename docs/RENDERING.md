# Choose how a page is rendered

Five ways to show the same address list. Each one runs in this repository. One page can combine them: `/` in the example is streamed, and its form runs in the browser.

| Way | Who makes the HTML, and when | How old the list can be | When the API is down | Cost per visit |
|---|---|---|---|---|
| Static | The build, once | As old as the build | Nothing changes | A file. Any web host can send it. |
| Kept (ISR) | The server, at most once a minute | A minute, or until the API asks for a renewal | The last copy stays | A copy from memory |
| Server (SSR) | The server, for each visit | New | Nothing to ask: do not call an API here | One render |
| Streamed | The server, for each visit, in two parts | New | The top of the page and a message | One render and one API request |
| Browser (CSR) | The browser, after it loaded 88 KB | New, and it can change while the page is open | A message, and the rest of the page still works | One API request from the visitor |

## Decide

Take the first line that fits:

1. The content changes only with a release: **static**.
2. Everyone may see the same copy, and it may be a little old: **kept**. This is the fastest way to show data from an API, and it keeps working without it.
3. Everyone may see it, but it must be new: **streamed**.
4. It depends on the visitor, such as their own orders: **browser**. Kept and streamed pages get only the path, never cookies or the query.
5. It depends on the request but not on an API: **server**.

Then add a browser part, an island, for everything that reacts to the visitor. If such a page shows a list, stream the first list with it. In the example this shows the list after 0.17 s instead of 1.11 s on a slow connection. See [Speed](../README.md#speed).

## See each one

Start the example with its two services as in [Run it](../README.md#run-it) and add a few addresses at <http://localhost:8080>. Then:

| Way | Try | Code |
|---|---|---|
| Static | `.blood-toolchain/blood run static_site.main`, then open `target/site/index.html`. Its list is in `examples/static/addresses.json`. | `examples/static/site.blood` |
| Kept | `curl -i localhost:8080/directory`. Stop the API with `pkill -f target/api` and repeat it: the list stays. Save a file in `api` to start it again. | `examples/addresses/server/directory.blood` |
| Server | The frame of any page. A page without an API is `home` in the [template](../skills/veinlet/template/site/main.blood). | `skills/veinlet/template/site/main.blood` |
| Streamed | `curl -N localhost:8080/cities`, with and without the API | `examples/addresses/server/cities.blood` |
| Browser | Add an address at <http://localhost:8080>. The browser sends it, loads the list again and draws it. | `examples/addresses/page/page.blood` |

`/` shows two of them in one page: `examples/addresses/server/home.blood` streams the first list, and `page.blood` takes it over.

## Good to know

- A kept or streamed page must never contain personal data. A kept copy goes to everyone.
- Every visit to a streamed page asks the API. Each copy of the service asks it at most once a minute for a kept page, no matter how many people visit.
- Search engines and visitors without JavaScript see the list in every way but the last.
- The steps for kept and streamed pages are in the README: [Regenerate a page](../README.md#regenerate-a-page) and [Stream a page](../README.md#stream-a-page).
