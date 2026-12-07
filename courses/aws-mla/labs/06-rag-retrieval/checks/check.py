"""Checks for the RAG retrieval lab.

Usage: check.py chunk|index|filter|metrics|quality
"""

import importlib
import json
import math
import os
import sys
import traceback

from cloudlearn.checks import aws, expect, fail, workspace

VECTOR_BUCKET = "policy-kb"
INDEX = "policies"

step = sys.argv[1]


def load():
    os.chdir(workspace())
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("rag")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"rag.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def index_exists(s3v) -> dict:
    try:
        return s3v.get_index(vectorBucketName=VECTOR_BUCKET, indexName=INDEX)["index"]
    except Exception:  # noqa: BLE001 - not found, or the bucket is missing
        fail(f"Vector index {VECTOR_BUCKET}/{INDEX} not found. Click **Build and evaluate**.")


def check_chunk():
    module = load()
    words = [f"w{n}" for n in range(100)]
    text = " ".join(words)
    got = call(module.chunk, text, 40, 10)
    expect(isinstance(got, list) and all(isinstance(c, str) for c in got),
           "chunk() should return a list of strings")
    expected = [" ".join(words[0:40]), " ".join(words[30:70]), " ".join(words[60:100])]
    if got != expected:
        sizes = [len(c.split()) for c in got]
        starts = [c.split()[0] if c else "" for c in got]
        fail(f"chunk(100 words, size=40, overlap=10) returned {len(got)} chunks of {sizes} words "
             f"starting at {starts}; expected 3 chunks of 40 words starting at w0, w30 and w60 "
             "(TODO 1)")
    got = call(module.chunk, text, 40, 0)
    expect(got == [" ".join(words[0:40]), " ".join(words[40:80]), " ".join(words[80:100])],
           "With overlap=0, 100 words in chunks of 40 should give chunks of 40, 40 and 20 words (TODO 1)")
    expect(call(module.chunk, "just a few words", 40, 10) == ["just a few words"],
           "A text shorter than one chunk should come back as a single chunk (TODO 1)")
    expect(call(module.chunk, "   ", 40, 10) == [], "An empty text should give no chunks (TODO 1)")
    print("chunk() makes fixed-size chunks whose neighbors share the overlap words")


def check_index():
    module = load()
    s3v = aws("s3vectors")
    index = index_exists(s3v)
    expect(index.get("dimension") == module.DIMENSION,
           f"The index dimension is {index.get('dimension')}; the embeddings have {module.DIMENSION}")
    expect(index.get("distanceMetric") == "cosine",
           f"The index uses {index.get('distanceMetric')}; the embeddings are normalized for cosine")
    keys = index.get("metadataConfiguration", {}).get("nonFilterableMetadataKeys", [])
    expect("text" in keys,
           "The index doesn't declare 'text' as non-filterable metadata (TODO 2a). The setting "
           "can't change after creation, which is why create_index() recreates the index.")
    chunks = call(module.build_chunks, call(module.read_docs))
    stored = []
    token = None
    while True:
        kwargs = {"nextToken": token} if token else {}
        page = s3v.list_vectors(vectorBucketName=VECTOR_BUCKET, indexName=INDEX,
                                returnMetadata=True, **kwargs)
        stored += page.get("vectors", [])
        token = page.get("nextToken")
        if not token:
            break
    expect(len(stored) == len(chunks),
           f"The index holds {len(stored)} vectors, but your chunking makes {len(chunks)} chunks. "
           "Click **Build and evaluate** again.")
    for vector in stored:
        metadata = vector.get("metadata") or {}
        missing = [k for k in ("doc", "category", "text") if not metadata.get(k)]
        expect(not missing, f"Vector {vector['key']} has no {', '.join(missing)} metadata (TODO 2b)")
    print(f"{len(stored)} chunk vectors with doc, category and text metadata are in "
          f"{VECTOR_BUCKET}/{INDEX}; the text is non-filterable")


def check_filter():
    module = load()
    s3v = aws("s3vectors")
    index_exists(s3v)
    for category, question in (("hr", "Can I get a loaner laptop while mine is repaired?"),
                               ("it", "How long is parental leave?")):
        hits = call(module.retrieve, s3v, question, k=5, category=category)
        expect(hits, f"retrieve(..., category={category!r}) returned no chunks")
        wrong = sorted({h.get("doc", "?") for h in hits if h.get("category") != category})
        expect(not wrong,
               f"retrieve({question!r}, category={category!r}) returned chunks from {wrong}. Add a "
               "metadata filter on category (TODO 3); if the category is missing, finish TODO 2b")
        expect(all(h.get("text") for h in hits), "Each retrieved chunk should include its text")
    print("retrieve() filters on category with S3 Vectors metadata filters")


def check_metrics():
    module = load()
    cases = [
        ([[False, True, False], [True], [False]], 2 / 3, 0.5),
        ([[True, True, True], [False, False, True]], 1.0, (1 + 1 / 3) / 2),
        ([[False, False, False]], 0.0, 0.0),
    ]
    for rankings, hit_rate, mrr in cases:
        got = call(module.retrieval_metrics, rankings)
        expect(math.isclose(got.get("hit_rate", -1), hit_rate, abs_tol=1e-9),
               f"retrieval_metrics({rankings}) has hit_rate {got.get('hit_rate')!r}; expected "
               f"{hit_rate:.4f} (TODO 4)")
        expect(math.isclose(got.get("mrr", -1), mrr, abs_tol=1e-9),
               f"retrieval_metrics({rankings}) has mrr {got.get('mrr')!r}; expected {mrr:.4f}: only "
               "the first relevant chunk counts, at 1 / rank (TODO 4)")
    print("retrieval_metrics() computes hit rate@k and MRR")


def check_quality():
    module = load()
    s3v = aws("s3vectors")
    index_exists(s3v)
    chunks = call(module.build_chunks, call(module.read_docs))
    words = sum(len(c["text"].split()) for c in chunks) / max(len(chunks), 1)
    expect(words <= 120,
           f"Chunks average {words:.0f} words. Large chunks put mostly irrelevant text into every "
           "prompt; use chunks of at most about 120 words (TODO 1)")
    with open("eval_questions.json", encoding="utf-8") as f:
        items = json.load(f)
    rankings = [[module.is_relevant(h, item) for h in call(module.retrieve, s3v, item["question"], k=3)]
                for item in items]
    found = sum(any(r) for r in rankings)
    mrr = sum(1 / (r.index(True) + 1) for r in rankings if True in r) / len(rankings)
    expect(found / len(items) >= 0.8 and mrr >= 0.6,
           f"Hit rate@3 is {found / len(items):.2f} and MRR {mrr:.2f}; aim for at least 0.80 and "
           "0.60. Check TODOs 1 and 2, then try other CHUNK_SIZE and OVERLAP values.")
    print(f"Retrieval finds the answer for {found} of {len(items)} questions in the top 3 "
          f"(hit rate {found / len(items):.2f}, MRR {mrr:.2f}) with chunks of about {words:.0f} words")


{"chunk": check_chunk, "index": check_index, "filter": check_filter, "metrics": check_metrics,
 "quality": check_quality}[step]()
