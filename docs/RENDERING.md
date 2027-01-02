# Choose how a page is rendered

Four ways to show the same address list. Each one runs in this repository. One page can combine them: the server streams the first list of `/`, and the browser takes over from there.

| Way | Who makes the HTML, and when | How old the list can be | When the API is down | Cost per visit |
|---|---|---|---|---|
| Static (SSG) | The build, once | As old as the build | Nothing changes | A file. Any web host can send it. |
| Kept (ISR) | The server, when somebody visits and the copy is over a minute old | Usually about a minute. After a quiet time, the first visitor gets the old copy. | The last copy stays. Without one, 503. | A copy from memory |
| Server (SSR), streamed | The server, for each visit, in two parts | New | The top of the page and a message | One render and one API request. Visitors who wait at the same time share one. |
| Browser (CSR) | The browser, after it loaded 88 KB | New, and it can change while the page is open | A message, and the rest of the page still works | One API request from the visitor |

A page that needs no API can also be rendered for each visit in one part. That is the simplest way, and `home` in the [template](../skills/veinlet/template/site/main.blood) does it.

## Decide

Take the first line that fits:

1. The content changes only with a release: **static**.
2. It needs no API: **server**, in one part.
3. The visitor asks for it with the query, as in a search: **server**, [from `answer`](../README.md#show-what-the-query-asks-for).
4. Everyone may see the same copy, and it may be older than a minute now and then: **kept**. This is the fastest way to show data from an API.
5. Everyone may see it, but it must be new: **server**, streamed.
6. It shows one visitor's own data, such as their orders: **server**, streamed [with `own`](../README.md#show-a-visitor-their-own-data), or in one part when the status depends on the data.

Then add a browser part, an island, for everything that reacts to the visitor. If it shows a list that everyone may see, stream the first list with the page. In the example this shows the list after 0.17 s instead of 0.94 s on a slow connection. See [Speed](../README.md#speed).

## See each one

Start the example with its two services as in [Run it](../README.md#run-it) and add a few addresses at <http://localhost:8080>. Then:

| Way | Try | Code |
|---|---|---|
| Static | `.blood-toolchain/blood run static_site.main`, then open `target/site/index.html`. Its list is in `examples/static/addresses.json`. [Two ways to serve it](../README.md#static-pages). | `examples/static/site.blood` |
| Kept | `curl -i localhost:8080/directory` | `examples/addresses/server/directory.blood` |
| Server, streamed | `curl -N localhost:8080/`. The list is in the HTML. `/cities` streams the number of addresses per city, without a browser part. | `examples/addresses/server/home.blood`, `cities.blood` |
| Browser | Add another address in the form. The browser sends it, loads the list again and draws it. | `examples/addresses/page/page.blood` |

Stop the API with `pkill -f target/api` and try them again: the kept page still has its list, `/cities` shows a message, and the form of `/` still opens. Save `examples/addresses/api/server.blood` to start the API again.

## Good to know

- A kept page must never contain personal data, because its copy goes to everyone. It can leave a place for [a part that the browser loads](../README.md#put-a-visitors-part-into-a-kept-page). A streamed page can show a visitor's own data only through `own`, and then nobody else gets it.
- A visit to a streamed page asks the API, unless it can share a request that has not started yet. For a kept page, each copy of the service asks it about once a minute while people visit, and more often after a failure or a renewal.
- Search engines and visitors without JavaScript see the list in every way but the last.
- The form of `/` has an address (`action`), so the browser sends it itself while the WebAssembly still loads, when it fails to load, and without JavaScript. The page service then saves the address in `examples/addresses/server/form.blood` and shows the page again, or says why it did not. Without an `action`, blood-web holds such a try back, and drops it without a message when the WebAssembly fails to load.
- When the browser sends the form itself, the page service sends the address to the API and waits at most 2 s, on a worker thread, so a silent API does not hold up other pages. When no clear answer comes, the visitor reads that the address may not be saved.
- The steps for kept and streamed pages are in the README: [Regenerate a page](../README.md#regenerate-a-page) and [Stream a page](../README.md#stream-a-page).
