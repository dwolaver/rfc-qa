# The probe: tests/fake_anthropic.py as a service of its own, for measuring how a deployed rfc-qa meets
# a slow or failing provider, as docs/cloud-run.md describes. It holds no key, index or RFC text, and
# makes no call. Build it from the repository's root:
#
#   docker build --platform linux/amd64 --build-context fake=tests --tag rfc-qa-probe docker/probe
#
# Its base is the image's Python, pinned by the same digest, which tests/test_fake_anthropic.py checks.
FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e

COPY --from=fake --chmod=0444 fake_anthropic.py /fake_anthropic.py

USER 10001:10001
# Cloud Run gives the port in $PORT. Elsewhere the probe listens on 8080.
EXPOSE 8080
ENTRYPOINT ["python3", "/fake_anthropic.py"]
