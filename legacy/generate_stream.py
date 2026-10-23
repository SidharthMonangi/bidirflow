import random

def generate_stream(n_normal_pairs=4000, n_anomaly_pairs=40, n_cycle_anomalies=10, 
                    events_per_pair=60, n_nodes=3000, seed=42):
    random.seed(seed)
    nodes = [f"acct_{i}" for i in range(n_nodes)]
    stream = []
    anomaly_pairs = set()

    # 1. Normal traffic (one-sided dominant)
    for _ in range(n_normal_pairs):
        u, v = random.sample(nodes, 2)
        skew = random.uniform(0.85, 1.0)
        n_events = random.randint(2, events_per_pair)
        for _ in range(n_events):
            direction_is_fwd = random.random() < skew
            w = random.uniform(1, 50)
            stream.append((u, v, w) if direction_is_fwd else (v, u, w))

    # 2. Planted 2-node wash trading anomalies (50/50 volume)
    for _ in range(n_anomaly_pairs):
        u, v = random.sample(nodes, 2)
        pair_key = tuple(sorted((u, v)))
        anomaly_pairs.add(pair_key)
        n_events = random.randint(20, events_per_pair)
        for _ in range(n_events):
            direction_is_fwd = random.random() < random.uniform(0.45, 0.55)
            w = random.uniform(10, 80)
            stream.append((u, v, w) if direction_is_fwd else (v, u, w))

    # 3. Planted 3-node cyclic rings (A -> B -> C -> A)
    for _ in range(n_cycle_anomalies):
        a, b, c = random.sample(nodes, 3)
        ring = [(a, b), (b, c), (c, a)]
        for u, v in ring:
            pair_key = tuple(sorted((u, v)))
            anomaly_pairs.add(pair_key)
        n_events = random.randint(30, events_per_pair)
        for _ in range(n_events):
            for u, v in ring:
                w = random.uniform(15, 60)
                stream.append((u, v, w))

    random.shuffle(stream)
    return stream, anomaly_pairs
