import math
import random
from time import perf_counter
import tracemalloc

from .experiment import workload, measure, variation, observations


def benchmark(size, rounds):
    if not 1 <= size <= 100000 or not 1 <= rounds <= 30:
        raise ValueError("size and rounds outside limits")
    case = workload(size)
    durations = []
    tracemalloc.start()
    try:
        for _ in range(rounds):
            start = perf_counter()
            result = measure(case)
            durations.append(perf_counter() - start)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    rank = math.ceil(0.95 * rounds) - 1
    return {
        "items": size,
        "rounds": rounds,
        "items_per_second": round(size * rounds / sum(durations), 1),
        "p95_ms": round(sorted(durations)[rank] * 1000, 3),
        "peak_bytes": peak,
        "observations": observations(result),
    }


def replay(seed, rounds):
    if not 1 <= rounds <= 1000:
        raise ValueError("rounds outside limits")
    prng = random.Random(seed)
    case = workload(63)
    reference = measure(case)
    for iteration in range(rounds):
        if variation(case, prng) != reference:
            raise ValueError(f"replay divergence at iteration {iteration} with seed {seed}")
    return {"seed": seed, "checks": rounds, "observations": observations(reference)}
