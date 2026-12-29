"""Handshake between the SDK and the UI thread that owns the simulator."""

from concurrent.futures import Future, TimeoutError
from queue import Queue
from threading import Event


class Bridge:
    def __init__(self):
        self.requests = Queue()
        self.cancelled = Event()

    def ask(self, event, data):
        reply = Future()
        self.requests.put((event, data, reply))
        while not self.cancelled.is_set():
            try:
                return reply.result(timeout=0.25)
            except TimeoutError:
                if reply.done():
                    raise
        raise InterruptedError("Simulation stopped")
