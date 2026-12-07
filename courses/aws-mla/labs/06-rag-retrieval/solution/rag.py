"""Index policy documents in Amazon S3 Vectors and measure how well retrieval works.

The retrieval half of RAG: chunk the documents, embed the chunks, store them with metadata in
a vector index, then answer test questions and score the rankings with hit rate@k and MRR.
"""

import hashlib
import json
import math
import re
from pathlib import Path

import boto3

VECTOR_BUCKET = "policy-kb"
INDEX = "policies"
DIMENSION = 512
TOP_K = 3
CHUNK_SIZE = 60  # words per chunk
OVERLAP = 15  # words that neighboring chunks share

STOPWORDS = set("""a an and are as at be been but by can do does for from has have how i if in into
is it its may me must my no not of on or our should so than that the their them then there these
they this to up us was we what when where which while who will with you your""".split())


def read_docs(folder: str = "docs") -> list[dict]:
    """Each document starts with a small header between --- lines (title and category)."""
    docs = []
    for path in sorted(Path(folder).glob("*.md")):
        _, header, body = path.read_text(encoding="utf-8").split("---", 2)
        meta = dict(line.split(": ", 1) for line in header.strip().splitlines())
        docs.append({"doc": path.stem, "title": meta["title"], "category": meta["category"],
                     "text": " ".join(body.split())})
    return docs


def chunk(text: str, size: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[str]:
    """Fixed-size chunks of `size` words; each chunk repeats the last `overlap` words of the previous one."""
    words = text.split()
    if not words:
        return []
    step = size - overlap
    chunks = []
    for start in range(0, len(words), step):
        chunks.append(" ".join(words[start:start + size]))
        if start + size >= len(words):
            break
    return chunks


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:[.,][0-9]+)?", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOPWORDS]


def embed(text: str) -> list[float]:
    """A local stand-in for an embedding model: signed hashing of words and word pairs.

    In AWS you would call an embedding model such as Amazon Titan Text Embeddings V2 through
    bedrock-runtime. Whatever the model, queries and documents must use the same one.
    """
    vector = [0.0] * DIMENSION
    words = tokens(text)
    for feature in words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]:
        digest = hashlib.sha256(feature.encode()).digest()
        position = int.from_bytes(digest[:4], "big") % DIMENSION
        vector[position] += 1.0 if digest[4] % 2 == 0 else -1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def create_index(s3v) -> None:
    """(Re)create the index. Its dimension, metric and non-filterable keys can't change later."""
    buckets = [b["vectorBucketName"] for b in s3v.list_vector_buckets()["vectorBuckets"]]
    if VECTOR_BUCKET not in buckets:
        s3v.create_vector_bucket(vectorBucketName=VECTOR_BUCKET)
    indexes = [i["indexName"] for i in s3v.list_indexes(vectorBucketName=VECTOR_BUCKET)["indexes"]]
    if INDEX in indexes:
        s3v.delete_index(vectorBucketName=VECTOR_BUCKET, indexName=INDEX)
    s3v.create_index(
        vectorBucketName=VECTOR_BUCKET,
        indexName=INDEX,
        dataType="float32",
        dimension=DIMENSION,
        distanceMetric="cosine",
        # The chunk text is only returned, never filtered on: declaring it non-filterable keeps
        # the filterable metadata small.
        metadataConfiguration={"nonFilterableMetadataKeys": ["text"]},
    )


def index_chunks(s3v, chunks: list[dict]) -> None:
    """Store every chunk's vector with the metadata retrieval needs, at most 500 per call."""
    vectors = [
        {
            "key": c["key"],
            "data": {"float32": embed(c["text"])},
            "metadata": {"doc": c["doc"], "category": c["category"], "text": c["text"]},
        }
        for c in chunks
    ]
    for start in range(0, len(vectors), 500):
        s3v.put_vectors(vectorBucketName=VECTOR_BUCKET, indexName=INDEX,
                        vectors=vectors[start:start + 500])


def retrieve(s3v, question: str, k: int = TOP_K, category: str | None = None) -> list[dict]:
    """The k chunks closest to the question, optionally only from one category."""
    request = {
        "vectorBucketName": VECTOR_BUCKET,
        "indexName": INDEX,
        "queryVector": {"float32": embed(question)},
        "topK": k,
        "returnMetadata": True,
        "returnDistance": True,
    }
    if category:
        request["filter"] = {"category": {"$eq": category}}
    hits = s3v.query_vectors(**request)["vectors"]
    return [{"key": h["key"], "distance": h.get("distance"), **h.get("metadata", {})} for h in hits]


def retrieval_metrics(rankings: list[list[bool]]) -> dict:
    """Hit rate@k and mean reciprocal rank.

    rankings has one list per test question: True or False for each retrieved chunk, in rank
    order, saying whether that chunk is relevant.
    """
    found, reciprocal = 0, 0.0
    for ranking in rankings:
        for rank, relevant in enumerate(ranking, start=1):
            if relevant:
                found += 1
                reciprocal += 1 / rank
                break
    return {"hit_rate": found / len(rankings), "mrr": reciprocal / len(rankings)}


def is_relevant(hit: dict, item: dict) -> bool:
    """A chunk is relevant if it comes from the right document and contains the answer."""
    return hit.get("doc") == item["doc"] and item["answer"].lower() in hit.get("text", "").lower()


def build_chunks(docs: list[dict]) -> list[dict]:
    return [
        {"key": f"{d['doc']}#{n}", "doc": d["doc"], "category": d["category"], "text": text}
        for d in docs
        for n, text in enumerate(chunk(d["text"]))
    ]


def main() -> None:
    chunks = build_chunks(read_docs())
    s3v = boto3.client("s3vectors")
    create_index(s3v)
    index_chunks(s3v, chunks)
    words = sum(len(c["text"].split()) for c in chunks) / len(chunks)
    print(f"Indexed {len(chunks)} chunks (average {words:.0f} words) in {VECTOR_BUCKET}/{INDEX}")

    items = json.loads(Path("eval_questions.json").read_text(encoding="utf-8"))
    rankings = []
    for item in items:
        ranking = [is_relevant(hit, item) for hit in retrieve(s3v, item["question"])]
        rankings.append(ranking)
        rank = ranking.index(True) + 1 if True in ranking else None
        print(f"  {'rank ' + str(rank) if rank else 'miss  '}  {item['question']}")
    metrics = retrieval_metrics(rankings)
    print(f"hit rate@{TOP_K}: {metrics['hit_rate']:.2f}   MRR: {metrics['mrr']:.2f}")


if __name__ == "__main__":
    main()
