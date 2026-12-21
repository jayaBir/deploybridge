"""Evaluate retrieval on isolated synthetic rows, then roll back."""

import hashlib
import json
import os
import statistics
import time
from pathlib import Path

from sqlalchemy import text

from deploybridge.config import engine
from deploybridge.evidence import Upload, publish, retrieve
from deploybridge.investigate import supported
from deploybridge.providers import Context, Extractive, encoder, generate

HASHES = {
    "dev": "d198f0fa0fde53e05a7e98696a86ba8f7eab5367bd6db03d08b49b68de170f0b",
    "held": "e6251367c3fd648fe72f15013ecb1f5e744460fe877e18101ab9a8abafebd963",
}


def load(split):
    raw = Path(f"evaluation/{split}.json").read_text().encode()
    if hashlib.sha256(raw).hexdigest() != HASHES[split]:
        raise ValueError("manifest changed")
    return json.loads(raw)


def main():
    assert os.environ["APP_ENV"] == "test"
    dev, held = load("dev"), load("held")
    assert len(dev["cases"]) == 40 and len(held["cases"]) == 80
    assert sum(not c["labels"] for c in held["cases"]) >= 20
    assert not {x["family"] for x in dev["cases"]} & {
        x["family"] for x in held["cases"]
    }
    provider = encoder()
    print(provider.revision, HASHES["dev"])
    scores = {mode: [] for mode in ("lexical", "semantic", "hybrid")}
    valid_outputs = correct = total = abstained = 0
    for tenant in ("A", "B"):
        with engine("API_URL").connect() as db:
            db.execute(
                text("select set_config('bridge.token',:token,true)"),
                {"token": os.environ[f"TOKEN_{tenant}_MANAGER"]},
            )
            key = db.scalar(text("select tenant from bridge.identity()"))
            service = "evaluation-" + HASHES["dev"][:10]
            for name, body in dev["docs"].items():
                if name == "runbook-0-0.md":
                    publish(
                        db,
                        key,
                        Upload(
                            service=service,
                            name=name,
                            content="obsolete checkout timeout guidance",
                        ),
                        provider,
                    )
                publish(
                    db, key, Upload(service=service, name=name, content=body), provider
                )
            for case in dev["cases"]:
                if case["tenant"] != tenant:
                    continue
                for mode, stats in scores.items():
                    start = time.perf_counter()
                    hits = retrieve(
                        db, service, case["query"], "runbook", mode, provider
                    )
                    ms = (time.perf_counter() - start) * 1000
                    labels = case["labels"]
                    ranks = [
                        i
                        for i, h in enumerate(hits, 1)
                        if any(
                            h.name == n and h.body[a:b] == case["family"]
                            for n, a, b in labels
                        )
                    ]
                    if mode == "hybrid":
                        output = generate(
                            Extractive(),
                            Context(
                                service=service,
                                evidence={
                                    h.id: h.body
                                    for h in hits
                                    if supported(case["query"], h.body)
                                },
                            ),
                        )
                        valid_outputs += 1
                        correct += sum(
                            str(hits[i - 1].id) in output["citations"] for i in ranks
                        )
                        total += len(output["citations"])
                        abstained += int(not labels and output["insufficient"])
                    stats.append(
                        (
                            len(ranks) / len(labels) if labels else None,
                            len(ranks) / 5,
                            1 / min(ranks) if ranks else 0,
                            ms,
                            len(hits),
                        )
                    )
    print(
        "extractive schema",
        valid_outputs,
        "label matches",
        correct,
        "citations",
        total,
        "abstentions",
        abstained,
    )
    for mode, stats in scores.items():
        valid = [x for x in stats if x[0] is not None]
        assert len(stats) == 40 and valid
        print(
            mode,
            "n",
            len(valid),
            "recall precision mrr",
            *[round(statistics.mean(x[i] for x in valid), 4) for i in range(3)],
            "mean_ms",
            round(statistics.mean(x[3] for x in stats), 2),
            "empty_on_missing",
            sum(x[0] is None and not x[4] for x in stats),
        )


if __name__ == "__main__":
    main()
