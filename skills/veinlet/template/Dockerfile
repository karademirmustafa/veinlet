# docker build -t my-site .
# docker run -p 8080:8080 -e API_URL=https://api.example.com my-site
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS build
RUN apt-get update && apt-get install -y --no-install-recommends brotli ca-certificates clang curl git lld
RUN case $(uname -m) in \
      x86_64) cpu=x86_64 sum=634709a5df3dcea0b6922ad6d48c426cfe92987f1457c4a13e678ab4915cf1ab ;; \
      aarch64) cpu=arm64 sum=db755c912a1de54152ba1cb7bebcc0cf7266356416df4f29e650df3bae96a387 ;; \
    esac \
    && curl -fsSLo /tmp/blood.tar.gz https://github.com/anomalyco/blood/releases/download/v0.0.30/blood-0.0.30-linux-$cpu.tar.gz \
    && echo "$sum /tmp/blood.tar.gz" | sha256sum -c \
    && mkdir /opt/blood && tar -xzf /tmp/blood.tar.gz -C /opt/blood && rm /tmp/blood.tar.gz
ENV PATH=/opt/blood:$PATH
WORKDIR /src
COPY . .
# The image may run on another CPU than the one that built it. For WebAssembly, `generic` only makes the file larger.
RUN --mount=type=cache,target=/root/.cache/blood \
    BLOOD_CPU=generic blood build site.main -o /out/server \
    && blood build site.bw_call -o /out/target/page.wasm --emit cdylib --target wasm32-unknown-unknown --opt z --lto full \
    && brotli /out/target/page.wasm

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
WORKDIR /app
COPY --from=build /out /app
# The license texts of the code inside the server. Blood and blood-web share the first one.
COPY --from=build /opt/blood/LICENSE /opt/blood/THIRD-PARTY-NOTICES.md /opt/blood/UNICODE-LICENSE.txt /src/licenses/veinlet.txt /app/licenses/
ENV PORT=8080
EXPOSE 8080
CMD ["./server", "--public"]
