# Forms

Write a type, and the package `forms` binds a form to it. The rules are on the fields of the type and run in the browser and on the server. A page that does not use the package downloads nothing of it.

[`examples/booking`](../examples/booking) is the whole example: a form with texts, a date, a number, choices and repeated rows, and a server that answers it.

## Declare the type

```blood
@derive(std.Json, rules.Rules)
struct Booking {
    @rules.Rules(min: 1, max: 40)
    title: str
    @rules.Rules(format: .Date)
    day: str
    @rules.Rules(min: 1, max: 12)
    tables: u32
    notes: Option<str>
    guests: Vec<Guest>
}
```

[blood-rules](https://github.com/karademirmustafa/blood-rules) lists the rules. It is a package of its own without a dependency, so the API can use the same type, whether it is built with Blood Boot or not. For an API in another language, write the type by hand from its documentation.

## Draw it

```blood
struct State { form: forms.Form<Booking> }

s.form.draw(mut v, "/", { move e => .Form(e) }) { f, v =>
    f.text(mut v, "title", "Title", forms.Options { hint: "Shown at the door" })
    f.text(mut v, "day", "Day")
    f.text(mut v, "tables", "Tables")
    f.rows(mut v, "guests", "Guests") { at, n, v => f.text(mut v, "$at/name", "Name of guest $n") }
    v.submit("Book")
}
```

| Control | For | KB with gzip |
|---|---|---|
| `text` | Text, email, address of a page, date or number. The type decides which keyboard or picker appears. | In the package |
| `area` | Text of several lines | In the package |
| `tick` | `bool` | About 0 |
| `choice` | An enum, as a list that opens | 1.6 |
| `radios` | An enum, all choices visible | 1.6 |
| `ticks` | `Vec` of an enum | 3.2 |
| `rows` | `Vec` of a type or of texts, with buttons to add and remove | 2.9 |

The last column is what the control adds to a form with two texts. That form is 152 KB, 64 KB with gzip. Written by hand with blood-web, with one message for both fields, it is 119 KB and 50 KB. Measured on 2027-01-02 with Blood 0.0.30 and the build options of `verify.py`.

Each control has its label, and its hint and problem are read out with it. After a refused form, the first wrong field gets the focus. A new row gets it too, and after a removed one it goes to the button that adds rows.

## Receive it

In the browser, `receive` returns the typed value once the form follows the rules:

```blood
.Form(event) => if s.form.receive(move event, mut c) is .Some(booking) { .. }
```

On the server, `accept` does the same with the body of the request, for a browser that sends the form itself because the WebAssembly does not run. On `.None`, show the page again with `f.keep()` in the island's `Props`: everything typed is still there, with the problems under the fields. Answer 422 if `f.is_wrong()`, and 200 if the visitor only added or removed a row.

The API has to check the value again with `rules.check`, because anyone can send something else.

## Show what the API refuses

`refuse_all` takes the body of an answer as [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) describes it, and puts each problem under its field:

```json
{"title": "Unprocessable Content", "status": 422, "errors": [{"detail": "is already taken", "pointer": "#/title"}]}
```

It returns false for any other body. Then read the API's own format and call `refuse("title", "is already taken")` for each problem. What belongs to no field appears above the form.

## Other languages

`f.saying(in_turkish)` gives the same controls with your own messages. The function gets the label and the broken rule, which is an enum:

```blood
fn in_turkish(label: str, why: rules.Why) -> str {
    match why { .Missing => "$label boş olamaz.", _ => "$label geçersiz." }
}
```

## Size next to React

The same two fields with the same rules, bundled with esbuild 0.28.2 for production on 2027-01-02, gzip:

| | Without a form library | With it | It adds |
|---|---|---|---|
| React 19.3.1, React Hook Form 7.95.0 and Zod 4.6.7 | 69 KB | 180 KB, or 173 KB with `zod/mini` | 104 to 111 KB |
| blood-web and `forms` | 50 KB | 64 KB | 14 KB |

The React form was not run, only bundled. Both have labels and a message under each field. Of the two, only `forms` also draws the page again with everything typed when the browser sends the form itself.

## Limits

- No control for files yet. [Receive a file](../README.md#receive-a-file) shows how the example does it.
- A rule that compares fields runs when the form is sent and while a visitor corrects it, not before.
- A message appears under the control of its field, so draw every field that can be wrong. Messages about a row or the whole form appear above the form.
- At most 5,000 texts and 1,000 rows, so that nobody can keep the server busy with one form.
- The style is yours. The classes are `field`, `row`, `hint` and `problem`, and a wrong control has `aria-invalid="true"`.
