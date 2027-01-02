import { useState } from "react";
import List, { type Address } from "./List";

/** The same form as examples/addresses/page, without its rarer messages. */
export default function Addresses({ api, first }: { api: string; first: Address[] }) {
  const [addresses, setAddresses] = useState(first);
  const [street, setStreet] = useState("");
  const [city, setCity] = useState("");
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!street.trim() || !city.trim()) return setProblem(`Please fill in the ${street.trim() ? "city" : "street"}.`);
    setSaving(true);
    setProblem("");
    try {
      const answer = await fetch(`${api}/v1/addresses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ street, city }),
        signal: AbortSignal.timeout(10_000),
      });
      if (!answer.ok) return setProblem(answer.status === 409 ? "This address is already saved." : "The address could not be saved.");
      setStreet("");
      setCity("");
      const list = await fetch(`${api}/v1/addresses`, { signal: AbortSignal.timeout(10_000) });
      if (list.ok) setAddresses(await list.json());
    } catch {
      setProblem("The server did not answer. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <form onSubmit={save} noValidate>
        <label>Street<input value={street} onChange={(e) => setStreet(e.target.value)} /></label>
        <label>City<input value={city} onChange={(e) => setCity(e.target.value)} /></label>
        <button type="submit" disabled={saving}>Add address</button>
      </form>
      <p role="alert">{problem}</p>
      <List addresses={addresses} />
    </>
  );
}
