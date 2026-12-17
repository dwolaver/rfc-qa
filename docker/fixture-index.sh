#!/bin/sh
# Make an index of the four RFC test fixtures inside the base image, with its own Ollama and weights
# and no network, and the list that lets an image be built with it. Nothing here is copied into an
# image: it's mounted when it runs.
#
#   docker run --rm --network none --user "$(id -u):$(id -g)" \
#     -v "$PWD/tests/ingestion/fixtures:/fixtures:ro" -v "$PWD/docker/fixture-index.sh:/fixture-index.sh:ro" \
#     -v "$OUT:/out" rfc-qa:base sh /fixture-index.sh
#
# It writes $OUT/index.db and $OUT/index.sha256, and the fixtures it was built from as $OUT/rfcs/rfcN.txt
# with their list, $OUT/rfcs.sha256. Build with --build-context index=$OUT, --build-context rfcs=$OUT/rfcs
# and --build-context index-list=$OUT. The fixtures are excerpts, not whole RFCs, so this list is for
# test images only.
set -eu

work=$(mktemp -d)
export HOME="$work/home"
mkdir -p "$HOME" "$work/data/rfcs"

# The fixtures, saved as ingestion saves the RFCs it downloads, so that nothing is downloaded.
cp /fixtures/early.txt "$work/data/rfcs/rfc793.txt"
cp /fixtures/hierarchical.txt "$work/data/rfcs/rfc1122.txt"
cp /fixtures/paginated.txt "$work/data/rfcs/rfc2616.txt"
cp /fixtures/unpaginated.txt "$work/data/rfcs/rfc9110.txt"
cat > "$work/corpus.toml" <<'EOF'
rfcs = [
    { number = 793, family = "tcp", title = "Transmission Control Protocol" },
    { number = 1122, family = "tcp", title = "Requirements for Internet Hosts -- Communication Layers" },
    { number = 2616, family = "http", title = "Hypertext Transfer Protocol -- HTTP/1.1" },
    { number = 9110, family = "http", title = "HTTP Semantics" },
]
EOF

OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NOPRUNE=1 ollama serve > /dev/null 2> "$work/ollama.log" &
ollama_pid=$!
trap 'kill "$ollama_pid" 2> /dev/null || true' EXIT

if ! python3 - <<'EOF'
import time, urllib.request
deadline = time.monotonic() + 60
while True:
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2)
        break
    except OSError:
        if time.monotonic() > deadline:
            raise SystemExit("Ollama didn't start within 60 seconds")
        time.sleep(0.25)
EOF
then
    tail -n 20 "$work/ollama.log" >&2
    exit 1
fi

OLLAMA_BASE_URL=http://127.0.0.1:11434 rfc-ingest --corpus "$work/corpus.toml" --data-dir "$work/data"

cp "$work/data/index.db" /out/index.db
rm -rf /out/rfcs
mkdir /out/rfcs
cp "$work"/data/rfcs/rfc*.txt /out/rfcs/
cd /out
sha256sum index.db > index.sha256
cat index.sha256
(
    echo "# The test fixtures, excerpts of RFCs saved as rfcN.txt: for test images only."
    cd rfcs && sha256sum rfc*.txt
) > rfcs.sha256
cat rfcs.sha256
