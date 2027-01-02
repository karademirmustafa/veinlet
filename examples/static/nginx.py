"""Turn the `_headers` of a built site, which Cloudflare Pages and Netlify read, into the settings of nginx."""
import sys

rules, path = {}, None
for line in open(sys.argv[1]):
    if line.startswith("/"):
        path = line.strip()
        rules[path] = []
    elif line.strip():
        rules[path].append(line.strip().split(": ", 1))
# nginx knows the type of WebAssembly itself.
rules.pop("/*.wasm", None)
everywhere = rules.pop("/*", [])

for path, headers in [("/*", everywhere), *rules.items()]:
    for name, value in headers:
        if set('"$\\') & set(value) or path == "/*" and name.lower() == "cache-control":
            sys.exit(f"nginx.py cannot translate this rule of {path}: {name}: {value}")
for path in rules:
    # The hosts add up all rules that match, nginx takes one location.
    if not path.endswith("/*") or "*" in path[:-1] or any(path != other and path.startswith(other[:-1]) for other in rules):
        sys.exit(f"nginx.py cannot translate the rules of {path}")


def location(prefix, headers):
    # A missing file must not be kept, so only the security headers go with an error.
    lines = [f"        add_header {name} \"{value}\"{'' if name.lower() == 'cache-control' else ' always'};" for name, value in headers]
    return "\n".join([f"    location {prefix} {{", *lines, "    }"])


print("server {\n    listen 8080;\n    root /usr/share/nginx/html;\n    server_tokens off;\n    absolute_redirect off;\n    error_page 404 /404.html;\n    gzip on;\n    gzip_vary on;")
print("    gzip_types text/css text/javascript application/javascript application/json application/wasm image/svg+xml;")
# The hosts above ask for a page each time without being told.
print(location("/", [*everywhere, ("Cache-Control", "no-cache")]))
for path, headers in rules.items():
    print(location(path[:-1], [*everywhere, *headers]))
print("}")
