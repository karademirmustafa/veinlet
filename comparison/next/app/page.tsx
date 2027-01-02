import Form from "./Form";
import { load } from "./load";

export const metadata = { title: "Addresses", description: "Save an address and see all of them." };
export const dynamic = "force-dynamic";

export default async function Page() {
  return <><h1>Addresses</h1><Form api={process.env.API_URL!} first={await load()} /></>;
}
