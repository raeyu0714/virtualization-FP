FROM rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc g++ cmake ninja-build ccache git python3 ca-certificates \
    libxxhash-dev libzstd-dev doctest-dev elfutils && rm -rf /var/lib/apt/lists/*
WORKDIR /opt
