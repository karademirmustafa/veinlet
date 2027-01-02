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


def location(prefix, headers):
    # A missing file must not be kept, so only the security headers go with an error.
    lines = [f"        add_header {name} \"{value}\"{'' if name == 'Cache-Control' else ' always'};" for name, value in headers]
    return "\n".join([f"    location {prefix} {{", *lines, "    }"])


print("server {\n    listen 8080;\n    root /usr/share/nginx/html;\n    server_tokens off;\n    absolute_redirect off;\n    error_page 404 /404.html;\n    gzip on;")
print("    gzip_types text/css text/javascript application/javascript application/json application/wasm image/svg+xml;")
# The hosts above ask for a page each time without being told.
print(location("/", [*everywhere, ("Cache-Control", "no-cache")]))
for path, headers in rules.items():
    if not path.endswith("/*") or "*" in path[:-1]:
        sys.exit(f"nginx.py does not know this kind of path: {path}")
    print(location(path[:-1], [*everywhere, *headers]))
print("}")
