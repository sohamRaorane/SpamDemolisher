FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG REQUIREMENTS_LOCK_SHA256
COPY requirements.lock /tmp/requirements.lock
RUN pip install --no-deps --require-hashes --only-binary :all: -r /tmp/requirements.lock
LABEL org.specoracle.requirements-lock-sha256="${REQUIREMENTS_LOCK_SHA256}"
