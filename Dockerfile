# rfc-qa in one private linux/amd64 image: the page, the API, the index, and Ollama for the CPU with
# embeddinggemma's weights. See docs/docker.md to build and run it.
#
# Every download is pinned: the base images by digest, Ollama's archive and the weights by SHA-256.
# The Python and npm packages are installed at their locks' exact versions.
#
# Build it with --platform linux/amd64 on any machine: Ollama's archive is for linux/amd64, and the
# base stage fails for any other platform, rather than label x86-64 binaries as another one. The page
# is built on the machine's own platform, since its output runs anywhere.
#
#   base    the package, Ollama and the weights. CI makes a fixture index in it.
#   (last)  base plus the page, the checked index and its RFCs, the list of the places served, the
#           supervisor and the licences.
#
# The index comes from a named build context, --build-context index=DIR holding index.db, and must be
# listed in docker/index.sha256, or in the list another --build-context index-list=DIR gives. The RFCs
# it was built from come from --build-context rfcs=DIR, holding rfcN.txt for each, and must be listed
# in docker/rfcs.sha256, or in that other context's rfcs.sha256.

# --- Ollama: its binary and CPU libraries, without the GPU folders ----------------------------------

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS ollama

ADD --checksum=sha256:f8adcb7e08d272283a4bd3abc18cf581afe37e64b2aee04fda4f407f215485ba \
    https://github.com/ollama/ollama/releases/download/v0.40.12/ollama-linux-amd64.tar.zst \
    /tmp/ollama.tar.zst

# Keeps bin/ollama and the top level of lib/ollama, with every CPU variant and licence file. The
# folders under lib/ollama hold only the CUDA and Vulkan libraries. GCC's libgomp, which the archive
# holds without its GPL licence, is left out, and the build fails if a kept file needs it.
RUN python3 - <<'EOF'
import tarfile
from pathlib import Path

def kept(member: tarfile.TarInfo) -> bool:
    name = member.name.removeprefix("./")
    if name == "bin/ollama":
        return True
    folder, _, rest = name.partition("lib/ollama/")
    if rest.startswith("libgomp"):
        return False
    return folder == "" and bool(rest) and "/" not in rest and not member.isdir()

with tarfile.open("/tmp/ollama.tar.zst", "r:zst") as archive:
    members = [m for m in archive.getmembers() if kept(m)]
    archive.extractall("/opt/ollama", members=members, filter="data")
files = [p for p in Path("/opt/ollama").rglob("*") if p.is_file()]
if needing := sorted(str(p) for p in files if b"libgomp" in p.read_bytes()):
    raise SystemExit(f"These files need libgomp, which the image leaves out: {needing}")
print("\n".join(sorted(m.name for m in members)))
EOF
RUN test -x /opt/ollama/bin/ollama && ! find /opt/ollama -iname '*cuda*' -o -iname '*vulkan*' | grep .

# --- The weights, by hash, laid out as Ollama's store ----------------------------------------------

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS weights

# The four files the manifest names: the model, its licence, its parameters and its configuration.
ADD --checksum=sha256:0800cbac9c2064dde519420e75e512a83cb360de3ad5df176185dc69652fc515 \
    https://registry.ollama.ai/v2/library/embeddinggemma/blobs/sha256:0800cbac9c2064dde519420e75e512a83cb360de3ad5df176185dc69652fc515 \
    /download/sha256-0800cbac9c2064dde519420e75e512a83cb360de3ad5df176185dc69652fc515
ADD --checksum=sha256:1adbfec9dcf025cbf301c072f3847527468dcfa399da7491ee4a1c9e9f1b33e9 \
    https://registry.ollama.ai/v2/library/embeddinggemma/blobs/sha256:1adbfec9dcf025cbf301c072f3847527468dcfa399da7491ee4a1c9e9f1b33e9 \
    /download/sha256-1adbfec9dcf025cbf301c072f3847527468dcfa399da7491ee4a1c9e9f1b33e9
ADD --checksum=sha256:45dc10444b87e50e9c97d26ca2449f4c810ba1fc48d3d25e98d8917e0c39dad5 \
    https://registry.ollama.ai/v2/library/embeddinggemma/blobs/sha256:45dc10444b87e50e9c97d26ca2449f4c810ba1fc48d3d25e98d8917e0c39dad5 \
    /download/sha256-45dc10444b87e50e9c97d26ca2449f4c810ba1fc48d3d25e98d8917e0c39dad5
ADD --checksum=sha256:3901c6a1d7c2a4b1a1d4acb6423a3ad6eef227810e6f4acb267a90da75fc40cc \
    https://registry.ollama.ai/v2/library/embeddinggemma/blobs/sha256:3901c6a1d7c2a4b1a1d4acb6423a3ad6eef227810e6f4acb267a90da75fc40cc \
    /download/sha256-3901c6a1d7c2a4b1a1d4acb6423a3ad6eef227810e6f4acb267a90da75fc40cc

# The manifest is committed, since the registry won't serve it by digest. Its SHA-256 is the digest the
# index records, so a changed manifest fails here.
COPY docker/embeddinggemma-manifest.json \
    /download/sha256-85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1
RUN echo "85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1  /download/sha256-85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1" \
    | sha256sum --check --strict

