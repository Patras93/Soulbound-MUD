# -*- coding: utf-8 -*-
"""Measure actual GC pause durations; never change GC policy or call collect."""
import gc
from contextlib import contextmanager
from time import perf_counter


class GCProbe:
    def __init__(self, clock=perf_counter):
        self.clock = clock
        self.starts = [None, None, None]
        self.seconds = [0.0, 0.0, 0.0]

    def callback(self, phase, info):
        generation = info.get('generation')
        if generation not in (0, 1, 2):
            return
        if phase == 'start':
            self.starts[generation] = self.clock()
        elif phase == 'stop':
            start = self.starts[generation]
            self.starts[generation] = None
            if start is not None:
                self.seconds[generation] += max(0.0, self.clock() - start)

    def take(self):
        result = tuple(self.seconds)
        self.seconds[:] = (0.0, 0.0, 0.0)
        return result


@contextmanager
def gc_latency_probe():
    probe = GCProbe()
    callback = probe.callback
    gc.callbacks.append(callback)
    try:
        yield probe
    finally:
        gc.callbacks.remove(callback)
