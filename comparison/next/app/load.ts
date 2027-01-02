import type { Address } from "../shared/List";

export async function load(): Promise<Address[]> {
  return (await fetch(`${process.env.API_URL}/v1/addresses`)).json();
}
