"""The lab runner: an internal service that owns lab workspaces and runs learner code.

It is the only component that executes commands, so it runs in its own container,
separate from the app and its database. The app talks to it over HTTP/WebSocket.
"""
