# The browser for the image's browser test, in tests/test_image.py. It's built by that test, run
# on the test's internal network with no internet, and never pushed.
#
# Microsoft's Playwright image brings Chromium and the libraries it needs, but not the playwright
# package that drives it, so this adds the package from a lock file checked by hash. The tag's
# version, the version in requirements.in and the lock file move together: docs/docker.md says how.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble@sha256:3bf4f79ee1a783259b966e0b6f5ec2275c50090afdcb08b12bb4cc03d53396d0

COPY requirements.txt /tmp/browser-requirements.txt
RUN python3 -m pip install --no-cache-dir --no-deps --require-hashes \
        --root-user-action ignore -r /tmp/browser-requirements.txt \
    && rm /tmp/browser-requirements.txt

USER pwuser