# The least store that worked: the blobs read-only, an empty manifests/, which Ollama fails trying to
# create if it's absent, and the tag's manifest linked to its blob. Files are added flat and copied
# into place, because ADD --chmod would also set the mode of the folders it creates.
RUN mkdir -p /store/blobs /store/manifests /store/manifests-v2/ollama.com/library/embeddinggemma \
    && install -m 444 /download/sha256-* /store/blobs/ \
    && ln -s ../../../../blobs/sha256-85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1 \
        /store/manifests-v2/ollama.com/library/embeddinggemma/latest \
    && chmod -R a+rX,go-w /store

# --- The package's wheel, built with setuptools at an exact version ---------------------------------

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS wheel

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore
RUN pip install --no-cache-dir setuptools==84.2.1
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps --no-build-isolation -w /dist .

# --- base: the package, Ollama and the weights ------------------------------------------------------

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS base

ARG TARGETOS
ARG TARGETARCH
RUN if [ "$TARGETOS/$TARGETARCH" != linux/amd64 ]; then \
        echo "This image is linux/amd64 only: build it with --platform linux/amd64." >&2; exit 1; \
    fi

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    OLLAMA_MODELS=/usr/local/share/ollama/models

# The lock's exact versions, then the package alone, then a check that they fit together.
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
RUN --mount=type=bind,from=wheel,source=/dist,target=/dist \
    pip install --no-cache-dir --no-deps /dist/*.whl && pip check

COPY --from=ollama /opt/ollama/ /usr/local/
COPY --from=weights /store/ /usr/local/share/ollama/models/

# --- The page, built at the lock's versions ---------------------------------------------------------

FROM --platform=$BUILDPLATFORM node:26-slim@sha256:d1bc497dd8ceb2b022365a924f667bca16d1cfe64079911ede70f426a8346818 AS page

WORKDIR /web
COPY web/package.json web/package-lock.json web/.npmrc web/.nvmrc ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/src ./src
RUN npm run build && test -s dist/index.html && test -s dist/licenses.txt

# --- The index and its RFCs, from outside the build context, and the lists they must be in ----------

# Empty unless --build-context index=DIR replaces it, so that a build given no index fails its check.
FROM scratch AS index

# Empty unless --build-context rfcs=DIR replaces it, so that a build given no RFCs fails its check.
FROM scratch AS rfcs

# The committed lists, unless --build-context index-list=DIR gives others, holding index.sha256 and
# rfcs.sha256.
FROM scratch AS index-list
COPY docker/index.sha256 docker/rfcs.sha256 /

# The index must be listed and embedded with these weights: the digest is the manifest's SHA-256,
# checked above. Its RFCs must be listed and be exactly the RFCs it holds, so that each RFC's notices
# and authors ship with its text. All are made readable to the image's user, who doesn't own them.
FROM base AS checked-index
RUN --mount=type=bind,from=index,target=/index \
    --mount=type=bind,from=rfcs,target=/rfcs \
    --mount=type=bind,from=index-list,target=/index-list \
    --mount=type=bind,source=scripts/check_image_index.py,target=/tmp/check_image_index.py \
    python3 /tmp/check_image_index.py /index/index.db /index-list/index.sha256 \
        85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1 \
        /rfcs /index-list/rfcs.sha256 \
    && install -D -m 444 /index/index.db /checked/index.db \
    && install -d -m 755 /checked/rfcs && install -m 444 /rfcs/rfc*.txt /checked/rfcs/

# --- The licences and notices, the Rust standard library's expanded ----------------------------------

FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS licences

COPY docker/licenses/ /licences/
RUN python3 - <<'EOF'
import gzip
from pathlib import Path

for packed in sorted(Path("/licences").rglob("*.gz")):
    packed.with_suffix("").write_bytes(gzip.decompress(packed.read_bytes()))
    packed.unlink()
EOF
RUN chmod -R a+rX,go-w /licences

# --- The image: base plus the page, the index and its RFCs, the list, the supervisor and the licences -

FROM base

COPY --from=page /web/dist/ /srv/rfc-qa/web/
COPY --from=checked-index /checked/index.db /srv/rfc-qa/data/index.db
COPY --from=checked-index /checked/rfcs/ /usr/share/doc/rfc-qa/rfcs/
COPY --chmod=444 docker/rfcs/README.md /usr/share/doc/rfc-qa/rfcs/README.md
# The list of the places served, and its note, which RFC_QA_PUBLIC=1 has the server read. The folder is
# made first, since COPY --chmod would give a folder it creates the files' mode, which can't be entered.
# The files are named, so that the build fails without the list.
RUN mkdir -m 755 /srv/rfc-qa/countries
COPY --chmod=444 docker/countries/served-ranges.txt.gz docker/countries/README.md /srv/rfc-qa/countries/
COPY scripts/container_entrypoint.py /usr/local/lib/rfc-qa/container_entrypoint.py
COPY --from=licences /licences/ /usr/share/licenses/rfc-qa/

# Everything above is root's and read-only to the user that runs both processes. Ollama writes only
# its key, under the user's home.
RUN useradd --system --user-group --uid 10001 --create-home --home-dir /home/rfc --shell /usr/sbin/nologin rfc
USER 10001:10001
WORKDIR /home/rfc

EXPOSE 8000
ENTRYPOINT ["python3", "/usr/local/lib/rfc-qa/container_entrypoint.py"]
