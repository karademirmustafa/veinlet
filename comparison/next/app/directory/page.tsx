import List from "../../shared/List";
import { load } from "../load";

export const metadata = { title: "Directory", description: "Every saved address." };
export const revalidate = 60;

export default async function Page() {
  return <><h1>Directory</h1><List addresses={await load()} /></>;
}
