"""Application-raised AssertionError is incomplete, not a behavior mismatch."""


def application(environ, start_response):
    raise AssertionError("application setup assertion")
