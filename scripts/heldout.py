"""One internal retrieval assessment. No generation or model selection."""

import json
import os
from math import ceil
from statistics import mean, median
from time import perf_counter

from evaluate import HASHES, load
from sqlalchemy import text

from deploybridge.config import engine
from deploybridge.evidence import Upload, publish, retrieve
from deploybridge.providers import MiniLM, encoder


def main():
    corpus = load("held")
    model = encoder()
    assert isinstance(model, MiniLM) and os.environ["APP_ENV"] == "test"
    print(model.revision, HASHES["held"])
    rows = []
    with engine("API_URL").connect() as db:
        for tenant in ("A", "B"):
            db.execute(
                text("select set_config('bridge.token',:token,true)"),
                {"token": os.environ[f"TOKEN_{tenant}_MANAGER"]},
            )
            key = db.scalar(text("select tenant from bridge.identity()"))
            service = "held-" + HASHES["held"][:10]
            for name, body in corpus["docs"].items():
                publish(
                    db, key, Upload(name=name, service=service, content=body), model
                )
            for case in corpus["cases"]:
                if case["tenant"] != tenant:
                    continue
                labels = case["labels"]
                for mode in ("lexical", "semantic", "hybrid"):
                    start = perf_counter()
                    hits = retrieve(
                        db,
                        service,
                        case["query"],
                        "runbook",
                        mode,
                        model,
                        k=5,
                        threshold=0.25,
                    )
                    elapsed = (perf_counter() - start) * 1000
                    ranks = [
                        i
                        for i, h in enumerate(hits, 1)
                        if any(
                            h.name == name and h.body[a:b] == case["family"]
                            for name, a, b in labels
                        )
                    ]
                    rows.append(
                        (
                            tenant,
                            mode,
                            len(labels),
                            len(ranks),
                            1 / min(ranks) if ranks else 0,
                            elapsed,
                            len(hits),
                        )
                    )
    for tenant in ("A", "B", "all"):
        for mode in ("lexical", "semantic", "hybrid"):
            subset = [r for r in rows if r[1] == mode and tenant in (r[0], "all")]
            valid = [r for r in subset if r[2]]
            times = sorted(r[5] for r in subset)
            print(
                tenant,
                mode,
                json.dumps(
                    dict(
                        matches=sum(r[3] for r in valid),
                        labels=sum(r[2] for r in valid),
                        slots=5 * len(valid),
                        rr=sum(r[4] for r in valid),
                        n=len(valid),
                        missing=len(subset) - len(valid),
                        empty=sum(not r[2] and not r[6] for r in subset),
                        ms=[
                            round(x, 2)
                            for x in (
                                mean(times),
                                median(times),
                                times[ceil(0.95 * len(times)) - 1],
                                max(times),
                            )
                        ],
                    )
                ),
            )


if __name__ == "__main__":
    main()
