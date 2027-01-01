# Veinlet

Web pages in Blood for any backend that speaks HTTP. The page and the backend are built, deployed, scaled and stopped on their own, and share one small contract.

**Status** · Feasibility stage. No release yet. Veinlet is a working name.

Veinlet builds on [blood-web](https://github.com/anomalyco/blood-web), the Blood team's own experimental web framework, pinned to one commit. Nothing from it is copied or rewritten here. [Blood Boot](https://github.com/karademirmustafa/blood-boot) explores the backend side of the same idea. Neither project needs the other.

## Rendering modes

| Mode | Status |
|---|---|
| Server rendering (SSR), also streamed | In blood-web. The example renders its form this way. |
| Browser rendering (CSR) | In blood-web, as WebAssembly islands. The example loads its list this way. |
| Static generation (SSG) | In blood-web's site builder. No example here yet. |
| Incremental regeneration (ISR) | Missing in blood-web. Planned here next. |

## The example

An address list in `examples/addresses`:

| Package | Holds | Depends on |
|---|---|---|
| `contract` | Path, types, errors and the validation rule | Nothing |
| `api` | An ordinary `http.App` and the SQL | `contract` |
| `page` | The form, the list and the server that delivers them | `contract`, blood-web |

The browser calls the API directly, so the page's server never waits for it and keeps running when the API is down. Another repository can use the contract alone, as a Git dependency on `examples/addresses/contract` at a fixed commit.

## Run it

You need Git, Python 3.9 or newer and `wasm-ld`: `sudo apt install clang lld` on Ubuntu, `brew install llvm lld` on macOS. From the repository root:

```sh
python3 tools/toolchain.py install .blood-toolchain
python3 tools/dev.py .blood-toolchain/blood
```

Open <http://localhost:8080>. After each save, `dev.py` tests, rebuilds and restarts only the service that changed, or both for a change in `contract`. If a test or a build fails, it prints the error and the last good version keeps running. Reload the page to see a change.

On a 4-core Linux container, the changed service answered again about 2 s after a page or API change and 5 s after a contract change, tests included.

## Deploy it

Each service is one image:

```sh
docker build --target api -t address-api .
docker build --target page -t address-page .
docker run -p 8081:8080 -e WEB_ORIGIN=http://localhost:8080 -v addresses:/app/data address-api
docker run -p 8080:8080 -e API_URL=http://localhost:8081 address-page
```

| Variable | Service | Meaning |
|---|---|---|
| `PORT` | Both | Port to listen on. 8080 in an image. Without one, the page uses 8080 and the API 8081. |
| `API_URL` | Page | Origin of the API as the browser sees it |
| `WEB_ORIGIN` | API | The only website whose pages may use the API from a browser |
| `DATABASE_PATH` | API | SQLite file |

Both answer `GET /healthz` and stop cleanly on SIGTERM. The page keeps no state, so it can run in any number of copies. The example API can not yet: SQLite is a single file. A shared database such as PostgreSQL has to replace it first.

## Change it

Paths are relative to `examples/addresses`.

| To change | Edit | The compiler or a test then points at |
|---|---|---|
| A rule or an error | `contract/contract.blood` | Every `match` that misses the new error |
| A field | `contract/contract.blood` | The API and the page code that builds it |
| What is stored | `api/store.blood` | `api/server.blood` |
| What is shown | `page/page.blood` | The tests in the same file |

Old and new versions run side by side during a deployment. Only add optional fields and new errors to version 1 of the contract, and deploy the API first. An older page ignores a new field and shows a general message for an error it does not know. Both cases have a test. Anything else needs a version 2 path.

## Check it

```sh
python3 tools/verify.py .blood-toolchain/blood
python3 tools/test_dev.py .blood-toolchain/blood
```

`verify.py` runs the tests, builds both services and sends real requests. It starts the page without the API and the API without the page. `test_dev.py` checks `dev.py` in the same way. Neither drives a browser or measures speed.

## Known gaps

- The start-up code is the same in both services: port, address, health check and clean stop.
- During a page update, a browser can get the HTML of one version and the WebAssembly of the other. File names that contain a hash would prevent that.
- The page needs its own line to let the browser call another origin. blood-web assumes one server for both.

## Contribute

Read the [contribution guide](CONTRIBUTING.md). Coding agents start with [AGENTS.md](AGENTS.md). Veinlet is licensed under the [Apache License 2.0](LICENSE).
