# One image per service. Run from the repository root:
#   docker build --target api -t address-api .
#   docker build --target page -t address-page .
#   docker build --target site -t address-site .
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS toolchain
RUN apt-get update && apt-get install -y --no-install-recommends brotli ca-certificates clang curl git lld python3
WORKDIR /src
COPY tools/toolchain.py tools/toolchain.json tools/
RUN python3 tools/toolchain.py install /opt/blood
ENV PATH=/opt/blood:$PATH
# The image may run on another CPU than the one that built it.
ENV BLOOD_CPU=generic

# Without the sources, so that only a change to a manifest downloads packages again.
FROM toolchain AS packages
COPY workspace.blood package.lock ./
COPY veinlet/package.blood veinlet/
COPY forms/package.blood forms/
COPY examples/booking/package.blood examples/booking/
COPY examples/static/package.blood examples/static/
COPY examples/addresses/contract/package.blood examples/addresses/contract/
COPY examples/addresses/api/package.blood examples/addresses/api/
COPY examples/addresses/page/package.blood examples/addresses/page/
COPY examples/addresses/server/package.blood examples/addresses/server/
# Blood refuses a workspace with an empty package, and each build below copies only what it needs.
RUN blood pkg fetch && find . -name package.blood -execdir touch empty.blood ';'
COPY examples/addresses/contract examples/addresses/contract

FROM packages AS build-api
COPY examples/addresses/api examples/addresses/api
RUN mkdir -p /out/data && blood build address_api.main -o /out/server

FROM packages AS build-island
COPY examples/addresses/page examples/addresses/page
# `generic` is about the server. It would make this file 43% larger.
RUN env -u BLOOD_CPU blood build address_page.bw_call -o /out/page.wasm \
      --emit cdylib --target wasm32-unknown-unknown --opt z --lto full \
    && brotli /out/page.wasm

FROM packages AS build-page
COPY veinlet veinlet
COPY examples/addresses/page examples/addresses/page
COPY examples/addresses/server examples/addresses/server
RUN mkdir /store && blood build address_server.main -o /out/server

FROM packages AS build-site
COPY examples/static examples/static
RUN blood run static_site.main && python3 examples/static/nginx.py target/site/_headers > /nginx.conf \
    && rm target/site/_headers target/site/.bw-manifest

FROM nginxinc/nginx-unprivileged:1.30-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03 AS site
COPY --from=build-site /nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build-site /src/target/site /usr/share/nginx/html

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd AS service
WORKDIR /app
ENV PORT=8080
EXPOSE 8080
CMD ["./server", "--public"]

FROM service AS api
COPY --from=build-api --chown=nonroot /out /app
ENV DATABASE_PATH=/app/data/addresses.db
VOLUME /app/data

FROM service AS page
COPY --from=build-page /out /app
COPY --from=build-page --chown=nonroot /store /app/store
COPY --from=build-island /out /app/target
COPY examples/addresses/server/hills.jpg examples/addresses/server/figtree.woff2 examples/addresses/server/figtree-license.txt /app/files/
ENV FILES=/app/files
