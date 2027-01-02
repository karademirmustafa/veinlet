import type { Address } from "../shared/List";

export const api = process.env.API_URL!;
export async function load(): Promise<Address[]> {
  return (await fetch(`${api}/v1/addresses`)).json();
}
