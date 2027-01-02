# The contract in HTTP and JSON

`examples/addresses/contract` describes the address API in Blood. This page is for a backend in another language. `tools/test_backends.py` checks the Python API against the same requests as the Blood ones.

| Request | Reply |
|---|---|
| `GET /v1/addresses` | 200 and `[{"id":1,"street":"1 Main St","city":"Ankara"}]`, oldest first |
| `POST /v1/addresses` with `{"street":"1 Main St","city":"Ankara"}` | 201 and the saved address with its `id` |
| The same address again | 409 and `"Duplicate"` |
| A field that is empty or only spaces | 422 and `{"Missing":{"field":"street"}}` |
| A field over 80 bytes | 422 and `{"TooLong":{"field":"street","max":80}}` |
| A body that is not such an address | 422. The body is free, because the page never causes this reply. |
| A body that is not declared as `application/json` | 415 |
| Any request with an `Origin` other than the page's | 403, and nothing is stored |

Every reply to the page's origin carries `Access-Control-Allow-Origin` with that origin. `OPTIONS` also allows the method `POST` and the header `Content-Type`.

## What the Blood types leave open

The types, `PATH` and `check` are enough for two Blood programs. For the Python API, we had to look up or try these:

- **Status codes.** The contract does not know HTTP, so it names errors without a status. The page shows an error's reason for any status outside 200 to 299.
- **The shape of an error.** An error without fields is a JSON string. One with fields is an object with its name as the only key.
- **Length** counts bytes of UTF-8, not characters: 40 times `ş` fits, 41 times does not.
- **Spaces** mean space, tab, line feed, form feed and carriage return. A field with a no-break space counts as filled.
- **Nothing is changed on the way in.** `" a "` is stored with its spaces, and `a` and `A` are two addresses.
- **Order of the checks.** One error is reported, for `street` before `city`.
- **Order of the list.** The page shows it as it comes.
- **Unknown fields** are ignored, on both sides, so that either one can be newer.
- **CORS, 403 and 415** are needed because a browser calls the API from another origin. They are nowhere in the contract.

Not tested on purpose, and different today: a field that appears twice and half a surrogate pair. Blood refuses the first and replaces the second with `�`. Python keeps the last value and refuses the second. The page sends neither.
