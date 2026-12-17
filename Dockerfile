# The reference environment: the toolchain in toolchain.json on Ubuntu 24.04.
#
#   docker build -t markdown-bench .
#   docker run --rm -it -v "$PWD":/bench -w /bench markdown-bench
#
# Rust, Go, Node, Python, Ruby, Maven, and Composer are installed at exact
# versions, each checked against its publisher's digest. GCC, the JDK, PHP,
# the .NET SDK, and Valgrind come from Ubuntu's packages and move with its
# updates; tools/check_env.py reports every difference from toolchain.json.
FROM ubuntu:24.04

ARG RUST_VERSION=1.97.0
ARG RUSTUP_VERSION=1.28.2
ARG RUSTUP_SHA256=20a06e644b0d9bd2fbdbfd52d42540bdde820ea7df86e92e533c073da0cdd43c
ARG GO_VERSION=1.24.7
ARG GO_SHA256=da18191ddb7db8a9339816f3e2b54bdded8047cdc2a5d67059478f8d1595c43f
ARG NODE_VERSION=22.23.5
ARG NODE_SHA256=cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8
ARG UV_VERSION=0.11.32
ARG UV_SHA256=aab924fd522efd06f1c5f3b93a243864fc453132c94b2dc49f1371b528a4b967
ARG PYTHON_VERSION=3.13.18
ARG RUBY_VERSION=3.3.6
ARG RUBY_SHA256=8dc48fffaf270f86f1019053f28e51e4da4cce32a36760a0603a9aee67d7fd8d
ARG MAVEN_VERSION=3.9.11
ARG MAVEN_SHA512=bcfe4fe305c962ace56ac7b5fc7a08b87d5abd8b7e89027ab251069faebee516b0ded8961445d6d91ec1985dfe30f8153268843c89aa392733d1a3ec956c9978
ARG COMPOSER_VERSION=2.8.12
ARG COMPOSER_SHA256=f446ea719708bb85fcbf4ef18def5d0515f1f9b4d703f6d820c9c1656e10a2f2

ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential ca-certificates curl git unzip xz-utils time valgrind shellcheck \
      openjdk-21-jdk-headless dotnet-sdk-8.0 php8.3-cli php8.3-opcache php8.3-mbstring php8.3-xml \
      autoconf bison libssl-dev libyaml-dev zlib1g-dev libffi-dev libgmp-dev libreadline-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /tmp/toolchain

# Rust
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo
RUN curl -fsSLO "https://static.rust-lang.org/rustup/archive/${RUSTUP_VERSION}/x86_64-unknown-linux-gnu/rustup-init" \
    && echo "${RUSTUP_SHA256}  rustup-init" | sha256sum -c - \
    && chmod +x rustup-init \
    && ./rustup-init -y --no-modify-path --profile minimal --default-toolchain "${RUST_VERSION}" \
    && rm rustup-init

# Go
RUN curl -fsSLO "https://go.dev/dl/go${GO_VERSION}.linux-amd64.tar.gz" \
    && echo "${GO_SHA256}  go${GO_VERSION}.linux-amd64.tar.gz" | sha256sum -c - \
    && tar -C /usr/local -xzf "go${GO_VERSION}.linux-amd64.tar.gz" \
    && rm "go${GO_VERSION}.linux-amd64.tar.gz"

# Node
RUN curl -fsSLO "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" \
    && echo "${NODE_SHA256}  node-v${NODE_VERSION}-linux-x64.tar.xz" | sha256sum -c - \
    && mkdir /opt/node && tar -C /opt/node --strip-components 1 -xJf "node-v${NODE_VERSION}-linux-x64.tar.xz" \
    && rm "node-v${NODE_VERSION}-linux-x64.tar.xz"

# Python (the python-build-standalone build, through uv)
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN curl -fsSLO "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" \
    && echo "${UV_SHA256}  uv-x86_64-unknown-linux-gnu.tar.gz" | sha256sum -c - \
    && tar -xzf uv-x86_64-unknown-linux-gnu.tar.gz \
    && ./uv-x86_64-unknown-linux-gnu/uv python install "${PYTHON_VERSION}" \
    && ln -s "$(./uv-x86_64-unknown-linux-gnu/uv python find "${PYTHON_VERSION}")" /usr/local/bin/python3 \
    && rm -r uv-x86_64-unknown-linux-gnu uv-x86_64-unknown-linux-gnu.tar.gz

# Ruby (from source, default flags, no YJIT)
RUN curl -fsSLO "https://cache.ruby-lang.org/pub/ruby/${RUBY_VERSION%.*}/ruby-${RUBY_VERSION}.tar.gz" \
    && echo "${RUBY_SHA256}  ruby-${RUBY_VERSION}.tar.gz" | sha256sum -c - \
    && tar -xzf "ruby-${RUBY_VERSION}.tar.gz" \
    && cd "ruby-${RUBY_VERSION}" \
    && ./configure --prefix=/opt/ruby --enable-shared --disable-install-doc --disable-yjit \
    && make -j"$(nproc)" && make install \
    && cd .. && rm -r "ruby-${RUBY_VERSION}" "ruby-${RUBY_VERSION}.tar.gz"

# Maven and Composer
RUN curl -fsSLO "https://archive.apache.org/dist/maven/maven-3/${MAVEN_VERSION}/binaries/apache-maven-${MAVEN_VERSION}-bin.tar.gz" \
    && echo "${MAVEN_SHA512}  apache-maven-${MAVEN_VERSION}-bin.tar.gz" | sha512sum -c - \
    && mkdir /opt/maven && tar -C /opt/maven --strip-components 1 -xzf "apache-maven-${MAVEN_VERSION}-bin.tar.gz" \
    && rm "apache-maven-${MAVEN_VERSION}-bin.tar.gz" \
    && curl -fsSL -o /usr/local/bin/composer "https://getcomposer.org/download/${COMPOSER_VERSION}/composer.phar" \
    && echo "${COMPOSER_SHA256}  /usr/local/bin/composer" | sha256sum -c - \
    && chmod +x /usr/local/bin/composer

ENV PATH=/opt/cargo/bin:/usr/local/go/bin:/opt/node/bin:/opt/ruby/bin:/opt/maven/bin:$PATH
WORKDIR /bench
CMD ["bash"]
