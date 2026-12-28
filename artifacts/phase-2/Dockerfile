FROM python:3.12.3-slim@sha256:fd3817f3a855f6c2ada16ac9468e5ee93e361005bd226fd5a5ee1a504e038c84
WORKDIR /opt/httpx-test
ARG REQUIREMENTS_LOCK_SHA256=307b46f9ada7b203088146ae03131dcde98db763d6bae15329eccbf9b9acb539
COPY httpx-test-requirements.lock /tmp/httpx-test-requirements.lock
RUN printf '%s  %s\n' "$REQUIREMENTS_LOCK_SHA256" /tmp/httpx-test-requirements.lock | sha256sum --check - \
    && python -m pip install --no-cache-dir --require-hashes -r /tmp/httpx-test-requirements.lock
LABEL org.specoracle.requirements-lock-sha256="${REQUIREMENTS_LOCK_SHA256}"


