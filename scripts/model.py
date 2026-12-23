"""Download pinned local CPU assets only on explicit invocation."""

import hashlib
from pathlib import Path
from urllib.request import urlretrieve

root = Path(".tools/minilm")
root.mkdir(parents=True, exist_ok=True)
for filename in ("tokenizer.json", "onnx/model_quint8_avx2.onnx"):
    target = root / Path(filename).name
    urlretrieve(
        "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/"
        + filename,
        target,
    )
    print(target, hashlib.sha256(target.read_bytes()).hexdigest())
