export type Address = { id: number; street: string; city: string };

export default function List({ addresses }: { addresses: Address[] }) {
  return <ul>{addresses.map((a) => <li key={a.id}>{a.street}, {a.city}</li>)}</ul>;
}
