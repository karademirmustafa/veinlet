import "../shared/style.css";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body><nav><a href="/">Form</a><a href="/directory">Directory</a></nav><main>{children}</main></body></html>;
}
