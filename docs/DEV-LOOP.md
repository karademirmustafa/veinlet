# The development loop compared

How long does it take from saving a file until the open page shows the change and its form reacts? The same edit, the text on the button of the address form, in Veinlet's example and in two established frameworks.

Result on 2027-01-02 on a 4-core Linux x86_64 container with Chrome 159, median of 10 saves and their range, from the slower of two series each:

| | Ready after | Checked | Typed text stays |
|---|---|---|---|
| Vite 8.4.6 with React | 0.03 s (0.02 to 0.05) | Syntax only | Yes |
| Next.js 16.5.3 | 0.02 s (0.02 to 0.03) | Syntax only | Yes |
| Veinlet, Blood 0.0.30 | 0.75 s (0.73 to 0.82) | Types by then. The tests of the contract, the page and the `veinlet` package end about 0.3 s later. | Yes |

Vite and Next.js are about 25 to 40 times faster, and it feels immediate. They send the changed module to the browser and replace it there, without checking types or running tests. Checking the types alone takes another 0.4 s in the Vite project (`npx tsc --noEmit -p tsconfig.app.json`, TypeScript 7.1) and 1.4 s in the Next.js project (`npx tsc --noEmit`, TypeScript 5.9), when someone or something runs it. The first time takes 0.5 s longer.

`veinlet dev` shows a page as soon as it is built, and shows on the page when a build or a test fails. An agent waits for the line `tested and running` instead. For trying out colors and distances by eye, it is still slow. Most of the time goes to the builds: `veinlet dev` has the new page running 0.6 s after it sees the change. The start of the page service takes only 6 ms, because `veinlet dev` sets `VEINLET_DEV` and `veinlet.Asset` then does not compress the large WebAssembly file of a development build. With compression the start took 0.22 s, and the page was ready after 0.91 s (0.88 to 1.04) in the same hour. The times in this section are from the Python script that `veinlet dev` replaced. On a slower day of the same kind of machine, the script needed 0.95 s and `veinlet dev` 1.02 s (medians of 10 saves).

A small project shows a change sooner. In a new project, the server had a changed button 0.43 s after the save, without the time of the browser (median of 10 saves, 0.41 to 0.78 s).

## Repeat it

`tools/save_time.py` works with any development server whose page has a form with two text fields and a button. It needs Chrome. It opens the page, types into the form, and then changes the button's text in the file ten times. Veinlet reloads the page, so the last argument makes it wait until the form reacts. The other two replace the form while it runs:

```sh
target/veinlet dev   # in another terminal, built as in the README
python3 tools/save_time.py http://localhost:8080 examples/addresses/page/page.blood "Add address" "[data-bw-hydrated]"
```

For the other two, with Node.js 22, in an empty directory:

```sh
npx create-vite@9.4.2 vite-app --template react-ts --no-interactive
npx create-next-app@16.5.3 next-app --ts --app --no-tailwind --no-eslint --no-src-dir --import-alias "@/*" --use-npm --yes
(cd vite-app && npm install && npm install vite@8.4.6)
```

Save the form below as `vite-app/src/AddressForm.tsx` and `next-app/app/AddressForm.tsx`. Replace `vite-app/src/App.tsx` and `next-app/app/page.tsx` with this line:

```ts
export { default } from "./AddressForm";
```

Start them with `npx vite --port 5173` and `npx next dev -p 3100`, and run `save_time.py` with the address and the file of each. The list does not need to load for this.

```tsx
"use client";
import { type FormEvent, useEffect, useState } from "react";

type Address = { id: number; street: string; city: string };
const API = "http://localhost:8081/v1/addresses";

export default function AddressForm() {
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [street, setStreet] = useState("");
  const [city, setCity] = useState("");
  const [error, setError] = useState("");

  const load = () =>
    fetch(API)
      .then((r) => r.json())
      .then(setAddresses)
      .catch(() => setError("The list did not load."));
  useEffect(() => {
    load();
  }, []);

  async function save(event: FormEvent) {
    event.preventDefault();
    const reply = await fetch(API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ street, city }),
    });
    if (!reply.ok) return setError("That did not save.");
    setError("");
    load();
  }

  return (
    <main>
      <h1>Addresses</h1>
      <form onSubmit={save}>
        <label>Street <input value={street} onChange={(e) => setStreet(e.target.value)} /></label>
        <label>City <input value={city} onChange={(e) => setCity(e.target.value)} /></label>
        <button>Add address</button>
      </form>
      {error && <p role="alert">{error}</p>}
      <ul>{addresses.map((a) => <li key={a.id}>{a.street}, {a.city}</li>)}</ul>
    </main>
  );
}
```

The pages are not equal in everything. Veinlet's form also explains each rejected field and works with a screen reader, and its example has a contract shared with the API.
