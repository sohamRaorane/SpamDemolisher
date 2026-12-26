"""Labeled bug: returns a non-2xx response for a healthy application."""


def application(environ, start_response):
    start_response("503 Service Unavailable", [("Content-Type", "text/plain")])
    return [b"ok"]
