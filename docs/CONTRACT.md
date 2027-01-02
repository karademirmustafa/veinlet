# The contract in HTTP and JSON

`examples/addresses/contract` describes the address API in Blood. This page is for a backend in another language. `tools/test_backends.py` sends the same requests to a Blood API and to the Python one, for every line about the API that does not say otherwise.

| Request | Reply |
|---|---|
| `GET /v1/addresses` | 200 and `[{"id":1,"street":"1 Main St","city":"Ankara"}]`, oldest first |
| `POST /v1/addresses` with `{"street":"1 Main St","city":"Ankara"}` | 201 and the saved address with its `id` |
| The same address again | 409 and `"Duplicate"` |
| A field that is empty or only spaces | 422 and `{"Missing":{"field":"street"}}` |
| A field over 80 bytes | 422 and `{"TooLong":{"field":"street","max":80}}` |
| A body that is not such an address | 422. The body is free, because the page never causes this reply. |
| A body that is not declared as `application/json` | 415 |
| A `GET` or `POST` with an `Origin` other than the page's | 403, and nothing is stored |

Only the Blood API stores pictures, and no other backend has to. Without these two, `/pictures/{city}` says that there is none.

| Request | Reply |
|---|---|
| `PUT /v1/pictures/Ankara` with a JPEG, PNG or WebP file of up to 2 MB as the body | 204. 404 for a city without an address, 413 for a larger file, 415 for any other file |
| `GET /v1/pictures/Ankara` | 200 and the file, or 404. The page asks with `HEAD` whether there is one. |

Only the Blood API knows visitors. With `SIGN_IN=on`, `POST /v1/addresses` and `PUT /v1/pictures/{city}` answer 401 without `Authorization: Bearer` and the token of a session. A backend with accounts of its own needs these:

| Request | Reply |
|---|---|
| `POST /v1/session` with `{"name":"ada","password":"..."}` | 201 and `{"token":"...","seconds":43200}`, or 401 |
| `GET /v1/session` with the token | 200 and `{"name":"ada"}`, or 401 when the session is over |
| `DELETE /v1/session` with the token | 204, and the token no longer works |
| `GET /v1/session/addresses` with the token | 200 and the addresses that this visitor added, oldest first, or 401 |

Every reply to the page's origin carries `Access-Control-Allow-Origin` with that origin. `OPTIONS` also allows the method `POST` and the header `Content-Type`.

## What the Blood types leave open

The types, `PATH` and `check` are enough for two Blood programs. For the Python API, we had to look up or try these:

- **Status codes.** The contract does not know HTTP, so it names errors without a status. The page shows an error's reason for any status from 400 to 499, and a general message for the others.
- **The shape of an error.** An error without fields is a JSON string. One with fields is an object with its name as the only key.
- **A lost answer.** The API may have stored an address although its reply never arrived. The page then offers another try, and takes `"Duplicate"` for the same text as success. This needs nothing from the API, because an address exists only once. If someone else had already saved it, the page also says "Saved". For things that may exist twice, such as orders, let the page send a key with each new entry, and let the API answer a known key with what it stored.
- **Length** counts bytes of UTF-8, not characters: 40 times `ş` fits, 41 times does not.
- **Spaces** mean space, tab, line feed, form feed and carriage return. A field with a no-break space counts as filled.
- **Nothing is changed on the way in.** `" a "` is stored with its spaces, and `a` and `A` are two addresses.
- **Order of the checks.** One error is reported, for `street` before `city`.
- **Order of the list.** The page shows it as it comes.
- **Unknown fields** are ignored, on both sides, so that either one can be newer.
- **CORS, 403 and 415** are needed because a browser calls the API from another origin. They are nowhere in the contract.

Two cases have no test and differ today: a field that appears twice and half a surrogate pair. Blood refuses the first and replaces the second with `�`. Python keeps the last value and refuses the second. The page sends neither.
